import os
import sys
import re
import warnings

# Disable annoying warnings
sys.stdout.reconfigure(encoding='utf-8')
warnings.filterwarnings("ignore")

from core.downloader import extract_video_id, get_duration, get_heatmap_data, download_segment
from core.processor import process_video_ffmpeg, process_video_dynamic_tracking
from core.transcriber import generate_subtitle, burn_subtitle

# Configurations
OUTPUT_DIR = "clips"
MAX_DURATION = 60
MIN_SCORE = 0.40
MAX_CLIPS = 10
PADDING = 10
TOP_HEIGHT = 960
BOTTOM_HEIGHT = 320
WHISPER_MODEL = "tiny"

def slugify(text, max_len=50):
    """Convert an AI-generated title to a safe, readable filename slug."""
    text = text.lower().strip()
    text = re.sub(r'[^\w\s-]', '', text)   # remove special chars
    text = re.sub(r'[\s_]+', '-', text)     # spaces/underscores → dash
    text = re.sub(r'-+', '-', text)          # collapse multiple dashes
    return text[:max_len].strip('-')

def check_dependencies():
    import shutil
    if not shutil.which("ffmpeg"):
        print("FFmpeg not found. Please install FFmpeg (with libass enabled if using subtitles).")
        sys.exit(1)

def proses_satu_clip(video_id, item, index, total_duration, crop_mode="default", use_subtitle=False, whisper_model="tiny", subtitle_language="mixed", add_education_intro=False, hook_language="en", video_context=""):
    start_original = item["start"]
    end_original = item["start"] + item["duration"]

    start = max(0, start_original - PADDING)
    end = min(end_original + PADDING, total_duration)

    if end - start < 3:
        return False, {}

    temp_file = f"temp_raw_{index}.mp4"
    cropped_file = f"temp_cropped_{index}.mp4"
    subtitle_file = f"temp_{index}.srt"
    # output_file is determined later once we have the AI title
    output_file = os.path.join(OUTPUT_DIR, f"clip_{index}.mp4")  # temp fallback

    print(f"\n[Clip {index}] Processing segment ({int(start)}s - {int(end)}s, padding {PADDING}s)")

    if not download_segment(video_id, start, end, temp_file):
        print("Failed to download segment.")
        return False, {}

    intro_video = None
    transcribed_text = ""
    subtitle_generated = False


    try:
        if add_education_intro or use_subtitle:
            print("  Generating subtitle for context and/or overlay...")
            from core.transcriber import generate_subtitle
            success, transcribed_text = generate_subtitle(
                whisper_model, 
                temp_file, 
                subtitle_file,
                subtitle_language
            )
            subtitle_generated = success

        if add_education_intro:
            from core.educational import generate_educational_hook, generate_intro_video
            if subtitle_generated and transcribed_text.strip():
                print("  Generating educational hook...")
                hook_text = generate_educational_hook(transcribed_text, language=hook_language, video_context=video_context)
                print(f"  Generated hook: '{hook_text}'")
                
                print("  Generating intro video...")
                intro_video = generate_intro_video(hook_text, index, language=hook_language, source_video_path=temp_file)
            else:
                print("  Failed to transcribe or empty transcript. Skipping educational intro.")

        if crop_mode == "auto_track":
            print("  Applying Dynamic Face Tracking Crop...")
            process_video_dynamic_tracking(temp_file, cropped_file)
        else:
            print(f"  Applying {crop_mode} Crop via FFmpeg...")
            process_video_ffmpeg(temp_file, cropped_file, crop_mode, TOP_HEIGHT, BOTTOM_HEIGHT)

        os.remove(temp_file)

        # If subtitle is successfully generated, burn it
        if use_subtitle:
            if subtitle_generated:
                print("  Burning subtitle to video...")
                if burn_subtitle(cropped_file, subtitle_file, cropped_file + "_sub.mp4"):
                    os.remove(cropped_file)
                    os.remove(subtitle_file)
                    cropped_file = cropped_file + "_sub.mp4"
                else:
                    print("Subtitle burn failed, outputting without subtitle.")
            else:
                print("Subtitle generation failed, outputting without subtitle.")

        if add_education_intro and intro_video:
            from core.educational import concat_videos
            if concat_videos(intro_video, cropped_file, output_file):
                os.remove(cropped_file)
                os.remove(intro_video)
            else:
                print("  Concat failed, outputting main clip only.")
                os.rename(cropped_file, output_file)
        else:
            os.rename(cropped_file, output_file)

        # Generate AI metadata first so we can name the file after the title
        try:
            from core.educational import generate_social_media_metadata
            meta = generate_social_media_metadata(transcribed_text, language=hook_language, video_context=video_context)
        except Exception as e:
            print(f"Error generating metadata: {e}")
            meta = {"title": f"Clip {index}", "caption": "#shorts"}

        # Rename output file to title-based slug
        title_slug = slugify(meta.get("title", f"clip-{index}"))
        named_file = os.path.join(OUTPUT_DIR, f"{title_slug}_{index}.mp4")
        if os.path.exists(output_file):
            os.rename(output_file, named_file)
            output_file = named_file

        meta["filename"] = os.path.basename(output_file)
        print(f"✅ Clip {index} saved as '{meta['filename']}'.")
        return True, meta

    except Exception as e:
        print(f"❌ Failed to generate clip: {str(e)}")
        # Cleanup
        for path in [temp_file, cropped_file, subtitle_file]:
            if os.path.exists(path):
                os.remove(path)
        if 'intro_video' in locals() and intro_video and os.path.exists(intro_video):
            os.remove(intro_video)
        return False, {}

def main():
    check_dependencies()
    
    print("\n=== Crop Mode ===")
    print("1. Default (center crop)")
    print("2. Split 1 (top: center, bottom: bottom-left (facecam))")
    print("3. Split 2 (top: center, bottom: bottom-right (facecam))")
    print("4. **NEW** Auto-Track (Dynamic Face Tracking)")
    
    while True:
        choice = input("\nSelect crop mode (1-4): ").strip()
        if choice == "1":
            crop_mode = "default"
            crop_desc = "Default center crop"
            break
        elif choice == "2":
            crop_mode = "split_left"
            crop_desc = "Split crop (bottom-left facecam)"
            break
        elif choice == "3":
            crop_mode = "split_right"
            crop_desc = "Split crop (bottom-right facecam)"
            break
        elif choice == "4":
            crop_mode = "auto_track"
            crop_desc = "Dynamic Face Tracking crop"
            break
        else:
            print("Invalid choice.")
    
    print(f"Selected: {crop_desc}")
    
    subtitle_choice = input(f"Add auto subtitle using Faster-Whisper? (y/n, model={WHISPER_MODEL}): ").strip().lower()
    use_subtitle = subtitle_choice in ["y", "yes"]

    intro_choice = input("Add Educational Intro using AI Avatar? (y/n): ").strip().lower()
    add_education_intro = intro_choice in ["y", "yes"]

    hook_language = "id"
    if add_education_intro:
        print("\n=== Hook Language ===")
        print("1. Indonesian (Bahasa)")
        print("2. English")
        lang_choice = input("Select language (1/2, default: 1): ").strip()
        hook_language = "en" if lang_choice == "2" else "id"

    link = input("\nLink YT: ").strip()
    video_id = extract_video_id(link)

    if not video_id:
        print("Invalid YouTube link.")
        return

    print("Fetching heatmap data...")
    heatmap_data = get_heatmap_data(video_id, MIN_SCORE, MAX_DURATION)

    if not heatmap_data:
        print("No high-engagement segments found.")
        return

    total_duration = get_duration(video_id)
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # 1. Fetch transcript for Semantic Topic Refinement
    print("Checking for video transcript to refine topics...")
    from core.downloader import get_video_transcript
    # Try the target hook language first
    languages = [hook_language, "id", "en"] if "hook_language" in locals() else ["id", "en"]
    transcript = get_video_transcript(video_id, languages=languages)
    
    if transcript:
        print("  Transcript found. Refining segments semantically using GPT-4o...")
        from core.educational import refine_segments_semantically
        lang = hook_language if "hook_language" in locals() else "en"
        heatmap_data = refine_segments_semantically(transcript, heatmap_data, language=lang)
    else:
        print("  No transcript available. Falling back to raw heatmap selection.")

    print(f"Final Selection: {len(heatmap_data)} clips identified.")
    
    success_count = 0
    for item in heatmap_data:
        if success_count >= MAX_CLIPS:
            break

        if proses_satu_clip(video_id, item, success_count + 1, total_duration, crop_mode, use_subtitle, add_education_intro=add_education_intro, hook_language=hook_language):
            success_count += 1

    print(f"\nFinished processing. {success_count} clip(s) saved to '{OUTPUT_DIR}'.")

if __name__ == "__main__":
    main()