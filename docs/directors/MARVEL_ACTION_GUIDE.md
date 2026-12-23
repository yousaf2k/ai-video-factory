# Marvel Action Directors

> 📚 [Docs Index](../DOCS_INDEX.md) › Director Guides › Marvel Action Directors

## Overview

The **Marvel Action** directors make live-action superhero blockbusters in the style of a shared comic-book universe — the feel of *Avengers*, *Spider-Man* or *Iron Man*: city-scale action, iconic hero framing, photo-real visual effects, and heroes who keep joking while the world falls apart.

It is a pair of directors, like the other movie genres:

| | Director id | Lives in |
| --- | --- | --- |
| Scene | `movie/marvel_action` | `directors/scenes/movie/marvel_action.md` |
| Master script | `movie/marvel_action` | `directors/master_script/movie/marvel_action.md` |
| Shots | `marvel_action` | `directors/shots/marvel_action.md` |

## Usage

In the Web UI's new-project dialog:

1. **Project type**: `Movie` — this is what lists the scene director and switches on the screenplay (dialogue) pipeline.
2. **Scene director**: `Marvel Action` (`movie/marvel_action`). The master script director stays on Automatic (it picks `movie/marvel_action`'s own master-script layer) or choose one explicitly.
3. **Video generation**: choose it *before* the shots director — switching to r2v/t2v resets the shots director to the format's base. `r2v` with Reference Mode `Singularity` gives the best suit and face consistency across clips (the shots are generated from reference sheets); `i2v` (the default) and `t2v` work too.
4. **Shots director**: `Marvel Action` (`marvel_action`).
5. **Idea**: anything — see below.

## What the idea becomes

Any idea is re-imagined inside a shared superhero universe: the underdog becomes a new hero, the clashing group a team that has to assemble, the powerful antagonist a supervillain whose power counters the hero's, the impersonal threat an invasion or a rogue machine.

- If the idea **names** established heroes, villains or teams, the film is about them.
- Otherwise the directors invent **original** heroes, villains and teams in that mold — new names, powers and designs. This is the default, and it keeps the output yours to publish.

Sample ideas:

- "A rookie hero fails to stop a bank robbery and has to face the city that saw it."
- "Three heroes who hate each other must hold a bridge against a drone swarm."
- "A young wall-crawler has to be home by ten — and a portal opens over the city."
- "Dialogs in Urdu: an armored inventor's suit is stolen the night the sky tears open."

## How it works

```
Idea
 ├─ Pass 1  movie/_base/master_script_marvel_action.md   superhero universe + the shared screenplay rules
 │          → a witty, city-scale screenplay: banter, the fall, the rise, a closing stinger
 ├─ Pass 2  movie/marvel_action.md                        scenes with dialogue; suits, gear as props, sets, score
 └─ Shots   marvel_action.md                              hero framing, one look per power, banter staged for lip-sync
```

### Pass 1 runs in the director's voice

The screenplay pass is family-wide (`movie/_base/master_script.md`) for every movie genre. Marvel Action additionally ships its own Pass-1 layer, `movie/_base/master_script_marvel_action.md`: `resolve_master_script_director` (`core/story_engine.py`) gives a director's `master_script_<director>.md` precedence over its family's prompt, and the layer includes the shared rules underneath itself. So the banter, the hero's fall and rise and the stinger are written into the screenplay itself — not only into the scene pass. Other movie directors are unaffected.

### Rules chosen for the pipeline

- **Unmasked to talk.** Character sheets show each hero unmasked in the complete suit, and conversations are staged with the visor up or the mask off, so the video model can lip-sync; masked heroes only shout short lines.
- **One power, one look.** Every power keeps one color, light source, motion and sound, written in the same words in every shot — what keeps separately generated clips consistent.
- **No morphing.** Suits go on with plates snapping shut and lights powering on; a hero who transforms does so off screen.
- **Family-blockbuster rating.** Damage is scuffs and broken plates, never blood.
- **No studio or franchise names** reach the image and video prompts — the look is described instead, so hosted generators do not reject them.

## Customizing

| File | Controls |
| --- | --- |
| `story/movie/_styles/style_movie_marvel_action.md` | tone, emotional beats, dialogue voice (used by both story passes) |
| `story/movie/_contexts/context_movie_marvel_tropes.md` | hero and villain archetypes, team dynamics, set pieces, guardrails (both passes) |
| `story/movie/_base/master_script_marvel_action.md` | how an idea is re-imagined, cast size, beat map, staging rules |
| `story/movie/marvel_action.md` | scene pass: `style`, characters, props, sets, score, titles |
| `shots/marvel_action.md` | directing rules: hero grammar, banter staging, score |
| `shots/cameras/camera_marvel_cinematic.md` | camera, lens grammar, framing → `camera` value |
| `shots/styles/style_shots_marvel_action.md` | the look: grade, palette, light, materials |
| `shots/contexts/context_visual_marvel.md` | visual vocabulary: suits, villains, locations, VFX palette |
| `shots/soundfx/soundfx_marvel.md` | sound-effect vocabulary |

All of them are editable in the Web UI's directors editor. To give another director the same Pass-1 treatment, add `<family>/_base/master_script_<director>.md`, write its own rules first and `{{include:master_script}}` last.

## Tips

- **Length**: 120–300 seconds gives the beat map room (a cold open, a team scene, the low point, the rise, the stinger). Under 90 seconds the cast is capped at three speakers.
- **Character sheets**: they are photo-real by default; the `Cinematic Movie Style` option of the sheet template's style menu adds the anamorphic blockbuster look.
- **Dialogue language**: as for every movie director — name it in the idea ("Dialogs in Urdu").
- **Existing projects**: editing the layers does not change a project's saved story; regenerate the story to pick the changes up.
