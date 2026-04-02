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
# Constants
# ─────────────────────────────────────────────────────────────────────────────

# Switching hysteresis — challenger must beat current by this absolute margin
SWITCH_MARGIN = 0.02

# Frames challenger must hold the lead before a switch is committed
SWITCH_HOLD_FRAMES = 10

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

def _build_landmarker() -> vision.FaceLandmarker:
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

    # Only keep clusters with enough detections (≥4 hits)
    slots: list[SlotState] = []
    for c in raw_clusters:
        if len(c) >= 4:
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
    assign_threshold_ratio: float = 0.15,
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

    # How many missed sample-frames before a slot is pruned (~3 real seconds)
    MAX_MISS_SAMPLES = int(fps / sample_rate * 3.0)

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

                    slot = slots[best_idx]

                    # ── Update position with region locking ───────────────────
                    # Proposed new centroid is the EMA of current + detection
                    proposed_x = slot.x * 0.80 + fx * 0.20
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

                # ── Switching with hysteresis (Rule 4) ────────────────────────
                if not all_silent and best_idx != active_slot_idx:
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

            # ── Commit camera position ────────────────────────────────────────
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
    target_width_ratio: float = 9 / 16,
    sample_rate: int = 3,
    window_size: int = 30,
) -> list[float]:
    """
    Generate per-frame horizontal crop center X coordinates for portrait
    reframing of a landscape video.

    Returns a list of floats (one per frame) representing the crop-window
    center X in pixels.  The full smoothing pipeline is:
      1. Median filter   — kills outlier jumps
      2. Lock-and-pan    — holds position until a confident new target emerges
      3. Predictive shift — slight look-ahead to lead the pan
      4. Hanning ease    — cinematic acceleration / deceleration
    """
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

    # ── Phase 1: slot discovery (first 6 s) ──────────────────────────────────
    slots = _detect_speaker_slots(cap, landmarker, width, fps)
    landmarker.close()

    # ── Phase 2: full tracking pass ───────────────────────────────────────────
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    landmarker    = _build_landmarker()
    raw_x_centers = _run_slot_tracking(
        cap, landmarker, slots, width, height, fps,
        min_x, max_x,
        sample_rate=sample_rate,
    )

    cap.release()
    landmarker.close()

    if not raw_x_centers:
        return [width / 2] * max(total_frames, 1)

    # ── Smoothing pipeline ────────────────────────────────────────────────────

    # 1. Light median filter — removes any remaining outlier pops
    arr    = np.array(raw_x_centers)
    k_med  = 7
    padded = np.pad(arr, k_med // 2, mode='edge')
    median_filtered = np.array([
        np.median(padded[i:i + k_med]) for i in range(len(arr))
    ])

    # 2. Lock-and-pan stabilisation
    #    Hold the locked position until a new target holds for stable_frames_req
    #    consecutive frames beyond the movement threshold.
    threshold         = width * 0.08
    stable_frames_req = max(4, int(fps * 0.20))
    locked_x: list[float] = []
    current_lock     = float(median_filtered[0])
    candidate_lock   = None
    candidate_frames = 0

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

    # 3. Predictive look-ahead — slight forward shift so the pan leads action
    shift_frames = max(1, int(fps * 0.15))
    shifted_x    = locked_x[shift_frames:] + [locked_x[-1]] * shift_frames

    # 4. Hanning-window ease — cinematic acceleration / deceleration
    #    Longer pan_frames = more film-like; shorter = snappier
    pan_frames = max(5, int(fps * 0.35))
    kernel     = np.hanning(pan_frames)
    kernel    /= kernel.sum()
    padded_sh  = np.pad(
        shifted_x,
        (pan_frames // 2, pan_frames - pan_frames // 2),
        mode='edge',
    )
    final = np.convolve(padded_sh, kernel, mode='valid')[:len(raw_x_centers)]

    return final.tolist()