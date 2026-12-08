# Video Length Quick Reference

> 📚 [Docs Index](../DOCS_INDEX.md) › Guides › Video Length Quick Reference
## Where to Set It

In the **new-project dialog** in the web UI, fill in:

- **Total video length** (in seconds) — leave empty to let the story decide
- **Shot length** (in seconds) — defaults to 5s

## Quick Examples

### "I want a 1-minute video"
```
Total video length: 60
Shot length: 5
→ Result: 12 shots × 5s = 60 seconds
```

### "I want a 30-second video"
```
Total video length: 30
Shot length: 5
→ Result: 6 shots × 5s = 30 seconds
```

### "Let the story decide"
```
Total video length: (leave empty)
Shot length: 5
→ Result: Story determines shot count (usually 5-10 shots)
```

### "I want 10-second shots"
```
Total video length: (leave empty)
Shot length: 10
→ Result: Each shot is 10 seconds
```

## Shot Length Guide

| Shot Length | Best For | Shots/Minute |
|-------------|----------|--------------|
| 3 seconds   | Trailers, fast cuts | 20 shots |
| 5 seconds   | Short videos (default) | 12 shots |
| 8 seconds   | Medium pace | 7.5 shots |
| 10 seconds  | Long, cinematic | 6 shots |

## Cost Calculator

```
Total Cost = Number of Shots × $0.08

Examples:
  6 shots  × $0.08 = $0.48
  12 shots × $0.08 = $0.96
  24 shots × $0.96 = $1.92
```

## Configuration File

Edit `config.py` to change defaults:

```python
DEFAULT_SHOT_LENGTH = 5.0  # Seconds per shot
VIDEO_FPS = 16            # Framerate
TARGET_VIDEO_LENGTH = None # Or set to 60.0 for 60 seconds
```

## Pro Tips

💡 **Start with default** - Leave both fields empty for automatic settings
💡 **Shorter shots** = More dynamic, more images needed
💡 **Longer shots** = More cinematic, faster to render
💡 **Check project** - View saved settings on the project page in the web UI

## Need More Details?

See `VIDEO_LENGTH_GUIDE.md` for complete documentation.

---
**Related docs:** [Workflow Guide](WORKFLOW_GUIDE.md) · [Configuration Guide](../getting-started/CONFIGURATION.md) · [Camera LoRA Guide](CAMERA_LORA_GUIDE.md) · [API Reference](../reference/API_REFERENCE.md) · [📚 Index](../DOCS_INDEX.md)
