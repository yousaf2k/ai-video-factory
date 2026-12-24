"""Staging rules (positions, eyelines, screen direction) and clip continuity."""
import json
import os
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

import core.shot_planner as shot_planner
from core.director_loader import load_director_prompt
from core.shot_continuity import anchor_first_frame, extract_last_frame, previous_shot
from core.staging import (apply_staging_lock, normalize_continuity_flags, normalize_direction,
                          staging_problems, staging_sentence)

R2V_PROMPT = (
    "subject_definitions:\n<Subject 1>: Rin, a woman in a red coat, from <Picture 1>\n"
    "<Subject 2>: Kael, a man in grey, from <Picture 2>\n\n"
    "summary:\n[reference generation] <Subject 1> argues with <Subject 2>.\n\n"
    "retention_analysis:\n<Subject 1> (appears in [Shot 1]): fully_preserved - face\n\n"
    "detailed_description:\nThe target video is live-action.\n"
    "[Shot 1] A medium two-shot. <Subject 1> (S1) says: <d>[English] Stay.</d>\n\n"
    "overall_soundscape: Rain.\n\nnon_diegetic_music: N/A"
)


def subject(name, position, facing="", eyeline="", travel="none"):
    return {"name": name, "screen_position": position, "facing": facing,
            "eyeline": eyeline, "travel": travel}


def shot(*subjects, scene="1", prompt=R2V_PROMPT, **extra):
    staging = {"subjects": list(subjects), "background": extra.pop("background", "foggy pier"),
               "light": extra.pop("light", "cold dawn"), "light_change": extra.pop("light_change", ""),
               "light_from": extra.pop("light_from", "even"),
               "line_cross": extra.pop("line_cross", ""),
               "camera_angle": extra.pop("camera_angle", ""),
               "direct_address": extra.pop("direct_address", False)}
    return {"scene_id": scene, "characters": [s["name"] for s in subjects], "duration": 5,
            "image_prompt": "img", "motion_prompt": "mot", "video_prompt": prompt,
            "staging": staging, **extra}


def facing_pair(**kw):
    return shot(subject("Rin", "left", "screen-right", "Kael"),
                subject("Kael", "right", "screen-left", "Rin"), **kw)


def swapped_pair(**kw):
    return shot(subject("Kael", "left", "screen-right", "Rin"),
                subject("Rin", "right", "screen-left", "Kael"), **kw)


@pytest.mark.parametrize("text,expected", [
    ("away-from-camera", "away-from-camera"), ("seen from behind", "away-from-camera"),
    ("three-quarter screen-left", "screen-left"), ("Screen Right", "screen-right"),
    ("toward the lens", "toward-camera"), ("none", ""), (None, ""),
])
def test_normalize_direction(text, expected):
    assert normalize_direction(text) == expected


class TestProblems:
    def test_consistent_conversation_is_clean(self):
        assert staging_problems([facing_pair(), facing_pair()]) == {}

    def test_swapped_sides(self):
        assert "swapped sides" in staging_problems([facing_pair(), swapped_pair()])[1][0]

    def test_explained_swap_becomes_the_new_order(self):
        shots = [facing_pair(), swapped_pair(line_cross="Rin walks past Kael"), swapped_pair()]
        assert staging_problems(shots) == {}

    def test_new_scene_starts_fresh(self):
        assert staging_problems([facing_pair(), swapped_pair(scene="2")]) == {}

    def test_both_facing_camera_while_talking(self):
        s = shot(subject("Rin", "left", "toward-camera", "Kael"),
                 subject("Kael", "right", "toward-camera", "Rin"))
        assert "both face the camera" in staging_problems([s])[0][0]

    def test_eyes_on_lens_only_with_direct_address(self):
        gaze = subject("Rin", "center", "toward-camera", "camera")
        assert "looks into the camera" in staging_problems([shot(gaze)])[0][0]
        assert staging_problems([shot(gaze, direct_address=True)]) == {}

    def test_reversed_travel(self):
        away = shot(subject("Rin", "center", "away-from-camera", "the gate", "away-from-camera"))
        back = shot(subject("Rin", "center", "toward-camera", "the road", "toward-camera"))
        assert "was moving away-from-camera" in staging_problems([away, back])[1][0]

    def test_facing_away_from_the_person_looked_at(self):
        s = shot(subject("Rin", "left", "screen-left", "Kael"),
                 subject("Kael", "right", "screen-left", "Rin"))
        assert "away from them" in staging_problems([s])[0][0]

    def over_shoulder(self, near, far, background):
        return shot(subject(near, "left" if near == "Rin" else "right", "away-from-camera", far),
                    subject(far, "right" if near == "Rin" else "left",
                            "screen-left" if near == "Rin" else "screen-right", near),
                    background=background)

    def test_reverse_angle_needs_its_own_background(self):
        onto_kael = self.over_shoulder("Rin", "Kael", "the pier and a ferry in the fog")
        same = self.over_shoulder("Kael", "Rin", "a ferry in fog behind the pier")
        other = self.over_shoulder("Kael", "Rin", "village houses and dark trees")
        assert "reverse angle" in staging_problems([onto_kael, same])[1][0]
        assert staging_problems([onto_kael, other, onto_kael]) == {}

    def test_reverse_angle_named_only_by_the_camera(self):
        shots = [facing_pair(camera_angle="medium over-the-shoulder from behind Kael, onto Rin"),
                 facing_pair(camera_angle="over Rin's shoulder, onto Kael")]
        assert "reverse angle" in staging_problems(shots)[1][0]
        shots[1]["staging"]["background"] = "open water and a ferry"
        assert staging_problems(shots) == {}

    def test_turning_round_during_the_shot(self):
        def leaving(**kw):
            return shot(subject("Rin", "left", "screen-right", "Kael"),
                        subject("Kael", "right", "screen-left", "Rin", "screen-right"), **kw)
        assert "line_cross" in staging_problems([leaving()])[0][0]
        turned = leaving(line_cross="Kael turns round and leaves")
        assert staging_problems([turned]) == {}
        assert "facing screen left" in staging_sentence(turned)
        assert "then turning and moving toward screen right" in staging_sentence(turned)

    def test_light_holds_for_the_scene(self):
        shots = [facing_pair(), facing_pair(light="warm noon")]
        assert "light differs" in staging_problems(shots)[1][0]
        assert staging_problems([facing_pair(), facing_pair(light="warm noon", light_change="fog lifts"),
                                 facing_pair(light="warm noon")]) == {}
        assert staging_problems([facing_pair(), facing_pair(light="warm noon", scene="2")]) == {}

    def test_background_and_light_are_required(self):
        found = staging_problems([facing_pair(background="", light="")])[0]
        assert len(found) == 2 and all("missing" in f for f in found)

    def test_light_direction_turns_with_the_camera(self):
        onto_rin = facing_pair(camera_angle="over Kael's shoulder", background="village houses",
                               light_from="behind-people")
        def reverse(light_from, **kw):
            return facing_pair(camera_angle="over Rin's shoulder", background="open water and a ferry",
                               light_from=light_from, **kw)
        assert "source does not move" in staging_problems([onto_rin, reverse("behind-people")])[1][0]
        assert staging_problems([onto_rin, reverse("behind-camera")]) == {}
        assert staging_problems([onto_rin, reverse("screen-left")]) == {}
        assert "light_from" in staging_problems([facing_pair(light_from="")])[0][0]

    def test_sun_only_where_it_is_seen(self):
        sunny = R2V_PROMPT.replace("medium", "low sun, medium")
        assert sunny != R2V_PROMPT
        assert "every shot" in staging_problems([facing_pair(light="low sun hidden in fog")])[0][0]
        assert "not in view" in staging_problems([facing_pair(prompt=sunny, light_from="behind-camera")])[0][0]
        assert staging_problems([facing_pair(prompt=sunny, light_from="behind-people")]) == {}
        spoken = R2V_PROMPT.replace("Stay.", "The sun is up.")
        assert spoken != R2V_PROMPT
        assert staging_problems([facing_pair(prompt=spoken, light_from="behind-camera")]) == {}
        named = shot(subject("Sun Wukong", "center", "screen-left", "the gate"),
                     prompt="Sun Wukong waits.", light_from="behind-camera")
        assert staging_problems([named]) == {}

    @pytest.mark.parametrize("text,moving", [
        ("Cold fog drifting low along the planks", True), ("fog drifts between them", True),
        ("rolling grey mist", True), ("wisps of fog", True), ("mist slowly rises", True),
        ("still, even haze; the far houses are pale", False), ("a fog bank over the water", False),
        ("his figure drifts into fog", False), ("breath fogging in the cold", False),
        ("fog and rolling waves", False),
    ])
    def test_fog_stays_still(self, text, moving):
        s = facing_pair()
        s["image_prompt"] = text
        found = staging_problems([s])
        assert ("steam" in found[0][0]) if moving else found == {}
        s["staging"]["light_change"] = "fog rolls in"
        assert staging_problems([s]) == {}
        empty = {"scene_id": "1", "characters": [], "image_prompt": text}
        assert bool(staging_problems([empty])) is moving

    def test_missing_staging(self):
        assert 0 in staging_problems([{"scene_id": "1", "characters": ["Rin"]}])
        assert staging_problems([{"scene_id": "1", "characters": []}]) == {}


class TestLock:
    def test_written_once_after_the_described_shot(self):
        s = facing_pair()
        assert apply_staging_lock([s]) == 1
        body = s["video_prompt"].split("detailed_description:")[1]
        assert ("[Shot 1] Opening staging: <Subject 1> is on the left of the frame, facing screen "
                "right, eyes on <Subject 2>;") in body
        assert ("Nobody looks into the camera. In the background: foggy pier. "
                "Light: cold dawn, even from all sides.") in body
        assert "(appears in [Shot 1]): fully_preserved" in s["video_prompt"]
        assert apply_staging_lock([s]) == 0

    def test_travel_away(self):
        s = shot(subject("Rin", "center", "away-from-camera", "the gate", "away-from-camera"))
        apply_staging_lock([s])
        assert "seen from behind" in s["video_prompt"] and "moving away from the camera" in s["video_prompt"]

    def test_turn_during_the_shot(self):
        s = shot(subject("Rin", "left", "screen-right", "Kael"),
                 subject("Kael", "right", "screen-left", "Rin, then the ferry", "away-from-camera"))
        apply_staging_lock([s])
        assert ("facing screen left, eyes on <Subject 1>, then turning and moving away from the camera"
                in s["video_prompt"])

    def test_unknown_name_and_long_prompt_are_left_alone(self):
        unnamed = shot(subject("Zed", "left", "screen-right"))
        long = facing_pair(prompt=R2V_PROMPT + "x" * (7000 - len(R2V_PROMPT)))
        assert apply_staging_lock([unnamed, long]) == 0


class TestRepair:
    def run(self, monkeypatch, fix):
        prompts = []

        def ask(prompt, **_):
            prompts.append(prompt)
            return json.dumps([fix])
        monkeypatch.setattr(shot_planner, "get_provider", lambda: SimpleNamespace(ask=ask))
        shots = [facing_pair(), swapped_pair()]
        shot_planner.finish_shot_staging(shots, prompt_kind="r2v")
        return shots, prompts

    def test_good_fix_is_kept(self, monkeypatch):
        good = facing_pair()
        shots, prompts = self.run(monkeypatch, {
            "position": 1, "staging": good["staging"], "video_prompt": R2V_PROMPT.replace("medium", "close")})
        assert len(prompts) == 1 and "swapped sides" in prompts[0] and "Staging Rules" in prompts[0]
        assert staging_problems(shots) == {}
        assert "close two-shot" in shots[1]["video_prompt"]

    @pytest.mark.parametrize("prompt", [
        R2V_PROMPT.replace("Stay.", "Go."),                 # changed a scripted line
        R2V_PROMPT.replace("retention_analysis:", "x:"),    # broke the format
    ])
    def test_damaging_fix_is_rejected(self, monkeypatch, prompt):
        shots, _ = self.run(monkeypatch, {
            "position": 1, "staging": facing_pair()["staging"], "video_prompt": prompt})
        assert "Stay." in shots[1]["video_prompt"] and "retention_analysis:" in shots[1]["video_prompt"]
        assert shots[1]["staging"]["subjects"][0]["name"] == "Kael"


@pytest.mark.parametrize("base", ["base_shots_standard", "base_shots_r2v",
                                  "base_shots_r2v_singularity", "base_shots_t2v"])
def test_every_base_carries_the_staging_rules_once(base):
    prompt = load_director_prompt("shots", "IDEA", f"base/{base}")
    assert prompt.count("# Staging Rules") == 1
    assert "DO NOT repeat the same camera type" not in prompt


class TestContinuity:
    def test_flags(self):
        shots = [{"scene_id": "1", "continues_from_previous": True},
                 {"scene_id": "1", "continues_from_previous": "true"},
                 {"scene_id": "1", "continues_from_previous": "false"},
                 {"scene_id": "2", "continues_from_previous": True}]
        normalize_continuity_flags(shots)
        assert [s["continues_from_previous"] for s in shots] == [False, True, False, False]

    def test_previous_shot(self):
        a = {"id": "a", "scene_id": "1"}
        b = {"id": "b", "scene_id": "1", "continues_from_previous": True}
        c = {"id": "c", "scene_id": "2", "continues_from_previous": True}
        assert previous_shot(b, [a, b, c]) is a
        assert previous_shot(c, [a, b, c]) is None
        assert previous_shot(a, [a, b, c]) is None

    def test_anchor_first_frame(self):
        out = anchor_first_frame(R2V_PROMPT, 3)
        assert "[reference generation + keyframe completion]" in out
        definitions = out.split("summary:")[0]
        assert "<Picture 3> is the first frame of [Shot 1]" in definitions
        assert "<Picture 3> ([Shot 1] first frame): fully_preserved" in out
        assert "[Shot 1] The shot starts on <Picture 3>" in out.split("detailed_description:")[1]
        assert shot_planner.validate_video_prompt(out, 5, prompt_kind="r2v") == []

    @pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
    def test_last_frame_is_the_last_one(self, tmp_path):
        from PIL import Image
        video = str(tmp_path / "clip.mp4")
        # red for 1.5 s, then blue for the final half second
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=red:s=64x64:d=1.5",
                        "-f", "lavfi", "-i", "color=blue:s=64x64:d=0.5",
                        "-filter_complex", "[0][1]concat=n=2", video], check=True, timeout=30)
        frame = extract_last_frame(video, str(tmp_path / "out" / "f.png"))
        r, _, b = Image.open(frame).convert("RGB").getpixel((32, 32))
        assert b > 200 and r < 60

    def test_missing_video(self, tmp_path):
        assert extract_last_frame(str(tmp_path / "no.mp4"), str(tmp_path / "f.png")) is None

    def test_save_shots_keeps_staging_and_flag(self, tmp_path):
        from core.project_manager import ProjectManager
        pm = ProjectManager(str(tmp_path))
        os.makedirs(tmp_path / "p1", exist_ok=True)
        pm.save_shots("p1", [facing_pair(id="a"), facing_pair(id="b", continues_from_previous=True)])
        saved = json.load(open(tmp_path / "p1" / "shots.json", encoding="utf-8"))
        assert [s["continues_from_previous"] for s in saved] == [False, True]
        assert saved[0]["staging"]["subjects"][0]["name"] == "Rin"

    @pytest.mark.parametrize("vgt,pending,image,expected", [
        ("r2v", True, False, True), ("r2v", False, False, False),
        ("i2v", True, True, True), ("i2v", True, False, False), ("t2v", True, True, False)])
    def test_queue_waits_for_the_previous_clip(self, monkeypatch, vgt, pending, image, expected):
        from web_ui.backend.services.generation_service import GenerationService
        service = GenerationService.__new__(GenerationService)
        monkeypatch.setattr(service, "_get_project_video_generation_type", lambda _: vgt, raising=False)
        a = {"id": "a", "index": 1, "scene_id": "1", "image_generated": image}
        b = {"id": "b", "index": 2, "scene_id": "1", "continues_from_previous": True}
        item = SimpleNamespace(project_id="p", shot_index=2)
        assert service._waits_for_previous_clip(
            item, b, [a, b], {("p", 1)} if pending else set()) is expected


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
@pytest.mark.parametrize("vgt,continues", [("i2v", True), ("i2v", False), ("r2v", True), ("r2v", False)])
def test_render_path_hands_the_frame_to_the_workflow(monkeypatch, tmp_path, vgt, continues):
    """_generate_single_video up to the ComfyUI submission, with a real clip."""
    import asyncio
    import config
    import core.prompt_compiler as prompt_compiler
    import web_ui.backend.services.asset_service as asset_service
    from web_ui.backend.services.generation_service import GenerationService

    video = tmp_path / "prev.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=red:s=64x64:d=1",
                    str(video)], check=True, timeout=30)
    first = {"id": "a", "index": 1, "scene_id": "1", "video_path": str(video), "image_generated": True}
    second = facing_pair(id="b", index=2, continues_from_previous=continues, image_path="own.png")

    service = GenerationService.__new__(GenerationService)
    service.project_manager = SimpleNamespace(
        get_videos_dir=lambda _: str(tmp_path / "videos"), get_images_dir=lambda _: str(tmp_path / "images"),
        load_project=lambda _: {"video_generation_type": vgt, "prompt_mode": "video"},
        get_story=lambda _: {}, get_shots=lambda _: [first, second])
    monkeypatch.setattr(service, "_get_project_r2v_mode", lambda _: "standard", raising=False)
    monkeypatch.setattr(asset_service, "get_asset_service",
                        lambda: SimpleNamespace(collect_shot_image_refs=lambda _: ["rin.png", "kael.png"]))
    monkeypatch.setattr(config, "SHOT_CONTINUITY", True)
    sent = {}

    class Captured(Exception):
        pass

    def capture(template, shot, **kwargs):
        sent.update(shot=shot, refs=kwargs.get("reference_images"))
        raise Captured
    monkeypatch.setattr(prompt_compiler, "load_workflow", lambda *a, **k: {})
    monkeypatch.setattr(prompt_compiler, "compile_workflow", capture)
    with pytest.raises(Captured):
        asyncio.run(service._generate_single_video("p", second, video_mode="comfyui"))

    if vgt == "i2v":
        used = sent["shot"]["image_path"]
        assert os.path.isfile(used) if continues else used == "own.png"
    else:
        assert len(sent["refs"]) == (3 if continues else 2)
        assert ("<Picture 3> is the first frame" in sent["shot"]["motion_prompt"]) is continues
    assert second["image_path"] == "own.png"    # the stored shot keeps its own image
