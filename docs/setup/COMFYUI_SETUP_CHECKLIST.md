# ComfyUI Image Generation - Setup Checklist

> 📚 [Docs Index](../DOCS_INDEX.md) › Setup › ComfyUI Image Generation - Setup Checklist
## Quick Checklist for Using ComfyUI for Images

### Prerequisites

- [ ] ComfyUI installed and running
- [ ] ComfyUI accessible at `http://127.0.0.1:8188`
- [ ] Text-to-image workflow created
- [ ] Workflow saved to `workflow/` folder

### Step 1: Create Image Generation Workflow

- [ ] Open ComfyUI
- [ ] Create text-to-image workflow with:
  - [ ] **CheckpointLoader** - Load your model (SDXL, Flux, etc.)
  - [ ] **CLIP Text Encode** - Positive prompt node
  - [ ] **CLIP Text Encode** - Negative prompt node
  - [ ] **KSampler** - Sampler node
  - [ ] **VAEDecode** - Decode node
  - [ ] **SaveImage** - Save output image

### Step 2: Connect the Workflow

```
CheckpointLoader → CLIP Text Encode (positive) ─┐
                 └→ CLIP Text Encode (negative) ──┘
                                                    ↓
                                              KSampler
                                                    ↓
                                              VAEDecode
                                                    ↓
                                              SaveImage
```

### Step 3: Save the Workflow

- [ ] Click "Save" in ComfyUI
- [ ] Export in **API format** (node IDs as keys)
- [ ] Save to the `workflow/image/` folder — it is auto-discovered on startup

### Step 4: Tag the Nodes (recommended)

Node IDs are auto-detected from title tags, falling back to class-type
heuristics. For exact detection, title-tag each key node:

- [ ] `[positive]` - positive prompt (CLIP Text Encode)
- [ ] `[negative]` - negative prompt (CLIP Text Encode, if used)
- [ ] `[ksampler]` - sampler
- [ ] `[vae]` - VAEDecode
- [ ] `[save]` - SaveImage

### Step 5: Select the Workflow

```bash
# .env — set the default image workflow
IMAGE_WORKFLOW=your_workflow_name
```

Or pick it per project in the web UI's new-project dialog. Setting the image
mode to ComfyUI defaults new projects to ComfyUI generation:

```bash
IMAGE_GENERATION_MODE=comfyui
```

### Step 6: Verify ComfyUI Connection

```bash
# Test ComfyUI is accessible
curl http://127.0.0.1:8188/system_stats

# Should return JSON with system info
```

### Step 7: Test Image Generation

1. Set `IMAGE_GENERATION_MODE = "comfyui"` in `config.py` (or pick ComfyUI in the web UI settings)
2. Start the web UI (`python web_ui/start.py`)
3. Create a small test project (1-2 shots) and generate its images

---

## Troubleshooting

### "Module not found"

```bash
# Check file exists
ls core/comfyui_image_generator.py
```

### "ComfyUI connection error"

- [ ] ComfyUI is running
- [ ] URL is correct: `http://127.0.0.1:8188`
- [ ] No firewall blocking connection

### "Workflow not found"

- [ ] File exists in `workflow/image/`
- [ ] Restart the web UI so it is re-discovered

### "Node detection error"

- [ ] Open workflow in ComfyUI
- [ ] Title-tag the key nodes (`[positive]`, `[negative]`, `[ksampler]`, `[vae]`, `[save]`)
- [ ] Save in API format and restart the web UI

### "Images not generating"

- [ ] Check ComfyUI console for errors
- [ ] Verify workflow is valid (test in ComfyUI)
- [ ] Check node IDs are correct

---

## Recommended Settings

### SDXL (Recommended Balance)

```
Model: SDXL Base 1.0
Resolution: 1024x1024
Steps: 25
CFG: 7.5
Sampler: euler
Scheduler: normal
```

### Flux (Best Quality)

```
Model: Flux.1-dev
Resolution: 1024x1024
Steps: 24
CFG: 3.5 (Flux uses lower!)
Sampler: euler
Scheduler: simple
```

### Stable Diffusion 1.5 (Fastest)

```
Model: SD 1.5
Resolution: 768x768
Steps: 20
CFG: 7.5
Sampler: ddim
Scheduler: normal
```

---

## Quick Reference

### Enable ComfyUI Mode

Set the default in `config.py`:

```python
IMAGE_GENERATION_MODE = "comfyui"
```

Or choose the image engine per project from the web UI's new-project dialog.

### Good Negative Prompts

```
ugly, blurry, low quality, distorted, deformed, bad anatomy, bad proportions, duplicate, watermark, signature, text
```

### Cost

| Mode | Cost |
|------|------|
| Gemini | ~$0.08 per image |
| ComfyUI | FREE |

---

## Need Help?

- **Complete Guide:** `COMFYUI_IMAGE_GUIDE.md`
- **Quick Reference:** `COMFYUI_IMAGE_QUICKREF.md`
- **Troubleshooting:** Check ComfyUI console for errors

---
**Related docs:** [Setup Checklist](../getting-started/SETUP_CHECKLIST.md) · [Configuration Guide](../getting-started/CONFIGURATION.md) · [Quick Start](../getting-started/QUICK_START.md) · [📚 Index](../DOCS_INDEX.md)
