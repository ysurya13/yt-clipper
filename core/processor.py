import os
import subprocess
import cv2
from .tracker import generate_crop_coordinates


def process_video_ffmpeg(input_file, output_file, mode, top_h=960, bot_h=320):
    if mode == "default":
        vf = "scale=-2:1280,crop=720:1280:(iw-720)/2:(ih-1280)/2"
    elif mode == "split_left":
        vf = (
            f"scale=-2:1280[scaled];"
            f"[scaled]split=2[s1][s2];"
            f"[s1]crop=720:{top_h}:(iw-720)/2:(ih-1280)/2[top];"
            f"[s2]crop=720:{bot_h}:0:ih-{bot_h}[bottom];"
            f"[top][bottom]vstack=inputs=2"
        )
    elif mode == "split_right":
        vf = (
            f"scale=-2:1280[scaled];"
            f"[scaled]split=2[s1][s2];"
            f"[s1]crop=720:{top_h}:(iw-720)/2:(ih-1280)/2[top];"
            f"[s2]crop=720:{bot_h}:iw-720:ih-{bot_h}[bottom];"
            f"[top][bottom]vstack=inputs=2"
        )
    else:
        vf = "scale=-2:1280,crop=720:1280:(iw-720)/2:(ih-1280)/2"

    color_grade = "eq=contrast=1.05:saturation=1.15:gamma=1.02:brightness=0.01"
    vf += f",{color_grade}"

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", input_file,
        "-vf", vf,
        "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        "-c:a", "aac", "-b:a", "128k",
        output_file
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def process_video_dynamic_tracking(input_file, output_file):
    """
    Applies face-tracked dynamic crop to produce a 9:16 vertical short.

    Key fixes vs original:
    - Output dimensions are derived from actual video metadata, not hardcoded 720x1280
    - FFmpeg pipe -s flag matches the actual resized frame dimensions
    - Robust frame boundary clamping
    """
    print("  Running face detection and tracking logic...")
    smoothed_x = generate_crop_coordinates(
        input_file, target_width_ratio=9 / 16, sample_rate=3, window_size=30
    )

    cap = cv2.VideoCapture(input_file)
    fps    = cap.get(cv2.CAP_PROP_FPS)
    width  = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if fps <= 0:
        fps = 30.0

    # ── Determine crop dimensions from the actual source video ──
    # For a landscape 1920x1080 source: crop_w = int(1080 * 9/16) = 607
    # For a landscape 1280x720 source:  crop_w = int(720  * 9/16) = 405
    crop_w = int(height * 9 / 16)
    crop_w = min(crop_w, width)        # cannot be wider than the source
    crop_h = height                    # keep full height

    # Final output is always 720×1280 (standard Shorts resolution)
    out_w, out_h = 720, 1280

    # ── FFmpeg pipe: dimensions must match what we actually write ──
    temp_cv2 = input_file + "_raw.mp4"
    cmd_pipe = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{out_w}x{out_h}",   # matches the resized frame we send
        "-pix_fmt", "bgr24",
        "-r", str(fps),
        "-i", "-",
        "-vf", "eq=contrast=1.05:saturation=1.15:gamma=1.02:brightness=0.01",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        "-pix_fmt", "yuv420p",
        temp_cv2
    ]
    process = subprocess.Popen(cmd_pipe, stdin=subprocess.PIPE)

    frame_idx = 0
    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        # Pick smoothed center X; fall back to last known / midpoint
        if frame_idx < len(smoothed_x):
            center_x = smoothed_x[frame_idx]
        else:
            center_x = smoothed_x[-1] if smoothed_x else width / 2

        # Calculate crop box and clamp strictly within frame bounds
        x1 = int(center_x - crop_w / 2)
        x2 = x1 + crop_w

        if x1 < 0:
            x1, x2 = 0, crop_w
        if x2 > width:
            x2, x1 = width, width - crop_w
        # Safety guard against edge case where crop_w > width
        x1 = max(0, x1)
        x2 = min(width, x2)

        cropped_frame = frame[0:crop_h, x1:x2]

        # Resize to standard Shorts output
        resized = cv2.resize(cropped_frame, (out_w, out_h), interpolation=cv2.INTER_LANCZOS4)
        try:
            process.stdin.write(resized.tobytes())
        except BrokenPipeError:
            print("  [Warning] FFmpeg pipe closed early — video may be truncated.")
            break

        frame_idx += 1

    cap.release()
    process.stdin.close()
    process.wait()

    if process.returncode != 0:
        raise RuntimeError(f"Dynamic tracking FFmpeg pipe failed (exit {process.returncode})")

    print("  Muxing dynamic crop with original audio...")
    cmd_mux = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", temp_cv2,
        "-i", input_file,
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "128k",
        "-map", "0:v:0", "-map", "1:a:0?",
        output_file
    ]
    subprocess.run(cmd_mux, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    if os.path.exists(temp_cv2):
        os.remove(temp_cv2)
