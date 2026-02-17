📋 Informe de Arquitectura del Proyecto
Objetivo: Crear un sistema en Nuke que ingiera workflows de ComfyUI (JSON API format) y genere dinámicamente nodos (Gizmos/Groups) funcionales.
Filosofía: "Input Agnostic" – El nodo asume que el artista ya preparó la data (color, rango, canales) antes de conectarla.

1. Estructura de Archivos Recomendada
Plaintext
antigravity_bridge/
├── agent.md                  # Cerebro del proyecto (Prompt Maestro)
├── docs/
│   └── comfy_api_ref.txt     # Tu documentación de la API (Raw text)
│   └── openapi-cloud.yaml.txt
│   └── overview.txt

├── python/
│   ├── __init__.py
│   ├── config.py             # Manejo de API Keys y Endpoints
│   ├── comfy_client.py       # Wrapper de requests (Upload, Queue, Poll)
│   ├── node_builder.py       # Lee JSON -> Crea Grupo en Nuke
│   └── utils.py              # Hash de archivos, temporales, helpers
├── gizmos/                   # Carpeta para guardar los .nk generados (opcional)
└── workflows/                # Carpeta donde tiras los .json de Comfy
2. Componentes Clave
El "Builder" (node_builder.py):

Lee el JSON.

Identifica nodos LoadImage.

Crea un Group en Nuke.

Genera Input nodes con nombres basados en el título del nodo en Comfy (ej: Plate_sRGB, Mask_BW, Depth_Normalized).

Feature Clave: Agrega una pestaña "Info" o tooltips en los inputs recordando: "Input must be sRGB / 0-1 range / PNG compatible".

El "Runner" (comfy_client.py):

Al presionar "Render":

Renderiza cada input conectado a una ruta temporal (/tmp/hash.png).

Calcula SHA256.

Sube a /api/assets (si no existe ya).

Inyecta los nombres/hashes en el JSON.

Dispara el trabajo a /api/prompt con un client_id único.

El Monitor (Thread en Nuke):

Consulta /api/history o usa WebSockets.

Descarga el output final.

Actualiza el nodo Read dentro del Grupo.

🧠 Archivo Maestro: agent.md
Copia el siguiente contenido en tu archivo agent.md. Este archivo servirá de contexto para que tu LLM (Cursor, Windsurf, o ChatGPT) sepa exactamente cómo programar el proyecto.

Markdown
# Project: Antigravity (Nuke to ComfyUI Cloud Bridge)

## 1. Context & Goal
We are building a production-ready integration between **Foundry Nuke** and **ComfyUI Cloud**. 
The goal is to allow Nuke artists to execute ComfyUI workflows directly inside Nuke via dynamically generated Group nodes.

**Core Philosophy:** - The Python backend handles API communication, file uploads, and JSON patching.
- The Nuke Artist handles image pre-processing (Color Management, Resizing, Channel shuffling) using standard Nuke nodes BEFORE connecting them to our tool.
- The tool acts as a "dumb pipe" for pixel data: What comes in (converted to temp PNG) is what goes to the cloud.

## 2. Technical Stack
- **Host App:** Foundry Nuke (Python 2.7 or 3.x depending on version, aim for Nuke 13+ Python 3 compatibility).
- **Language:** Python 3.
- **External API:** ComfyUI Cloud API (Standard ComfyUI API with specific cloud nuances like asset hashing).
- **Libraries:** `requests`, `json`, `os`, `hashlib`, `threading` (for non-blocking UI updates).

## 3. Documentation Reference
Refer to the file `docs/comfy_api_ref.txt`, `docs/openapi-cloud.yaml.txt`, `docs/overview.txt` for all specific endpoint definitions, payload structures, and cloud constraints (e.g., hash-based storage, ignored subfolders).

## 4. Architecture Modules

### A. Configuration (`config.py`)
- Handle API Keys via Environment Variable: `COMFY_CLOUD_API_KEY`.
- Fallback to a user config file or Nuke UI prompt if not found.
- Base URL management.

### B. Node Builder (`node_builder.py`)
- Function: `create_nuke_node_from_json(json_path)`
- **Logic:**
  1. Parse the ComfyUI API-Format JSON.
  2. Identify all `LoadImage` nodes.
  3. Create a Nuke `Group` node.
  4. Create `Input` nodes inside the Group corresponding to the `LoadImage` nodes.
  5. **Crucial:** Use the Comfy Node Title (e.g., "Mask", "ControlNet_Depth") to name the Nuke Inputs.
  6. Add a "Render" button (Python Script Knob) that triggers the execution.
  7. Add a visible "Info/Help" text knob inside the node warning the user: 
     *"MANUAL PREP REQUIRED: Ensure inputs are sRGB/Linear-converted as needed by the model. Masks should be RGB (B&W)."*
  8. Store the original JSON payload inside a hidden knob in the Group.

### C. Execution Engine (`comfy_client.py`)
- Function: `execute_workflow(group_node)`
- **Logic:**
  1. **Input Scrape:** Iterate through connected inputs of the Group.
  2. **Render Temp:** Write out each input to a temporary PNG (8-bit or 16-bit depending on needs) in a local temp folder.
  3. **Hash & Check:** Calculate SHA256 of the temp file. Check Comfy Cloud if asset exists (optimistic approach).
  4. **Upload:** If not exists, upload via `/api/assets` or `/api/upload/image`.
  5. **Patch JSON:** Inject the cloud filenames/hashes into the workflow JSON stored in the node.
  6. **Queue:** POST to `/api/prompt` with a unique `client_id`.
  7. **Monitor:** Poll for status or listen to WebSocket.
  8. **Download:** Retrieve result, save to local show path, and update the internal `Read` node.

## 5. Specific Constraints & Rules

1.  **Color Management:** DO NOT implement automatic ACES-to-sRGB conversion in Python. The script simply renders the input "Raw" to a PNG. The artist must place an `OCIOColorSpace` node before our tool's input.
2.  **Authentication:** Never hardcode API keys.
3.  **Error Handling:** If the API returns 402 (Payment Required) or 500, show a pop-up message in Nuke (`nuke.message`).
4.  **Threading:** The API polling/waiting must happen in a separate thread so Nuke does not freeze (Result UI update must be wrapped in `nuke.executeInMainThread`).
5.  **Clean Up:** Temporary PNGs created for upload should be cleaned up after a successful run.

## 6. Implementation Steps (Agent Instructions)
1.  Start by creating the `config.py` to secure the connection.
2.  Build the `comfy_client.py` wrapper functions (upload, prompt, history).
3.  Develop the `node_builder.py` to successfully parse a sample JSON and build the Nuke structure.
4.  Link the "Render" button to the execution logic.