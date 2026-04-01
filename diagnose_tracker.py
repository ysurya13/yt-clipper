"""
diagnose_tracker.py
-------------------
Run this on your problem video BEFORE fixing the tracker.
It prints exactly what MediaPipe sees each frame so you can identify
where detection drops out.

Usage:
    python diagnose_tracker.py path/to/video.mp4

Output:
    - Console: per-frame face detections, jaw scores, slot assignments
    - diagnose_output.csv: one row per sampled frame, importable to Excel/Sheets
"""

import os
import sys
import csv
import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

os.environ.setdefault("GLOG_minloglevel", "2")

_MODEL_PATH = os.path.join(os.path.dirname(__file__), '..', 'face_landmarker.task')
SAMPLE_RATE = 3   # match your tracker's sample_rate


def _build_landmarker():
    model_path = os.path.abspath(_MODEL_PATH)
    base_opts  = mp_python.BaseOptions(model_asset_path=model_path)
    opts = vision.FaceLandmarkerOptions(
        base_options=base_opts,
        running_mode=vision.RunningMode.VIDEO,
        num_faces=4,
        min_face_detection_confidence=0.20,
        min_face_presence_confidence=0.20,
        min_tracking_confidence=0.20,
        output_face_blendshapes=True,
    )
    return vision.FaceLandmarker.create_from_options(opts)


def _jaw_open(blendshapes) -> float:
    for b in blendshapes:
        if b.category_name == 'jawOpen':
            return float(b.score)
    return 0.0


def _face_center_x(landmarks, width: int) -> float:
    pts = [landmarks[1].x, landmarks[33].x, landmarks[263].x]
    return float(np.mean(pts)) * width


def diagnose(video_path: str):
    cap   = cv2.VideoCapture(video_path)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps   = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    print(f"\n{'='*60}")
    print(f"Video : {video_path}")
    print(f"Size  : {width}x{height}  FPS: {fps:.1f}  Frames: {total}")
    print(f"{'='*60}\n")

    landmarker = _build_landmarker()
    frame_idx  = 0

    consecutive_misses = 0
    max_consecutive_misses = 0
    total_misses = 0
    total_samples = 0

    rows = [["frame", "time_s", "faces_detected", "face_0_x", "face_0_jaw",
             "face_1_x", "face_1_jaw", "face_2_x", "face_2_jaw", "note"]]

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break
        frame_idx += 1

        if frame_idx % SAMPLE_RATE != 1:
            continue

        total_samples += 1
        time_s = frame_idx / fps

        rgb    = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        ts_ms  = int(time_s * 1000)
        result = landmarker.detect_for_video(mp_img, ts_ms)

        faces = []
        if result.face_landmarks and result.face_blendshapes:
            for lm, bs in zip(result.face_landmarks, result.face_blendshapes):
                fx  = _face_center_x(lm, width)
                jaw = _jaw_open(bs)
                faces.append((fx, jaw))
            faces.sort(key=lambda f: f[0])  # sort left → right

        n = len(faces)
        note = ""

        if n == 0:
            consecutive_misses += 1
            total_misses += 1
            max_consecutive_misses = max(max_consecutive_misses, consecutive_misses)
            note = f"⚠ MISS (streak: {consecutive_misses})"
        else:
            consecutive_misses = 0

        # Console output (every 30 samples ≈ every ~3s, plus all misses)
        if n == 0 or total_samples % 30 == 1:
            face_strs = "  ".join(
                f"[face{i} x={fx:.0f} jaw={jaw:.3f}]"
                for i, (fx, jaw) in enumerate(faces)
            ) or "NO FACES"
            print(f"  t={time_s:7.2f}s  frame={frame_idx:5d}  n={n}  {face_strs}  {note}")

        # CSV row
        row = [frame_idx, f"{time_s:.2f}", n]
        for i in range(3):
            if i < len(faces):
                row += [f"{faces[i][0]:.1f}", f"{faces[i][1]:.4f}"]
            else:
                row += ["", ""]
        row.append(note)
        rows.append(row)

    cap.release()
    landmarker.close()

    # ── Summary ────────────────────────────────────────────────────────────────
    miss_rate = total_misses / total_samples * 100 if total_samples else 0
    print(f"\n{'='*60}")
    print(f"SUMMARY")
    print(f"  Total sampled frames : {total_samples}")
    print(f"  Frames with 0 faces  : {total_misses}  ({miss_rate:.1f}%)")
    print(f"  Longest miss streak  : {max_consecutive_misses} samples "
          f"= {max_consecutive_misses * SAMPLE_RATE / fps:.1f}s of no detection")
    print(f"{'='*60}\n")

    if miss_rate > 20:
        print("⚠  HIGH miss rate (>20%). Likely causes:")
        print("   - Faces too small / far from camera")
        print("   - Profile angles (MediaPipe struggles past ~45°)")
        print("   - Low resolution or heavy compression")
        print("   - Confidence thresholds too high (try lowering to 0.10)\n")
    elif max_consecutive_misses * SAMPLE_RATE / fps > 2.0:
        print("⚠  Long dropout streaks detected.")
        print("   The tracker loses faces for >2s at a time — this is why it")
        print("   snaps to center. We need dropout-resilient slot holding.\n")
    else:
        print("✓  Detection looks OK. Problem is likely in activity scoring")
        print("   or switching logic, not raw detection.\n")

    # Write CSV
    out_csv = os.path.join(os.path.dirname(video_path), "diagnose_output.csv")
    with open(out_csv, "w", newline="") as f:
        csv.writer(f).writerows(rows)
    print(f"  CSV saved → {out_csv}\n")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python diagnose_tracker.py path/to/video.mp4")
        sys.exit(1)
    diagnose(sys.argv[1])
