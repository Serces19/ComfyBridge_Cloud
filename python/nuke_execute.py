"""Execution orchestration — collect inputs, call API, update Nuke UI."""

import json
import os
import threading

try:
    import nuke
    IN_NUKE = True
except ImportError:
    IN_NUKE = False

from . import comfy_client
from . import nuke_render


def execute_from_group(group_node):
    """Triggered by the Render button. Renders inputs, calls cloud API in thread."""
    if not IN_NUKE:
        print("[DRY RUN] execute_from_group called outside Nuke")
        return

    json_str = group_node.knob("comfy_workflow_json").value()
    if not json_str:
        nuke.message("No workflow JSON stored in this node.")
        return

    workflow = json.loads(json_str)
    workflow = _patch_prompts(workflow, group_node)

    wf_type = group_node.knob("comfy_workflow_type").value()

    if wf_type == "video":
        upload_files = _collect_video_inputs(group_node)
        if not upload_files:
            return  # user got an error dialog
    else:
        upload_files = _collect_image_inputs(group_node)

    group_node.knob("comfy_status").setValue("starting...")

    # Store expected output frame count for Read node setup
    if wf_type == "video":
        use_frames = group_node.knob("comfy_use_frames")
        if use_frames and use_frames.value():
            fs = int(group_node.knob("comfy_frame_start").value())
            fe = int(group_node.knob("comfy_frame_end").value())
            group_node.knob("comfy_output_frames").setValue(fe - fs + 1)
        # else: file picker — keep default (1), Read auto-detects

    t = threading.Thread(
        target=_execute_thread,
        args=(group_node, workflow, upload_files),
        daemon=True,
    )
    t.start()


# ─── Input collection ───────────────────────────────────────────────────────

def _collect_image_inputs(group_node) -> dict:
    """Render Image+Mask pairs, return {comfy_node_id: temp_path}."""
    invert_mask = group_node.knob("comfy_invert_mask").value()

    image_inputs = {}   # {comfy_id: (node, group_idx)}
    mask_inputs = {}    # {comfy_id: (node, group_idx)}

    with group_node:
        for inp in nuke.allNodes("Input"):
            id_knob = inp.knob("comfy_node_id")
            type_knob = inp.knob("comfy_input_type")
            idx_knob = inp.knob("comfy_input_idx")
            if not all([id_knob, type_knob, idx_knob]):
                continue

            comfy_id = id_knob.value()
            input_type = type_knob.value()
            group_idx = int(idx_knob.value())

            if input_type == "image":
                image_inputs[comfy_id] = (inp, group_idx)
            elif input_type == "mask":
                mask_inputs[comfy_id] = (inp, group_idx)

    files = {}
    for comfy_id, (img_node, img_idx) in image_inputs.items():
        mask_entry = mask_inputs.get(comfy_id)
        mask_idx = mask_entry[1] if mask_entry else -1
        mask_name = mask_entry[0].name() if mask_entry else "none"

        temp_path = nuke_render.render_image_pair(
            group_node,
            img_input_idx=img_idx,
            mask_input_idx=mask_idx,
            img_name=img_node.name(),
            mask_name=mask_name,
            invert_mask=invert_mask,
        )
        if temp_path:
            files[comfy_id] = temp_path

    return files


def _collect_video_inputs(group_node) -> dict:
    """Collect video files — either from file picker or rendered frame pipe.

    Priority:
      1. If 'Use Frame Pipe' is OFF (default) → use File_Knob path
      2. If 'Use Frame Pipe' is ON → render connected frames to temp .mp4
    """
    use_frames_knob = group_node.knob("comfy_use_frames")
    use_frames = use_frames_knob.value() if use_frames_knob else False

    files = {}

    # Find all video input nodes (for their comfy_node_id)
    video_node_ids = []
    with group_node:
        for inp in nuke.allNodes("Input"):
            type_knob = inp.knob("comfy_input_type")
            id_knob = inp.knob("comfy_node_id")
            idx_knob = inp.knob("comfy_input_idx")
            if not all([type_knob, id_knob, idx_knob]):
                continue
            if type_knob.value() != "video":
                continue
            video_node_ids.append({
                "comfy_id": id_knob.value(),
                "name": inp.name(),
                "idx": int(idx_knob.value()),
            })

    for entry in video_node_ids:
        comfy_id = entry["comfy_id"]

        if not use_frames:
            # Mode 1: Direct file picker
            vid_knob = group_node.knob(f"comfy_video_{comfy_id}")
            if vid_knob and vid_knob.value():
                path = vid_knob.value().replace("\\", "/")
                if os.path.isfile(path):
                    print(f"  [LOG] Video file: {path}")
                    files[comfy_id] = path
                else:
                    nuke.message(f"Video file not found:\n{path}")
                    return {}
            else:
                nuke.message(
                    f"No video file selected for '{entry['name']}'.\n"
                    "Pick a video in the File knob, or enable 'Use Frame Pipe'."
                )
                return {}
        else:
            # Mode 2: Render frame pipe
            first_frame = int(group_node.knob("comfy_frame_start").value())
            last_frame = int(group_node.knob("comfy_frame_end").value())

            fmt_knob = group_node.knob("comfy_render_format")
            use_png = fmt_knob and int(fmt_knob.getValue()) == 1  # "PNG Sequence"

            if use_png:
                # Render PNG sequence
                frame_paths = nuke_render.render_frames_as_sequence(
                    group_node,
                    input_idx=entry["idx"],
                    input_name=entry["name"],
                    first_frame=first_frame,
                    last_frame=last_frame,
                )
                if frame_paths:
                    # Store list under a special key so _execute_thread
                    # uploads each frame individually
                    files[comfy_id] = frame_paths  # list of paths
                else:
                    nuke.message(
                        f"No frames rendered for '{entry['name']}'.\n"
                        "Connect a Read node or disable 'Use Frame Pipe'."
                    )
                    return {}
            else:
                # Render MP4 video
                temp_path = nuke_render.render_video_from_frames(
                    group_node,
                    input_idx=entry["idx"],
                    input_name=entry["name"],
                    first_frame=first_frame,
                    last_frame=last_frame,
                )
                if temp_path:
                    files[comfy_id] = temp_path
                else:
                    nuke.message(
                        f"No frames connected to '{entry['name']}'.\n"
                        "Connect a Read node or disable 'Use Frame Pipe'."
                    )
                    return {}

    return files


# ─── Patching ────────────────────────────────────────────────────────────────

def _patch_prompts(workflow: dict, group_node) -> dict:
    """Read prompt knob values from Group and patch into workflow."""
    prompt_ids_str = group_node.knob("comfy_prompt_ids").value()
    if not prompt_ids_str:
        return workflow

    prompt_ids = json.loads(prompt_ids_str)
    for node_id in prompt_ids:
        knob = group_node.knob(f"comfy_prompt_{node_id}")
        if knob and node_id in workflow:
            workflow[node_id]["inputs"]["text"] = knob.value()
    return workflow


# ─── Background thread ──────────────────────────────────────────────────────

def _execute_thread(group, workflow: dict, upload_files: dict):
    """Background thread: upload, queue, poll, download, update UI."""
    import time

    def set_status(msg):
        nuke.executeInMainThread(
            lambda: group.knob("comfy_status").setValue(msg)
        )

    def log(msg):
        """Append a timestamped line to the in-node progress log."""
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        print(f"  {line}")  # also to Script Editor

        def _append():
            knob = group.knob("comfy_log")
            current = knob.value()
            # Keep last 30 lines to avoid knob overflow
            lines = current.split("\n") if current else []
            lines.append(line)
            knob.setValue("\n".join(lines[-30:]))

        nuke.executeInMainThread(_append)

    try:
        # Clear log
        nuke.executeInMainThread(lambda: group.knob("comfy_log").setValue(""))

        set_status("uploading...")

        output_dir = group.knob("comfy_output_dir").value()
        if not output_dir:
            output_dir = os.path.join(
                os.path.dirname(os.path.dirname(__file__)), "output"
            ).replace("\\", "/")
        os.makedirs(output_dir, exist_ok=True)

        # --- Upload ---
        uploaded = {}
        for node_id, filepath in upload_files.items():
            if isinstance(filepath, list):
                log(f"Uploading {len(filepath)} frames...")
                for i, fpath in enumerate(filepath):
                    asset = comfy_client.upload_image(fpath)
                    if (i + 1) % 5 == 0 or i == len(filepath) - 1:
                        log(f"  frame {i+1}/{len(filepath)}")
                uploaded[node_id] = asset["name"]
            else:
                fname = os.path.basename(filepath)
                log(f"Uploading {fname}...")
                asset = comfy_client.upload_image(filepath)
                uploaded[node_id] = asset["name"]
                log(f"  -> {asset['name'][:16]}...")

        # --- Patch workflow ---
        if uploaded:
            workflow = comfy_client.patch_workflow_inputs(workflow, uploaded)

        # --- Queue ---
        set_status("queued")
        log("Queuing workflow...")
        prompt_id = comfy_client.queue_prompt(workflow)
        log(f"prompt_id: {prompt_id[:8]}...")

        # --- Poll ---
        set_status("processing...")
        log("Waiting for completion...")

        start = time.time()
        timeout = 600
        last_status = ""
        while time.time() - start < timeout:
            resp = comfy_client._get_job_status(prompt_id)
            status = resp.get("status", "")
            if status != last_status:
                set_status(status)
                log(f"status: {status}")
                last_status = status

            if status in ("completed", "success"):
                break
            if status in ("failed", "error", "cancelled"):
                err = resp.get("error_message", "unknown")
                raise RuntimeError(f"Job {status}: {err}")

            time.sleep(2)
        else:
            raise TimeoutError(f"Job timed out after {timeout}s")

        # --- Download ---
        set_status("downloading...")
        log("Downloading outputs...")
        outputs = comfy_client.get_outputs(prompt_id)

        # Derive readable prefix from group name: "Comfy_DepthAnything_video" -> "DepthAnything_video"
        prefix = group.name().replace("Comfy_", "", 1)
        results = comfy_client.download_all_outputs(outputs, output_dir, name_prefix=prefix)

        if results:
            results = [p.replace("\\", "/") for p in results]
            log(f"Done! {len(results)} file(s) downloaded")

            for p in results:
                log(f"  {os.path.basename(p)}")

            def update_outputs():
                group.knob("comfy_output_paths").setValue(json.dumps(results))
                labels = [os.path.basename(p) for p in results]
                group.knob("comfy_output_select").setValues(labels)

                selected = results[-1]
                group.knob("comfy_output_select").setValue(labels[-1])

                with group:
                    for read in nuke.allNodes("Read"):
                        if read.name().startswith("ComfyResult"):
                            read.knob("file").setValue(selected)
                            # Set frame range from stored count
                            fc = int(group.knob("comfy_output_frames").value())
                            if fc > 1:
                                read.knob("first").setValue(1)
                                read.knob("last").setValue(fc)
                                read.knob("origfirst").setValue(1)
                                read.knob("origlast").setValue(fc)
                            read.knob("reload").execute()
                            break

                group.knob("comfy_status").setValue(
                    f"done: {len(results)} outputs"
                )

            nuke.executeInMainThread(update_outputs)
        else:
            set_status("done (no outputs)")
            log("Warning: no output files found")

    except Exception as e:
        error_msg = str(e)[:200]
        log(f"ERROR: {error_msg}")
        nuke.executeInMainThread(
            lambda: nuke.message(f"ComfyUI Cloud Error:\n{error_msg}")
        )
        nuke.executeInMainThread(
            lambda: group.knob("comfy_status").setValue("error")
        )
