import os
from run import proses_satu_clip

item = {"start": 0.0, "duration": 5.0, "score": 1.0}
try:
    success = proses_satu_clip("xcXfcXJvMXg", item, "test", 60, "auto_track", True, "tiny", "en", add_education_intro=True)
    print("Success:", success)
except Exception as e:
    import traceback
    traceback.print_exc()
