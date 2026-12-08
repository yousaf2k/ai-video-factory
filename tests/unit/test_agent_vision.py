"""
Unit tests for the agent's vision capability: the view_image tool (path,
project ref, shot lookup, sandbox) and the engine side (image extraction,
transcript injection, persistence conversion).
"""
import asyncio

import pytest
from PIL import Image

from web_ui.backend.services.agent import file_ops
from web_ui.backend.services.agent.registry import TOOLS, execute_tool


PID = "project_vision_test"


@pytest.fixture()
def png_file(tmp_path, monkeypatch):
    """A 600x400 test image inside a fake output root."""
    monkeypatch.setattr(file_ops.config, "ABS_OUTPUT_DIR", str(tmp_path))
    monkeypatch.setattr(file_ops, "_project_dir",
                        lambda pid: str(tmp_path / "projects" / pid))
    folder = tmp_path / "projects" / PID / "images"
    folder.mkdir(parents=True)
    path = folder / "still.png"
    Image.new("RGB", (600, 400), (30, 200, 90)).save(path)
    return str(path)


# ------------------------------------------------------------------ tool

def test_view_image_by_path(png_file):
    result = TOOLS["view_image"].handler({"path": png_file})
    assert result["width"] == 600 and result["height"] == 400
    assert result["sent_width"] == 600  # small enough, no downscale
    data_url = result["image"]["data_url"]
    assert data_url.startswith("data:image/png;base64,")
    assert len(data_url) < 1_000_000


def test_view_image_downscales_to_max_pixels(png_file, monkeypatch):
    monkeypatch.setattr(file_ops.config, "AGENT_VISION_MAX_PIXELS", 300)
    result = TOOLS["view_image"].handler({"path": png_file})
    assert (result["sent_width"], result["sent_height"]) == (300, 200)
    assert (result["width"], result["height"]) == (600, 400)


def test_view_image_project_relative(png_file, tmp_path):
    result = TOOLS["view_image"].handler(
        {"path": "images/still.png", "project_id": PID})
    assert result["image"]["mime"] == "image/png"


def test_view_image_asset_ref(png_file):
    result = TOOLS["view_image"].handler(
        {"asset_ref": f"p/{PID}/images/still.png"})
    assert result["path"].endswith("still.png")


def test_view_image_rejects_non_image(png_file):
    readme = file_ops.config.ABS_OUTPUT_DIR  # exists, not an image path shape
    with pytest.raises(ValueError):
        TOOLS["view_image"].handler({"path": "does_not_exist.txt", "project_id": PID})


def test_view_image_rejects_multiple_selectors(png_file):
    with pytest.raises(ValueError):
        TOOLS["view_image"].handler({"path": png_file, "asset_ref": "p/x/images/y.png"})


def test_view_image_rejects_bad_ref():
    with pytest.raises(ValueError):
        TOOLS["view_image"].handler({"asset_ref": "i/abc12345"})


def test_view_image_outside_roots_rejected(tmp_path):
    outside = tmp_path / "outside.png"
    Image.new("RGB", (10, 10)).save(outside)
    with pytest.raises(PermissionError):
        TOOLS["view_image"].handler({"path": str(outside)})


def test_view_image_requires_shot_project():
    with pytest.raises(ValueError):
        TOOLS["view_image"].handler({"shot_index": 1})


# ---------------------------------------------------------- execute_tool gate

def test_execute_tool_strips_image_by_default(png_file):
    result = asyncio.run(execute_tool(
        "view_image", {"path": png_file}))
    assert result["ok"] is True
    assert "image" not in result["result"]
    assert result["result"]["image_omitted"] is True


def test_execute_tool_keeps_image_for_engine(png_file):
    result = asyncio.run(execute_tool(
        "view_image", {"path": png_file}, include_images=True))
    assert result["result"]["image"]["data_url"].startswith("data:image/png;base64,")


# ------------------------------------------------------------------- engine

def _engine():
    from web_ui.backend.services.agent.engine import AgentEngine
    return AgentEngine()


def test_collect_images_caps_and_orders():
    engine = _engine()
    turn = [
        {"role": "user", "content": "hi"},
        {"role": "image", "path": "a.png", "data_url": "data:image/png;base64,AAA"},
        {"role": "assistant", "content": "checking"},
        {"role": "image", "path": "b.png", "data_url": "data:image/png;base64,BBB"},
        {"role": "image", "path": "c.png", "data_url": "data:image/png;base64,CCC"},
    ]
    urls = engine._collect_images(turn)
    assert urls == ["data:image/png;base64,AAA", "data:image/png;base64,BBB",
                    "data:image/png;base64,CCC"]


def test_collect_images_cap(monkeypatch):
    import web_ui.backend.services.agent.engine as engine_mod
    monkeypatch.setattr(engine_mod.config, "AGENT_VISION_MAX_IMAGES", 2)
    turn = [{"role": "image", "path": f"{i}.png", "data_url": f"du{i}"}
            for i in range(5)]
    urls = _engine()._collect_images(turn)
    assert urls == ["du3", "du4"]


def test_render_prompt_shows_image_placeholder():
    engine = _engine()
    prompt = engine._render_prompt("SYS", [
        {"role": "user", "content": "check shot 1"},
        {"role": "image", "path": "images/still.png", "data_url": "data:image/png;base64,XYZ"},
    ])
    assert "data:image/png" not in prompt  # bytes never leak into the text
    assert "[IMAGE ATTACHED: images/still.png" in prompt


def test_persistable_replaces_image_bytes():
    engine = _engine()
    msgs = [
        {"role": "user", "content": "look"},
        {"role": "image", "path": "images/still.png", "data_url": "data:image/png;base64,HUGE"},
        {"role": "assistant", "content": "done"},
    ]
    stored = engine._persistable(msgs)
    assert stored[1] == {"role": "system", "content": "[viewed image: images/still.png]"}
    assert all("data_url" not in m for m in stored)
    # original transcript is untouched (the model still needs the bytes)
    assert msgs[1]["data_url"].startswith("data:image/png")


def test_provider_vision_flags():
    import core.llm_engine as le
    assert le.GeminiProvider.supports_vision is True
    assert le.OpenAIProvider.supports_vision is True
    assert le.AnthropicProvider.supports_vision is True
    assert le.ZAIProvider.supports_vision is True
    assert le.DeepSeekProvider.supports_vision is True


def test_deepseek_content_shape():
    from core.llm_engine import DeepSeekProvider
    provider = DeepSeekProvider(api_key="k", model="m")
    assert provider.supports_vision is True
    content = provider._openai_content("hi", ["data:image/png;base64,AA"])
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_openai_content_shape():
    provider = le_openai()
    assert provider._openai_content("hi", None) == "hi"
    content = provider._openai_content("hi", ["data:image/png;base64,AA"])
    assert content[0] == {"type": "text", "text": "hi"}
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_anthropic_request_body_with_image():
    from core.llm_engine import AnthropicProvider
    provider = AnthropicProvider(api_key="k", model="m")
    body = provider._request_body("hi", ["data:image/jpeg;base64,BB"])
    content = body["messages"][0]["content"]
    assert content[0]["type"] == "image"
    assert content[0]["source"]["media_type"] == "image/jpeg"
    assert content[0]["source"]["data"] == "BB"
    assert content[1] == {"type": "text", "text": "hi"}
    # no images -> plain string content
    assert provider._request_body("hi")["messages"][0]["content"] == "hi"


def le_openai():
    from core.llm_engine import OpenAIProvider
    return OpenAIProvider(api_key="k", model="m")
