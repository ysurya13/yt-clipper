import os
import subprocess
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
            "Contoh title:Radit baru ngeh kalau istrinya ternyata … , Om Ded: “Engga Makasih Dah” emoticon, PERKARA NAMA DEDDY DIBUAT KESAL INDRA FRIMAWAN #shorts #podcast #deddycorbuzier #indrafrimawan, katanya adu akting kok beneran sih 😭 #podcast #shortvideo, Podcast Indonesia – Kalian kalau mabuk gimana guys ❓ / #shorts #dedycorbuzier, Uus ngerjain editor nya wendi #shorts #podcast #wendicagur, Untuk Kamu yang Sedang Dikecewakan Dunia, Coba Dengerin Ini!\n"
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
    
    if language == "id":
        prompt = (
            "Anda adalah editor YouTube Shorts viral. Bacalah konteks video YouTube asli dan cuplikan transkrip berikut. "
            "Buat SATU kalimat (maksimal 10 kata) berbahasa Indonesia santai yang sangat menarik sebagai Context Hook. "
            "Hook harus sangat terhubung secara emosional atau logis dengan Konteks Video Utama DAN Transkrip Cuplikan. "
            "Mulailah dengan sesuatu yang memicu rasa penasaran "
            "Penting: Jangan sertakan tanda kutip atau narasi tambahan, murni hanya kalimat hook saja.\n\n"
            f"Konteks Video Utama:\n{video_context}\n\nTranskrip Cuplikan:\n{transcript}"
        )
    else:
        prompt = (
            "You are an expert viral YouTube Shorts and TikTok editor. "
            "Read the original YouTube video context and the specific clip transcript snippet. "
            "Generate exactly ONE sentence (maximum 10 words) that serves as an highly-engaging Context Hook "
            "The hook MUST logically bridge the original Video Context with the specific clip's transcript. "
            "Start with something punchy."
            "Do not include quotes or surrounding text. Just the hook.\n\n"
            f"Original Video Context:\n{video_context}\n\nClip Transcript:\n{transcript}"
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

def generate_intro_video(hook_text: str, index: int, language: str = "en") -> str:
    """Generates the intro video and an SRT file for the intro."""
    audio_file = f"temp_hook_{index}.mp3"
    intro_no_sub = f"temp_intro_raw_{index}.mp4"
    intro_with_sub = f"temp_intro_{index}.mp4"
    intro_srt = f"temp_hook_{index}.srt"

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

    # 2. Generate Intro Video from visual background
    # Omit avatar.png use a very clean, premium slate-dark background
    video_input_args = ["-f", "lavfi", "-i", "color=c=#0f172a:s=720x1280:d=10"]
    
    # Simply format the background, subtitles will be heavily burned on top of it shortly after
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
        f.write(f"{hook_text}\n\n")

    # 4. Burn subtitle onto intro video
    # using same style as transcriber
    from core.transcriber import burn_subtitle
    if not burn_subtitle(intro_no_sub, intro_srt, intro_with_sub):
        os.rename(intro_no_sub, intro_with_sub)

    # Cleanup intermediate files
    for path in [audio_file, intro_no_sub, intro_srt]:
         if os.path.exists(path):
            os.remove(path)

    return intro_with_sub

def concat_videos(intro_video: str, main_video: str, output_file: str) -> bool:
    """Concatenates the intro video and the main cropped video."""
    print("  Concatenating educational intro with main clip...")
    # Using filter_complex to ensure varying codecs/resolutions map correctly
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", intro_video,
        "-i", main_video,
        "-filter_complex",
        # Scale to exactly 720x1280 using Lanczos (highest quality) then concat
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
