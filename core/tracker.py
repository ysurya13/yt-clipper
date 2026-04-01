import os
import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision
from collections import deque
from dataclasses import dataclass, field

os.environ.setdefault("GLOG_minloglevel", "2")

_MODEL_PATH = os.path.join(os.path.dirname(__file__), '..', 'face_landmarker.task')


# ─────────────────────────────────────────────────────────────────────────────
# Data structures
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class SlotState:
    """Represents one discovered speaker position."""
    x: float                                        # centroid X (nose tip, pixels)
    jaw_history: deque = field(default_factory=lambda: deque(maxlen=30))
    prev_jaw: float = 0.0                           # for delta computation
    activity: float = 0.0                           # EMA of |delta jaw|
    last_seen_frame: int = 0
    miss_frames: int = 0                            # consecutive frames not detected


# ─────────────────────────────────────────────────────────────────────────────
# MediaPipe helpers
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
        min_face_detection_confidence=0.20,
        min_face_presence_confidence=0.20,
        min_tracking_confidence=0.20,
        output_face_blendshapes=True,
    )
    return vision.FaceLandmarker.create_from_options(opts)


def _jaw_open(blendshapes) -> float:
    """Extract jawOpen blendshape score."""
    for b in blendshapes:
        if b.category_name == 'jawOpen':
            return float(b.score)
    return 0.0


def _face_center_x(landmarks, width: int) -> float:
    """
    Use the average of left/right eye outer corners + nose tip for a stable
    horizontal centroid. More robust than landmarks[1] alone.
    """
    # landmark indices: 1=nose tip, 33=left eye outer, 263=right eye outer
    pts = [landmarks[1].x, landmarks[33].x, landmarks[263].x]
    return float(np.mean(pts)) * width


# ─────────────────────────────────────────────────────────────────────────────
# Phase 1: Speaker Slot Discovery
# ─────────────────────────────────────────────────────────────────────────────

def _detect_speaker_slots(
    cap: cv2.VideoCapture,
    landmarker,
    width: int,
    fps: float,
    scan_duration_s: float = 6.0,
    gap_threshold_ratio: float = 0.12,
) -> list[SlotState]:
    """
    Scan the first N seconds, cluster face X positions to find stable speaker
    locations. We now use a robust face centroid instead of landmarks[1].
    """
    gap_threshold = width * gap_threshold_ratio
    scan_frames   = int(fps * scan_duration_s)

    raw_clusters: list[list[float]] = []
    frame_idx = 0

    while cap.isOpened() and frame_idx < scan_frames:
        ret, frame = cap.read()
        if not ret:
            break
        frame_idx += 1

        # Sample every 3rd frame for speed
        if frame_idx % 3 != 1:
            continue

        rgb    = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        ts_ms  = int((frame_idx / fps) * 1000)
        result = landmarker.detect_for_video(mp_img, ts_ms)

        if not result.face_landmarks:
            continue

        for landmarks in result.face_landmarks:
            fx = _face_center_x(landmarks, width)
            merged = False
            for cluster in raw_clusters:
                if abs(fx - np.mean(cluster)) < gap_threshold:
                    cluster.append(fx)
                    merged = True
                    break
            if not merged:
                raw_clusters.append([fx])

    # Only keep clusters with enough detections (at least 4 hits)
    slots = [
        SlotState(x=float(np.mean(c)))
        for c in raw_clusters if len(c) >= 4
    ]
    slots.sort(key=lambda s: s.x)

    if slots:
        print(f"  [Tracker] Discovered {len(slots)} speaker slot(s) at x={[int(s.x) for s in slots]}")
    else:
        print("  [Tracker] No stable slots found in scan — will discover on the fly.")

    return slots


# ─────────────────────────────────────────────────────────────────────────────
# Phase 2: Full-Video Slot Tracking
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
    switch_hold_frames: int = 6,
    assign_threshold_ratio: float = 0.15,
) -> list[float]:
    """
    Main tracking loop. Key fixes vs original:
    - Delta-based jaw activity (|current - previous|) → only real lip movement scores
    - EMA activity decay that's frame-rate aware
    - Presence bonus removed — silence should score 0
    - Wider slot assignment threshold (0.15 vs 0.12)
    - Switch hold raised to 6 frames to avoid jitter
    - Slot merging when two slots drift too close together
    """
    assign_threshold = width * assign_threshold_ratio
    merge_threshold  = width * 0.07   # merge slots that converge this close
    frame_idx        = 0

    active_slot_idx  = None
    pending_slot_idx = None
    pending_wins     = 0

    # EMA smoothing factor for activity — higher = faster response
    ACTIVITY_EMA   = 0.35
    DECAY_PER_MISS = 0.80   # multiply activity by this each missed sample frame

    # How many missed sample-frames before a slot is considered gone
    MAX_MISS_SAMPLES = int(fps / sample_rate * 3.0)  # ~3 real seconds

    # Switching: challenger must beat current by this margin (absolute activity)
    SWITCH_MARGIN = 0.008

    current_center = slots[0].x if slots else width / 2
    raw_x_centers: list[float] = []

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break
        frame_idx += 1

        if frame_idx % sample_rate == 1 or sample_rate == 1:
            rgb    = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            ts_ms  = int((frame_idx / fps) * 1000)
            result = landmarker.detect_for_video(mp_img, ts_ms)

            # ── Decay all slots (absence penalty) ──────────────────────────
            for s in slots:
                s.miss_frames += 1
                if s.miss_frames > 1:
                    s.activity *= DECAY_PER_MISS

            if result.face_landmarks and result.face_blendshapes:
                updated_indices: set[int] = set()

                for landmarks, blendshapes in zip(result.face_landmarks, result.face_blendshapes):
                    fx = _face_center_x(landmarks, width)
                    jw = _jaw_open(blendshapes)

                    # ── Match to nearest slot within threshold ──────────────
                    best_dist = float('inf')
                    best_idx  = None
                    for i, slot in enumerate(slots):
                        if i in updated_indices:
                            continue
                        d = abs(fx - slot.x)
                        if d < best_dist and d < assign_threshold:
                            best_dist = d
                            best_idx  = i

                    # ── On-the-fly: create slot if no match ─────────────────
                    if best_idx is None:
                        new_slot = SlotState(x=fx, last_seen_frame=frame_idx, prev_jaw=jw)
                        slots.append(new_slot)
                        best_idx = len(slots) - 1
                        print(f"  [Tracker] New speaker at x={fx:.0f} → slot {best_idx}")

                    slot = slots[best_idx]

                    # ── Update position (fast EMA toward detection) ─────────
                    slot.x = slot.x * 0.80 + fx * 0.20
                    slot.last_seen_frame = frame_idx
                    slot.miss_frames = 0

                    # ── DELTA jaw activity (the key fix) ────────────────────
                    # Variance of absolute values doesn't catch "is lip moving NOW"
                    # Delta (change between frames) does.
                    delta = abs(jw - slot.prev_jaw)
                    slot.prev_jaw = jw
                    slot.jaw_history.append(delta)

                    # EMA update: recent delta smoothed into running activity
                    recent_delta = float(np.mean(list(slot.jaw_history)[-6:]))
                    slot.activity = (1 - ACTIVITY_EMA) * slot.activity + ACTIVITY_EMA * recent_delta

                    updated_indices.add(best_idx)

                # ── Prune dead slots ────────────────────────────────────────
                alive = [i for i, s in enumerate(slots) if s.miss_frames <= MAX_MISS_SAMPLES]
                if len(alive) < len(slots):
                    dead = set(range(len(slots))) - set(alive)
                    print(f"  [Tracker] Pruning stale slot(s): {dead}")
                    # Remap active/pending indices
                    idx_map = {old: new for new, old in enumerate(alive)}
                    slots = [slots[i] for i in alive]
                    active_slot_idx  = idx_map.get(active_slot_idx, 0 if slots else None)
                    pending_slot_idx = idx_map.get(pending_slot_idx, None)

                # ── Merge slots that have converged too close ───────────────
                if len(slots) > 1:
                    merged = True
                    while merged and len(slots) > 1:
                        merged = False
                        for i in range(len(slots)):
                            for j in range(i + 1, len(slots)):
                                if abs(slots[i].x - slots[j].x) < merge_threshold:
                                    # Keep the more active one
                                    keep, drop = (i, j) if slots[i].activity >= slots[j].activity else (j, i)
                                    print(f"  [Tracker] Merging slots {i} & {j} → keeping {keep}")
                                    slots[keep].activity = max(slots[i].activity, slots[j].activity)
                                    slots = [s for k, s in enumerate(slots) if k != drop]
                                    if active_slot_idx == drop:
                                        active_slot_idx = keep if keep < len(slots) else 0
                                    elif active_slot_idx is not None and active_slot_idx > drop:
                                        active_slot_idx -= 1
                                    pending_slot_idx = None
                                    merged = True
                                    break
                            if merged:
                                break

                if not slots:
                    raw_x_centers.append(max(min_x_center, min(current_center, max_x_center)))
                    continue

                # ── Select champion ─────────────────────────────────────────
                best_idx = max(range(len(slots)), key=lambda i: slots[i].activity)

                if active_slot_idx is None or active_slot_idx >= len(slots):
                    active_slot_idx = best_idx

                # ── Switching with hysteresis ───────────────────────────────
                if best_idx != active_slot_idx:
                    curr_act       = slots[active_slot_idx].activity
                    challenger_act = slots[best_idx].activity

                    # Challenger must be meaningfully better (not just noise)
                    if challenger_act > curr_act + SWITCH_MARGIN:
                        if best_idx == pending_slot_idx:
                            pending_wins += 1
                        else:
                            pending_slot_idx = best_idx
                            pending_wins     = 1

                        if pending_wins >= switch_hold_frames:
                            print(f"  [Tracker] Speaker switch → slot {best_idx} (activity {challenger_act:.4f} vs {curr_act:.4f})")
                            active_slot_idx  = best_idx
                            pending_slot_idx = None
                            pending_wins     = 0
                    else:
                        # Not convincingly better — reset pending
                        pending_slot_idx = None
                        pending_wins     = 0
                else:
                    pending_slot_idx = None
                    pending_wins     = 0

            # ── Commit camera position ──────────────────────────────────────
            if active_slot_idx is not None and active_slot_idx < len(slots):
                current_center = slots[active_slot_idx].x

        bounded = max(min_x_center, min(current_center, max_x_center))
        raw_x_centers.append(bounded)

    return raw_x_centers


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def generate_crop_coordinates(
    video_path,
    target_width_ratio=9 / 16,
    sample_rate=3,
    window_size=30,
):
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

    # ── Phase 1: slot discovery (first 6s) ───────────────────────────────────
    slots = _detect_speaker_slots(cap, landmarker, width, fps)
    landmarker.close()

    # ── Phase 2: full tracking pass ──────────────────────────────────────────
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    landmarker    = _build_landmarker()
    raw_x_centers = _run_slot_tracking(
        cap, landmarker, slots, width, height, fps,
        min_x, max_x, sample_rate=sample_rate,
    )

    cap.release()
    landmarker.close()

    if not raw_x_centers:
        return [width / 2] * max(total_frames, 1)

    # ── Smoothing ─────────────────────────────────────────────────────────────
    # 1. Light median filter to kill any remaining outlier jumps
    arr = np.array(raw_x_centers)
    k_med = 7
    padded = np.pad(arr, k_med // 2, mode='edge')
    median_filtered = np.array([
        np.median(padded[i:i + k_med]) for i in range(len(arr))
    ])

    # 2. Lock-and-pan: hold position until the signal moves far enough
    threshold             = width * 0.08
    stable_frames_req     = max(4, int(fps * 0.20))
    locked_x              = []
    current_lock          = float(median_filtered[0])
    candidate_lock        = None
    candidate_frames      = 0

    for x in median_filtered:
        if abs(x - current_lock) > threshold:
            if candidate_lock is None or abs(x - candidate_lock) > (width * 0.02):
                candidate_lock   = float(x)
                candidate_frames = 1
            else:
                candidate_frames += 1

            if candidate_frames >= stable_frames_req:
                current_lock     = candidate_lock
                candidate_lock   = None
                candidate_frames = 0
        else:
            candidate_lock   = None
            candidate_frames = 0
        locked_x.append(current_lock)

    # 3. Predictive look-ahead (slight shift forward to lead the pan)
    shift_frames  = max(1, int(fps * 0.15))
    shifted_x     = locked_x[shift_frames:] + [locked_x[-1]] * shift_frames

    # 4. Quick-ease via Hanning window convolution
    #    Shorter pan_frames = snappier ease; longer = more cinematic
    pan_frames = max(5, int(fps * 0.35))
    kernel     = np.hanning(pan_frames)
    kernel    /= kernel.sum()
    padded_sh  = np.pad(shifted_x, (pan_frames // 2, pan_frames - pan_frames // 2), mode='edge')
    final      = np.convolve(padded_sh, kernel, mode='valid')[:len(raw_x_centers)]

    return final.tolist()