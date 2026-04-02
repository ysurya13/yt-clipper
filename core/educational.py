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


def generate_social_media_metadata(transcript: str, language: str = "en", video_context: str = "") -> dict:
    """Generate viral Title and Caption based on the transcript using OpenAI/DeepSeek."""
    if not (transcript.strip() or video_context.strip()):
        return {
            "title": "Viral Hook!" if language == "en" else "Video Viral!",
            "caption": "Check out this amazing short! #shorts #viral" if language == "en" else "Tonton video singkat ini! #shorts #viral"
        }

    if language == "id":
        prompt = (
            "Anda adalah admin media sosial (TikTok, Instagram, YouTube Shorts) yang ahli membuat video viral. "
            "Baca konteks video YouTube asli dan transkrip cuplikan pendek ini lalu buatkan:\n"
            "1. 'title': Judul sangat menarik bergaya clickbait wajar yang relevan (Maks 10 kata) lengkapi dengan hashtag relevan.\n"
            "2. 'caption': Caption yang menarik berdasarkan *video context* dicampur *clip transcript*, lengkapi dengan 3-5 hashtag.\n"
            "Keluarkan respons dalam format JSON murni dengan persis dua kunci yaitu 'title' dan 'caption'.\n\n"
            f"Konteks Video Asli:\n{video_context}\n\nTranskrip Cuplikan:\n{transcript}"
        )
    else:
        prompt = (
            "You are an expert Social Media Manager for TikTok, Instagram Reels, and YouTube Shorts. "
            "Using the original YouTube video context and this specific short clip transcript, generate:\n"
            "1. 'title': A highly engaging, viral-style title tightly related to the context (Max 10 words) with relevant hashtag\n"
            "2. 'caption': A short engaging caption driving curiosity based on the original video context and clip transcript, including 3-5 relevant hashtags.\n"
            "Output the response in strict JSON format containing exactly two keys: 'title' and 'caption'.\n\n"
            f"Original Video Context:\n{video_context}\n\nClip Transcript:\n{transcript}"
        )

    content = _call_ai(prompt, response_format="json_object", max_tokens=400)
    if content:
        try:
            return json.loads(content)
        except Exception as e:
            print(f"Error parsing AI response: {e}")

    return {
        "title": "Viral Hook!" if language == "en" else "Video Viral!",
        "caption": "Check out this amazing short! #shorts #viral" if language == "en" else "Tonton video singkat ini! #shorts #viral"
    }


def generate_educational_hook(transcript: str, language: str = "en", video_context: str = "") -> dict:
    """Generate a Curiosity-driven hook (Visual Cue + TTS Script) using AI."""
    fallback = {
        "visual_cue": "THE SECRET REVEALED" if language == "en" else "RAHASIA TERBONGKAR",
        "tts_hook": "Here is why this specific moment changed everything." if language == "en" else "Inilah alasan kenapa momen ini mengubah segalanya."
    }

    if language == "id":
        prompt = (
            "Anda adalah editor YouTube Shorts viral. Bacalah transkrip berikut.\n"
            "Tugas: Buat 'Visual Cue' dan 'TTS Hook' yang membuka 'Information Gap' (Curiosity).\n"
            "Visual Cue: 2-4 kata besar, sangat clickbait, menantang rasa ingin tahu (contoh: 'RAHASIA TERSEMBUNYI', 'JANGAN SKIP INI').\n"
            "TTS Hook: 1 kalimat (8-12 kata) yang membuat penonton harus menonton sampai habis untuk tahu jawabannya.\n"
            "Jangan meringkas; buatlah mereka bertanya-tanya.\n\n"
            "Format JSON: { \"visual_cue\": \"...\", \"tts_hook\": \"...\" }\n\n"
            f"Transkrip:\n{transcript}"
        )
    else:
        prompt = (
            "You are a viral YouTube Shorts editor expert at psychological hooks.\n"
            "Task: Create a 'Visual Cue' and a 'TTS Hook' that opens an 'Information Gap'.\n"
            "Visual Cue: 2-4 punchy, bold words for a screen title (e.g., 'THE HIDDEN TRUTH', 'WATCH UNTIL END').\n"
            "TTS Hook: 1 sentence (8-12 words) that creates high curiosity or a challenge.\n"
            "Example transformation: 'Joe Rogan talks about aliens' -> 'Why Joe Rogan is terrified of this specific planet.'\n"
            "Do NOT summarize; open a question in the viewer's mind.\n\n"
            "Format JSON: { \"visual_cue\": \"...\", \"tts_hook\": \"...\" }\n\n"
            f"Transcript:\n{transcript}"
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



async def _generate_tts_with_boundaries(text: str, voice: str, audio_path: str):
    """Generate TTS audio and collect word-boundary events for kinetic captions."""
    communicate = edge_tts.Communicate(text, voice)
    submaker = edge_tts.SubMaker()
    with open(audio_path, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                submaker.feed(chunk)
    return submaker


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
    language: str,
) -> None:
    """
    Write an ASS subtitle file implementing high-visibility viral hooks:
    
    Layer 0 - Visual Cue title (Static bold hook in the middle, yellow, with box).
    Layer 1 - Kinetic captions (Word-by-word at the bottom, cyan, with box).
    """
    COLOR_YELLOW       = "&H0000FFFF"
    COLOR_CYAN         = "&H00FFFF00"
    COLOR_WHITE        = "&H00FFFFFF"
    COLOR_BLACK_BOX    = "&H90000000"  # ~56% opaque black

    end_ass = _seconds_to_ass_time(duration)

    with open(ass_path, "w", encoding="utf-8") as f:
        f.write("[Script Info]\nScriptType: v4.00+\nPlayResX: 720\nPlayResY: 1280\nScaledBorderAndShadow: yes\n\n")
        f.write("[V4+ Styles]\n")
        f.write("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n")
        
        # Title Style: Maroon text on Opaque Yellow Box (BorderStyle=3), Middle-Center (Alignment=5)
        # Bigger font (72), bigger container (Outline=10 for padding)
        f.write(f"Style: Title,Arial Black,72,&H00000080,&H000000FF,&H00000000,&H0000FFFF,1,0,0,0,100,100,2,0,3,10,1,5,40,40,0,1\n")
        # Kinetic Style: Cyan, Bold, Opaque Box, Bottom-Center (Alignment=2)
        f.write(f"Style: Kinetic,Arial Black,40,{COLOR_CYAN},&H0000FFFF,&H00000000,{COLOR_BLACK_BOX},1,0,0,0,100,100,0,0,3,2,1,2,50,50,150,1\n\n")

        f.write("[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
        
        # Static Title (Visual Cue)
        f.write(f"Dialogue: 0,0:00:00.00,{end_ass},Title,,0,0,0,,{visual_cue}\n")
        
        # Kinetic Captions
        for i, word in enumerate(word_list):
            st = _seconds_to_ass_time(word["start"])
            et = _seconds_to_ass_time(word["end"])
            f.write(f"Dialogue: 1,{st},{et},Kinetic,,0,0,0,,{word['text'].upper()}\n")


def generate_intro_video(
    hook_data: dict,
    index: int,
    language: str = "en",
    source_video_path: str = None,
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
    voice = "id-ID-ArdiNeural" if language == "id" else "en-US-ChristopherNeural"
    try:
        submaker = _run_async(_generate_tts_with_boundaries(tts_hook, voice, audio_file))
    except Exception as e:
        print(f"[intro {index}] TTS failed: {e}")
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
        filter_v = "eq=brightness=0.12:contrast=1.15:saturation=1.1,format=yuv420p"
        audio_map = "[0:a]volume=0.15[a_bg]; [1:a]volume=1.0[a_voice]; [a_bg][a_voice]amix=inputs=2:duration=first"
    else:
        video_input = ["-f", "lavfi", "-i", f"color=c=#0f172a:s=720x1280:d={total_dur}"]
        filter_v = "format=yuv420p"
        audio_map = "1:a:0"

    # Step 3: Subtitles
    srt_content = submaker.get_srt()
    word_list   = _parse_srt_to_word_list(srt_content)
    _build_ass_subtitles(visual_cue, word_list, duration, intro_ass, language)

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
            refined = data.get("segments", data.get("clips", data.get("shorts", data)))
            if isinstance(refined, list):
                refined.sort(key=lambda x: x.get("score", 0), reverse=True)
                return refined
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