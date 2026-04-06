import sys
from unittest.mock import MagicMock
sys.modules['matplotlib'] = MagicMock()
sys.modules['matplotlib.pyplot'] = MagicMock()

import os
os.environ.setdefault("MPLBACKEND", "Agg")
os.environ.setdefault("GLOG_minloglevel", "2")
import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision
from collections import deque
from dataclasses import dataclass, field

_MODEL_PATH = os.path.join(os.path.dirname(__file__), '..', 'face_landmarker.task')


# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────

# Switching hysteresis — challenger must beat current by this absolute margin
SWITCH_MARGIN = 0.01

# Frames challenger must hold the lead before a switch is committed
SWITCH_HOLD_FRAMES = 5

# If ALL slot activities fall below this, never switch (silence lock)
SILENCE_ACTIVITY = 0.003

# EMA factor for activity smoothing
ACTIVITY_EMA = 0.35

# Multiply activity by this each missed sample-frame (decay during absence)
DECAY_PER_MISS = 0.80

# Spatial region boundaries (fraction of frame width) — prevents slot drift
LEFT_REGION_RATIO  = 0.45
RIGHT_REGION_RATIO = 0.55

# Blendshape weights for multi-cue speech scoring
_SPEECH_WEIGHTS: dict[str, float] = {
    "jawOpen":           1.0,
    "mouthFunnel":       0.8,
    "mouthPucker":       0.6,
    "mouthStretchLeft":  0.7,
    "mouthStretchRight": 0.7,
    "mouthRollLower":    0.5,
}


# ─────────────────────────────────────────────────────────────────────────────
# Data structures
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class SlotState:
    """Represents one discovered speaker position."""
    x: float                                          # centroid X (pixels)
    y: float = 0.0                                    # centroid Y (pixels)
    region: str = "unknown"                           # "left", "right", or "unknown"
    speech_history: deque = field(                    # rolling buffer of |delta| scores
        default_factory=lambda: deque(maxlen=30)
    )
    prev_speech_score: float = 0.0                    # for delta computation
    activity: float = 0.0                             # percentile-smoothed activity
    last_seen_frame: int = 0
    miss_frames: int = 0                              # consecutive sample-frames not detected


# ─────────────────────────────────────────────────────────────────────────────
# MediaPipe & YOLO Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _build_landmarker(image_mode: bool = False) -> vision.FaceLandmarker:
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
    mode = vision.RunningMode.IMAGE if image_mode else vision.RunningMode.VIDEO
    
    opts = vision.FaceLandmarkerOptions(
        base_options=base_opts,
        running_mode=mode,
        num_faces=6,
        min_face_detection_confidence=0.10,
        min_face_presence_confidence=0.10,
        min_tracking_confidence=0.10,
        output_face_blendshapes=True,
    )
    return vision.FaceLandmarker.create_from_options(opts)


_YOLO_MODEL = None


def _get_yolo_model():
    """Lazy-load the YOLOv8 model only when needed."""
    global _YOLO_MODEL
    if _YOLO_MODEL is None:
        try:
            from ultralytics import YOLO
            _YOLO_MODEL = YOLO('yolov8n.pt')
        except ImportError:
            print("  [Tracker] Warning: ultralytics (YOLOv8) not installed. Falling back to Face-only.")
            return None
    return _YOLO_MODEL


def _speech_score(blendshapes) -> float:
    """Compute a weighted multi-cue speech activity score."""
    score = 0.0
    for b in blendshapes:
        weight = _SPEECH_WEIGHTS.get(b.category_name)
        if weight is not None:
            score += weight * float(b.score)
    return score


def _face_center_x(landmarks, width: int) -> float:
    """Stable horizontal centroid using four anatomical anchors."""
    indices = [1, 33, 263, 13]
    xs = [landmarks[i].x for i in indices]
    return float(np.mean(xs)) * width


def _face_center_y(landmarks, height: int) -> float:
    """Stable vertical centroid between forehead and chin."""
    y_top    = landmarks[10].y  * height
    y_bottom = landmarks[152].y * height
    return (y_top + y_bottom) / 2.0


def _assign_region(x: float, width: int) -> str:
    """Classify X position into a spatial region."""
    if x < width * LEFT_REGION_RATIO:
        return "left"
    if x > width * RIGHT_REGION_RATIO:
        return "right"
    return "center"


def _region_allows_update(slot: SlotState, new_x: float, width: int) -> bool:
    """Check if centroid is still within its locked spatial region."""
    if slot.region == "left":
        return new_x < width * RIGHT_REGION_RATIO
    if slot.region == "right":
        return new_x > width * LEFT_REGION_RATIO
    return True


# ─────────────────────────────────────────────────────────────────────────────
# Dynamic Tracking logic (Phase 1 & 2)
# ─────────────────────────────────────────────────────────────────────────────

def _detect_speaker_slots(
    cap: cv2.VideoCapture,
    landmarker: vision.FaceLandmarker,
    width: int,
    fps: float,
    scan_duration_s: float = 6.0,
    gap_threshold_ratio: float = 0.12,
) -> list[SlotState]:
    gap_threshold = width * gap_threshold_ratio
    scan_frames   = int(fps * scan_duration_s)
    raw_clusters: list[list[float]] = []
    frame_idx = 0

    while cap.isOpened() and frame_idx < scan_frames:
        ret, frame = cap.read()
        if not ret: break
        frame_idx += 1
        if frame_idx % 3 != 1: continue

        rgb    = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        ts_ms  = int((frame_idx / fps) * 1000)
        result = landmarker.detect_for_video(mp_img, ts_ms)

        if result.face_landmarks:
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

    slots: list[SlotState] = []
    for c in raw_clusters:
        if len(c) >= 2:
            cx = float(np.mean(c))
            slots.append(SlotState(x=cx, region=_assign_region(cx, width)))

    slots.sort(key=lambda s: s.x)
    if slots:
        print(f"  [Tracker] Discovered {len(slots)} speaker slot(s) at x={[int(s.x) for s in slots]}")
    return slots


def _run_slot_tracking(
    cap: cv2.VideoCapture,
    landmarker: vision.FaceLandmarker,
    slots: list[SlotState],
    width: int,
    height: int,
    fps: float,
    min_x_center: float,
    max_x_center: float,
    sample_rate: int = 3,
    assign_threshold_ratio: float = 0.22,
) -> tuple[list[float], list[float]]:
    assign_threshold = width * assign_threshold_ratio
    merge_threshold  = width * 0.04
    frame_idx        = 0
    active_slot_idx  = None
    pending_slot_idx = None
    pending_wins     = 0
    MAX_MISS_SAMPLES = int(fps / sample_rate * 5.0)

    _init_slot     = min(slots, key=lambda s: abs(s.x - width / 2)) if slots else None
    current_center = _init_slot.x if _init_slot else width / 2
    current_y      = height / 2
    raw_x_centers: list[float] = []
    raw_y_centers: list[float] = []

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret: break
        frame_idx += 1

        if frame_idx % sample_rate == 1 or sample_rate == 1:
            rgb    = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            ts_ms  = int((frame_idx / fps) * 1000)
            result = landmarker.detect_for_video(mp_img, ts_ms)

            for s in slots:
                s.miss_frames += 1
                if s.miss_frames > 1:
                    s.activity *= DECAY_PER_MISS

            if result.face_landmarks and result.face_blendshapes:
                updated_indices: set[int] = set()
                for landmarks, blendshapes in zip(result.face_landmarks, result.face_blendshapes):
                    fx = _face_center_x(landmarks, width)
                    fy = _face_center_y(landmarks, height)
                    score = _speech_score(blendshapes)

                    best_dist = float('inf')
                    best_idx  = None
                    for i, slot in enumerate(slots):
                        if i in updated_indices: continue
                        d = abs(fx - slot.x)
                        if d < best_dist and d < assign_threshold:
                            best_dist = d
                            best_idx  = i

                    if best_idx is None:
                        region = _assign_region(fx, width)
                        slots.append(SlotState(x=fx, region=region, last_seen_frame=frame_idx, prev_speech_score=score))
                        best_idx = len(slots) - 1
                        if active_slot_idx is None:
                            active_slot_idx = best_idx
                            current_center  = fx

                    slot = slots[best_idx]
                    slot._live_x = fx
                    slot._live_y = fy
                    slot.y = slot.y * 0.70 + fy * 0.30 if slot.y != 0.0 else fy

                    proposed_x = slot.x * 0.60 + fx * 0.40
                    if _region_allows_update(slot, proposed_x, width):
                        slot.x = proposed_x

                    slot.last_seen_frame = frame_idx
                    slot.miss_frames     = 0
                    delta = abs(score - slot.prev_speech_score)
                    slot.prev_speech_score = score
                    slot.speech_history.append(delta)
                    recent_delta = float(np.percentile(list(slot.speech_history), 80))
                    slot.activity = (1 - ACTIVITY_EMA) * slot.activity + ACTIVITY_EMA * recent_delta
                    updated_indices.add(best_idx)

                # Prune dead slots
                alive = [i for i, s in enumerate(slots) if s.miss_frames <= MAX_MISS_SAMPLES]
                if len(alive) < len(slots):
                    idx_map = {old: new for new, old in enumerate(alive)}
                    slots = [slots[i] for i in alive]
                    active_slot_idx = idx_map.get(active_slot_idx, 0 if slots else None)
                    pending_slot_idx = idx_map.get(pending_slot_idx, None)

                # Conditional merge
                if len(slots) > 2:
                    merged = True
                    while merged and len(slots) > 1:
                        merged = False
                        for i in range(len(slots)):
                            for j in range(i + 1, len(slots)):
                                if abs(slots[i].x - slots[j].x) < merge_threshold:
                                    keep = i if slots[i].activity >= slots[j].activity else j
                                    drop = j if keep == i else i
                                    slots[keep].activity = max(slots[i].activity, slots[j].activity)
                                    slots = [s for k, s in enumerate(slots) if k != drop]
                                    if active_slot_idx == drop: active_slot_idx = 0
                                    elif active_slot_idx is not None and active_slot_idx > drop: active_slot_idx -= 1
                                    pending_slot_idx = None
                                    merged = True
                                    break
                            if merged: break

                if not slots:
                    raw_x_centers.append(max(min_x_center, min(current_center, max_x_center)))
                    raw_y_centers.append(current_y)
                    continue

                all_silent = all(s.activity < SILENCE_ACTIVITY for s in slots)
                best_idx = max(range(len(slots)), key=lambda i: slots[i].activity)
                if active_slot_idx is None or active_slot_idx >= len(slots):
                    active_slot_idx = best_idx

                if len(slots) == 1:
                    active_slot_idx = 0
                elif not all_silent and best_idx != active_slot_idx:
                    curr_act = slots[active_slot_idx].activity
                    challenger_act = slots[best_idx].activity
                    if challenger_act > curr_act + SWITCH_MARGIN:
                        if best_idx == pending_slot_idx:
                            pending_wins += 1
                        else:
                            pending_slot_idx = best_idx
                            pending_wins = 1
                        if pending_wins >= SWITCH_HOLD_FRAMES:
                            active_slot_idx  = best_idx
                            pending_slot_idx = None
                            pending_wins     = 0
                    else:
                        pending_slot_idx = None
                        pending_wins = 0

            if active_slot_idx is not None and active_slot_idx < len(slots):
                slot = slots[active_slot_idx]
                if slot.miss_frames == 0:
                    current_center = slot._live_x if hasattr(slot, '_live_x') else slot.x
                    current_y      = slot._live_y if hasattr(slot, '_live_y') else (slot.y or height / 2)
                else:
                    current_center = slot.x
                    current_y      = slot.y or height / 2

        bounded = max(min_x_center, min(current_center, max_x_center))
        raw_x_centers.append(bounded)
        raw_y_centers.append(current_y)

    return raw_x_centers, raw_y_centers


# ─────────────────────────────────────────────────────────────────────────────
# Scene-Based Static Cropping Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _detect_scenes(video_path: str):
    print("  [Tracker] Detecting scenes for static cropping...")
    try:
        from scenedetect import detect, ContentDetector
        scene_list = detect(video_path, ContentDetector(threshold=27.0))
        if not scene_list: return None
        return [(s[0].get_frames(), s[1].get_frames()) for s in scene_list]
    except Exception as e:
        print(f"  [Tracker] Scene detection failed: {e}")
        return None


def _get_enclosing_box(boxes):
    if not boxes: return None
    min_x = min(box[0] for box in boxes)
    min_y = min(box[1] for box in boxes)
    max_x = max(box[2] for box in boxes)
    max_y = max(box[3] for box in boxes)
    return [min_x, min_y, max_x, max_y]


def _decide_cropping_strategy(people_boxes, frame_width, frame_height, aspect_ratio=9/16):
    if not people_boxes: return 'LETTERBOX', None
    if len(people_boxes) == 1: return 'TRACK', people_boxes[0]
    group_box = _get_enclosing_box(people_boxes)
    group_width = group_box[2] - group_box[0]
    max_width_for_crop = frame_height * aspect_ratio
    if group_width < max_width_for_crop:
        return 'TRACK', group_box
    return 'LETTERBOX', None


def _get_scene_anchor(cap, landmarker, start_frame, end_frame, width, height, target_ratio=9/16):
    mid_frame = (start_frame + end_frame) // 2
    cap.set(cv2.CAP_PROP_POS_FRAMES, mid_frame)
    ret, frame = cap.read()
    if not ret: return None

    people_boxes = []
    yolo = _get_yolo_model()
    if yolo:
        results = yolo([frame], verbose=False)
        for result in results:
            for box in result.boxes:
                if box.cls[0] == 0:
                    people_boxes.append([int(i) for i in box.xyxy[0]])

    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    face_result = landmarker.detect(mp_img)

    strategy, target_box = _decide_cropping_strategy(people_boxes, width, height, target_ratio)
    
    # ── FIXED RATIO STRATEGY ──
    # Calculate dimensions for a 9:16 frame that fits the LETTERBOX scene
    if strategy == 'LETTERBOX':
        # Padding to 9:16: if 16:9, we need more height
        cw = max(width, height * target_ratio)
        ch = max(height, width / target_ratio)
        return width / 2.0, height / 2.0, int(cw), int(ch)

    # For TRACK, use the standard 9:16 column
    cw = int(height * target_ratio)
    ch = height

    if target_box:
        cx = (target_box[0] + target_box[2]) / 2.0
        cy = (target_box[1] + target_box[3]) / 2.0
    elif face_result.face_landmarks:
        face_xs = [_face_center_x(lm, width) for lm in face_result.face_landmarks]
        face_ys = [_face_center_y(lm, height) for lm in face_result.face_landmarks]
        cx, cy = np.mean(face_xs), np.mean(face_ys)
    else:
        cx, cy = width / 2.0, height / 2.0

    return cx, cy, cw, ch


def generate_scene_based_coords(video_path: str, target_width_ratio: float = 9/16):
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened(): raise Exception(f"Could not open: {video_path}")
    width  = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    scenes = _detect_scenes(video_path)
    if not scenes: scenes = [(0, total_frames)]
    else:
        if scenes[0][0] > 0: scenes.insert(0, (0, scenes[0][0]))
        if scenes[-1][1] < total_frames: scenes.append((scenes[-1][1], total_frames))

    landmarker = _build_landmarker(image_mode=True)
    final_x = np.full(total_frames, width / 2.0)
    final_y = np.full(total_frames, height / 2.0)
    final_w = np.full(total_frames, int(height * target_width_ratio))
    final_h = np.full(total_frames, height)
    last_valid = (width / 2.0, height / 2.0, int(height * target_width_ratio), height)

    print(f"  [Tracker] Analyzing {len(scenes)} scenes with AI...")
    for start, end in scenes:
        if start >= total_frames: break
        res = _get_scene_anchor(cap, landmarker, start, end, width, height, target_width_ratio)
        if res is None: cx, cy, cw, ch = last_valid
        else:
            cx, cy, cw, ch = res
            last_valid = res
             
        if cw < width:
            min_x_val = cw / 2.0
            max_x_val = width - (cw / 2.0)
            cx = max(min_x_val, min(cx, max_x_val))
            look_room = cw * 0.08
            center_threshold = width * 0.05
            if cx > width / 2.0 + center_threshold: cx -= look_room
            elif cx < width / 2.0 - center_threshold: cx += look_room
            cx = max(min_x_val, min(cx, max_x_val))
        
        actual_end = min(end, total_frames)
        final_x[start:actual_end] = cx
        final_y[start:actual_end] = cy
        final_w[start:actual_end] = cw
        final_h[start:actual_end] = ch

    cap.release()
    landmarker.close()
    return final_x.tolist(), final_y.tolist(), final_w.tolist(), final_h.tolist()


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def generate_crop_coordinates(
    video_path: str,
    target_width_ratio: float = 9 / 16,
    sample_rate: int = 2,
    window_size: int = 30,
    mode: str = "scene_based"
) -> tuple[list[float], list[float], list[int], list[int]]:
    if mode == "scene_based":
        return generate_scene_based_coords(video_path, target_width_ratio)

    landmarker = _build_landmarker()
    cap        = cv2.VideoCapture(video_path)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    width      = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height     = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps        = cap.get(cv2.CAP_PROP_FPS) or 30.0
    target_width = int(height * target_width_ratio)
    min_x      = target_width / 2
    max_x      = width - (target_width / 2)
    _fallback_n = max(total_frames, 1)

    if max_x <= min_x:
        cap.release()
        landmarker.close()
        return [width/2]*_fallback_n, [height/2]*_fallback_n, [width]*_fallback_n, [height]*_fallback_n

    slots = _detect_speaker_slots(cap, landmarker, width, fps)
    landmarker.close()
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    landmarker = _build_landmarker()
    raw_x_centers, raw_y_centers = _run_slot_tracking(cap, landmarker, slots, width, height, fps, min_x, max_x, sample_rate=sample_rate)
    cap.release()
    landmarker.close()

    if not raw_x_centers:
        return [width/2]*_fallback_n, [height/2]*_fallback_n, [target_width]*_fallback_n, [height]*_fallback_n

    # Smoothing pipeline (X)
    arr = np.array(raw_x_centers)
    k_med = 7
    padded = np.pad(arr, k_med // 2, mode='edge')
    median_filtered = np.array([np.median(padded[i:i + k_med]) for i in range(len(arr))])

    threshold = width * 0.05
    stable_frames_req = max(2, int(fps * 0.10))
    locked_x = []
    current_lock = width / 2
    for _v in median_filtered:
        if abs(_v - width/2) > width*0.05:
            current_lock = float(_v)
            break
    candidate_lock = None
    candidate_frames = 0
    for x in median_filtered:
        if abs(x - current_lock) > threshold:
            if candidate_lock is None or abs(x - candidate_lock) > (width * 0.05):
                candidate_lock, candidate_frames = float(x), 1
            else: candidate_frames += 1
            if candidate_frames >= stable_frames_req:
                current_lock, candidate_lock, candidate_frames = candidate_lock, None, 0
        else: candidate_lock, candidate_frames = None, 0
        locked_x.append(current_lock)

    shift = max(1, int(fps * 0.15))
    shifted_x = locked_x[shift:] + [locked_x[-1]] * shift
    pan = max(5, int(fps * 0.35))
    kernel = np.hanning(pan); kernel /= kernel.sum()
    final_x = np.convolve(np.pad(shifted_x, (pan//2, pan-pan//2), mode='edge'), kernel, mode='valid')[:len(raw_x_centers)]

    look_room = target_width * 0.08
    center_threshold = width * 0.10
    final_x = np.where(final_x > width/2 + center_threshold, final_x - look_room,
              np.where(final_x < width/2 - center_threshold, final_x + look_room, final_x))
    final_x = np.clip(final_x, min_x, max_x)

    crop_height = int(target_width / target_width_ratio)
    min_y_bound, max_y_bound = crop_height / 2, height - crop_height / 2
    if max_y_bound <= min_y_bound:
        final_y = np.full(len(raw_x_centers), height / 2)
    else:
        arr_y = np.clip(np.array(raw_y_centers), min_y_bound, max_y_bound)
        k_med_y = 11
        padded_y = np.pad(arr_y, k_med_y // 2, mode='edge')
        med_y = np.array([np.median(padded_y[i:i + k_med_y]) for i in range(len(arr_y))])
        pan_y = max(5, int(fps * 0.50))
        kern_y = np.hanning(pan_y); kern_y /= kern_y.sum()
        final_y = np.convolve(np.pad(med_y, (pan_y//2, pan_y-pan_y//2), mode='edge'), kern_y, mode='valid')[:len(raw_x_centers)]

    return final_x.tolist(), final_y.tolist(), [target_width]*len(final_x), [height]*len(final_x)