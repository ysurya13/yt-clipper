import os
import time
import random
import pathlib
import subprocess
import traceback
from instagrapi import Client
from instagrapi.exceptions import ChallengeRequired
from dotenv import load_dotenv
from .instagrapi_utils import challenge_manager

load_dotenv()

SESSION_FILE = "instagram_session.json"

def get_client(management_id=None):
    """
    Initializes the instagrapi client with session caching to minimize login attempts.
    Handles rate-limits and retains device UUIDs across failed sessions.
    """
    username = os.getenv("INSTAGRAM_USERNAME")
    password = os.getenv("INSTAGRAM_PASSWORD")
    session_file = SESSION_FILE
    
    if management_id and management_id != "default":
        from .history_db import get_account_set
        account = get_account_set(management_id)
        if account:
            username = os.getenv(account['ig_username_var'])
            password = os.getenv(account['ig_password_var'])
            session_file = os.path.join("tokens", f"{management_id}_instagram_session.json")
        else:
            raise Exception(f"Account set not found for niche: {management_id}")
    
    if not username or not password:
        raise Exception(f"Instagram credentials not found for {management_id or 'default'}")
        
    cl = Client()
    # Add delay range to mimic human interaction and avoid rate limits during API calls
    cl.delay_range = [1, 3]

    session_path = pathlib.Path(session_file)
    session = None
    
    if session_path.exists():
        try:
            print(f"Loading Instagram session from {session_file}...")
            session = cl.load_settings(session_path)
            cl.login(username, password)
            
            # Verify session is still valid
            cl.get_timeline_feed()
            print(f"Successfully reused session for {username}.")
            return cl
        except Exception as e:
            print(f"Session invalid or expired for {username}: {e}. Re-authenticating...")
            # If session is invalid, keep UUIDs to avoid triggering anti-bot flags
            if session:
                cl.set_settings({})
                cl.set_uuids(session.get("uuids"))

    # If no session or failed, login normally
    try:
        print(f"Logging in to Instagram as {username}...")
        cl.login(username, password)
        if session_path.parent and str(session_path.parent) != ".":
            os.makedirs(session_path.parent, exist_ok=True)
        cl.dump_settings(session_path)
        print(f"Login successful for {username}. Session saved.")
        return cl
    except ChallengeRequired as e:
        print(f"⚠️ Instagram challenge required for {username}. Registering with ChallengeManager.")
        challenge_manager.set_client(management_id or "default", cl)
        raise Exception("Challenge required")
    except Exception as e:
        print(f"Instagram login failed for {username}: {e}")
        raise e

def generate_thumbnail(video_path):
    """Generates a JPG thumbnail from the video using FFmpeg."""
    thumb_path = video_path + ".jpg"
    try:
        # Take a frame at 1 second
        cmd = [
            'ffmpeg', '-y', '-i', video_path,
            '-ss', '00:00:01', '-vframes', '1',
            '-q:v', '2', thumb_path
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return thumb_path
    except Exception as e:
        print(f"[Thumbnail] Failed to generate: {e}")
        return None

def upload_reel(video_path, caption, hashtags=None, management_id=None):
    """
    Uploads a video as a Reel to Instagram.
    Returns (True, media_pk) on success or (False, error_message) on failure.
    """
    if hashtags:
        caption = f"{caption}\n\n{' '.join(['#' + h.strip('#') for h in hashtags])}"
        
    thumb_path = None
    try:
        cl = get_client(management_id=management_id)
        
        # Add a random delay before upload to mimic human behavior (5-15 seconds)
        delay = random.uniform(5, 15)
        print(f"Waiting {delay:.2f}s before uploading to mimic human activity...")
        time.sleep(delay)
        
        print(f"Uploading Reel: {video_path}")
        
        # Manually generate thumbnail to avoid instagrapi's internal analysis failures
        thumb_path = generate_thumbnail(video_path)
        if thumb_path:
            print(f"Generated thumbnail: {thumb_path}")
        
        # Use video_upload with extra_data to mimic a Reel (Clips) upload.
        # This method is often more stable than clip_upload in some versions of instagrapi.
        try:
            media = cl.video_upload(
                video_path,
                caption=caption,
                thumbnail=thumb_path,
                extra_data={
                    "is_clips_video": "1",
                    "is_unified_video": "1",
                    "video_subtitles_enabled": "1",
                }
            )
            print(f"✅ Reel uploaded successfully! Media PK: {media.pk}")
            return True, media.pk
        except IndexError as e:
            # Handle the extraction failure (often happens when video is still processing)
            if "list index out of range" in str(e):
                print(f"⚠️ Metadata extraction failed, but upload likely succeeded. Recovering ID...")
                if hasattr(cl, 'last_json') and cl.last_json:
                    media_data = cl.last_json.get("media", {})
                    pk = media_data.get("pk")
                    if pk:
                        print(f"✅ Recovered PK from last_json: {pk}")
                        return True, pk
                
                # Check user timeline as fallback
                time.sleep(10) # Longer wait for processing
                recent = cl.user_medias(cl.user_id, amount=1)
                if recent:
                    print(f"✅ Recovered PK from timeline: {recent[0].pk}")
                    return True, recent[0].pk
            raise e
        except TypeError as e:
            # Fallback for older/different versions where video_upload might not take extra_data
            if "unexpected keyword argument 'extra_data'" in str(e):
                print("⚠️ video_upload doesn't support extra_data. Trying clip_upload again...")
                media = cl.clip_upload(video_path, caption, thumbnail=thumb_path)
                return True, media.pk
            raise e
        
    except Exception as e:
        print(f"❌ Instagram Reels upload failed: {e}")
        traceback.print_exc()
        return False, str(e)
    finally:
        # Cleanup thumbnail
        if thumb_path and os.path.exists(thumb_path):
            try:
                os.remove(thumb_path)
            except:
                pass

if __name__ == "__main__":
    # Quick test logic
    import sys
    if len(sys.argv) > 1:
        test_video = sys.argv[1]
        success, res = upload_reel(test_video, "Testing auto-upload from yt-clipper! #automation #python")
        print(f"Test Result: {success}, {res}")
    else:
        print("Usage: python core/instagram_uploader.py <video_path>")
