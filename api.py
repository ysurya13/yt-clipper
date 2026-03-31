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
    allow_origins=["*"],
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
        total_clips = len(req.segments)
        
        for idx, segment in enumerate(req.segments, start=1):
            tasks[task_id] = {"status": "processing", "message": f"Processing clip {idx} of {total_clips}...", "clips": generated_clips}
            
            # Determine unique clip index to avoid overwrite
            clip_index = str(uuid.uuid4())[:6]
            
            # Convert python Pydantic model to dictionary expected by proses_satu_clip
            item = {"start": segment.start, "duration": segment.duration, "score": segment.score}
            
            result = proses_satu_clip(
                video_id, item, clip_index, total_duration, 
                req.crop_mode, req.use_subtitle, req.whisper_model, req.subtitle_language, req.add_education_intro, req.hook_language, video_context
            )
            
            if isinstance(result, tuple) and result[0]:
                meta = result[1] or {}
                generated_clips.append({
                    "video": f"/clips/clip_{clip_index}.mp4",
                    "title": meta.get("title", f"Clip {idx}"),
                    "caption": meta.get("caption", "#shorts")
                })
            else:
                tasks[task_id] = {"status": "error", "message": f"Failed to generate clip {idx}."}
                return
        
        tasks[task_id] = {
            "status": "completed", 
            "message": "All clips generated successfully!",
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

# To serve clips locally
from fastapi.staticfiles import StaticFiles
os.makedirs("clips", exist_ok=True)
app.mount("/clips", StaticFiles(directory="clips"), name="clips")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
