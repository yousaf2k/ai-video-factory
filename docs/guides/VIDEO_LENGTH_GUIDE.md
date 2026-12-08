# Video Length Configuration Guide

> 📚 [Docs Index](../DOCS_INDEX.md) › Guides › Video Length Configuration Guide
## Overview

The AI Film Studio now supports **custom video lengths**. You can specify:
- Total video length (e.g., 60 seconds)
- Length per shot (e.g., 5 seconds)
- The system automatically calculates how many shots to generate

## How It Works

### The Math

```
Number of Shots = Total Video Length ÷ Shot Length

Example:
- Total video: 60 seconds
- Shot length: 5 seconds
- Shots needed: 60 ÷ 5 = 12 shots
```

### Video Generation

Each shot generates a video of the specified length:
- **Default**: 5 seconds per shot
- **Framerate**: 24 FPS (configurable in `config.py`)
- **Frames per shot**: Length × FPS (e.g., 5s × 24fps = 120 frames)

## Duration-Driven Shot Planning (Max Shot Duration)

The shot planner no longer forces an exact shot count per scene (which pinned
every clip to ~`shot_length` seconds). Scenes carry **duration budgets** and
the LLM decides both the number of shots and each shot's individual length,
constrained so the durations in a scene sum to approximately that scene's
duration — the total video length is preserved either way.

A per-project **max shot duration** caps what the planner may assign to any
single shot:

- **Web UI**: set when creating a project ("Max Shot Duration", 1-15s, default
  5), or override it per replan in the project editor's "Re-plan Shots" dialog.
- Use `5` (or lower) for fixed-length Wan 2.2 renders; MiniMax H3 supports up
  to 15 seconds per clip via its `[duration]` node.

## Usage

### Create a Project with Custom Length

In the web UI new-project dialog:

**Options:**

1. **Specify total length**: enter 60 (seconds) with a 5-second shot length
   ```
   Target: 60.0s video, 5.0s per shot = 12 shots
   ```

2. **Use story-based length**: leave the total length empty and set the shot length to 3
   ```
   Shot length: 3.0s (number of shots based on story)
   → System generates as many shots as needed for the story
   ```

3. **Use all defaults**: leave both fields at their defaults
   ```
   Shot length: 5.0s (number of shots based on story)
   ```

## Examples

### Example 1: 30-Second Video

```
Total length: 30 seconds
Shot length: 5 seconds

Result:
- Total: 30 seconds
- Per shot: 5 seconds
- Shots: 30 ÷ 5 = 6 shots
- Frames per shot: 5 × 24 = 120 frames
```

### Example 2: 2-Minute Video with 10-Second Shots

```
Total length: 120 seconds
Shot length: 10 seconds

Result:
- Total: 120 seconds (2 minutes)
- Per shot: 10 seconds
- Shots: 120 ÷ 10 = 12 shots
- Frames per shot: 10 × 24 = 240 frames
```

### Example 3: Story-Based (Unknown Length)

```
Total length: (leave empty)
Shot length: 4 seconds

Result:
- Shot length: 4 seconds each
- Number of shots: Determined by story (typically 5-10)
- Total length: Depends on story (e.g., 7 shots × 4s = 28 seconds)
```

## Configuration

### Default Settings

Edit `config.py` to change defaults:

```python
# Default video length per shot (in seconds)
DEFAULT_SHOT_LENGTH = 5.0

# Video framerate (fps)
VIDEO_FPS = 16

# Target total video length (in seconds)
# Set to None to generate based on story length
TARGET_VIDEO_LENGTH = None  # or 60.0 for 60 seconds
```

### Video Length Node

The node that receives the per-shot length is **auto-detected** from the workflow
(title tags / class-type heuristics) — there is no node-ID setting to maintain in
`config.py`. If detection fails on a custom workflow, title-tag the video output
chain (e.g. `[video_out]` on the save node) and restart the web UI.

## How Video Length is Set

The system updates the WanImageToVideo node parameters:

```
WanImageToVideo widgets_values:
  [width, height, frames, something]

Example:
  Before: [1024, 576, 81, 1]  # 81 frames at 24fps = 3.375s
  After:  [1024, 576, 120, 1] # 120 frames at 24fps = 5.0s
```

**Frames = Length (seconds) × FPS**

## Project Management

Video configuration is saved in each project:

```json
{
  "video_config": {
    "total_length": 60.0,
    "shot_length": 5.0,
    "fps": 24
  }
}
```

When resuming a project, the same video length is used automatically.

## Tips

### Short Videos (< 30 seconds)
- Use 3-5 second shots
- More shots, shorter each
- Good for trailers, teasers

### Medium Videos (30s - 2 minutes)
- Use 5-10 second shots
- Balanced pace
- Good for short stories

### Long Videos (2+ minutes)
- Use 10-15 second shots
- Fewer shots, longer each
- Good for documentaries

### Performance Considerations

**Shorter shots** (3-5 seconds):
- ✅ Faster to render
- ✅ More dynamic cuts
- ❌ More images to generate
- ❌ More files to manage

**Longer shots** (10+ seconds):
- ✅ Fewer images to generate
- ✅ Smoother, cinematic
- ❌ Longer render time per shot
- ❌ Less dynamic

## Cost Estimation

```
Total Cost = (Number of Shots) × (Cost per Shot)

Cost per Shot:
- Image generation: ~$0.08
- Video rendering: Free (ComfyUI local)
- Total: ~$0.08 per shot

Examples:
- 6 shots  × $0.08 = $0.48
- 12 shots × $0.08 = $0.96
- 24 shots × $0.08 = $1.92
```

## Troubleshooting

### "Video length not working"

- Verify the workflow's video-length node was detected (title-tag it if needed and restart)
- Check ComfyUI console for errors

### "Too many/few shots generated"

- Adjust shot length (longer = fewer shots)
- Or specify exact total length
- The system limits shots to: total_length ÷ shot_length

### "Videos are wrong length"

- Verify `VIDEO_FPS` in `config.py`
- Check workflow is using the correct node
- Review project metadata for actual settings

## Advanced: Presets

Create presets in `config.py`:

```python
# Preset configurations
VIDEO_PRESETS = {
    "trailer": {"shot_length": 3.0, "total_length": 30.0},
    "short": {"shot_length": 5.0, "total_length": 60.0},
    "medium": {"shot_length": 8.0, "total_length": 120.0},
    "long": {"shot_length": 10.0, "total_length": 300.0}
}
```

Use in code:
```python
preset = VIDEO_PRESETS["trailer"]
shot_length = preset["shot_length"]
total_length = preset["total_length"]
```

## Summary

✅ **Flexible Length Control** - Set total or per-shot length
✅ **Automatic Calculation** - System determines shot count
✅ **Project Persistence** - Settings saved per project
✅ **Frame Accurate** - Precise frame count for each shot
✅ **Cost Predictable** - Know cost before generating

**You have full control over your video length!**

---
**Related docs:** [Workflow Guide](WORKFLOW_GUIDE.md) · [Configuration Guide](../getting-started/CONFIGURATION.md) · [Camera LoRA Guide](CAMERA_LORA_GUIDE.md) · [API Reference](../reference/API_REFERENCE.md) · [📚 Index](../DOCS_INDEX.md)
