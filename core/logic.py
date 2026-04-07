import os
from core.downloader import get_heatmap_data, get_video_transcript, get_duration, download_audio, get_video_context
from core.educational import refine_segments_semantically
from core.history_db import save_discovery_results, get_discovery_results
from core.transcriber import generate_subtitle

def get_effective_segments(video_id, language="en", min_score=0.40, max_duration=60):
    """
    Unified discovery logic with caching and Deep Discovery (STT):
    1. Check Database Cache.
    2. Try Heatmap.
    3. If found, refine with Transcript (if available).
    4. If Heatmap NOT found, try Transcript + AI.
    5. If no Transcript, run Deep Discovery (Download Audio -> STT -> AI).
    6. If all fails, Uniform Sampling.
    """
    # 1. Check Database Cache
    cached_segments = get_discovery_results(video_id)
    if cached_segments:
        print(f"[Logic] Found {len(cached_segments)} cached segments for video {video_id}.")
        return cached_segments, False, "Cache"

    # Fetch basic context for storage later
    video_title = get_video_context(video_id).split('\n')[0] or f"Video {video_id}"

    # 2. Try Heatmap
    heatmap_data = get_heatmap_data(video_id, min_score, max_duration)
    
    # 3. Try Transcript (YouTube)
    transcript = get_video_transcript(video_id, languages=[language, "id", "en"])
    
    final_segments = []
    source_type = None

    if heatmap_data:
        if transcript:
            print(f"[Logic] Heatmap found ({len(heatmap_data)}). Refining with transcript...")
            final_segments = refine_segments_semantically(transcript, heatmap_data, language=language)
            source_type = "Heatmap + Transcript"
        else:
            print(f"[Logic] Heatmap found ({len(heatmap_data)}). No transcript available.")
            final_segments = heatmap_data
            source_type = "Heatmap"
            
    # 4. Fallback to Transcript + AI
    elif transcript:
        print("[Logic] No heatmap. Using Transcript + AI fallback...")
        final_segments = refine_segments_semantically(transcript, [], language=language)
        source_type = "AI (Transcript)"
            
    # 5. Deep Discovery Fallback (STT)
    else:
        print("[Logic] No heatmap and no YouTube transcript. Running Deep Discovery (STT)...")
        audio_file = f"temp_discovery_{video_id}.m4a"
        if download_audio(video_id, audio_file):
            # Run local STT (or cloud if key exists)
            # Defaulting to 'base' for faster discovery on 1hr videos
            success, full_text = generate_subtitle("base", audio_file, f"temp_{video_id}.ass", language_mode=language)
            if success and full_text:
                # Convert full_text to a "transcript-like" format for refine_segments_semantically
                # Since we just need the text for AI analysis, we can create a dummy transcript list
                # or modify refine_segments_semantically to accept text. 
                # For now, let's treat the full text as one big entry starting at 0.
                stt_transcript = [{"start": 0, "text": full_text}]
                final_segments = refine_segments_semantically(stt_transcript, [], language=language)
                source_type = f"Deep Discovery (STT)"
            
            # Cleanup audio file after discovery
            if os.path.exists(audio_file):
                try: os.remove(audio_file)
                except: pass
            if os.path.exists(f"temp_{video_id}.ass"):
                try: os.remove(f"temp_{video_id}.ass")
                except: pass

    # 6. Final Fallback to Uniform Sampling
    if not final_segments:
        print("[Logic] Everything failed. Using Uniform Sampling fallback...")
        duration = get_duration(video_id)
        uniform_segments = []
        
        if duration < 60:
            uniform_segments.append({"start": 0, "duration": duration, "score": 0.3, "topic_summary": "Full Video"})
        else:
            num_segments = min(10, max(3, duration // 120))
            interval = duration / num_segments
            for i in range(num_segments):
                start = i * interval
                seg_dur = min(60, interval)
                uniform_segments.append({
                    "start": start, "duration": seg_dur, "score": 0.3, "topic_summary": f"Segment {i+1}"
                })
        final_segments = uniform_segments
        source_type = "Uniform Sampling"

    # Save to Cache
    if final_segments and source_type != "Cache":
        print(f"[Logic] Saving {len(final_segments)} discovery results to database.")
        save_discovery_results(video_id, video_title, final_segments)

    # Return the segments (now they are either from cache or newly generated & saved)
    return final_segments, (source_type != "Heatmap + Transcript"), source_type
