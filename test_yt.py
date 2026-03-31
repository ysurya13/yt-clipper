from core.downloader import get_heatmap_data
import os
import sys

# Test video id
vid = "xcXfcXJvMXg"
print("Attempting to get heatmap for:", vid)

try:
    data = get_heatmap_data(vid, min_score=0.40)
    print("Found sections:", len(data))
    for d in data:
        print(f" -> {d}")
except Exception as e:
    print("ERROR:", e)

