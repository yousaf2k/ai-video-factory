"""
Shot review for the AI Agent Assistant: look at rendered shots, report what is
wrong with them, and (once the user agrees) fix the prompts and re-render.

`review_shots` makes one LLM call per shot, with frames sampled from the clip,
the last frame of the clip before it and the character sheets. The result is
saved as `reviews/<report_id>.json` (+ `.md`) in the project folder.

`fix_shots` works from such a report. Each issue names its cause, and the cause
decides the action:

    prompt       rewrite the video prompt, render the video again
    first_frame  rewrite the image prompt, render the image, then the video
    render       the prompt is right, the render is not: same prompt, new seed
    reference    a character/background/prop sheet is wrong: left to the user,
                 because re-rendering the shot would only repeat the mistake

A shot whose prompt or media changed since the review is never touched.
"""
import asyncio
import base64
import hashlib
import json
import logging
import os
import random
import re
import shutil
import subprocess
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

import config

logger = logging.getLogger(__name__)

SEVERITIES = ("critical", "major", "minor")
CATEGORIES = ("action", "character", "continuity", "staging", "camera", "lighting",
              "setting", "artifact", "text", "dialogue", "prompt", "other")

# Longest side of a sampled video frame sent to the model
_FRAME_PIXELS = 768
_MAX_CHARACTER_SHEETS = 3
_REPORT_ID_RE = re.compile(r"^review_[0-9_]+$")

_FLF_IMAGE_FIELDS = ("now_image_prompt", "then_image_prompt")
_FLF_VIDEO_FIELDS = ("meeting_video_prompt", "departure_video_prompt")


# --------------------------------------------------------------- shot access

def parse_shot_refs(refs: Any, shots: List[dict]) -> List[int]:
    """0-based positions for ids, 1-based numbers and ranges ("3-6"), in
    playing order. Nothing given (or "all") means every shot."""
    if refs in (None, "", []) or refs == "all" or refs == ["all"]:
        return list(range(len(shots)))
    if isinstance(refs, (int, str)):
        refs = [refs]
    by_id = {str(s.get("id")): i for i, s in enumerate(shots) if s.get("id")}
    positions, unknown = set(), []
    for ref in refs:
        for part in re.split(r"[,\s]+", re.sub(r"\s*-\s*", "-", str(ref).strip())):
            if not part:
                continue
            span = re.fullmatch(r"(\d+)-(\d+)", part)
            if part in by_id:
                positions.add(by_id[part])
            elif span and 1 <= int(span[1]) <= int(span[2]) <= len(shots):
                positions.update(range(int(span[1]) - 1, int(span[2])))
            elif part.isdigit() and 1 <= int(part) <= len(shots):
                positions.add(int(part) - 1)
            else:
                unknown.append(part)
    if unknown:
        raise ValueError(f"Shot(s) not found: {', '.join(unknown)} (project has {len(shots)} shots)")
    return sorted(positions)


def _is_file(path: Any) -> bool:
    return bool(path) and os.path.isfile(str(path))


def _clips(shot: dict) -> List[Tuple[str, str]]:
    """(label, path) of the shot's rendered clips that exist on disk."""
    fields = ((("meeting clip", "meeting_video_path"), ("departure clip", "departure_video_path"))
              if shot.get("is_flfi2v") else (("clip", "video_path"),))
    return [(label, shot[key]) for label, key in fields if _is_file(shot.get(key))]


def _stills(shot: dict) -> List[Tuple[str, str]]:
    fields = ((("NOW still", "now_image_path"), ("THEN still", "then_image_path"))
              if shot.get("is_flfi2v") else (("first-frame still", "image_path"),))
    return [(label, shot[key]) for label, key in fields if _is_file(shot.get(key))]


def _continues(shot: dict, shots: List[dict]) -> Optional[dict]:
    """The shot whose last frame this one starts on, when continuity is on."""
    if not getattr(config, "SHOT_CONTINUITY", True):
        return None
    from core.shot_continuity import previous_shot
    return previous_shot(shot, shots)


def prompt_fields(shot: dict, shots: List[dict], meta: dict) -> Tuple[List[str], List[str]]:
    """(image fields, video fields) that actually drive this shot's render."""
    if shot.get("is_flfi2v"):
        return ([f for f in _FLF_IMAGE_FIELDS if shot.get(f)],
                [f for f in _FLF_VIDEO_FIELDS if shot.get(f)])
    mode = _mode(meta)
    kind = (shot.get("prompt_type") or meta.get("prompt_mode")
            or getattr(config, "DEFAULT_PROMPT_MODE", "video"))
    video = "video_prompt" if kind == "video" and shot.get("video_prompt") else "motion_prompt"
    # A continuing i2v shot opens on the previous clip, not on its own still
    own_still = mode == "i2v" and _continues(shot, shots) is None
    return (["image_prompt"] if own_still else []), [video]


def _mode(meta: dict) -> str:
    return (meta.get("video_generation_type") or "i2v").lower()


def fingerprint(shot: dict) -> str:
    """Changes when the shot's prompts or active media change."""
    prompts = ("image_prompt", "motion_prompt", "video_prompt", "prompt_type",
               *_FLF_IMAGE_FIELDS, *_FLF_VIDEO_FIELDS)
    media = ("image_path", "video_path", "now_image_path", "then_image_path",
             "meeting_video_path", "departure_video_path")
    # File names only: they are unique per render, while saving may rewrite the folder part
    text = json.dumps([shot.get(k) or None for k in prompts]
                      + [os.path.basename(str(shot.get(k) or "").replace("\\", "/")) for k in media],
                      ensure_ascii=False)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


# -------------------------------------------------------------------- frames

def clip_duration(path: str) -> Optional[float]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", path],
            capture_output=True, timeout=30)
        return float(out.stdout.decode().strip())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def sample_frames(path: str, count: int) -> List[Tuple[float, str]]:
    """[(seconds, JPEG data URL)] spread over the clip, first and last included."""
    ffmpeg, duration = shutil.which("ffmpeg"), clip_duration(path)
    if not ffmpeg or not duration:
        return []
    last = max(0.0, duration - 0.15)
    times = [last * i / (count - 1) for i in range(count)] if count > 1 else [last / 2]
    return [(t, url) for t in times if (url := _grab_frame(ffmpeg, path, t))]


def _grab_frame(ffmpeg: str, path: str, seconds: float) -> Optional[str]:
    size = _FRAME_PIXELS
    scale = f"scale='min({size},iw)':'min({size},ih)':force_original_aspect_ratio=decrease"
    cmd = [ffmpeg, "-loglevel", "error", "-ss", f"{seconds:.3f}", "-i", path,
           "-frames:v", "1", "-vf", scale, "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "4", "-"]
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning(f"Shot review: frame at {seconds:.1f}s of {path} failed: {exc}")
        return None
    if out.returncode != 0 or not out.stdout:
        return None
    return "data:image/jpeg;base64," + base64.b64encode(out.stdout).decode("ascii")


def _load_still(path: Any) -> Optional[str]:
    from web_ui.backend.services.agent import file_ops
    try:
        return file_ops.load_image_for_vision(str(path))["image"]["data_url"]
    except Exception as exc:  # noqa: BLE001 — a missing picture must not stop the review
        logger.warning(f"Shot review: could not load {path}: {exc}")
        return None


def _shot_characters(shot: dict, story: dict) -> List[dict]:
    from core.character_matching import resolve_character_name
    cast = [c for c in story.get("characters") or [] if isinstance(c, dict) and c.get("name")]
    listed = shot.get("characters") or shot.get("character_name") or []
    if isinstance(listed, str):
        listed = [n.strip() for n in listed.split(",")]
    names = [c["name"] for c in cast]
    wanted = {resolve_character_name(str(n), names) for n in listed}
    return [c for c in cast if c["name"] in wanted]


def _collect_pictures(shot: dict, shots: List[dict], position: int,
                      story: dict) -> Tuple[List[str], List[str], bool]:
    """(captions, data URLs, whether the shot itself is visible in them)."""
    captions, urls = [], []

    def add(caption, url):
        if url:
            captions.append(caption)
            urls.append(url)

    clips = _clips(shot)
    if clips:
        count = max(2, int(getattr(config, "AGENT_REVIEW_FRAMES", 6)) // len(clips))
        for label, path in clips:
            for seconds, url in sample_frames(path, count):
                add(f"this shot, {label} at {seconds:.1f}s", url)
    if not urls:
        for label, path in _stills(shot):
            add(f"this shot, {label} (no clip frames available)", _load_still(path))
    visible = bool(urls)
    if not visible:
        return [], [], False

    previous = shots[position - 1] if position > 0 else None
    if previous and str(previous.get("scene_id")) == str(shot.get("scene_id")):
        for _, path in _clips(previous)[-1:]:
            frames = sample_frames(path, 2)
            if frames:
                add("PREVIOUS shot of the same scene, last frame (for continuity)", frames[-1][1])
    sheets = 0
    for character in _shot_characters(shot, story):
        path = character.get("character_reference_image_path")
        if path and sheets < _MAX_CHARACTER_SHEETS:
            url = _load_still(config.resolve_path(path))
            sheets += bool(url)
            add(f"reference sheet of {character['name']} (the look to match, not part of the shot)", url)
    return captions, urls, visible


# -------------------------------------------------------------------- review

def _automatic_issues(shot: dict, position: int, video_field: str, mode: str,
                      staging: Dict[int, List[str]]) -> List[dict]:
    """Rule checks on the prompt. Only minor once a clip exists: what the clip
    shows decides whether it is worth another render."""
    from core.shot_planner import validate_video_prompt
    found = []
    if video_field == "video_prompt":
        found += [("prompt", p) for p in validate_video_prompt(
            shot.get("video_prompt"), shot.get("duration"), prompt_kind=mode)]
    # Projects planned before staging existed would report it missing everywhere
    found += [("staging", p) for p in staging.get(position, []) if not p.startswith('missing "')]
    severity = "minor" if _clips(shot) else "major"
    return [{"severity": severity, "category": category, "cause": "prompt", "problem": text,
             "evidence": "automatic prompt check", "suggested_fix": ""} for category, text in found]


_CAUSE_HELP = {
    "prompt": "the video prompt asks for the wrong thing, contradicts itself, or is too vague",
    "first_frame": "the first-frame still is already wrong, so its image prompt must change",
    "render": "the prompt is right but the model rendered it badly (deformed hands, morphing, "
              "stray text); the same prompt with a new seed may fix it",
    "reference": "a character, background or prop reference sheet itself is wrong",
}


def _allowed_causes(image_fields: List[str], mode: str) -> List[str]:
    causes = ["prompt", "render"]
    if image_fields:
        causes.append("first_frame")
    if mode == "r2v":
        causes.append("reference")
    return causes


def _scene_of(shot: dict, story: dict) -> dict:
    return next((s for s in story.get("scenes") or [] if isinstance(s, dict)
                 and str(s.get("scene_id")) == str(shot.get("scene_id"))), {})


def _pick(source: dict, keys) -> dict:
    return {k: source[k] for k in keys if source.get(k) not in (None, "", [])}


def _shot_brief(shot: dict, fields: List[str]) -> dict:
    return _pick(shot, ("duration", "camera", "characters", "narration", "staging",
                        "continues_from_previous", *fields))


def _review_prompt(shot, shots, position, story, fields, causes, automatic, captions,
                   focus, rendered_seconds) -> str:
    scene = _pick(_scene_of(shot, story), (
        "scene_name", "location", "characters", "action", "blocking", "emotion", "dialogue"))
    cast = [_pick(c, ("name", "image_prompt", "description")) for c in _shot_characters(shot, story)]
    neighbours = {}
    for label, at in (("previous_shot", position - 1), ("next_shot", position + 1)):
        if 0 <= at < len(shots) and str(shots[at].get("scene_id")) == str(shot.get("scene_id")):
            neighbours[label] = _pick(shots[at], ("camera", "characters", "staging", "motion_prompt"))

    if captions:
        pictures = "PICTURES, in the order attached:\n" + "\n".join(
            f"{i}. {c}" for i, c in enumerate(captions, 1))
        evidence = ("Judge what the pictures show. They are samples: do not guess what happens "
                    "between them, and you cannot hear the audio, so never judge sound.")
    else:
        pictures = "PICTURES: none. Nothing of this shot can be seen."
        evidence = ("You see nothing of this shot, so review only its prompts: do they tell the scene's "
                    "story clearly and without contradictions? Never claim how the video looks.")
    length = f"\nThe rendered clip is {rendered_seconds:.1f}s long." if rendered_seconds else ""
    checks = "\n".join(f"- {i['problem']}" for i in automatic) or "- none"
    return f"""You are a film editor reviewing shot {position + 1} of {len(shots)} of an AI-generated video before it goes into the cut.

{pictures}

{evidence}

Check: does the described action happen; right characters, number of people and look (compare with the reference sheets); continuity with the previous shot (costume, props, sides of the frame, light); staging and eyelines; camera framing; deformed bodies, morphing objects, stray text or watermarks; clear contradictions between prompt and scene.
Report only problems a viewer would notice or that break the story. A good shot has an empty issues list: do not invent problems or give style advice.
{f"The user asked to look especially at: {focus}" if focus else ""}

SCENE: {json.dumps(scene, ensure_ascii=False)}
CHARACTERS: {json.dumps(cast, ensure_ascii=False)}
NEIGHBOURING SHOTS: {json.dumps(neighbours, ensure_ascii=False)}
THIS SHOT: {json.dumps(_shot_brief(shot, fields), ensure_ascii=False)}{length}

Already found by automatic checks (do not repeat them):
{checks}

Severity: "critical" = unusable, "major" = clearly wrong and worth a re-render, "minor" = small flaw most viewers miss.
Cause, one of:
{chr(10).join(f'- "{c}": {_CAUSE_HELP[c]}' for c in causes)}

Return only this JSON object:
{{"summary": "one sentence on the shot", "issues": [{{"severity": "critical|major|minor", "category": "{'|'.join(CATEGORIES)}", "cause": "{'|'.join(causes)}", "problem": "what is wrong", "evidence": "where it is visible, e.g. at 2.4s", "suggested_fix": "what to change, one sentence"}}]}}"""


def _clean_issues(raw: Any, causes: List[str]) -> List[dict]:
    issues = []
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict) or not str(entry.get("problem") or "").strip():
            continue

        def choice(key, allowed, default):
            value = str(entry.get(key) or "").strip().lower()
            return value if value in allowed else default

        issues.append({
            "severity": choice("severity", SEVERITIES, "major"),
            "category": choice("category", CATEGORIES, "other"),
            "cause": choice("cause", causes, "prompt"),
            **{k: str(entry.get(k) or "").strip() for k in ("problem", "evidence", "suggested_fix")},
        })
    return sorted(issues, key=lambda i: SEVERITIES.index(i["severity"]))


def _serious(issues: List[dict]) -> List[dict]:
    return [i for i in issues if i["severity"] != "minor"]


def review_one(position: int, shots: List[dict], story: dict, meta: dict,
               staging: Dict[int, List[str]], make_provider: Callable[[], Any],
               focus: str = "") -> dict:
    """Review a single shot. Never raises: a failure becomes verdict 'failed'."""
    shot = shots[position]
    clips = _clips(shot)
    entry = {"index": position + 1, "id": shot.get("id"), "scene_id": shot.get("scene_id"),
             "rendered": bool(clips), "seen": False, "fingerprint": fingerprint(shot),
             "summary": "", "issues": []}
    try:
        from core.story_engine import parse_llm_json
        image_fields, video_fields = prompt_fields(shot, shots, meta)
        mode = _mode(meta)
        causes = _allowed_causes(image_fields, mode)
        automatic = _automatic_issues(shot, position, video_fields[0] if video_fields else "",
                                      mode, staging)
        provider = make_provider()
        captions, urls, visible = [], [], False
        if getattr(provider, "supports_vision", False):
            captions, urls, visible = _collect_pictures(shot, shots, position, story)
        rendered_seconds = clip_duration(clips[0][1]) if len(clips) == 1 else None

        def prompt_for(shown):
            return _review_prompt(shot, shots, position, story, image_fields + video_fields, causes,
                                  automatic, shown, focus, rendered_seconds)

        reply = None
        if urls:
            try:
                reply = provider.ask(prompt_for(captions), "application/json", urls)
            except Exception as exc:  # noqa: BLE001 — e.g. a text-only model
                logger.warning(f"Shot review {position + 1}: pictures rejected, prompts only: {exc}")
                entry["vision_error"] = str(exc)[:200]
                visible = False
        if reply is None:
            reply = provider.ask(prompt_for([]), "application/json")
        data = parse_llm_json(reply)
        if not isinstance(data, dict) or not isinstance(data.get("issues"), list):
            raise ValueError("the model did not return a review")
        entry["seen"] = visible
        entry["summary"] = str(data.get("summary") or "").strip()
        entry["issues"] = _clean_issues(data["issues"], causes) + automatic
        entry["verdict"] = ("needs_fix" if _serious(entry["issues"])
                            else "minor_issues" if entry["issues"] else "good")
    except Exception as exc:  # noqa: BLE001 — one bad shot must not lose the report
        logger.warning(f"Shot review {position + 1} failed: {exc}")
        entry.update(verdict="failed", error=str(exc)[:300])
    return entry


async def _in_parallel(jobs: List[Callable[[], Any]], limit: int) -> List[Any]:
    """Run blocking jobs in threads, `limit` at a time. Cancelling (the chat's
    Stop button) starts no further job."""
    gate = asyncio.Semaphore(max(1, limit))

    async def run(job):
        async with gate:
            return await asyncio.to_thread(job)

    return await asyncio.gather(*(run(job) for job in jobs))


def _agent_llm() -> Tuple[Callable[[], Any], int]:
    """(provider factory, parallel calls): the agent's own model. One instance
    per call, because providers keep per-request state."""
    from web_ui.backend.services.agent.config_store import get_agent_config_store
    from web_ui.backend.services.agent.engine import _build_provider
    cfg = get_agent_config_store().resolved()
    _, name, _ = _build_provider(cfg)
    local = name in ("ollama", "lmstudio", "strata", "chatjimmy")
    limit = 1 if local else int(getattr(config, "MAX_PARALLEL_BATCH_THREADS", 5) or 1)
    return (lambda: _build_provider(cfg)[0]), limit


def _pm():
    from core.project_manager import ProjectManager
    return ProjectManager()


async def review_shots(project_id: str, shot_refs: Any = None, scene_id: Any = None,
                       focus: str = "") -> dict:
    """Review the chosen shots (default: all), save the report and return it."""
    from core.dialogue import unplaced_dialogue
    from core.staging import staging_problems
    pm = _pm()
    shots = pm.get_shots(project_id) or []
    if not shots:
        raise ValueError(f"Project '{project_id}' has no shots to review.")
    meta, story = pm.load_project(project_id) or {}, pm.get_story(project_id) or {}
    positions = parse_shot_refs(shot_refs, shots)
    if scene_id not in (None, ""):
        positions = [p for p in positions if str(shots[p].get("scene_id")) == str(scene_id)]
        if not positions:
            raise ValueError(f"No matching shots in scene '{scene_id}'.")

    staging = staging_problems(shots)
    make_provider, limit = _agent_llm()
    entries = await _in_parallel(
        [lambda p=p: review_one(p, shots, story, meta, staging, make_provider, focus)
         for p in positions], limit)

    notes = []
    covered = {str(shots[p].get("scene_id")) for p in positions}
    for scene, lines in unplaced_dialogue(story.get("scenes"), shots).items():
        if str(scene) in covered:
            notes.append(f"Scene {scene}: {len(lines)} scripted dialogue line(s) are spoken in no shot, "
                         f"e.g. {lines[0].get('speaker')}: \"{lines[0]['line'][:80]}\"")
    now = datetime.now()
    report = {"report_id": f"review_{now:%Y%m%d_%H%M%S_%f}", "project_id": project_id,
              "created_at": now.isoformat(timespec="seconds"), "focus": focus,
              "total_shots": len(shots), "shots": entries, "notes": notes}
    _save_report(pm, report)
    return report


# -------------------------------------------------------------------- report

def _reviews_dir(pm, project_id: str) -> str:
    return os.path.join(pm.get_project_dir(project_id), "reviews")


def _save_report(pm, report: dict) -> None:
    folder = _reviews_dir(pm, report["project_id"])
    os.makedirs(folder, exist_ok=True)
    base = os.path.join(folder, report["report_id"])
    from core import json_atomic
    json_atomic.atomic_write_json(f"{base}.json", report)
    with open(f"{base}.md", "w", encoding="utf-8") as f:
        f.write(report_markdown(report))


def load_report(project_id: str, report_id: Optional[str] = None) -> dict:
    """A saved report; the newest one when no id is given."""
    pm = _pm()
    folder = _reviews_dir(pm, project_id)
    if report_id and not _REPORT_ID_RE.match(str(report_id)):
        raise ValueError(f"Invalid report id '{report_id}'")
    if not report_id:
        names = sorted(f for f in (os.listdir(folder) if os.path.isdir(folder) else [])
                       if f.endswith(".json") and _REPORT_ID_RE.match(f[:-5]))
        if not names:
            raise ValueError("This project has no shot review yet. Run review_shots first.")
        report_id = names[-1][:-5]
    path = os.path.join(folder, f"{report_id}.json")
    if not os.path.isfile(path):
        raise ValueError(f"Shot review '{report_id}' not found")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


_VERDICT_LABELS = {"good": "Good", "minor_issues": "Minor issues",
                   "needs_fix": "Needs a fix", "failed": "Review failed"}


def _basis(entry: dict) -> str:
    """What the verdict is based on."""
    if entry["verdict"] == "failed":
        return "-"
    if not entry["rendered"]:
        return "still image and prompts (no video yet)" if entry["seen"] else "prompts only (no video yet)"
    return "video frames" if entry["seen"] else "prompts only (video not seen)"


def _cell(text: Any) -> str:
    return str(text or "").replace("|", "\\|").replace("\n", " ")


def report_markdown(report: dict) -> str:
    lines = [f"# Shot review {report['created_at']}", "",
             f"{len(report['shots'])} of {report['total_shots']} shots reviewed. "
             f"Audio is not reviewed.", ""]
    if report.get("focus"):
        lines += [f"Focus: {report['focus']}", ""]
    lines += ["| Shot | Scene | Verdict | Based on | Summary |", "|---|---|---|---|---|"]
    lines += [f"| {e['index']} | {_cell(e.get('scene_id'))} | {_VERDICT_LABELS[e['verdict']]} | "
              f"{_basis(e)} | {_cell(e.get('summary') or e.get('error'))} |" for e in report["shots"]]
    for entry in report["shots"]:
        if not entry["issues"] and not entry.get("fix"):
            continue
        lines += ["", f"## Shot {entry['index']}", ""]
        for i in entry["issues"]:
            evidence = f" ({i['evidence']})" if i["evidence"] else ""
            fix = f" Fix: {i['suggested_fix']}" if i["suggested_fix"] else ""
            lines.append(f"- **{i['severity']}**, {i['category']}, cause: {i['cause']}. "
                         f"{i['problem']}{evidence}.{fix}")
        for field, old in ((entry.get("fix") or {}).get("previous") or {}).items():
            if isinstance(old, str):
                lines += ["", f"Previous `{field}`, replaced by the fix:", "", "~~~", old, "~~~"]
    if report["notes"]:
        lines += ["", "## Whole-story notes", ""] + [f"- {n}" for n in report["notes"]]
    return "\n".join(lines) + "\n"


def compact_report(report: dict, only: Optional[List[int]] = None) -> dict:
    """The report as the agent needs it, small enough for one tool result."""
    entries = [e for e in report["shots"] if only is None or e["index"] in only]

    def shots_with(verdict):
        return [e["index"] for e in entries if e["verdict"] == verdict]

    def issue_line(issue, limit):
        parts = [issue["problem"], issue["evidence"] and f"({issue['evidence']})",
                 issue["suggested_fix"] and f"-> {issue['suggested_fix']}"]
        text = " ".join(p for p in parts if p)
        text = text if len(text) <= limit else text[:limit] + "…"
        return f"[{issue['severity']}, {issue['category']}, cause: {issue['cause']}] {text}"

    def build(limit, minor):
        listed = [{"shot": e["index"], "id": e["id"], "verdict": e["verdict"], "based_on": _basis(e),
                   "summary": e["summary"][:limit],
                   "issues": [issue_line(i, limit) for i in e["issues"]
                              if minor or i["severity"] != "minor"],
                   **({"error": e["error"]} if e.get("error") else {}),
                   **({"fix": {k: v for k, v in e["fix"].items() if k in ("status", "changed_fields")}}
                      if e.get("fix") else {})}
                  for e in entries if e["verdict"] != "good"]
        return {
            "report_id": report["report_id"],
            "report_file": f"output/projects/{report['project_id']}/reviews/{report['report_id']}.md",
            "reviewed": len(entries), "total_shots": report["total_shots"],
            "good_shots": shots_with("good"), "minor_issue_shots": shots_with("minor_issues"),
            "needs_fix_shots": shots_with("needs_fix"), "failed_shots": shots_with("failed"),
            "video_not_seen_shots": [e["index"] for e in entries
                                     if e["rendered"] and not e["seen"] and e["verdict"] != "failed"],
            "not_rendered_shots": [e["index"] for e in entries if not e["rendered"]],
            "shots": listed, "notes": report["notes"],
            **({} if minor else {"minor_issues_omitted": "see report_file or get_shot_review per shot"}),
        }

    budget = int(config.AGENT_MAX_TOOL_RESULT_CHARS * 0.85)
    for limit, minor in ((600, True), (300, True), (200, False), (80, False)):
        result = build(limit, minor)
        if len(json.dumps(result, ensure_ascii=False)) <= budget:
            break
    return result


# ----------------------------------------------------------------------- fix

def _fix_prompt(shot, position, story, meta, fields, issues, instructions, complaints) -> str:
    keep_speech = _speech_locked(issues, instructions)
    staging_note = ('\nIf the problem is about positions, facing or eyelines, also return a corrected '
                    '"staging" object of the same shape, and keep any "Opening staging:" sentences in the '
                    'prompt in agreement with it.' if shot.get("staging") else "")
    retry = ("\nYour previous answer was rejected:\n" + "\n".join(f"- {c}" for c in complaints)
             if complaints else "")
    scene = _pick(_scene_of(shot, story), ("location", "characters", "action", "blocking", "dialogue"))
    found = [_pick(i, ("severity", "category", "problem", "suggested_fix")) for i in issues]
    return f"""You repair the generation prompts of one shot of an AI-generated video ({_mode(meta)} project). A review found the problems below.

PROBLEMS: {json.dumps(found, ensure_ascii=False)}
{f"THE USER'S INSTRUCTIONS (they win over the review): {instructions}" if instructions else ""}
SCENE: {json.dumps(scene, ensure_ascii=False)}
SHOT {position + 1}: {json.dumps(_shot_brief(shot, fields), ensure_ascii=False)}

Rewrite only these fields, and only where a problem requires it: {', '.join(fields)}.
- Say positively what must be visible. Never name the unwanted thing ("no hat"): it would be drawn.
- Keep everything else word for word: section headings and their order, <Picture N> and <Subject N> labels, [Shot N] cut times, character and voice descriptions, style and camera wording.
{"- Keep every <d>...</d> speech block exactly as it is." if keep_speech else ""}{staging_note}
{retry}
Return only a JSON object with the complete new text of each changed field, plus "changes": one sentence for the user on what you changed."""


def _speech_locked(issues: List[dict], instructions: str) -> bool:
    return not instructions and not any(i["category"] == "dialogue" for i in issues)


def _check_rewrite(shot, position, shots, meta, changes, issues, instructions) -> List[str]:
    """Reasons not to accept rewritten prompts."""
    from core.dialogue import normalize_speech, shot_dialogue
    from core.shot_planner import validate_video_prompt
    from core.staging import shot_staging, staging_problems
    if not any(field != "staging" for field in changes):
        return ["no prompt field was changed"]
    candidate, complaints = {**shot, **changes}, []
    if "video_prompt" in changes:
        def problems(s):
            return validate_video_prompt(s.get("video_prompt"), s.get("duration"), prompt_kind=_mode(meta))
        new = problems(candidate)
        if len(new) > len(problems(shot)):
            complaints += new
        if _speech_locked(issues, instructions):
            def speech(s):
                return [normalize_speech(d) for d in shot_dialogue(s)]
            if speech(candidate) != speech(shot):
                complaints.append("the <d> speech blocks changed; keep them exactly as they were")
    if "staging" in changes:
        trial = shots[:position] + [candidate] + shots[position + 1:]
        after = staging_problems(trial).get(position, [])
        if shot_staging(candidate) is None:
            complaints.append('"staging" has no usable subjects')
        elif len(after) > len(staging_problems(shots).get(position, [])):
            complaints += after
    return complaints


def rewrite_prompts(position, shots, story, meta, fields, issues, instructions,
                    make_provider) -> Tuple[dict, str]:
    """(changed fields, one-line explanation). Raises ValueError when two
    attempts give no acceptable prompt."""
    from core.story_engine import parse_llm_json
    shot, complaints = shots[position], []
    for _ in range(2):
        reply = make_provider().ask(_fix_prompt(
            shot, position, story, meta, fields, issues, instructions, complaints), "application/json")
        try:
            data = parse_llm_json(reply)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            complaints = ["the answer was not a JSON object"]
            continue
        changes = {f: data[f].strip() for f in fields
                   if isinstance(data.get(f), str) and data[f].strip()
                   and data[f].strip() != str(shot.get(f) or "").strip()}
        if shot.get("staging") and isinstance(data.get("staging"), dict) \
                and data["staging"] != shot["staging"]:
            changes["staging"] = data["staging"]
        complaints = _check_rewrite(shot, position, shots, meta, changes, issues, instructions)
        if not complaints:
            return changes, str(data.get("changes") or "").strip()
    raise ValueError("no valid prompt rewrite: " + "; ".join(complaints))


def _plan_fix(entry: dict, shot: dict, shots: List[dict], meta: dict, instructions: str,
              rendering: set) -> dict:
    """What to do for one reviewed shot: {skip: reason} or
    {fields, need_image, new_seed}."""
    if entry["verdict"] == "failed":
        return {"skip": "its review failed; review it again"}
    done = entry.get("fix")
    if done and done["status"] != "prompts_updated":
        return {"skip": "already fixed from this report; review the new render first"}
    if fingerprint(shot) != (done or entry)["fingerprint"]:
        return {"skip": "its prompts or media changed since the review; review it again"}
    if (shot.get("id") or entry["index"]) in rendering:
        return {"skip": "it is already in the render queue"}
    if done:    # prompts saved earlier, render still owed
        return {"fields": [], "need_image": done["need_image"], "new_seed": done["new_seed"]}
    issues = _serious(entry["issues"]) or entry["issues"]
    if not issues and not instructions:
        return {"skip": "the review found nothing to fix"}
    causes = {i["cause"] for i in issues}
    if "reference" in causes:
        return {"skip": "a reference sheet is wrong; regenerate that sheet first, then render the shot"}
    image_fields, video_fields = prompt_fields(shot, shots, meta)
    need_image = "first_frame" in causes and bool(image_fields)
    fields = image_fields if need_image else []
    if need_image or "prompt" in causes or instructions:
        fields = fields + video_fields
    return {"fields": fields, "need_image": need_image, "new_seed": "render" in causes}


def _rendering_shots(project_id: str) -> set:
    from web_ui.backend.services.queue_service import get_queue_service
    busy = set()
    for item in get_queue_service().get_queue(project_id=project_id):
        status = getattr(item.status, "value", item.status)
        kind = getattr(item.generation_type, "value", item.generation_type)
        if status in ("queued", "active") and ("video" in kind or "image" in kind):
            busy.update(k for k in (item.shot_id, item.shot_index) if k)
    return busy


def _queue_render(project_id: str, shot_ref: Any, plan: dict, render_options: dict) -> List[str]:
    from web_ui.backend.models.queue import GenerationType
    from web_ui.backend.models.shot import RegenerateImageRequest, RegenerateVideoRequest
    from web_ui.backend.services.generation_service import get_generation_service

    def seed():
        return {"seed": random.randint(0, 2**32 - 1)} if plan["new_seed"] else {}

    requests = [(GenerationType.VIDEO, RegenerateVideoRequest(force=True, **seed(), **render_options))]
    if plan["need_image"]:
        # Queued first; the processor holds the video until the still is done
        requests.insert(0, (GenerationType.IMAGE, RegenerateImageRequest(force=True, **seed())))
    ids = []
    for kind, request in requests:
        items = get_generation_service().add_single_shot_to_queue(project_id, shot_ref, kind, request)
        if not items:
            raise ValueError("the shot could not be queued")
        ids += [i.item_id for i in items]
    return ids


async def fix_shots(project_id: str, report_id: Optional[str] = None, shot_refs: Any = None,
                    regenerate: bool = True, instructions: str = "",
                    render_options: Optional[dict] = None) -> dict:
    """Apply a report: rewrite the prompts and queue the renders. Without
    `shot_refs`, every shot the report marks as needing a fix."""
    pm = _pm()
    report = load_report(project_id, report_id)
    shots = pm.get_shots(project_id) or []
    meta, story = pm.load_project(project_id) or {}, pm.get_story(project_id) or {}
    where = {s.get("id"): i for i, s in enumerate(shots) if s.get("id")}
    results: List[dict] = []
    jobs: List[Tuple[dict, int, dict]] = []

    reviewed = {}
    for entry in report["shots"]:
        # Shots may have moved since the review: the id decides, not the number
        position = where.get(entry["id"]) if entry["id"] else entry["index"] - 1
        if position is None or position >= len(shots):
            results.append({"shot": entry["index"], "status": "skipped", "reason": "the shot no longer exists"})
        else:
            reviewed[position] = entry
    if shot_refs in (None, "", [], "all", ["all"]):
        wanted = [p for p, e in sorted(reviewed.items()) if e["verdict"] == "needs_fix"]
    else:
        wanted = parse_shot_refs(shot_refs, shots)
        results = []

    rendering = _rendering_shots(project_id)
    for position in wanted:
        entry = reviewed.get(position)
        plan = ({"skip": "it is not in this report; review it first"} if entry is None else
                _plan_fix(entry, shots[position], shots, meta, instructions, rendering))
        if "skip" in plan:
            results.append({"shot": position + 1, "status": "skipped", "reason": plan["skip"]})
        else:
            jobs.append((entry, position, plan))

    make_provider, limit = _agent_llm() if any(p["fields"] for _, _, p in jobs) else (None, 1)

    def rewrite(entry, position, plan):
        if not plan["fields"]:
            return {}, ""
        try:
            return rewrite_prompts(position, shots, story, meta, plan["fields"], entry["issues"],
                                   instructions, make_provider)
        except Exception as exc:  # noqa: BLE001 — reported for this shot only
            return exc

    rewrites = await _in_parallel([lambda j=j: rewrite(*j) for j in jobs], limit)

    rerendered = set()
    try:
        for (entry, position, plan), rewritten in zip(jobs, rewrites):
            outcome = {"shot": position + 1}
            results.append(outcome)
            if isinstance(rewritten, Exception):
                outcome.update(status="failed", reason=str(rewritten)[:300])
                continue
            changes, explanation = rewritten
            try:
                saved = _save_prompts(pm, project_id, shots[position], position, changes)
            except ValueError as exc:
                outcome.update(status="skipped", reason=str(exc))
                continue
            if not entry.get("fix"):
                entry["fix"] = {"need_image": plan["need_image"], "new_seed": plan["new_seed"],
                                "changed_fields": sorted(changes), "changes": explanation,
                                "previous": {f: shots[position].get(f) for f in changes}}
            fix = entry["fix"]
            fix.update(status="prompts_updated", fingerprint=saved)
            outcome.update(status="prompts_updated", changed_fields=fix["changed_fields"],
                           changes=fix["changes"])
            if not regenerate:
                continue
            if not _clips(shots[position]):
                outcome["note"] = "not queued: this shot has no video yet, so there is nothing to re-render"
                continue
            try:
                outcome["queue_item_ids"] = _queue_render(
                    project_id, shots[position].get("id") or position + 1, plan, render_options or {})
            except Exception as exc:  # noqa: BLE001 — the prompts are saved, say what is left
                outcome["note"] = f"the prompts are saved but queueing the render failed: {str(exc)[:200]}"
                continue
            fix["status"] = outcome["status"] = "queued"
            outcome["renders"] = ("image and video" if plan["need_image"] else "video") + (
                " with a new seed" if plan["new_seed"] else "")
            rerendered.add(position)
    finally:
        _save_report(pm, report)

    followers = [p + 1 for p in range(1, len(shots))
                 if p - 1 in rerendered and p not in rerendered and _clips(shots[p])
                 and _mode(meta) in ("i2v", "r2v") and _continues(shots[p], shots) is not None]
    return {
        "report_id": report["report_id"],
        "shots": sorted(results, key=lambda r: r["shot"]),
        "queued": len(rerendered),
        **({"continuing_shots_to_rerender": followers,
            "continuing_shots_note": "these start on the last frame of a clip that is being re-rendered, so "
                                     "they will no longer match it"} if followers else {}),
    }


def _save_prompts(pm, project_id: str, reviewed_shot: dict, position: int, changes: dict) -> str:
    """Write the new prompts unless the shot changed meanwhile. Returns the
    shot's new fingerprint."""
    expected = fingerprint(reviewed_shot)
    result = {}

    def modify(shots: List[dict]) -> None:
        shot_id = reviewed_shot.get("id")
        shot = (next((s for s in shots if s.get("id") == shot_id), None) if shot_id
                else shots[position] if position < len(shots) else None)
        if shot is None or fingerprint(shot) != expected:
            raise ValueError("it was changed by someone else while the fix was being written")
        shot.update(changes)
        result["fingerprint"] = fingerprint(shot)

    pm.update_shots_safely(project_id, modify)
    return result["fingerprint"]
