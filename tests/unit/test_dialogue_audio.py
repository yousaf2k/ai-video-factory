"""Offline unit tests for core/dialogue_audio.py — the dialogue-audio drama
script builder, speaker slots, voice resolution, version discovery, Drama3
slot inject/prune, stitching, and scene generation (TTS + Drama3 paths)."""
import json
import os
from unittest.mock import MagicMock

import pytest

import config
from core.dialogue_audio import (
    build_drama_script,
    build_single_line_script,
    resolve_speaker_slots,
    resolve_line_voice,
    _find_scene,
    _next_dialogue_version,
    _resolve_speakers_mode,
    _stitch_audio,
    generate_scene_dialogue,
)
from core.voice_references import apply_drama3_voice_slots, apply_narration_voice_slot


CHARACTERS = [
    {"name": "Dawa Farosh", "voice_type": "Old herbalist, thin cracked voice, slow",
     "drama3_voice": "char_dawa_farosh_00001_.safetensors", "tts_voice": "ur-PK-AsadNeural"},
    {"name": "Tonga Driver", "voice_type": "Gruff middle-aged man, blunt",
     "tts_voice": None},
]

LINES = [
    {"speaker": "Dawa Farosh", "line": "Bhai sahib, Faisalabad ja rahe hain?", "delivery": "hopeful, half-whispered"},
    {"speaker": "Tonga Driver", "line": "Chal. Baith ja.", "delivery": ""},
    {"speaker": "Dawa Farosh", "line": "Shukriya bhai.", "delivery": "quiet"},
]


# ---------------------------------------------------------------- speaker slots

def test_speaker_slots_are_stable_and_first_appearance_ordered():
    slot_by_speaker, speakers = resolve_speaker_slots(LINES)
    assert slot_by_speaker == {"Dawa Farosh": 0, "Tonga Driver": 1}
    assert speakers == ["Dawa Farosh", "Tonga Driver"]


def test_speaker_slots_cap_at_16():
    lines = [{"speaker": f"Person {i}", "line": "hi", "delivery": ""} for i in range(20)]
    slot_by_speaker, speakers = resolve_speaker_slots(lines)
    assert len(slot_by_speaker) == 16
    assert len(speakers) == 20
    assert all(slot_by_speaker.get(f"Person {i}") is None for i in range(16, 20))


# ---------------------------------------------------------------- drama script

def test_drama_script_tags_lines_and_injects_voice_direction():
    script = build_drama_script(LINES, CHARACTERS)
    blocks = script.split("\n")
    # First line of the first speaker: voice_type + delivery in one bracket
    # cue (Drama3 syntax — no "Direction:"/"Line:" scaffolding)
    assert blocks[0].startswith("<|speaker:0|> [Old herbalist, thin cracked voice, slow, hopeful, half-whispered] ")
    assert blocks[0].endswith("Bhai sahib, Faisalabad ja rahe hain?")
    # Speaker 2's first line: voice_type cue
    assert blocks[1].startswith("<|speaker:1|> [Gruff middle-aged man, blunt] Chal. Baith ja.")
    # A speaker's later line: bracketed delivery cue only
    assert blocks[2].startswith("<|speaker:0|> [quiet] Shukriya bhai.")


def test_drama_script_no_scaffolding_words():
    script = build_drama_script(LINES, CHARACTERS)
    assert "Direction:" not in script
    assert "Line:" not in script


def test_drama_script_speaker_without_direction_uses_delivery_cue():
    lines = [{"speaker": "Stranger", "line": "Who goes there?", "delivery": "low"}]
    script = build_drama_script(lines, CHARACTERS)
    assert script == "<|speaker:0|> [low] Who goes there?"


def test_single_line_script_keeps_the_same_slot_map():
    slot_by_speaker, _ = resolve_speaker_slots(LINES)
    script = build_single_line_script(LINES[1], slot_by_speaker, CHARACTERS)
    assert script.startswith("<|speaker:1|> [Gruff middle-aged man, blunt] ")
    assert script.endswith("Chal. Baith ja.")


# ---------------------------------------------------------------- voices

def test_resolve_line_voice_prefers_request_override_then_character_then_default():
    assert resolve_line_voice("Dawa Farosh", {"Dawa Farosh": "premade/adam"}, CHARACTERS) == "premade/adam"
    assert resolve_line_voice("Dawa Farosh", {}, CHARACTERS) == "ur-PK-AsadNeural"
    # Tonga Driver has no tts_voice — falls back to the project default
    assert resolve_line_voice("Tonga Driver", {}, CHARACTERS) == config.TTS_VOICE
    # Unknown speaker (tolerant matching fails) — project default
    assert resolve_line_voice("Nobody Known", {}, CHARACTERS) == config.TTS_VOICE


# ---------------------------------------------------------------- versioning

def test_next_dialogue_version_ignores_line_files(tmp_path):
    d = tmp_path / "dialogue"
    d.mkdir()
    (d / "scene_001_001.mp3").write_bytes(b"x")
    (d / "scene_001_line_01_001.mp3").write_bytes(b"x")
    (d / "scene_001_line_02_001.mp3").write_bytes(b"x")
    (d / "scene_002_001.mp3").write_bytes(b"x")
    assert _next_dialogue_version(str(d), "001") == 2
    assert _next_dialogue_version(str(d), "002") == 2
    assert _next_dialogue_version(str(d), "003") == 1


def test_find_scene_matches_text_labels():
    scenes = [{"scene_id": "1"}, {"scene_id": "A"}]
    assert _find_scene(scenes, 1) is scenes[0]
    assert _find_scene(scenes, "A") is scenes[1]
    assert _find_scene(scenes, "9") is None


# ---------------------------------------------------------------- speakers mode

def test_resolve_speakers_mode_auto_and_passthrough():
    assert _resolve_speakers_mode(None, 2) == "one take per speaker"
    assert _resolve_speakers_mode(None, 1) == "one take per line"
    assert _resolve_speakers_mode("together", 1) == "together"
    # Unknown modes fall back to auto resolution
    assert _resolve_speakers_mode("nonsense", 3) == "one take per speaker"


# ---------------------------------------------------------------- slot wiring

def _dialogue_workflow():
    with open(config.VOICE_REFERENCE_WORKFLOWS["dialogue"]["workflow_path"], "r", encoding="utf-8") as f:
        return json.load(f)


def test_apply_drama3_voice_slots_injects_and_prunes():
    wf_cfg = config.VOICE_REFERENCE_WORKFLOWS["dialogue"]
    workflow = _dialogue_workflow()

    result = apply_drama3_voice_slots(workflow, wf_cfg, {0: "char_a_00001_.safetensors"})
    assert result == {"injected": [0], "pruned": [1, 2, 3, 4]}
    assert workflow["10"]["inputs"]["voice"] == "char_a_00001_.safetensors"
    # Unused slots are pruned: node gone, generate input connection popped
    for pruned_node in ("11", "12", "13", "14"):
        assert pruned_node not in workflow
    gen_inputs = workflow["4"]["inputs"]
    assert gen_inputs.get("voices.voice0") == ["10", 0]
    for slot in range(1, 5):
        assert f"voices.voice{slot}" not in gen_inputs


def test_apply_drama3_voice_slots_without_voices_prunes_all():
    wf_cfg = config.VOICE_REFERENCE_WORKFLOWS["dialogue"]
    workflow = _dialogue_workflow()
    result = apply_drama3_voice_slots(workflow, wf_cfg, {})
    assert result == {"injected": [], "pruned": [0, 1, 2, 3, 4]}
    for slot_node in ("10", "11", "12", "13", "14"):
        assert slot_node not in workflow


def test_apply_narration_voice_slot_injects_or_prunes():
    with open(config.TTS_WORKFLOWS["drama3_text_to_speech"]["workflow_path"], "r", encoding="utf-8") as f:
        voiced = json.load(f)

    result = apply_narration_voice_slot(voiced, "char_narrator_00001_.safetensors")
    assert result["injected"] == [0]
    assert voiced["10"]["inputs"]["voice"] == "char_narrator_00001_.safetensors"
    assert voiced["4"]["inputs"]["voices.voice0"] == ["10", 0]

    result = apply_narration_voice_slot(voiced, None)
    assert result["pruned"] == [0]
    assert "10" not in voiced
    assert "voices.voice0" not in voiced["4"]["inputs"]


def test_apply_narration_voice_slot_leaves_plain_workflows_untouched():
    workflow = {"5": {"inputs": {"text": "hi"}, "class_type": "SomethingElse"}}
    assert apply_narration_voice_slot(workflow, None) == {"injected": [], "pruned": []}
    assert "5" in workflow


# ---------------------------------------------------------------- stitching

def test_stitch_audio_builds_concat_list_with_gaps(tmp_path, monkeypatch):
    calls = []
    concat_entries = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        # Capture the concat list while it still exists (the temp dir is
        # cleaned up before _stitch_audio returns)
        if "-f" in cmd and "concat" in cmd:
            concat_entries.extend(
                open(cmd[cmd.index("-i") + 1], encoding="utf-8").read().splitlines())
            with open(cmd[-1], "wb") as f:
                f.write(b"stitched")
        return MagicMock(returncode=0)

    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/ffmpeg")
    # subprocess is imported inside _stitch_audio; patching the module's run
    # attribute globally reaches the local import
    import subprocess
    monkeypatch.setattr(subprocess, "run", fake_run)

    a = tmp_path / "a.mp3"; a.write_bytes(b"a")
    b = tmp_path / "b.mp3"; b.write_bytes(b"b")
    out = tmp_path / "dialogue" / "out.mp3"

    result = _stitch_audio([str(a), str(b)], 0.6, str(out))
    assert result == str(out)
    assert out.read_bytes() == b"stitched"

    silence_call, concat_call = calls[0], calls[1]
    assert any("anullsrc" in c for c in silence_call)
    assert "0.6" in silence_call

    # The concat list interleaves clips and the gap file
    assert len(concat_entries) == 3
    assert concat_entries[0].startswith("file '") and concat_entries[0].endswith("/a.mp3'")
    assert concat_entries[1].endswith("/gap.mp3'")
    assert concat_entries[2].endswith("/b.mp3'")


def test_stitch_audio_without_ffmpeg_fails_cleanly(tmp_path, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)
    a = tmp_path / "a.mp3"; a.write_bytes(b"a")
    out = tmp_path / "out.mp3"
    assert _stitch_audio([str(a)], 0.6, str(out)) is None


def test_stitch_audio_single_clip_with_no_gap_copies(tmp_path):
    a = tmp_path / "a.mp3"; a.write_bytes(b"raw")
    out = tmp_path / "out.mp3"
    assert _stitch_audio([str(a)], 0, str(out)) == str(out)
    assert out.read_bytes() == b"raw"


# ---------------------------------------------------------------- scene generation

def _write_story(tmp_path, pid, dialogue, extra=None):
    project_dir = tmp_path / pid
    (project_dir / "dialogue").mkdir(parents=True)
    story = {
        "title": "Test",
        "characters": json.loads(json.dumps(CHARACTERS)),
        "scenes": [{"scene_id": "1", "dialogue": dialogue}],
    }
    if extra:
        story.update(extra)
    (project_dir / "story.json").write_text(json.dumps(story), encoding="utf-8")
    return str(project_dir)


def test_generate_scene_dialogue_tts_path_versions_and_stitches(tmp_path, monkeypatch):
    pid = "proj_tts"
    _write_story(tmp_path, pid, LINES)
    monkeypatch.setattr(config, "ABS_PROJECTS_DIR", str(tmp_path))

    lines_generated = []
    monkeypatch.setattr("core.narration_generator.generate_narration_audio",
                        lambda text, path, **kw: lines_generated.append(text) or path)
    import core.dialogue_audio as da
    monkeypatch.setattr(da, "_stitch_audio",
                        lambda clips, gap, out: open(out, "wb").write(b"stitched") or out)

    result = generate_scene_dialogue(pid, "1", tts_method="local")

    assert result["status"] == "success"
    assert result["rel_path"] == "dialogue/scene_001_001.mp3"
    assert result["version"] == 1
    assert result["speakers"] == ["Dawa Farosh", "Tonga Driver"]
    # One clip per line, named with line numbers
    assert result["line_paths"] == [
        "dialogue/scene_001_line_01_001.mp3",
        "dialogue/scene_001_line_02_001.mp3",
        "dialogue/scene_001_line_03_001.mp3",
    ]
    assert len(lines_generated) == 3

    # Second run bumps the version (the combined name drives it)
    result2 = generate_scene_dialogue(pid, "1", tts_method="local")
    assert result2["version"] == 2
    assert result2["rel_path"] == "dialogue/scene_001_002.mp3"


def test_generate_scene_dialogue_scene_without_lines_errors(tmp_path, monkeypatch):
    pid = "proj_empty"
    _write_story(tmp_path, pid, [])
    monkeypatch.setattr(config, "ABS_PROJECTS_DIR", str(tmp_path))
    result = generate_scene_dialogue(pid, "1", tts_method="local")
    assert result["status"] == "error"
    assert "no dialogue" in result["message"]


def test_generate_scene_dialogue_drama3_wires_character_voices(tmp_path, monkeypatch):
    pid = "proj_d3"
    _write_story(tmp_path, pid, LINES)
    monkeypatch.setattr(config, "ABS_PROJECTS_DIR", str(tmp_path))

    captured = {}

    def fake_call(drama_text, output_path, workflow_config, voice_by_slot=None,
                  speakers_mode="one take per line", voice_guidance=1.0, seed=None, timeout=1200):
        captured.update({
            "text": drama_text,
            "voice_by_slot": voice_by_slot,
            "speakers_mode": speakers_mode,
            "seed": seed,
        })
        with open(output_path, "wb") as f:
            f.write(b"mp3")
        return output_path

    import core.dialogue_audio as da
    monkeypatch.setattr(da, "_generate_drama3_call", fake_call)

    result = generate_scene_dialogue(pid, "1", tts_method="comfyui", seed=77)

    assert result["status"] == "success"
    assert result["line_paths"] == []  # combined mode keeps no line clips
    # Dawa Farosh's encoded voice lands in slot 0; Tonga Driver (no voice) stays empty
    assert captured["voice_by_slot"] == {0: "char_dawa_farosh_00001_.safetensors"}
    assert captured["speakers_mode"] == "one take per speaker"
    assert captured["seed"] == 77
    assert "<|speaker:0|>" in captured["text"] and "<|speaker:1|>" in captured["text"]


def test_generate_scene_dialogue_drama3_per_line_mode(tmp_path, monkeypatch):
    pid = "proj_d3l"
    _write_story(tmp_path, pid, LINES)
    monkeypatch.setattr(config, "ABS_PROJECTS_DIR", str(tmp_path))

    seen = []

    def fake_call(drama_text, output_path, workflow_config, voice_by_slot=None,
                  speakers_mode="one take per line", voice_guidance=1.0, seed=None, timeout=1200):
        seen.append((drama_text, seed))
        with open(output_path, "wb") as f:
            f.write(b"mp3")
        return output_path

    import core.dialogue_audio as da
    monkeypatch.setattr(da, "_generate_drama3_call", fake_call)
    monkeypatch.setattr(da, "_stitch_audio",
                        lambda clips, gap, out: open(out, "wb").write(b"stitched") or out)

    result = generate_scene_dialogue(pid, "1", tts_method="comfyui", output_mode="per_line", seed=100)

    assert result["status"] == "success"
    assert len(result["line_paths"]) == 3
    assert len(seen) == 3
    # Per-line seeds increment so invented voices stay distinct per line
    assert seen[0][1] == 101 and seen[1][1] == 102 and seen[2][1] == 103
    # Each per-line call is a single-line script
    assert seen[0][0].count("\n") == 0


def test_generate_scene_dialogue_drama3_failure_is_reported(tmp_path, monkeypatch):
    pid = "proj_d3f"
    _write_story(tmp_path, pid, LINES)
    monkeypatch.setattr(config, "ABS_PROJECTS_DIR", str(tmp_path))

    import core.dialogue_audio as da
    monkeypatch.setattr(da, "_generate_drama3_call", lambda *a, **k: None)

    result = generate_scene_dialogue(pid, "1", tts_method="comfyui")
    assert result["status"] == "error"
    assert "Dialogue render failed" in result["message"]


def test_scene_dialogue_audio_service_updates_story(tmp_path, monkeypatch):
    """The generation_service orchestrator persists dialogue metadata on the scene."""
    import asyncio
    from web_ui.backend.services.generation_service import GenerationService

    pid = "proj_svc"
    _write_story(tmp_path, pid, LINES)
    # Keep the service's project root inside the test tmp dir
    monkeypatch.setattr(config, "ABS_PROJECTS_DIR", str(tmp_path))
    svc = GenerationService()

    import core.dialogue_audio as da
    monkeypatch.setattr("core.narration_generator.generate_narration_audio",
                        lambda text, path, **kw: path)
    monkeypatch.setattr(da, "_stitch_audio",
                        lambda clips, gap, out: open(out, "wb").write(b"stitched") or out)

    rel = asyncio.run(svc.regenerate_scene_dialogue(pid, "1", tts_method="local"))
    assert rel == "dialogue/scene_001_001.mp3"

    story = json.load(open(os.path.join(str(tmp_path), pid, "story.json"), encoding="utf-8"))
    scene = story["scenes"][0]
    assert scene["dialogue_path"] == "dialogue/scene_001_001.mp3"
    assert scene["dialogue_paths"] == ["dialogue/scene_001_001.mp3"]
    assert len(scene["dialogue_line_paths"]) == 3
