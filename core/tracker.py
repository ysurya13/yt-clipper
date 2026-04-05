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
from scenedetect import detect, ContentDetector, SceneManager, open_video

_MODEL_PATH = os.path.join(os.path.dirname(__file__), '..', 'face_landmarker.task')


# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────

# Switching hysteresis — challenger must beat current by this absolute margin
SWITCH_MARGIN = 0.01       # lowered from 0.02 → 0.01; solo speaker has no real challenger

# Frames challenger must hold the lead before a switch is committed
SWITCH_HOLD_FRAMES = 5     # lowered from 10 → 5; react faster in single-speaker scenes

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
    y: float = 0.0                                    # centroid Y (pixels) — for vertical crop
    region: str = "unknown"                           # "left", "right", or "unknown"
    speech_history: deque = field(                    # rolling buffer of |delta| scores
        default_factory=lambda: deque(maxlen=30)
    )
    prev_speech_score: float = 0.0                    # for delta computation
    activity: float = 0.0                             # percentile-smoothed activity
    last_seen_frame: int = 0
    miss_frames: int = 0                              # consecutive sample-frames not detected


# ─────────────────────────────────────────────────────────────────────────────
# MediaPipe helpers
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
    
    # Selection of running mode based on usage context
    mode = vision.RunningMode.IMAGE if image_mode else vision.RunningMode.VIDEO
    
    opts = vision.FaceLandmarkerOptions(
        base_options=base_opts,
        running_mode=mode,
        num_faces=6,                    # increased from 4 to 6 for group scenes
        min_face_detection_confidence=0.10, # lowered from 0.20 to 0.10 for better detection
        min_face_presence_confidence=0.10,  # lowered from 0.20 to 0.10
        min_tracking_confidence=0.10,       # lowered from 0.20 to 0.10
        output_face_blendshapes=True,
    )
    return vision.FaceLandmarker.create_from_options(opts)


def _speech_score(blendshapes) -> float:
    """
    Compute a weighted multi-cue speech activity score.

    Rather than relying solely on jawOpen, we combine several mouth-related
    blendshapes that collectively reflect real speech articulation. Weights
    are chosen so that clear jaw movement dominates, while complementary
    mouth shapes contribute without amplifying listener micro-movements.
    """
    score = 0.0
    for b in blendshapes:
        weight = _SPEECH_WEIGHTS.get(b.category_name)
        if weight is not None:
            score += weight * float(b.score)
    return score


def _face_center_x(landmarks, width: int) -> float:
    """
    Stable horizontal centroid using four anatomical anchors:
      - nose tip         (index 1)
      - left eye outer   (index 33)
      - right eye outer  (index 263)
      - mouth center     (index 13)

    Averaging four spatially distributed points suppresses per-landmark
    jitter and gives a more stable head-position estimate than nose alone.
    """
    indices = [1, 33, 263, 13]
    xs = [landmarks[i].x for i in indices]
    return float(np.mean(xs)) * width


def _face_center_y(landmarks, height: int) -> float:
    """
    Stable vertical centroid of the face, in pixels.

    Returns the Y coordinate of the mid-point between forehead (landmark 10)
    and chin (landmark 152). This gives the true face center rather than the
    nose/eye average, which sits below the forehead and causes the head to be
    cut off at the top when used as a crop center.

    No upward bias is applied here — clamping in generate_crop_coordinates
    handles keeping the crop within frame bounds.
    """
    # Face vertical center = midpoint of forehead and chin
    y_top    = landmarks[10].y  * height   # forehead
    y_bottom = landmarks[152].y * height   # chin
    return (y_top + y_bottom) / 2.0


def _assign_region(x: float, width: int) -> str:
    """Classify a slot's initial X position into a spatial region."""
    if x < width * LEFT_REGION_RATIO:
        return "left"
    if x > width * RIGHT_REGION_RATIO:
        return "right"
    return "center"


def _region_allows_update(slot: SlotState, new_x: float, width: int) -> bool:
    """
    Return True if the proposed new centroid is still within the slot's
    locked spatial region.  Slots that started in 'left' cannot migrate
    past the right-region boundary (and vice-versa). This prevents two
    people leaning toward each other from causing their slots to swap.
    """
    if slot.region == "left":
        return new_x < width * RIGHT_REGION_RATIO
    if slot.region == "right":
        return new_x > width * LEFT_REGION_RATIO
    return True   # "center" and "unknown" slots can move freely


# ─────────────────────────────────────────────────────────────────────────────
# Phase 1: Speaker Slot Discovery
# ─────────────────────────────────────────────────────────────────────────────

def _detect_speaker_slots(
    cap: cv2.VideoCapture,
    landmarker: vision.FaceLandmarker,
    width: int,
    fps: float,
    scan_duration_s: float = 6.0,
    gap_threshold_ratio: float = 0.12,
) -> list[SlotState]:
    """
    Scan the first N seconds, cluster face X positions to find stable speaker
    locations, and assign each slot to a spatial region immediately.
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

    # Only keep clusters with enough detections (≥2 hits)
    # Raised from 4 → 2 so a single off-centre speaker is never discarded
    # during a short scan window where they may appear infrequently.
    slots: list[SlotState] = []
    for c in raw_clusters:
        if len(c) >= 2:
            cx = float(np.mean(c))
            slot = SlotState(x=cx, region=_assign_region(cx, width))
            slots.append(slot)

    slots.sort(key=lambda s: s.x)

    if slots:
        print(
            f"  [Tracker] Discovered {len(slots)} speaker slot(s) "
            f"at x={[int(s.x) for s in slots]} "
            f"regions={[s.region for s in slots]}"
        )
    else:
        print("  [Tracker] No stable slots found in scan — will discover on the fly.")

    return slots


# ─────────────────────────────────────────────────────────────────────────────
# Phase 2: Full-Video Slot Tracking
# ─────────────────────────────────────────────────────────────────────────────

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
    assign_threshold_ratio: float = 0.22,  # widened from 0.15 → 0.22 so an off-centre
                                            # solo speaker always matches their slot
) -> list[float]:
    """
    Main tracking loop.

    Improvements vs original:
    - Multi-cue _speech_score() replaces jaw-only detection
    - Delta motion (|current - prev|) captures articulation change, not
      absolute mouth openness — suppresses listener baseline jaw posture
    - np.percentile(history, 80) replaces np.mean() — rejects quiet noise
      spikes while preserving genuine speech bursts
    - SWITCH_MARGIN=0.02 and SWITCH_HOLD_FRAMES=10 prevent rapid toggling
    - Silence lock: no switch when all slots are below SILENCE_ACTIVITY
    - Slot merging disabled for exactly 2-slot layouts (interview scenes)
    - Spatial region locking prevents slot drift / identity swapping
    - Stable 4-point face centroid for position updates
    """
    assign_threshold = width * assign_threshold_ratio
    # Merge threshold — only used when more than 2 slots exist
    merge_threshold  = width * 0.04

    frame_idx        = 0
    active_slot_idx  = None
    pending_slot_idx = None
    pending_wins     = 0

    # How many missed sample-frames before a slot is pruned (~5 real seconds)
    # Increased from 3s to 5s to hold position during deep leans or profile turns
    MAX_MISS_SAMPLES = int(fps / sample_rate * 5.0)

    # Initialise to the slot nearest the frame centre rather than always
    # slot[0] (which sort() makes the leftmost).  For a single off-centre
    # speaker this ensures the very first frame is already pointing at them.
    _init_slot = min(slots, key=lambda s: abs(s.x - width / 2)) if slots else None
    current_center = _init_slot.x if _init_slot else width / 2
    current_y      = height / 2   # fallback vertical center
    raw_x_centers: list[float] = []
    raw_y_centers: list[float] = []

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

            # ── Decay all slots (absence penalty) ────────────────────────────
            for s in slots:
                s.miss_frames += 1
                if s.miss_frames > 1:
                    s.activity *= DECAY_PER_MISS

            if result.face_landmarks and result.face_blendshapes:
                updated_indices: set[int] = set()

                for landmarks, blendshapes in zip(
                    result.face_landmarks, result.face_blendshapes
                ):
                    fx    = _face_center_x(landmarks, width)
                    fy    = _face_center_y(landmarks, height)
                    score = _speech_score(blendshapes)

                    # ── Match to nearest slot within threshold ────────────────
                    best_dist = float('inf')
                    best_idx  = None
                    for i, slot in enumerate(slots):
                        if i in updated_indices:
                            continue
                        d = abs(fx - slot.x)
                        if d < best_dist and d < assign_threshold:
                            best_dist = d
                            best_idx  = i

                    # ── On-the-fly: create slot if no match ───────────────────
                    if best_idx is None:
                        region   = _assign_region(fx, width)
                        new_slot = SlotState(
                            x=fx,
                            region=region,
                            last_seen_frame=frame_idx,
                            prev_speech_score=score,
                        )
                        slots.append(new_slot)
                        best_idx = len(slots) - 1
                        print(
                            f"  [Tracker] New speaker at x={fx:.0f} "
                            f"→ slot {best_idx} ({region})"
                        )
                        # For a newly discovered (or first-ever) slot, immediately
                        # point the camera at them — don't wait for SWITCH_HOLD_FRAMES.
                        if active_slot_idx is None:
                            active_slot_idx = best_idx
                            current_center  = fx

                    slot = slots[best_idx]

                    # Store raw face X/Y for direct crop targeting (bypasses EMA lag)
                    slot._live_x = fx
                    slot._live_y = fy
                    # Also update slot Y with gentle EMA for fallback during occlusion
                    slot.y = slot.y * 0.70 + fy * 0.30 if slot.y != 0.0 else fy

                    # ── Update position with region locking ───────────────────
                    # EMA weight 0.20→0.40: converges on the true face position
                    # twice as fast, critical when the initial slot X is wrong
                    # (e.g. discovered during a lean or partial detection).
                    proposed_x = slot.x * 0.60 + fx * 0.40
                    if _region_allows_update(slot, proposed_x, width):
                        slot.x = proposed_x
                    # If region check fails, keep slot.x unchanged — the slot
                    # stays on its side even if the person leans toward center.

                    slot.last_seen_frame = frame_idx
                    slot.miss_frames     = 0

                    # ── Delta-based multi-cue activity (Rule 2 + 3) ───────────
                    delta = abs(score - slot.prev_speech_score)
                    slot.prev_speech_score = score
                    slot.speech_history.append(delta)

                    # Percentile filter: suppresses listener micro-movements
                    # (small, frequent twitches) while passing true speech bursts
                    history_arr  = list(slot.speech_history)
                    recent_delta = float(np.percentile(history_arr, 80))

                    # EMA: blend new observation into running activity
                    slot.activity = (
                        (1 - ACTIVITY_EMA) * slot.activity
                        + ACTIVITY_EMA * recent_delta
                    )

                    updated_indices.add(best_idx)

                # ── Prune dead slots ──────────────────────────────────────────
                alive = [
                    i for i, s in enumerate(slots)
                    if s.miss_frames <= MAX_MISS_SAMPLES
                ]
                if len(alive) < len(slots):
                    dead = set(range(len(slots))) - set(alive)
                    print(f"  [Tracker] Pruning stale slot(s): {dead}")
                    idx_map          = {old: new for new, old in enumerate(alive)}
                    slots            = [slots[i] for i in alive]
                    active_slot_idx  = idx_map.get(active_slot_idx, 0 if slots else None)
                    pending_slot_idx = idx_map.get(pending_slot_idx, None)

                # ── Conditional slot merging (Rule 5) ────────────────────────
                # In a 2-speaker interview layout, disable merging entirely.
                # The two faces will always appear close during lean-ins, and
                # merging would irreversibly destroy one slot's identity.
                if len(slots) > 2:
                    merged = True
                    while merged and len(slots) > 1:
                        merged = False
                        for i in range(len(slots)):
                            for j in range(i + 1, len(slots)):
                                if abs(slots[i].x - slots[j].x) < merge_threshold:
                                    keep = i if slots[i].activity >= slots[j].activity else j
                                    drop = j if keep == i else i
                                    print(
                                        f"  [Tracker] Merging slots {i} & {j} "
                                        f"→ keeping {keep}"
                                    )
                                    slots[keep].activity = max(
                                        slots[i].activity, slots[j].activity
                                    )
                                    slots = [s for k, s in enumerate(slots) if k != drop]
                                    if active_slot_idx == drop:
                                        active_slot_idx = keep if keep < len(slots) else 0
                                    elif (
                                        active_slot_idx is not None
                                        and active_slot_idx > drop
                                    ):
                                        active_slot_idx -= 1
                                    pending_slot_idx = None
                                    merged = True
                                    break
                            if merged:
                                break

                if not slots:
                    raw_x_centers.append(
                        max(min_x_center, min(current_center, max_x_center))
                    )
                    continue

                # ── Silence lock (Rule 8) ─────────────────────────────────────
                # If nobody is meaningfully talking, don't switch speakers.
                all_silent = all(s.activity < SILENCE_ACTIVITY for s in slots)

                # ── Select champion ───────────────────────────────────────────
                best_idx = max(range(len(slots)), key=lambda i: slots[i].activity)

                if active_slot_idx is None or active_slot_idx >= len(slots):
                    active_slot_idx = best_idx

                # ── Single-slot fast-path: just follow the one speaker ─────────
                if len(slots) == 1:
                    active_slot_idx = 0

                # ── Switching with hysteresis (Rule 4) ────────────────────────
                elif not all_silent and best_idx != active_slot_idx:
                    curr_act       = slots[active_slot_idx].activity
                    challenger_act = slots[best_idx].activity

                    # Challenger must be meaningfully better — not just noise
                    if challenger_act > curr_act + SWITCH_MARGIN:
                        if best_idx == pending_slot_idx:
                            pending_wins += 1
                        else:
                            pending_slot_idx = best_idx
                            pending_wins     = 1

                        if pending_wins >= SWITCH_HOLD_FRAMES:
                            print(
                                f"  [Tracker] Speaker switch → slot {best_idx} "
                                f"(activity {challenger_act:.4f} vs {curr_act:.4f})"
                            )
                            active_slot_idx  = best_idx
                            pending_slot_idx = None
                            pending_wins     = 0
                    else:
                        # Not convincingly better — reset pending
                        pending_slot_idx = None
                        pending_wins     = 0
                else:
                    # Either silent or best is already active
                    pending_slot_idx = None
                    pending_wins     = 0

            else:
                # No faces detected this sample-frame
                if frame_idx % (fps * 3) == 1:
                    print(f"  [Tracker] No faces detected in chunk at t={frame_idx/fps:.1f}s")

            # ── Commit camera position ────────────────────────────────────────
            # Use the raw detected face X for the crop center, not slot.x.
            # slot.x EMA is intentionally slow (for identity/region stability),
            # which caused the crop to always lag behind where the face actually is.
            # We track the live face position separately for output.
            if active_slot_idx is not None and active_slot_idx < len(slots):
                slot = slots[active_slot_idx]
                # Use raw face X/Y if we just saw this slot this frame, else fall
                # back to slot.x/y (which is close enough during brief occlusions).
                if slot.miss_frames == 0:
                    current_center = slot._live_x if hasattr(slot, '_live_x') else slot.x
                    current_y      = slot._live_y if hasattr(slot, '_live_y') else slot.y or height / 2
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
    """Returns a list of (start_frame, end_frame) tuples using scenedetect."""
    print("  [Tracker] Detecting scenes for static cropping...")
    try:
        from scenedetect import detect, ContentDetector
        scene_list = detect(video_path, ContentDetector(threshold=27.0))
        if not scene_list:
            return None
        return [(s[0].get_frames(), s[1].get_frames()) for s in scene_list]
    except Exception as e:
        print(f"  [Tracker] Scene detection failed: {e}. Falling back to single scene.")
        return None


def _get_scene_anchor(cap, landmarker, start_frame, end_frame, width, height):
    """Analyzes the middle frame of a scene to find the best crop anchor."""
    # We sample the middle frame of the shot
    mid_frame = (start_frame + end_frame) // 2
    cap.set(cv2.CAP_PROP_POS_FRAMES, mid_frame)
    ret, frame = cap.read()
    if not ret:
        return None, None

    rgb    = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    # Using detect() for vision.RunningMode.IMAGE
    result = landmarker.detect(mp_img)

    if not result.face_landmarks:
        # Try a different frame (1/4 into the scene) if middle fails
        alt_frame = start_frame + (end_frame - start_frame) // 4
        cap.set(cv2.CAP_PROP_POS_FRAMES, alt_frame)
        ret, frame = cap.read()
        if not ret: return None, None
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        result = landmarker.detect(mp_img)
        
        if not result.face_landmarks:
            return None, None

    # Calculate collective center of all visible faces in this shot
    face_xs = []
    face_ys = []
    for lm in result.face_landmarks:
        face_xs.append(_face_center_x(lm, width))
        face_ys.append(_face_center_y(lm, height))

    return np.mean(face_xs), np.mean(face_ys)


def generate_scene_based_coords(video_path: str, target_width_ratio: float = 9/16):
    """
    Implements stable, scene-based cropping.
    Calculates one fixed crop window per cut detected in the video.
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise Exception(f"Could not open video: {video_path}")

    width  = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    target_width = height * target_width_ratio
    min_x = target_width / 2
    max_x = width - (target_width / 2)

    scenes = _detect_scenes(video_path)
    if not scenes:
        scenes = [(0, total_frames)]
    else:
        # Ensure we cover entire file if scenedetect missed the start/end
        if scenes[0][0] > 0:
            scenes.insert(0, (0, scenes[0][0]))
        if scenes[-1][1] < total_frames:
            scenes.append((scenes[-1][1], total_frames))

    landmarker = _build_landmarker(image_mode=True)
    
    final_x = np.full(total_frames, width / 2.0)
    final_y = np.full(total_frames, height / 2.0)
    
    last_valid_x, last_valid_y = width / 2.0, height / 2.0

    print(f"  [Tracker] Processing {len(scenes)} scenes...")
    for start, end in scenes:
        if start >= total_frames: break
        
        anchor_x, anchor_y = _get_scene_anchor(cap, landmarker, start, end, width, height)
        
        if anchor_x is None:
            # No face in the sampled frames, use last known good or center
            anchor_x, anchor_y = last_valid_x, last_valid_y
        else:
            last_valid_x, last_valid_y = anchor_x, anchor_y
             
        # Clamp to video boundaries
        anchor_x = max(min_x, min(anchor_x, max_x))
        
        # Fill this scene's slice with the static center
        actual_end = min(end, total_frames)
        final_x[start:actual_end] = anchor_x
        final_y[start:actual_end] = anchor_y

    cap.release()
    landmarker.close()
    
    # ── Post-processing: Apply subtle look-room bias manually ────────────────
    # We bias the center slightly away from the center of the total frame
    look_room = target_width * 0.08
    center_threshold = width * 0.05  # Tightened dead-zone for static shots
    
    biased_x = np.where(
        final_x > width / 2 + center_threshold,
        final_x - look_room,
        np.where(
            final_x < width / 2 - center_threshold,
            final_x + look_room,
            final_x
        )
    )
    # Re-clip after bias
    biased_x = np.clip(biased_x, min_x, max_x)
    
    return biased_x.tolist(), final_y.tolist()


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def generate_crop_coordinates(
    video_path: str,
    target_width_ratio: float = 9 / 16,
    sample_rate: int = 2,
    window_size: int = 30,
    mode: str = "scene_based"
) -> tuple[list[float], list[float]]:
    """
    Main entry point for generating crop coordinates.
    Now defaults to 'scene_based' for maximum stability.
    """
    if mode == "scene_based":
        return generate_scene_based_coords(video_path, target_width_ratio)

    landmarker = _build_landmarker()

    cap          = cv2.VideoCapture(video_path)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    width        = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height       = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps          = cap.get(cv2.CAP_PROP_FPS) or 30.0

    target_width = int(height * target_width_ratio)
    min_x        = target_width / 2
    max_x        = width - (target_width / 2)

    _fallback_n = max(total_frames, 1)
    if max_x <= min_x:
        print("  [Tracker] Source is already portrait.")
        cap.release()
        landmarker.close()
        return [width / 2] * _fallback_n, [height / 2] * _fallback_n

    # ── Phase 1: slot discovery (first 6 s) ──────────────────────────────────
    slots = _detect_speaker_slots(cap, landmarker, width, fps)
    landmarker.close()

    # ── Phase 2: full tracking pass ───────────────────────────────────────────
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    landmarker    = _build_landmarker()
    raw_x_centers, raw_y_centers = _run_slot_tracking(
        cap, landmarker, slots, width, height, fps,
        min_x, max_x,
        sample_rate=sample_rate,
    )

    cap.release()
    landmarker.close()

    if not raw_x_centers:
        return [width / 2] * _fallback_n, [height / 2] * _fallback_n

    # ── Smoothing pipeline (X) ────────────────────────────────────────────────

    # 1. Light median filter — removes any remaining outlier pops
    arr    = np.array(raw_x_centers)
    k_med  = 7
    padded = np.pad(arr, k_med // 2, mode='edge')
    median_filtered = np.array([
        np.median(padded[i:i + k_med]) for i in range(len(arr))
    ])

    # 2. Lock-and-pan stabilisation
    # Key tuning for single off-centre speaker:
    # - threshold 0.08→0.05: speaker 20-30% off-center triggers candidate sooner
    # - stable_frames_req halved (fps*0.10): face jitter was resetting the counter
    #   before enough frames accumulated to commit the lock update
    # - candidate tolerance 2%→5%: stops jitter from perpetually resetting candidate_frames
    threshold         = width * 0.05
    stable_frames_req = max(2, int(fps * 0.10))
    locked_x: list[float] = []
    # Seed the lock from the first raw center that is meaningfully off-center.
    # median_filtered[0] may still be width/2 if face detection was slow to start,
    # which causes the lock to anchor at center and resist moving to the speaker.
    _center_seed = width / 2
    for _v in median_filtered:
        if abs(_v - width / 2) > width * 0.05:
            _center_seed = float(_v)
            break
    current_lock     = _center_seed
    candidate_lock   = None
    candidate_frames = 0

    for x in median_filtered:
        if abs(x - current_lock) > threshold:
            if candidate_lock is None or abs(x - candidate_lock) > (width * 0.05):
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

    # 3. Predictive look-ahead — slight forward shift so the pan leads action
    shift_frames = max(1, int(fps * 0.15))
    shifted_x    = locked_x[shift_frames:] + [locked_x[-1]] * shift_frames

    # 4. Hanning-window ease — cinematic acceleration / deceleration
    pan_frames = max(5, int(fps * 0.35))
    kernel     = np.hanning(pan_frames)
    kernel    /= kernel.sum()
    padded_sh  = np.pad(
        shifted_x,
        (pan_frames // 2, pan_frames - pan_frames // 2),
        mode='edge',
    )
    final_x = np.convolve(padded_sh, kernel, mode='valid')[:len(raw_x_centers)]

    # ── Look-room bias ────────────────────────────────────────────────────────
    # Shift the crop center slightly toward the direction the speaker is facing.
    # Inferred from whether the face is left or right of frame center.
    # We apply a dead-zone so it doesn't jitter when effectively centered.
    look_room = target_width * 0.08
    center_threshold = width * 0.10
    final_x   = np.where(
        final_x > width / 2 + center_threshold,
        final_x - look_room,   # speaker on right → shift crop left (nose room)
        np.where(
            final_x < width / 2 - center_threshold,
            final_x + look_room,   # speaker on left  → shift crop right (nose room)
            final_x                # centered → leave it
        )
    )
    final_x = np.clip(final_x, min_x, max_x)

    # ── Smoothing pipeline (Y) — lighter, no lock-and-pan ────────────────────
    # For a landscape→portrait 9:16 reframe of a standard source:
    #   crop_width  = target_width  (= height * 9/16)
    #   crop_height = height        (portrait crop is full source height)
    # So the crop window height == source height and Y cannot vary at all
    # for standard 16:9→9:16 conversions.
    #
    # However, if the source is wider than 16:9 (e.g. 2:1 or 21:9 anamorphic),
    # crop_height < source height and Y can be used for vertical reframing.
    # We calculate it correctly here so the function works for both cases.
    #
    # crop_height for a 9:16 output window = target_width / (9/16) = target_width * 16/9
    # But since target_width = height * (9/16), crop_height = height * (9/16) * (16/9) = height.
    # So for standard sources this is always `height`, and Y is fixed.
    #
    # For non-standard sources (crop_height < height), Y tracking is live.
    crop_height  = int(target_width / target_width_ratio)   # = height for standard 16:9 sources
    min_y_bound  = crop_height / 2
    max_y_bound  = height - crop_height / 2

    if max_y_bound <= min_y_bound:
        # Standard case: crop height == source height, Y is fixed at centre
        final_y = np.full(len(raw_x_centers), height / 2)
    else:
        # Non-standard source: smooth and clamp the tracked Y values
        arr_y    = np.clip(np.array(raw_y_centers), min_y_bound, max_y_bound)
        k_med_y  = 11
        padded_y = np.pad(arr_y, k_med_y // 2, mode='edge')
        med_y    = np.array([np.median(padded_y[i:i + k_med_y]) for i in range(len(arr_y))])
        pan_y    = max(5, int(fps * 0.50))   # slower vertical pan feels more natural
        kern_y   = np.hanning(pan_y)
        kern_y  /= kern_y.sum()
        pad_y    = np.pad(med_y, (pan_y // 2, pan_y - pan_y // 2), mode='edge')
        final_y  = np.convolve(pad_y, kern_y, mode='valid')[:len(raw_x_centers)]

    return final_x.tolist(), final_y.tolist()