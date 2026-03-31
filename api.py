import os
import uuid
import threading
from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Dict

from core.downloader import extract_video_id, get_duration, get_heatmap_data
from run import proses_satu_clip

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ProcessRequest(BaseModel):
    link: str
    crop_mode: str
    use_subtitle: bool
    subtitle_language: str = "mixed"
    whisper_model: str = "tiny"

# In-memory task status storage
tasks: Dict[str, dict] = {}

def process_video_background(task_id: str, req: ProcessRequest):
    try:
        video_id = extract_video_id(req.link)
        if not video_id:
            tasks[task_id] = {"status": "error", "message": "Invalid YouTube link."}
            return

        tasks[task_id] = {"status": "processing", "message": "Fetching heatmap data..."}
        heatmap_data = get_heatmap_data(video_id, 0.40, 60)

        if not heatmap_data:
            tasks[task_id] = {"status": "error", "message": "No high-engagement segments found."}
            return
            
        total_duration = get_duration(video_id)
        os.makedirs("clips", exist_ok=True)
        
        tasks[task_id] = {"status": "processing", "message": f"Processing segment 1 of {len(heatmap_data)}..."}
        
        # Determine unique clip index to avoid overwrite (just use a counter or uuid)
        clip_index = str(uuid.uuid4())[:6]
        
        item = heatmap_data[0] # Just process the most viral one for the API demo
        
        success = proses_satu_clip(
            video_id, item, clip_index, total_duration, 
            req.crop_mode, req.use_subtitle, req.whisper_model, req.subtitle_language
        )
        
        if success:
            tasks[task_id] = {
                "status": "completed", 
                "message": "Clip generated successfully!",
                "video_url": f"/clips/clip_{clip_index}.mp4"
            }
        else:
            tasks[task_id] = {"status": "error", "message": "Failed to generate clip."}
    except Exception as e:
        tasks[task_id] = {"status": "error", "message": str(e)}

@app.post("/api/process")
async def start_processing(req: ProcessRequest, background_tasks: BackgroundTasks):
    task_id = str(uuid.uuid4())
    tasks[task_id] = {"status": "starting", "message": "Initializing...", "video_url": None}
    
    background_tasks.add_task(
        process_video_background, 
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
