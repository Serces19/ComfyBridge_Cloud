"""Analyze ComfyUI workflow JSON — detect inputs, prompts, and outputs.

Pure Python, no Nuke dependency.
"""

from dataclasses import dataclass, field


@dataclass
class WorkflowInfo:
    """Result of workflow analysis."""
    load_images: dict[str, str] = field(default_factory=dict)   # {node_id: title}
    load_videos: dict[str, str] = field(default_factory=dict)   # {node_id: title}
    text_prompts: dict[str, dict] = field(default_factory=dict) # {node_id: {title, text}}
    output_nodes: list[str] = field(default_factory=list)       # [node_id, ...]
    video_outputs: list[str] = field(default_factory=list)      # [node_id, ...]


# Node class_type sets for detection
_IMAGE_INPUT_TYPES = {"LoadImage"}
_VIDEO_INPUT_TYPES = {"VHS_LoadVideo"}
_PROMPT_TYPES = {"CLIPTextEncode"}
_IMAGE_OUTPUT_TYPES = {"SaveImage", "PreviewImage", "SaveAnimatedWEBP"}
_VIDEO_OUTPUT_TYPES = {"VHS_VideoCombine"}


def analyze_workflow(workflow: dict) -> WorkflowInfo:
    """Scan workflow JSON and classify all nodes into input/prompt/output."""
    info = WorkflowInfo()

    for node_id, node_data in workflow.items():
        if not isinstance(node_data, dict):
            continue

        class_type = node_data.get("class_type", "")
        title = node_data.get("_meta", {}).get("title") or f"Node_{node_id}"
        inputs = node_data.get("inputs", {})

        if class_type in _IMAGE_INPUT_TYPES:
            info.load_images[node_id] = title

        elif class_type in _VIDEO_INPUT_TYPES:
            info.load_videos[node_id] = title

        elif class_type in _PROMPT_TYPES:
            info.text_prompts[node_id] = {
                "title": title,
                "text": inputs.get("text", ""),
            }

        elif class_type in _IMAGE_OUTPUT_TYPES:
            info.output_nodes.append(node_id)

        elif class_type in _VIDEO_OUTPUT_TYPES:
            info.video_outputs.append(node_id)

    return info
