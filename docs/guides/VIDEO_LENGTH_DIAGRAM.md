# Video Length Configuration - Visual Flow

> 📚 [Docs Index](../DOCS_INDEX.md) › Guides › Video Length Configuration - Visual Flow
## User Input Flow

```
┌─────────────────────────────────────────────────────────┐
│     New-Project dialog in the web UI                   │
└───────────────────────┬───────────────────────────────┘
                        │
                        ▼
         ┌──────────────────────────────┐
         │ Enter Video Config           │
         └──────────┬───────────────────┘
                    │
       ┌────────────┴────────────┐
       │                         │
   [Enter Total]           [Leave Empty]
       │                         │
       ▼                         ▼
  Calculate:                  Calculate:
  Shots = Total ÷ Shot       Shots from Story
       │                         │
       └────────────┬────────────┘
                    │
                    ▼
┌────────────────────────────────┐
│  Generate Only Shots Needed   │
│                               │
│  Example:                     │
│  • Total: 60 seconds          │
│  • Shot length: 5 seconds     │
│  • Shots needed: 12           │
│  • Generate: 12 images        │
│  • Render: 12 videos          │
└───────────────────────────────┘
```

## Shot Calculation Examples

### Example 1: Fixed Total Length
```
User Input:
  Total: 60 seconds
  Shot: 5 seconds

Calculation:
  60 ÷ 5 = 12 shots

Workflow:
  ├─ Generate story
  ├─ Plan shots (max 12)
  ├─ Generate 12 images
  ├─ Render 12 videos × 5s = 60s total
  └─ ✅ Complete

Result: Exact 60-second video
```

### Example 2: Story-Based Length
```
User Input:
  Total: (leave empty)
  Shot: 5 seconds

Calculation:
  Story determines shots (e.g., 7)

Workflow:
  ├─ Generate story
  ├─ Plan shots (7 from story)
  ├─ Generate 7 images
  ├─ Render 7 videos × 5s = 35s total
  └─ ✅ Complete

Result: 35-second video (story-driven)
```

### Example 3: Long Shots
```
User Input:
  Total: 120 seconds (2 minutes)
  Shot: 10 seconds

Calculation:
  120 ÷ 10 = 12 shots

Workflow:
  ├─ Generate story
  ├─ Plan shots (max 12)
  ├─ Generate 12 images
  ├─ Render 12 videos × 10s = 120s total
  └─ ✅ Complete

Result: Exact 2-minute video, cinematic feel
```

## Frame Calculation

```
Video Length (seconds) × FPS = Total Frames

Example (5 seconds at 24fps):
  5 × 24 = 120 frames

Workflow Update:
  WanImageToVideo widgets_values:
    [width, height, frames, something]
    [1024,  576,   120,    1     ]
                ↑
           Set dynamically
```

## Comparison: Different Shot Lengths

### Short Shots (3 seconds)
```
Total: 60 seconds
Shot length: 3 seconds
Shots: 60 ÷ 3 = 20 shots

Pros:
  ✓ More dynamic
  ✓ More cuts
  ✓ Faster per-shot render

Cons:
  ✗ More images (20 × $0.08 = $1.60)
  ✗ More files to manage
```

### Medium Shots (5 seconds - Default)
```
Total: 60 seconds
Shot length: 5 seconds
Shots: 60 ÷ 5 = 12 shots

Pros:
  ✓ Balanced pace
  ✓ Reasonable cost (12 × $0.08 = $0.96)
  ✓ Good for most content

Cons:
  ✗ Less dynamic than shorter
```

### Long Shots (10 seconds)
```
Total: 60 seconds
Shot length: 10 seconds
Shots: 60 ÷ 10 = 6 shots

Pros:
  ✓ Cinematic, smooth
  ✓ Lower cost (6 × $0.08 = $0.48)
  ✓ Faster to generate all shots

Cons:
  ✗ Less dynamic
  ✗ Longer per-shot render time
```

## Decision Tree

```
What do you want?
│
├─ Specific length (e.g., "exactly 1 minute")
│  ├─→ Enter total length
│  ├─→ Choose shot length
│  └─→ Get exact duration
│
├─ Let story decide (e.g., "however long it needs")
│  ├─→ Leave total length empty
│  ├─→ Choose shot length
│  └─→ Duration varies by story
│
└─ I don't care
   └─→ Keep both defaults (5s shots, story length)
```

## Configuration Examples

### config.py Presets

```python
# For YouTube Shorts (60 seconds max)
DEFAULT_SHOT_LENGTH = 3.0
TARGET_VIDEO_LENGTH = 60.0
# Result: 20 shots × 3s = 60s

# For Instagram Reels (90 seconds max)
DEFAULT_SHOT_LENGTH = 5.0
TARGET_VIDEO_LENGTH = 90.0
# Result: 18 shots × 5s = 90s

# For Documentary (story-driven)
DEFAULT_SHOT_LENGTH = 10.0
TARGET_VIDEO_LENGTH = None
# Result: Story determines shots, 10s each

# For Trailer (short, dynamic)
DEFAULT_SHOT_LENGTH = 2.0
TARGET_VIDEO_LENGTH = 30.0
# Result: 15 shots × 2s = 30s
```

## Walkthrough Example

In the web UI new-project dialog:

1. Enter your idea, e.g. "A peaceful forest with sunlight streaming through trees"
2. Set **Total video length** = `60`
3. Set **Shot length** = `5`
4. The dialog confirms the target: `60.0s video, 5.0s per shot = 12 shots` (estimated cost: 12 shots × $0.08 = $0.96)
5. Generate the story, then scenes, then 12 shots for the 60-second target
6. Images and videos render through the queue with live progress — 12 images, then 12 videos at 5.0s each (120 frames at 24fps)
7. Final video: 60 seconds (12 shots × 5 seconds); all projects remain listed on the Projects page

## Tips & Tricks

### 💡 Quick Starters
- **First time**: Keep both defaults
- **Specific length**: Enter total, then shot length
- **Story-based**: Leave total empty, enter shot length

### 💡 Cost Management
- Shorter shots = more shots = higher cost
- Longer shots = fewer shots = lower cost
- Story-based = unpredictable cost

### 💡 Time Management
- Shorter shots = faster per shot, more shots
- Longer shots = slower per shot, fewer shots
- Total time similar either way

### 💡 Quality Tips
- Trailers: 2-3 second shots (dynamic)
- Stories: 5-8 second shots (balanced)
- Documentaries: 10+ second shots (cinematic)

## Troubleshooting

**"Too many shots generated"**
→ Increase shot length or specify total length

**"Too few shots"**
→ Decrease shot length

**"Video is wrong length"**
→ Check TOTAL_LENGTH ÷ SHOT_LENGTH calculation
→ Verify VIDEO_FPS in config.py

**"Cost too high"**
→ Use longer shots (fewer images needed)

## Summary

```
INPUT → Total Length + Shot Length
         ↓
       CALCULATE → Shots = Total ÷ Shot
         ↓
       GENERATE → Only shots needed
         ↓
       RENDER → Exact target length
         ↓
       RESULT → Predictable duration & cost
```

**Video length control gives you precision and predictability!** 🎯

---
**Related docs:** [Workflow Guide](WORKFLOW_GUIDE.md) · [Configuration Guide](../getting-started/CONFIGURATION.md) · [Camera LoRA Guide](CAMERA_LORA_GUIDE.md) · [API Reference](../reference/API_REFERENCE.md) · [📚 Index](../DOCS_INDEX.md)
