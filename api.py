import os
import uuid
import threading
import json
import pathlib
from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Dict, List, Optional
from fastapi.staticfiles import StaticFiles

from core.downloader import extract_video_id, get_duration, get_heatmap_data, get_video_context
from core.logic import get_effective_segments
from run import proses_satu_clip
from core.history_db import init_db, add_clip, get_history, update_upload_link, delete_clip, cleanup_stale_data

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─────────────────────────────────────────────────────────────────────────────
# Persistent Task Manager (Robust Version)
# ─────────────────────────────────────────────────────────────────────────────

print("\n--- 🚀 API STARTING (Task Persistence Mode) 🚀 ---")
init_db()

class TaskManager:
    def __init__(self, filename="tasks.json"):
        # Use absolute path to avoid directory mismatch issues
        self.filename = pathlib.Path(__file__).parent.resolve() / filename
        self.lock = threading.Lock()
        self.data = self._load()
        print(f"  [TaskStore] Initialized at {self.filename}")

    def _load(self):
        if self.filename.exists():
            try:
                with open(self.filename, "r") as f:
                    return json.load(f)
            except Exception as e:
                print(f"  [TaskStore] Load error (fallback to empty): {e}")
                return {}
        return {}

    def _save(self):
        try:
            with open(self.filename, "w") as f:
                json.dump(self.data, f)
        except Exception as e:
            print(f"  [TaskStore] Save error: {e}")

    def set(self, task_id: str, value: dict):
        with self.lock:
            self.data[task_id] = value
            self._save()

    def get(self, task_id: str) -> Optional[dict]:
        with self.lock:
            self.data = self._load()
            return self.data.get(task_id)

tasks = TaskManager()

# ─────────────────────────────────────────────────────────────────────────────
# Models
# ─────────────────────────────────────────────────────────────────────────────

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

# ─────────────────────────────────────────────────────────────────────────────
# Background Worker
# ─────────────────────────────────────────────────────────────────────────────

def process_segments_background(task_id: str, req: ProcessRequest):
    try:
        video_id = extract_video_id(req.link)
        if not video_id:
            tasks.set(task_id, {"status": "error", "message": "Invalid YouTube link.", "clips": []})
            return

        total_duration = get_duration(video_id)
        os.makedirs("clips", exist_ok=True)
        
        tasks.set(task_id, {"status": "starting", "message": "Fetching video context...", "clips": []})
        video_context = get_video_context(video_id)
        
        generated_clips = []
        failed_clips = []
        total_clips = len(req.segments)
        
        for idx, segment in enumerate(req.segments, start=1):
            tasks.set(task_id, {"status": "processing", "message": f"Processing clip {idx} of {total_clips}...", "clips": generated_clips})
            
            clip_index = str(uuid.uuid4())[:6]
            item = {"start": segment.start, "duration": segment.duration, "score": segment.score}
            
            try:
                result = proses_satu_clip(
                    video_id, item, clip_index, total_duration, 
                    req.crop_mode, req.use_subtitle, req.whisper_model, req.subtitle_language, 
                    req.add_education_intro, req.hook_language, video_context
                )
                
                if isinstance(result, tuple) and result[0]:
                    meta = result[1] or {}
                    filename = meta.get("filename", f"clip_{clip_index}.mp4")
                    generated_clips.append({
                        "video": f"/clips/{filename}",
                        "title": meta.get("title", f"Clip {idx}"),
                        "caption": meta.get("caption", "#shorts")
                    })
                    # Persistence: Save to DB
                    add_clip(
                        video_id=video_id,
                        clip_filename=filename,
                        title=meta.get("title", f"Clip {idx}"),
                        caption=meta.get("caption", "#shorts")
                    )
                    tasks.set(task_id, {"status": "processing", "message": f"Clip {idx}/{total_clips} done", "clips": generated_clips})
                else:
                    failed_clips.append(idx)
            except Exception as e:
                print(f"❌ Clip {idx} failed: {e}")
                failed_clips.append(idx)
        
        if not generated_clips:
            tasks.set(task_id, {"status": "error", "message": "Batch failed: all segments skipped.", "clips": []})
            return
        
        summary = f"{len(generated_clips)} clip(s) ready!"
        if failed_clips:
            summary += f" ({len(failed_clips)} failed)"
        
        tasks.set(task_id, {"status": "completed", "message": summary, "clips": generated_clips})
    except Exception as e:
        tasks.set(task_id, {"status": "error", "message": str(e), "clips": []})

# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/health")
async def health():
    return {"status": "alive", "persistence": "enabled"}

@app.post("/api/analyze")
async def analyze_video(req: AnalyzeRequest):
    video_id = extract_video_id(req.link)
    if not video_id:
        raise HTTPException(status_code=400, detail="Invalid YouTube link")
    
    # Use unified discovery logic with fallbacks
    segments, is_fallback, fallback_type = get_effective_segments(video_id, language="en", min_score=0.40, max_duration=60)
    
    if not segments:
        raise HTTPException(status_code=404, detail="No segments could be identified for this video.")
        
    return {
        "segments": segments[:10],
        "is_fallback": is_fallback,
        "fallback_type": fallback_type
    }

@app.post("/api/process")
async def start_processing(req: ProcessRequest, background_tasks: BackgroundTasks):
    task_id = str(uuid.uuid4())
    print(f"  [API] Starting task {task_id}")
    tasks.set(task_id, {"status": "starting", "message": "Initializing...", "clips": []})
    background_tasks.add_task(process_segments_background, task_id, req)
    return {"task_id": task_id}

@app.get("/api/status/{task_id}")
async def get_status(task_id: str):
    res = tasks.get(task_id)
    if not res:
        # Debugging fallback: check tasks.json on disk directly
        print(f"  [API] 404: Task {task_id} not found in state.")
        raise HTTPException(status_code=404, detail="Task not found")
    return res

# ─────────────────────────────────────────────────────────────────────────────
# History Management
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/history")
async def get_history_endpoint():
    return get_history()

@app.delete("/api/history/{clip_id}")
async def delete_history_endpoint(clip_id: int):
    filename = delete_clip(clip_id)
    if filename:
        CLIPS_DIR = pathlib.Path("clips").resolve()
        safe_file = (CLIPS_DIR / filename).resolve()
        # Security: verify it's inside clips_dir
        if str(safe_file).startswith(str(CLIPS_DIR) + os.sep) and safe_file.exists():
            try:
                os.remove(safe_file)
                return {"status": "success", "message": f"Deleted {filename} and record."}
            except Exception as e:
                return {"status": "partial_success", "message": f"Deleted record but failed to delete file: {e}"}
        return {"status": "success", "message": f"Deleted record, but file {filename} not found or unsafe."}
    raise HTTPException(status_code=404, detail="Clip record not found")

@app.post("/api/history/cleanup")
async def cleanup_history_endpoint():
    filenames = cleanup_stale_data(days=7)
    deleted_count = 0
    CLIPS_DIR = pathlib.Path("clips").resolve()
    for fname in filenames:
        safe_file = (CLIPS_DIR / fname).resolve()
        if str(safe_file).startswith(str(CLIPS_DIR) + os.sep) and safe_file.exists():
            try:
                os.remove(safe_file)
                deleted_count += 1
            except Exception as e:
                print(f"Cleanup Error: Failed to delete {fname}: {e}")
    return {"status": "success", "deleted_count": deleted_count}

@app.post("/api/upload_youtube")
def upload_youtube_endpoint(req: UploadRequest):
    from core.youtube_uploader import upload_to_youtube
    CLIPS_DIR = pathlib.Path("clips").resolve()
    requested = pathlib.Path(req.video_path.lstrip('/'))
    safe_file = (CLIPS_DIR / requested.name).resolve()
    if not str(safe_file).startswith(str(CLIPS_DIR) + os.sep) and safe_file != CLIPS_DIR:
        raise HTTPException(status_code=400, detail="Invalid path")
    tags = [t.strip('#') for t in req.description.split() if t.startswith('#')] or ["shorts"]
    success, result = upload_to_youtube(str(safe_file), req.title, req.description, tags=tags, privacy_status=req.visibility)
    if success:
        # Persistence: Update DB with link
        update_upload_link(safe_file.name, f"https://youtube.com/shorts/{result}", platform='youtube')
        return {"status": "success", "video_id": result, "link": f"https://youtube.com/shorts/{result}"}
    raise HTTPException(status_code=500, detail=str(result))

@app.post("/api/upload_instagram")
def upload_instagram_endpoint(req: UploadRequest):
    from core.instagram_uploader import upload_reel
    CLIPS_DIR = pathlib.Path("clips").resolve()
    requested = pathlib.Path(req.video_path.lstrip('/'))
    safe_file = (CLIPS_DIR / requested.name).resolve()
    
    if not str(safe_file).startswith(str(CLIPS_DIR) + os.sep) and safe_file != CLIPS_DIR:
        raise HTTPException(status_code=400, detail="Invalid path")
        
    tags = [t.strip('#') for t in req.description.split() if t.startswith('#')]
    success, result = upload_reel(str(safe_file), f"{req.title}\n\n{req.description}", hashtags=tags)
    
    if success:
        # Note: instagrapi doesn't provide a direct link like youtube, but we can store the PK (media ID)
        # For now, we'll mark it as uploaded on Instagram.
        update_upload_link(safe_file.name, f"instagram://media/{result}", platform='instagram')
        return {"status": "success", "media_id": result, "message": "Reel uploaded successfully!"}
        
    raise HTTPException(status_code=500, detail=str(result))

# Serve clips
clips_dir = pathlib.Path(__file__).parent.resolve() / "clips"
os.makedirs(clips_dir, exist_ok=True)
app.mount("/clips", StaticFiles(directory=str(clips_dir)), name="clips")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
