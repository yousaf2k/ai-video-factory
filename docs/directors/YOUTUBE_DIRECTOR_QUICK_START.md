# YouTube Documentary Director - Quick Start Guide

> 📚 [Docs Index](../DOCS_INDEX.md) › Director Guides › YouTube Documentary Director - Quick Start Guide
## What Is It?

The YouTube Documentary Director (`youtube_documentary`) creates viral, high-retention documentary scripts optimized specifically for YouTube. Unlike cinematic directors (Netflix), this director focuses on:

- Fast pacing and energy
- Multiple hooks throughout (not just opening)
- Pattern interrupts to recapture attention
- Call-to-actions for engagement
- YouTube optimization (titles, thumbnails, SEO)

## Quick Start

### 1. Select the Director
Start the web UI (`python web_ui/start.py`), create a new project, and pick
**youtube_documentary** from the scene director dropdown (it is discovered
automatically from `directors/scenes/documentary/`).

### 2. Generate Your First YouTube Documentary
Enter your idea — *"The mystery of the Bermuda Triangle"* — and click
**Generate Story**.

### 3. With Custom Options
Set the shot count in the new-project dialog to control video length:

- **10 scenes** ≈ 10-15 minute video — *"Hidden world of deep sea creatures"*
- **8 scenes** — *"Your topic"* (story only: generate the story and review it
  before running images/videos)

## What You Get

### Extended JSON Output
```json
{
  "title": "Documentary title",
  "style": "YouTube viral documentary",

  // YouTube Metadata
  "seo_keywords": ["keyword1", "keyword2", "keyword3"],
  "title_options": ["Clickable title 1", "Clickable title 2"],
  "thumbnail_moments": ["Visual hook description 1", "Visual hook description 2"],
  "chapters": [{"time": "0:00", "title": "Opening Hook"}],
  "description_preview": "First 150 characters...",

  // Scenes with hook types
  "scenes": [
    {
      "location": "...",
      "characters": "...",
      "action": "...",
      "emotion": "...",
      "hook_type": "shock | question | tease | pattern_interrupt | breadcrumb | cta",
      "narration": "..."
    }
  ]
}
```

## Hook Types Explained

Each scene uses one of these retention techniques:

| Hook Type | Purpose | Example |
|-----------|---------|---------|
| **shock** | Surprising fact | "What they found had been hidden for 2,000 years" |
| **question** | Rhetorical question | "Why would someone risk everything?" |
| **tease** | Promise of something amazing | "What you're about to see has never been captured" |
| **pattern_interrupt** | Unexpected twist | "But then, something happened that no one predicted" |
| **breadcrumb** | Future tease | "Wait until you see what happens at the end..." |
| **cta** | Call-to-action | "If you enjoyed this, drop a comment below" |

## YouTube-Specific Features

### 1. Opening Hook (First 30 seconds)
- Immediate shock or curiosity
- "You won't believe what happens next..."
- Visual intrigue from frame one

### 2. Pattern Interrupts (Every 45-60 seconds)
- Visual changes, narrative surprises
- Energy shifts to recapture attention
- Quick cuts, transitions, audio changes

### 3. Breadcrumbs & Teasers
- "Stick around to the end to see X"
- "Coming up next: Y"
- Creates anticipation, delivers on promises

### 4. Engagement Elements
- Rhetorical questions for comments
- "What would YOU do?" moments
- Subscribe/like prompts (1-2 per video max)

### 5. YouTube Optimization
- **Titles**: Clickable, 40-60 chars, power words
- **Thumbnails**: High-contrast visual moments designed into scenes
- **SEO**: Keywords, description preview
- **Chapters**: Timestamp suggestions for longer videos

## Usage Tips

### Best Topics
- Mysteries and unexplained phenomena
- True crime and shocking stories
- Science and technology discoveries
- History's secrets and hidden truths
- Amazing facts and mind-blowing information

### Optimal Length
- **8-12 scenes** = 8-15 minute video (sweet spot for YouTube)
- **3-5 scenes** = 3-5 minute video (shorter format)
- **12-15 scenes** = 15-20 minute video (long-form)

### Retention Checklist
Each scene should:
- [ ] Have visual energy or movement
- [ ] Include a hook_type (shock/question/tease/etc)
- [ ] Advance the story or reveal information
- [ ] Create curiosity or emotional response
- [ ] Earn its place (no filler)

## Output Location

Generated stories are saved to:
```
output/projects/{project_id}/story.json
```

## Comparison: When to Use Which Director?

| Use Case | Director |
|----------|-------|
| YouTube videos, viral content | **youtube_documentary** |
| Netflix-style cinematic documentaries | netflix_documentary |
| General documentary content | documentary |
| Dramatic narratives | dramatic |
| Simple storytelling | default |

## Troubleshooting

### Director Not Found
Check that the director file exists at
`directors/scenes/documentary/youtube_documentary.md` and restart the backend —
directors are re-discovered on startup, and the new-project dialog lists them.

### LLM Connection Error
Make sure your LLM backend is running (LM Studio, OpenAI, etc.)

### JSON Parse Errors
The director outputs strict JSON. If you get errors:
1. Check LLM is following the prompt instructions
2. Try adjusting the temperature setting
3. Review the story generation in the project logs

## Examples

Enter the idea in the new-project dialog with **youtube_documentary** selected and set the
shot count:

### Example 1: Mystery Topic
> The missing crew of the Mary Celeste

**Shot count**: 10

### Example 2: Science Discovery
> Scientists discover new species in deep ocean trench

**Shot count**: 8

### Example 3: Historical Secret
> The secret library hidden beneath the Vatican

**Shot count**: 12

## Advanced Usage

### Custom Project ID
Pass a custom `project_id` when creating the project via the REST API:

```bash
curl -X POST http://127.0.0.1:8000/api/projects \
  -H "Content-Type: application/json" \
  -d '{
    "idea": "Your topic",
    "scene_director": "youtube_documentary",
    "project_id": "my_custom_project"
  }'
```

### Combine with Other Directors
Pick the scene director (**youtube_documentary**) and shots director (e.g.
**artistic**) independently in the new-project dialog.

## What Makes It Different?

### vs. Netflix Documentary
- **Faster pacing** (45-60 sec scenes vs 2-3 min)
- **Multiple hooks** throughout vs single opening hook
- **Conversational** narration vs cinematic drama
- **Direct engagement** (CTAs) vs passive viewing
- **YouTube metadata** (titles, thumbnails, SEO) vs none

### vs. Default Documentary
- **Platform-optimized** for YouTube algorithm
- **Retention-focused** with pattern interrupts
- **Engagement-driven** with CTAs and questions
- **SEO-enhanced** with keywords and descriptions
- **Viral-oriented** structure and hooks

## Next Steps

1. **Try it out**: Generate your first YouTube documentary story
2. **Review the output**: Check the story for YouTube-specific fields
3. **Customize**: Edit the story/scenes in the editor if needed before media generation
4. **Produce**: Generate images and videos from the project page (batch via the queue)
5. **Upload**: Use the metadata (titles, descriptions, tags) for YouTube upload

## Support

For detailed information, see:
- `directors/scenes/documentary/youtube_documentary.md` - Director prompt and guidelines

## Summary

The YouTube Documentary Director is ready to use for creating engaging, viral documentary content optimized for YouTube's platform, algorithm, and viewer behavior patterns.

---
**Related docs:** [Director authoring rules (AGENTS.md)](../../AGENTS.md) · [API Reference](../reference/API_REFERENCE.md) · [📚 Index](../DOCS_INDEX.md)
