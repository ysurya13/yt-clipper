import os
import google_auth_oauthlib.flow
import googleapiclient.discovery
import googleapiclient.errors
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
CLIENT_SECRETS_FILE = "client_secret.json"
TOKEN_FILE = "token.json"

def get_authenticated_service():
    creds = None
    if os.path.exists(TOKEN_FILE):
        try:
            creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
        except Exception as e:
            print(f"Error loading token.json: {e}")
            
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(CLIENT_SECRETS_FILE):
                raise Exception(f"Missing {CLIENT_SECRETS_FILE}. Please download it from Google Cloud Console and place it in the root directory.")
            
            # Using run_local_server which pops up browser to authenticate the user
            flow = google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file(
                CLIENT_SECRETS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        
        # Save credentials for next run
        with open(TOKEN_FILE, 'w') as token:
            token.write(creds.to_json())

    return googleapiclient.discovery.build("youtube", "v3", credentials=creds)

def upload_to_youtube(video_path, title, description, tags=None, category_id="22", privacy_status="private"):
    """
    Uploads a video to YouTube. Returns (True, video_id) on success or (False, error_message) on failure.
    """
    if tags is None:
        tags = ["shorts", "viral"]
        
    try:
        youtube = get_authenticated_service()
    except Exception as e:
        print(f"Authentication failed: {e}")
        return False, str(e)
        
    print(f"Uploading {video_path} to YouTube Shorts...")
    
    body = {
        "snippet": {
            "title": title[:100], # YouTube title max length is 100
            "description": description[:5000], # Max 5000
            "tags": tags,
            "categoryId": category_id
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": False
        }
    }
    
    try:
        # Use resumable upload
        insert_request = youtube.videos().insert(
            part="snippet,status",
            body=body,
            media_body=MediaFileUpload(video_path, chunksize=-1, resumable=True)
        )
        
        response = None
        while response is None:
            status, response = insert_request.next_chunk()
            if status:
                print(f"Uploading... {int(status.progress() * 100)}%")

        print(f"✅ Upload Complete! Video Shorts ID: {response['id']}")
        return True, response['id']
        
    except googleapiclient.errors.HttpError as e:
        print(f"An HTTP error {e.resp.status} occurred:\n{e.content}")
        return False, str(e.content)
    except Exception as e:
        print(f"An error occurred: {e}")
        return False, str(e)
