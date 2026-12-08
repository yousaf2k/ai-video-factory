# ComfyUI Image Generation - Quick Reference

> 📚 [Docs Index](../DOCS_INDEX.md) › Guides › ComfyUI Image Generation - Quick Reference
## Image Modes Available

**Gemini**
- ✅ Fast, easy
- ✅ ~$0.08 per image
- ✅ Consistent quality
- ❌ Requires internet

**ComfyUI (Free)**
- ✅ FREE (no API cost)
- ✅ Local generation
- ✅ Many models (Flux, Flux 2, Krea 2, HiDream, Z-Image, …)
- ❌ Needs ComfyUI setup
- ❌ Requires powerful GPU

Also available: **GeminiWeb** and **Flow** browser-automation modes (free, no API key) —
see [Flow Image](../features/FLOW_IMAGE.md).

## Quick Start

### Use ComfyUI (Free)

1. Create a new project in the web UI and pick a ComfyUI **image workflow** in the dialog
2. Set your negative prompt (e.g. `ugly, blurry, low quality`) in the workflow or `config.py`
3. Generate — the rest of the pipeline works normally

### Set Default to ComfyUI

```bash
# .env (or IMAGE_GENERATION_MODE in config.py)
IMAGE_GENERATION_MODE=comfyui
```

Now every new project uses ComfyUI by default.

## Setup Requirements

### 1. ComfyUI Running
```bash
# Check ComfyUI is accessible
curl http://127.0.0.1:8188/system_stats
```

### 2. Image Workflow

Workflows are **auto-discovered** from `workflow/image/` — the repo ships Flux,
Flux 2, Krea 2 reference, HiDream, Z-Image Turbo and more. Node IDs are detected
from title tags (`[positive]`, `[negative]`, `[ksampler]`, `[vae]`, `[save]`) or
class-type heuristics — no node-ID config needed.

Select the workflow per project in the new-project dialog, or set the default:

```bash
# .env
IMAGE_WORKFLOW=krea2_reference
```

## Cost Comparison

| Shots | Gemini | ComfyUI |
|-------|--------|---------|
| 12     | $0.96  | $0      |
| 24     | $1.92  | $0      |
| 50     | $4.00  | $0      |

**ComfyUI saves ~$0.08 per image!**

## Recommended Settings

### SDXL (Recommended)
```
Steps: 20-30
CFG: 7-8
Sampler: euler
Resolution: 1024x1024
```

### Flux (Best Quality)
```
Steps: 20-28
CFG: 3.5 (Flux uses lower CFG!)
Sampler: euler
Resolution: 1024x1024
```

### Stable Diffusion 1.5 (Fastest)
```
Steps: 20
CFG: 7-8
Sampler: ddim
Resolution: 768x768
```

## Negative Prompts

### Good All-Purpose
```
ugly, blurry, low quality, distorted, bad anatomy, watermark
```

### For ComfyUI Mode
```
ugly, blurry, distorted, bad composition, cropped
```
Add it to the workflow's negative CLIP Text Encode node or the negative prompt setting in `config.py`.

## When to Use Each

### Use Gemini When:
- ✅ Don't have powerful GPU
- ✅ Want fast, easy generation
- ✅ Consistent quality needed
- ✅ Don't want to manage models

### Use ComfyUI When:
- ✅ Want to save money
- ✅ Have powerful GPU
- ✅ Want specific model (Flux, SDXL, etc.)
- ✅ Need offline generation
- ✅ Want full control

## Troubleshooting

**"ComfyUI not connected"**
→ Make sure ComfyUI is running at http://127.0.0.1:8188

**"Workflow not found"**
→ Ensure the JSON is in `workflow/image/` and restart the web UI

**"Node detection error"**
→ Title-tag the key nodes (`[positive]`, `[ksampler]`, `[vae]`, `[save]`)
→ Save in API format and restart

**"Slow generation"**
→ Reduce KSampler steps (try 15-20)
→ Use faster sampler (euler, ddim)
→ Lower resolution

## Choosing the Mode

### Per Project
Pick the image engine/workflow in the web UI's new-project dialog, or regenerate a single shot's image with its "regenerate image" button.

### Config Default
```python
# In config.py
IMAGE_GENERATION_MODE = "comfyui"  # Set default

# Then start the web UI
python web_ui/start.py
```

## Speed Guide

| Model | GPU | Time per Image |
|-------|-----|----------------|
| SD 1.5 | RTX 3060 | ~5 seconds |
| SDXL | RTX 3060 | ~12 seconds |
| Flux | RTX 3060 | ~15 seconds |
| SDXL | RTX 4090 | ~5 seconds |
| Flux | RTX 4090 | ~8 seconds |

## Tips

💡 **Start with default** - Try Gemini first, then experiment with ComfyUI
💡 **Test workflow** - Generate 1 image before full batch
💡 **Monitor ComfyUI** - Watch console for errors during generation
💡 **Save workflows** - Keep backups of working configurations
💡 **Use negative prompts** - Improves quality for ComfyUI mode

## Need More?

See `COMFYUI_IMAGE_GUIDE.md` for complete documentation.

## Summary

```
Gemini = Fast + Easy + Cost
ComfyUI = Free + Control + Quality
Choose what works for you!
```

---
**Related docs:** [Workflow Guide](WORKFLOW_GUIDE.md) · [Configuration Guide](../getting-started/CONFIGURATION.md) · [Camera LoRA Guide](CAMERA_LORA_GUIDE.md) · [API Reference](../reference/API_REFERENCE.md) · [📚 Index](../DOCS_INDEX.md)
