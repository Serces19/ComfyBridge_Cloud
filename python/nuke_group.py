"""Nuke Group node builder — creates UI from WorkflowInfo."""

import json
import os
import re

try:
    import nuke
    IN_NUKE = True
except ImportError:
    IN_NUKE = False

from .workflow_parser import analyze_workflow


def _sanitize_name(title: str) -> str:
    """Strip emoji, non-ASCII, and Nuke-illegal chars from a ComfyUI title."""
    # Keep only ASCII printable, drop emoji/unicode
    clean = title.encode("ascii", "ignore").decode("ascii")
    # Remove Nuke-illegal chars: () and any remaining control chars
    clean = re.sub(r"[()\[\]{}<>!@#$%^&*+=|\\;:'\",?/~`]", "", clean)
    clean = clean.strip()
    return clean or "Input"


def build_group(workflow_json_path: str) -> "nuke.Node | None":
    """Parse a ComfyUI API-format JSON and create a Nuke Group node."""
    with open(workflow_json_path) as f:
        workflow = json.load(f)

    info = analyze_workflow(workflow)

    if not IN_NUKE:
        print(f"[DRY RUN] Would create Group with:")
        print(f"  Images: {info.load_images}")
        print(f"  Videos: {info.load_videos}")
        print(f"  Prompts: {info.text_prompts}")
        return None

    group_name = os.path.splitext(os.path.basename(workflow_json_path))[0]
    group = nuke.nodes.Group(name=f"Comfy_{group_name}")

    # Position near selected node, or at DAG center
    sel = nuke.selectedNodes()
    if sel:
        ref = sel[0]
        group.setXpos(ref.xpos() + 150)
        group.setYpos(ref.ypos())
        group.setInput(0, ref)
    else:
        # Use the center of the current DAG view
        try:
            zoom = nuke.zoom()
            cx = int(nuke.center()[0]) if callable(getattr(nuke, 'center', None)) else 0
            cy = int(nuke.center()[1]) if callable(getattr(nuke, 'center', None)) else 0
            group.setXpos(cx)
            group.setYpos(cy)
        except Exception:
            pass  # fallback to default

    with group:
        _build_tab(group, info)
        _build_prompt_knobs(group, info)
        _build_controls(group, info)
        _build_hidden_knobs(group, workflow, info)
        input_counter = _build_inputs(group, info)
        _build_output(group)

    total_inputs = len(info.load_images) + len(info.load_videos)
    print(f"Created Group '{group.name()}' with {total_inputs} inputs, "
          f"{len(info.text_prompts)} prompts")
    return group


# ─── Build helpers ───────────────────────────────────────────────────────────

def _build_tab(group, info):
    """Info tab header."""
    tab = nuke.Tab_Knob("comfy_tab", "ComfyUI Cloud")
    group.addKnob(tab)

    has_video = bool(info.load_videos)
    if has_video:
        msg = "<b>Pick a video file below, or connect a frame sequence and set frame range.</b>"
    else:
        msg = "<b>Connect Image + Mask inputs. White mask = inpaint area.</b>"

    info_knob = nuke.Text_Knob("comfy_info", "Info", msg)
    group.addKnob(info_knob)
    group.addKnob(nuke.Text_Knob("div1", ""))


def _build_prompt_knobs(group, info):
    """Text prompt knobs for CLIPTextEncode nodes."""
    for node_id, prompt_info in info.text_prompts.items():
        knob = nuke.Multiline_Eval_String_Knob(
            f"comfy_prompt_{node_id}", prompt_info["title"]
        )
        knob.setValue(prompt_info["text"])
        group.addKnob(knob)

    if info.text_prompts:
        group.addKnob(nuke.Text_Knob("div2", ""))


def _build_controls(group, info):
    """Render controls: invert mask, frame range, render button, status, output dir, selector."""
    has_images = bool(info.load_images)
    has_video = bool(info.load_videos)

    # Invert Mask (only for image workflows)
    if has_images:
        invert_knob = nuke.Boolean_Knob("comfy_invert_mask", "Invert Mask")
        invert_knob.setValue(True)
        invert_knob.setFlag(nuke.STARTLINE)
        invert_knob.setTooltip("ON = white in Nuke means inpaint area")
        group.addKnob(invert_knob)

    # Video file picker + optional frame range (for video workflows)
    if has_video:
        for node_id, title in info.load_videos.items():
            label = _sanitize_name(title)
            vid_knob = nuke.File_Knob(f"comfy_video_{node_id}", f"Video ({label})")
            vid_knob.setTooltip("Pick a video file, or connect frames to the input pipe below")
            group.addKnob(vid_knob)

        group.addKnob(nuke.Text_Knob("div_vid", ""))

        use_frames = nuke.Boolean_Knob("comfy_use_frames", "Use Frame Pipe Instead")
        use_frames.setValue(False)
        use_frames.setFlag(nuke.STARTLINE)
        use_frames.setTooltip("Enable to render connected frame sequence")
        group.addKnob(use_frames)

        fmt_knob = nuke.Enumeration_Knob(
            "comfy_render_format", "Render Format", ["MP4 (H.264)", "PNG Sequence"]
        )
        group.addKnob(fmt_knob)

        fr_start = nuke.Int_Knob("comfy_frame_start", "Frame Start")
        fr_start.setValue(int(nuke.root().firstFrame()))
        group.addKnob(fr_start)

        fr_end = nuke.Int_Knob("comfy_frame_end", "Frame End")
        fr_end.setValue(int(nuke.root().lastFrame()))
        group.addKnob(fr_end)

    group.addKnob(nuke.Text_Knob("div3", ""))

    # Render button
    render_btn = nuke.PyScript_Knob(
        "comfy_render", "Render to Cloud",
        "import python.nuke_execute as ne; ne.execute_from_group(nuke.thisNode())"
    )
    render_btn.setFlag(nuke.STARTLINE)
    group.addKnob(render_btn)

    # Status
    status_knob = nuke.String_Knob("comfy_status", "Status")
    status_knob.setValue("idle")
    status_knob.setFlag(nuke.DISABLED)
    group.addKnob(status_knob)

    # Progress log (scrollable multiline — NOT disabled so it can scroll)
    log_knob = nuke.Multiline_Eval_String_Knob("comfy_log", "Log")
    log_knob.setValue("")
    group.addKnob(log_knob)

    group.addKnob(nuke.Text_Knob("div4", ""))

    # --- Output Section ---
    # Output directory with browse
    default_output = os.path.join(
        os.path.dirname(os.path.dirname(__file__)), "output"
    ).replace("\\", "/")
    outdir_knob = nuke.File_Knob("comfy_output_dir", "Output Dir")
    outdir_knob.setValue(default_output)
    group.addKnob(outdir_knob)

    # Open Folder button
    open_btn = nuke.PyScript_Knob(
        "comfy_open_folder", "Open Folder",
        "import python.nuke_group as ng; ng.open_output_folder(nuke.thisNode())"
    )
    group.addKnob(open_btn)

    # Output selector
    output_knob = nuke.Enumeration_Knob("comfy_output_select", "Output", ["(none)"])
    output_knob.setFlag(nuke.STARTLINE)
    group.addKnob(output_knob)

    # Create Read Node button
    read_btn = nuke.PyScript_Knob(
        "comfy_create_read", "Create Read Node",
        "import python.nuke_group as ng; ng.create_read_from_output(nuke.thisNode())"
    )
    group.addKnob(read_btn)


def _build_hidden_knobs(group, workflow, info):
    """Hidden knobs for workflow JSON, prompt IDs, output paths."""
    json_knob = nuke.Text_Knob("comfy_workflow_json", "")
    json_knob.setValue(json.dumps(workflow))
    json_knob.setVisible(False)
    group.addKnob(json_knob)

    prompt_ids_knob = nuke.Text_Knob("comfy_prompt_ids", "")
    prompt_ids_knob.setValue(json.dumps(list(info.text_prompts.keys())))
    prompt_ids_knob.setVisible(False)
    group.addKnob(prompt_ids_knob)

    output_paths_knob = nuke.Text_Knob("comfy_output_paths", "")
    output_paths_knob.setValue("[]")
    output_paths_knob.setVisible(False)
    group.addKnob(output_paths_knob)

    # Workflow type flag
    wf_type = "video" if info.load_videos else "image"
    type_knob = nuke.Text_Knob("comfy_workflow_type", "")
    type_knob.setValue(wf_type)
    type_knob.setVisible(False)
    group.addKnob(type_knob)

    # Output frame count (set at render time, used to set Read frame range)
    frames_knob = nuke.Int_Knob("comfy_output_frames", "")
    frames_knob.setValue(1)
    frames_knob.setVisible(False)
    group.addKnob(frames_knob)

    # knobChanged callback
    group.knob("knobChanged").setValue(
        "import python.nuke_group as ng; ng.on_knob_changed(nuke.thisNode(), nuke.thisKnob())"
    )


def _build_inputs(group, info):
    """Create Input nodes for images (RGB+Mask) and videos (frame pipe)."""
    input_counter = 0

    # Image inputs: Image (RGB) + Mask (alpha)
    for node_id, title in info.load_images.items():
        safe = _sanitize_name(title)
        inp_img = nuke.nodes.Input(name=safe)
        _tag_input(inp_img, node_id, "image", input_counter)
        input_counter += 1

        inp_mask = nuke.nodes.Input(name=f"{safe}_Mask")
        _tag_input(inp_mask, node_id, "mask", input_counter)
        input_counter += 1

    # Video inputs: single frame pipe
    for node_id, title in info.load_videos.items():
        safe = _sanitize_name(title)
        inp_vid = nuke.nodes.Input(name=safe)
        _tag_input(inp_vid, node_id, "video", input_counter)
        input_counter += 1

    return input_counter


def _tag_input(input_node, comfy_node_id, input_type, idx):
    """Add metadata knobs to an Input node."""
    tab = nuke.Tab_Knob(f"comfy_tab_{comfy_node_id}_{input_type}", "ComfyUI")
    input_node.addKnob(tab)

    id_knob = nuke.String_Knob("comfy_node_id", "Comfy Node ID")
    id_knob.setValue(comfy_node_id)
    id_knob.setFlag(nuke.DISABLED)
    input_node.addKnob(id_knob)

    type_knob = nuke.String_Knob("comfy_input_type", "Type")
    type_knob.setValue(input_type)
    type_knob.setFlag(nuke.DISABLED)
    input_node.addKnob(type_knob)

    idx_knob = nuke.Int_Knob("comfy_input_idx", "Input Index")
    idx_knob.setValue(idx)
    idx_knob.setVisible(False)
    input_node.addKnob(idx_knob)


def _build_output(group):
    """Create Read + Output inside the group."""
    read = nuke.nodes.Read(name="ComfyResult")
    out = nuke.nodes.Output()
    out.setInput(0, read)


# ─── Output action buttons ──────────────────────────────────────────────────

def open_output_folder(group_node):
    """Open the output directory in the OS file explorer."""
    import subprocess
    outdir = group_node.knob("comfy_output_dir").value()
    if not outdir or not os.path.isdir(outdir):
        nuke.message(f"Output directory not found:\n{outdir}")
        return
    # Windows: explorer; macOS: open; Linux: xdg-open
    if os.name == "nt":
        os.startfile(outdir.replace("/", "\\"))
    else:
        subprocess.Popen(["xdg-open", outdir])


def create_read_from_output(group_node):
    """Create a Read node in the DAG (outside the Group) for the selected output."""
    paths_str = group_node.knob("comfy_output_paths").value()
    if not paths_str:
        nuke.message("No outputs available yet.\nRender a workflow first.")
        return

    paths = json.loads(paths_str)
    idx = int(group_node.knob("comfy_output_select").getValue())
    if idx < 0 or idx >= len(paths):
        nuke.message("Invalid output selection.")
        return

    selected = paths[idx]
    if not os.path.isfile(selected):
        nuke.message(f"Output file not found:\n{selected}")
        return

    # Force root context — PyScript runs inside the Group's context
    nuke.root().begin()

    read = nuke.nodes.Read(file=selected.replace("\\", "/"))

    # Position near the group node
    gx = group_node.xpos()
    gy = group_node.ypos()
    read.setXpos(gx + 150)
    read.setYpos(gy)

    # Set frame range from stored output frame count
    frame_count = int(group_node.knob("comfy_output_frames").value())
    if frame_count > 1:
        read.knob("first").setValue(1)
        read.knob("last").setValue(frame_count)
        read.knob("origfirst").setValue(1)
        read.knob("origlast").setValue(frame_count)

    read.knob("reload").execute()

    nuke.root().end()

    nuke.message(f"Read node created: {os.path.basename(selected)}")



# ─── knobChanged callback ───────────────────────────────────────────────────

def on_knob_changed(node, knob):
    """Handle output selector changes."""
    if knob.name() != "comfy_output_select":
        return

    paths_str = node.knob("comfy_output_paths").value()
    if not paths_str:
        return

    paths = json.loads(paths_str)
    idx = int(knob.getValue())
    if idx < 0 or idx >= len(paths):
        return

    selected_path = paths[idx]
    with node:
        for read in nuke.allNodes("Read"):
            if read.name().startswith("ComfyResult"):
                read.knob("file").setValue(selected_path)
                read.knob("reload").execute()
                break
