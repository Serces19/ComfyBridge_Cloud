"""ComfyBridge Cloud — Nuke menu (menu.py).

Source this from your ~/.nuke/menu.py:
    exec(open("K:/Trabajos/Code/ComfyBridge_Cloud/menu.py").read())
"""

import os
import nuke


def _load_workflow():
    """Open file browser, pick a workflow JSON, create the Group node."""
    default_dir = os.path.join(
        os.path.dirname(__file__), "workflows"
    ).replace("\\", "/")

    path = nuke.getFilename(
        "Select ComfyUI Workflow",
        "*.json",
        default_dir,
    )
    if not path:
        return  # user cancelled

    import python.node_builder as nb
    group = nb.build_group(path)
    if group:
        nuke.message(f"Created node: {group.name()}")


# --- Add to Nuke toolbar ---
toolbar = nuke.toolbar("Nodes")
comfy_menu = toolbar.addMenu("ComfyBridge", icon="")
comfy_menu.addCommand("Load Workflow...", _load_workflow)
