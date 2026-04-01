import subprocess
import requests
import json
import re
import os
import sys
from urllib.parse import urlparse, parse_qs

def extract_video_id(url):
    parsed = urlparse(url.strip())
    if "youtu.be" in parsed.hostname:
        return parsed.path[1:]
    if "youtube.com" in parsed.hostname:
        if "/watch" in parsed.path:
            return parse_qs(parsed.query).get("v", [None])[0]
        if "/shorts/" in parsed.path:
            return parsed.path.split("/")[2]
    return None

def get_video_context(video_id):
    cmd = [sys.executable, "-m", "yt_dlp", "--dump-json", "--no-warnings", "--quiet", "--simulate", "--extractor-args", "youtube:player_client=android", f"https://youtu.be/{video_id}"]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.stdout:
            data = json.loads(res.stdout.strip())
            title = data.get("title", "")
            desc = data.get("description", "")
            desc = desc[:500] if desc else ""
            return f"{title}\n\n{desc}"
    except Exception as e:
        print(f"Failed to fetch context: {e}")
    return ""

def get_duration(video_id):
    cmd = [sys.executable, "-m", "yt_dlp", "--get-duration", f"https://youtu.be/{video_id}"]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True)
        time_parts = res.stdout.strip().split(":")
        if len(time_parts) == 2:
            return int(time_parts[0]) * 60 + int(time_parts[1])
        if len(time_parts) == 3:
            return int(time_parts[0]) * 3600 + int(time_parts[1]) * 60 + int(time_parts[2])
    except Exception:
        pass
    return 3600

def get_heatmap_data(video_id, min_score=0.40, max_duration=60):
    # android player_client bypass is intentional HERE (metadata only).
    # It's needed to bypass bot detection for heatmap data.
    # Do NOT use it for download_segment — it caps quality to 360p.
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--dump-json", "--quiet", "--no-warnings",
        "--extractor-args", "youtube:player_client=android",
        f"https://www.youtube.com/watch?v={video_id}"
    ]
    
    heatmap = []
    try:
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            print(f"[DEBUG] yt-dlp failed with return code {res.returncode}")
            print(f"[DEBUG] STDERR: {res.stderr.strip()[-500:]}")
            # Bot bypass fallback using browser cookies if standard generic fails
            print("[DEBUG] Attempting retry with Safari browser cookies...")
            fallback_cmd = cmd.copy()
            fallback_cmd.insert(3, "--cookies-from-browser")
            fallback_cmd.insert(4, "safari")
            
            res2 = subprocess.run(fallback_cmd, capture_output=True, text=True)
            if res2.stdout:
                data = json.loads(res2.stdout.strip())
                heatmap = data.get("heatmap", [])
        elif res.stdout:
            data = json.loads(res.stdout.strip())
            heatmap = data.get("heatmap", [])
    except Exception as e:
        print(f"Failed to fetch heatmap via yt-dlp: {e}")
    results = []
    
    # yt-dlp "value" may not be normalized to 1.0, so we normalize it ourselves
    max_val = 1.0
    if heatmap:
        all_vals = [float(m.get("value", 0)) for m in heatmap]
        if all_vals and max(all_vals) > 0:
            max_val = max(all_vals)

    for marker in heatmap:
        try:
            raw_score = float(marker.get("value", 0))
            score = raw_score / max_val  # Normalize to 0-1
            
            if score >= min_score:
                start = float(marker.get("start_time", 0))
                end = float(marker.get("end_time", 0))
                duration = min(end - start, max_duration)
                results.append({
                    "start": start,
                    "duration": duration,
                    "score": score
                })
        except Exception:
            continue

    results.sort(key=lambda x: x["score"], reverse=True)
    return results

def download_segment(video_id, start, end, temp_file):
    """
    Download a specific segment using yt-dlp's native --download-sections.

    KEY: Do NOT use `--extractor-args youtube:player_client=android` here.
    The android client only serves a single 360p combined stream and blocks
    DASH (separate high-quality video + audio). Without it, yt-dlp selects
    the best available stream (1080p AV1/VP9 + high-bitrate Opus/AAC).

    Falls back to Safari cookies if YouTube bot-blocks the download.
    """
    t_start = max(0, int(start))
    t_end = int(end) + 1  # +1s buffer so the clip isn't trimmed short

    base_cmd = [
        sys.executable, "-m", "yt_dlp",
        "--force-ipv4", "--quiet", "--no-warnings",
        # Native section download — handles multi-stream DASH seeks correctly
        "--download-sections", f"*{t_start}-{t_end}",
        # Best quality <=1080p, any codec (AV1/VP9 usually beats H.264 on YT)
        "-f", (
            "bestvideo[height<=1080]+bestaudio/"
            "bestvideo[height<=720]+bestaudio/"
            "best[height<=1080]/best"
        ),
        "--merge-output-format", "mp4",
        "-o", temp_file,
        f"https://youtu.be/{video_id}",
    ]

    try:
        result = subprocess.run(base_cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if os.path.exists(temp_file):
            return True
    except subprocess.CalledProcessError as e:
        print(f"Download attempt 1 failed, trying Safari cookies fallback...")
        print(f"Error: {e.stderr[-300:]}")

    # Fallback: try with Safari browser cookies (avoids bot detection)
    fallback_cmd = base_cmd.copy()
    # Insert cookies args after the first 4 elements
    fallback_cmd[4:4] = ["--cookies-from-browser", "safari"]
    try:
        subprocess.run(fallback_cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return os.path.exists(temp_file)
    except subprocess.CalledProcessError as e:
        print(f"Download failed (both attempts): {e.stderr[-300:]}")
        return False
