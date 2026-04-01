import os
import json
import requests
from dotenv import load_dotenv

load_dotenv()

api_key = os.getenv("ELEVENLABS_API_KEY")
if not api_key:
    raise EnvironmentError("ELEVENLABS_API_KEY is not set. Add it to your .env file.")

url = "https://api.elevenlabs.io/v1/speech-to-text"
headers = {"xi-api-key": api_key}

TEST_CLIP = "clips/clip_test.mp4"
if not os.path.exists(TEST_CLIP):
    raise FileNotFoundError(f"Test clip not found: {TEST_CLIP}")

with open(TEST_CLIP, "rb") as f:
    files = {"file": ("test.mp4", f, "video/mp4")}
    data = {"model_id": "scribe_v1"}
    response = requests.post(url, headers=headers, files=files, data=data)

print(json.dumps([w for w in response.json().get("words", []) if w["type"] == "word"][:10], indent=2))
