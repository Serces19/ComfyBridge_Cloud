"""Nuke integration — build Group nodes from ComfyUI workflow JSON."""

import json
import os
import threading
import copy

try:
    import nuke
    IN_NUKE = True
except ImportError:
    IN_NUKE = False

from . import comfy_client
from . import utils


# ─── Workflow Analysis ───────────────────────────────────────────────────────

def _find_load_image_nodes(workflow: dict) -> dict[str, str]:
    """Return {node_id: display_name} for every LoadImage node."""
    found = {}
    for node_id, node_data in workflow.items():
        if not isinstance(node_data, dict):
            continue
        if node_data.get("class_type") == "LoadImage":
            title = (
                node_data.get("_meta", {}).get("title")
                or f"Input_{node_id}"
            )
            found[node_id] = title
    return found


def _find_text_prompt_nodes(workflow: dict) -> dict[str, dict]:
    """Return {node_id: {title, text}} for CLIPTextEncode nodes."""
    found = {}
    for node_id, node_data in workflow.items():
        if not isinstance(node_data, dict):
            continue
        if node_data.get("class_type") == "CLIPTextEncode":
            title = (
                node_data.get("_meta", {}).get("title")
                or f"Prompt_{node_id}"
            )
            text = node_data.get("inputs", {}).get("text", "")
            found[node_id] = {"title": title, "text": text}
    return found


def _find_output_nodes(workflow: dict) -> list[str]:
    """Return node IDs of SaveImage / output nodes."""
    output_types = {"SaveImage", "PreviewImage", "VHS_VideoCombine", "SaveAnimatedWEBP"}
    found = []
    for node_id, node_data in workflow.items():
        if not isinstance(node_data, dict):
            continue
        if node_data.get("class_type") in output_types:
            found.append(node_id)
    return found


# ─── Build Group ─────────────────────────────────────────────────────────────

def build_group(workflow_json_path: str) -> "nuke.Node | None":
    """Parse a ComfyUI API-format JSON and create a Nuke Group node."""
    with open(workflow_json_path) as f:
        workflow = json.load(f)

    load_images = _find_load_image_nodes(workflow)
    text_prompts = _find_text_prompt_nodes(workflow)

    if not IN_NUKE:
        print(f"[DRY RUN] Would create Group with:")
        print(f"  Inputs: {load_images}")
        print(f"  Prompts: {text_prompts}")
        return None

    group_name = os.path.splitext(os.path.basename(workflow_json_path))[0]
    group = nuke.nodes.Group(name=f"Comfy_{group_name}")

    with group:
        # --- Tab ---
        tab = nuke.Tab_Knob("comfy_tab", "ComfyUI Cloud")
        group.addKnob(tab)

        info = nuke.Text_Knob(
            "comfy_info", "Info",
            "<b>Connect Image + Mask inputs. White mask = inpaint area.</b>"
        )
        group.addKnob(info)

        div1 = nuke.Text_Knob("div1", "")
        group.addKnob(div1)

        # --- Text Prompt Knobs ---
        for node_id, prompt_info in text_prompts.items():
            knob = nuke.Multiline_Eval_String_Knob(
                f"comfy_prompt_{node_id}", prompt_info["title"]
            )
            knob.setValue(prompt_info["text"])
            group.addKnob(knob)

        if text_prompts:
            div2 = nuke.Text_Knob("div2", "")
            group.addKnob(div2)

        # --- Invert Mask ---
        invert_knob = nuke.Boolean_Knob("comfy_invert_mask", "Invert Mask")
        invert_knob.setValue(True)
        invert_knob.setFlag(nuke.STARTLINE)
        invert_knob.setTooltip("ON = white in Nuke means inpaint area (Nuke convention)")
        group.addKnob(invert_knob)

        div3 = nuke.Text_Knob("div3", "")
        group.addKnob(div3)

        # --- Render Button ---
        render_btn = nuke.PyScript_Knob(
            "comfy_render", "Render to Cloud",
            "import python.node_builder as nb; nb.execute_from_group(nuke.thisNode())"
        )
        render_btn.setFlag(nuke.STARTLINE)
        group.addKnob(render_btn)

        # --- Status ---
        status_knob = nuke.String_Knob("comfy_status", "Status")
        status_knob.setValue("idle")
        status_knob.setFlag(nuke.DISABLED)
        group.addKnob(status_knob)

        # --- Output Directory ---
        default_output = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "output"
        ).replace("\\", "/")
        outdir_knob = nuke.File_Knob("comfy_output_dir", "Output Dir")
        outdir_knob.setValue(default_output)
        group.addKnob(outdir_knob)

        # --- Output Selector ---
        output_knob = nuke.Enumeration_Knob("comfy_output_select", "Output", ["(none)"])
        group.addKnob(output_knob)

        # --- Hidden knobs ---
        json_knob = nuke.Text_Knob("comfy_workflow_json", "")
        json_knob.setValue(json.dumps(workflow))
        json_knob.setVisible(False)
        group.addKnob(json_knob)

        prompt_ids_knob = nuke.Text_Knob("comfy_prompt_ids", "")
        prompt_ids_knob.setValue(json.dumps(list(text_prompts.keys())))
        prompt_ids_knob.setVisible(False)
        group.addKnob(prompt_ids_knob)

        output_paths_knob = nuke.Text_Knob("comfy_output_paths", "")
        output_paths_knob.setValue("[]")
        output_paths_knob.setVisible(False)
        group.addKnob(output_paths_knob)

        # --- knobChanged for output selector ---
        group.knob("knobChanged").setValue(
            "import python.node_builder as nb; nb.on_knob_changed(nuke.thisNode(), nuke.thisKnob())"
        )

        # --- Create input nodes per LoadImage ---
        # Two inputs each: Image (RGB) + Mask (alpha channel, optional)
        # We store the explicit group input index in each Input node
        # because nuke.allNodes("Input") returns REVERSE creation order.
        input_counter = 0
        for node_id, title in load_images.items():
            # Image input (RGB)
            inp_img = nuke.nodes.Input(name=title)
            tab_inp = nuke.Tab_Knob(f"comfy_tab_{node_id}", "ComfyUI")
            inp_img.addKnob(tab_inp)
            id_knob = nuke.String_Knob("comfy_node_id", "Comfy Node ID")
            id_knob.setValue(node_id)
            id_knob.setFlag(nuke.DISABLED)
            inp_img.addKnob(id_knob)
            type_knob = nuke.String_Knob("comfy_input_type", "Type")
            type_knob.setValue("image")
            type_knob.setFlag(nuke.DISABLED)
            inp_img.addKnob(type_knob)
            idx_knob = nuke.Int_Knob("comfy_input_idx", "Input Index")
            idx_knob.setValue(input_counter)
            idx_knob.setVisible(False)
            inp_img.addKnob(idx_knob)
            input_counter += 1

            # Mask input (alpha channel)
            inp_mask = nuke.nodes.Input(name=f"{title}_Mask")
            tab_mask = nuke.Tab_Knob(f"comfy_tab_mask_{node_id}", "ComfyUI")
            inp_mask.addKnob(tab_mask)
            id_knob_m = nuke.String_Knob("comfy_node_id", "Comfy Node ID")
            id_knob_m.setValue(node_id)
            id_knob_m.setFlag(nuke.DISABLED)
            inp_mask.addKnob(id_knob_m)
            type_knob_m = nuke.String_Knob("comfy_input_type", "Type")
            type_knob_m.setValue("mask")
            type_knob_m.setFlag(nuke.DISABLED)
            inp_mask.addKnob(type_knob_m)
            idx_knob_m = nuke.Int_Knob("comfy_input_idx", "Input Index")
            idx_knob_m.setValue(input_counter)
            idx_knob_m.setVisible(False)
            inp_mask.addKnob(idx_knob_m)
            input_counter += 1

        # --- Output Read node ---
        read = nuke.nodes.Read(name="ComfyResult")
        out = nuke.nodes.Output()
        out.setInput(0, read)

    print(f"Created Group '{group.name()}' with {len(load_images)} image inputs, "
          f"{len(text_prompts)} prompts")
    return group


# ─── knobChanged callback ───────────────────────────────────────────────────

def on_knob_changed(node, knob):
    """Called when any knob changes on the Group. Handles output selector."""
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


# ─── Execute from Group ──────────────────────────────────────────────────────

def _render_input_pair(group, img_input_idx, mask_input_idx, img_name, mask_name, invert_mask):
    """Render Image (RGB) + optional Mask (alpha) into a single RGBA temp PNG.

    Uses explicit group input indices (stored during build) to avoid
    nuke.allNodes reverse-order issues.

    Flow:
      1. group.input(img_idx)  → RGB plate
      2. group.input(mask_idx) → read ALPHA channel from this pipe
      3. Reformat mask to match image resolution
      4. Invert alpha if checkbox ON (Nuke: white=inpaint)
      5. Copy mask.alpha → image.alpha
      6. Write RGBA PNG (or RGB-only if no mask)
    """
    upstream_img = group.input(img_input_idx)
    if upstream_img is None:
        print(f"  [LOG] No upstream on Image input '{img_name}' (idx {img_input_idx})")
        return None

    img_w = upstream_img.width()
    img_h = upstream_img.height()
    print(f"  [LOG] Image '{img_name}' (idx {img_input_idx}): {img_w}x{img_h}")

    upstream_mask = group.input(mask_input_idx)

    temp_dir = utils.get_temp_dir()
    frame = nuke.frame()
    base_name = img_name.replace(" ", "_")
    temp_path = os.path.join(temp_dir, f"{base_name}_{frame}.png").replace("\\", "/")

    # Track temp nodes for cleanup
    temp_nodes = []
    last_node = upstream_img

    if upstream_mask is not None:
        mask_w = upstream_mask.width()
        mask_h = upstream_mask.height()
        print(f"  [LOG] Mask '{mask_name}' (idx {mask_input_idx}): {mask_w}x{mask_h}")

        mask_pipe = upstream_mask

        # Reformat mask to match image resolution if different
        if mask_w != img_w or mask_h != img_h:
            print(f"  [LOG] Reformatting mask {mask_w}x{mask_h} -> {img_w}x{img_h}")
            reformat = nuke.nodes.Reformat(
                type="to box",
                box_width=img_w,
                box_height=img_h,
                box_fixed=True,
                resize="fit",
                filter="Cubic",
            )
            reformat.setInput(0, mask_pipe)
            mask_pipe = reformat
            temp_nodes.append(reformat)

        # Invert ONLY the alpha channel
        if invert_mask:
            invert_node = nuke.nodes.Invert(channels="alpha")
            invert_node.setInput(0, mask_pipe)
            mask_pipe = invert_node
            temp_nodes.append(invert_node)
            print(f"  [LOG] Alpha inverted")

        # Copy: B=image(RGB), A=mask(alpha) → copies A.alpha into B.alpha
        # Input 0 = B pipe (base, keeps RGB)
        # Input 1 = A pipe (source, copies alpha FROM here)
        copy_node = nuke.nodes.Copy(from0="rgba.alpha", to0="rgba.alpha")
        copy_node.setInput(0, last_node)   # B = image (RGB stays)
        copy_node.setInput(1, mask_pipe)   # A = mask (alpha source)
        last_node = copy_node
        temp_nodes.append(copy_node)
        print(f"  [LOG] Merge: RGB from '{img_name}' + alpha from '{mask_name}'")
    else:
        print(f"  [LOG] No mask connected, writing RGB only")

    # Write output
    channels = "rgba" if upstream_mask is not None else "rgb"
    write = nuke.nodes.Write(
        file=temp_path,
        file_type="png",
        datatype="16 bit",
        channels=channels,
    )
    write.setInput(0, last_node)
    temp_nodes.append(write)

    nuke.execute(write, frame, frame)

    # Cleanup all temp nodes (reverse order)
    for node in reversed(temp_nodes):
        nuke.delete(node)

    print(f"  [LOG] Written: {temp_path} ({channels}, {img_w}x{img_h})")
    return temp_path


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


def _execute_thread(group, workflow: dict, image_files: dict):
    """Background thread: run workflow, update Group on completion."""
    try:
        def set_status(msg):
            nuke.executeInMainThread(
                lambda: group.knob("comfy_status").setValue(msg)
            )

        set_status("uploading...")

        output_dir = group.knob("comfy_output_dir").value()
        if not output_dir:
            output_dir = os.path.join(
                os.path.dirname(os.path.dirname(__file__)), "output"
            ).replace("\\", "/")
        os.makedirs(output_dir, exist_ok=True)

        results = comfy_client.run_workflow(
            workflow=workflow,
            image_files=image_files,
            output_dir=output_dir,
        )

        if results:
            results = [p.replace("\\", "/") for p in results]

            def update_outputs():
                group.knob("comfy_output_paths").setValue(json.dumps(results))
                labels = [os.path.basename(p) for p in results]
                group.knob("comfy_output_select").setValues(labels)

                # Default to last output (usually the final composite)
                selected = results[-1]
                group.knob("comfy_output_select").setValue(labels[-1])

                with group:
                    for read in nuke.allNodes("Read"):
                        if read.name().startswith("ComfyResult"):
                            read.knob("file").setValue(selected)
                            read.knob("reload").execute()
                            break

                group.knob("comfy_status").setValue(
                    f"done: {len(results)} outputs"
                )

            nuke.executeInMainThread(update_outputs)
        else:
            set_status("done (no outputs)")

    except Exception as e:
        error_msg = str(e)[:200]
        nuke.executeInMainThread(
            lambda: nuke.message(f"ComfyUI Cloud Error:\n{error_msg}")
        )
        nuke.executeInMainThread(
            lambda: group.knob("comfy_status").setValue("error")
        )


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
    invert_mask = group_node.knob("comfy_invert_mask").value()

    # Collect Input nodes and their explicit indices
    # Uses stored comfy_input_idx to avoid allNodes reverse-order bug
    image_inputs = {}   # {comfy_node_id: (input_node, group_input_idx)}
    mask_inputs = {}    # {comfy_node_id: (input_node, group_input_idx)}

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

    # Render each image+mask pair using explicit indices
    image_files = {}
    for comfy_id, (img_node, img_idx) in image_inputs.items():
        mask_entry = mask_inputs.get(comfy_id)
        if mask_entry is None:
            print(f"  Warning: No mask input for comfy node {comfy_id}")
            mask_idx = -1
            mask_name = "none"
        else:
            mask_idx = mask_entry[1]
            mask_name = mask_entry[0].name()

        temp_path = _render_input_pair(
            group_node,
            img_input_idx=img_idx,
            mask_input_idx=mask_idx,
            img_name=img_node.name(),
            mask_name=mask_name,
            invert_mask=invert_mask,
        )
        if temp_path:
            image_files[comfy_id] = temp_path

    group_node.knob("comfy_status").setValue("starting...")

    t = threading.Thread(
        target=_execute_thread,
        args=(group_node, workflow, image_files),
        daemon=True,
    )
    t.start()
