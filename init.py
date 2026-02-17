"""ComfyBridge Cloud — Nuke startup (init.py).

Source this from your ~/.nuke/init.py:
    exec(open("K:/Trabajos/Code/ComfyBridge_Cloud/init.py").read())

Or add this line to ~/.nuke/init.py:
    nuke.pluginAddPath("K:/Trabajos/Code/ComfyBridge_Cloud")
"""

import sys
import os
import nuke

# Add project root to Python path
_ROOT = os.path.dirname(__file__).replace("\\", "/")
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# Add deps folder (local pip install --target deps)
_DEPS = os.path.join(_ROOT, "deps").replace("\\", "/")
if os.path.isdir(_DEPS) and _DEPS not in sys.path:
    sys.path.insert(0, _DEPS)

print(f"[ComfyBridge] Loaded from {_ROOT}")