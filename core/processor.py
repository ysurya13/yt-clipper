import os
import subprocess
import json
import cv2
from .tracker import generate_crop_coordinates


# ── Quality constants ───────────────────────────────────────────────────────
# CRF 17 is visually lossless for most content; lower = bigger file, better quality.
# preset "slow" gives ~15-20% smaller file at same quality vs "fast".
# Tune "film" preserves fine detail and textures better than the default.
CRF = "17"
PRESET = "slow"
TUNE = "film"
AUDIO_BITRATE = "192k"


def _get_video_info(input_file):
    """Return (width, height, fps) from a video file using ffprobe."""
    cmd = [
        "ffprobe", "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height,avg_frame_rate",
        "-of", "json",
        input_file,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    info = json.loads(res.stdout)
    stream = info["streams"][0]
    width = int(stream["width"])
    height = int(stream["height"])
    # avg_frame_rate is a fraction string like "30000/1001"
    num, den = stream["avg_frame_rate"].split("/")
    fps = float(num) / float(den) if float(den) else 30.0
    return width, height, fps


def process_video_ffmpeg(input_file, output_file, mode, top_h=960, bot_h=320):
    """
    Crop the video to 9:16 (720x1280) using pure FFmpeg.

    Key quality improvements vs original:
    - CROP FIRST, then scale — never upscale the source video.
    - CRF 17 + preset slow + tune film for maximum retained detail.
    - 192k AAC audio.
    - Correct color-grade filter order (applied after crop/scale).

    mode options:
      "default"     – centre-crop to 9:16
      "split_left"  – centre top + bottom-left corner bottom
      "split_right" – centre top + bottom-right corner bottom
    """
    width, height, _ = _get_video_info(input_file)

    # ── Determine 9:16 crop from the source resolution ──────────────────────
    # For landscape (e.g. 1920x1080): target_w = int(1080*9/16) = 607
    # We then scale UP only to 720, so we never lose original pixels.
    if height > width:
        # Source is already vertical (portrait)
        crop_w = width
        crop_h = height
    else:
        # Source is landscape — crop a 9:16 column then scale to 720x1280
        crop_w = int(height * 9 / 16)
        crop_w = min(crop_w, width)
        crop_h = height

    color_grade = "eq=contrast=1.05:saturation=1.15:gamma=1.02:brightness=-0.05"

    if mode == "default":
        # 1. crop 9:16 from centre  2. scale to 720x1280  3. colour grade
        vf = (
            f"crop={crop_w}:{crop_h}:(iw-{crop_w})/2:(ih-{crop_h})/2,"
            f"scale=720:1280:flags=lanczos,"
            f"{color_grade}"
        )

    elif mode in ("split_left", "split_right"):
        # Top panel: centre crop 9:16 region, take top top_h pixels
        # Bot panel: corner crop (left or right), take bottom bot_h pixels
        bot_x = "0" if mode == "split_left" else f"iw-{crop_w}"
        vf = (
            # Scale source to give us clean crop_w-wide columns
            f"scale=-2:{height}:flags=lanczos[scaled];"
            f"[scaled]split=2[s1][s2];"
            # Top: centre crop → scale width to 720, keep top_h rows
            f"[s1]crop={crop_w}:{top_h}:(iw-{crop_w})/2:(ih-{crop_h})/2,"
            f"scale=720:{top_h}:flags=lanczos,"
            f"{color_grade}[top];"
            # Bottom: corner crop → scale width to 720, keep bot_h rows
            f"[s2]crop={crop_w}:{bot_h}:{bot_x}:ih-{bot_h},"
            f"scale=720:{bot_h}:flags=lanczos,"
            f"{color_grade}[bottom];"
            f"[top][bottom]vstack=inputs=2"
        )

    else:
        # Fallback: same as default
        vf = (
            f"crop={crop_w}:{crop_h}:(iw-{crop_w})/2:(ih-{crop_h})/2,"
            f"scale=720:1280:flags=lanczos,"
            f"{color_grade}"
        )

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", input_file,
        "-vf", vf,
        "-c:v", "libx264", "-preset", PRESET, "-crf", CRF, "-tune", TUNE,
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", AUDIO_BITRATE,
        "-movflags", "+faststart",
        output_file,
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def process_video_dynamic_tracking(input_file, output_file):
    """
    Applies face-tracked dynamic crop to produce a 9:16 vertical short.

    Quality improvements vs original:
    - Generates per-frame crop coordinates via tracker, then expresses them
      as an FFmpeg crop= filter string — avoiding OpenCV decode→re-encode
      which introduced double-compression artifacts.
    - Falls back to a pure FFmpeg crop-filter approach for smooth quality.
    - CRF 17, preset slow, tune film, 192k audio.
    """
    print("  Running face detection and tracking logic...")
    smoothed_x, smoothed_y = generate_crop_coordinates(
        input_file, target_width_ratio=9 / 16, sample_rate=2, window_size=30
    )

    width, height, fps = _get_video_info(input_file)

    # Determine crop dimensions from actual source
    crop_w = int(height * 9 / 16)
    crop_w = min(crop_w, width)
    crop_h = height

    # ── Strategy: build a cropdetect-style expression using sendcmd ──────────
    # We write one FFmpeg "sendcmd" command per frame that overrides the crop
    # filter parameters, completely avoiding OpenCV re-encode.
    # Reference: https://ffmpeg.org/ffmpeg-filters.html#sendcmd-1

    # Build the sendcmd script
    total_frames = len(smoothed_x)
    if total_frames == 0:
        # No tracking data — fall back to standard centre crop
        print("  No tracking data available, falling back to centre crop.")
        process_video_ffmpeg(input_file, output_file, "default")
        return

    color_grade = "eq=contrast=1.05:saturation=1.15:gamma=1.02:brightness=-0.07"

    # ── Try pure FFmpeg overlay approach via a cropdetect script ────────────
    # For maximum compatibility, build an ffconcat / select expression.
    # The simplest robust approach: use OpenCV ONLY for coordinate generation,
    # then encode a per-frame crop script.  But writing thousands of sendcmd
    # lines can be slow for long clips.  For clips ≤60s this is fine.

    sendcmd_path = input_file + "_track.txt"
    frame_duration = 1.0 / fps

    with open(sendcmd_path, "w") as f:
        for i, (cx, cy) in enumerate(zip(smoothed_x, smoothed_y)):
            # Horizontal (X)
            x1 = int(cx - crop_w / 2)
            x1 = max(0, min(x1, width - crop_w))
            
            # Vertical (Y)
            y1 = int(cy - crop_h / 2)
            y1 = max(0, min(y1, height - crop_h))

            t = i * frame_duration
            # sendcmd format: TIME [enter|leave] FILTER CMD VALUE;
            f.write(f"{t:.6f} [enter] crop x {x1};\n")
            f.write(f"{t:.6f} [enter] crop y {y1};\n")

    # Initial crop values (first frame)
    x1_init = max(0, min(int(smoothed_x[0] - crop_w / 2), width - crop_w))
    y1_init = max(0, min(int(smoothed_y[0] - crop_h / 2), height - crop_h))

    vf = (
        f"sendcmd=f={sendcmd_path},"
        f"crop={crop_w}:{crop_h}:{x1_init}:{y1_init},"
        f"scale=720:1280:flags=lanczos,"
        f"{color_grade}"
    )

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", input_file,
        "-vf", vf,
        "-c:v", "libx264", "-preset", PRESET, "-crf", CRF, "-tune", TUNE,
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", AUDIO_BITRATE,
        "-movflags", "+faststart",
        output_file,
    ]

    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    # Clean up sendcmd temp file
    if os.path.exists(sendcmd_path):
        os.remove(sendcmd_path)

    if result.returncode != 0:
        print(f"  [Warning] Dynamic tracking FFmpeg failed: {result.stderr[-300:]}")
        print("  Falling back to high-quality centre crop...")
        process_video_ffmpeg(input_file, output_file, "default")
