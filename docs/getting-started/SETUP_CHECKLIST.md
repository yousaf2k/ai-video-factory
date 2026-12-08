# Setup Checklist - AI Film Studio Gemini Integration

> 📚 [Docs Index](../DOCS_INDEX.md) › Getting Started › Setup Checklist - AI Film Studio Gemini Integration
Use this checklist to verify your setup is complete and ready to run.

## ✅ Pre-Setup Checklist

### Prerequisites
- [ ] Python 3.10 or higher installed
- [ ] pip (Python package installer) available
- [ ] Internet connection for API calls
- [ ] ComfyUI installed on your system
- [ ] ComfyUI running at `http://127.0.0.1:8188`

---

## ✅ Installation Steps

### 1. Install Dependencies
```bash
cd C:\AI\ai-video-factory
pip install -r requirements.txt
```

Verify:
- [ ] `google-genai` package installed
- [ ] `requests` package installed
- [ ] `Pillow` package installed

### 2. Get an LLM API Key
- [ ] Go to https://ai.google.dev/ (Gemini) or your provider of choice — local providers (Ollama, LM Studio) need no key
- [ ] Copy the API key

### 3. Configure System

Edit `.env` in the project root (or use the Web UI's **Configuration** page):

- [ ] Set `GEMINI_API_KEY` to your actual API key (or `LLM_PROVIDER` + key for another provider)
- [ ] Optionally set `LLM_PROVIDER` if not using Gemini — see the [LLM Providers guide](../guides/LLM_PROVIDERS.md)
- [ ] Verify `COMFY_URL` points at your ComfyUI server (default `http://127.0.0.1:8188`)

### 4. Verify ComfyUI Workflows

The repo ships its workflows — node IDs are auto-detected, so there is nothing to
configure in `config.py`:

- [ ] `workflow/video/wan22_workflow.json` exists (default video workflow)
- [ ] `workflow/image/krea2_reference.json` exists (default image workflow)
- [ ] ComfyUI is running and reachable at `COMFY_URL`
- [ ] (Custom workflows only) nodes are title-tagged (`[prompt]`, `[image_in]`,
      `[video_out]`, `[positive]`, `[ksampler]`, …) or detectable by class type

---

## ✅ Testing Steps

### Run Automated Tests
```bash
python run_tests.py
```

Expected results:
- [ ] ✓ All offline unit tests pass

### Manual Verification

#### Test LLM Text Generation
```bash
python -c "from core.llm_engine import get_provider; print(get_provider().ask('Say hello')[:80])"
```
- [ ] Should print a short greeting from your configured provider

#### Test Image Generation (Optional - costs money)
```bash
python -c "from core.image_generator import generate_image; generate_image('A red circle', 'test.png')"
```
- [ ] Should create `test.png` in output directory

---

## ✅ First Run Verification

### Run the Web UI
```bash
python web_ui/start.py
```

Then in the browser (http://localhost:3000):
1. Click **New Project** and enter your idea (e.g., "A futuristic city at sunset")
2. Pick a story director and shots director, then generate the story
3. Continue through scenes → shots → images → videos, watching progress live

Verify:
- [ ] Story generated successfully
- [ ] Shots planned successfully
- [ ] Images generated for each shot (visible on the project page)
- [ ] Workflows submitted to ComfyUI
- [ ] ComfyUI queue shows jobs
- [ ] Videos rendered successfully

---

## ✅ Output Verification

### Check Generated Images
- [ ] Open the project in the web UI and check each shot's image
- [ ] Open images to check quality
- [ ] Verify images match the prompts

### Check Rendered Videos
- [ ] Check ComfyUI output directory
- [ ] Verify video files are generated
- [ ] Play videos to check quality
- [ ] Verify motion matches motion_prompt

---

## ✅ Troubleshooting

### If Tests Fail

**Import Error:**
- [ ] Check you're in the correct directory
- [ ] Verify dependencies installed: `pip list`
- [ ] Try: `pip install -r requirements.txt --force-reinstall`

**API Key Error:**
- [ ] Verify the key is set in `.env` (or on the Configuration page)
- [ ] Check for extra spaces or quotes
- [ ] Verify key is valid with your provider

**Workflow / Node Detection Error:**
- [ ] Ensure the workflow JSON is valid (no trailing commas; string node IDs)
- [ ] Title-tag the key nodes (`[prompt]`, `[image_in]`, `[video_out]`, `[positive]`, `[ksampler]`, `[save]`, …)
- [ ] Restart the web UI so workflows are re-discovered
- [ ] Verify workflow is loaded in ComfyUI

**Image Generation Failed:**
- [ ] Check API quota/billing
- [ ] Verify internet connection
- [ ] Check `GEMINI_IMAGE_MODEL` is correct
- [ ] Try a simpler prompt

**No Images Rendered:**
- [ ] Check ComfyUI is running
- [ ] Verify `COMFY_URL` is correct
- [ ] Check ComfyUI console for errors
- [ ] Ensure workflow is valid

---

## ✅ Optimization Checklist

### Performance Tuning
- [ ] Adjust `IMAGE_RESOLUTION` if generation is slow
  - "512" = faster, lower quality
  - "1024" = balanced
  - "2048" = slower, higher quality- [ ] Adjust `IMAGE_ASPECT_RATIO` based on your needs
  - "16:9" = widescreen
  - "9:16" = vertical/mobile
  - "1:1" = square

### Cost Management
- [ ] Monitor API usage at https://ai.google.dev/
- [ ] Start with fewer shots to test
- [ ] Use lower resolution for testing
- [ ] Batch similar prompts if possible

---

## ✅ Production Ready Checklist

Before using for production:
- [ ] All tests passing
- [ ] First run successful
- [ ] Image quality verified
- [ ] Video quality verified
- [ ] Workflows detected correctly (shots render with your images)
- [ ] Cost estimates acceptable
- [ ] Backup workflow saved
- [ ] Documentation read and understood

---

## 🎯 Quick Reference

### Key Files to Edit
- `.env` - API keys and runtime settings (or the Configuration page)
- `config.py` - generation defaults
- `workflow/video/wan22_workflow.json` - default ComfyUI video workflow

### Key Commands
```bash
# Install dependencies
pip install -r requirements.txt

# Test setup
python run_tests.py

# Start the web UI
python web_ui/start.py
```

### Important Paths
- Config: `.env` and `config.py` in the project root
- Projects: `output/projects/`
- Docs: `docs/getting-started/CONFIGURATION.md`

---

## 📞 Need Help?

1. **Setup Issues** → See `CONFIGURATION.md`
2. **Quick Start** → See `QUICK_START.md`
3. **Understanding Flow** → See `../guides/WORKFLOW_GUIDE.md`

---

## ✅ Final Sign-Off

- [ ] I have completed all checklist items
- [ ] All tests are passing
- [ ] I successfully ran my first video
- [ ] I understand how to use the system
- [ ] I know where to find help if needed

**Status:** Ready to create AI films! 🎬

---

*Last Updated: February 7, 2026*

---
**Related docs:** [Setup Checklist](SETUP_CHECKLIST.md) · [Configuration Guide](CONFIGURATION.md) · [Workflow Guide](../guides/WORKFLOW_GUIDE.md) · [ComfyUI Setup](../setup/COMFYUI_SETUP_CHECKLIST.md) · [📚 Index](../DOCS_INDEX.md)
