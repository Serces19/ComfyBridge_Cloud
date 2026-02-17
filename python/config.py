"""Configuration for ComfyUI Cloud API.

Load order (first found wins):
1. Environment variable (set by studio launcher, pipeline, or shell)
2. .env file next to this package (per-workstation config)
3. Raises ValueError on first API call if neither is set
"""

import os

_PACKAGE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_dotenv():
    """Parse .env file (KEY=VALUE lines) — no external dependency."""
    env_path = os.path.join(_PACKAGE_DIR, ".env")
    if not os.path.isfile(env_path):
        return
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip()
            # Only set if not already in env (env vars take priority)
            if key not in os.environ:
                os.environ[key] = value


_load_dotenv()

BASE_URL = os.getenv("COMFY_CLOUD_BASE_URL", "https://cloud.comfy.org")
API_KEY = os.getenv("COMFY_CLOUD_API_KEY", "")


def get_headers(content_type: str = "application/json") -> dict:
    """Return auth headers for API requests."""
    if not API_KEY:
        raise ValueError(
            "COMFY_CLOUD_API_KEY not set.\n"
            "Options:\n"
            "  1. Create a .env file (copy from .env.example)\n"
            "  2. Set env var: $env:COMFY_CLOUD_API_KEY='your-key'\n"
            "  3. Studio launcher sets it automatically"
        )
    h = {"X-API-Key": API_KEY}
    if content_type:
        h["Content-Type"] = content_type
    return h
