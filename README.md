# ComfyBridge Cloud

> Run ComfyUI workflows from inside Nuke — renders locally, processes in the cloud, results back into your comp.

ComfyBridge Cloud bridges Foundry Nuke and [ComfyUI Cloud](https://cloud.comfy.org), letting compositors run AI-powered workflows (depth estimation, inpainting, upscaling, style transfer, video generation) without leaving the Nuke DAG.

---

## Features

- **Zero-config GPU** — Runs on ComfyUI Cloud infrastructure. No local GPU required.
- **Native Nuke integration** — Group nodes with knobs, frame pipes, and Read node outputs.
- **Image & Video workflows** — Supports `LoadImage`, `VHS_LoadVideo`, text prompts, and all output types.
- **Frame pipe rendering** — Renders Nuke frame ranges as MP4 or PNG sequences for upload.
- **In-node progress log** — Real-time timestamped progress directly in the Group node UI.
- **Smart output naming** — Downloads as `WorkflowName_001.mp4` instead of cloud hashes.
- **One-click installer** — `python install.py` sets up everything.

---

## Architecture

```mermaid
graph LR
    subgraph Nuke
        A[Group Node] --> B[nuke_render]
        A --> C[nuke_execute]
        A --> D[nuke_group]
    end

    subgraph Python Layer
        C --> E[comfy_client]
        E --> F[config]
        G[workflow_parser] --> D
    end

    subgraph Cloud
        E -- "upload / queue / poll / download" --> H[ComfyUI Cloud API]
        H --> I[GPU Workers]
    end

    style A fill:#2d5aa0,color:#fff
    style H fill:#e67e22,color:#fff
    style I fill:#27ae60,color:#fff
```

### Execution Flow

```mermaid
sequenceDiagram
    participant Artist
    participant Nuke as Nuke Group Node
    participant Render as nuke_render
    participant Exec as nuke_execute
    participant API as ComfyUI Cloud

    Artist->>Nuke: Click "Render"
    Nuke->>Render: Render frame range → MP4/PNG
    Nuke->>Exec: execute_from_group()
    Exec->>Exec: Patch prompts into workflow JSON
    Exec->>API: Upload input files
    Exec->>API: Queue workflow (prompt_id)
    
    loop Poll every 2s
        Exec->>API: GET /history/{prompt_id}
        API-->>Exec: status (queued / running / done)
        Exec-->>Nuke: Update log knob
    end

    API-->>Exec: Job complete
    Exec->>API: Download outputs
    Exec-->>Nuke: Update Read node + output selector
    Artist->>Nuke: Click "Create Read Node"
    Nuke-->>Artist: Read node in DAG with correct frame range
```

---

## Project Structure

```
ComfyBridge_Cloud/
├── install.py              # One-click installer
├── init.py                 # Nuke startup (adds paths)
├── menu.py                 # Nuke menu (ComfyBridge > Load Workflow)
├── .env                    # API key config (gitignored)
├── .env.example            # Template for .env
├── requirements.txt        # Python dependencies
│
├── python/                 # Core Python package
│   ├── __init__.py
│   ├── config.py           # API key + base URL loader
│   ├── workflow_parser.py  # Analyze workflow JSON → WorkflowInfo
│   ├── comfy_client.py     # Cloud API: upload, queue, poll, download
│   ├── nuke_group.py       # Build Nuke Group node with knobs & UI
│   ├── nuke_execute.py     # Orchestrate render → upload → poll → download
│   ├── nuke_render.py      # Render Nuke frames to MP4 / PNG sequences
│   ├── node_builder.py     # Node creation utilities
│   └── utils.py            # Shared helpers
│
├── workflows/              # ComfyUI workflow JSONs (API format)
│   ├── DepthAnything_video.json
│   ├── sample_img2img.json
│   ├── sample_txt2img.json
│   └── image_qwen_image_instantx_inpainting_controlnet.json
│
├── deps/                   # Local pip install target (auto-created)
├── output/                 # Default output directory
├── gizmos/                 # Nuke gizmos (future)
└── docs/                   # Documentation assets
```

### Module Responsibilities

| Module | Depends on Nuke? | Purpose |
|--------|:-:|---------|
| `config.py` | No | Load API key from `.env` or environment |
| `workflow_parser.py` | No | Parse workflow JSON, detect inputs/outputs/prompts |
| `comfy_client.py` | No | Cloud API client (upload, queue, poll, download) |
| `nuke_group.py` | Yes | Build Group node, knobs, buttons, callbacks |
| `nuke_execute.py` | Yes | Render → upload → queue → poll → download → update UI |
| `nuke_render.py` | Yes | Render Nuke frames to MP4 (Write node) or PNG sequence |
| `utils.py` | No | Shared utilities |

---

## Installation

### Prerequisites

- **Nuke 13+** (tested on 15.2)
- **Python 3.10+** (ships with Nuke)
- **ComfyUI Cloud API key** — get one at [cloud.comfy.org](https://cloud.comfy.org/settings/api-keys)

### Automatic Install

```bash
git clone https://github.com/your-user/ComfyBridge_Cloud.git
cd ComfyBridge_Cloud
python install.py
```

The installer will:
1. Install `requests` into a local `deps/` folder
2. Create a `.env` file from the template
3. Patch `~/.nuke/init.py` and `~/.nuke/menu.py`
4. Create `output/` and `workflows/` directories
5. Run verification checks

Then edit `.env` and paste your API key:

```env
COMFY_CLOUD_API_KEY=comfyui-xxxxxxxxxxxx
```

### Manual Install

If you prefer manual setup:

**1. Install dependencies:**
```bash
pip install --target deps requests
```

**2. Edit `~/.nuke/init.py`:**
```python
exec(open("K:/path/to/ComfyBridge_Cloud/init.py").read())
```

**3. Edit `~/.nuke/menu.py`:**
```python
exec(open("K:/path/to/ComfyBridge_Cloud/menu.py").read())
```

**4. Configure API key:**
```bash
cp .env.example .env
# Edit .env with your API key
```

---

## Usage

### Loading a Workflow

1. In Nuke: **Nodes toolbar → ComfyBridge → Load Workflow...**
2. Select a `.json` workflow file (API format, exported from ComfyUI)
3. A Group node appears in the DAG, positioned near your selection

### Workflow Node UI

The Group node exposes these controls:

| Section | Knobs | Description |
|---------|-------|-------------|
| **Prompts** | Text fields | Editable text prompts (auto-detected from workflow) |
| **Video Input** | File picker / Frame pipe | Choose between a video file or Nuke frame range |
| **Frame Range** | Start / End frames | Frame range for frame-pipe mode |
| **Render** | Format selector + Render button | Choose MP4 or PNG sequence, then execute |
| **Status** | Status label + Log | Real-time progress with timestamps |
| **Output** | Dir picker + Selector | Browse outputs, open folder, create Read node |

### Frame Pipe Mode

When **Use Frame Pipe** is checked:
- Nuke renders the connected input through its own pipeline
- Frames are encoded as MP4 (or PNG sequence) and uploaded
- The output frame count is stored so Read nodes get the correct range

### Output Actions

| Button | Action |
|--------|--------|
| **Open Folder** | Opens the output directory in your file explorer |
| **Create Read Node** | Creates a Read node at root DAG level, positioned next to the Group, with correct frame range |

### Supported Workflow Node Types

| ComfyUI Node | Detected As | Nuke Input |
|-------------|-------------|------------|
| `LoadImage` | Image input | Nuke pipe → rendered PNG |
| `VHS_LoadVideo` | Video input | Nuke pipe → rendered MP4 or file picker |
| `CLIPTextEncode` | Text prompt | Editable text knob |
| `SaveImage` / `PreviewImage` | Image output | Downloaded to output dir |
| `VHS_VideoCombine` | Video output | Downloaded to output dir |

---

## Adding Custom Workflows

1. Open your workflow in [ComfyUI](https://cloud.comfy.org)
2. Export as **API format JSON** (not the regular save format)
3. Drop the `.json` file into the `workflows/` folder
4. Load it from Nuke via the ComfyBridge menu

ComfyBridge automatically detects:
- All `LoadImage` / `VHS_LoadVideo` nodes → creates Nuke inputs
- All `CLIPTextEncode` nodes → creates editable prompt knobs
- All output nodes → downloads and populates the output selector

---

## Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `COMFY_CLOUD_API_KEY` | *(required)* | Your ComfyUI Cloud API key |
| `COMFY_CLOUD_BASE_URL` | `https://cloud.comfy.org` | API base URL |

Priority: Environment variable > `.env` file.

### .env File

Located at the project root. Parsed by `config.py` at import time:

```env
COMFY_CLOUD_API_KEY=comfyui-xxxxxxxxxxxx
# COMFY_CLOUD_BASE_URL=https://cloud.comfy.org
```

---

## Troubleshooting

| Issue | Fix |
|-------|-----|
| **"COMFY_CLOUD_API_KEY not set"** | Create `.env` file or set environment variable |
| **Group node doesn't appear** | Check `~/.nuke/init.py` and `menu.py` have the exec() lines |
| **Read node shows 1 frame** | Re-render the workflow — frame count is stored at render time |
| **Import errors in Script Editor** | Verify `deps/` folder exists and contains `requests` |
| **Node name errors (emoji/unicode)** | Names are auto-sanitized; update to latest version |

---

## Development

### Running Tests Outside Nuke

```bash
# Standalone API test (no Nuke required)
uv run python test_standalone.py

# Video workflow test
uv run python test_video.py
```

### Project Dependencies

```
requests          # HTTP client for Cloud API
python-dotenv     # Optional: .env file parsing (also has built-in parser)
```

---

## License

MIT

---

## Acknowledgments

- [ComfyUI](https://github.com/comfyanonymous/ComfyUI) — The open-source AI node editor
- [ComfyUI Cloud](https://cloud.comfy.org) — Serverless GPU infrastructure
- [Foundry Nuke](https://www.foundry.com/products/nuke) — Industry-standard compositing
