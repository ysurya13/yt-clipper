import os
import subprocess
import cv2
from .tracker import generate_crop_coordinates

def process_video_ffmpeg(input_file, output_file, mode, top_h=960, bot_h=320):
    if mode == "default":
        vf = "scale=-2:1280,crop=720:1280:(iw-720)/2:(ih-1280)/2"
    elif mode == "split_left":
        vf = f"scale=-2:1280[scaled];[scaled]split=2[s1][s2];[s1]crop=720:{top_h}:(iw-720)/2:(ih-1280)/2[top];[s2]crop=720:{bot_h}:0:ih-{bot_h}[bottom];[top][bottom]vstack=inputs=2"
    elif mode == "split_right":
        vf = f"scale=-2:1280[scaled];[scaled]split=2[s1][s2];[s1]crop=720:{top_h}:(iw-720)/2:(ih-1280)/2[top];[s2]crop=720:{bot_h}:iw-720:ih-{bot_h}[bottom];[top][bottom]vstack=inputs=2"
    else:
        # Fallback
        vf = "scale=-2:1280,crop=720:1280:(iw-720)/2:(ih-1280)/2"
        
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", input_file,
        "-vf", vf,
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26",
        "-c:a", "aac", "-b:a", "128k",
        output_file
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

def process_video_dynamic_tracking(input_file, output_file):
    # 1. Generate smoothed X coords
    print("  Running face detection and tracking logic...")
    smoothed_x = generate_crop_coordinates(input_file, target_width_ratio=9/16, sample_rate=3, window_size=30)
    
    cap = cv2.VideoCapture(input_file)
    fps = cap.get(cv2.CAP_PROP_FPS)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    
    # We will crop `crop_w x height` out of `width x height`.
    # E.g. 1080p video -> crop 608 x 1080
    crop_w = int(height * 9 / 16)
    
    # We will write temporary raw video via OpenCV
    temp_cv2 = input_file + "_raw.mp4"
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(temp_cv2, fourcc, fps, (720, 1280))
    
    frame_idx = 0
    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break
            
        # Get x-coordinate
        if frame_idx < len(smoothed_x):
            center_x = smoothed_x[frame_idx]
        else:
            center_x = smoothed_x[-1] if smoothed_x else width / 2
        
        # Calculate cropping box
        x1 = int(center_x - (crop_w / 2))
        x2 = int(center_x + (crop_w / 2))
        
        # Clamp bounds
        if x1 < 0:
            x2 -= x1
            x1 = 0
        if x2 > width:
            x1 -= (x2 - width)
            x2 = width
            
        cropped_frame = frame[0:height, x1:x2]
        
        # Resize to final 720x1280
        resized = cv2.resize(cropped_frame, (720, 1280), interpolation=cv2.INTER_LANCZOS4)
        out.write(resized)
        frame_idx += 1
        
    cap.release()
    out.release()
    
    print("  Muxing dynamic crop with original audio...")
    # 2. Use FFmpeg to combine this new video stream with original audio stream
    # and encode properly to libx264
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", temp_cv2,
        "-i", input_file,
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26",
        "-c:a", "aac", "-b:a", "128k",
        "-map", "0:v:0", "-map", "1:a:0?",
        output_file
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    
    # Cleanup temp raw video
    if os.path.exists(temp_cv2):
        os.remove(temp_cv2)
