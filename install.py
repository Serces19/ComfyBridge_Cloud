"""ComfyBridge Cloud — One-click installer.

Run once:  python install.py
What it does:
  1. Installs Python deps into local deps/ folder
  2. Creates .env template (if missing)
  3. Patches ~/.nuke/init.py and menu.py to load ComfyBridge
"""

import os
import sys
import subprocess
import shutil

# ── Paths ────────────────────────────────────────────────────────────────────

ROOT = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")
DEPS_DIR = os.path.join(ROOT, "deps")

# Nuke user dir
if os.name == "nt":
    NUKE_DIR = os.path.expanduser("~/.nuke").replace("\\", "/")
else:
    NUKE_DIR = os.path.expanduser("~/.nuke")

# Lines we inject into Nuke startup files
INIT_MARKER = "# ComfyBridge Cloud — init"
INIT_LINE = f'exec(open("{ROOT}/init.py").read())  {INIT_MARKER}'

MENU_MARKER = "# ComfyBridge Cloud — menu"
MENU_LINE = f'exec(open("{ROOT}/menu.py").read())  {MENU_MARKER}'


# ── Helpers ──────────────────────────────────────────────────────────────────

def step(msg):
    print(f"\n{'='*60}\n  {msg}\n{'='*60}")


def ensure_line_in_file(filepath, line, marker):
    """Append `line` to `filepath` if `marker` is not already present."""
    os.makedirs(os.path.dirname(filepath), exist_ok=True)

    if os.path.isfile(filepath):
        content = open(filepath).read()
        if marker in content:
            print(f"  Already configured: {filepath}")
            return False

    with open(filepath, "a") as f:
        f.write(f"\n{line}\n")
    print(f"  Updated: {filepath}")
    return True


# ── Steps ────────────────────────────────────────────────────────────────────

def install_deps():
    step("Installing Python dependencies into deps/")
    os.makedirs(DEPS_DIR, exist_ok=True)

    # Use pip to install into local deps/ folder
    subprocess.run(
        [sys.executable, "-m", "pip", "install",
         "--target", DEPS_DIR,
         "--upgrade",
         "requests", "python-dotenv"],
        check=True,
    )
    print(f"  Dependencies installed to: {DEPS_DIR}")


def create_env():
    step("Creating .env template")
    env_path = os.path.join(ROOT, ".env")
    if os.path.isfile(env_path):
        print(f"  .env already exists: {env_path}")
        return

    with open(env_path, "w") as f:
        f.write(
            "# ComfyBridge Cloud configuration\n"
            "# Get your key from: https://cloud.comfy.org/settings/api-keys\n"
            "COMFY_CLOUD_API_KEY=your-api-key-here\n"
        )
    print(f"  Created: {env_path}")
    print("  ⚠️  Edit .env and paste your API key!")


def patch_nuke():
    step(f"Patching Nuke config in {NUKE_DIR}")

    init_path = os.path.join(NUKE_DIR, "init.py")
    menu_path = os.path.join(NUKE_DIR, "menu.py")

    ensure_line_in_file(init_path, INIT_LINE, INIT_MARKER)
    ensure_line_in_file(menu_path, MENU_LINE, MENU_MARKER)


def create_dirs():
    step("Creating directories")
    for d in ["output", "workflows"]:
        path = os.path.join(ROOT, d)
        os.makedirs(path, exist_ok=True)
        print(f"  {d}/")


def verify():
    step("Verification")
    checks = [
        ("deps/requests", os.path.isdir(os.path.join(DEPS_DIR, "requests"))),
        (".env exists", os.path.isfile(os.path.join(ROOT, ".env"))),
        ("~/.nuke/init.py", os.path.isfile(os.path.join(NUKE_DIR, "init.py"))),
        ("~/.nuke/menu.py", os.path.isfile(os.path.join(NUKE_DIR, "menu.py"))),
    ]
    all_ok = True
    for name, ok in checks:
        status = "✓" if ok else "✗"
        print(f"  {status}  {name}")
        if not ok:
            all_ok = False

    if all_ok:
        print("\n  🎉 Installation complete! Restart Nuke to activate.")
    else:
        print("\n  ⚠️  Some checks failed — review output above.")


# ── Main ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print(f"ComfyBridge Cloud Installer")
    print(f"Project: {ROOT}")

    install_deps()
    create_env()
    create_dirs()
    patch_nuke()
    verify()
