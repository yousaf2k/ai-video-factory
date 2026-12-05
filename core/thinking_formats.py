"""
Thinking wire formats (PI compat.thinkingFormat implementations).

build(format, level) translates a mapped thinking level into the request-body
field(s) a model's API expects. The level arriving here is either:
  - "off"            — hard disable (story generation / hard-off sentinel)
  - a mapped value   — already translated through the model's thinkingLevelMap
                       in models.json (e.g. "low", "none", "max", "true")
  - a custom value   — passes through the map unchanged

Formats (same ids as PI's openai-completions compat.thinkingFormat):
  openai             reasoning_effort                       (off -> "none" = no reasoning tokens)
  openrouter         reasoning.effort                       (off -> nothing)
  deepseek           thinking.type + top-level reasoning_effort (V4: real
                     off via "disabled")
  together           reasoning.enabled
  baseten            chat_template_kwargs.thinking
  zai                thinking.type + top-level reasoning_effort (GLM-5.x;
                     off -> nothing unless the model's map says "disabled")
  qwen               top-level enable_thinking + reasoning_effort when the
                     mapped value is a real level (boolean map values keep
                     the request pure enable_thinking for DashScope)
  chat-template      chat_template_kwargs.thinking
  qwen-chat-template chat_template_kwargs.enable_thinking
  qwen-chat-template-effort
                     chat_template_kwargs.enable_thinking + top-level
                     reasoning_effort (local Qwen servers, e.g. Strata)
  string-thinking    top-level thinking (bool or level string)
  ant-ling           reasoning.effort                       (off -> nothing)
  anthropic          thinking.type adaptive/disabled/between_tools +
                     output_config.effort                   (off -> nothing unless mapped)

Unknown formats / unmapped situations return {} — nothing is sent and the
model default applies.
"""
from typing import Any, Dict, Optional

# Levels that mean "no thinking" for bool-style formats
_FALSEY = ("off", "disabled", "false", "no", "none", "0")
_TRUTHY = ("true", "on", "yes", "1", "enabled")


def _as_bool(value: Any, default: bool = True) -> bool:
    """Bool-parse a mapped level ('true'/'false' strings from maps, custom
    values fall back to the default)."""
    v = str(value).strip().lower()
    if v in _FALSEY:
        return False
    if v in _TRUTHY:
        return True
    return default


def _as_bool_or_str(value: Any) -> Any:
    """For string-thinking: bool-parse true/false, pass other levels (e.g.
    'high'/'medium' for gpt-oss-style models) through as strings."""
    v = str(value).strip().lower()
    if v in _FALSEY:
        return False
    if v in _TRUTHY:
        return True
    return str(value)


def build(fmt: Optional[str], level: str) -> Dict[str, Any]:
    """Request-body field(s) for the given format and mapped level.

    Returns {} when nothing should be sent (unknown format or a format with
    no off-representation receiving a hard off).
    """
    if not fmt or not level:
        return {}
    fmt = str(fmt).strip().lower()
    off = level == "off"

    if fmt == "openai":
        # reasoning_effort="none" completely disables hidden reasoning tokens;
        # mapped values pass through verbatim.
        return {"reasoning_effort": "none" if off else level}

    if fmt == "openrouter":
        return {} if off else {"reasoning": {"effort": level}}

    if fmt == "deepseek":
        # V4 models (deepseek-flash / v4-pro): thinking is default-on with a
        # REAL off (thinking.type "disabled") and a top-level reasoning_effort
        # (low/high/max on the wire — other standard levels arrive already
        # remapped via thinkingLevelMap). The old chat/reasoner model split
        # is gone; one model serves both modes.
        v = str(level).strip().lower()
        if off or v == "disabled":
            return {"thinking": {"type": "disabled"}}
        fields: Dict[str, Any] = {"thinking": {"type": "enabled"}}
        if v not in _TRUTHY:
            fields["reasoning_effort"] = str(level)
        return fields

    if fmt == "together":
        return {"reasoning": {"enabled": not off}}

    if fmt == "baseten":
        return {"chat_template_kwargs": {"thinking": not off}}

    if fmt == "zai":
        # docs.z.ai shape: thinking.type enabled/disabled + a TOP-LEVEL
        # reasoning_effort (the old thinking.effort field is gone). Effort
        # values arrive pre-mapped via thinkingLevelMap: the 5.3+/5.4
        # family accepts only low/high/max on the wire (disable is no
        # longer supported there and thinking.type "disabled" errors — so
        # a hard off omits the block and the model default applies);
        # GLM-5.2 takes the full ladder and a mapped "disabled" off mode.
        v = str(level).strip().lower()
        if v == "disabled":
            return {"thinking": {"type": "disabled"}}
        if off or v in _FALSEY:
            return {}
        fields: Dict[str, Any] = {"thinking": {"type": "enabled"}}
        if v not in _TRUTHY:
            fields["reasoning_effort"] = str(level)
        return fields

    if fmt == "qwen":
        # enable_thinking is the on/off switch; when the mapped value is a
        # real effort level (low/medium/high/custom - not true/false), it is
        # also passed as reasoning_effort for OpenAI-compatible servers
        # (Strata/vLLM) that support effort levels on qwen models.
        v = str(level).strip().lower()
        fields: Dict[str, Any] = {"enable_thinking": v not in _FALSEY}
        if v not in _FALSEY and v not in _TRUTHY:
            fields["reasoning_effort"] = level
        return fields

    if fmt == "chat-template":
        return {"chat_template_kwargs": {"thinking": not off}}

    if fmt == "qwen-chat-template":
        return {"chat_template_kwargs": {"enable_thinking": not off}}

    if fmt == "qwen-chat-template-effort":
        # Local/self-hosted Qwen servers (Strata/vLLM/SGLang): thinking is
        # toggled through chat_template_kwargs (top-level enable_thinking is
        # a cloud-only argument per the model card), while reasoning_effort
        # stays top-level. Qwen3.8-Flash-Next accepts only xhigh/medium/low
        # — other levels arrive nulled via thinkingLevelMap and send nothing.
        v = str(level).strip().lower()
        fields: Dict[str, Any] = {
            "chat_template_kwargs": {"enable_thinking": v not in _FALSEY}}
        if v not in _FALSEY and v not in _TRUTHY:
            fields["reasoning_effort"] = str(level)
        return fields

    if fmt == "string-thinking":
        return {"thinking": False if off else _as_bool_or_str(level)}

    if fmt == "ant-ling":
        return {} if off else {"reasoning": {"effort": level}}

    if fmt == "anthropic":
        # Claude (adaptive thinking). Mapped wire values first: the model's
        # thinkingLevelMap may translate "off" into an explicit off mode it
        # accepts — "between_tools" (Sonnet 5.5; no tool use in this
        # pipeline = effectively off) or "disabled" (only some models;
        # Opus/Fable/Sonnet 5.5 400 on it). Without a mapped value there is
        # NO universal off: a hard off sends nothing and the model default
        # applies (always-on for Fable/Opus). Otherwise the documented
        # opt-in thinking.type="adaptive" ships with every level (without
        # it the adaptive models like Sonnet/Haiku may skip thinking
        # entirely), depth is output_config.effort (low..max via the map).
        # budget-style extended thinking is rejected by these models —
        # never send it.
        v = str(level).strip().lower()
        if v == "disabled":
            return {"thinking": {"type": "disabled"}}
        if v == "between_tools":
            return {"thinking": {"type": "between_tools"}}
        if off or v in _FALSEY:
            return {}
        return {"thinking": {"type": "adaptive"},
                "output_config": {"effort": str(level)}}

    return {}
