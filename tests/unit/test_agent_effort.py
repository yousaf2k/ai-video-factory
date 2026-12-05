"""
Effort / reasoning-effort wiring: provider payloads, agent engine shim, API options.
"""
import asyncio

import pytest


# ------------------------------------------------------------ provider layer

class _FakeResponse:
    status_code = 200

    def json(self):
        return {"choices": [{"message": {"content": "ok"}}]}


def test_zai_provider_sends_thinking_effort(monkeypatch):
    from core import llm_engine
    captured = {}

    def fake_post(url, json=None, headers=None, timeout=None, verify=None):
        captured["url"] = url
        captured["json"] = json
        return _FakeResponse()

    monkeypatch.setattr(llm_engine.http_session, "post", fake_post)
    provider = llm_engine.ZAIProvider(api_key="k", model="glm-5.3-flash",
                                      base_url="https://example.invalid",
                                      reasoning_effort="max")
    provider.ask("hi")
    # docs.z.ai shape: effort is a top-level reasoning_effort
    assert captured["json"]["thinking"] == {"type": "enabled"}
    assert captured["json"]["reasoning_effort"] == "max"


def test_zai_provider_omits_thinking_when_unset(monkeypatch):
    from core import llm_engine
    captured = {}

    def fake_post(url, json=None, headers=None, timeout=None, verify=None):
        captured["json"] = json
        return _FakeResponse()

    monkeypatch.setattr(llm_engine.http_session, "post", fake_post)
    provider = llm_engine.ZAIProvider(api_key="k", model="glm-5.3-flash",
                                      base_url="https://example.invalid")
    provider.ask("hi")
    assert "thinking" not in captured["json"]


def test_zai_effort_normalized_and_rejected(monkeypatch):
    from core import llm_engine
    assert llm_engine.ZAIProvider(api_key="k", model="m", reasoning_effort="HIGH").reasoning_effort == "high"
    assert llm_engine.ZAIProvider(api_key="k", model="m", reasoning_effort="bogus").reasoning_effort is None
    assert llm_engine.ZAIProvider(api_key="k", model="m").reasoning_effort is None


def test_get_provider_reads_effort_config(monkeypatch):
    from types import SimpleNamespace
    from core.llm_engine import get_provider
    shim = SimpleNamespace(ZHIPU_API_KEY="k", ZHIPU_MODEL="glm-5.3", ZHIPU_BASE_URL="",
                           ZHIPU_REASONING_EFFORT="high")
    provider = get_provider("zhipu", config_module=shim)
    assert provider.reasoning_effort == "high"


# -------------------------------------------------------------- agent engine

def test_engine_shim_applies_effort(tmp_path, monkeypatch):
    from web_ui.backend.services.agent.config_store import AgentConfigStore
    from web_ui.backend.services.agent.engine import _build_provider
    store = AgentConfigStore(path=str(tmp_path / "c.json"))
    store.save({"provider": "zhipu", "model": "glm-5.3-flash", "effort": "max"})
    provider, name, model = _build_provider(store.resolved())
    assert name == "zhipu" and model == "glm-5.3-flash"
    assert provider.reasoning_effort == "max"


def test_engine_shim_auto_sends_nothing(tmp_path):
    from web_ui.backend.services.agent.config_store import AgentConfigStore
    from web_ui.backend.services.agent.engine import _build_provider
    store = AgentConfigStore(path=str(tmp_path / "c.json"))
    store.save({"provider": "zhipu", "effort": ""})  # auto
    provider, _, _ = _build_provider(store.resolved())
    assert provider.reasoning_effort is None


def test_engine_shim_ignores_effort_for_unsupported_provider(tmp_path):
    from web_ui.backend.services.agent.config_store import AgentConfigStore
    from web_ui.backend.services.agent.engine import _build_provider
    store = AgentConfigStore(path=str(tmp_path / "c.json"))
    store.save({"provider": "zhipu", "effort": "max"})
    # deepseek: effort irrelevant — provider builds fine, no error
    store.save({"provider": "deepseek", "effort": "max"})
    provider, name, _ = _build_provider(store.resolved())
    assert name == "deepseek"
    assert not hasattr(provider, "reasoning_effort") or provider.reasoning_effort is None


# ------------------------------------------------------------------ API layer

@pytest.fixture
def client(tmp_path, monkeypatch):
    """Backend app with agent config pointed at a temp file."""
    from web_ui.backend.services.agent import config_store as cs
    monkeypatch.setattr(cs, "_store", cs.AgentConfigStore(path=str(tmp_path / "c.json")))
    from web_ui.backend.services.agent import engine as engine_mod
    engine_mod._engine = None
    from fastapi.testclient import TestClient
    from web_ui.backend.main import app
    with TestClient(app) as c:
        yield c


def test_effort_options_per_provider(client):
    import config
    from core import model_registry
    model_registry.load_models_config(force=True)
    cfg = client.get("/api/agent/config").json()["config"]

    # Options are the standard PI levels FILTERED by the effective model's
    # thinkingLevelMap: a level mapped to null is unsupported and hidden.
    # Expectations derive from the live models.json (user-owned data).
    from core import model_registry
    from web_ui.backend.api.agent import _PROVIDER_MODEL_ATTR
    model_registry.load_models_config(force=True)

    def expected_for(provider, model):
        eff = model or ""
        if not eff:
            attr = _PROVIDER_MODEL_ATTR.get(provider)
            eff = getattr(config, attr, "") if attr else ""
        return model_registry.supported_thinking_levels(provider, eff)

    assert cfg["effort_options"] == expected_for(cfg["effective_provider"], "")
    # supported ⇔ the effective provider's default model offers levels — derived
    # from the live config (the user's LLM_PROVIDER may be a non-reasoning model)
    assert cfg["effort_supported"] == bool(cfg["effort_options"])
    assert cfg["effort"] == ""  # auto by default

    def options_for(provider, model):
        client.put("/api/agent/config", json={"provider": provider, "model": model, "effort": ""})
        c = client.get("/api/agent/config").json()["config"]
        return c["effort_options"], c["effort_supported"]

    # Models whose maps mark every level null -> nothing offered
    assert options_for("openai", "gpt-4o") == ([], False)
    # DeepSeek V4 models: real off (mapped "disabled") + effort ladder
    opts, ok = options_for("deepseek", "deepseek-flash")
    assert ok and opts == config.THINKING_LEVELS
    # Reasoning model with a full map -> all standard levels
    opts, ok = options_for("openai", "gpt-5.1")
    assert ok and opts == config.THINKING_LEVELS
    # Unknown model (not in models.json) -> all levels pass through
    opts, ok = options_for("openai", "o4-mini")
    assert ok and "high" in opts and "xhigh" in opts
    client.put("/api/agent/config", json={"provider": "", "model": ""})


def test_effort_roundtrip_via_api(client):
    r = client.put("/api/agent/config", json={"effort": "max"}).json()
    assert r["effort"] == "max"
    r = client.get("/api/agent/config").json()["config"]
    assert r["effort"] == "max"
    client.put("/api/agent/config", json={"effort": ""})  # back to auto
    assert client.get("/api/agent/config").json()["config"]["effort"] == ""
