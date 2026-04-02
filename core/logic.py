import os
from core.downloader import get_heatmap_data, get_video_transcript, get_duration
from core.educational import refine_segments_semantically

def get_effective_segments(video_id, language="en", min_score=0.40, max_duration=60):
    """
    Unified discovery logic:
    1. Try Heatmap.
    2. If found, refine with Transcript (if available).
    3. If Heatmap NOT found, use Transcript + AI to find topics.
    4. If no Transcript, use Uniform Sampling.
    """
    is_fallback = False
    fallback_type = None
    
    # 1. Try Heatmap
    heatmap_data = get_heatmap_data(video_id, min_score, max_duration)
    
    # 2. Try Transcript
    transcript = get_video_transcript(video_id, languages=[language, "id", "en"])
    
    if heatmap_data:
        if transcript:
            print(f"[Logic] Heatmap found ({len(heatmap_data)}). Refining with transcript...")
            final_segments = refine_segments_semantically(transcript, heatmap_data, language=language)
            return final_segments, False, None
        else:
            print(f"[Logic] Heatmap found ({len(heatmap_data)}). No transcript available.")
            return heatmap_data, False, None
            
    # 3. Fallback to Transcript + AI
    if transcript:
        print("[Logic] No heatmap. Using Transcript + AI fallback...")
        # Passing an empty list to refine_segments_semantically triggers the "No Heatmap" prompt
        ai_segments = refine_segments_semantically(transcript, [], language=language)
        if ai_segments:
            return ai_segments, True, "AI (Transcript)"
            
    # 4. Fallback to Uniform Sampling
    print("[Logic] No heatmap and no transcript. Using Uniform Sampling fallback...")
    duration = get_duration(video_id)
    uniform_segments = []
    
    if duration < 60:
        uniform_segments.append({"start": 0, "duration": duration, "score": 0.3, "topic_summary": "Full Video"})
    else:
        # Split into ~60s chunks, max 10
        num_segments = min(10, max(3, duration // 120)) # e.g. 10m video -> 5 segments
        interval = duration / num_segments
        for i in range(num_segments):
            start = i * interval
            seg_dur = min(60, interval)
            uniform_segments.append({
                "start": start,
                "duration": seg_dur,
                "score": 0.3,
                "topic_summary": f"Segment {i+1}"
            })
            
    return uniform_segments, True, "Uniform Sampling"
