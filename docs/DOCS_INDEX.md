# 📚 AI Video Factory — Documentation

Welcome to the AI Video Factory documentation. Start with the entry point for your goal below, or browse the full index.

> **For AI coding agents:** the canonical instruction file is [`AGENTS.md`](../AGENTS.md) at the repository root.

---

## 🗂️ Documentation Map

```
docs/
├── getting-started/    # New here? Quick start, setup checklist, configuration reference
├── setup/              # Backend & provider installation (ComfyUI, TTS, local LLMs)
├── guides/             # How-to guides: pipeline, camera LoRA, video length, MiniMax H3 prompts…
├── features/           # Feature documentation: Asset Library, Ref2Video, Then Vs Now, ASMR Glass Cutting
├── directors/          # Guides for the built-in story/shots directors
├── reference/          # API reference & security guide
└── development/        # Design & implementation plans for in-progress work
```

---

## 🎯 Quick Start for New Users

1. **[README.md](../README.md)** — Project overview and quick start
2. **[Quick Start](getting-started/QUICK_START.md)** — Get running in minutes
3. **[Setup Checklist](getting-started/SETUP_CHECKLIST.md)** — Step-by-step setup verification
4. **[Configuration Guide](getting-started/CONFIGURATION.md)** — Complete `config.py` reference
5. **[Example Ideas](getting-started/example_ideas.md)** — Sample video ideas to try

---

## 📖 Documentation by Category

### Getting Started (`getting-started/`)

| Document | Description |
|----------|-------------|
| [Quick Start](getting-started/QUICK_START.md) | Fastest path to your first video |
| [Netflix Quick Start](getting-started/QUICK_START_NETFLIX.md) | Netflix-style documentary walkthrough |
| [Setup Checklist](getting-started/SETUP_CHECKLIST.md) | Complete setup guide with checkboxes |
| [Configuration Guide](getting-started/CONFIGURATION.md) ⭐ | Complete `config.py` reference + multiple ComfyUI servers |
| [Example Ideas](getting-started/example_ideas.md) | Sample ideas for your first runs |

### Setup (`setup/`)

| Document | Description |
|----------|-------------|
| [ComfyUI Setup](setup/COMFYUI_SETUP_CHECKLIST.md) | ComfyUI installation and configuration |
| [ElevenLabs Setup](setup/ELEVENLABS_SETUP.md) | ElevenLabs TTS configuration |
| [Ollama Setup](setup/OLLAMA_SETUP.md) | Local LLM via Ollama |
| [LM Studio Setup](setup/LMSTUDIO_SETUP.md) | Local LLM via LM Studio |

### How-To Guides (`guides/`)

| Document | Description |
|----------|-------------|
| [Workflow Guide](guides/WORKFLOW_GUIDE.md) ⭐ | Complete 7-step pipeline overview |
| [LLM Providers](guides/LLM_PROVIDERS.md) ⭐ | Supported providers, `models.json` catalog, thinking control, streaming & raw logging |
| [Story & Scene Pipeline Diagrams](guides/STORY_SCENE_PIPELINE_DIAGRAMS.md) | Flow + sequence diagrams of story → scene graph → shot planning, with every LLM call marked |
| [Camera LoRA Guide](guides/CAMERA_LORA_GUIDE.md) ⭐ | Multi-camera LoRA system |
| [ComfyUI Image Guide](guides/COMFYUI_IMAGE_GUIDE.md) / [QuickRef](guides/COMFYUI_IMAGE_QUICKREF.md) | Image generation setup |
| [Video Length Guide](guides/VIDEO_LENGTH_GUIDE.md) / [QuickRef](guides/VIDEO_LENGTH_QUICKREF.md) / [Diagram](guides/VIDEO_LENGTH_DIAGRAM.md) | Video length configuration |
| [Auto Video Length](guides/AUTO_VIDEO_LENGTH_QUICK_GUIDE.md) | Automatic total-length targeting |
| [Project Guide](guides/SESSION_GUIDE.md) / [Visual Guide](guides/SESSION_VISUAL_GUIDE.md) | Project management |
| [GeminiWeb Image Generation](guides/GEMINI_WEB_SUMMARY.md) | Browser-automated image mode (`geminiweb`) |
| [Logging](guides/LOGGING_README.md) | Logging system — see also the [Logs Page](features/LOGS_PAGE.md) |
| **MiniMax H3 Prompt Guides** ([base](guides/Minimax_H3_VIDEO_PROMPT_WRITING_GUIDE_base_en.md), [ref](guides/Minimax_H3_VIDEO_PROMPT_WRITING_GUIDE_ref_en.md), [Singularity](guides/MiniMax_H3_Singularity_Prompt_Writing_Specification_Enhanced_EN.md)) | Prompt-writing rules for MiniMax H3 video |

### Features (`features/`)

| Document | Description |
|----------|-------------|
| [Story Stages](features/STORY_STAGES.md) 🆕 | Three-stage pipeline — Master Script Director → Scene Director → Shots Director, script editing, scene staleness, deprecated aliases |
| [Asset Library](features/ASSET_LIBRARY.md) 🆕 | Nested-category asset library and per-shot references |
| [Ref2Video & Video Generation Types](features/REF2VIDEO.md) 🆕 | t2v / i2v / r2v video generation setting — reference sheets, MiniMax H3 Ref2VA prompts, props, voices |
| [Movie Dialogue Layer](features/MOVIE_DIALOGUE.md) 🆕 | Screenplay-style `dialogue` on movie scenes — word budgets, verbatim carry-over, shot coverage checks, voice consistency, character voice references (Drama3 cloning), dialogue audio generation |
| [Shot Staging](features/SHOT_STAGING.md) 🆕 | Positions, eyelines and screen direction per shot, and clips that start on the previous clip's last frame |
| [Google Flow Image Generation](features/FLOW_IMAGE.md) 🆕 | `flow` image mode — browser automation of flow.google.com (projects, settings, Nano Banana models) |
| [Logs Page](features/LOGS_PAGE.md) 🆕 | Structured log viewer at `/log` — phase 1: LLM call inputs/outputs with resizable split view |
| [AI Agent Assistant](features/AGENT_ASSISTANT.md) 🆕 | In-app agent (left dock + `/agent`): 65 pipeline tools, shot review, skills, MCP support + the project's own MCP server |
| **Then Vs Now** ([Quick Start](features/ThenVsNow/THEN_VS_NOW_QUICKSTART.md)) | FLFI2V reunion videos — scene requirements, departure videos, motion prompts, thumbnails |
| **ASMR Glass Cutting** ([User Guide](features/asmr_glass_cutting/ASMR%20Glass%20Cutting%20-%20User%20Guide.md)) | ASMR project type — usage, prompts, troubleshooting |

Key Then Vs Now docs: [Scene Requirements](features/ThenVsNow/THEN_VS_NOW_SCENE_REQUIREMENTS.md) · [How to Make Departure Videos](features/ThenVsNow/HOW_TO_MAKE_DEPARTURE_VIDEOS.md) · [FLFI2V Video Generation Logic](features/ThenVsNow/FLFI2V_VIDEO_GENERATION_LOGIC.md) · [Motion Prompt Guide](features/ThenVsNow/THEN_VS_NOW_MOTION_PROMPT_GUIDE.md) · [Thumbnail Guide](features/ThenVsNow/THEN_VS_NOW_THUMBNAIL_GUIDE.md) · [Viewing THEN/NOW Prompts](features/ThenVsNow/VIEWING_FLFI2V_PROMPTS.md) · [ComfyUI Workflow Setup](features/ThenVsNow/COMFYUI_WORKFLOW_SETUP.md) (IP-Adapter reference-image workflows) · [Reference Images Flow Diagram](features/ThenVsNow/VISUAL_FLOW_DIAGRAM.md) · [Why Then Vs Now Has No Shots Director](features/ThenVsNow/WHY_NO_SHOTS_DIRECTOR_THEN_VSNOW.md)

### Director Guides (`directors/`)

The prompt templates themselves live in the [`directors/`](../directors/) directory — see [`AGENTS.md`](../AGENTS.md) for layout and authoring rules.

| Document | Description |
|----------|-------------|
| [Netflix Documentary Director](directors/NETFLIX_DOCUMENTARY_DIRECTOR.md) | Netflix-style documentary director |
| [YouTube Director Quick Start](directors/YOUTUBE_DIRECTOR_QUICK_START.md) | YouTube documentary director |
| [Prehistoric Dinosaur Guide](directors/PREHISTORIC_DINOSAUR_GUIDE.md) | IMAX-scale prehistoric documentary directors |
| [Prehistoric POV Quick Start](directors/PREHISTORIC_POV_QUICKSTART.md) / [Guide](directors/PREHISTORIC_POV_GUIDE.md) | First-person prehistoric POV directors |
| [Selfie Vlogger Guide](directors/SELFIE_VLOGGER_GUIDE.md) | Selfie vlog director |
| [Marvel Action Guide](directors/MARVEL_ACTION_GUIDE.md) 🆕 | Superhero blockbuster movie directors (`movie/marvel_action` story + `marvel_action` shots) — own Pass-1 screenplay layer, hero framing, per-director master scripts |

### Reference (`reference/`)

| Document | Description |
|----------|-------------|
| [API Reference](reference/API_REFERENCE.md) ⭐ | Core module API documentation + ComfyUI server pool REST endpoints |
| [Security Guide](reference/SECURITY_GUIDE.md) | API key encryption and secrets management |

### Development (`development/`)

Design and implementation notes for work that is still in progress. Completed plans, fix logs and test reports are kept in git history, not in the docs folder.

| Document | Description |
|----------|-------------|
| [Ref2Video Mode Plan](development/plans/REF2VIDEO_MODE_PLAN.md) | Design decisions and verified MiniMax H3 reference limits behind [Ref2Video](features/REF2VIDEO.md); Phase 5 (audio/video reference attachment) is still pending |

---

## 🚀 Quick Commands

```bash
# Start the Web UI (backend :8000 + frontend :3000)
python web_ui/start.py

# Run tests
python run_tests.py
```

---

## 🔍 Key Features Documentation

### Asset Library 🆕
Nested-category asset library with per-shot references (library refs `i/{id}` and project-media refs `p/{project}/…`). Filename-as-metadata design.
**See:** [Asset Library](features/ASSET_LIBRARY.md)

### Multi-Camera LoRA System
Combine multiple camera movements in a single shot:
```python
"camera": "drone, orbit"   # or ["dolly", "zoom"]
```
**See:** [Camera LoRA Guide](guides/CAMERA_LORA_GUIDE.md)

### Multiple Video Models
Wan 2.2 (t2v / i2v / FLFI2V, VFI + super-resolution), MiniMax H3, and LTX-2 workflows in `workflow/video/`; select per project in the new-project dialog.
**See:** [MiniMax H3 Prompt Guides](guides/Minimax_H3_VIDEO_PROMPT_WRITING_GUIDE_base_en.md), [Then Vs Now Quick Start](features/ThenVsNow/THEN_VS_NOW_QUICKSTART.md)

### Dual Image Generation
Gemini API, ComfyUI (Flux 2, Krea 2 reference, HiDream, Z-Image Turbo), GeminiWeb browser automation, or Google Flow (`flow.google.com`) browser automation.
**See:** [Configuration Guide](getting-started/CONFIGURATION.md), [ComfyUI Image Guide](guides/COMFYUI_IMAGE_GUIDE.md), [Google Flow Image Generation](features/FLOW_IMAGE.md)

### Multiple ComfyUI Servers
Render on several ComfyUI machines at once: each server has its own concurrent-request limit and the asset types it generates (images, video, audio, backgrounds, music), and the queue routes every item to an idle, online server allowed for it. Managed on the Configuration page.
**See:** [Configuration Guide](getting-started/CONFIGURATION.md#multiple-comfyui-servers), [API Reference](reference/API_REFERENCE.md#comfyui_serverspy)

---

## 🎓 Learning Path

- **Beginner:** [README](../README.md) → [Quick Start](getting-started/QUICK_START.md) → [Setup Checklist](getting-started/SETUP_CHECKLIST.md)
- **Intermediate:** [Workflow Guide](guides/WORKFLOW_GUIDE.md) → [Configuration Guide](getting-started/CONFIGURATION.md) → [Camera LoRA Guide](guides/CAMERA_LORA_GUIDE.md)
- **Advanced:** [API Reference](reference/API_REFERENCE.md) → [Asset Library](features/ASSET_LIBRARY.md) → [AGENTS.md](../AGENTS.md)

---

## 🔄 Documentation Updates

**Last Updated:** December 6, 2026
**Version:** 5.3 (historical plans, fix logs, test reports, implementation summaries and duplicate guides removed; 5.2: web-UI-only — CLI removed, docs reorganized into getting-started / setup / guides / features / directors / reference / development)

---
**Happy Video Creating! 🎬**
