import os
import subprocess
import cv2
import numpy as np
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv(override=True)

def generate_social_media_metadata(transcript: str, language: str = "en", video_context: str = "") -> dict:
    """Generate viral Title and Caption based on the transcript using OpenAI."""
    api_key = os.getenv("OPENAI_API_KEY")
    # Fall back only when we have nothing useful to generate from
    if not api_key or (not transcript.strip() and not video_context.strip()):
        return {
            "title": "Viral Hook!" if language == "en" else "Video Viral!",
            "caption": "Check out this amazing short! #shorts #viral" if language == "en" else "Tonton video singkat ini! #shorts #viral"
        }

    from openai import OpenAI
    import json
    client = OpenAI(api_key=api_key)
    
    if language == "id":
        prompt = (
            "Anda adalah admin media sosial (TikTok, Instagram, YouTube Shorts) yang ahli membuat video viral. "
            "Baca konteks video YouTube asli dan transkrip cuplikan pendek ini lalu buatkan:\n"
            "1. 'title': Judul sangat menarik bergaya clickbait wajar yang relevan (Maks 10 kata) lengkapi dengan hashtag relevan.\n"
            "Contoh title: Radit baru ngeh kalau istrinya ternyata … , Om Ded: “Engga Makasih Dah”, PERKARA NAMA DEDDY DIBUAT KESAL INDRA FRIMAWAN #shorts #podcast #deddycorbuzier #indrafrimawan, katanya adu akting kok beneran sih 😭 #podcast #shortvideo, Podcast Indonesia – Kalian kalau mabuk gimana guys ❓ / #shorts #dedycorbuzier, Uus ngerjain editor nya wendi #shorts #podcast #wendicagur, Untuk Kamu yang Sedang Dikecewakan Dunia, Coba Dengerin Ini!\n"
            "2. 'caption': Caption yang menarik berdasarkan *video context* dicampur *clip transcript*, lengkapi dengan 3-5 hashtag.\n"
            "Penting: Jangan memasukkan kata 'title:' atau 'caption:' ke dalam teks hasilnya. Cukup nilai string murni saja.\n"
            "Keluarkan respons dalam format JSON murni dengan persis dua kunci yaitu 'title' dan 'caption'.\n\n"
            f"Konteks Video Asli (Judul/Deskripsi):\n{video_context}\n\nTranskrip Cuplikan:\n{transcript}"
        )
    else:
        prompt = (
            "You are an expert Social Media Manager for TikTok, Instagram Reels, and YouTube Shorts. "
            "Using the original YouTube video context and this specific short clip transcript, generate:\n"
            "1. 'title': A highly engaging, viral-style title tightly related to the context (Max 10 words) with relevant hashtag\n"
            "2. 'caption': A short engaging caption driving curiosity based on the original video context and clip transcript, including 3-5 relevant hashtags.\n"
            "Important: Do not include the words 'title:' or 'caption:' inside the actual string values.\n"
            "Output the response in strict JSON format containing exactly two keys: 'title' and 'caption'.\n\n"
            f"Original Video Context:\n{video_context}\n\nClip Transcript:\n{transcript}"
        )

    try:
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.7,
            response_format={ "type": "json_object" },
            max_tokens=400
        )
        return json.loads(response.choices[0].message.content)
    except Exception as e:
        print(f"Error generating social media metadata: {e}")
        return {
            "title": "Viral Hook!" if language == "en" else "Video Viral!", 
            "caption": "Check out this amazing short! #shorts #viral" if language == "en" else "Tonton video singkat ini! #shorts #viral"
        }

def generate_educational_hook(transcript: str, language: str = "en", video_context: str = "") -> str:
    """Generate a 1-sentence hook explaining the takeaway in the specified language."""
    api_key = os.getenv("OPENAI_API_KEY")
    fallback_text = "Berikut adalah poin penting dari video ini." if language == "id" else "Here is the key takeaway from this video."
    if not api_key:
        print("OPENAI_API_KEY not found in environment variables. Falling back to default hook.")
        return fallback_text

    client = OpenAI(api_key=api_key)

    # Hook prompt
    if language == "id":
        prompt = (
            "Anda adalah editor YouTube Shorts viral. Bacalah cuplikan transkrip berikut. "
            "Buat SATU kalimat (maksimal 10 kata) berbahasa Indonesia santai yang sangat menarik sebagai Context Hook. "
            "Hook harus sangat terhubung secara emosional atau logis dengan Transkrip Cuplikan. "
            "Mulailah dengan sesuatu yang memicu rasa penasaran."
            "Contoh: Disiplin itu bukan soal semangat. Semangat itu bohong. | Satu keputusan kecil hari ini bisa mengubah 5 tahun ke depan kamu.| Harusnya ini hari paling bahagia gue. Harusnya. | Cara kamu nabung itu salah — dan hampir semua orang ngelakuin hal yang sama."
            "Penting: Jangan sertakan tanda kutip atau narasi tambahan, murni hanya kalimat hook saja.\n\n"
            f"Transkrip Cuplikan:\n{transcript}"
        )
    else:
        prompt = (
            "You are an expert viral YouTube Shorts and TikTok editor. "
            "Read the specific clip transcript snippet. "
            "Generate exactly ONE sentence (maximum 10 words) that serves as an highly-engaging Context Hook "
            "The hook MUST logically bridge the original Video Context with the specific clip's transcript. "
            "Start with something punchy."
            "Example: Discipline isn't about motivation. Motivation is a lie. | One small decision today can change the next 5 years of your life.| This should have been my happiest day. It should have been. | The way you save money is wrong — and almost everyone does it the same way."
            "Do not include quotes or surrounding text. Just the hook.\n\n"
            f"Clip Transcript:\n{transcript}"
        )

    try:
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.7,
            max_tokens=60
        )
        return response.choices[0].message.content.strip().replace('"', '')
    except Exception as e:
        print(f"Error generating hook: {e}")
        return fallback_text

def extract_representative_frame(video_path: str, output_image: str) -> bool:
    """Extract a frame containing a face from the video for the intro background."""
    face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
    cap = cv2.VideoCapture(video_path)
    
    if not cap.isOpened():
        return False

    best_frame = None
    max_face_area = 0
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    # Sample up to 30 frames from the clip to find a good one
    step = max(1, frame_count // 30)

    for i in range(0, frame_count, step):
        cap.set(cv2.CAP_PROP_POS_FRAMES, i)
        ret, frame = cap.read()
        if not ret:
            break
            
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = face_cascade.detectMultiScale(gray, 1.1, 4, minSize=(60, 60))
        
        for (x, y, w, h) in faces:
            area = w * h
            if area > max_face_area:
                max_face_area = area
                best_frame = frame.copy()
        
        # If we found a decent-sized face, we can stop early
        if max_face_area > 150*150:
            break

    cap.release()

    if best_frame is not None:
        cv2.imwrite(output_image, best_frame)
        return True
    return False

def generate_intro_video(hook_text: str, index: int, language: str = "en", source_video_path: str = None) -> str:
    """Generates the intro video and an SRT file for the intro."""
    audio_file = f"temp_hook_{index}.mp3"
    intro_no_sub = f"temp_intro_raw_{index}.mp4"
    intro_with_sub = f"temp_intro_{index}.mp4"
    intro_srt = f"temp_hook_{index}.srt"
    bg_image = f"temp_bg_{index}.jpg"

    # 1. Generate Voice (edge-tts)
    voice = "id-ID-ArdiNeural" if language == "id" else "en-US-ChristopherNeural" 
    tts_cmd = [
        "edge-tts",
        "--voice", voice,
        "--text", hook_text,
        "--write-media", audio_file
    ]
    try:
        subprocess.run(tts_cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except Exception as e:
        print(f"Failed to generate TTS: {e}")
        return None

    # Get audio duration
    try:
        dur_cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", audio_file]
        dur_raw = subprocess.check_output(dur_cmd).decode('utf-8').strip()
        duration = float(dur_raw)
    except:
        duration = 4.0 # Fallback

    # 2. Extract background image if possible
    has_custom_bg = False
    if source_video_path and os.path.exists(source_video_path):
        has_custom_bg = extract_representative_frame(source_video_path, bg_image)

    # 3. Generate Intro Video from visual background
    # Omit avatar.png use a very clean, premium slate-dark background or extracted frame
    if has_custom_bg:
        # Glassmorphism effect: Scale to 9:16 (fill), Blur, Dark Overlay
        # [0:v]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,boxblur=20:5,format=yuv420p[bg];
        # drawbox=y=0:color=black@0.6:t=fill[v]
        video_input_args = ["-loop", "1", "-t", str(duration + 0.5), "-i", bg_image]
        filter_complex = (
            "[0:v]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,"
            "format=yuv420p[bg];"
            "[bg]drawbox=x=0:y=0:w=iw:h=ih:color=black@0.45:t=fill[v]"
        )
    else:
        video_input_args = ["-f", "lavfi", "-i", f"color=c=#0f172a:s=720x1280:d={duration + 0.5}"]
        filter_complex = "[0:v]format=yuv420p[v]"

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        *video_input_args,
        "-i", audio_file,
        "-filter_complex", filter_complex,
        "-map", "[v]", "-map", "1:a:0?",
        "-c:v", "libx264", "-preset", "slow", "-crf", "17", "-tune", "film",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        "-t", str(duration + 0.5),  # Add half second padding
        intro_no_sub
    ]

    try:
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except Exception as e:
        print(f"Failed to generate intro video: {e}")
        return None

    # 3. Create simple SRT for the intro
    # We want it to be matching the overall length
    hours = int(duration // 3600)
    minutes = int((duration % 3600) // 60)
    secs = int(duration % 60)
    millis = int((duration % 1) * 1000)
    end_time = f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"
    
    with open(intro_srt, "w", encoding="utf-8") as f:
        f.write("1\n")
        f.write(f"00:00:00,000 --> {end_time}\n")
        f.write(f"{hook_text.upper()}\n\n")

    # 4. Burn subtitle onto intro video in the MIDDLE of the screen
    # Alignment=3 is middle-center. Reduced FontSize to 24 as requested.
    intro_style = "FontName=Arial,FontSize=24,Bold=2,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=3,Shadow=1,Alignment=3"
    from core.transcriber import burn_subtitle
    if not burn_subtitle(intro_no_sub, intro_srt, intro_with_sub, style_str=intro_style):
        os.rename(intro_no_sub, intro_with_sub)

    # Cleanup intermediate files
    for path in [audio_file, intro_no_sub, intro_srt, bg_image]:
         if os.path.exists(path):
            os.remove(path)

    return intro_with_sub

def refine_segments_semantically(transcript: list, heatmap_results: list, language: str = "en", max_duration: int = 60) -> list:
    """Refine heatmap segments using the transcript and GPT-4o to ensure complete topics."""
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key or not transcript:
        return heatmap_results

    import json
    client = OpenAI(api_key=api_key)
    
    # 1. Prepare a condensed transcript for the LLM
    # We include timestamps sparingly to save tokens
    transcript_text = ""
    for entry in transcript:
        transcript_text += f"[{int(entry['start'])}] {entry['text']}\n"
    
    # Only send relevant chunks to save tokens if it's too long
    # (For now, let's assume it fits or simple truncation)
    transcript_text = transcript_text[:50000] # Safety limit
    
    # 2. Prepare heatmap windows
    heatmap_str = json.dumps([{ "start": h["start"], "score": h["score"] } for h in heatmap_results])
    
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
            "3. BERAKHIR pada akhir kalimat yang tuntas atau setelah sebuah poin selesai (Common sense, jangan terpotong).\n"
            "4. Pastikan cuplikan tersebut adalah satu kesatuan topik yang lengkap (Complete Topic).\n\n"
            f"Transkrip:\n{transcript_text}\n\n"
            f"{heatmap_instruction}"
            "Keluarkan respons dalam format JSON murni: list of objects dengan kunci 'start', 'duration', 'score', dan 'topic_summary'."
        )
    else: # English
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

    try:
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.7,
            response_format={ "type": "json_object" },
            max_tokens=2000
        )
        data = json.loads(response.choices[0].message.content)
        # Handle different potential JSON structures from the LLM
        refined = data.get("segments", data.get("clips", data.get("shorts", data)))
        if isinstance(refined, list):
            # Sort by score for consistency
            refined.sort(key=lambda x: x.get("score", 0), reverse=True)
            return refined
    except Exception as e:
        print(f"Error refining segments: {e}")
        
    return heatmap_results

def concat_videos(intro_video: str, main_video: str, output_file: str) -> bool:
    """Concatenates the intro video and the main cropped video (Prepend intro)."""
    print("  Concatenating educational intro at the beginning of the clip...")
    
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", intro_video,
        "-i", main_video,
        "-filter_complex",
        "[0:v]scale=720:1280:flags=lanczos,setsar=1/1[v0]; "
        "[1:v]scale=720:1280:flags=lanczos,setsar=1/1[v1]; "
        "[0:a]aresample=48000,aformat=channel_layouts=stereo[a0]; "
        "[1:a]aresample=48000,aformat=channel_layouts=stereo[a1]; "
        "[v0][a0][v1][a1]concat=n=2:v=1:a=1[outv][outa]",
        "-map", "[outv]", "-map", "[outa]",
        "-c:v", "libx264", "-preset", "slow", "-crf", "17", "-tune", "film",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        output_file
    ]

    try:
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return True
    except subprocess.CalledProcessError as e:
        print(f"Concatenation failed: {e.stderr}")
        return False

    try:
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return True
    except subprocess.CalledProcessError as e:
        print(f"Concatenation failed: {e.stderr}")
        return False
