# AI Agent Assistant

An in-app AI agent that can see and operate the entire AI Video Factory pipeline.
Ask it anything about your projects in natural language and it executes real
actions through tools: creating projects, generating and fixing stories, scenes,
characters, shots, queueing image/video/SFX/narration generation, managing the
render queue, editing workflows and directors, and reading/writing/searching
project files.

> "Shot 4's video prompt has the character doing the wrong action — fix it and
> regenerate" → the agent reads shot 4, rewrites the prompt, saves it and queues
> the regeneration, then tells you exactly what changed.

## Where to find it

- **Left dock (every page)** — a robot handle on the left edge opens a slide-in
  chat panel. Open-state persists per browser.
- **Agent page** — `/agent` (also in the top nav): full-size chat plus the
  settings panel (LLM, Tools, MCP, Skills).
- The chat automatically attaches the **currently open project** (when you are
  on `/projects/{id}`) as context, so "shot 4" means that project's shot 4.

## How it works

```
Chat (WS) ──► AgentEngine ──► LLM (any provider, JSON tool-call protocol)
                 │  ▲
                 ▼  │ tool results
             Tool registry (65 built-in tools wrapping the backend services)
                 ├── Projects / Story / Scenes / Characters / Shots
                 ├── Generation queue (images, videos, SFX, narration, replan)
                 ├── Workflows / Directors / App config / Asset library
                 ├── Files (sandboxed read/write/edit/search)
                 ├── Skills (agent_skills/*/SKILL.md)
                 └── MCP servers (external tools, mcp__server__tool)
```

- **Provider-agnostic**: the agent works with every supported LLM (Gemini,
  OpenAI, Zhipu, DeepSeek, Qwen, Kimi, Ollama, LM Studio) — native
  function-calling is not required; tool calls travel as JSON in the prompt.
- **Self-correcting protocol**: models occasionally drift out of the tool-call
  format — announcing actions in prose ("I'll check the shots first…"),
  leaking native markup (DeepSeek DSML `<invoke>` tags), or returning an empty
  reply. The engine parses the common drift shapes (DSML invoke blocks,
  `<tool_call>` wrappers, `{"name": …}` objects with arguments); if a reply
  still carries no tool call and reads as un-acted intent, it nudges the model
  back with the exact block format instead of ending the turn empty-handed
  (`AGENT_MAX_NUDGES`, default 3, 0 = old accept-as-final behaviour).
- **Streaming**: chat runs over WebSocket (`/api/agent/ws`); the UI shows each
  tool call and result live while the agent works. A blocking
  `POST /api/agent/chat` fallback exists.
- **Transparent**: every turn (including tool calls + results) is persisted to
  `output/agent/conversations/*.json` and rendered in the UI.
- **Bounded**: max tool iterations per message (default 12), tool results
  truncated (`AGENT_MAX_TOOL_RESULT_CHARS`).

### Chat transcript UI

Messages render like a modern agent harness — user bubbles on the right
(primary color), agent turns on the left under an avatar with a vertical
timeline. Each agent pass is a foldable row:

- **"Thought for 1.2s"** — one per LLM pass, with the pass number, duration and
  what it led to. Collapsed by default, always.
- **Narration** — if the model wrote prose before calling a tool, it renders as
  regular agent text above the call. Text the model emits *after* its tool call
  (invented "TOOL RESULT" blocks etc.) is never shown — it did not happen.
- **`✓ get_shot shot: 4`** — the tool call with a per-tool icon, live timer
  while running, and the real duration once done. Expanding shows the full
  input and output JSON (copy buttons included).
- **Answer bubble** — the final markdown reply, with a copy-on-hover button.

The live turn and the reloaded conversation share one transcript model
(`web_ui/frontend/src/lib/agentTranscript.ts`), so a page refresh renders the
identical view: all step rows stay collapsed, durations and narration included
(the engine persists `thinking_ms`/`duration_ms`/`narration`; the API backfills
`narration` for conversations saved before it existed). Scroll follows the
bottom while you are there; scrolling up pins the view and shows a
jump-to-latest button.

## Configuration

### Agent LLM

Independent of the story LLM. In **Agent → Settings → General** (persisted to
`output/agent/config.json`) or via environment. The **Effort / thinking**
dropdown appears only where the selected provider+model supports it — Zhipu
GLM-5.x (Default/Low/High/Max) and OpenAI reasoning models (Minimal/Low/Medium/
High). *Auto* (the default) sends no parameter and the model picks its own
default; DeepSeek/Gemini/Qwen/Kimi/local models have no effort setting and the
control is hidden.

| Env var | Default | Meaning |
|---|---|---|
| `AGENT_LLM_PROVIDER` | *(follows `LLM_PROVIDER`)* | gemini, openai, anthropic, zhipu, deepseek, qwen, kimi, ollama, lmstudio, strata, chatjimmy |
| `AGENT_LLM_MODEL` | *(provider default)* | Model override for the agent |
| `ZHIPU_REASONING_EFFORT` | *(auto)* | GLM-5.x thinking effort: default/low/high/max (sent as `thinking.effort`; empty = model auto) |
| `OPENAI_REASONING_EFFORT` | *(auto)* | OpenAI reasoning models (o-series/gpt-5*): minimal/low/medium/high |
| `AGENT_MAX_ITERATIONS` | `12` | Max tool round-trips per message |
| `AGENT_MAX_TOOL_RESULT_CHARS` | `32768` | Per-tool-result cap fed back to the agent |
| `AGENT_ALLOW_DANGEROUS_TOOLS` | `false` | Enables `delete_*` tools |
| `AGENT_FILE_SEARCH_USE_SHELL` | `true` | PowerShell/grep for file search |
| `AGENT_SKILLS_DIR` | `agent_skills` | Skills folder |
| `AGENT_DATA_DIR` | `output/agent` | Config + conversations storage |
| `AGENT_HISTORY_MAX_MESSAGES` | `40` | History window per prompt |
| `AGENT_REVIEW_FRAMES` | `6` | Frames sampled from each clip by the shot review |

API keys/base URLs come from the regular Configuration page per provider.

### Tools (enable/disable)

65 built-in tools grouped by category — toggle any of them in
**Agent → Settings → Tools**. Dangerous tools (delete project/shot/scene/
character/file) are hidden behind a master switch in **General**.

<details>
<summary>Full tool catalog</summary>

| Category | Tools |
|---|---|
| projects | list_projects, create_project, update_project, delete_project†, duplicate_project |
| story | get_story, update_story, generate_story |
| scenes | update_scene, add_scene, delete_scene†, generate_scene_background, generate_scene_narration |
| characters | list_characters, add_character, update_character, delete_character†, generate_character_reference |
| shots | list_shots, get_shot, update_shot, add_shot, delete_shot†, update_shots_bulk, select_shot_media |
| generation | generate_shot_image, generate_shot_video, generate_shot_soundfx, batch_regenerate_shots, replan_shots, generate_project_thumbnail |
| review | review_shots, get_shot_review, fix_reviewed_shots |
| queue | get_queue, queue_action (cancel/pause/resume/requeue/force_start), cancel_project_generation |
| workflows | list_workflows, read_workflow, write_workflow |
| directors | list_directors, read_director, write_director |
| config | get_app_config, update_app_config |
| assets | search_assets, read_asset_text, write_asset_text |
| files | list_files, read_file, write_file, edit_file, delete_file†, search_files |
| vision | view_image |
| skills | list_skills, read_skill, read_skill_file |
| system | get_project_overview |

† dangerous — gated behind *Allow dangerous tools*.
</details>

### Vision (`view_image`)

`view_image` gives the agent eyes: it loads an image (file path,
project-media ref `p/<project_id>/<dir>/<file>`, or `shot_index` +
`project_id` for a shot's current still), downscales it to
`AGENT_VISION_MAX_PIXELS` and attaches it to the conversation, so the model
can actually see and judge it (wrong character, watermark, bad composition…).
Requirements and behaviour:

- The configured provider must support vision — all ten do (DeepSeek needs a
  V4.1+ vision model such as V4.1-Flash; older text-only models fail and the
  agent falls back to text-only automatically).
- Only the images viewed in the current turn travel with the prompt (max
  `AGENT_VISION_MAX_IMAGES`, oldest dropped first); earlier turns keep only a
  `[viewed image: <path>]` note.
- The image bytes never enter the text transcript, the full wire-traffic log
  (data-urls are redacted), the persisted conversation file, the WebSocket
  events or MCP tool results — those carry a small note instead.
- If the model/API rejects the images, the agent automatically retries
  text-only and says so.

### Shot review (`review_shots` → `fix_reviewed_shots`)

> "Review all shots" · "Check shots 3, 5 and 8-10" · "Review scene 2, look at the faces"

1. **Review.** One LLM call per shot (in parallel for cloud providers) with frames
   sampled from the clip, the last frame of the clip before it and the character
   sheets, plus the shot's prompts and scene. Automatic prompt and staging checks
   and a check for scripted dialogue no shot speaks are added. Nothing is changed.
2. **Report.** The agent presents it in the chat. It is also saved to the project as
   `reviews/review_<time>.md` and `.json`. A shot is *good*, has *minor issues*,
   *needs a fix* or its review *failed*.
3. **Question.** The agent asks which shots to fix. The engine refuses
   `fix_reviewed_shots` in the same turn as the review, so nothing is rendered
   before you have answered.
4. **Fix.** What happens depends on the cause of the problem:

| Cause | Action |
|---|---|
| `prompt` | Rewrite the video prompt, render the video |
| `first_frame` (i2v) | Rewrite the image prompt, render the still, then the video |
| `render` | The prompt is right: render the video again with a new seed |
| `reference` (r2v) | Nothing automatic: regenerate the wrong character/background/prop sheet first |

- Without a list, only shots that *need a fix* are fixed; name shots with minor issues.
- Scripted `<d>` speech is kept word for word unless the problem is the dialogue
  itself or you gave instructions. A rewrite that breaks the prompt format is
  retried once, then refused.
- A shot edited, re-rendered or queued since the review is skipped with the reason.
- The previous prompts are kept in the report; previous renders stay as takes.
- Limits: the audio is not reviewed, and flaws between two sampled frames can be
  missed. Reading frames needs `ffmpeg`/`ffprobe` and a vision model; without them
  the shot is judged from its still or prompts, and the report says so.

### File sandbox

- **Read**: repository (docs, directors, workflows, …) + whole output folder.
  `.env` is never readable.
- **Write**: only inside the output folder (project dirs, assets, editor data).
  Repo areas (`docs/`, `directors/`, `workflow/`, …) are rejected with a pointer
  to the dedicated `write_director` / `write_workflow` tools. Path traversal
  (`..`) is rejected.
- **Search** (`search_files`): searches file contents with the platform's native
  tools — **PowerShell** `Get-ChildItem + Select-String` on Windows, **grep -r**
  on Linux/macOS — with an automatic pure-Python fallback. Roots: `project`,
  `projects`, `output`, `repo`, `docs`, `skills`.

### Skills

Skills are instruction playbooks in `agent_skills/<name>/SKILL.md` (YAML
frontmatter `name`/`description` + markdown body). The agent sees every
skill's name/description in its system prompt and calls `read_skill` before
following one. Create them in **Agent → Settings → Skills** or by hand — see
`agent_skills/README.md`. Shipped examples: `fix-shot-prompt`, `review-shots`,
`new-project-wizard`, `empty-project-builder`, `project-health-check`.

### MCP support

**Add external MCP servers** (filesystem, browser, databases, anything MCP) in
**Agent → Settings → MCP**:

- `stdio` — a local command, e.g. command `npx`, args `-y @modelcontextprotocol/server-filesystem C:/data`
- `http` — streamable-HTTP MCP endpoint URL

Their tools appear to the agent as `mcp__<server>__<tool>`. No extra Python
dependencies — the MCP client (stdio + HTTP) is implemented in-repo.

**This project is itself an MCP server**: `mcp_server/server.py` exposes the
same 65-tool registry to Claude Desktop, Cursor, ZCode, etc. over stdio JSON-RPC
(see `mcp_server/README.md` for client configs).

## API

| Method | Path | Purpose |
|---|---|---|
| GET/PUT | `/api/agent/config` | Agent settings + tool catalog + skills + conversations |
| GET | `/api/agent/tools` | Tool catalog |
| POST | `/api/agent/test` | Test the agent LLM |
| GET | `/api/agent/mcp/{server}/tools` | Probe an MCP server |
| GET/POST | `/api/agent/skills` | List/create skills |
| GET/DELETE | `/api/agent/skills/{name}` | Read/delete a skill |
| GET/POST | `/api/agent/conversations` | List/create conversations |
| GET/PATCH/DELETE | `/api/agent/conversations/{id}` | Load/rename/delete |
| POST | `/api/agent/chat` | Blocking chat (WS fallback) |
| WS | `/api/agent/ws` | Streaming chat (chat/stop; `llm_start`/`tool_start` (+narration)/`tool_result` (+duration_ms)/`final`/`error` events) |

## Security notes

- The agent runs with the backend's permissions — treat it like a logged-in
  user of the Web UI.
- `.env` (API keys) is never readable through file tools; `update_app_config`
  cannot write secret keys.
- Destructive tools are opt-in; the system prompt instructs the agent to
  confirm intent before using them.
- Consider a dedicated low-cost provider (e.g. a local Ollama/LM Studio model)
  for casual chat and a strong cloud model for complex editing.

## Suggested future enhancements

1. **Streaming token output** — pipe provider streaming into the WS for
   word-by-word answers (needs streaming support in `core/llm_engine.py`).
2. **Native function-calling** for OpenAI-compatible providers (`tools=`/
   `tool_choice`) — fewer JSON parse edge cases, parallel tool calls.
3. **Vision input** — let the agent *look* at a shot's image/video when the
   user says "this looks wrong" (multimodal providers already support it).
4. **Approval mode** — require a UI click before each destructive/d costly
   tool executes (queue regeneration spend guard).
5. **Agent prompt library** — per-director system-prompt fragments (e.g. a
   Singularity-mode prompt-writing coach) injected automatically per project.
6. **Scheduled tasks** — "every night at 2am regenerate failed renders"
   (cron-style jobs driving the agent).
7. **Multi-agent review** — a second model critiques shot prompts before
   generation (the shot review covers rendered clips).
8. **Undo log** — record every agent mutation (old→new) so the UI can offer
   one-click revert of an agent edit session.
9. **Voice chat** — reuse the narration TTS/ASR stack to talk to the agent.
10. **Skill marketplace folder** — git-submodule/zip import of shared skills.
