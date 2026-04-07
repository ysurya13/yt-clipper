import subprocess
import requests
import json
import re
import os
import sys
from urllib.parse import urlparse, parse_qs

def extract_video_id(url):
    parsed = urlparse(url.strip())
    if not parsed.hostname:
        return None
    if "youtu.be" in parsed.hostname:
        return parsed.path[1:]
    if "youtube.com" in parsed.hostname:
        if "/watch" in parsed.path:
            return parse_qs(parsed.query).get("v", [None])[0]
        if "/shorts/" in parsed.path:
            return parsed.path.split("/")[2]
    return None

def get_cookies_choices():
    """Returns a list of possible cookie source arguments for yt-dlp."""
    choices = []
    # 1. Check for local cookies.txt (most reliable)
    if os.path.exists("cookies.txt"):
        choices.append(["--cookies", "cookies.txt"])
    
    # 2. Try various browsers (ordered by accessibility on macOS)
    # Safari is last because of the "Operation not permitted" issue.
    for browser in ["chrome", "firefox", "edge", "brave", "safari"]:
        choices.append(["--cookies-from-browser", browser])
        
    return choices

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
            # Bot bypass fallback: try multiple browser cookies
            print("[DEBUG] Attempting retry with browser cookies...")
            for cookie_args in get_cookies_choices():
                browser_name = cookie_args[1]
                print(f"[DEBUG] Trying {browser_name} cookies...")
                fallback_cmd = cmd.copy()
                fallback_cmd[4:4] = cookie_args
                
                res2 = subprocess.run(fallback_cmd, capture_output=True, text=True)
                if res2.returncode == 0 and res2.stdout:
                    data = json.loads(res2.stdout.strip())
                    heatmap = data.get("heatmap") or []
                    if heatmap:
                        print(f"✅ Successfully fetched heatmap using {browser_name} cookies.")
                        break
        elif res.stdout:
            data = json.loads(res.stdout.strip())
            heatmap = data.get("heatmap") or []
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

def get_video_transcript(video_id, languages=["id", "en"]):
    """Fetch auto-generated or manual transcript from YouTube using yt-dlp."""
    output_base = f"transcript_{video_id}"
    
    # Try multiple languages, priority on the requested ones
    lang_str = ",".join(languages)
    
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--write-auto-subs", "--write-subs",
        "--sub-lang", lang_str,
        "--skip-download", "--no-warnings", "--quiet",
        "--output", output_base,
        f"https://www.youtube.com/watch?v={video_id}"
    ]
    
    try:
        # Initial attempt: standard (no cookies)
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            print("[DEBUG] Initial transcript download failed, checking cookies...")
            for cookie_args in get_cookies_choices():
                browser_name = cookie_args[1]
                print(f"[DEBUG] Retrying transcript with {browser_name} cookies...")
                fallback_cmd = cmd.copy()
                # Insert cookies args after 'yt-dlp' (index 3)
                fallback_cmd[3:3] = cookie_args
                res2 = subprocess.run(fallback_cmd, capture_output=True, text=True)
                if res2.returncode == 0:
                    print(f"✅ Successfully downloaded transcript using {browser_name} cookies.")
                    break
    except Exception as e:
        print(f"Transcript download failed: {e}")
        return None

    # Search for any produced subtitle file (.id.vtt, .en.vtt, etc.)
    transcript_file = None
    for lang in languages:
        path = f"{output_base}.{lang}.vtt"
        if os.path.exists(path):
            transcript_file = path
            break
            
    if not transcript_file:
        # Fallback to any .vtt file starting with transcript_video_id
        import glob
        matches = glob.glob(f"{output_base}.*.vtt")
        if matches:
            transcript_file = matches[0]

    if not transcript_file:
        print("No transcript files found.")
        return None

    # Parse VTT (simple version)
    transcript_data = []
    try:
        with open(transcript_file, "r", encoding="utf-8") as f:
            lines = f.readlines()
            
        current_start = None
        current_text = ""
        
        # Regex to match 00:00:00.000 --> 00:00:05.000
        time_regex = re.compile(r"(\d{2}:\d{2}:\d{2}.\d{3}) --> (\d{2}:\d{2}:\d{2}.\d{3})")
        
        for line in lines:
            line = line.strip()
            time_match = time_regex.match(line)
            if time_match:
                # Save previous if exists
                if current_start is not None and current_text:
                    transcript_data.append({
                        "start": current_start,
                        "text": current_text.strip()
                    })
                
                # Parse start time to seconds
                ts = time_match.group(1)
                h, m, s = ts.split(":")
                current_start = int(h)*3600 + int(m)*60 + float(s)
                current_text = ""
            elif line and not line.startswith("WEBVTT") and "-->" not in line and not line.isdigit():
                # Clean up <c> tags often found in auto-subs
                clean_line = re.sub(r"<[^>]+>", "", line)
                if clean_line:
                    current_text += clean_line + " "
                    
        # Final one
        if current_start is not None and current_text:
            transcript_data.append({"start": current_start, "text": current_text.strip()})
            
    except Exception as e:
        print(f"Error parsing transcript: {e}")
    finally:
        # Clean up files
        import glob
        for f in glob.glob(f"{output_base}*"):
            try: os.remove(f)
            except: pass
            
    return transcript_data if transcript_data else None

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
        # Fallback: try multiple browser cookies (avoids bot detection/permission issues)
        print("Download attempt 1 failed, trying browser cookies fallback...")
        for cookie_args in get_cookies_choices():
            browser_name = cookie_args[1]
            print(f"[DEBUG] Attempting download with {browser_name} cookies...")
            fallback_cmd = base_cmd.copy()
            # Insert cookies args after 'yt-dlp' (index 3)
            fallback_cmd[3:3] = cookie_args
            try:
                subprocess.run(fallback_cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                if os.path.exists(temp_file):
                    print(f"✅ Download successful using {browser_name} cookies.")
                    return True
            except subprocess.CalledProcessError as e2:
                # If it's a permission error, we silent-fail and try the next browser
                if "Operation not permitted" in e2.stderr:
                    print(f"⚠️  Accessing {browser_name} cookies failed (Permission Error).")
                else:
                    print(f"⚠️  {browser_name} fallback failed: {e2.stderr[-100:].strip()}")
        
        print("❌ Download failed (all cookie attempts exhausted).")
        print("TIP: If this persists, export your YouTube cookies to 'cookies.txt' in the project root.")
        return False

def download_audio(video_id, temp_file):
    """
    Download only the audio stream for STT discovery.
    Fast and lightweight for 1-hour videos.
    """
    base_cmd = [
        sys.executable, "-m", "yt_dlp",
        "--force-ipv4", "--quiet", "--no-warnings",
        "-f", "ba/ba*", # Best Audio
        "-x", "--audio-format", "m4a", # Extract audio as m4a
        "-o", temp_file,
        f"https://youtu.be/{video_id}",
    ]
    
    try:
        # First attempt: standard
        subprocess.run(base_cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return os.path.exists(temp_file)
    except subprocess.CalledProcessError:
        # Fallback to multiple browser cookies
        print("Audio download failed, trying browser cookies fallback...")
        for cookie_args in get_cookies_choices():
            browser_name = cookie_args[1]
            fallback_cmd = base_cmd.copy()
            fallback_cmd[4:4] = cookie_args
            try:
                subprocess.run(fallback_cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                if os.path.exists(temp_file):
                    return True
            except Exception:
                continue
        return False
