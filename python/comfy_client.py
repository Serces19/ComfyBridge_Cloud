"""ComfyUI Cloud API client — pure Python, no Nuke dependency."""

import json
import os
import time
import copy
import requests

from . import config


# ─── Upload ──────────────────────────────────────────────────────────────────

def upload_image(filepath: str, name: str | None = None) -> dict:
    """Upload an image to Comfy Cloud via /api/upload/image (multipart).

    This endpoint makes the file available to LoadImage nodes in workflows.
    Returns dict with keys: name, subfolder, type.
    """
    if name is None:
        name = os.path.basename(filepath)

    headers = {"X-API-Key": config.API_KEY}  # no Content-Type for multipart

    with open(filepath, "rb") as f:
        resp = requests.post(
            f"{config.BASE_URL}/api/upload/image",
            headers=headers,
            files={"image": (name, f, "image/png")},
            data={"type": "input", "overwrite": "true"},
        )
    resp.raise_for_status()
    return resp.json()


# ─── Queue ───────────────────────────────────────────────────────────────────

def queue_prompt(workflow: dict) -> str:
    """Submit a workflow to the cloud. Returns prompt_id."""
    resp = requests.post(
        f"{config.BASE_URL}/api/prompt",
        headers=config.get_headers(),
        json={"prompt": workflow},
    )
    resp.raise_for_status()
    data = resp.json()
    return data["prompt_id"]


# ─── Poll ────────────────────────────────────────────────────────────────────

def poll_status(prompt_id: str, timeout: int = 300, interval: float = 2.0) -> str:
    """Poll GET /api/job/{id}/status until terminal state. Returns status string."""
    start = time.time()
    headers = config.get_headers(content_type="")
    headers.pop("Content-Type", None)

    while time.time() - start < timeout:
        resp = requests.get(
            f"{config.BASE_URL}/api/job/{prompt_id}/status",
            headers=headers,
        )
        resp.raise_for_status()
        status = resp.json().get("status", "")
        print(f"  [{prompt_id[:8]}] status: {status}")

        if status in ("completed", "success"):
            return status
        if status in ("failed", "error", "cancelled"):
            err = resp.json().get("error_message", "")
            raise RuntimeError(f"Job {status}: {err}")

        time.sleep(interval)

    raise TimeoutError(f"Job {prompt_id} did not complete within {timeout}s")


# ─── History / Outputs ───────────────────────────────────────────────────────

def get_outputs(prompt_id: str) -> dict:
    """Get outputs dict from /api/history_v2/{prompt_id}."""
    headers = config.get_headers(content_type="")
    headers.pop("Content-Type", None)

    resp = requests.get(
        f"{config.BASE_URL}/api/history_v2/{prompt_id}",
        headers=headers,
    )
    resp.raise_for_status()
    data = resp.json()

    # Response is {prompt_id: {outputs: {...}, ...}}
    if prompt_id in data:
        return data[prompt_id].get("outputs", {})
    # Fallback: maybe top-level outputs
    return data.get("outputs", {})


# ─── Download ────────────────────────────────────────────────────────────────

def download_output(filename: str, dest_dir: str,
                    subfolder: str = "", output_type: str = "output") -> str:
    """Download a single output file via /api/view (follows 302 redirect).

    Returns the local filepath.
    """
    headers = config.get_headers(content_type="")
    headers.pop("Content-Type", None)

    params = {"filename": filename, "subfolder": subfolder, "type": output_type}
    resp = requests.get(
        f"{config.BASE_URL}/api/view",
        headers=headers,
        params=params,
    )
    resp.raise_for_status()

    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, filename)
    with open(dest, "wb") as f:
        f.write(resp.content)
    return dest


def download_all_outputs(outputs: dict, dest_dir: str) -> list[str]:
    """Download every file from an outputs dict. Returns list of local paths."""
    paths = []
    for node_id, node_out in outputs.items():
        for media_key in ("images", "video", "audio"):
            for file_info in node_out.get(media_key, []):
                p = download_output(
                    filename=file_info["filename"],
                    dest_dir=dest_dir,
                    subfolder=file_info.get("subfolder", ""),
                    output_type=file_info.get("type", "output"),
                )
                paths.append(p)
                print(f"  Downloaded: {p}")
    return paths


# ─── High-Level Orchestrator ─────────────────────────────────────────────────

def patch_workflow_images(workflow: dict, images: dict[str, str]) -> dict:
    """Patch LoadImage nodes in workflow with uploaded cloud filenames.

    Args:
        workflow: ComfyUI API-format workflow dict.
        images: {node_id: uploaded_asset_name} mapping.

    Returns:
        Patched copy of workflow.
    """
    wf = copy.deepcopy(workflow)
    for node_id, asset_name in images.items():
        if node_id in wf:
            wf[node_id]["inputs"]["image"] = asset_name
    return wf


def run_workflow(
    workflow: dict,
    image_files: dict[str, str] | None = None,
    output_dir: str = "output",
    timeout: int = 300,
) -> list[str]:
    """End-to-end: upload images, queue workflow, poll, download results.

    Args:
        workflow: ComfyUI API-format workflow dict.
        image_files: {comfy_node_id: local_filepath} for LoadImage nodes.
        output_dir: Where to save downloaded results.
        timeout: Max seconds to wait for completion.

    Returns:
        List of downloaded file paths.
    """
    # 1. Upload images
    uploaded = {}
    if image_files:
        for node_id, filepath in image_files.items():
            print(f"Uploading {filepath}...")
            asset = upload_image(filepath)
            uploaded[node_id] = asset["name"]
            print(f"  -> cloud name: {asset['name']}")

    # 2. Patch workflow
    if uploaded:
        workflow = patch_workflow_images(workflow, uploaded)

    # 3. Queue
    print("Queuing workflow...")
    prompt_id = queue_prompt(workflow)
    print(f"  prompt_id: {prompt_id}")

    # 4. Poll
    print("Waiting for completion...")
    poll_status(prompt_id, timeout=timeout)

    # 5. Get outputs
    outputs = get_outputs(prompt_id)
    if not outputs:
        print("Warning: no outputs found.")
        return []

    # 6. Download
    print("Downloading outputs...")
    return download_all_outputs(outputs, output_dir)
