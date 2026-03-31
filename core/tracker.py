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
        
    fps = cap.get(cv2.CAP_PROP_FPS)
    if fps <= 0: fps = 30

    # 1. First, apply a light smooth to raw data to clear detection flicker
    smooth_raw = np.convolve(
        np.pad(raw_x_centers, (5, 5), mode='edge'), 
        np.ones(11)/11, 
        mode='valid'
    )

    # 2. Rock-Solid Static Lock
    # Only pan if subject moves > 20% of width AND remains there for > 0.4 seconds
    threshold = width * 0.20
    locked_x = []
    current_lock = smooth_raw[0]
    
    candidate_lock = None
    candidate_frames = 0
    stable_frames_required = int(fps * 0.4) 
    
    for x in smooth_raw:
        if abs(x - current_lock) > threshold:
            # We are outside the current locked zone
            if candidate_lock is None or abs(x - candidate_lock) > (width * 0.05):
                candidate_lock = x
                candidate_frames = 1
            else:
                candidate_frames += 1
                
            # If the candidate has been stable and focused for long enough, we lock onto it
            if candidate_frames >= stable_frames_required:
                current_lock = candidate_lock
                candidate_lock = None 
        else:
            # Inside the locked zone; ignore minor movements
            candidate_lock = None
            candidate_frames = 0
            
        locked_x.append(current_lock)
        
    # 3. Predictive Shift 
    shift_frames = int(fps * 0.5)
    shifted_x = locked_x[shift_frames:] + [locked_x[-1]] * shift_frames
    
    # 4. Cinematic Ease-In-Ease-Out Fast Panning (0.5 seconds transition)
    pan_frames = max(5, int(fps * 0.5))
    pad_l = pan_frames // 2
    pad_r = pan_frames - pad_l - 1
    
    # Use Hanning window for buttery smooth S-Curve (ease in, ease out) camera movement
    kernel = np.hanning(pan_frames)
    kernel = kernel / kernel.sum()
    
    padded = np.pad(shifted_x, (pad_l, pad_r), mode='edge')
    final_smoothed = np.convolve(padded, kernel, mode='valid')
    
    return final_smoothed.tolist()
