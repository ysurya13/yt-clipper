import os
import uuid
import threading
from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Dict, List

from core.downloader import extract_video_id, get_duration, get_heatmap_data, get_video_context
from run import proses_satu_clip

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class AnalyzeRequest(BaseModel):
    link: str

class VideoSegment(BaseModel):
    start: float
    duration: float
    score: float

class ProcessRequest(BaseModel):
    link: str
    segments: List[VideoSegment]
    crop_mode: str
    use_subtitle: bool
    subtitle_language: str = "mixed"
    whisper_model: str = "tiny"
    add_education_intro: bool = False
    hook_language: str = "en"

class UploadRequest(BaseModel):
    video_path: str
    title: str
    description: str
    visibility: str = "private"

# In-memory task status storage
tasks: Dict[str, dict] = {}

def process_segments_background(task_id: str, req: ProcessRequest):
    try:
        video_id = extract_video_id(req.link)
        if not video_id:
            tasks[task_id] = {"status": "error", "message": "Invalid YouTube link."}
            return

        total_duration = get_duration(video_id)
        os.makedirs("clips", exist_ok=True)
        
        # Pre-fetch wide context to inform LLM models on the clip domain
        tasks[task_id] = {"status": "starting", "message": "Fetching video context for AI module...", "clips": []}
        video_context = get_video_context(video_id)
        
        generated_clips = []
        failed_clips = []
        total_clips = len(req.segments)
        
        for idx, segment in enumerate(req.segments, start=1):
            tasks[task_id] = {"status": "processing", "message": f"Processing clip {idx} of {total_clips}...", "clips": generated_clips}
            
            # Determine unique clip index to avoid overwrite
            clip_index = str(uuid.uuid4())[:6]
            
            # Convert python Pydantic model to dictionary expected by proses_satu_clip
            item = {"start": segment.start, "duration": segment.duration, "score": segment.score}
            
            try:
                result = proses_satu_clip(
                    video_id, item, clip_index, total_duration, 
                    req.crop_mode, req.use_subtitle, req.whisper_model, req.subtitle_language, req.add_education_intro, req.hook_language, video_context
                )
                
                if isinstance(result, tuple) and result[0]:
                    meta = result[1] or {}
                    filename = meta.get("filename", f"clip_{clip_index}.mp4")
                    generated_clips.append({
                        "video": f"/clips/{filename}",
                        "title": meta.get("title", f"Clip {idx}"),
                        "caption": meta.get("caption", "#shorts")
                    })
                    # Update task with latest successful clip immediately
                    tasks[task_id]["clips"] = generated_clips
                else:
                    print(f"❌ Clip {idx} failed to generate. Skipping.")
                    failed_clips.append(idx)
            except Exception as clip_err:
                print(f"❌ Clip {idx} threw an exception: {clip_err}. Skipping.")
                failed_clips.append(idx)
        
        if not generated_clips:
            tasks[task_id] = {"status": "error", "message": "All clips failed to generate. Please try again.", "clips": []}
            return
        
        success_count = len(generated_clips)
        fail_count = len(failed_clips)
        summary = f"{success_count} clip(s) generated successfully!"
        if fail_count > 0:
            summary += f" ({fail_count} clip(s) failed and were skipped.)"
        
        tasks[task_id] = {
            "status": "completed", 
            "message": summary,
            "video_url": None, # Kept for backwards compatibility 
            "clips": generated_clips
        }
    except Exception as e:
        tasks[task_id] = {"status": "error", "message": str(e)}

@app.post("/api/analyze")
async def analyze_video(req: AnalyzeRequest):
    video_id = extract_video_id(req.link)
    if not video_id:
        raise HTTPException(status_code=400, detail="Invalid YouTube link")
        
    heatmap_data = get_heatmap_data(video_id, 0.40, 60)
    
    if not heatmap_data:
        raise HTTPException(status_code=404, detail="No high-engagement segments found.")
        
    # Return top 10
    return {"segments": heatmap_data[:10]}

@app.post("/api/process")
async def start_processing(req: ProcessRequest, background_tasks: BackgroundTasks):
    task_id = str(uuid.uuid4())
    tasks[task_id] = {"status": "starting", "message": "Initializing...", "clips": []}
    
    background_tasks.add_task(
        process_segments_background, 
        task_id, 
        req
    )
    
    return {"task_id": task_id}

@app.get("/api/status/{task_id}")
async def get_status(task_id: str):
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="Task not found")
    return tasks[task_id]

@app.post("/api/upload_youtube")
def upload_youtube_endpoint(req: UploadRequest):
    import os
    import pathlib
    from core.youtube_uploader import upload_to_youtube
    
    # Resolve the clips directory to an absolute path
    CLIPS_DIR = pathlib.Path("clips").resolve()
    
    # Sanitize: take only the final filename component to prevent path traversal
    # e.g. /clips/clip_abc123.mp4 -> clip_abc123.mp4 -> clips/clip_abc123.mp4
    requested = pathlib.Path(req.video_path.lstrip('/'))
    safe_file = (CLIPS_DIR / requested.name).resolve()
    
    # Ensure the resolved path is still inside the clips directory
    if not str(safe_file).startswith(str(CLIPS_DIR) + os.sep) and safe_file != CLIPS_DIR:
        raise HTTPException(status_code=400, detail="Invalid file path.")
    
    if not safe_file.exists():
        raise HTTPException(status_code=404, detail="Video file not found locally")
    
    base_file = str(safe_file)
        
    # Extract tags natively from hashtags in caption
    tags = [t.strip('#').replace(',', '') for t in req.description.split() if t.startswith('#')]
    if not tags:
        tags = ["shorts", "viral"]
        
    success, result = upload_to_youtube(base_file, req.title, req.description, tags=tags, privacy_status=req.visibility)
    
    if success:
        return {"status": "success", "video_id": result, "link": f"https://youtube.com/shorts/{result}"}
    else:
        # Try to parse a friendly message from the YouTube API error body
        friendly = str(result)
        try:
            import json as _json
            err_body = _json.loads(result) if isinstance(result, (str, bytes)) else {}
            reason = err_body.get("error", {}).get("errors", [{}])[0].get("reason", "")
            message = err_body.get("error", {}).get("message", "")
            reason_map = {
                "uploadLimitExceeded": (
                    "YouTube upload limit reached. Your account has hit the daily video upload cap. "
                    "Verify your account at youtube.com/verify or wait 24 hours (resets at midnight PT)."
                ),
                "forbidden": "YouTube rejected the upload (forbidden). Check your OAuth scopes include youtube.upload.",
                "quotaExceeded": "YouTube API quota exhausted (10,000 units/day). Wait until midnight PT or request a quota increase in Google Cloud Console.",
                "invalidVideoFile": "The video file was rejected by YouTube as invalid.",
            }
            friendly = reason_map.get(reason, message or friendly)
        except Exception:
            pass
        raise HTTPException(status_code=500, detail=f"Upload Failed: {friendly}")

# To serve clips locally
from fastapi.staticfiles import StaticFiles
os.makedirs("clips", exist_ok=True)
app.mount("/clips", StaticFiles(directory="clips"), name="clips")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
