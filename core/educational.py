import os
import asyncio
import json
import subprocess
from openai import OpenAI
from dotenv import load_dotenv
import edge_tts

load_dotenv(override=True)

def _call_ai(prompt: str, response_format: str = None, max_tokens: int = 400, temperature: float = 0.7) -> str:
    """Unified helper to call AI with fallback from OpenAI (gpt-4o) to DeepSeek (deepseek-chat)."""
    from openai import OpenAI

    openai_key = os.getenv("OPENAI_API_KEY")
    deepseek_key = os.getenv("DEEPSEEK_API_KEY")

    # 1. Try OpenAI
    if openai_key:
        try:
            client = OpenAI(api_key=openai_key)
            kwargs = {
                "model": "gpt-4o",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
            if response_format == "json_object":
                kwargs["response_format"] = {"type": "json_object"}
            response = client.chat.completions.create(**kwargs)
            return response.choices[0].message.content
        except Exception as e:
            print(f"OpenAI call failed (likely credit/invalid key), falling back to DeepSeek: {e}")

    # 2. Fallback to DeepSeek
    if deepseek_key:
        try:
            client = OpenAI(api_key=deepseek_key, base_url="https://api.deepseek.com")
            kwargs = {
                "model": "deepseek-chat",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
            if response_format == "json_object":
                kwargs["response_format"] = {"type": "json_object"}
            response = client.chat.completions.create(**kwargs)
            return response.choices[0].message.content
        except Exception as e:
            print(f"DeepSeek call failed: {e}")

    return None


def generate_social_media_metadata(transcript: str, language: str = "en", video_context: str = "", topic_summary: str = "") -> dict:
    """Generate viral Title and Caption based on the transcript and specific topic summary."""
    fallback = {
        "title": "Viral Hook!" if language == "en" else "Video Viral!",
        "caption": "Check out this amazing short! #shorts #viral" if language == "en" else "Tonton video singkat ini! #shorts #viral"
    }

    if not (transcript.strip() or video_context.strip() or topic_summary.strip()):
        return fallback

    if language == "id":
        prompt = (
            "Anda adalah ahli strategi konten TikTok dan Instagram Reels. Bacalah konteks video, transkrip klip, dan rangkuman topik di bawah.\n\n"
            "Tugas: Buat Judul dan Caption yang sangat menarik.\n"
            "Strategi: Utamakan 'Topic Summary' sebagai inti dari apa yang dibahas dalam klip ini.\n"
            "1. 'title': Judul clickbait berkelas (Maks 10 kata) + 1-2 hashtag relevan. Soroti hal paling menarik dari Topik Klip. JANGAN GUNAKAN KATA 'TITLE'.\n"
            "2. 'caption': Deskripsi singkat yang membangun rasa ingin tahu berdasarkan Topik Klip tersebut + 3-5 hashtag.\n\n"
            "Gunakan info spesifik agar relevan. JANGAN memberikan jawaban umum.\n\n"
            f"Topik Klip (UTAMA):\n{topic_summary}\n\n"
            f"Konteks Video Asli (Latar Belakang):\n{video_context}\n\n"
            f"Transkrip Cuplikan (Detail):\n{transcript}\n\n"
            "Keluarkan respons dalam format JSON murni: { \"title\": \"...\", \"caption\": \"...\" }"
        )
    else:
        prompt = (
            "You are a professional Social Media Content Strategist. Analyze the video context, transcript, and clip topic below.\n\n"
            "Task: Generate a viral Title and Caption.\n"
            "Strategy: Prioritize the 'Topic Summary' as the core essence of this specific clip.\n"
            "1. 'title': A high-engagement, click-worthy title (Max 10 words) including 1-2 hashtags. Focus on the value identified in the Clip Topic. DO NOT USE THE WORD 'TITLE'.\n"
            "2. 'caption': A curiosity-driven description based on the specific Clip Topic content + 3-5 hashtags.\n\n"
            "Be hyper-specific. Avoid generic responses.\n\n"
            f"Clip Topic (PRIMARY FOCUS):\n{topic_summary}\n\n"
            f"Original Video Context (Background):\n{video_context}\n\n"
            f"Clip Transcript (Details):\n{transcript}\n\n"
            "Output the response in strict JSON format: { \"title\": \"...\", \"caption\": \"...\" }"
        )

    content = _call_ai(prompt, response_format="json_object", max_tokens=400)
    if content:
        try:
            data = json.loads(content)
            # Case-insensitive key matching + cleaning generic lazy responses
            result = {}
            for k, v in data.items():
                if k.lower() == "title": result["title"] = v
                if k.lower() == "caption": result["caption"] = v
            
            # If AI is lazy and returns "title" or something too short, use fallback title
            final_title = result.get("title", "").strip()
            if not final_title or final_title.lower() == "title" or len(final_title) < 3:
                result["title"] = fallback["title"]
            
            if "caption" not in result:
                result["caption"] = fallback["caption"]
                
            return result
        except Exception as e:
            print(f"Error parsing AI metadata response: {e}")

    return fallback


def generate_educational_hook(transcript: str, language: str = "en", video_context: str = "", topic_summary: str = "") -> dict:
    """Generate a Curiosity-driven hook (Visual Cue + TTS Script) using AI and specific clip topic context."""
    fallback = {
        "visual_cue": "THE SECRET REVEALED" if language == "en" else "RAHASIA TERBONGKAR",
        "tts_hook": "Here is why this specific moment changed everything." if language == "en" else "Inilah alasan kenapa momen ini mengubah segalanya."
    }

    if language == "id":
        prompt = (
            "Anda adalah editor YouTube Shorts viral tingkat dunia. Bacalah transkrip klip, konteks video, dan rangkuman topik klip di bawah ini.\n\n"
            "Tugas: Buat 'Visual Cue' dan 'TTS Hook' yang MEMAKSA penonton berhenti scrolling (Stop the scroll!).\n"
            "Strategi Utama: Hubungkan langsung dengan 'Topik Klip'. Gunakan 'Information Gap'.\n\n"
            "Visual Cue (Teks di Layar):\n"
            "- 3-6 kata besar, sangat bold.\n"
            "- Harus spesifik berdasarkan 'Topik Klip'! (contoh: 'TRIK [TOPIK]', '[NAMA] MEMBONGKAR [SESUATU]', 'SALAH BESAR!').\n\n"
            "TTS Hook (Suara Narasi):\n"
            "- 1 kalimat (8-12 kata) yang membuat penonton harus menonton sampai habis.\n"
            "- Mulailah dengan pemicu emosi yang berkaitan dengan rangkuman topik tersebut.\n\n"
            f"Topik Klip (FOKUS UTAMA):\n{topic_summary}\n\n"
            f"Konteks Video Asli (Latar Belakang):\n{video_context}\n\n"
            f"Transkrip Klip (Detail Isi):\n{transcript}\n\n"
            "Format JSON: { \"visual_cue\": \"...\", \"tts_hook\": \"...\" }"
        )
    else:
        prompt = (
            "You are a world-class viral YouTube Shorts editor. Read the transcript, video context, and clip topic below.\n\n"
            "Task: Create a 'Visual Cue' and a 'TTS Hook' that FORCES the viewer to stop scrolling (Stop the scroll!).\n"
            "Primary Strategy: Align perfectly with the provided 'Clip Topic'. Use the 'Information Gap' strategy.\n\n"
            "Visual Cue (On-screen Text):\n"
            "- 3-6 punchy, bold words.\n"
            "- Be hyper-specific using keywords from the 'Clip Topic' (e.g., '[TOPIC] REVEALED', 'WHY [NAME] DID THIS', 'THE [TOPIC] TRAP').\n\n"
            "TTS Hook (Narration Script):\n"
            "- 1 sentence (8-12 words) that creates high stakes or curiosity specifically about this topic.\n\n"
            f"Clip Topic (PRIMARY FOCUS):\n{topic_summary}\n\n"
            f"Original Video Context (Background):\n{video_context}\n\n"
            f"Clip Transcript (Details):\n{transcript}\n\n"
            "Format JSON: { \"visual_cue\": \"...\", \"tts_hook\": \"...\" }"
        )

    content = _call_ai(prompt, response_format="json_object", max_tokens=150)
    if content:
        try:
            return json.loads(content)
        except Exception as e:
            print(f"Error parsing hook AI response: {e}")

    return fallback


def _cleanup(*paths: str) -> None:
    """Silently remove any number of temp file paths."""
    for p in paths:
        try:
            if p and os.path.exists(p):
                os.remove(p)
        except OSError:
            pass



def _get_elevenlabs_keys() -> list:
    """Gather ElevenLabs key dedicated for TTS only."""
    keys = []
    tts_key = os.getenv("ELEVENLABS_API_TTS")
    if tts_key:
        keys.append(tts_key)
    return keys


def _get_elevenlabs_male_voice(api_key: str) -> str:
    """Fetch the first male voice ID available from ElevenLabs, prioritizing a specific ID."""
    import requests
    url = "https://api.elevenlabs.io/v1/voices"
    headers = {"xi-api-key": api_key}
    
    # Priority ID from user
    PRIORITY_VOICE_ID = "plgKUYgnlZ1DCNh54DwJ"
    
    try:
        response = requests.get(url, headers=headers)
        if response.status_code == 200:
            voices = response.json().get("voices", [])
            
            # Priority 0: Check if our preferred voice is available
            for v in voices:
                if v.get("voice_id") == PRIORITY_VOICE_ID:
                    return PRIORITY_VOICE_ID
            
            # Priority 1: Other male voice
            for v in voices:
                if v.get("labels", {}).get("gender") == "male":
                    return v["voice_id"]
            
            # Priority 2: Any available voice
            if voices:
                return voices[0]["voice_id"]
    except Exception as e:
        print(f"Failed to fetch ElevenLabs voices: {e}")
        pass

    return PRIORITY_VOICE_ID  # Still try the priority ID as ultimate fallback


async def _generate_tts_elevenlabs(text: str, voice_id: str, api_key: str, audio_path: str) -> tuple:
    """Generate TTS via ElevenLabs with word-level timestamps. Returns (word_list, error_msg)."""
    import requests
    import base64
    
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps"
    headers = {"xi-api-key": api_key, "Content-Type": "application/json"}
    payload = {
        "text": text,
        "model_id": "eleven_flash_v2_5",
        "voice_settings": {"stability": 0.5, "similarity_boost": 0.75}
    }
    
    try:
        response = requests.post(url, json=payload, headers=headers)
        if response.status_code != 200:
            return [], response.text
            
        res_json = response.json()
        audio_data = base64.b64decode(res_json["audio_base64"])
        with open(audio_path, "wb") as f:
            f.write(audio_data)
            
        # Parse alignment (character-level) into word-level
        alignment = res_json.get("alignment", {})
        chars = alignment.get("characters", [])
        starts = alignment.get("character_start_times_seconds", [])
        ends = alignment.get("character_end_times_seconds", [])
        
        word_list = []
        current_word = ""
        word_start = 0
        
        for i, char in enumerate(chars):
            if current_word == "":
                word_start = starts[i]
            
            if char.strip() == "": # space or separator
                if current_word:
                    word_list.append({
                        "text": current_word,
                        "start": word_start,
                        "end": ends[i-1] if i > 0 else starts[i]
                    })
                    current_word = ""
            else:
                current_word += char
        
        # Last word
        if current_word:
            word_list.append({
                "text": current_word,
                "start": word_start,
                "end": ends[-1]
            })
            
        return word_list, None
    except Exception as e:
        return [], str(e)


async def _generate_tts_edge(text: str, voice: str, audio_path: str) -> list:
    """Generate TTS audio and collect word-boundary events for kinetic captions using edge-tts."""
    try:
        communicate = edge_tts.Communicate(text, voice)
        submaker = edge_tts.SubMaker()
        with open(audio_path, "wb") as f:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    submaker.feed(chunk)
        
        # Return as flat word list
        srt_content = submaker.get_srt()
        if srt_content.strip():
            return _parse_srt_to_word_list(srt_content)
            
        # Fallback: If no word boundaries, create a rough uniform list
        if os.path.exists(audio_path) and os.path.getsize(audio_path) > 0:
            print(f"  ⚠️  edge-tts WordBoundary missing for voice '{voice}'. Using uniform fallback.")
            try:
                dur_raw = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", audio_path]).decode("utf-8").strip()
                duration = float(dur_raw)
            except:
                duration = 3.0
            
            words = text.split()
            if not words: return []
            time_per_word = duration / len(words)
            return [{"text": w, "start": i * time_per_word, "end": (i+1) * time_per_word} for i, w in enumerate(words)]
            
    except Exception as e:
        print(f"  ❌ edge-tts stream failed: {e}")
    
    return []


def _run_async(coro):
    """
    Run an async coroutine safely regardless of whether an event loop is running.
    Handles both plain scripts and Jupyter / async frameworks (FastAPI, etc.).
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop and loop.is_running():
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(asyncio.run, coro)
            return future.result()
    else:
        return asyncio.run(coro)


def _srt_time_to_seconds(t_str: str) -> float:
    """Convert SRT/VTT timestamp (HH:MM:SS,mmm or HH:MM:SS.mmm) to float seconds."""
    t_str = t_str.strip().replace(",", ".")
    parts = t_str.split(":")
    if len(parts) != 3:
        return 0.0
    try:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except ValueError:
        return 0.0


def _seconds_to_ass_time(total_seconds: float) -> str:
    """Convert float seconds to ASS timestamp H:MM:SS.cc (centiseconds)."""
    total_cs = int(round(total_seconds * 100))
    h  = total_cs // 360000
    m  = (total_cs % 360000) // 6000
    s  = (total_cs % 6000) // 100
    cs = total_cs % 100
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _parse_srt_to_word_list(srt_content: str) -> list:
    """
    Parse SRT content into a flat list of per-word timing dicts.

    edge-tts sometimes groups multiple words in one subtitle block.
    We split each block's words evenly across its time range so every
    word gets its own display window for true kinetic pop-up behaviour.

    Returns: [{"text": str, "start": float, "end": float}, ...]
    """
    word_list = []
    blocks = srt_content.strip().split("\n\n")

    for block in blocks:
        lines = [l.strip() for l in block.strip().split("\n") if l.strip()]
        timestamp_line = None
        text_lines = []
        for line in lines:
            if " --> " in line:
                timestamp_line = line
            elif not line.isdigit():
                text_lines.append(line)

        if not timestamp_line or not text_lines:
            continue

        parts = timestamp_line.split(" --> ")
        if len(parts) != 2:
            continue

        block_start = _srt_time_to_seconds(parts[0])
        block_end   = _srt_time_to_seconds(parts[1])
        # Guard against zero or negative durations from malformed SRT
        block_dur = max(block_end - block_start, 0.05)

        words = " ".join(text_lines).split()
        if not words:
            continue

        time_per_word = block_dur / len(words)
        for i, word in enumerate(words):
            word_list.append({
                "text":  word,
                "start": block_start + i * time_per_word,
                "end":   block_start + (i + 1) * time_per_word,
            })

    return word_list

def _build_ass_subtitles(
    visual_cue: str,
    word_list: list,
    duration: float,
    ass_path: str,
    style_config: dict,
) -> None:
    """
    Write an ASS subtitle file implementing viral hooks using style_utils.
    """
    from core.style_utils import generate_ass_header, generate_kinetic_events, format_ass_time
    
    header = generate_ass_header(style_config, style_name="Kinetic")
    subtitle_style = style_config.get("subtitleStyle", "popup")
    
    with open(ass_path, "w", encoding="utf-8") as f:
        f.write(header)
        
        # Title (Hook)
        from core.style_utils import get_ass_alignment
        t_v = style_config.get("titleVertical", "middle")
        t_h = style_config.get("titleHorizontal", "center")
        if "titlePosition" in style_config and ("titleVertical" not in style_config):
             t_v = style_config["titlePosition"]
        t_align = get_ass_alignment(t_v, t_h)
        
        end_ass = format_ass_time(duration)
        f.write(f"Dialogue: 1,0:00:00.00,{end_ass},Title,,0,0,0,,{{\\an{t_align}}}{visual_cue}\n")
        
        # Kinetic captions
        kinetic_events = generate_kinetic_events(word_list, style_name="Kinetic", effect_type=subtitle_style, style_config=style_config)
        for ev in kinetic_events:
            f.write(ev + "\n")


def generate_intro_video(
    hook_data: dict,
    index: int,
    language: str = "en",
    source_video_path: str = None,
    theme_config: dict = None,
) -> str:
    """
    Generate the overhaul intro video:
    1. Snippet of cropped video (brightened).
    2. Ducked original audio + AI hook audio.
    3. Bold hook text with background container.
    """
    if isinstance(hook_data, str):
        visual_cue = "WATCH THIS" if language == "en" else "LIHAT INI"
        tts_hook   = hook_data
    else:
        visual_cue = hook_data.get("visual_cue", "WATCH THIS").upper()
        tts_hook   = hook_data.get("tts_hook", "")

    audio_file  = f"temp_hook_{index}.mp3"
    intro_raw   = f"temp_intro_raw_{index}.mp4"
    intro_final = f"temp_intro_{index}.mp4"
    intro_ass   = f"temp_hook_{index}.ass"

    # Step 1: TTS
    word_list = []
    eleven_keys = _get_elevenlabs_keys()
    
    if eleven_keys:
        key = eleven_keys[0] # Only use the first one (ELEVENLABS_API_TTS)
        print(f"[intro {index}] Attempting hook generation via ElevenLabs (ELEVENLABS_API_TTS)...")
        
        # Using the specific voice ID requested by the user or finding available male voice
        # Using theme voice if provided
        voice_id = theme_config.get("voiceId") if theme_config else None
        if not voice_id:
            voice_id = _get_elevenlabs_male_voice(key)
        print(f"[intro {index}]   -> Using voice '{voice_id}'...")
        
        word_list, error_msg = _run_async(_generate_tts_elevenlabs(tts_hook, voice_id, key, audio_file))
        if word_list and os.path.exists(audio_file) and os.path.getsize(audio_file) > 0:
            print(f"[intro {index}]   ✅ TTS generated successfully via ElevenLabs.")
        else:
            print(f"[intro {index}]   ⚠️  ElevenLabs failed: {error_msg}")
            print(f"[intro {index}]   Switching immediately to edge-tts.")
    
    # Fallback to edge-tts
    if not word_list:
        print(f"[intro {index}] Falling back to edge-tts...")
        voice_edge = "id-ID-ArdiNeural" if language == "id" else "en-US-ChristopherNeural"
        word_list = _run_async(_generate_tts_edge(tts_hook, voice_edge, audio_file))

    if not word_list or not os.path.exists(audio_file):
        print(f"[intro {index}] TTS generation failed entirely.")
        return None

    duration = 4.0
    try:
        dur_raw = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", audio_file]).decode("utf-8").strip()
        duration = float(dur_raw)
    except:
        pass
    total_dur = duration + 0.3

    # Step 2: Background Selection & Filter
    # We use source_video_path as the background if it exists (now it's vertical cropped clip)
    if source_video_path and os.path.exists(source_video_path):
        video_input = ["-ss", "0", "-t", str(total_dur), "-i", source_video_path]
        # Filter: Brighten and slight Contrast boost
        filter_v = "eq=brightness=0.05:contrast=1.15:saturation=1.1,format=yuv420p"
        audio_map = "[0:a]volume=0.25[a_bg]; [1:a]volume=2.5[a_voice]; [a_bg][a_voice]amix=inputs=2:duration=first,volume=1.8"
    else:
        video_input = ["-f", "lavfi", "-i", f"color=c=#0f172a:s=720x1280:d={total_dur}"]
        filter_v = "format=yuv420p"
        audio_map = "[1:a]volume=2.0[a]"

    _build_ass_subtitles(visual_cue, word_list, duration, intro_ass, theme_config or {})

    # Step 4: Final Render (Combine and Burn)
    abs_ass = os.path.abspath(intro_ass).replace("\\", "/").replace(":", "\\:")
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        *video_input,
        "-i", audio_file,
        "-filter_complex", f"[0:v]{filter_v},ass='{abs_ass}'[v]; {audio_map}[a]",
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        "-c:a", "aac", "-b:a", "192k",
        "-t", str(total_dur),
        intro_final
    ]
    
    try:
        subprocess.run(cmd, check=True)
    except Exception as e:
        print(f"[intro {index}] Final render failed: {e}")
        # Final fallback: just try to copy the audio if possible or return None
        return None

    _cleanup(audio_file, intro_ass)
    return intro_final


def refine_segments_semantically(
    transcript: list,
    heatmap_results: list,
    language: str = "en",
    max_duration: int = 60,
) -> list:
    """Refine heatmap segments using the transcript and GPT-4o/DeepSeek to ensure complete topics."""
    if not transcript:
        return heatmap_results

    transcript_text = ""
    for entry in transcript:
        transcript_text += f"[{int(entry['start'])}] {entry['text']}\n"
    transcript_text = transcript_text[:50000]

    heatmap_str = json.dumps(
        [{"start": h["start"], "score": h["score"]} for h in heatmap_results]
    )

    if language == "id":
        if not heatmap_results:
            task_description = (
                "VIDEO INI TIDAK MEMILIKI DATA HEATMAP. Tugas Anda adalah memindai seluruh transkrip dan "
                "mengidentifikasi 3-8 cuplikan (Shorts) yang mengandung topik, nasihat, atau momen paling menarik dan berdiri sendiri."
            )
            heatmap_instruction = ""
        else:
            task_description = "Tugas Anda adalah mencari cuplikan video terbaik (Topic Clipping) di sekitar area heatmap tertinggi."
            heatmap_instruction = f"Bantu saya menyesuaikan segmentasi di dekat heatmap peaks ini:\n{heatmap_str}\n\n"

        prompt = (
            "Anda adalah editor YouTube Shorts ahli yang memahami Bahasa Indonesia.\n"
            f"{task_description}\n\n"
            "Kriteria Cuplikan:\n"
            "1. Memiliki durasi 30 - 90 detik.\n"
            "2. DIMULAI pada awal kalimat yang menarik (Viral Hook).\n"
            "3. BERAKHIR pada akhir kalimat yang tuntas atau setelah sebuah poin selesai.\n"
            "4. Pastikan cuplikan tersebut adalah satu kesatuan topik yang lengkap (Complete Topic).\n\n"
            f"Transkrip:\n{transcript_text}\n\n"
            f"{heatmap_instruction}"
            "Keluarkan respons dalam format JSON murni: list of objects dengan kunci 'start', 'duration', 'score', dan 'topic_summary'."
        )
    else:
        if not heatmap_results:
            task_description = (
                "THIS VIDEO HAS NO HEATMAP DATA. Your task is to scan the transcript and identify 3-8 "
                "standalone snippets (Shorts) that contain the most engaging, educational, or punchy topics."
            )
            heatmap_instruction = ""
        else:
            task_description = "Identify the best video segments (Topic Clipping) that are located near or encompass the highest heatmap peaks."
            heatmap_instruction = f"Heatmap Peaks for reference:\n{heatmap_str}\n\n"

        prompt = (
            "You are an expert YouTube Shorts and TikTok editor.\n"
            f"{task_description}\n\n"
            "Criteria:\n"
            "1. Duration: 30 - 90 seconds.\n"
            "2. START at the beginning of a sentence/hook.\n"
            "3. END at a natural logical conclusion (must be a coherent complete topic).\n\n"
            f"Transcript:\n{transcript_text}\n\n"
            f"{heatmap_instruction}"
            "Output the response in strict JSON format as a list of objects with keys: 'start', 'duration', 'score', and 'topic_summary'."
        )

    content = _call_ai(prompt, response_format="json_object", max_tokens=2000)
    if content:
        try:
            data = json.loads(content)
            # Use specific key "segments" if it exists, otherwise fallback to any lists
            refined = data.get("segments", data.get("clips", data.get("shorts", data)))
            if isinstance(refined, list):
                sanitized = []
                # Helper to convert "00:01:23" or similar into float seconds
                def to_float(val):
                    if isinstance(val, (int, float)): return float(val)
                    if not isinstance(val, str): return 0.0
                    if ":" in val:
                        parts = val.split(":")
                        try:
                            if len(parts) == 2: return int(parts[0])*60 + float(parts[1])
                            if len(parts) == 3: return int(parts[0])*3600 + int(parts[1])*60 + float(parts[2])
                        except: return 0.0
                    try: return float(val)
                    except: return 0.0

                for item in refined:
                    if not isinstance(item, dict): continue
                    # Handle both 'start' and 'start_time' keys
                    s = to_float(item.get("start", item.get("start_time", 0)))
                    d = to_float(item.get("duration", 60))
                    sc = to_float(item.get("score", 0.5))
                    
                    sanitized.append({
                        "start": s,
                        "duration": d,
                        "score": sc,
                        "topic_summary": item.get("topic_summary", "")
                    })
                
                sanitized.sort(key=lambda x: x.get("score", 0), reverse=True)
                return sanitized
        except Exception as e:
            print(f"Error refining segments AI: {e}")

    return heatmap_results


def concat_videos(intro_video: str, main_video: str, output_file: str) -> bool:
    """Concatenate the intro and main clip into a single 720x1280 output file."""
    print("  Concatenating educational intro at the beginning of the clip...")

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", intro_video,
        "-i", main_video,
        "-filter_complex",
        (
            "[0:v]scale=720:1280:flags=lanczos,setsar=1/1[v0]; "
            "[1:v]scale=720:1280:flags=lanczos,setsar=1/1[v1]; "
            "[0:a]aresample=48000,aformat=channel_layouts=stereo[a0]; "
            "[1:a]aresample=48000,aformat=channel_layouts=stereo[a1]; "
            "[v0][a0][v1][a1]concat=n=2:v=1:a=1[outv][outa]"
        ),
        "-map", "[outv]", "-map", "[outa]",
        "-c:v", "libx264", "-preset", "slow", "-crf", "17", "-tune", "film",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        output_file,
    ]

    try:
        subprocess.run(
            cmd, check=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        return True
    except subprocess.CalledProcessError as e:
        print(f"Concatenation failed: {e.stderr}")
        return False