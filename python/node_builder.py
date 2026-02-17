"""ComfyBridge — Nuke integration facade.

Backward-compatible re-exports from the modularized package.
Import this module to get all public functions.
"""

from .nuke_group import build_group, on_knob_changed
from .nuke_execute import execute_from_group

__all__ = ["build_group", "on_knob_changed", "execute_from_group"]
