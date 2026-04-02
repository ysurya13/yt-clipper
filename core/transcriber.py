import os
import subprocess

def format_timestamp(seconds):
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds % 1) * 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"

def format_timestamp_ass(seconds):
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = seconds % 60
    # ASS uses centiseconds (1/100th of a sec)
    return f"{hours}:{minutes:02d}:{secs:05.2f}"

def _transcribe_elevenlabs(api_key, video_file, subtitle_file, language_mode):
    import requests

    url = "https://api.elevenlabs.io/v1/speech-to-text"
    headers = {"xi-api-key": api_key}
    
    data = {"model_id": "scribe_v2"}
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
            if len(current_chunk) >= 3: # 3 words per line as requested
                chunks.append(current_chunk)
                current_chunk = []
                
    if current_chunk:
        chunks.append(current_chunk)
        
    with open(subtitle_file, "w", encoding="utf-8") as f:
        # ASS Header
        f.write("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nScaledBorderAndShadow: yes\n\n")
        f.write("[V4+ Styles]\n")
        f.write("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n")
        # Primary: Yellow (&H0000FFFF), Secondary: White (&H00FFFFFF), MarginV: 350 (Optimized for mobile visibility)
        f.write("Style: Default,Arial,60,&H0000FFFF,&H00FFFFFF,&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,3,1,2,50,50,350,1\n\n")
        f.write("[Events]\n")
        f.write("Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
        
        for chunk in chunks:
            st = chunk[0]["start"]
            et = chunk[-1]["end"]
            
            # Format text as Karaoke
            elements = []
            for w in chunk:
                dur_cs = int((w["end"] - w["start"]) * 100)
                elements.append(f"{{\\kf{dur_cs}}}{w['text'].upper().strip()} ")
            
            karaoke_text = "".join(elements).strip()
            f.write(f"Dialogue: 0,{format_timestamp_ass(st)},{format_timestamp_ass(et)},Default,,0,0,0,,{karaoke_text}\n")
            
    return True, full_text.strip(), 200, None

def generate_subtitle(model_size, video_file, subtitle_file, language_mode="id"):
    try:
        from dotenv import load_dotenv
        load_dotenv(override=True)
        
        # 1. Gather all ElevenLabs API Keys (Primary + Numbered fallbacks)
        eleven_keys = []
        primary_key = os.getenv("ELEVENLABS_API_KEY")
        if primary_key:
            eleven_keys.append(primary_key)
        
        # Look for numbered fallbacks: ELEVENLABS_API_KEY_1, _2, etc.
        fallbacks = []
        for k, v in os.environ.items():
            if k.startswith("ELEVENLABS_API_KEY_") and v:
                suffix = k.replace("ELEVENLABS_API_KEY_", "")
                try:
                    fallbacks.append((int(suffix), v))
                except ValueError:
                    fallbacks.append((999, v))
        
        fallbacks.sort(key=lambda x: x[0])
        for _, val in fallbacks:
            if val not in eleven_keys:
                eleven_keys.append(val)

        # 2. Attempt ElevenLabs Transcription with fallbacks
        if eleven_keys:
            print(f"Found {len(eleven_keys)} ElevenLabs API Key(s). Attempting Cloud STT...")
            for i, key in enumerate(eleven_keys):
                key_label = f"Key {i+1}" if i > 0 else "Primary Key"
                print(f"  -> Trying ElevenLabs API ({key_label})...")
                try:
                    success, full_text, status_code, err_detail = _transcribe_elevenlabs(key, video_file, subtitle_file, language_mode)
                    if success:
                        print(f"  ✅ ElevenLabs transcription complete ({key_label}).")
                        return True, full_text
                    else:
                        print(f"  ⚠️  ElevenLabs {key_label} failed (HTTP {status_code}): {err_detail}.")
                        if i < len(eleven_keys) - 1:
                            print("     Switching to next available key...")
                        else:
                            print("     All ElevenLabs keys exhausted.")
                except Exception as e:
                    print(f"  ❌ ElevenLabs request error ({key_label}): {e}")
                    if i < len(eleven_keys) - 1:
                        print("     Switching to next available key...")

        # 3. Final Fallback to Faster-Whisper
        print("Falling back to local faster-whisper model.")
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
            
        # Get word-level segments
        segments, info = model.transcribe(video_file, word_timestamps=True, **kwargs)
        
        all_words = []
        full_text = ""
        for segment in segments:
            full_text += segment.text.strip() + " "
            if segment.words:
                for w in segment.words:
                    all_words.append({"start": w.start, "end": w.end, "text": w.word})

        chunks = []
        current_chunk = []
        for w in all_words:
            current_chunk.append(w)
            if len(current_chunk) >= 3:
                chunks.append(current_chunk)
                current_chunk = []
        if current_chunk:
            chunks.append(current_chunk)

        with open(subtitle_file, "w", encoding="utf-8") as f:
            # ASS Header
            f.write("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nScaledBorderAndShadow: yes\n\n")
            f.write("[V4+ Styles]\n")
            f.write("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n")
            # Primary: Yellow (&H0000FFFF), Secondary: White (&H00FFFFFF), MarginV: 400 (Optimized for mobile visibility)
            f.write("Style: Default,Arial,60,&H0000FFFF,&H00FFFFFF,&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,3,1,2,50,50,400,1\n\n")
            f.write("[Events]\n")
            f.write("Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
            
            for chunk in chunks:
                st = chunk[0]["start"]
                et = chunk[-1]["end"]
                
                # Format text as Karaoke
                elements = []
                for w in chunk:
                    dur_cs = int((w["end"] - w["start"]) * 100)
                    # Whisper words sometimes have leading spaces
                    word_clean = w['text'].upper().strip()
                    elements.append(f"{{\\kf{dur_cs}}}{word_clean} ")
                
                karaoke_text = "".join(elements).strip()
                f.write(f"Dialogue: 0,{format_timestamp_ass(st)},{format_timestamp_ass(et)},Default,,0,0,0,,{karaoke_text}\n")
                
        return True, full_text.strip()
    except Exception as e:
        print(f"Failed to generate subtitle: {e}")
        return False, ""

def burn_subtitle(video_file, subtitle_file, output_file, style_str=None):
    if style_str is None:
        # Since we use ASS with headers, we don't need force_style as much, 
        # but we'll leave it as an option.
        style_str = ""
    
    abs_subtitle_path = os.path.abspath(subtitle_file)
    subtitle_path = abs_subtitle_path.replace("\\", "/").replace(":", "\\:")
    
    vf_sub = f"subtitles='{subtitle_path}'"
    if style_str:
        vf_sub += f":force_style='{style_str}'"

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", video_file,
        "-vf", vf_sub,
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
