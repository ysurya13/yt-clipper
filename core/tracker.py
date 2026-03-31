import cv2
import numpy as np

def generate_crop_coordinates(video_path, target_width_ratio=9/16, sample_rate=3, window_size=15):
    """
    Analyzes a video using OpenCV Haar Cascades to find the active/largest speaker
    and generates smoothed X-coordinates to apply a vertical crop.
    """
    face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
    
    cap = cv2.VideoCapture(video_path)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    
    target_width = int(height * target_width_ratio)
    
    min_x_center = target_width / 2
    max_x_center = width - (target_width / 2)
    
    raw_x_centers = []
    
    frame_idx = 0
    current_center = width / 2
    
    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break
            
        frame_idx += 1
        
        if frame_idx % sample_rate == 1 or sample_rate == 1:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(60, 60))
            
            if len(faces) > 0:
                largest_area = 0
                best_x = current_center
                
                for (x, y, w, h) in faces:
                    area = w * h
                    if area > largest_area:
                        largest_area = area
                        best_x = x + (w / 2)
                        
                current_center = best_x
        
        bounded_center = max(min(current_center, max_x_center), min_x_center)
        raw_x_centers.append(bounded_center)
        
    cap.release()
    
    if not raw_x_centers:
        return [width / 2] * total_frames
        
    pad_left = window_size // 2
    pad_right = window_size - pad_left - 1
    
    padded = np.pad(raw_x_centers, (pad_left, pad_right), mode='edge')
    smoothed = np.convolve(padded, np.ones(window_size)/window_size, mode='valid')
    
    return smoothed.tolist()
