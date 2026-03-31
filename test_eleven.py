import requests

api_key = "sk_6a1be30d23b0f181231d724edfd7f05541b6d20d71ba70a6"
url = "https://api.elevenlabs.io/v1/speech-to-text"
headers = {"xi-api-key": api_key}
files = {"file": ("test.mp4", open("clips/clip_test.mp4", "rb"), "video/mp4")}
data = {"model_id": "scribe_v1"}

response = requests.post(url, headers=headers, files=files, data=data)
import json
print(json.dumps([w for w in response.json().get("words", []) if w["type"] == "word"][:10], indent=2))
