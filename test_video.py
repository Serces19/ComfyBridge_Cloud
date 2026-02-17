"""Standalone test — DepthAnything video workflow (no Nuke required).

Usage:
    uv run python test_video.py <path_to_video.mp4>

If no video is provided, it will attempt to use a short test video.
This script uploads the video, runs the DepthAnything workflow,
and saves the output to the output/ directory.
"""

import json
import sys
import os

# Add project root to path
sys.path.insert(0, os.path.dirname(__file__))

from python import comfy_client
from python.workflow_parser import analyze_workflow


def main():
    # --- Get video path ---
    if len(sys.argv) > 1:
        video_path = sys.argv[1]
    else:
        # Check for any .mp4 in project root or test_assets/
        for search_dir in [".", "test_assets"]:
            if os.path.isdir(search_dir):
                for f in os.listdir(search_dir):
                    if f.endswith(".mp4"):
                        video_path = os.path.join(search_dir, f)
                        break
                else:
                    continue
                break
        else:
            print("Usage: uv run python test_video.py <path_to_video.mp4>")
            print("\nNo video file provided or found in ./test_assets/")
            sys.exit(1)

    print(f"Video: {video_path}")
    if not os.path.isfile(video_path):
        print(f"ERROR: File not found: {video_path}")
        sys.exit(1)

    # --- Load workflow ---
    wf_path = "workflows/DepthAnything_video.json"
    with open(wf_path) as f:
        workflow = json.load(f)

    # --- Analyze ---
    info = analyze_workflow(workflow)
    print(f"\nWorkflow: {wf_path}")
    print(f"  Video inputs: {info.load_videos}")
    print(f"  Video outputs: {info.video_outputs}")

    if not info.load_videos:
        print("ERROR: No VHS_LoadVideo nodes found!")
        sys.exit(1)

    # --- Map video to the VHS_LoadVideo node ---
    video_node_id = list(info.load_videos.keys())[0]
    input_files = {video_node_id: video_path}
    print(f"\n  Mapping: node '{video_node_id}' <- {video_path}")

    # --- Run ---
    os.makedirs("output", exist_ok=True)
    results = comfy_client.run_workflow(
        workflow=workflow,
        image_files=input_files,
        output_dir="output",
        timeout=600,  # video processing can be slow
    )

    print(f"\n{'='*50}")
    print(f"Results: {len(results)} files")
    for p in results:
        size_mb = os.path.getsize(p) / (1024 * 1024)
        print(f"  {p} ({size_mb:.1f} MB)")


if __name__ == "__main__":
    main()
