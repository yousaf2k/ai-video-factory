# ComfyUI Image Generation Guide

> 📚 [Docs Index](../DOCS_INDEX.md) › Guides › ComfyUI Image Generation Guide
## Overview

You can choose between **four image generation modes**:

1. **Gemini** (cloud API) - Fast, easy, ~$0.08 per image
2. **ComfyUI** (local) - FREE, uses your GPU, more control
3. **GeminiWeb** / **Flow** (browser automation) - free, no API key

This guide covers Gemini vs ComfyUI; see [Flow Image](../features/FLOW_IMAGE.md) for the
`flow` mode.

## Quick Comparison

| Feature | Gemini | ComfyUI |
|---------|--------|---------|
| **Cost** | ~$0.08 per image | FREE |
| **Speed** | Fast (~10-30s) | Depends on GPU |
| **Quality** | Consistent, high | Varies by model |
| **Control** | Prompt only | Full workflow control |
| **Models** | Gemini only | SDXL, Flux, Stable Diffusion, etc. |
| **Internet** | Required | Local only |
| **Setup** | API key only | ComfyUI + workflow |

## How to Use

### Per-Project Selection (Web UI)

In the web UI's new-project dialog, choose the **image workflow/engine** for the project — Gemini (cloud API) or a ComfyUI workflow. You can also regenerate individual shot images with the per-shot "regenerate image" button later.

### Configuration Mode

Edit `config.py` to set the default:
```python
# Image generation mode: "gemini" or "comfyui"
IMAGE_GENERATION_MODE = "comfyui"  # Change default here
```

## Setting Up ComfyUI Image Generation

Workflows are **auto-discovered** from `workflow/image/` — the repo already ships
Flux, Flux 2, Krea 2 reference, HiDream, Z-Image Turbo and IPAdapter (Then/Now)
workflows, so in most cases there is nothing to set up:

### Step 1: Check the Shipped Workflows

- `workflow/image/*.json` — each file becomes a selectable workflow
- Node IDs are detected from title tags (`[positive]`, `[negative]`,
  `[ksampler]`, `[vae]`, `[save]`; IPAdapter flows use `[reference]` /
  `[ipadapter]`) or, for untagged nodes, from class-type heuristics

### Step 2: Select the Workflow

- Per project: pick the **image workflow** in the new-project dialog
- Default: set `IMAGE_WORKFLOW` in `.env` (e.g. `IMAGE_WORKFLOW=krea2_reference`) or
  `IMAGE_WORKFLOW = "krea2_reference"` in `config.py`

### Step 3: Add Your Own Workflow (optional)

1. Create your text-to-image workflow in ComfyUI (CLIP Text Encode positive +
   negative, KSampler, VAEDecode, SaveImage)
2. Save it in **API format** to `workflow/image/`
3. Title-tag the key nodes so detection is exact
4. Restart the web UI — the workflow appears in the selectors

## Recommended ComfyUI Workflows

### Option 1: SDXL (Recommended)

**Model:** SDXL Base 1.0

**Pros:**
- High quality
- Fast generation
- Good prompt adherence

**KSampler Settings:**
- Steps: 20-30
- CFG Scale: 7-8
- Sampler Name: euler
- Scheduler: normal

**Example Workflow Structure:**
```
CLIP Text Encode (pos) → KSampler → VAEDecode → SaveImage
     ↓                      ↑
CLIP Text Encode (neg) ───────┘
     ↓
CheckpointLoader (SDXL)
```

### Option 2: Flux

**Model:** Flux.1-dev

**Pros:**
- Excellent quality
- Great for portraits
- Good text rendering

**Cons:**
- Slower
- Needs more VRAM

**KSampler Settings:**
- Steps: 20-28
- CFG Scale: 3.5 (Flux is lower!)
- Sampler Name: euler
- Scheduler: simple

### Option 3: Stable Diffusion 1.5

**Model:** SD 1.5

**Pros:**
- Fast
- Many checkpoints available
- Lower VRAM requirement

**Cons:**
- Lower resolution than SDXL
- Requires 512x512 or 768x768

## Usage Examples

### Example 1: Use ComfyUI (Free)

1. Create a new project and pick a ComfyUI **image workflow** in the dialog
2. Set your negative prompt in the workflow or `config.py` (e.g. `blurry, low quality, distorted`)
3. Generate images — each image is submitted to ComfyUI and downloaded to the project folder, at no API cost

### Example 2: Use Gemini (Default)

Create a project with the default image engine (Gemini) — nothing else to configure.

### Example 3: Change Default in Config

```python
# In config.py
IMAGE_GENERATION_MODE = "comfyui"

# Now every new project uses ComfyUI by default
```

## Negative Prompts

### Good Negative Prompts

**General Purpose:**
```
ugly, blurry, low quality, distorted, deformed, disfigured, bad anatomy, bad proportions, duplicate, watermark, signature, text, logo
```

**Photorealistic:**
```
cartoon, anime, painting, drawing, illustration, low quality, blurry, distorted
```

**Cinematic:**
```
low quality, blurry, noise, grain, artifacts, overexposed, underexposed, amateur, snapshot, phone photo
```

**For ComfyUI Mode:**

Add the negative prompt to the workflow's negative CLIP Text Encode node (tag it
`[negative]` so the compiler finds it), or rely on `DEFAULT_NEGATIVE_PROMPT` in
`config.py`, which the compiler injects when the workflow has a `[negative]` node.

## Workflow Examples

### Complete Workflow with ComfyUI Images

1. Set the default to ComfyUI in `config.py`: `IMAGE_GENERATION_MODE = "comfyui"`
2. Create a project in the web UI with total length 60 and shot length 5
3. Generate images — each image is submitted to ComfyUI and downloaded to the project folder (no API cost)
4. Render videos — Wan 2.2 uses the ComfyUI-generated images

### Hybrid Workflow

- Generate images with Gemini (fast, paid) on the first pass
- Later, regenerate any shot's image with ComfyUI (free, local) using the per-shot "regenerate image" button in the web UI

## Troubleshooting

### "ComfyUI connection error"

Make sure ComfyUI is running:
```bash
# Check ComfyUI is accessible
curl http://127.0.0.1:8188/system_stats
```

### "Workflow not found"

The workflow file must be in `workflow/image/` (auto-discovered on startup):

```bash
ls workflow/image/
```

If you just added it, restart the web UI so it is picked up.

### "Node ID not found"

Node IDs are auto-detected from title tags or class types. If detection fails:

1. Open the workflow in ComfyUI
2. Title-tag the key nodes: `[positive]`, `[negative]`, `[ksampler]`, `[vae]`, `[save]`
3. Save in API format and restart the web UI

### "Images not generating"

Check:
1. ComfyUI is running
2. Workflow is valid
3. Workflow / node detection succeeded (see "Node ID not found" above)
4. ComfyUI console for errors

### "Slow image generation"

Optimize ComfyUI workflow:
- Reduce steps in KSampler
- Use faster sampler (euler, ddim)
- Lower resolution if needed
- Use GPU acceleration if available

## Cost Comparison

### Gemini (Cloud API)

| Shots | Cost |
|-------|------|
| 6      | $0.48 |
| 12     | $0.96 |
| 24     | $1.92 |

### ComfyUI (Local)

| Shots | Cost | Electricity (est.) |
|-------|------|-------------------|
| 6      | $0    | ~$0.01 |
| 12     | $0    | ~$0.02 |
| 24     | $0    | ~$0.04 |

**Savings with ComfyUI:** ~$0.08 per image

## Performance

### Speed Comparison

| Method | Typical Time Per Image |
|--------|----------------------|
| Gemini | 10-30 seconds |
| ComfyUI (SDXL, 20 steps) | 5-15 seconds |
| ComfyUI (Flux, 20 steps) | 10-20 seconds |
| ComfyUI (SD 1.5, 20 steps) | 3-8 seconds |

*Times vary based on hardware and settings*

## Tips

### When to Use Gemini

✅ **Don't have powerful GPU**
✅ **Want consistent quality**
✅ **No time to setup ComfyUI**
✅ **Need fast generation**
✅ **Don't want to manage models**

### When to Use ComfyUI

✅ **Want to save money**
✅ **Have powerful GPU**
✅ **Want full control**
✅ **Have specific model preference**
✅ **Offline environment**

### Best Practices

1. **Test First**: Try with 1-2 shots before full generation
2. **Monitor ComfyUI**: Watch ComfyUI console for errors
3. **Save Workflows**: Keep backups of working workflows
4. **Document Settings**: Note which models/settings work best
5. **Balance Quality/Speed**: Adjust steps based on your needs

## Advanced: Multiple Models

### Switching Between Models

Change the active image workflow — workflows are auto-discovered from
`workflow/image/` and selected by name:

```bash
# .env — for cinematic shots (slower, better quality)
IMAGE_WORKFLOW=flux2_hq

# .env — for fast preview
IMAGE_WORKFLOW=z_image_turbo_api
```

You can also pick the image workflow per project in the web UI's new-project dialog.

### Custom Workflows per Project

```
├── workflow/image/
|    ├── flux2_hq.json              # High quality
|    ├── krea2_reference.json       # Reference-based (default)
|    ├── z_image_turbo_api.json     # Fast preview
|    └── flux_ipadapter_then.json   # Then Vs Now reference workflows
├── workflow/video/
|    └── wan22_workflow.json        # General purpose (default)
└── workflow/voice/
     └── tts_workflow_example.json  # General purpose
```

Drop additional workflow JSONs into `workflow/image/`, tag their nodes, restart,
and select them per project.

## Summary

✅ **Multiple Modes** - Gemini, ComfyUI, GeminiWeb or Flow
✅ **Per-Project Selection** - Pick the image engine in the new-project dialog
✅ **Configurable** - Set the default via `.env` or `config.py`
✅ **Free Option** - ComfyUI generates locally (no API cost)
✅ **Flexible** - Switch anytime, use different models

**You have full control over image generation!**

---
**Related docs:** [Workflow Guide](WORKFLOW_GUIDE.md) · [Configuration Guide](../getting-started/CONFIGURATION.md) · [Camera LoRA Guide](CAMERA_LORA_GUIDE.md) · [API Reference](../reference/API_REFERENCE.md) · [📚 Index](../DOCS_INDEX.md)
