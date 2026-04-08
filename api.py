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
from core.history_db import (
    init_db, add_clip, get_history, update_upload_link, delete_clip, 
    cleanup_stale_data, get_account_sets, add_theme, get_themes, 
    get_theme, delete_theme, get_discovery_results, update_segment_status, delete_segment
)
from core.accounts import AccountManager
from core.instagrapi_utils import challenge_manager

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
    id: Optional[int] = None
    start: float
    duration: float
    score: float
    topic_summary: Optional[str] = None
    hook_text: Optional[str] = None
    hook_tts: Optional[str] = None
    title: Optional[str] = None
    caption: Optional[str] = None

class ProcessRequest(BaseModel):
    link: str
    segments: List[VideoSegment]
    crop_mode: str
    use_subtitle: bool
    subtitle_language: str = "mixed"
    whisper_model: str = "tiny"
    add_education_intro: bool = False
    hook_language: str = "en"
    theme_id: Optional[int] = None
    management_id: Optional[str] = None

class ThemeCreate(BaseModel):
    name: str
    config: dict
    is_default: bool = False

class UploadRequest(BaseModel):
    video_path: str
    title: str
    description: str
    visibility: str = "private"
    management_id: Optional[str] = None

class NicheRenameRequest(BaseModel):
    new_id: str

# ─────────────────────────────────────────────────────────────────────────────
# Background Worker
# ─────────────────────────────────────────────────────────────────────────────

def process_segments_background(task_id: str, req: ProcessRequest):
    try:
        # Load theme config if theme_id is provided
        theme_config = {}
        if req.theme_id:
            theme_row = get_theme(req.theme_id)
            if theme_row:
                theme_config = json.loads(theme_row["config_json"])
        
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
            
            item = {
                "start": segment.start, 
                "duration": segment.duration, 
                "score": segment.score,
                "topic_summary": segment.topic_summary,
                "hook_text": segment.hook_text,
                "hook_tts": segment.hook_tts,
                "title": segment.title,
                "caption": segment.caption
            }
            
            # Use specific topic summary via the new explicit topic_summary parameter
            topic_summary = segment.topic_summary or ""
            
            try:
                result = proses_satu_clip(
                    video_id, item, idx, total_duration, 
                    theme_config, video_context, topic_summary
                )
                
                if isinstance(result, tuple) and result[0]:
                    meta = result[1] or {}
                    filename = meta.get("filename", f"clip_{idx}.mp4")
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
                        caption=meta.get("caption", "#shorts"),
                        management_id=req.management_id
                    )
                    if segment.id:
                        update_segment_status(segment.id, "clipped")
                    tasks.set(task_id, {"status": "processing", "message": f"Clip {idx}/{total_clips} done", "clips": generated_clips})
                else:
                    if segment.id:
                        update_segment_status(segment.id, "failed")
                    failed_clips.append(idx)
            except Exception as e:
                print(f"❌ Clip {idx} failed: {e}")
                if segment.id:
                    update_segment_status(segment.id, "failed")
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
        "segments": segments,
        "is_fallback": is_fallback,
        "fallback_type": fallback_type
    }

@app.get("/api/discovery/{video_id}")
async def get_discovery_endpoint(video_id: str):
    results = get_discovery_results(video_id)
    if not results:
        # Fallback: analyze if not in cache (alternative to the frontend calling Analyze)
        raise HTTPException(status_code=404, detail="No discovery results for this video.")
    return results

@app.delete("/api/discovery/segment/{segment_id}")
async def delete_discovery_segment_endpoint(segment_id: int):
    delete_segment(segment_id)
    return {"status": "success"}

@app.post("/api/discovery/segment/{segment_id}/status")
async def update_segment_status_endpoint(segment_id: int, status: str):
    update_segment_status(segment_id, status)
    return {"status": "success"}

@app.post("/api/process")
async def start_processing(req: ProcessRequest, background_tasks: BackgroundTasks):
    task_id = str(uuid.uuid4())
    print(f"  [API] Starting task {task_id}")
    tasks.set(task_id, {"status": "starting", "message": "Initializing...", "clips": []})
    background_tasks.add_task(process_segments_background, task_id, req)
    return {"task_id": task_id}

@app.get("/api/gemini/prompt")
async def get_gemini_prompt_endpoint(link: str, language: str = "en"):
    video_id = extract_video_id(link)
    if not video_id:
        raise HTTPException(status_code=400, detail="Invalid YouTube link")
    
    # 1. Try to get heatmap to assist Gemini
    heatmap = get_heatmap_data(video_id, min_score=0.10)
    heatmap_str = ""
    if heatmap:
        heatmap_str = "For context, here are the replay/heatmap spikes (highest engagement points):\n"
        for h in heatmap[:5]:
             heatmap_str += f"- Peak at {int(h['start'])}s with engagement score {round(h['score'], 2)}\n"
        heatmap_str += "\n"

    # 2. Build language directive
    if language == "id":
        language_directive = (
            "Language Requirement:\n"
            "The content creator targets an INDONESIAN-speaking audience. "
            "ALL text fields in the JSON output (topic_summary, hook_text, hook_tts, title, caption) "
            "MUST be written in natural, conversational Bahasa Indonesia. "
            "Use viral Indonesian slang and trending expressions where appropriate "
            "(e.g., 'gila sih', 'auto', 'gaskeun', 'emang beneran?'). "
            "Hashtags in the caption should mix Indonesian (#shorts #viral #fyp) "
            "and English trending tags where relevant.\n\n"
        )
    else:
        language_directive = (
            "Language Requirement:\n"
            "ALL text fields in the JSON output (topic_summary, hook_text, hook_tts, title, caption) "
            "MUST be written in English.\n\n"
        )

    prompt = (
        "Role: You are a Senior Viral Growth Strategist and Content Editor specializing in high-retention "
        "YouTube Shorts, TikToks, and Instagram Reels. Your expertise lies in identifying \"high-signal\" "
        "moments that trigger algorithm recommendations through psychological hooks and retention-focused pacing.\n\n"
        f"Video: {link}\n\n"
        f"{heatmap_str}"
        "Context: I am providing a video for analysis. Your goal is to extract the most \"clippable\" segments "
        "that have the highest probability of going viral based on emotional resonance, educational value, or controversial takes.\n\n"
        "Selection Criteria:\n"
        "* Segment Length: Strictly between 30 and 90 seconds.\n"
        "* The Hook: Must occur within the first 3 seconds. It must be a pattern interrupt.\n"
        "* Cohesion: Each clip must be a self-contained story or thought (no mid-sentence cuts).\n"
        "* Viral Score: Rank clips based on \"shareability\" and \"average view duration\" potential.\n\n"
        f"Task: Analyze the video at the following URL: {link} "
        "Extract 5-10 segments and format them according to the strict JSON specifications below.\n\n"
        f"{language_directive}"
        "Constraints:\n"
        "1. Output Format: Return ONLY a valid, minified JSON array of objects.\n"
        "2. Zero Prose: No introductory text, no \"Here is your JSON,\" and no concluding remarks.\n"
        "3. Data Integrity: Ensure timestamps correspond accurately to the video content.\n\n"
        "JSON Schema:\n"
        "[\n"
        "  {\n"
        "    \"start\": \"MM:SS\",\n"
        "    \"duration\": \"Integer (seconds)\",\n"
        "    \"score\": \"Float (0.0-1.0)\",\n"
        "    \"topic_summary\": \"String\",\n"
        "    \"hook_text\": \"String (3-6 words, UPPERCASE)\",\n"
        "    \"hook_tts\": \"String (1 punchy narrative sentence)\",\n"
        "    \"title\": \"String (High-CTR, Clickbait style)\",\n"
        "    \"caption\": \"String (Engaging text + 3-5 trending hashtags)\"\n"
        "  }\n"
        "]"
    )
    return {"prompt": prompt}

@app.post("/api/gemini/parse")
async def parse_gemini_endpoint(data: dict):
    text = data.get("text", "")
    if not text:
        raise HTTPException(status_code=400, detail="Empty text provided")
    
    # Try to extract JSON from markdown if exists
    import re
    json_match = re.search(r'\[\s*\{.*\}\s*\]', text, re.DOTALL)
    if not json_match:
        # Fallback to looking for anything [ ... ]
        json_match = re.search(r'\[.*\]', text, re.DOTALL)
        
    if not json_match:
        raise HTTPException(status_code=400, detail="Could not find a valid JSON list in the pasted text.")
    
    raw_json = json_match.group(0)
    try:
        segments = json.loads(raw_json)
        # Normalize timestamps using our existing utility logic
        from core.educational import refine_segments_semantically
        # We can hijack the 'sanitized' logic from a helper if we refactored it, 
        # but for now we'll do it manually here or use a dummy refine call.
        
        # Manually normalize since refine_segments_semantically is an 'AI-caller'
        def to_float(val):
            if isinstance(val, (int, float)): return float(val)
            if not isinstance(val, str): return 0.0
            if ":" in val:
                parts = val.split(":")
                try:
                    if len(parts) == 2: return int(parts[0])*60 + float(parts[1])
                    if len(parts) == 3: return int(parts[0])*3600 + int(parts[1])*60 + float(parts[2])
                except: return 0.0
            try: return float(val)
            except: return 0.0

        sanitized = []
        for s in segments:
            if not isinstance(s, dict): continue
            start = to_float(s.get("start", s.get("start_time", 0)))
            dur = to_float(s.get("duration", 60))
            score = to_float(s.get("score", 0.5))
            sanitized.append({
                "start": start,
                "duration": dur,
                "score": score,
                "topic_summary": s.get("topic_summary", "Manual Spike"),
                "hook_text": s.get("hook_text", s.get("hook-text")),
                "hook_tts": s.get("hook_tts", s.get("hook-tts")),
                "title": s.get("title", s.get("titles")),
                "caption": s.get("caption", s.get("captions"))
            })
        
        return {"segments": sanitized}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"JSON parsing failed: {str(e)}")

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
    success, result = upload_to_youtube(str(safe_file), req.title, req.description, tags=tags, privacy_status=req.visibility, management_id=req.management_id)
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
    success, result = upload_reel(str(safe_file), f"{req.title}\n\n{req.description}", hashtags=tags, management_id=req.management_id)
    
    if success:
        # Note: instagrapi doesn't provide a direct link like youtube, but we can store the PK (media ID)
        # For now, we'll mark it as uploaded on Instagram.
        update_upload_link(safe_file.name, f"instagram://media/{result}", platform='instagram')
        return {"status": "success", "media_id": result, "message": "Reel uploaded successfully!"}
        
    if "Challenge required" in str(result):
        raise HTTPException(status_code=401, detail="Challenge required")
        
    raise HTTPException(status_code=500, detail=str(result))

# ─────────────────────────────────────────────────────────────────────────────
# Account Set Management
# ─────────────────────────────────────────────────────────────────────────────

from fastapi import Form, File, UploadFile
import tempfile

@app.get("/api/accounts")
async def list_accounts():
    return get_account_sets()

@app.post("/api/accounts/add")
async def add_account_endpoint(
    management_id: str = Form(...),
    ig_username: str = Form(...),
    ig_password: str = Form(...),
    client_secret_file: UploadFile = File(None)
):
    temp_path = None
    if client_secret_file:
        suffix = pathlib.Path(client_secret_file.filename).suffix
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(await client_secret_file.read())
            temp_path = tmp.name
            
    try:
        AccountManager.add_niche(management_id, ig_username, ig_password, temp_path)
        return {"status": "success", "message": f"Niche '{management_id}' added."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)

@app.post("/api/accounts/{management_id}/connect-youtube")
async def connect_youtube_endpoint(management_id: str):
    try:
        # This will trigger browser login flow on the server (local machine)
        AccountManager.connect_youtube(management_id)
        return {"status": "success", "message": f"YouTube connected for {management_id}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/accounts/{management_id}")
async def delete_account_endpoint(management_id: str):
    success = AccountManager.delete_niche(management_id)
    if success:
        return {"status": "success", "message": f"Niche '{management_id}' deleted."}
    raise HTTPException(status_code=404, detail="Niche not found")

@app.put("/api/accounts/{management_id}")
async def rename_account_endpoint(management_id: str, req: NicheRenameRequest):
    try:
        AccountManager.rename_niche(management_id, req.new_id)
        return {"status": "success", "message": f"Niche '{management_id}' renamed to '{req.new_id}'."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ─────────────────────────────────────────────────────────────────────────────
# Instagram Challenge Resolver
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/api/accounts/{management_id}/challenge/init")
async def init_instagram_challenge(management_id: str, choice: str = "0"):
    """
    Tells Instagrapi to send the verification code.
    Typically choices are: 0: Email, 1: SMS.
    We'll try to auto-select the first one for simplicity as requested, 
    but we'll return what was chosen.
    """
    cl = challenge_manager.get_client(management_id)
    if not cl:
        # If no client in memory, try to login to trigger it
        try:
            from core.instagram_uploader import get_client
            get_client(management_id)
            return {"status": "success", "message": "Already logged in!"}
        except Exception as e:
            if "Challenge required" not in str(e):
                 raise HTTPException(status_code=500, detail=str(e))
            cl = challenge_manager.get_client(management_id)
            
    if not cl:
        raise HTTPException(status_code=400, detail="No active challenge for this niche. Try 'Fix IG' for a fresh attempt.")

    def find_any_url(obj):
        if isinstance(obj, str) and ("instagram.com/challenge" in obj or obj.startswith("http")):
            return obj
        if isinstance(obj, dict):
            for v in obj.values():
                res = find_any_url(v)
                if res: return res
        if isinstance(obj, list):
            for v in obj:
                res = find_any_url(v)
                if res: return res
        return None

    print(f"DEBUG: Instagram challenge init for {management_id}. Current state: {json.dumps(cl.last_json, indent=2)}")

    try:
        step_name = cl.last_json.get("step_name") or cl.last_json.get("step")
        
        # 1. Start Challenge Flow if at the beginning
        if cl.last_json.get("message") == "challenge_required" or cl.last_json.get("error_type") == "checkpoint_challenge_required" or cl.last_json.get("step_name") == "challenge_required":
             print("Transitioning from initial checkpoint to selection step...")
             res = cl.challenge_resolve(cl.last_json)
             if isinstance(res, dict):
                 cl.last_json = res
             # After resolving the initial dict, cl.last_json should be updated to the selection step
             step_name = cl.last_json.get("step_name") or cl.last_json.get("step")
             print(f"New step name after transition: {step_name}")
             print(f"DEBUG: New JSON after transition: {json.dumps(cl.last_json, indent=2)}")
        
        step_data = cl.last_json.get("step_data", {})
        choices = step_data.get("choices", [])
        
        # 2. Check if we're already at the verification step
        if step_name in ["verify_code", "submit_code", "verify_email", "verify_sms"]:
             return {"status": "challenge_pending", "message": "Already at verification step! Check your SMS/Email for the code."}
        
        # 3. Handle selection step
        if not choices:
             choices = cl.last_json.get("choices", [])
        
        # Fallback: if we are at the selection step but choices are missing from the parsed JSON, 
        # try calling challenge_resolve(True) which often proceeds with the default/only choice.
        if not choices and (step_name == "select_verify_method" or cl.last_json.get("message") == "select_verify_method"):
             print("Step is select_verify_method but no choices found. Trying auto-selection...")
             res = cl.challenge_resolve(True)
             if isinstance(res, dict):
                 cl.last_json = res
             step_name = cl.last_json.get("step_name") or cl.last_json.get("step")
             step_data = cl.last_json.get("step_data", {})
             choices = step_data.get("choices", []) or cl.last_json.get("choices", [])
             print(f"DEBUG: State after auto-selection attempt: {step_name}, {len(choices)} choices")

        if not choices:
            print(f"DEBUG: No choices found in cl.last_json: {json.dumps(cl.last_json, indent=2)}")
            # Sometimes choices are in step_data but step_name is different
            if not step_name and "step_data" in cl.last_json:
                 step_data = cl.last_json["step_data"]
                 choices = step_data.get("choices", [])
                 if not choices and "choice" in step_data:
                      choices = [{"label": "Single Choice", "value": step_data["choice"]}]
                 if choices:
                     print("Found choices in step_data despite missing step_name.")

        if not choices:
            # 1. Look for any URL recursively
            url = find_any_url(cl.last_json)
            if url:
                 raise HTTPException(status_code=400, detail=f"Account '{management_id}' is stuck in a Webview challenge. Follow this link in your browser: {url}")
            
            # 2. Look for common 'stuck' messages
            msg = cl.last_json.get("message", "")
            if "checkpoint_challenge_required" in str(cl.last_json):
                 raise HTTPException(status_code=400, detail=f"Account '{management_id}' has a 'Static Checkpoint'. Instagram has flagged this account. Action: Log in to this account on a physical phone using the same IP/Wifi, clear the security prompt there, then try again.")

            raise HTTPException(status_code=400, detail=f"No choices available for '{management_id}' (Step: {step_name}). This usually means the account is flagged. Tip: Try logging in on a phone to clear the block.")

        choice_idx = int(choice)
        if choice_idx >= len(choices):
            # Fallback to first choice if invalid
            choice_idx = 0
            
        selected_choice = choices[choice_idx]
        print(f"DEBUG: Selected choice object: {selected_choice}")
        
        # This triggers the "Send Code" action
        cl.challenge_resolve(selected_choice)
        
        mode = "SMS" if choice == "1" else "Email"
        return {"status": "challenge_pending", "message": f"Verification code sent to your {mode}!"}
    except HTTPException:
        # Don't wrap FastAPI's own HTTPExceptions
        raise
    except Exception as e:
        print(f"Failed to trigger Instagram challenge: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Failed to send code: {str(e)}")

@app.post("/api/accounts/{management_id}/challenge/resolve")
async def resolve_instagram_challenge(management_id: str, code: str = Form(...)):
    """
    Submits the 6-digit code.
    """
    cl = challenge_manager.get_client(management_id)
    if not cl:
        raise HTTPException(status_code=400, detail="No active challenge for this niche. Try 'Fix Challenge' again.")

    try:
        # Finalize challenge using the provided code
        print(f"Resolving Instagram challenge with code for {management_id}...")
        
        # In instagrapi 2.x, challenge_resolve handles both choice (int) and code (str)
        result = cl.challenge_resolve(code)
        
        if not result:
            # Some versions return the response object, check for health
            print(f"Challenge resolution result for {management_id}: {result}")
        
        # Success! Save session
        if management_id == "default":
            session_file = "instagram_session.json"
        else:
            session_file = os.path.join("tokens", f"{management_id}_instagram_session.json")
            os.makedirs(os.path.dirname(session_file), exist_ok=True)
        cl.dump_settings(session_file)
        
        # Cleanup
        challenge_manager.remove_client(management_id)
        return {"status": "success", "message": "Instagram account verified and session saved! You can now upload."}
    except Exception as e:
        print(f"Failed to resolve Instagram challenge: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/accounts/{management_id}/challenge/reset")
async def reset_instagram_session(management_id: str):
    """
    Clears the cached session file to force a fresh login attempt.
    """
    if management_id == "default":
        if os.path.exists("instagram_session.json"):
            os.remove("instagram_session.json")
    else:
        AccountManager.clear_instagram_session(management_id)
    # Also clear from memory
    challenge_manager.remove_client(management_id)
    return {"status": "success", "message": "Instagram session cleared. Try 'Fix IG' for a fresh attempt."}

# ─────────────────────────────────────────────────────────────────────────────
# Theme Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/themes")
def list_themes_endpoint():
    return get_themes()

@app.post("/api/themes")
def add_theme_endpoint(req: ThemeCreate):
    try:
        theme_id = add_theme(req.name, req.config, 1 if req.is_default else 0)
        return {"status": "success", "id": theme_id}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/themes/{theme_id}")
def delete_theme_endpoint(theme_id: int):
    try:
        delete_theme(theme_id)
        return {"status": "success"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Serve clips
clips_dir = pathlib.Path(__file__).parent.resolve() / "clips"
os.makedirs(clips_dir, exist_ok=True)
app.mount("/clips", StaticFiles(directory=str(clips_dir)), name="clips")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
