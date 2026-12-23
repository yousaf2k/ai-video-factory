# Story Stages: Master Script → Scenes → Shots

The story pipeline is user-driven and runs in three stages, one director type
per stage. This replaced the old hidden two-pass "story generation" call.

| Stage | Director type | Folder | Writes |
|---|---|---|---|
| 1. Master script | **Master Script Director** — `master_script` | `directors/master_script/<family>/` | `story.json.master_script`, plus seeds for title, style, cast and tags |
| 2. Scenes | **Scene Director** — `scenes` | `directors/scenes/<family>/` | scenes, cast, title and style in `story.json` |
| 3. Shots | **Shots Director** — `shots` (unchanged) | `directors/shots/` | `shots.json` |

The saved artifact keeps the name **story**: `story.json`, the `/story` API
routes and the `generate_story` / `get_story` / `update_story` agent tools are
unchanged. Only the *director role* was renamed — what used to be called the
"story director" is the **scene director**.

## The flow in the Web UI

- **New project (documentary/movie):** pick a Scene Director and (optionally) a
  Master Script Director — "Automatic" resolves to the family default.
  Creation runs stage 1 (the master script) and opens the project. Turn on
  **"Generate scenes automatically"** to also run stage 2 in one click;
  "Generate shots after story" implies it, since shots need scenes.
- **Project page:** a new **Master Script** editor lets you review and edit the
  script, **Regenerate script**, or **Generate scenes** from it. When the
  script is edited or regenerated after scenes exist, the scenes are flagged
  **"Scenes out of date"** until you regenerate them.
- **Edit page:** the scenes tab's **Generate Scenes** button rebuilds scenes
  from the saved master script (falling back to the combined call when no
  script exists).

ThenVsNow, ASMR and prompts-file projects stay single-pass — they keep using
`POST /story/generate` and have no script stage.

## Staleness

`story.json` records the hash of the master script the scenes were last saved
against (`master_script_hash` in the project metadata, computed by
`core/story_stages.master_script_hash`). Editing the script
(`PUT /script`) or regenerating it does not touch the scenes — it only flags
them stale (`scenes_are_stale`). Regenerating scenes (`POST /scenes/generate`)
re-saves against the current script and clears the flag. Projects created
before this change have no hash and count as up to date.

## API

| Route | Purpose |
|---|---|
| `POST /api/projects/{id}/script/generate` | Stage 1 — generate the master script (`{"director": "..."}` optional) |
| `GET /api/projects/{id}/script` | The script, its director, `has_scenes`, `scenes_stale` |
| `PUT /api/projects/{id}/script` | Edit the script text (no LLM call) |
| `POST /api/projects/{id}/scenes/generate` | Stage 2 — scenes from the saved script |
| `POST /api/projects/{id}/story/generate` | Unchanged one-click combined call (ThenVsNow/ASMR/prompts-file) |

Stage routes return 400 for ThenVsNow, ASMR and prompts-file projects.

`GET /api/config/directors` groups by `master_script` / `scenes` / `shots` and
keeps a deprecated `story` alias of the `scenes` list.

## Agent tools

`generate_master_script`, `get_master_script`, `update_master_script` and
`generate_scenes` join the existing `generate_story` / `get_story` /
`update_story`. `create_project` takes `scene_director` and
`master_script_director` (`story_director` still accepted, deprecated).

## Backward compatibility (deprecated aliases)

- Director type `story` (and `scene`, `script`) normalizes to `scenes`
  (`master_script`) on every loader entry point.
- Metadata key `story_director` / `story_agent` is read as `scene_director`;
  an idempotent startup sweep (`migrate_legacy_director_keys`) rewrites old
  meta files on disk.
- Request fields `story_director` (create/update project) and the `story` key
  in the directors response stay accepted.

Removing the aliases is a planned later cleanup.

## Core layout

- `core/story_engine.py` — `generate_master_script()` (Pass 1),
  `generate_scenes()` (Pass 2), `build_story()` composes both with an identical
  LLM call sequence; `resolve_master_script_director()` picks the stage-1
  prompt (explicit choice → `<family>/<name>` → `<family>/default` →
  `documentary/default`).
- `core/story_stages.py` — hash, staleness and legacy-key helpers.
- `core/project_manager.py` — `save_master_script()`, `update_master_script()`,
  hash recording in `save_story()`.
- Master-script directors live in `directors/master_script/<family>/`;
  movie families can ship a director-specific layer
  (`movie/marvel_action.md`) that normally includes the family default
  (`_base/screenplay.md`).