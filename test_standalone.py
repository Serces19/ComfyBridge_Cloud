#!/usr/bin/env python
"""Standalone test — exercises the ComfyUI Cloud API without Nuke.

Usage:
    set COMFY_CLOUD_API_KEY=your_key_here
    uv run python test_standalone.py --workflow workflows/sample.json
    uv run python test_standalone.py --workflow workflows/sample.json --image 5:test_input.png
"""

import argparse
import json
import os
import sys

# Add parent so `python.*` package is importable
sys.path.insert(0, os.path.dirname(__file__))

from python import comfy_client, config


def main():
    parser = argparse.ArgumentParser(description="Test ComfyUI Cloud API")
    parser.add_argument("--workflow", required=True, help="Path to workflow JSON")
    parser.add_argument(
        "--image", action="append", default=[],
        help="node_id:filepath pair for LoadImage nodes (repeatable)",
    )
    parser.add_argument("--output-dir", default="output", help="Output directory")
    parser.add_argument("--timeout", type=int, default=300, help="Timeout in seconds")
    parser.add_argument("--dry-run", action="store_true", help="Parse and show info only")
    args = parser.parse_args()

    # Load workflow
    with open(args.workflow) as f:
        workflow = json.load(f)

    # Find LoadImage nodes
    load_images = {}
    for nid, ndata in workflow.items():
        if isinstance(ndata, dict) and ndata.get("class_type") == "LoadImage":
            title = ndata.get("_meta", {}).get("title", f"Input_{nid}")
            load_images[nid] = title

    print(f"Workflow: {args.workflow}")
    print(f"LoadImage nodes found: {len(load_images)}")
    for nid, title in load_images.items():
        print(f"  [{nid}] {title}")
    print(f"API Key: {'SET' if config.API_KEY else 'NOT SET'}")
    print(f"Base URL: {config.BASE_URL}")
    print()

    if args.dry_run:
        print("Dry run — stopping here.")
        return

    if not config.API_KEY:
        print("ERROR: Set COMFY_CLOUD_API_KEY environment variable first.")
        sys.exit(1)

    # Parse image arguments
    image_files = {}
    for img_arg in args.image:
        node_id, filepath = img_arg.split(":", 1)
        if not os.path.exists(filepath):
            print(f"ERROR: Image file not found: {filepath}")
            sys.exit(1)
        image_files[node_id] = filepath

    # Run
    results = comfy_client.run_workflow(
        workflow=workflow,
        image_files=image_files if image_files else None,
        output_dir=args.output_dir,
        timeout=args.timeout,
    )

    print(f"\nDone! {len(results)} files downloaded:")
    for p in results:
        print(f"  {p}")


if __name__ == "__main__":
    main()
