"""
AI Agent Assistant engine.

A provider-agnostic ReAct-style agent loop: the LLM answers either with plain
text (final answer) or with a JSON tool call, which is executed and fed back
until a final answer or the iteration budget is exhausted. Works with every
LLM provider supported by core.llm_engine (native function-calling is not
required — tool calls travel as structured JSON in the prompt).

Events (for the WebSocket UI):
    llm_start        – an LLM call started (iteration n)
    tool_start       – {tool, arguments, narration}
    tool_result      – {tool, ok, result|error, duration_ms}
    final            – {content} the agent's answer
    error            – {message}

Saved conversation messages carry the same details (narration, thinking_ms,
duration_ms) so the chat transcript renders a finished turn exactly like the
live one after a page refresh.
"""
import asyncio
import json
import logging
import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import config

logger = logging.getLogger(__name__)

# provider -> (model attr, api key attr, base url attr)
_PROVIDER_ATTRS = {
    "gemini": ("GEMINI_TEXT_MODEL", "GEMINI_API_KEY", "GEMINI_BASE_URL"),
    "openai": ("OPENAI_MODEL", "OPENAI_API_KEY", "OPENAI_BASE_URL"),
    "anthropic": ("ANTHROPIC_MODEL", "ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL"),
    "zhipu": ("ZHIPU_MODEL", "ZHIPU_API_KEY", "ZHIPU_BASE_URL"),
    "deepseek": ("DEEPSEEK_MODEL", "DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL"),
    "qwen": ("QWEN_MODEL", "QWEN_API_KEY", "QWEN_BASE_URL"),
    "kimi": ("KIMI_MODEL", "KIMI_API_KEY", "KIMI_BASE_URL"),
    "ollama": ("OLLAMA_MODEL", None, "OLLAMA_BASE_URL"),
    "lmstudio": ("LMSTUDIO_MODEL", None, "LMSTUDIO_BASE_URL"),
    "strata": ("STRATA_MODEL", None, "STRATA_BASE_URL"),
    "chatjimmy": ("CHATJIMMY_MODEL", None, "CHATJIMMY_BASE_URL"),
}

# Rough context-window sizes (tokens) for the usage meter. Estimates — set
# AGENT_CONTEXT_LIMIT_TOKENS to override with the exact window of your model.
_PROVIDER_CONTEXT_LIMITS = {
    "gemini": 1_000_000,
    "openai": 128_000,
    "anthropic": 200_000,
    "zhipu": 128_000,
    "deepseek": 128_000,
    "qwen": 128_000,
    "kimi": 128_000,
    "ollama": 32_000,
    "lmstudio": 32_000,
    "strata": 32_000,
    "chatjimmy": 128_000,
}

_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")


def _context_limit_tokens(provider: str) -> int:
    override = int(getattr(config, "AGENT_CONTEXT_LIMIT_TOKENS", 0) or 0)
    if override > 0:
        return override
    return _PROVIDER_CONTEXT_LIMITS.get(provider, 128_000)


def _estimate_tokens(text: str) -> int:
    """CJK-aware token estimate: ~1 token per CJK char, ~3.8 chars/token otherwise."""
    cjk = len(_CJK_RE.findall(text))
    return int(cjk + (len(text) - cjk) / 3.8)


# ------------------------------------------------------------ tool call parse

_FENCE_RE = re.compile(r"```(?:tool_call|tool|json)?\s*\n(\{.*?\})\s*\n```", re.DOTALL)
_TOOL_PREFIX_RE = re.compile(r"TOOL_CALL\s*[:：]?\s*(\{.*)", re.DOTALL | re.IGNORECASE)
_TOOLCALL_TAG_RE = re.compile(
    r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.DOTALL | re.IGNORECASE)

# DeepSeek sometimes leaks its native DSML tool markup into the reply text
# (<｜｜DSML｜｜ invoke name="...">…) instead of using the fenced protocol —
# the tags use fullwidth vertical bars, so the pattern tolerates both ｜ and |.
_DSML_TAG = r"<[｜|]*\s*DSML\s*[｜|]*"
_DSML_INVOKE_RE = re.compile(
    _DSML_TAG + r"\s*invoke\s+name=\"([^\"]+)\"\s*>(.*?)"
    r"</[｜|]*\s*DSML\s*[｜|]*\s*invoke\s*>", re.DOTALL | re.IGNORECASE)
_DSML_PARAM_RE = re.compile(
    _DSML_TAG + r"\s*parameter\s+name=\"([^\"]+)\"(?:\s+string=\"(true|false)\")?\s*>(.*?)"
    r"</[｜|]*\s*DSML\s*[｜|]*\s*parameter\s*>", re.DOTALL | re.IGNORECASE)

# Keys an LLM may use for the arguments object when it answers with the
# common {"name": ...} variant instead of the documented {"tool": ...} shape.
_ARGUMENT_KEYS = ("arguments", "args", "parameters", "input")


def _call_from_obj(parsed: Any) -> Optional[Dict[str, Any]]:
    """Normalize a parsed JSON object into a tool call, if it is one.

    Accepts {"tool": ...} plus the widespread {"name": ...} variant — but only
    with an arguments-like key present, so ordinary JSON answers that happen to
    carry a name field stay final answers.
    """
    if not isinstance(parsed, dict):
        return None
    tool = parsed.get("tool") or parsed.get("name")
    if not isinstance(tool, str) or not tool.strip():
        return None
    if "tool" not in parsed and not any(k in parsed for k in _ARGUMENT_KEYS):
        return None
    arguments = next(
        (parsed[k] for k in _ARGUMENT_KEYS if parsed.get(k) is not None), {})
    if isinstance(arguments, str):
        decoded = _try_load_json(arguments)
        arguments = decoded if isinstance(decoded, dict) else {}
    if not isinstance(arguments, dict):
        arguments = {}
    return {"tool": tool.strip(), "arguments": arguments}


def _dsml_tool_calls(text: str) -> List[Tuple[Dict[str, Any], int]]:
    """Parse leaked DSML invoke blocks: [(call, offset), ...]."""
    calls: List[Tuple[Dict[str, Any], int]] = []
    for match in _DSML_INVOKE_RE.finditer(text):
        tool = match.group(1).strip()
        if not tool:
            continue
        arguments: Dict[str, Any] = {}
        for pm in _DSML_PARAM_RE.finditer(match.group(2)):
            arg_name = pm.group(1).strip()
            encoded = (pm.group(2) or "false").lower() == "true"
            raw = pm.group(3).strip()
            if encoded:  # string="true": the body is a JSON-encoded string
                try:
                    decoded = json.loads(raw)
                    if isinstance(decoded, str):
                        raw = decoded
                except json.JSONDecodeError:
                    pass
            parsed = _try_load_json(raw)
            value = parsed if parsed is not None else raw
            if arg_name in _ARGUMENT_KEYS and isinstance(value, dict):
                arguments.update(value)  # merge the arguments object, don't nest it
            else:
                arguments[arg_name] = value
        calls.append(({"tool": tool, "arguments": arguments}, match.start()))
    return calls


def _locate_tool_call(text: str) -> Optional[Tuple[Dict[str, Any], int]]:
    """Find the tool call in an LLM reply: (call, offset of the call in text).

    Accepted shapes (most providers get this right with just the system prompt):
      - a fenced block:        ```tool_call {"tool": ..., "arguments": ...}```
      - a wrapped tag:         <tool_call> {"tool": ..., ...} </tool_call>
      - leaked native markup:  <｜｜DSML｜｜ invoke name="...">… (DeepSeek)
      - a TOOL_CALL: {...} line
      - the entire reply being a single JSON object with a "tool" (or "name")
        key
    """
    if not text:
        return None
    candidates: List[Tuple[Any, int]] = []  # (JSON string | parsed call, offset)
    for match in _FENCE_RE.finditer(text):
        candidates.append((match.group(1), match.start()))
    for match in _TOOLCALL_TAG_RE.finditer(text):
        candidates.append((match.group(1), match.start()))
    prefix = _TOOL_PREFIX_RE.search(text)
    if prefix:
        candidates.append((prefix.group(1), prefix.start()))
    candidates.extend(_dsml_tool_calls(text))
    stripped = text.strip()
    if stripped.startswith("{"):
        candidates.append((_balanced_json(stripped) or stripped, len(text) - len(stripped)))
    for candidate, offset in candidates:
        call = _call_from_obj(
            candidate if isinstance(candidate, dict) else _try_load_json(candidate))
        if call:
            return call, offset
    return None


def parse_tool_call(text: str) -> Optional[Dict[str, Any]]:
    """Extract {"tool": name, "arguments": {...}} from an LLM reply, if any."""
    located = _locate_tool_call(text)
    return located[0] if located else None


def narration_before_call(text: str) -> str:
    """What the model said to the user ahead of its tool call, if anything.

    Only the text BEFORE the call counts. Models sometimes keep writing the
    transcript themselves after it (invented "TOOL RESULT" blocks, further
    calls, even a made-up answer) — none of that happened, so it is never
    shown as agent output.
    """
    located = _locate_tool_call(text)
    return text[:located[1]].strip() if located else ""


def _balanced_json(text: str) -> Optional[str]:
    """Return the first balanced {...} block in text (string-aware)."""
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_string = False
    escape = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    return None


def _try_load_json(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    repaired = re.sub(r",\s*([}\]])", r"\1", text)  # trailing commas
    repaired = re.sub(r"(?<=\{|,)\s*'([^']+?)'\s*:", r'"\1":', repaired)  # single-quoted keys
    try:
        return json.loads(repaired)
    except json.JSONDecodeError:
        return None


# Keys an LLM may use when it wraps its final answer in a JSON object.
_ANSWER_KEYS = ("answer", "content", "text", "response", "reply", "message", "output")


def _clean_final_answer(text: str) -> str:
    """Recover readable prose from malformed final answers.

    Models in tool-call mode sometimes (a) escape newlines as literal \\n
    backslash sequences, or (b) wrap the answer in a JSON string/object like
    {"answer": "..."}. Both render as one unreadable line in the chat UI.
    """
    if not text:
        return text
    stripped = text.strip()
    # Bare JSON string literal: "line1\nline2"
    if len(stripped) > 1 and stripped.startswith('"') and stripped.endswith('"'):
        try:
            value = json.loads(stripped)
            if isinstance(value, str):
                return value.strip()
        except json.JSONDecodeError:
            pass
    # JSON object wrapper like {"answer": "..."} (objects with a "tool" key
    # are tool calls and never reach here).
    if stripped.startswith("{") and stripped.endswith("}"):
        parsed = _try_load_json(stripped)
        if isinstance(parsed, dict) and "tool" not in parsed:
            for key in _ANSWER_KEYS:
                value = parsed.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
    # Prose where every newline was escaped (no real newlines at all). Text
    # with real newlines is left alone — literal \\n there is usually inside
    # code the user wants verbatim.
    if "\\n" in text and "\n" not in text:
        cleaned = text.replace("\\r\\n", "\n").replace("\\n", "\n")
        cleaned = cleaned.replace("\\t", "\t").replace('\\"', '"')
        return cleaned
    return text


# ----------------------------------------------------- un-acted intent nudge

# Replies that ANNOUNCE actions instead of emitting the tool_call block
# ("I'll inspect the shots first…") — the main way a run ends without the
# model doing anything (observed with gpt-6-luna and others).
_INTENT_RE = re.compile(
    r"\b(i(?:'|’)ll|i\s+will|let\s+me|i(?:'|’)m\s+going\s+to|i\s+am\s+going\s+to|"
    r"i\s+need\s+to|i\s+haven(?:'|’)t|allow\s+me)\b", re.IGNORECASE)
# …while these read as completed work or a plain answer: leave the reply alone.
_DONE_RE = re.compile(
    r"\b(done|completed|finished|fixed|updated|created|deleted|removed|saved|"
    r"queued|generated|regenerated|uploaded|renamed|applied)\b|✅", re.IGNORECASE)

_NUDGE_PROMPT = (
    "Your previous reply contained NO tool_call block, so no tool ran and "
    "nothing was changed. If you meant to act, reply now with EXACTLY the "
    "fenced block:\n"
    "```tool_call\n"
    '{"tool": "<tool name>", "arguments": {<arguments object>}}\n'
    "```\n"
    "(one short sentence before it is fine). Only answer in plain text if that "
    "was truly your final answer — then repeat it.")


def _looks_like_unacted_intent(text: str) -> bool:
    """True when a no-tool-call reply still announces work to do (or is empty).

    Remnants of native tool markup (DSML tags, <tool_call> wrappers) count too:
    the model tried to call a tool in a format that failed to parse.
    """
    if not text:
        return True  # empty reply — nothing happened, worth one nudge
    if _DSML_INVOKE_RE.search(text) or _TOOLCALL_TAG_RE.search(text):
        return True
    if _INTENT_RE.search(text):
        return not _DONE_RE.search(text)
    return False


# ------------------------------------------------------------------- provider

def _build_provider(cfg: Dict[str, Any]):
    """Resolve (provider_instance, provider_name, model_label) for the agent."""
    from types import SimpleNamespace
    from core.llm_engine import get_provider

    provider_name = (cfg.get("provider") or config.AGENT_LLM_PROVIDER or config.LLM_PROVIDER or "").lower()
    model_override = cfg.get("model") or config.AGENT_LLM_MODEL or ""

    shim = SimpleNamespace()
    for attr in dir(config):
        if attr.isupper():
            setattr(shim, attr, getattr(config, attr))
    model_attr = _PROVIDER_ATTRS.get(provider_name, (None, None, None))[0]
    if model_attr and model_override:
        setattr(shim, model_attr, model_override)
    # Agent effort override: written to the provider's thinking/effort config
    # attr (the same fields the Settings page persists); custom values pass
    # through — core.llm_engine maps them to each provider's wire format.
    effort = (cfg.get("effort") or "").strip().lower()
    if effort in ("", "auto", "default"):
        effort = None
    if provider_name == "zhipu":
        shim.ZHIPU_REASONING_EFFORT = effort
    elif provider_name == "openai":
        shim.OPENAI_REASONING_EFFORT = effort
    else:
        setattr(shim, f"{provider_name.upper()}_THINKING_LEVEL", effort)
    provider = get_provider(provider_name, config_module=shim)
    model_label = model_override or (getattr(shim, model_attr, "") if model_attr else "")
    return provider, provider_name, model_label


# -------------------------------------------------------------- system prompt

_SYSTEM_PROMPT_TEMPLATE = """You are the AI Agent Assistant inside AI Video Factory — an end-to-end pipeline that turns ideas into cinematic videos (story -> scenes -> shots -> images -> videos -> narration, rendered via ComfyUI / Gemini).

You can operate the ENTIRE application through tools: create and configure projects, generate and edit stories/scenes/characters/shots, fix prompts, queue image/video/SFX/narration generation, manage the render queue, read/write project files, list/edit workflows and directors, and search project data.

## Current context
{context}

## How to respond
You think, then either call ONE tool or give the final answer.

To call a tool, reply with EXACTLY a fenced block (one short sentence before it is allowed):
```tool_call
{{"tool": "<tool name>", "arguments": {{<arguments object>}}}}
```

A reply WITHOUT a tool_call block is your final answer and ends the turn — never announce
what you are about to do ("I'll check…", "Let me look…"): emit the block, or finish.
Use ONLY this fenced format — never vendor-native tool syntax (DSML <invoke> tags,
<tool_call> tags, function-call markup).

Rules:
- Required inputs: before doing anything that needs settings the user has not provided, ASK for them — never silently fall back to defaults. For create_project specifically: if the user has not given the total duration (total_duration) and max shot duration (max_shot_duration), ask for both; if they have not picked a director, call list_directors, present the relevant story/shots directors and ask the user to select. Collect all missing values in ONE compact message (with your suggested defaults marked), wait for the answers, then proceed.
- Call tools to fetch facts before acting (e.g. get_shot before update_shot). Never invent shot ids, scene ids or file paths — look them up.
- NEVER analyze, compare, quote or edit shot/story/scene content you have not read with a tool in this conversation. The project context summary is an INDEX ONLY (no prompt text) — full text comes only from get_shot / get_story. If you haven't fetched it, you don't know it: fetch, never guess.
- One tool call per reply. After each call you receive its result and may call another tool.
- To actually SEE an image (check its content, quality, characters, watermarks...), call
view_image with its path/shot — never judge an image you have not viewed. After a view_image
call the image is attached to this conversation, so describe or analyze it in your next reply.
- When you have the answer or finished the requested change, reply with plain text for the user (no tool_call block). Keep it concise; use markdown.
- If the user reports something is wrong (e.g. "shot 4's character is doing the wrong action"), inspect the actual data first, explain what you found, fix it with the appropriate tool, then optionally queue regeneration — and say exactly what you changed.
- To review/check shots, use review_shots (it looks at the video frames of all or chosen shots). Present its report and ASK which shots to fix; change or render nothing in that turn. After the user agrees, call fix_reviewed_shots.
- Generation tools (images/videos/SFX) are queued, not instant: tell the user generation started and where to watch progress (Queue page).
- Dangerous tools (delete_*) require the user's explicit intent — confirm before destructive actions.
- If a skill matches the task, call read_skill first and follow it.

## Available tools
{tools}

## Skills (instruction playbooks — read_skill "<name>" before using)
{skills}
{mcp_section}{extra}"""


def _render_tools(tools: List[Dict[str, Any]]) -> str:
    lines = []
    for t in tools:
        params = t.get("parameters") or {}
        props = params.get("properties") or {}
        required = params.get("required") or []
        args = ", ".join(
            f"{name}{'*' if name in required else ''}" for name in props
        )
        lines.append(f"- {t['name']}({args}): {t['description'].splitlines()[0]}")
    return "\n".join(lines) if lines else "(no tools available)"


_MODE_BRIEFINGS = {
    "r2v": (
        "- WORKFLOW MODE: REFERENCE-TO-VIDEO (r2v{mode_note}). Shots have NO first-frame "
        "images — NEVER call generate_shot_image or batch-regenerate images.\n"
        "  * Visual identity comes from REFERENCE IMAGES: character 8-view sheets "
        "(generate_character_reference), scene backgrounds (generate_scene_background) "
        "and prop sheets (generate_prop_reference). They auto-attach to shots "
        "(characters -> scene background -> props, max 9 slots).\n"
        "  * Wrong look of a character/scene/prop -> regenerate that reference, not the shot.\n"
        "  * Wrong action/motion/sound in a shot -> update_shot its video_prompt "
        "(six-section full-reference format; keep the section structure), then "
        "generate_shot_video (references are picked up automatically).\n"
        "  * The skill 'r2v-workflow' has the full format rules — read_skill it before "
        "rewriting video prompts."
    ),
    "t2v": (
        "- WORKFLOW MODE: TEXT-TO-VIDEO (t2v). No images at all — NEVER call "
        "generate_shot_image or generate_character_reference. Everything (look, action, "
        "sound) is authored in the shot's video_prompt; edit it with update_shot, then "
        "generate_shot_video."
    ),
    "i2v": (
        "- WORKFLOW MODE: IMAGE-TO-VIDEO (i2v, standard). First frame per shot comes from "
        "generate_shot_image; wrong pose/action in the FIRST FRAME means fixing "
        "image_prompt and regenerating the image; wrong MOTION means fixing "
        "motion_prompt/video_prompt and regenerating the video."
    ),
}


def _project_context_block(project_id: Optional[str]) -> str:
    if not project_id:
        return ("- No project is currently open in the UI. Use list_projects / "
                "create_project when the user asks about projects.")
    try:
        from web_ui.backend.services.agent.registry import TOOLS
        handler = TOOLS["get_project_overview"].handler
        overview = handler({"project_id": project_id})
        overview["shots"] = overview.get("shots", [])[:40]
        mode = (overview.get("video_generation_type") or "i2v").lower()
        briefing = _MODE_BRIEFINGS.get(mode, _MODE_BRIEFINGS["i2v"])
        if mode == "r2v" and overview.get("r2v_mode"):
            briefing = briefing.format(mode_note=f", {overview['r2v_mode']} mode")
        else:
            briefing = briefing.format(mode_note="")
        return (f"- Active project ({project_id}):\n```json\n"
                f"{json.dumps(overview, ensure_ascii=False, default=str)[:6000]}\n```\n"
                "- WARNING: the shot entries in the JSON above are an INDEX ONLY — "
                "they contain no prompt text. Before quoting, comparing or editing "
                "any shot you MUST call get_shot for its full prompts.\n"
                + briefing)
    except Exception as exc:  # noqa: BLE001 — context is best-effort
        return f"- Active project: {project_id} (details unavailable: {exc})"


# -------------------------------------------------------------------- engine

class AgentEngine:
    def __init__(self):
        from web_ui.backend.services.agent.config_store import get_agent_config_store
        from web_ui.backend.services.agent.conversations import get_conversation_store
        from web_ui.backend.services.agent.mcp_client import get_mcp_manager
        from web_ui.backend.services.agent.skills import get_skill_store
        self.config_store = get_agent_config_store()
        self.conversations = get_conversation_store()
        self.skills = get_skill_store()
        self.mcp = get_mcp_manager()

    # -------------------------------------------------------------- provider
    def build_provider(self):
        return _build_provider(self.config_store.resolved())

    # ---------------------------------------------------------------- prompt
    async def _collect_mcp_tools(self, cfg: dict) -> tuple[List[Dict[str, Any]], Dict[str, dict]]:
        servers = {
            name: sc for name, sc in (cfg.get("mcp_servers") or {}).items()
            if sc.get("enabled", True) and (sc.get("command") or sc.get("url"))
        }
        if not servers:
            return [], servers
        try:
            listing = await asyncio.wait_for(self.mcp.list_tools(servers), timeout=45)
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"Agent MCP list_tools failed: {exc}")
            return [], servers
        errors = listing.pop("_errors", {})
        tools: List[Dict[str, Any]] = []
        for server_name, server_tools in listing.items():
            for t in server_tools:
                tools.append({
                    "name": f"mcp__{server_name}__{t['name']}",
                    "description": f"[MCP {server_name}] {t.get('description', '')}".splitlines()[0],
                    "category": "mcp",
                    "parameters": t.get("inputSchema") or {"type": "object", "properties": {}},
                    "_mcp_server": server_name,
                    "_mcp_tool": t["name"],
                })
        if errors:
            logger.info(f"Agent MCP servers failed to list: {errors}")
        return tools, servers

    def _system_prompt(self, tools: List[Dict[str, Any]], mcp_tools: List[Dict[str, Any]],
                       skills: List[Dict[str, Any]], project_id: Optional[str], cfg: dict) -> str:
        all_tools = tools + mcp_tools
        skill_lines = "\n".join(
            f"- {s['name']}: {s.get('description', '')}" for s in skills
        ) or "(none installed)"
        mcp_section = ""
        if mcp_tools:
            mcp_section = ("\n## MCP tools (external servers)\n"
                           "Same tool_call protocol; names start with mcp__<server>__.\n")
        extra = ""
        if cfg.get("extra_system_prompt"):
            extra = f"\n## Additional instructions from the user\n{cfg['extra_system_prompt']}\n"
        return _SYSTEM_PROMPT_TEMPLATE.format(
            context=_project_context_block(project_id if cfg.get("auto_include_project_context", True) else None),
            tools=_render_tools(all_tools),
            skills=skill_lines,
            mcp_section=mcp_section,
            extra=extra,
        )

    # ------------------------------------------------------------- main loop
    async def run(self, conversation_id: str, user_message: str,
                  project_id: Optional[str] = None,
                  on_event: Optional[Callable[[Dict[str, Any]], None]] = None) -> Dict[str, Any]:
        cfg = self.config_store.resolved()
        conversation = self.conversations.get(conversation_id)
        if conversation is None:
            conversation = self.conversations.create(project_id=project_id)
            conversation_id = conversation["id"]

        def emit(event: Dict[str, Any]) -> None:
            if on_event:
                try:
                    on_event(event)
                except Exception:  # noqa: BLE001 — UI errors must not kill the loop
                    logger.exception("Agent event callback failed")

        base_history = list(conversation.get("messages", []))[-config.AGENT_HISTORY_MAX_MESSAGES:]
        base_len = len(base_history)
        # Running transcript for THIS turn: user message + every assistant
        # reply + every tool result. The model sees the full chain each
        # iteration — dropping earlier turns made it lose the task mid-run.
        transcript: List[Dict[str, Any]] = base_history + [
            {"role": "user", "content": user_message}]

        try:
            provider, provider_name, model_label = self.build_provider()
        except Exception as exc:  # noqa: BLE001
            emit({"type": "error", "message": f"Agent LLM not available: {exc}"})
            return {"conversation_id": conversation_id, "error": str(exc), "steps": []}

        from web_ui.backend.services.agent.registry import get_effective_tools
        builtin = get_effective_tools(cfg)
        mcp_tools, mcp_servers = await self._collect_mcp_tools(cfg)
        mcp_by_name = {t["name"]: t for t in mcp_tools}
        skills = self.skills.list_skills()
        system_prompt = self._system_prompt(
            [t.to_schema() for t in builtin.values()], mcp_tools, skills, project_id, cfg)
        supports_vision = getattr(provider, "supports_vision", False)

        steps: List[Dict[str, Any]] = []
        final_answer: Optional[str] = None
        max_iterations = int(cfg.get("max_iterations") or config.AGENT_MAX_ITERATIONS)
        max_nudges = int(getattr(config, "AGENT_MAX_NUDGES", 3) or 3)
        nudges = 0
        limit_tokens = _context_limit_tokens(provider_name)
        last_usage: Optional[Dict[str, Any]] = None

        try:
            for iteration in range(1, max_iterations + 1):
                prompt = self._render_prompt(system_prompt, transcript)
                est_tokens = _estimate_tokens(prompt)
                last_usage = {
                    "prompt_chars": len(prompt),
                    "est_tokens": est_tokens,
                    "limit_tokens": limit_tokens,
                    "percent": round(min(100.0, 100.0 * est_tokens / limit_tokens), 1),
                }
                emit({"type": "context_usage", **last_usage})
                emit({"type": "llm_start", "iteration": iteration,
                      "provider": provider_name, "model": model_label})
                started = time.monotonic()
                # Images viewed this turn travel beside the text prompt; older
                # turns keep only their transcript note (see _persistable)
                turn_images = self._collect_images(transcript[base_len:])
                try:
                    if turn_images and supports_vision:
                        response = await asyncio.to_thread(
                            provider.ask, prompt, None, turn_images)
                    else:
                        response = await asyncio.to_thread(provider.ask, prompt)
                except Exception as ask_exc:  # noqa: BLE001
                    if not (turn_images and supports_vision):
                        raise
                    # A vision model that rejects the request (image too big,
                    # model without vision...) answers without the images
                    # rather than losing the whole run
                    logger.warning(f"Agent ask with images failed, retrying text-only: {ask_exc}")
                    transcript.append({"role": "system", "content": (
                        "The image could not be sent to the model "
                        f"({str(ask_exc)[:200]}) — continue from the text only.")})
                    response = await asyncio.to_thread(provider.ask, prompt)
                thinking_ms = int((time.monotonic() - started) * 1000)
                response = (response or "").strip()
                empty_reply = not response

                call = parse_tool_call(response)
                if call is None:
                    # Announced-but-not-executed actions ("I'll inspect the
                    # shots first…"), leaked native tool markup and empty
                    # replies get one corrective nudge instead of silently
                    # ending the turn without any work done.
                    if empty_reply:
                        response = "(empty response from model)"
                    if nudges < max_nudges and (
                            empty_reply or _looks_like_unacted_intent(response)):
                        nudges += 1
                        logger.info(f"Agent nudge {nudges}/{max_nudges}: "
                                    "reply without a usable tool_call block")
                        transcript.append({"role": "assistant", "content": response,
                                           "thinking_ms": thinking_ms})
                        transcript.append({"role": "system", "content": _NUDGE_PROMPT})
                        continue
                    final_answer = _clean_final_answer(response)
                    if not final_answer:
                        final_answer = "(empty response from model)"
                    transcript.append({"role": "assistant", "content": final_answer,
                                       "thinking_ms": thinking_ms})
                    break

                tool_name = call["tool"]
                arguments = call.get("arguments") or {}
                narration = narration_before_call(response)
                emit({"type": "tool_start", "tool": tool_name, "arguments": arguments,
                      "narration": narration})
                started = time.monotonic()
                if tool_name == "fix_reviewed_shots" and any(
                        s["tool"] == "review_shots" and s["ok"] for s in steps):
                    # The user has not seen this report yet, so cannot have agreed
                    result = {"ok": False, "tool": tool_name, "error": (
                        "Not run: the user has not seen the review yet. Answer with the "
                        "report now and ask which shots to fix.")}
                else:
                    result = await self._dispatch(tool_name, arguments, cfg, mcp_by_name,
                                                  mcp_servers, include_images=True)
                duration_ms = int((time.monotonic() - started) * 1000)
                # A view_image result carries the actual image bytes — they
                # travel to the model through the transcript, never through the
                # text result, the UI events or the persisted conversation.
                image_payload = None
                if isinstance(result.get("result"), dict):
                    image_payload = result["result"].pop("image", None)
                emit({"type": "tool_result", "tool": tool_name, "ok": result.get("ok"),
                      "result": result.get("result") if result.get("ok") else result.get("error"),
                      "duration_ms": duration_ms})
                steps.append({"tool": tool_name, "arguments": arguments,
                              "ok": result.get("ok", False),
                              "result": result.get("result") if result.get("ok") else result.get("error")})
                # thinking_ms / duration_ms / narration are transcript display
                # metadata (_render_prompt reads role/content only).
                transcript.append({
                    "role": "assistant", "content": response,
                    "tool_call": {"tool": tool_name, "arguments": arguments},
                    "narration": narration, "thinking_ms": thinking_ms,
                })
                transcript.append({
                    "role": "tool_result", "tool": tool_name,
                    "ok": result.get("ok", False),
                    "content": self._stringify_result(result),
                    "duration_ms": duration_ms,
                })
                if image_payload:
                    if supports_vision:
                        transcript.append({
                            "role": "image",
                            "path": image_payload.get("path", ""),
                            "data_url": image_payload.get("data_url", ""),
                        })
                    else:
                        transcript.append({
                            "role": "system",
                            "content": (f"view_image: the current provider ({provider_name}) "
                                        "cannot see images — describe it as unavailable to the user."),
                        })
            else:
                final_answer = (
                    "I reached my tool-call budget for this message. Here is the last "
                    "tool activity — ask me to continue if anything is still missing.\n\n"
                    + "\n".join(f"- `{s['tool']}` → {'ok' if s['ok'] else 'failed'}" for s in steps[-5:]))
                transcript.append({"role": "assistant", "content": final_answer})
        except asyncio.CancelledError:
            transcript.append({"role": "system", "content": "Generation cancelled by user."})
            self.conversations.append_messages(conversation_id, self._persistable(transcript[base_len:]))
            emit({"type": "error", "message": "Cancelled."})
            return {"conversation_id": conversation_id, "cancelled": True, "steps": steps}
        except Exception as exc:  # noqa: BLE001
            logger.exception("Agent loop failed")
            transcript.append({"role": "assistant", "content": f"Agent error: {exc}"})
            emit({"type": "error", "message": str(exc)})
            self.conversations.append_messages(conversation_id, self._persistable(transcript[base_len:]))
            return {"conversation_id": conversation_id, "error": str(exc), "steps": steps}

        if project_id and conversation.get("project_id") != project_id:
            self.conversations.update(conversation_id, project_id=project_id)
        self.conversations.append_messages(conversation_id, self._persistable(transcript[base_len:]))
        if last_usage:
            self.conversations.update(conversation_id, context_usage=last_usage)
        emit({"type": "final", "content": final_answer or ""})
        return {
            "conversation_id": conversation_id,
            "answer": final_answer or "",
            "steps": steps,
            "iterations": len(steps) + (1 if final_answer else 0),
            "context": last_usage,
        }

    # ------------------------------------------------------------- dispatch
    async def _dispatch(self, tool_name: str, arguments: Dict[str, Any], cfg: dict,
                        mcp_by_name: Dict[str, Dict[str, Any]], mcp_servers: Dict[str, dict],
                        include_images: bool = False) -> Dict[str, Any]:
        if tool_name in mcp_by_name:
            meta = mcp_by_name[tool_name]
            try:
                result = await asyncio.wait_for(
                    self.mcp.call(meta["_mcp_server"], meta["_mcp_tool"], arguments, mcp_servers),
                    timeout=120)
                ok = not result.get("isError", False)
                return {"ok": ok, "tool": tool_name,
                        "result" if ok else "error": result.get("content", "")}
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "tool": tool_name, "error": f"MCP call failed: {exc}"}
        from web_ui.backend.services.agent.registry import execute_tool
        return await execute_tool(tool_name, arguments, cfg, include_images=include_images)

    # -------------------------------------------------------------- helpers
    @staticmethod
    def _collect_images(turn: List[Dict[str, Any]]) -> List[str]:
        """Data URLs of the images viewed in this turn, newest last, capped —
        only they travel with the next prompt (config.AGENT_VISION_MAX_IMAGES)."""
        urls = [m.get("data_url") for m in turn
                if m.get("role") == "image" and m.get("data_url")]
        limit = max(1, int(getattr(config, "AGENT_VISION_MAX_IMAGES", 4) or 4))
        return urls[-limit:]

    @staticmethod
    def _persistable(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Copy of a transcript safe to store: image bytes become a note (the
        model saw them during the run; later turns only need the fact)."""
        out = []
        for msg in messages:
            if msg.get("role") == "image":
                out.append({"role": "system",
                            "content": f"[viewed image: {msg.get('path', '?')}]"})
            else:
                out.append(msg)
        return out
    @staticmethod
    def _stringify_result(result: Dict[str, Any]) -> str:
        if not result.get("ok"):
            return f"ERROR: {result.get('error', 'unknown error')}"
        payload = result.get("result")
        try:
            text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            text = str(payload)
        limit = config.AGENT_MAX_TOOL_RESULT_CHARS
        if len(text) > limit:
            omitted = len(text) - limit
            text = (text[:limit]
                    + f"\n…[RESULT TRUNCATED — {omitted} chars omitted. Re-query more "
                      "narrowly (e.g. get_shot one shot at a time, or read_file with "
                      "offset) if you need the missing part.]")
        return text

    @staticmethod
    def _render_prompt(system_prompt: str, messages: List[Dict[str, Any]]) -> str:
        parts: List[str] = [system_prompt, "", "## Conversation so far"]
        for msg in messages:
            role = msg.get("role", "user")
            if role == "user":
                parts.append(f"User: {msg.get('content', '')}")
            elif role == "assistant":
                # content holds the model's raw reply — including its own fenced
                # tool_call block when it made one (kept verbatim so the model
                # keeps seeing the exact format it should emit).
                parts.append(f"Assistant: {msg.get('content', '')}")
            elif role == "tool_result":
                status = "ok" if msg.get("ok") else "FAILED"
                parts.append(f"TOOL RESULT ({msg.get('tool')}, {status}):\n{msg.get('content', '')}")
            elif role == "image":
                parts.append(f"[IMAGE ATTACHED: {msg.get('path', '?')} — "
                             "it is visible to you; describe/analyze it when relevant]")
            elif role == "system":
                parts.append(f"System: {msg.get('content', '')}")
        parts.append("Assistant:")
        return "\n\n".join(parts)

    # ----------------------------------------------------------------- test
    async def test_connection(self) -> Dict[str, Any]:
        cfg = self.config_store.resolved()
        try:
            provider, provider_name, model_label = self.build_provider()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "provider": cfg.get("provider"), "error": str(exc)}
        try:
            reply = await asyncio.to_thread(provider.ask, "Reply with exactly one word: PONG")
            return {"ok": True, "provider": provider_name, "model": model_label,
                    "reply": (reply or "").strip()[:100]}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "provider": provider_name, "model": model_label,
                    "error": str(exc)}


_engine: Optional[AgentEngine] = None


def get_agent_engine() -> AgentEngine:
    global _engine
    if _engine is None:
        _engine = AgentEngine()
    return _engine
