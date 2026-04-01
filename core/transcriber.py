import os
import subprocess

def format_timestamp(seconds):
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds % 1) * 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"

def _transcribe_elevenlabs(api_key, video_file, subtitle_file, language_mode):
    import requests

    url = "https://api.elevenlabs.io/v1/speech-to-text"
    headers = {"xi-api-key": api_key}
    
    data = {"model_id": "scribe_v1"}
    if language_mode == "id":
        data["language_code"] = "id"
    elif language_mode == "en":
        data["language_code"] = "eng"
        
    with open(video_file, "rb") as f:
        files = {"file": (os.path.basename(video_file), f, "video/mp4")}
        response = requests.post(url, headers=headers, files=files, data=data)
        
    if response.status_code != 200:
        try:
            err_detail = response.json()
        except Exception:
            err_detail = response.text
        return False, "", response.status_code, err_detail
        
    res_json = response.json()
    full_text = res_json.get("text", "")
    words = res_json.get("words", [])
    
    chunks = []
    current_chunk = []
    
    for w in words:
        if w["type"] == "word":
            current_chunk.append(w)
            if len(current_chunk) >= 5:
                chunk_text = " ".join([cw["text"] for cw in current_chunk])
                chunks.append((current_chunk[0]["start"], current_chunk[-1]["end"], chunk_text))
                current_chunk = []
                
    if current_chunk:
        chunk_text = " ".join([cw["text"] for cw in current_chunk])
        chunks.append((current_chunk[0]["start"], current_chunk[-1]["end"], chunk_text))
        
    with open(subtitle_file, "w", encoding="utf-8") as f:
        for i, (st, et, txt) in enumerate(chunks, start=1):
            f.write(f"{i}\n")
            f.write(f"{format_timestamp(st)} --> {format_timestamp(et)}\n")
            f.write(f"{txt}\n\n")
            
    return True, full_text.strip(), 200, None

def generate_subtitle(model_size, video_file, subtitle_file, language_mode="id"):
    try:
        from dotenv import load_dotenv
        load_dotenv(override=True)
        
        eleven_key = os.getenv("ELEVENLABS_API_KEY")
        if eleven_key:
            print("ElevenLabs API Key found. Attempting Cloud STT...")
            try:
                success, full_text, status_code, err_detail = _transcribe_elevenlabs(eleven_key, video_file, subtitle_file, language_mode)
                if success:
                    print("  -> ElevenLabs transcription complete.")
                    return True, full_text
                else:
                    print(f"  -> ElevenLabs transcription failed (HTTP {status_code}): {err_detail}. Falling back to faster-whisper.")
            except Exception as e:
                print(f"  -> ElevenLabs request error: {e}. Falling back to faster-whisper.")

        from faster_whisper import WhisperModel
        print(f"Loading and transcribing with model '{model_size}'...")
        model = WhisperModel(model_size, device="cpu", compute_type="int8")
        
        # Configure language and initial prompt for code-switching
        kwargs = {}
        if language_mode == "mixed":
            kwargs["language"] = None
            kwargs["initial_prompt"] = "Berikut adalah transkripsi podcast campuran Bahasa Indonesia dan English yang akurat."
        elif language_mode == "id":
            kwargs["language"] = "id"
        elif language_mode == "en":
            kwargs["language"] = "en"
            
        segments, info = model.transcribe(video_file, **kwargs)
        
        full_text = ""
        with open(subtitle_file, "w", encoding="utf-8") as f:
            for i, segment in enumerate(segments, start=1):
                start_time = format_timestamp(segment.start)
                end_time = format_timestamp(segment.end)
                text = segment.text.strip()
                
                f.write(f"{i}\n")
                f.write(f"{start_time} --> {end_time}\n")
                f.write(f"{text}\n\n")
                
                full_text += text + " "
                
        return True, full_text.strip()
    except Exception as e:
        print(f"Failed to generate subtitle: {e}")
        return False, ""

def burn_subtitle(video_file, subtitle_file, output_file, style_str=None):
    if style_str is None:
        style_str = "FontName=Arial,FontSize=12,Bold=1,PrimaryColour=&HFFFFFF,OutlineColour=&H000000,BorderStyle=1,Outline=2,Shadow=1,MarginV=100"
    
    abs_subtitle_path = os.path.abspath(subtitle_file)
    subtitle_path = abs_subtitle_path.replace("\\", "/").replace(":", "\\:")
    
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", video_file,
        "-vf", f"subtitles='{subtitle_path}':force_style='{style_str}'",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        "-c:a", "copy",
        output_file
    ]
    try:
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return True
    except subprocess.CalledProcessError as e:
        print(f"Subtitle burn failed: {e.stderr}")
        return False
