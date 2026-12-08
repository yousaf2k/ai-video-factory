# Project Management Guide

> 📚 [Docs Index](../DOCS_INDEX.md) › Guides › Project Management Guide
## Overview

The AI Film Studio now includes **crash recovery and project management**. All outputs (story, shots, images) are automatically saved, and you can continue interrupted generations.

## Features

✅ **Automatic Progress Saving** - Every step is saved in real-time
✅ **Crash Recovery** - Resume from where you left off
✅ **Project History** - Track all your video generations
✅ **Output Preservation** - Story, prompts, and images are stored
✅ **Smart Continuation** - Skip completed shots on resume

## Project Structure

Each project creates a directory with all outputs:

```
output/projects/project_YYYYMMDD_HHMMSS/
├── project_YYYYMMDD_HHMMSS_meta.json    # Project metadata & progress
├── story.json                            # Generated story
├── shots.json                            # All shot data (prompts)
└── images/                               # Generated images
    ├── shot_001.png
    ├── shot_002.png
    └── ...
```

## Usage

### Starting a New Video

Create a new project from the web UI (new-project dialog). A new project is automatically created and tracked.

### Crash Recovery

If the system crashes or stops, open the project from the **Projects page** in the web UI. Incomplete projects are detected automatically and shown with their progress:

```
Project ID: project_20250208_002238
Started: 2025-02-08T00:22:38.123456
Idea: A documentary about the Indus Valley Civilization...

Progress:
  Total shots: 7
  Images generated: 4
  Videos rendered: 2

Shot Status:
  [DONE] Shot 1: Sweeping aerial view...
  [DONE] Shot 2: Animated map...
  [IMG]  Shot 3: Detailed CGI recreation...
  [TODO] Shot 4: Close-ups of artifacts...
  ...
```

Continue the project from where it left off, or start a new project instead.

### Viewing Projects

Open the **Projects page** in the web UI to list all projects:

```
✓ COMPLETE | project_20250207_143000
  Idea: A futuristic city at sunset with flying cars...
  Started: 2025-02-07T14:30:00
  Progress: 7/7 images, 7 videos

⏳ IN PROGRESS | project_20250208_002238
  Idea: A documentary about the Indus Valley Civilization...
  Started: 2025-02-08T00:22:38
  Progress: 4/7 images, 2 videos
```

Click a project to view its detailed info (story, shots, images, videos).

## Project Files Explained

### metadata file (`project_XXX_meta.json`)

Contains:
- Project ID and timestamp
- Original idea
- Start/completion times
- Step completion status
- Shot details with prompts and progress
- Statistics

Example:
```json
{
  "project_id": "project_20250208_002238",
  "timestamp": "20250208_002238",
  "idea": "A documentary about the Indus Valley Civilization...",
  "started_at": "2025-02-08T00:22:38.123456",
  "completed": false,
  "steps": {
    "story": true,
    "scene_graph": true,
    "shots": true,
    "images": false,
    "videos": false
  },
  "shots": [
    {
      "index": 1,
      "image_prompt": "Sweeping aerial view...",
      "motion_prompt": "slow camera pan...",
      "camera": "slow pan",
      "image_generated": true,
      "image_path": "output/projects/project_20250208_002238/images/shot_001.png",
      "video_rendered": true
    },
    ...
  ],
  "stats": {
    "total_shots": 7,
    "images_generated": 4,
    "videos_rendered": 2
  }
}
```

### story.json

The complete generated story in JSON format:

```json
{
  "title": "Indus Valley: Cradle of Civilization",
  "style": "ultra cinematic documentary",
  "scenes": [...]
}
```

### shots.json

All shot data with prompts:

```json
[
  {
    "index": 1,
    "image_prompt": "Sweeping aerial view of the Indus River valley...",
    "motion_prompt": "slow, majestic camera pan from left to right",
    "camera": "slow pan",
    "image_path": "images/shot_001.png"
  },
  ...
]
```

## Scenarios

### Scenario 1: System Crashes During Image Generation

1. Generation is running for a 7-shot project
2. System crashes after generating 3 of 7 images
3. Reopen the project from the Projects page — it shows 3/7 images done
4. Continue the project
5. System generates remaining 4 images
6. Continues to video rendering

### Scenario 2: ComfyUI Runs Out of VRAM Mid-Generation

1. ComfyUI stops after 2 videos
2. Fix VRAM issue (close other apps)
3. Reopen the project and continue - completed shots are skipped
4. Renders remaining 5 videos

### Scenario 3: Want to Reuse Prompts from Previous Project

1. Open the project from the Projects page (or `output/projects/project_XXX/shots.json`)
2. Copy prompts from `shots.json`
3. Edit as needed
4. Use in new video or share with others

### Scenario 4: Starting Fresh

1. Create a new project from the new-project dialog
2. A new project is created with a new timestamp

## Best Practices

1. **Check Projects Regularly**: Open the Projects page in the web UI to see progress
2. **Backup Important Projects**: Copy entire project directory to safe location
3. **Review Prompts**: Check `shots.json` to see what prompts were generated
4. **Monitor Disk Space**: Projects accumulate - clean up old ones periodically (delete from the Projects page)

## Troubleshooting

### "Project not found" error

- Check the project ID is correct
- Verify project directory exists in `output/projects/`

### Images already generated but not marked

- The system checks if files exist before regenerating
- You can manually mark shots complete by editing the metadata file

### Cannot continue project

- If project files are corrupted, you may need to start fresh
- Copy prompts from the old project's `shots.json` to reuse them

## Advanced: Manual Project Management

### Create a custom project from existing data

1. Create project directory structure
2. Create `shots.json` with your prompts
3. Place images in `images/` folder
4. Generate videos for the project from the web UI

### Extract prompts from a project

```bash
# Copy shots JSON
cp output/projects/project_XXX/shots.json my_shots.json

# View prompts
python -m json.tool my_shots.json | less
```

## Directory Structure

```
<project root>\
├── core\
│   └── project_manager.py   # Project tracking module
├── output\
│   └── projects\            # All project data
│       ├── project_20250207_143000\
│       │   ├── project_20250207_143000_meta.json
│       │   ├── story.json
│       │   ├── shots.json
│       │   └── images\
│       │       ├── shot_001.png
│       │       └── ...
│       └── project_20250208_002238\
│           └── ...
```

## Summary

The project management system ensures:

✅ **No Lost Work** - Everything is saved in real-time
✅ **Easy Recovery** - Continue a project with one click from the Projects page
✅ **Full History** - Track all your generations
✅ **Reusable Data** - Export prompts, share projects
✅ **Smart Resuming** - Only does what's needed

**Never lose progress again!**

---
**Related docs:** [Workflow Guide](WORKFLOW_GUIDE.md) · [Configuration Guide](../getting-started/CONFIGURATION.md) · [Camera LoRA Guide](CAMERA_LORA_GUIDE.md) · [API Reference](../reference/API_REFERENCE.md) · [📚 Index](../DOCS_INDEX.md)
