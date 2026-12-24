"""
Unit tests for the agent's shot review: selection, frames, report, approved
fixes, the "ask first" guard and the queue order of a re-rendered still.
"""
import asyncio
import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from web_ui.backend.services.agent import shot_review as sr
from web_ui.backend.services.agent.registry import execute_tool

PID = "proj_review"
VIDEO_PROMPT = (
    "For the target video, use <Picture 1> as the first frame.\n"
    "integrated_multimodal_description: [Shot 1] Mara walks. <d>[English] We leave now.</d>\n"
    "overall_soundscape: wind\nnon_diegetic_music: none")


class FakeLLM:
    """Answers reviews and rewrites from queued replies; records every call."""
    supports_vision = True

    def __init__(self):
        self.reviews, self.rewrites, self.calls = [], [], []
        self.reject_images = False

    def ask(self, prompt, response_format=None, images=None):
        self.calls.append((prompt, images))
        if images and self.reject_images:
            raise RuntimeError("model has no vision")
        queue = self.rewrites if prompt.startswith("You repair") else self.reviews
        reply = queue.pop(0) if queue else {"summary": "fine", "issues": []}
        return reply if isinstance(reply, str) else json.dumps(reply)


def issue(cause="prompt", severity="major", category="action", problem="Mara stands still"):
    return {"severity": severity, "category": category, "cause": cause, "problem": problem,
            "evidence": "at 1.0s", "suggested_fix": "make her walk"}


def found(*issues):
    return {"summary": "a problem", "issues": list(issues)}


@pytest.fixture
def env(tmp_path, monkeypatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr("config.ABS_PROJECTS_DIR", str(projects))
    from core.project_manager import ProjectManager
    pm = ProjectManager()
    pm.create_project(idea="Test", project_id=PID)
    pm.update_meta_safely(PID, lambda m: m.update(video_generation_type="i2v", prompt_mode="video"))
    pm.save_story(PID, json.dumps({"title": "T", "characters": [{"name": "Mara"}], "scenes": [
        {"scene_id": "1", "location": "Pier",
         "dialogue": [{"speaker": "Mara", "line": "We leave now."}]}]}))
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"not a real clip")
    pm.save_shots(PID, [
        {"id": f"shot{n}", "image_prompt": "Mara on a pier", "motion_prompt": "walk",
         "video_prompt": VIDEO_PROMPT, "camera": "static", "scene_id": "1", "duration": 5,
         "characters": ["Mara"], "batch_number": n, "image_generated": True,
         "video_rendered": True, "video_path": str(clip)} for n in (1, 2, 3)])
    llm, queued = FakeLLM(), []
    monkeypatch.setattr(sr, "_agent_llm", lambda: ((lambda: llm), 1))
    monkeypatch.setattr(sr, "sample_frames", lambda path, n: [(0.0, "data:a"), (1.0, "data:b")])
    monkeypatch.setattr(sr, "_rendering_shots", lambda pid: set())

    def queue(pid, shot, plan, options):
        queued.append((shot, plan["need_image"], plan["new_seed"], options))
        return ["queue_1"]

    monkeypatch.setattr(sr, "_queue_render", queue)
    return SimpleNamespace(pm=pm, llm=llm, queued=queued,
                           shot=lambda n: pm.get_shots(PID)[n - 1])


def run(tool, **args):
    out = asyncio.run(execute_tool(tool, {"project_id": PID, **args},
                                   {"dangerous_tools_allowed": False, "enabled_tools": {}}))
    assert out["ok"], out
    return out["result"]


def rewritten(old="Mara walks.", new="Mara strides along the pier."):
    return {"video_prompt": VIDEO_PROMPT.replace(old, new), "changes": "she walks now"}


# ---------------------------------------------------------------- selection

@pytest.mark.parametrize("refs,expected", [
    (None, [0, 1, 2, 3]), ("all", [0, 1, 2, 3]), (["3", 1], [0, 2]), ("2-4", [1, 2, 3]),
    ("2 - 3, 1", [0, 1, 2]), (["cc"], [2]), (4, [3])])
def test_parse_shot_refs(refs, expected):
    assert sr.parse_shot_refs(refs, [{"id": i} for i in ("aa", "bb", "cc", "dd")]) == expected


@pytest.mark.parametrize("refs", [["9"], "0", "3-9", "zz"])
def test_parse_shot_refs_rejects_unknown(refs):
    with pytest.raises(ValueError, match="not found"):
        sr.parse_shot_refs(refs, [{"id": "aa"}] * 4)


# ------------------------------------------------------------------- review

def test_review_reports_and_changes_nothing(env):
    before = env.pm.get_shots(PID)
    env.llm.reviews = [{"summary": "fine", "issues": []}, found(issue()),
                       found(issue(severity="minor"))]
    result = run("review_shots")
    assert (result["good_shots"], result["needs_fix_shots"], result["minor_issue_shots"]) == ([1], [2], [3])
    assert "Mara stands still" in result["shots"][0]["issues"][0]
    assert "asking which shots to fix" in result["next_step"]
    assert env.pm.get_shots(PID) == before and env.queued == []
    folder = env.pm.get_project_dir(PID)
    text = open(f"{folder}/reviews/{result['report_id']}.md", encoding="utf-8").read()
    assert "## Shot 2" in text and "Mara stands still" in text
    # The later shots also got the previous clip's last frame
    assert [len(images) for _, images in env.llm.calls] == [2, 3, 3]


def test_review_only_chosen_shots(env):
    assert run("review_shots", shots=["2"])["reviewed"] == 1
    assert len(env.llm.calls) == 1


def test_review_without_vision_says_so(env):
    env.llm.reject_images = True
    result = run("review_shots", shots=["1"])
    assert result["video_not_seen_shots"] == [1]
    assert "You see nothing of this shot" in env.llm.calls[-1][0]


def test_unreadable_answer_is_a_failed_review_not_a_good_one(env):
    env.llm.reviews = ["sorry, no", {"summary": "x"}]
    result = run("review_shots", shots=["1-2"])
    assert result["failed_shots"] == [1, 2] and result["good_shots"] == []


def test_dialogue_no_shot_speaks_is_noted(env):
    env.pm.update_shots_safely(PID, lambda shots: [s.update(video_prompt="x") for s in shots])
    assert "We leave now." in run("review_shots")["notes"][0]


def test_report_fits_one_tool_result(env, monkeypatch):
    monkeypatch.setattr("config.AGENT_MAX_TOOL_RESULT_CHARS", 3000)
    env.llm.reviews = [found(*[issue(problem="long " * 200)] * 3) for _ in range(3)]
    assert len(json.dumps(run("review_shots"))) < 3000


# ---------------------------------------------------------------------- fix

def test_fix_rewrites_and_queues_only_shots_that_need_it(env):
    env.llm.reviews = [found(), found(issue()), found(issue(severity="minor"))]
    run("review_shots")
    env.llm.rewrites = [rewritten()]
    result = run("fix_reviewed_shots", resolution="720p")
    assert [(r["shot"], r["status"]) for r in result["shots"]] == [(2, "queued")]
    assert env.queued == [("shot2", False, False, {"resolution": "720p"})]
    assert "strides" in env.shot(2)["video_prompt"]
    assert env.shot(3)["video_prompt"] == VIDEO_PROMPT
    # The old prompt stays recoverable, and a second call does not render twice
    report = sr.load_report(PID)
    assert report["shots"][1]["fix"]["previous"]["video_prompt"] == VIDEO_PROMPT
    again = run("fix_reviewed_shots")
    assert again["shots"][0]["status"] == "skipped" and len(env.queued) == 1


def test_first_frame_problem_renders_the_still_too(env):
    env.llm.reviews = [found(issue(cause="first_frame"))]
    run("review_shots", shots=["1"])
    env.llm.rewrites = [{"image_prompt": "Mara mid-stride on a pier", "changes": "pose"}]
    run("fix_reviewed_shots", shots=["1"])
    assert env.queued == [("shot1", True, False, {})]
    assert env.shot(1)["image_prompt"] == "Mara mid-stride on a pier"


def test_render_glitch_keeps_the_prompt_and_changes_the_seed(env):
    env.llm.reviews = [found(issue(cause="render", category="artifact"))]
    run("review_shots", shots=["1"])
    calls = len(env.llm.calls)
    run("fix_reviewed_shots")
    assert env.queued == [("shot1", False, True, {})]
    assert len(env.llm.calls) == calls and env.shot(1)["video_prompt"] == VIDEO_PROMPT


def test_reference_problem_is_left_to_the_user(env):
    env.pm.update_meta_safely(PID, lambda m: m.update(video_generation_type="r2v"))
    env.llm.reviews = [found(issue(cause="reference"))]
    run("review_shots", shots=["1"])
    result = run("fix_reviewed_shots")
    assert "sheet" in result["shots"][0]["reason"] and env.queued == []


def test_shot_edited_after_the_review_is_not_touched(env):
    env.llm.reviews = [found(issue())]
    run("review_shots", shots=["1"])
    env.pm.update_shots_safely(PID, lambda s: s[0].update(video_prompt="my own edit"))
    result = run("fix_reviewed_shots")
    assert "changed since the review" in result["shots"][0]["reason"]
    assert env.shot(1)["video_prompt"] == "my own edit" and env.queued == []


def test_rewrite_that_loses_speech_is_retried_then_refused(env):
    env.llm.reviews = [found(issue())]
    run("review_shots", shots=["1"])
    env.llm.rewrites = [rewritten("We leave now.", "Goodbye.")] * 2
    result = run("fix_reviewed_shots")
    assert result["shots"][0]["status"] == "failed" and "speech" in result["shots"][0]["reason"]
    assert "speech blocks changed" in env.llm.calls[-1][0]
    assert env.shot(1)["video_prompt"] == VIDEO_PROMPT and env.queued == []


def test_prompts_only_then_render_later(env):
    env.llm.reviews = [found(issue())]
    run("review_shots", shots=["1"])
    env.llm.rewrites = [rewritten()]
    assert run("fix_reviewed_shots", regenerate=False)["shots"][0]["status"] == "prompts_updated"
    assert env.queued == []
    calls = len(env.llm.calls)
    assert run("fix_reviewed_shots")["shots"][0]["status"] == "queued"
    assert len(env.queued) == 1 and len(env.llm.calls) == calls


def test_shot_follows_its_id_when_shots_were_reordered(env):
    env.llm.reviews = [found(issue())]
    run("review_shots", shots=["1"])
    env.pm.update_shots_safely(PID, lambda s: s.reverse())
    env.llm.rewrites = [rewritten()]
    assert run("fix_reviewed_shots")["shots"][0]["shot"] == 3
    assert env.queued[0][0] == "shot1"


def test_continuing_shot_is_flagged(env):
    env.pm.update_shots_safely(PID, lambda s: s[1].update(continues_from_previous=True))
    env.llm.reviews = [found(issue(cause="render"))]
    run("review_shots", shots=["1"])
    assert run("fix_reviewed_shots")["continuing_shots_to_rerender"] == [2]


def test_report_id_cannot_leave_the_reviews_folder(env):
    with pytest.raises(ValueError, match="Invalid report id"):
        sr.load_report(PID, "../../secrets")


def test_queue_render_puts_the_still_before_the_video(monkeypatch):
    calls = []
    gen = SimpleNamespace(add_single_shot_to_queue=lambda pid, shot, kind, request: (
        calls.append((kind.value, request.force, request.seed)), [SimpleNamespace(item_id="q")])[1])
    monkeypatch.setattr("web_ui.backend.services.generation_service.get_generation_service", lambda: gen)
    assert sr._queue_render(PID, "a", {"need_image": True, "new_seed": False}, {}) == ["q", "q"]
    assert calls == [("image", True, None), ("video", True, None)]
    calls.clear()
    sr._queue_render(PID, "a", {"need_image": False, "new_seed": True}, {})
    assert isinstance(calls[0][2], int)


# --------------------------------------------------------------- guard, clip

def test_engine_refuses_to_fix_before_the_user_saw_the_report(monkeypatch, tmp_path):
    from web_ui.backend.services.agent.config_store import AgentConfigStore
    from web_ui.backend.services.agent.conversations import ConversationStore
    from web_ui.backend.services.agent.engine import AgentEngine
    engine = AgentEngine()
    engine.config_store = AgentConfigStore(path=str(tmp_path / "config.json"))
    engine.conversations = ConversationStore(directory=str(tmp_path / "conversations"))
    ran = []

    async def dispatch(tool, *args, **kwargs):
        ran.append(tool)
        return {"ok": True, "tool": tool, "result": {}}

    monkeypatch.setattr(engine, "_dispatch", dispatch)

    def ask(message, *replies):
        replies = list(replies)
        provider = SimpleNamespace(ask=lambda prompt: replies.pop(0))
        monkeypatch.setattr(engine, "build_provider", lambda: (provider, "fake", "m"))
        return asyncio.run(engine.run(conversation, message))

    conversation = engine.conversations.create()["id"]
    review = '```tool_call\n{"tool": "review_shots", "arguments": {}}\n```'
    fix = '```tool_call\n{"tool": "fix_reviewed_shots", "arguments": {}}\n```'
    first = ask("review all shots", review, fix, "Shot 2 is wrong. Should it be fixed?")
    assert ran == ["review_shots"] and first["steps"][1]["ok"] is False
    ask("yes", fix, "Queued.")
    assert ran == ["review_shots", "fix_reviewed_shots"]


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")
def test_sample_frames_from_a_real_clip(tmp_path):
    clip = tmp_path / "c.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=1280x720:d=2",
                    str(clip)], check=True, timeout=30)
    frames = sr.sample_frames(str(clip), 4)
    assert [round(t, 1) for t, _ in frames] == [0.0, 0.6, 1.2, 1.9]
    assert len({url for _, url in frames}) == 4
    import base64
    import io
    from PIL import Image
    picture = Image.open(io.BytesIO(base64.b64decode(frames[0][1].split(",")[1])))
    assert picture.size == (768, 432)
