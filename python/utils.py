"""Utility helpers: hashing, temp files."""

import hashlib
import os
import tempfile
import shutil

_TEMP_DIR = None


def get_temp_dir() -> str:
    """Get or create a temp directory for this session.

    Priority: NUKE_TEMP_DIR (writable in Nuke) > system temp.
    """
    global _TEMP_DIR
    if _TEMP_DIR is None or not os.path.exists(_TEMP_DIR):
        base = os.path.normpath(os.getenv("NUKE_TEMP_DIR") or tempfile.gettempdir())
        _TEMP_DIR = os.path.join(base, "comfybridge")
        os.makedirs(_TEMP_DIR, exist_ok=True)
    return _TEMP_DIR


def cleanup_temp():
    """Remove the session temp directory."""
    global _TEMP_DIR
    if _TEMP_DIR and os.path.exists(_TEMP_DIR):
        shutil.rmtree(_TEMP_DIR, ignore_errors=True)
        _TEMP_DIR = None


def sha256_file(filepath: str) -> str:
    """Return hex SHA256 digest of a file."""
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()
