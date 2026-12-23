"""Offline unit tests for core/voice_references.py — the Narrator character,
Drama3 voice test/encode generation (mocked ComfyUI plumbing), and the voice
reference metadata written back to story.json."""
import json
import os
from unittest.mock import MagicMock

import pytest

import config
from core.voice_references import (
    ensure_narrator_character,
    find_voice_only_character,
    sanitize_voice_name,
    generate_character_voice,
    encode_voice_reference,
    _find_saved_voice_file,
    _next_voice_version,
)


# ---------------------------------------------------------------- narrator

def test_ensure_narrator_character_appends_once():
    story = {"characters": [{"name": "Dawa", "voice_type": "old man"}]}
    assert ensure_narrator_character(story) is True
    assert story["characters"][-1]["name"] == "Narrator"
    assert story["characters"][-1]["voice_only"] is True

    # Idempotent: a second call is a no-op
    assert ensure_narrator_character(story) is False
    assert len(story["characters"]) == 2


def test_ensure_narrator_character_without_characters_list():
    story = {}
    assert ensure_narrator_character(story) is True
    assert story["characters"][0]["voice_only"] is True


def test_find_voice_only_character():
    story = {"characters": [{"name": "A"}, {"name": "Narrator", "voice_only": True}]}
    assert find_voice_only_character(story)["name"] == "Narrator"
    assert find_voice_only_character({"characters": [{"name": "A"}]}) is None


def test_sanitize_voice_name():
    assert sanitize_voice_name("Dawa Farosh") == "char_dawa_farosh"
    assert sanitize_voice_name("Dawa  Farosh!!") == "char_dawa_farosh"
    assert sanitize_voice_name("") == "char_unnamed"


def test_next_voice_version(tmp_path):
    d = tmp_path / "voices"
    d.mkdir()
    assert _next_voice_version(str(d), 0) == 1
    (d / "voice_000_001.mp3").write_bytes(b"x")
    (d / "voice_000_002.wav").write_bytes(b"x")
    (d / "voice_001_001.mp3").write_bytes(b"x")
    assert _next_voice_version(str(d), 0) == 3
    assert _next_voice_version(str(d), 1) == 2


# ---------------------------------------------------------------- history scan

def test_find_saved_voice_file_scans_history(monkeypatch):
    from core import voice_references as vr

    fake_session = MagicMock()
    fake_session.get.return_value = MagicMock(status_code=200, payload={
        "p1": {"outputs": {"8": {"voice_saved": "char_dawa_00007_.safetensors"}}},
    })
    # _Resp-like: .json() returns the payload
    fake_session.get.return_value.json = lambda: {
        "p1": {"outputs": {"8": {"voice_saved": "char_dawa_00007_.safetensors"}}},
    }
    fake_server = MagicMock()
    fake_server.url = "http://x"
    monkeypatch.setattr("core.comfy_client.http_session", fake_session)
    monkeypatch.setattr("core.comfy_client.current_server", lambda: fake_server)

    assert _find_saved_voice_file("p1", "char_dawa") == "char_dawa_00007_.safetensors"


def test_find_saved_voice_file_falls_back_to_first_save(monkeypatch):
    from core import voice_references as vr

    fake_session = MagicMock()
    fake_session.get.return_value = MagicMock(status_code=404)
    fake_session.get.return_value.json = lambda: {}
    fake_server = MagicMock()
    fake_server.url = "http://x"
    monkeypatch.setattr("core.comfy_client.http_session", fake_session)
    monkeypatch.setattr("core.comfy_client.current_server", lambda: fake_server)

    assert _find_saved_voice_file("p1", "char_dawa") == "char_dawa_00001_.safetensors"


# ---------------------------------------------------------------- voice generation

def _write_project(tmp_path, pid, character):
    project_dir = tmp_path / pid
    (project_dir / "voices").mkdir(parents=True)
    (project_dir / "story.json").write_text(json.dumps({
        "title": "Test",
        "characters": [character],
        "scenes": [],
    }), encoding="utf-8")
    return str(project_dir)


def test_generate_character_voice_writes_clip_and_drama3_voice(tmp_path, monkeypatch):
    pid = "proj_voice"
    _write_project(tmp_path, pid, {
        "name": "Dawa Farosh",
        "voice_type": "Old herbalist, thin cracked voice",
    })

    captured = {}

    def fake_submit(workflow):
        captured["text"] = workflow["4"]["inputs"]["text"]
        captured["transcript"] = workflow["7"]["inputs"]["transcript"]
        captured["voice_name"] = workflow["8"]["inputs"]["name"]
        return {"prompt_id": "p1"}

    monkeypatch.setattr("core.comfy_client.submit", fake_submit)
    monkeypatch.setattr("core.comfy_client.wait_for_prompt_completion",
                        lambda pid_, timeout=600: {"success": True, "outputs": [
                            {"type": "audio", "filename": "clip.mp3", "subfolder": "audio"}]})
    monkeypatch.setattr("core.comfy_client.get_output_file_path",
                        lambda filename, subfolder=None, file_type="audio":
                            str(tmp_path / "rendered.mp3"))
    (tmp_path / "rendered.mp3").write_bytes(b"mp3")
    monkeypatch.setattr("core.voice_references._find_saved_voice_file",
                        lambda prompt_id, prefix: f"{prefix}_00001_.safetensors")
    # Point ProjectManager at the tmp projects dir
    monkeypatch.setattr(config, "ABS_PROJECTS_DIR", str(tmp_path))

    result = generate_character_voice(pid, 0, seed=1234)

    assert result["status"] == "success"
    assert result["voice_ref_path"] == "voices/voice_000_001.mp3"
    assert result["drama3_voice"] == "char_dawa_farosh_00001_.safetensors"

    # The generate text carries the bracketed voice cue (no "Direction:"
    # scaffolding — Drama3 only understands [square bracket] cues)
    assert captured["text"].startswith("[Old herbalist, thin cracked voice] This is my voice.")
    assert captured["transcript"] == captured["text"].split("] ", 1)[1]
    assert "Old herbalist" not in captured["transcript"]
    assert captured["voice_name"] == "char_dawa_farosh"

    # Clip landed in the project and story.json carries both fields + seed
    assert (tmp_path / pid / "voices" / "voice_000_001.mp3").read_bytes() == b"mp3"
    story = json.load(open(tmp_path / pid / "story.json", encoding="utf-8"))
    char = story["characters"][0]
    assert char["voice_reference_path"] == "voices/voice_000_001.mp3"
    assert char["drama3_voice"] == "char_dawa_farosh_00001_.safetensors"
    assert char["voice_seed"] == 1234


def test_generate_character_voice_custom_sample_text(tmp_path, monkeypatch):
    pid = "proj_voice2"
    _write_project(tmp_path, pid, {"name": "N"})

    captured = {}

    def fake_submit(workflow):
        captured["text"] = workflow["4"]["inputs"]["text"]
        captured["transcript"] = workflow["7"]["inputs"]["transcript"]
        return {"prompt_id": "p1"}

    monkeypatch.setattr("core.comfy_client.submit", fake_submit)
    monkeypatch.setattr("core.comfy_client.wait_for_prompt_completion",
                        lambda pid_, timeout=600: {"success": False, "outputs": []})
    monkeypatch.setattr(config, "ABS_PROJECTS_DIR", str(tmp_path))

    result = generate_character_voice(pid, 0, sample_text="Line one. [whisper] Secret words.")
    assert result["status"] == "error"  # wait failed — but the injection happened
    # Bracket cues are stripped from the transcript only
    assert "Secret words." in captured["text"]
    assert "[whisper]" not in captured["transcript"]
    assert "Secret words." in captured["transcript"]


def test_generate_character_voice_bad_index(tmp_path, monkeypatch):
    pid = "proj_bad"
    _write_project(tmp_path, pid, {"name": "N"})
    monkeypatch.setattr(config, "ABS_PROJECTS_DIR", str(tmp_path))
    result = generate_character_voice(pid, 5)
    assert result["status"] == "error"
    assert "not found" in result["message"]


def test_encode_voice_reference_uploads_clip_and_saves_voice(tmp_path, monkeypatch):
    pid = "proj_enc"
    project_dir = _write_project(tmp_path, pid, {"name": "Tonga Driver"})
    clip = tmp_path / "uploaded.mp3"
    clip.write_bytes(b"mp3")

    captured = {}

    def fake_submit(workflow):
        captured["audio"] = workflow["4"]["inputs"]["audio"]
        captured["voice_name"] = workflow["8"]["inputs"]["name"]
        return {"prompt_id": "p2"}

    monkeypatch.setattr("core.comfy_client.submit", fake_submit)
    monkeypatch.setattr("core.comfy_client.wait_for_prompt_completion",
                        lambda pid_, timeout=600: {"success": True, "outputs": []})
    monkeypatch.setattr("core.comfy_client.prepare_comfyui_input_file",
                        lambda path, mime_hint="audio/mpeg": f"projects/{pid}/uploaded.mp3")
    monkeypatch.setattr(config, "ABS_PROJECTS_DIR", str(tmp_path))
    from core import voice_references as vr
    monkeypatch.setattr(vr, "_find_saved_voice_file",
                        lambda prompt_id, prefix: f"{prefix}_00002_.safetensors")

    result = encode_voice_reference(pid, 0, str(clip))

    assert result["status"] == "success"
    assert result["drama3_voice"] == "char_tonga_driver_00002_.safetensors"
    assert captured["audio"] == f"projects/{pid}/uploaded.mp3"
    assert captured["voice_name"] == "char_tonga_driver"

    story = json.load(open(os.path.join(project_dir, "story.json"), encoding="utf-8"))
    assert story["characters"][0]["drama3_voice"] == "char_tonga_driver_00002_.safetensors"


# ---------------------------------------------------------------- shipped workflows

def test_voice_reference_workflows_exist_and_are_valid_json():
    for kind, cfg in config.VOICE_REFERENCE_WORKFLOWS.items():
        assert os.path.exists(cfg["workflow_path"]), f"{kind} workflow missing"
        with open(cfg["workflow_path"], "r", encoding="utf-8") as f:
            workflow = json.load(f)
        assert isinstance(workflow, dict) and workflow


def test_dialogue_workflow_wires_five_voice_slots():
    cfg = config.VOICE_REFERENCE_WORKFLOWS["dialogue"]
    with open(cfg["workflow_path"], "r", encoding="utf-8") as f:
        workflow = json.load(f)
    for slot_str, node_id in cfg["voice_slot_node_ids"].items():
        assert workflow[node_id]["class_type"] == "Drama3LoadVoice"
        assert workflow["4"]["inputs"][f"voices.voice{slot_str}"] == [node_id, 0]


def test_tts_workflow_has_optional_narrator_voice_slot():
    cfg = config.TTS_WORKFLOWS["drama3_text_to_speech"]
    with open(cfg["workflow_path"], "r", encoding="utf-8") as f:
        workflow = json.load(f)
    assert "voices.voice0" in workflow["4"]["inputs"]
    assert workflow[cfg.get("voice_in_node_id", "10")]["class_type"] == "Drama3LoadVoice"


def test_r2v_workflows_carry_no_audio_ref_slots_yet():
    """Phase 5 gate: current H3 workflows have no [ref_audio_N] nodes; the
    voice attachment stays inert until the node update lands."""
    for key, cfg in config.VIDEO_WORKFLOWS.items():
        if not cfg.get("is_ref2video"):
            continue
        assert not cfg.get("reference_audio_node_ids"), (
            f"{key} unexpectedly carries audio ref slots — Phase 5 wiring landed? "
            "Update this guard and enable REF2VIDEO_VOICE_REFS.")


# ------------------------------------------------- narrator voice for narration

def test_narrator_voice_resolution():
    """Comfyui narration ALWAYS speaks with the Narrator's encoded Drama3
    voice — an explicit voice name can never override it (Drama3 has no voice
    input). Edge-tts/ElevenLabs fall back to the narrator's tts_voice only
    when the caller picked none."""
    from web_ui.backend.services.generation_service import GenerationService

    resolve = GenerationService._resolve_narrator_voice
    story = {"characters": [
        {"name": "A", "voice_type": "x"},
        {"name": "Narrator", "voice_only": True,
         "drama3_voice": "char_narrator_00001_.safetensors",
         "tts_voice": "en-GB-SoniaNeural"},
    ]}

    # comfyui: the slot wins even when the caller passed a voice name
    voice, slot = resolve(story, True, "en-US-AriaNeural")
    assert slot == "char_narrator_00001_.safetensors"
    assert voice == "en-US-AriaNeural"

    # comfyui, no explicit voice: same slot
    voice, slot = resolve(story, True, None)
    assert slot == "char_narrator_00001_.safetensors"
    assert voice is None

    # non-comfyui with an explicit voice: caller wins, no slot
    voice, slot = resolve(story, False, "premade/adam")
    assert slot is None and voice == "premade/adam"

    # non-comfyui without an explicit voice: narrator's tts_voice applies
    voice, slot = resolve(story, False, None)
    assert slot is None and voice == "en-GB-SoniaNeural"

    # no narrator: nothing changes
    voice, slot = resolve({"characters": [{"name": "A"}]}, True, "en-US-AriaNeural")
    assert slot is None and voice == "en-US-AriaNeural"
    voice, slot = resolve({}, False, None)
    assert slot is None and voice is None


def test_narrator_without_encoded_voice_leaves_slot_empty():
    from web_ui.backend.services.generation_service import GenerationService

    story = {"characters": [{"name": "Narrator", "voice_only": True, "tts_voice": "ur-PK-AsadNeural"}]}
    voice, slot = GenerationService._resolve_narrator_voice(story, True, "en-US-AriaNeural")
    assert slot is None  # no drama3_voice encoded yet — invented seed voice
    assert voice == "en-US-AriaNeural"


# ------------------------------------------------- narrator slot engages the voice

def test_narrator_voice_slot_tags_script_and_survives_voice_name(tmp_path, monkeypatch):
    """A wired narrator slot must actually ENGAGE: the narration script is
    tagged <|speaker:0|> (Drama3 only maps a voice slot to tagged lines), and
    the voice-name injection must not clobber the Drama3LoadVoice combo."""
    from core import narration_generator as ng

    submitted = {}

    def fake_submit(workflow):
        submitted["workflow"] = workflow
        return {"prompt_id": "p-slot"}

    monkeypatch.setattr(ng, "submit", fake_submit)
    monkeypatch.setattr(ng, "wait_for_prompt_completion",
                        lambda pid, timeout=300: {"success": True, "outputs": [
                            {"type": "audio", "filename": "out.mp3", "subfolder": "audio"}]})
    monkeypatch.setattr(ng, "get_output_file_path",
                        lambda filename, subfolder=None, file_type="audio": str(tmp_path / "out.mp3"))
    (tmp_path / "out.mp3").write_bytes(b"mp3")

    target = tmp_path / "narration" / "scene_001_001.wav"
    target.parent.mkdir(parents=True)

    result = ng._generate_with_comfyui(
        "In Wazirabad, a name is heavier than a heart.",
        str(target), "drama3_text_to_speech", "en-US-AriaNeural",
        seed=1, voice_slot="char_narrator_00001_.safetensors")

    assert result == str(target)
    workflow = submitted["workflow"]
    # The script is tagged so the wired slot speaks it
    assert workflow["4"]["inputs"]["text"].startswith("<|speaker:0|> In Wazirabad")
    # The narrator's encoded voice is in the slot — NOT the voice name
    assert workflow["10"]["inputs"]["voice"] == "char_narrator_00001_.safetensors"
    assert workflow["4"]["inputs"]["voices.voice0"] == ["10", 0]
    # Guidance is raised so the take adheres to the reference voice
    assert workflow["4"]["inputs"]["voice_guidance"] == 1.0


def test_narrator_voice_slot_pruned_when_no_encoded_voice(tmp_path, monkeypatch):
    """Without an encoded narrator voice the slot is pruned and the text stays
    untagged (seed-picked invented voice, as before)."""
    from core import narration_generator as ng

    submitted = {}

    def fake_submit(workflow):
        submitted["workflow"] = workflow
        return {"prompt_id": "p-prune"}

    monkeypatch.setattr(ng, "submit", fake_submit)
    monkeypatch.setattr(ng, "wait_for_prompt_completion",
                        lambda pid, timeout=300: {"success": True, "outputs": [
                            {"type": "audio", "filename": "out.mp3", "subfolder": "audio"}]})
    monkeypatch.setattr(ng, "get_output_file_path",
                        lambda filename, subfolder=None, file_type="audio": str(tmp_path / "out.mp3"))
    (tmp_path / "out.mp3").write_bytes(b"mp3")

    target = tmp_path / "narration" / "scene_001_002.wav"
    target.parent.mkdir(parents=True)

    result = ng._generate_with_comfyui(
        "Plain narration text.", str(target), "drama3_text_to_speech",
        "en-US-AriaNeural", seed=1, voice_slot=None)

    assert result == str(target)
    workflow = submitted["workflow"]
    assert "<|speaker:0|>" not in workflow["4"]["inputs"]["text"]
    assert "10" not in workflow
    assert "voices.voice0" not in workflow["4"]["inputs"]
    # No wired voice — the workflow's baked guidance stays untouched
    assert workflow["4"]["inputs"]["voice_guidance"] == 0
