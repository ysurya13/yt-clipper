import os
from dotenv import load_dotenv
from elevenlabs.client import ElevenLabs

# Load environment variables
load_dotenv(override=True)

def get_elevenlabs_keys():
    primary = os.getenv("ELEVENLABS_API_KEY_TTS")
    return primary

def list_voices_for_key(api_key, key_label):
    print(f"\n--- Listing voices for {key_label}: {api_key[:10]}... ---")
    try:
        # Initialize the client
        client = ElevenLabs(api_key=api_key)
        
        # List all voices available to your API Key
        # Note: In newer versions of the library, it might be client.voices.get_all()
        # The user provided: voices = client.voices.get_all()
        response = client.voices.get_all()
        
        # The response object should have a 'voices' attribute
        for voice in response.voices:
            category = voice.category if hasattr(voice, 'category') else "N/A"
            gender = voice.labels.get('gender', 'N/A') if hasattr(voice, 'labels') else "N/A"
            print(f"Name: {voice.name:20} | ID: {voice.voice_id:25} | Gender: {gender:8} | Category: {category}")
            
    except Exception as e:
        print(f"❌ Error listing voices: {e}")

if __name__ == "__main__":
    keys = get_elevenlabs_keys()
    if not keys:
        print("Error: No ELEVENLABS_API_KEY found in .env")
    else:
        for i, key in enumerate(keys):
            label = f"Key {i+1}" if i > 0 else "Primary Key"
            list_voices_for_key(key, label)
