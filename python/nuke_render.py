"""Nuke rendering — render inputs to temp files for upload.

Handles both image (RGB + Mask → RGBA PNG) and video (frame range → MP4).
"""

import os

try:
    import nuke
except ImportError:
    nuke = None

from . import utils


def render_image_pair(group, img_input_idx, mask_input_idx,
                      img_name, mask_name, invert_mask):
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

        # Copy: B=image(RGB), A=mask(alpha)
        copy_node = nuke.nodes.Copy(from0="rgba.alpha", to0="rgba.alpha")
        copy_node.setInput(0, last_node)   # B = image (RGB stays)
        copy_node.setInput(1, mask_pipe)   # A = mask (alpha source)
        last_node = copy_node
        temp_nodes.append(copy_node)
        print(f"  [LOG] Merge: RGB from '{img_name}' + alpha from '{mask_name}'")
    else:
        print(f"  [LOG] No mask connected, writing RGB only")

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

    for node in reversed(temp_nodes):
        nuke.delete(node)

    print(f"  [LOG] Written: {temp_path} ({channels}, {img_w}x{img_h})")
    return temp_path


def render_video_from_frames(group, input_idx, input_name, first_frame, last_frame):
    """Render a Nuke frame range to a temp MP4 video for VHS_LoadVideo.

    Args:
        group: The Nuke Group node.
        input_idx: Explicit group input index for the video pipe.
        input_name: Name of the input (for logging).
        first_frame: Start frame.
        last_frame: End frame.

    Returns:
        Path to the rendered temp .mp4, or None.
    """
    upstream = group.input(input_idx)
    if upstream is None:
        print(f"  [LOG] No upstream on Video input '{input_name}' (idx {input_idx})")
        return None

    w = upstream.width()
    h = upstream.height()
    print(f"  [LOG] Video '{input_name}' (idx {input_idx}): {w}x{h}, "
          f"frames {first_frame}-{last_frame}")

    temp_dir = utils.get_temp_dir()
    base_name = input_name.replace(" ", "_")
    temp_path = os.path.join(temp_dir, f"{base_name}.mp4").replace("\\", "/")

    write = nuke.nodes.Write(
        file=temp_path,
        file_type="mov",
        channels="rgb",
    )
    # Nuke 15.2 codec settings (H.264)
    _set_knob(write, "mov64_codec", "h264")
    _set_knob(write, "mov64_quality", "High")
    _set_knob(write, "mov64_fast_start", True)
    _set_knob(write, "mov64_gop_size", 12)
    _set_knob(write, "mov64_b_frames", 0)
    _set_knob(write, "mov64_bitrate", 28000)
    _set_knob(write, "mov64_quality_min", 1)
    _set_knob(write, "mov64_quality_max", 3)
    write.setInput(0, upstream)

    nuke.execute(write, first_frame, last_frame)
    nuke.delete(write)

    print(f"  [LOG] Written video: {temp_path} ({first_frame}-{last_frame})")
    return temp_path


def render_frames_as_sequence(group, input_idx, input_name, first_frame, last_frame):
    """Render a Nuke frame range to a temp PNG sequence.

    Returns:
        List of rendered PNG file paths, or empty list.
    """
    upstream = group.input(input_idx)
    if upstream is None:
        print(f"  [LOG] No upstream on Video input '{input_name}' (idx {input_idx})")
        return []

    w = upstream.width()
    h = upstream.height()
    print(f"  [LOG] Sequence '{input_name}' (idx {input_idx}): {w}x{h}, "
          f"frames {first_frame}-{last_frame}")

    temp_dir = utils.get_temp_dir()
    base_name = input_name.replace(" ", "_")
    seq_dir = os.path.join(temp_dir, base_name).replace("\\", "/")
    os.makedirs(seq_dir, exist_ok=True)

    # Nuke padding: ####
    temp_pattern = f"{seq_dir}/{base_name}.####.png"

    write = nuke.nodes.Write(
        file=temp_pattern,
        file_type="png",
        datatype="16 bit",
        channels="rgb",
    )
    write.setInput(0, upstream)

    nuke.execute(write, first_frame, last_frame)
    nuke.delete(write)

    # Collect rendered files
    paths = []
    for fr in range(first_frame, last_frame + 1):
        fpath = f"{seq_dir}/{base_name}.{fr:04d}.png"
        if os.path.isfile(fpath):
            paths.append(fpath)

    print(f"  [LOG] Written {len(paths)} frames to {seq_dir}/")
    return paths


def _set_knob(node, knob_name, value):
    """Set a knob value only if it exists (version-safe)."""
    k = node.knob(knob_name)
    if k is not None:
        k.setValue(value)
