import os
import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision
from collections import deque
from dataclasses import dataclass, field
from typing import Optional

# Suppress MediaPipe C++ INFO/WARNING logs
os.environ.setdefault("GLOG_minloglevel", "2")

_MODEL_PATH = os.path.join(os.path.dirname(__file__), '..', 'face_landmarker.task')


# ─────────────────────────────────────────────────────────────────────────────
# Data structures
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class SlotState:
    """Represents one discovered speaker position."""
    x: float                              # centroid X in pixels
    jaw_history: deque = field(default_factory=lambda: deque(maxlen=20))
    activity: float = 0.0                 # cached variance * 1e4
    win_frames: int = 0                   # consecutive frames this slot won


# ─────────────────────────────────────────────────────────────────────────────
# MediaPipe setup
# ─────────────────────────────────────────────────────────────────────────────

def _build_landmarker():
    model_path = os.path.abspath(_MODEL_PATH)
    if not os.path.exists(model_path):
        raise FileNotFoundError(
            f"MediaPipe model not found: {model_path}\n"
            "Download it with:\n"
            "  curl -L -o face_landmarker.task "
            "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
            "face_landmarker/float16/1/face_landmarker.task"
        )
    base_opts = mp_python.BaseOptions(model_asset_path=model_path)
    opts = vision.FaceLandmarkerOptions(
        base_options=base_opts,
        running_mode=vision.RunningMode.VIDEO,
        num_faces=4,
        # Lower confidence to catch profile/3-quarter faces more reliably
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


# ─────────────────────────────────────────────────────────────────────────────
# Phase 1: Speaker Slot Discovery (Initial Phase)
# ─────────────────────────────────────────────────────────────────────────────

def _detect_speaker_slots(
    cap: cv2.VideoCapture,
    landmarker,
    width: int,
    fps: float,
    scan_duration_s: float = 5.0,
    gap_threshold_ratio: float = 0.15,
) -> list[SlotState]:
    """
    Samples the first `scan_duration_s` seconds and clusters face X-positions.
    This is an optimization to find speakers early, but no longer the only way
    to find them.
    """
    gap_threshold = width * gap_threshold_ratio
    scan_frames   = int(fps * scan_duration_s)

    raw_clusters: list[list[float]] = []
    frame_idx = 0
    while cap.isOpened() and frame_idx < scan_frames:
        ret, frame = cap.read()
        if not ret: break
        frame_idx += 1

        if frame_idx % 2 != 1: continue

        rgb    = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        ts_ms  = int((frame_idx / fps) * 1000)
        result = landmarker.detect_for_video(mp_img, ts_ms)

        if not result.face_landmarks: continue

        for landmarks in result.face_landmarks:
            fx = landmarks[1].x * width
            merged = False
            for cluster in raw_clusters:
                centroid = np.mean(cluster)
                if abs(fx - centroid) < gap_threshold:
                    cluster.append(fx)
                    merged = True
                    break
            if not merged:
                raw_clusters.append([fx])

    slots = [SlotState(x=float(np.mean(cluster))) for cluster in raw_clusters if len(cluster) >= 3]
    slots.sort(key=lambda s: s.x)
    if slots:
        print(f"  [Tracker] Discovered {len(slots)} speaker slot(s) at x={[int(s.x) for s in slots]}")
    return slots


# ─────────────────────────────────────────────────────────────────────────────
# Phase 2: Slot-Based Tracking (Robust)
# ─────────────────────────────────────────────────────────────────────────────

def _run_slot_tracking(
    cap: cv2.VideoCapture,
    landmarker,
    slots: list[SlotState],
    width: int,
    height: int,
    fps: float,
    min_x_center: float,
    max_x_center: float,
    sample_rate: int = 3,
    switch_hold_frames: int = 4,
    assign_threshold_ratio: float = 0.20,
) -> list[float]:
    """
    Tracks speakers with ON-THE-FLY slot discovery.
    Ensures that once a slot is active, the camera never drifts back to center.
    """
    assign_threshold = width * assign_threshold_ratio
    frame_idx        = 0

    # Initialize current state
    active_slot_idx  = 0 if slots else None
    pending_slot_idx = None
    pending_wins     = 0

    # Start at center IF we have no slots, otherwise start at the first slot.
    current_center = slots[0].x if slots else width / 2
    raw_x_centers  = []

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret: break
        frame_idx += 1

        if frame_idx % sample_rate == 1 or sample_rate == 1:
            rgb    = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            ts_ms  = int((frame_idx / fps) * 1000)
            result = landmarker.detect_for_video(mp_img, ts_ms)

            if result.face_landmarks and result.face_blendshapes:
                for landmarks, blendshapes in zip(result.face_landmarks, result.face_blendshapes):
                    fx = landmarks[1].x * width
                    jw = _jaw_open(blendshapes)

                    # 1. Match with nearest slot
                    best_slot = None
                    best_dist = float('inf')
                    best_idx  = None
                    for i, slot in enumerate(slots):
                        d = abs(fx - slot.x)
                        if d < best_dist and d < assign_threshold:
                            best_dist = d
                            best_slot = slot
                            best_idx  = i

                    # 2. On-the-fly Discovery: If no match, add a new slot!
                    if best_slot is None:
                        print(f"  [Tracker] New speaker found at x={fx:.0f} — creating slot {len(slots)}")
                        new_slot = SlotState(x=fx)
                        slots.append(new_slot)
                        best_slot = new_slot
                        best_idx  = len(slots) - 1

                    # 3. Update slot state
                    best_slot.x = (best_slot.x * 0.95) + (fx * 0.05)
                    best_slot.jaw_history.append(jw)
                    if len(best_slot.jaw_history) > 2:
                        best_slot.activity = float(np.var(list(best_slot.jaw_history))) * 1e4
                    else:
                        best_slot.activity = jw

                # 4. Select champion
                best_idx = max(range(len(slots)), key=lambda i: slots[i].activity)

                # Initialize active_slot_idx if this is our very first detection
                if active_slot_idx is None:
                    active_slot_idx = best_idx

                if best_idx != active_slot_idx:
                    if best_idx == pending_slot_idx:
                        pending_wins += 1
                    else:
                        pending_slot_idx = best_idx
                        pending_wins     = 1

                    if pending_wins >= switch_hold_frames:
                        active_slot_idx  = best_idx
                        pending_slot_idx = None
                        pending_wins     = 0
                else:
                    pending_slot_idx = None
                    pending_wins     = 0

            # 5. COMMIT: Update current_center from the active slot
            # Note: We NEVER fall back to width/2 here. If no face is seen,
            # current_center is simply NOT updated, holding its previous value.
            if active_slot_idx is not None:
                current_center = slots[active_slot_idx].x

        bounded = max(min_x_center, min(current_center, max_x_center))
        raw_x_centers.append(bounded)

    return raw_x_centers


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def generate_crop_coordinates(video_path, target_width_ratio=9 / 16, sample_rate=3, window_size=30):
    landmarker = _build_landmarker()

    cap          = cv2.VideoCapture(video_path)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    width        = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height       = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps          = cap.get(cv2.CAP_PROP_FPS) or 30.0

    target_width = int(height * target_width_ratio)
    min_x        = target_width / 2
    max_x        = width - (target_width / 2)

    if max_x <= min_x:
        print("  [Tracker] Source is already portrait.")
        cap.release()
        landmarker.close()
        return [width / 2] * max(total_frames, 1)

    # Phase 1: Optimization (first 5s)
    slots = _detect_speaker_slots(cap, landmarker, width, fps)
    landmarker.close() # Reset for Phase 2 (monotonically increasing rule)

    # Phase 2: Robust Tracking (track full video even if discovery found nothing)
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    landmarker = _build_landmarker() # New instance for reset timestamps
    raw_x_centers = _run_slot_tracking(cap, landmarker, slots, width, height, fps, min_x, max_x, sample_rate=sample_rate)

    cap.release()
    landmarker.close()

    if not raw_x_centers:
        return [width / 2] * max(total_frames, 1)

    # --- Smoothing (Cinematic Flow) ---
    k = 11
    padded_raw = np.pad(raw_x_centers, (k//2, k//2), mode='edge')
    smooth_raw = np.convolve(padded_raw, np.ones(k)/k, mode='valid')[:len(raw_x_centers)]

    # Lock-and-pan
    threshold = width * 0.08
    locked_x = []
    current_lock = float(smooth_raw[0])
    candidate_lock = None
    candidate_frames = 0
    stable_frames_required = max(3, int(fps * 0.25))

    for x in smooth_raw:
        if abs(x - current_lock) > threshold:
            if candidate_lock is None or abs(x - candidate_lock) > (width * 0.02):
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

    # Predictive look-ahead and easing (Hanning)
    shift_frames = max(1, int(fps * 0.20))
    shifted_x = locked_x[shift_frames:] + [locked_x[-1]] * shift_frames
    pan_frames = max(5, int(fps * 0.4))
    kernel = np.hanning(pan_frames); kernel /= kernel.sum()
    padded_shifted = np.pad(shifted_x, (pan_frames//2, pan_frames - pan_frames//2), mode='edge')
    final = np.convolve(padded_shifted, kernel, mode='valid')[:len(raw_x_centers)]

    return final.tolist()
