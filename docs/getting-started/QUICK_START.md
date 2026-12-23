# Quick Start Guide

> 📚 [Docs Index](../DOCS_INDEX.md) › Getting Started › Quick Start Guide
## Before You Begin

Make sure you have:
1. An LLM API key (e.g. Gemini from https://ai.google.dev/) — or a local provider such as Ollama or LM Studio
2. ComfyUI installed with the video workflow (`workflow/video/wan22_workflow.json` ships with the repo)
3. Python 3.10+ installed

## 5-Minute Setup

### Step 1: Install Dependencies
```bash
cd C:\AI\ai-video-factory
pip install -r requirements.txt
```

### Step 2: Configure Your API Key
Edit `.env` in the project root (or use the Web UI's **Configuration** page):
```bash
GEMINI_API_KEY="your-actual-api-key-here"
```
To use a different LLM provider, set `LLM_PROVIDER` — see the [LLM Providers guide](../guides/LLM_PROVIDERS.md).

### Step 3: Start the Web UI
```bash
python web_ui/start.py
```
Open http://localhost:3000 in your browser (or just run `launch_ui.bat`). Workflows and node IDs are auto-discovered from `workflow/` — nothing to configure by default.

### Step 4: Create a Project and Generate
1. Click **New Project** and enter your idea, e.g. `A futuristic city at sunset with flying cars`
2. Pick a scene director (and optionally a master script director) and a shots director
3. Choose your shot count/length, resolution, and aspect ratio
4. Generate the master script, review or edit it, generate the scenes, then let the pipeline create shots, images and videos — or tick the automatic options and let it run

## What Happens

1. **Story Generation** - Gemini creates a cinematic story (auto-saved)
2. **Shot Planning** - Breaks story into individual shots (auto-saved)
3. **Image Generation** - Creates image for each shot (~10-30 seconds each)
4. **Video Rendering** - Sends images to ComfyUI for animation

**All progress is automatically saved!** If the system stops, reopen the project from the Projects page and continue generation from where it left off.

## Files Generated

Each video generation creates a project:
```
output/projects/project_YYYYMMDD_HHMMSS/
├── project_YYYYMMDD_HHMMSS_meta.json  # Progress tracking
├── story.json                          # Generated story
├── shots.json                          # All shot prompts
└── images/
    ├── shot_001.png
    ├── shot_002.png
    └── ...
```

## Crash Recovery

If the system stops or crashes, open the project from the **Projects page** — incomplete projects are detected automatically, and you can resume generation from the last completed step.

## View All Projects

Open the **Projects page** in the web UI to list all projects and inspect their story, shots, images, and videos.

## Cost Estimate

- Text generation: a few cents per project, depending on provider and shot count
- Image generation (Gemini mode only): ~$0.08 per image; ComfyUI / GeminiWeb / Flow are free
- Example: 10 shots with Gemini images ≈ $0.80

## Troubleshooting

**Problem**: "No images generated"
- Check API key is correct (for the Gemini image mode)
- Verify you have API credits
- For ComfyUI mode: check ComfyUI is running and the console for workflow errors

**Problem**: "Workflow / node not found"
- The workflow JSON must be in API format (node IDs as keys) or a ComfyUI "Workflow JSON"
- Title-tag key nodes (`[positive]`, `[ksampler]`, `[video_out]`, …) or rely on auto-detection
- See the [ComfyUI Image Guide](../guides/COMFYUI_IMAGE_GUIDE.md)

## Need Help?

- **Detailed Setup**: [Configuration Guide](CONFIGURATION.md)
- **Project Management**: `SESSION_GUIDE.md`
- **Troubleshooting**: `SETUP_CHECKLIST.md`

---
**Related docs:** [Setup Checklist](SETUP_CHECKLIST.md) · [Configuration Guide](CONFIGURATION.md) · [Workflow Guide](../guides/WORKFLOW_GUIDE.md) · [ComfyUI Setup](../setup/COMFYUI_SETUP_CHECKLIST.md) · [📚 Index](../DOCS_INDEX.md)
