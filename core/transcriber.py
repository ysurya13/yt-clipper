import os
import subprocess

def format_timestamp(seconds):
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds % 1) * 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"

def format_timestamp_ass(seconds):
    from core.style_utils import format_ass_time
    return format_ass_time(seconds)

def _transcribe_elevenlabs(api_key, video_file, subtitle_file, language_mode, theme_config=None):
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
        
    from core.style_utils import generate_ass_header, generate_kinetic_events
    
    style_config = theme_config or {}
    subtitle_style = style_config.get("subtitleStyle", "popup")
    
    with open(subtitle_file, "w", encoding="utf-8") as f:
        f.write(generate_ass_header(style_config))
        
        # Format words for kinetic events
        word_list = []
        for chunk in chunks:
            for w in chunk:
                word_list.append({"start": w["start"], "end": w["end"], "text": w["text"]})
        
        kinetic_events = generate_kinetic_events(word_list, style_name="Default", effect_type=subtitle_style, style_config=style_config)
        for ev in kinetic_events:
            f.write(ev + "\n")
            
    return True, full_text.strip(), 200, None

def generate_subtitle(model_size, video_file, subtitle_file, language_mode="id", theme_config=None):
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
                    success, full_text, status_code, err_detail = _transcribe_elevenlabs(key, video_file, subtitle_file, language_mode, theme_config)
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

        from core.style_utils import generate_ass_header, generate_kinetic_events
        style_config = theme_config or {}
        subtitle_style = style_config.get("subtitleStyle", "popup")

        with open(subtitle_file, "w", encoding="utf-8") as f:
            f.write(generate_ass_header(style_config))
            
            word_list = []
            for w in all_words:
                 word_list.append({"start": w["start"], "end": w["end"], "text": w["text"]})
            
            kinetic_events = generate_kinetic_events(word_list, style_name="Default", effect_type=subtitle_style, style_config=style_config)
            for ev in kinetic_events:
                f.write(ev + "\n")
                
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
