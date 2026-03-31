import subprocess
import requests
import json
import re
import os
import sys
from urllib.parse import urlparse, parse_qs

def extract_video_id(url):
    parsed = urlparse(url)
    if parsed.hostname in ("youtu.be", "www.youtu.be"):
        return parsed.path[1:]
    if parsed.hostname in ("youtube.com", "www.youtube.com"):
        if parsed.path == "/watch":
            return parse_qs(parsed.query).get("v", [None])[0]
        if parsed.path.startswith("/shorts/"):
            return parsed.path.split("/")[2]
    return None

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
    url = f"https://www.youtube.com/watch?v={video_id}"
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        html = requests.get(url, headers=headers, timeout=20).text
    except Exception:
        return []

    match = re.search(r'"markers":\s*(\[.*?\])\s*,\s*"?markersMetadata"?', html, re.DOTALL)
    if not match:
        return []

    try:
        markers = json.loads(match.group(1).replace('\\"', '"'))
    except Exception:
        return []

    results = []
    for marker in markers:
        if "heatMarkerRenderer" in marker:
            marker = marker["heatMarkerRenderer"]
        try:
            score = float(marker.get("intensityScoreNormalized", 0))
            if score >= min_score:
                results.append({
                    "start": float(marker["startMillis"]) / 1000,
                    "duration": min(float(marker["durationMillis"]) / 1000, max_duration),
                    "score": score
                })
        except Exception:
            continue

    results.sort(key=lambda x: x["score"], reverse=True)
    return results

def download_segment(video_id, start, end, temp_file):
    cmd_download = [
        sys.executable, "-m", "yt_dlp",
        "--force-ipv4", "--quiet", "--no-warnings",
        "--downloader", "ffmpeg",
        "--downloader-args", f"ffmpeg_i:-ss {start} -to {end} -hide_banner -loglevel error",
        "-f", "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
        "-o", temp_file,
        f"https://youtu.be/{video_id}"
    ]
    try:
        subprocess.run(cmd_download, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return os.path.exists(temp_file)
    except subprocess.CalledProcessError as e:
        print(f"Download failed: {e.stderr}")
        return False
