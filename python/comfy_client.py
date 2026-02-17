"""ComfyUI Cloud API client — pure Python, no Nuke dependency."""

import json
import mimetypes
import os
import time
import copy
import requests

from . import config


# ─── Upload ──────────────────────────────────────────────────────────────────

def upload_image(filepath: str, name: str | None = None) -> dict:
    """Upload a file to Comfy Cloud via /api/upload/image (multipart).

    Works for images AND video — the cloud uses content-addressed storage.
    Returns dict with keys: name, subfolder, type.
    """
    if name is None:
        name = os.path.basename(filepath)

    # Auto-detect MIME type (critical for video!)
    mime, _ = mimetypes.guess_type(filepath)
    if mime is None:
        mime = "application/octet-stream"
    print(f"  [upload] {name} -> mime: {mime}")

    headers = {"X-API-Key": config.API_KEY}

    with open(filepath, "rb") as f:
        resp = requests.post(
            f"{config.BASE_URL}/api/upload/image",
            headers=headers,
            files={"image": (name, f, mime)},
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


def _get_job_status(prompt_id: str) -> dict:
    """Single-shot status check. Returns the raw response dict."""
    headers = config.get_headers(content_type="")
    headers.pop("Content-Type", None)
    resp = requests.get(
        f"{config.BASE_URL}/api/job/{prompt_id}/status",
        headers=headers,
    )
    resp.raise_for_status()
    return resp.json()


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

    # Debug: show raw structure to understand format
    print(f"  [history] raw keys: {list(data.keys())}")

    # Response is {prompt_id: {outputs: {...}, ...}}
    if prompt_id in data:
        outputs = data[prompt_id].get("outputs", {})
    else:
        outputs = data.get("outputs", {})

    # Debug: show what we found per node
    for nid, nout in outputs.items():
        keys = [k for k in nout.keys() if nout[k]]
        print(f"  [history] node {nid}: {keys}")

    return outputs


# ─── Download ────────────────────────────────────────────────────────────────

def download_output(filename: str, dest_dir: str,
                    subfolder: str = "", output_type: str = "output",
                    local_name: str | None = None) -> str:
    """Download a single output file via /api/view (follows 302 redirect).

    Args:
        local_name: If provided, save under this name instead of the cloud hash.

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
    save_name = local_name or filename
    dest = os.path.join(dest_dir, save_name)
    with open(dest, "wb") as f:
        f.write(resp.content)
    return dest


def download_all_outputs(outputs: dict, dest_dir: str,
                         name_prefix: str = "output") -> list[str]:
    """Download every file from an outputs dict with readable names.

    Files are named: {name_prefix}_001.ext, {name_prefix}_002.ext, ...

    Returns list of local paths.
    """
    paths = []
    counter = 1
    for node_id, node_out in outputs.items():
        for media_key in ("images", "video", "gifs", "audio"):
            for file_info in node_out.get(media_key, []):
                # Derive readable name from prefix + counter
                ext = os.path.splitext(file_info["filename"])[1]
                local_name = f"{name_prefix}_{counter:03d}{ext}"
                p = download_output(
                    filename=file_info["filename"],
                    dest_dir=dest_dir,
                    subfolder=file_info.get("subfolder", ""),
                    output_type=file_info.get("type", "output"),
                    local_name=local_name,
                )
                paths.append(p)
                print(f"  Downloaded: {p}")
                counter += 1
    return paths


# ─── High-Level Orchestrator ─────────────────────────────────────────────────

# Map class_type → input key that holds the filename
_INPUT_KEY_MAP = {
    "LoadImage": "image",
    "VHS_LoadVideo": "video",
}


def patch_workflow_inputs(workflow: dict, uploads: dict[str, str]) -> dict:
    """Patch input nodes in workflow with uploaded cloud filenames.

    Auto-detects the correct input key based on class_type:
      LoadImage    → inputs["image"]
      VHS_LoadVideo → inputs["video"]

    Args:
        workflow: ComfyUI API-format workflow dict.
        uploads: {node_id: uploaded_asset_name} mapping.

    Returns:
        Patched copy of workflow.
    """
    wf = copy.deepcopy(workflow)
    for node_id, asset_name in uploads.items():
        if node_id not in wf:
            continue
        class_type = wf[node_id].get("class_type", "")
        key = _INPUT_KEY_MAP.get(class_type, "image")
        wf[node_id]["inputs"][key] = asset_name
    return wf


# Backward compat alias
patch_workflow_images = patch_workflow_inputs


def run_workflow(
    workflow: dict,
    image_files: dict[str, str] | None = None,
    output_dir: str = "output",
    timeout: int = 300,
) -> list[str]:
    """End-to-end: upload files, queue workflow, poll, download results.

    Args:
        workflow: ComfyUI API-format workflow dict.
        image_files: {comfy_node_id: local_filepath} for input nodes
                     (LoadImage, VHS_LoadVideo, etc).
        output_dir: Where to save downloaded results.
        timeout: Max seconds to wait for completion.

    Returns:
        List of downloaded file paths.
    """
    # 1. Upload inputs
    uploaded = {}
    if image_files:
        for node_id, filepath in image_files.items():
            if isinstance(filepath, list):
                # PNG sequence — upload each frame
                print(f"Uploading {len(filepath)} frames for node {node_id}...")
                for i, fpath in enumerate(filepath):
                    asset = upload_image(fpath)
                    print(f"  [{i+1}/{len(filepath)}] -> {asset['name']}")
                # For VHS_LoadVideo, use the first frame name
                # (cloud processes all uploaded frames)
                uploaded[node_id] = asset["name"]
            else:
                # Single file (video or image)
                print(f"Uploading {filepath}...")
                asset = upload_image(filepath)
                uploaded[node_id] = asset["name"]
                print(f"  -> cloud name: {asset['name']}")

    # 2. Patch workflow (auto-detects input key per class_type)
    if uploaded:
        workflow = patch_workflow_inputs(workflow, uploaded)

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
