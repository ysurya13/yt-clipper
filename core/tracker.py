import cv2
import numpy as np


def generate_crop_coordinates(video_path, target_width_ratio=9 / 16, sample_rate=3, window_size=30):
    """
    Analyzes a video using OpenCV Haar Cascades to detect faces and generate
    smoothed X-coordinates for a cinematic vertical (9:16) crop.

    Fixes vs original:
    - fps is read BEFORE cap.release()
    - profile face cascade added for side-facing speakers
    - adaptive lock threshold (15% of width, not hardcoded 20%)
    - final_smoothed length is guaranteed to match total_frames
    - fallback to center when no face ever detected
    """
    face_cascade_front = cv2.CascadeClassifier(
        cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
    )
    face_cascade_profile = cv2.CascadeClassifier(
        cv2.data.haarcascades + 'haarcascade_profileface.xml'
    )

    cap = cv2.VideoCapture(video_path)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    width  = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    # ── FPS must be read BEFORE cap.release() ──
    fps = cap.get(cv2.CAP_PROP_FPS)
    if fps <= 0:
        fps = 30.0

    target_width = int(height * target_width_ratio)
    min_x_center = target_width / 2
    max_x_center = width - (target_width / 2)

    raw_x_centers = []
    frame_idx = 0
    current_center = width / 2
    last_best_x = width / 2
    persistence_count = 0
    candidate_best_x = None
    any_face_detected = False
    
    # Regional Activity Detection
    prev_gray_small = None

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        frame_idx += 1

        # Only run face detection every `sample_rate` frames (perf optimisation)
        if frame_idx % sample_rate == 1 or sample_rate == 1:
            # Downscale to 480p for faster detection, then scale coords back up
            scale = min(1.0, 480 / height)
            small = cv2.resize(frame, (int(width * scale), int(height * scale)))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            gray = cv2.equalizeHist(gray)  # improves detection in dark frames

            best_x = None
            max_score = 0
            
            # Combine all detections (front, profile, profile-flipped)
            all_faces = [] # (x, y, w, h, area)
            faces_front = face_cascade_front.detectMultiScale(gray, 1.1, 4, minSize=(40, 40))
            for (x, y, w, h) in faces_front:
                all_faces.append((x, y, w, h, w * h))
            
            if not all_faces or max([f[4] for f in all_faces], default=0) < (40*40):
                faces_profile = face_cascade_profile.detectMultiScale(gray, 1.1, 4, minSize=(40, 40))
                for (x, y, w, h) in faces_profile:
                    all_faces.append((x, y, w, h, w * h))
                    
                gray_flip = cv2.flip(gray, 1)
                faces_flip = face_cascade_profile.detectMultiScale(gray_flip, 1.1, 4, minSize=(40, 40))
                for (x, y, w, h) in faces_flip:
                    all_faces.append((int(width * scale) - (x + w), y, w, h, w * h))

            for (x, y, w, h, f_area) in all_faces:
                fx = (x + w/2) / scale
                dist = abs(fx - last_best_x)
                # Boost faces close to the previous focus
                proximity_boost = 1.3 if dist < (width * 0.15) else 1.0
                
                # Regional Activity calculation (mouth/head movement)
                activity_score = 1.0
                if prev_gray_small is not None:
                    y1, y2 = max(0, y), min(gray.shape[0], y+h)
                    x1, x2 = max(0, x), min(gray.shape[1], x+w)
                    
                    curr_roi = gray[y1:y2, x1:x2]
                    prev_roi = prev_gray_small[y1:y2, x1:x2]
                    
                    if curr_roi.shape == prev_roi.shape and curr_roi.size > 0:
                        diff = cv2.absdiff(curr_roi, prev_roi)
                        activity = np.mean(diff)
                        # Boost score by up to 60% for high motion
                        activity_score = 1.0 + min(0.6, activity / 15.0)

                score = f_area * proximity_boost * activity_score
                
                if score > max_score:
                    max_score = score
                    best_x = fx

            prev_gray_small = gray.copy()

            if best_x is not None:
                any_face_detected = True
                # SWITCHING LOGIC: We need to see a face "win" for multiple samples before jumping
                if candidate_best_x is not None and abs(best_x - candidate_best_x) < (width * 0.05):
                    persistence_count += 1
                else:
                    candidate_best_x = best_x
                    persistence_count = 1
                
                if persistence_count >= 4:
                    current_center = best_x
                    last_best_x = best_x
                elif abs(best_x - last_best_x) < (width * 0.05):
                    current_center = best_x
                    last_best_x = best_x

        bounded_center = max(min_x_center, min(current_center, max_x_center))
        raw_x_centers.append(bounded_center)

    cap.release()

    if not raw_x_centers or not any_face_detected:
        # No faces found at all — just center-crop the whole video
        print("  [Tracker] No faces detected — falling back to center crop.")
        return [width / 2] * max(total_frames, 1)

    # ── 1. Light smoothing to remove per-frame detection noise ──
    k = 11
    padded_raw = np.pad(raw_x_centers, (k // 2, k // 2), mode='edge')
    smooth_raw = np.convolve(padded_raw, np.ones(k) / k, mode='valid')
    # Guarantee length matches raw_x_centers
    smooth_raw = smooth_raw[:len(raw_x_centers)]

    # ── 2. Lock-and-pan: only move when subject has clearly shifted ──
    # Threshold: 15% of frame width (less aggressive than old 20%)
    threshold = width * 0.15
    locked_x = []
    current_lock = float(smooth_raw[0])
    candidate_lock = None
    candidate_frames = 0
    # Must remain outside zone for 0.35 s before we accept the new position
    stable_frames_required = max(3, int(fps * 0.35))

    for x in smooth_raw:
        if abs(x - current_lock) > threshold:
            if candidate_lock is None or abs(x - candidate_lock) > (width * 0.04):
                candidate_lock = float(x)
                candidate_frames = 1
            else:
                candidate_frames += 1

            if candidate_frames >= stable_frames_required:
                current_lock = candidate_lock
                candidate_lock = None
                candidate_frames = 0
        else:
            candidate_lock = None
            candidate_frames = 0

        locked_x.append(current_lock)

    # ── 3. Predictive shift: anticipate motion 0.3 s ahead ──
    shift_frames = max(1, int(fps * 0.3))
    shifted_x = locked_x[shift_frames:] + [locked_x[-1]] * shift_frames

    # ── 4. Cinematic ease-in/ease-out with a Hanning window ──
    pan_frames = max(5, int(fps * 0.5))
    kernel = np.hanning(pan_frames)
    kernel = kernel / kernel.sum()

    pad_l = pan_frames // 2
    pad_r = pan_frames - pad_l
    padded_shifted = np.pad(shifted_x, (pad_l, pad_r), mode='edge')
    final_smoothed = np.convolve(padded_shifted, kernel, mode='valid')

    # ── 5. Guarantee output length matches input frame count ──
    n = len(raw_x_centers)
    if len(final_smoothed) > n:
        final_smoothed = final_smoothed[:n]
    elif len(final_smoothed) < n:
        final_smoothed = np.pad(final_smoothed, (0, n - len(final_smoothed)), mode='edge')

    return final_smoothed.tolist()
