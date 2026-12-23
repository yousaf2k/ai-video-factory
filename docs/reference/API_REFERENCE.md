# API Reference

> 📚 [Docs Index](../DOCS_INDEX.md) › Reference › API Reference
## Overview

This document provides detailed API documentation for all modules in the AI Video Factory system.

## Core Modules

### story_engine.py

```python
build_story(idea: str, director: str = "default") -> dict
```

Builds a complete story from a video idea — the one-click composition of the
two story stages below (identical LLM call sequence).

```python
generate_master_script(idea: str, director: str = "default",
                       target_length: int = None,
                       master_script_director: str = None) -> dict
```

Story stage 1: writes the master script (title, style, cast seeds and the
script text). `master_script_director=None` resolves from the scene director's
family (`resolve_master_script_director`).

```python
generate_scenes(idea: str, master_script: str, director: str = "default",
                target_length: int = None, aspect_ratio: str = "16:9",
                master_data: dict = None) -> dict
```

Story stage 2: breaks the saved master script into scenes; authoritative for
title, style, cast and scenes. See [Story Stages](../features/STORY_STAGES.md)
for the REST routes (`/script/generate`, `/script`, `/scenes/generate`).

**Parameters:**
- `idea` (str): The video concept or idea
- `director` (str): Name of the director template to use (default: "default")

**Returns:**
- `dict`: Story object with keys:
  - `title` (str): Story title
  - `logline` (str): One-sentence summary
  - `characters` (list): List of character descriptions
  - `setting` (dict): Setting details (time, place, atmosphere)
  - `story_arc` (dict): Beginning, middle, end structure
  - `themes` (list): Key themes

**Example:**
```python
from core.story_engine import build_story

story = build_story("A sunset over the ocean")
print(story['title'])  # "Eternal Horizons"
```

The story's `scenes` list is the visual scene breakdown used for shot planning —
each scene carries `location`, `characters`, `action`, `emotion`, and narration /
dialogue.

---

### shot_planner.py

```python
plan_shots(
    scene_graph: list,
    max_shots: int = None,
    shots_director: str = "default"
) -> list
```

Plans detailed shots with camera movements and prompts.

**Parameters:**
- `scene_graph` (list): Scene list from the story (`story['scenes']`)
- `max_shots` (int, optional): Maximum number of shots to create
- `shots_director` (str): Name of the shots director template to use

**Returns:**
- `list`: List of shot objects, each with:
  - `shot` (int): Shot number
  - `scene` (int): Scene number this shot belongs to
  - `image_prompt` (str): Detailed description for image generation
  - `motion_prompt` (str): Camera movement and action
  - `camera` (str): Camera type(s) for LoRA
  - `duration` (float): Length in seconds

**Example:**
```python
from core.shot_planner import plan_shots

shots = plan_shots(story['scenes'])
for shot in shots:
    print(f"Shot {shot['shot']}: {shot['camera']}")
```

---

### image_generator.py

```python
generate_image(
    prompt: str,
    output_path: str,
    aspect_ratio: str = None,
    resolution: str = None,
    mode: str = None,
    seed: int = None
) -> str
```

Generate a single image from a prompt.

**Parameters:**
- `prompt` (str): Text description of the image
- `output_path` (str): Full path to save the image
- `aspect_ratio` (str, optional): Override config aspect ratio
- `resolution` (str, optional): Override config resolution
- `mode` (str, optional): "gemini" or "comfyui" (None uses config)
- `seed` (int, optional): Random seed for reproducibility

**Returns:**
- `str`: Path to generated image, or None if failed

**Example:**
```python
from core.image_generator import generate_image

image_path = generate_image(
    prompt="A sunset over the ocean",
    output_path="output/sunset.png",
    aspect_ratio="16:9",
    resolution="1280"
)
```

---

```python
generate_image_variations(
    prompt: str,
    output_dir: str,
    count: int = 1,
    mode: str = None,
    negative_prompt: str = "",
    shot_idx: int = 1
) -> list
```

Generate multiple image variations with different seeds.

**Parameters:**
- `prompt` (str): Text description
- `output_dir` (str): Directory to save images
- `count` (int): Number of variations to generate
- `mode` (str): "gemini" or "comfyui"
- `negative_prompt` (str): Negative prompt for ComfyUI
- `shot_idx` (int): Shot index for naming

**Returns:**
- `list`: List of generated image paths

**Example:**
```python
from core.image_generator import generate_image_variations

paths = generate_image_variations(
    prompt="A sunset over the ocean",
    output_dir="output/images",
    count=3,
    shot_idx=1
)
# Returns: ["shot_001_001.png", "shot_001_002.png", "shot_001_003.png"]
```

---

```python
generate_images_for_shots(
    shots: list,
    output_dir: str,
    mode: str = None,
    negative_prompt: str = "",
    images_per_shot: int = 1
) -> list
```

Generate images for all shots in the list.

**Parameters:**
- `shots` (list): List of shot dictionaries with 'image_prompt'
- `output_dir` (str): Directory to save images
- `mode` (str): "gemini" or "comfyui"
- `negative_prompt` (str): Negative prompt for ComfyUI
- `images_per_shot` (int): Number of variations per shot

**Returns:**
- `list`: Updated shots list with 'image_paths' field added

**Example:**
```python
from core.image_generator import generate_images_for_shots

shots = generate_images_for_shots(
    shots=shots,
    output_dir="output/project/images",
    images_per_shot=2
)
```

---

### prompt_compiler.py

```python
load_workflow(path: str, video_length_seconds: float = None) -> dict
```

Load ComfyUI workflow from JSON file and optionally set video length.

**Parameters:**
- `path` (str): Path to workflow JSON file
- `video_length_seconds` (float, optional): Video length in seconds

**Returns:**
- `dict`: Workflow in ComfyUI API format

**Example:**
```python
from core.prompt_compiler import load_workflow

workflow = load_workflow("workflow/video/wan22_workflow.json", video_length_seconds=5.0)
```

---

```python
compile_workflow(
    template: dict,
    shot: dict,
    video_length_seconds: float = None
) -> dict
```

Compile workflow with shot-specific parameters (LoRAs, prompts, image).

**Parameters:**
- `template` (dict): Base workflow template
- `shot` (dict): Shot object with:
  - `image_path` (str): Path to input image
  - `camera` (str): Camera type(s) for LoRA loading
  - `motion_prompt` (str): Motion description
- `video_length_seconds` (float, optional): Override shot duration

**Returns:**
- `dict`: Compiled workflow ready for ComfyUI

**Multi-Camera Support:**
- Single camera: `"drone"`
- Multiple cameras: `"drone, orbit"` or `["dolly", "zoom"]`
- Sequential assignment to LORA_NODES pairs

**Example:**
```python
from core.prompt_compiler import compile_workflow

compiled = compile_workflow(
    template=workflow,
    shot={
        "image_path": "output/shot_001.png",
        "camera": "drone, orbit",
        "motion_prompt": "Flying over mountains"
    },
    video_length_seconds=6.0
)
```

---

### comfy_client.py

```python
submit(workflow: dict, server: ComfyUIServer = None) -> dict
```

Submit workflow to ComfyUI for execution.

**Parameters:**
- `workflow` (dict): ComfyUI workflow in API format
- `server` (ComfyUIServer, optional): Server to submit to — the default is the *current* server (see Server routing below)

**Returns:**
- `dict`: ComfyUI's response, with `prompt_id` and `number` (position in its queue)

**Example:**
```python
from core.comfy_client import submit

response = submit(compiled_workflow)
prompt_id = response['prompt_id']
```

**Server routing:** every request `comfy_client` makes goes to the *current*
server — the one bound by `comfyui_servers.use_server()` / `bind()` — and to the
default server (`COMFY_URL`) when none is bound. `submit`, `cancel_prompt`,
`cancel_all`, `interrupt_generation`, `clear_queue` and the directory helpers
also accept an explicit `server`. A submitted prompt id is reported to the
bound item (`comfyui_servers.report_prompt`), which is what makes targeted
cancel and resume work. See [comfyui_servers.py](#comfyui_serverspy).

---

```python
cancel_prompt(prompt_id: str, server: ComfyUIServer = None) -> bool
```

Stop one prompt without touching the server's other work: removed from the queue while pending, interrupted while running.

**Parameters:**
- `prompt_id` (str): Prompt ID from `submit()`
- `server` (ComfyUIServer, optional): Server that holds the prompt — the default is the current server

**Returns:**
- `bool`: `False` when the server no longer knows the prompt

```python
cancel_all(server: ComfyUIServer = None) -> bool
```

Stop everything on one server: interrupt its running prompt and clear its queue. The legacy whole-server cancel.

---

```python
wait_for_prompt_completion(
    prompt_id: str,
    timeout: int = 1800,
    check_interval: float = 0.5
) -> dict
```

Wait for ComfyUI to finish rendering and retrieve output.

**Parameters:**
- `prompt_id` (str): Prompt ID from `submit()`
- `timeout` (int): Maximum wait time in seconds
- `check_interval` (float): Polling interval in seconds

**Returns:**
- `dict`: Result with keys:
  - `success` (bool): Whether rendering succeeded
  - `outputs` (list): List of output file paths
  - `error` (str): Error message if failed

**Example:**
```python
from core.comfy_client import wait_for_prompt_completion

result = wait_for_prompt_completion(prompt_id, timeout=1800)
if result['success']:
    print(f"Video saved: {result['outputs'][0]}")
```

---

```python
get_video_path(prompt_id: str) -> str
```

Get the output video file path for a prompt.

**Parameters:**
- `prompt_id` (str): Prompt ID from `submit()`

**Returns:**
- `str`: Path to video file, or None if not found

**Example:**
```python
from core.comfy_client import get_video_path

video_path = get_video_path(prompt_id)
```

---

### project_manager.py

```python
class ProjectManager:
    def __init__(self, projects_dir: str = None)
    def create_project(self, idea: str, project_id: str = None, ...) -> tuple
    def get_project(self, project_id: str) -> dict
    def load_project(self, project_id: str) -> dict
    def save_story(self, project_id: str, story_json: dict)
    def save_shots(self, project_id: str, shots: list)
    def get_latest_project(self) -> dict
```

Manages project creation, storage, and retrieval (atomic file locking, crash
recovery, thumbnails, selective regeneration). The web UI's REST API
(`web_ui/backend/api/projects.py`) wraps these methods — use it as the
programmatic interface.

**Methods:**

**`create_project(idea: str, ...) -> tuple`**
- Creates a new project (directors, duration, aspect ratio, video generation type)
- Returns `(project_id, meta)`

**`save_story(project_id: str, story_json: dict)`**
- Saves the story document to the project

**`save_shots(project_id: str, shots: list)`**
- Saves the shot list to the project

**`get_project(project_id: str) -> dict`**
- Returns complete project information

**`get_latest_project() -> dict`**
- Returns the most recently updated project

**Example:**
```python
from core.project_manager import ProjectManager

sm = ProjectManager()
project_id, meta = sm.create_project("A sunset over the ocean")
sm.save_story(project_id, story_data)
info = sm.get_project(project_id)
```

---

### narration_generator.py

```python
generate_narration_script(
    story_json: dict,
    shots: list,
    total_duration: int = None,
    director_name: str = "default"
) -> str
```

Generate the narration script from the story and shots.

**Parameters:**
- `story_json` (dict): Story object
- `shots` (list): List of shot objects
- `total_duration` (int, optional): Target total duration in seconds
- `director_name` (str): Director template to use

**Returns:**
- `str`: Full narration script text

---

```python
generate_narration_audio(
    script: str,
    output_path: str,
    tts_method: str = "local",
    tts_workflow: str = "default",
    voice: str = "default"
) -> str
```

Convert narration script to audio using TTS.

**Parameters:**
- `script` (str): Narration text
- `output_path` (str): Path to save audio
- `tts_method` (str): "local", "comfyui", or "elevenlabs"
- `tts_workflow` (str): Voice workflow name (comfyui mode)
- `voice` (str): Voice name or ID

**Returns:**
- `str`: Path to generated audio file

---

### comfyui_servers.py

The ComfyUI server pool: which servers exist, what each one may generate, and
which one an item runs on. The user-facing behaviour is described in the
[Configuration Guide](../getting-started/CONFIGURATION.md#multiple-comfyui-servers).

```python
load_servers() -> List[ComfyUIServer]        # default server first
get_server(server_id: str) -> Optional[ComfyUIServer]
add_server(data: dict) -> ComfyUIServer      # ServerAlreadyExists on a duplicate URL
update_server(server_id: str, data: dict) -> Tuple[ComfyUIServer, Dict[str, str]]
delete_server(server_id: str) -> None        # ValueError for the default server
```

CRUD for the pool. `data` holds any of `name`, `url`, `output_dir`, `input_dir`,
`enabled`, `max_concurrent`, `asset_types`. For the default server,
`update_server` does not store the URL / folders / concurrency: it returns the
`.env` changes to apply (`COMFY_URL`, …) as its second value.

```python
select_server(asset_type: str = None, prefer_id: str = None, force: bool = False) -> Optional[ComfyUIServer]
```

Pick the server for the next item: enabled, online, allowed for the asset type
(`all`, `image`, `video`, `audio`, `background`, `music`) and with a free slot —
the one with the most free slots, or `prefer_id` when it qualifies. `force`
ignores a full server (manual start). `wait_reason(asset_type)` explains a
`None` result.

```python
use_server(server: ComfyUIServer, on_prompt=None)   # context manager
bind(server, on_prompt=None) -> ServerBinding       # ... unbind(binding)
```

Make `server` the current one for everything inside, so `comfy_client` and the
generators reach the right machine without threading a server through every
call. `on_prompt` is called with the prompt id as soon as one is submitted.

```python
reserve_server(asset_type: str = None) -> Tuple[ComfyUIServer, Callable]   # async
```

Hold a slot for a ComfyUI job outside the queue processor (e.g. library sound
generation); awaits a free server. Call the returned `release(server.id)` when
the job settles.

```python
asset_type_for(generation_type: str) -> Optional[str]   # "video" -> "video"
probe_server(url: str, timeout: float = PROBE_TIMEOUT) -> dict
server_status() -> List[dict]                           # live probe per server
```

**REST endpoints** (`web_ui/backend/api/comfyui.py`):

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/config/comfyui-servers` | `{servers, default_server_id, asset_types}` |
| `GET` | `/api/config/comfyui-servers/status` | `{servers}` — every server plus `online`, `error`, `comfyui_version`, `gpus[{name, vram_total, vram_free}]`, `queue_running`, `queue_pending`, `active` (items this app runs there), `capacity` |
| `POST` | `/api/config/comfyui-servers/test` | `{server_id}` or `{url}` → the same probe fields |
| `POST` | `/api/config/comfyui-servers` | Add: `{url, name?, max_concurrent?, asset_types?, output_dir?, input_dir?, enabled?}` → `201` server, `409` duplicate URL, `400` invalid |
| `PUT` | `/api/config/comfyui-servers/{id}` | Partial update with the same fields → server. The default server's URL / folders / concurrency are written to `.env` |
| `DELETE` | `/api/config/comfyui-servers/{id}` | Remove → `400` for the default server, `404` unknown |

A server object is `{id, name, url, enabled, max_concurrent, asset_types,
output_dir, input_dir, is_default}`. Queue items carry `comfyui_server_id` and
`comfyui_prompt_id`, and queue statistics include `comfyui_wait: {count, reason}`
while items are waiting for a server.

---

## Configuration Module

All configuration is centralized in `config.py`:

```python
import config

# API Configuration
api_key = config.GEMINI_API_KEY
model = config.GEMINI_TEXT_MODEL

# ComfyUI Configuration
comfy_url = config.COMFY_URL
workflow_path = config.WORKFLOW_PATH

# Image Generation
mode = config.IMAGE_GENERATION_MODE
aspect_ratio = config.IMAGE_ASPECT_RATIO
resolution = config.IMAGE_RESOLUTION

# Video Generation
shot_length = config.DEFAULT_SHOT_LENGTH
fps = config.VIDEO_FPS

# Camera LoRA System
lora_nodes = config.LORA_NODES
camera_mapping = config.CAMERA_LORA_MAPPING

# Dimensions
width, height = config.calculate_image_dimensions("16:9", "1280")
```

---

## Error Handling

Most functions return `None` or an error dict on failure:

```python
result = wait_for_prompt_completion(prompt_id)
if not result['success']:
    print(f"Error: {result['error']}")

image_path = generate_image(prompt, output_path)
if image_path is None:
    print("Image generation failed")
```

---

## Type Hints

The codebase uses Python type hints. Key types:

```python
from typing import Dict, List, Optional, Union

Shot = Dict[str, Any]
Story = Dict[str, Any]
ProjectID = str
PromptID = str
```

---

## See Also

- [Configuration Guide](../getting-started/CONFIGURATION.md)
- [Camera LoRA Guide](../guides/CAMERA_LORA_GUIDE.md)
- [Workflow Guide](../guides/WORKFLOW_GUIDE.md)

---
**Related docs:** [Configuration Guide](../getting-started/CONFIGURATION.md) · [Docs Index](../DOCS_INDEX.md) · [📚 Index](../DOCS_INDEX.md)
