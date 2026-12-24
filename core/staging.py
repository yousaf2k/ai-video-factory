"""Shot staging: who stands where, faces where, looks at whom and moves where.

Every clip is generated on its own, so the video model knows nothing about the
clip before it. Unless each prompt restates the geography, characters swap
sides across a cut, talk to the lens instead of each other, or walk toward the
camera when the scene needs them walking away.

The shots director therefore commits to a structured ``staging`` object before
it writes a shot's prompts:

    "staging": {
      "camera_angle": "over-the-shoulder from behind Kael, onto Rin",
      "subjects": [
        {"name": "Rin", "screen_position": "left", "facing": "screen-right",
         "eyeline": "Kael", "travel": "none"}
      ],
      "background": "the village end of the pier, grey houses in fog",
      "light": "cool blue-grey dawn light, soft shadows, still even haze",
      "light_from": "behind-people",
      "light_change": "",
      "end_state": "Rin still on the left, one hand on the door",
      "line_cross": "",
      "direct_address": false
    }

This module checks that object against film grammar (`staging_problems`) and
writes it into the video prompt in plain words (`apply_staging_lock`). It never
calls an LLM; the repair pass lives in `shot_planner`.
"""
import re

from core.character_matching import resolve_character_name

# Same limit as the r2v composer (importing it here would be circular-prone)
PROMPT_CHAR_LIMIT = 7000

LOCK_PREFIX = "Opening staging:"

_OPPOSITE = {
    "screen-left": "screen-right",
    "screen-right": "screen-left",
    "toward-camera": "away-from-camera",
    "away-from-camera": "toward-camera",
}

_CAMERA_WORDS = {"camera", "the camera", "lens", "the lens", "viewer", "the viewer",
                 "audience", "the audience"}


def _text(value):
    return str(value or "").strip()


def _flag(value):
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes", "1")
    return bool(value)


def normalize_direction(value):
    """Canonical screen direction ('' when none or not recognised)."""
    text = _text(value).lower().replace("_", " ").replace("-", " ")
    if not text or text in ("none", "static", "still", "n/a"):
        return ""
    if re.search(r"away|from behind|back to", text):
        return "away-from-camera"
    if re.search(r"\bleft\b", text) and not re.search(r"\bright\b", text):
        return "screen-left"
    if re.search(r"\bright\b", text) and not re.search(r"\bleft\b", text):
        return "screen-right"
    if re.search(r"camera|lens|viewer", text):
        return "toward-camera"
    return ""


def normalize_position(value):
    """'left' | 'center' | 'right' | 'off-screen' | ''."""
    text = _text(value).lower()
    if re.search(r"off[- ]?(screen|frame|camera)", text):
        return "off-screen"
    for word in ("left", "right"):
        if word in text:
            return word
    return "center" if re.search(r"cent(er|re)|middle", text) else ""


def normalize_light_from(value):
    """Where the light comes from as this camera sees it ('' when not recognised)."""
    text = _text(value).lower().replace("_", " ").replace("-", " ")
    if re.search(r"camera|front", text):
        return "behind-camera"
    if re.search(r"behind|back", text):
        return "behind-people"
    if re.search(r"\bleft\b", text):
        return "screen-left"
    if re.search(r"\bright\b", text):
        return "screen-right"
    if re.search(r"overhead|above|\btop\b", text):
        return "overhead"
    return "even" if re.search(r"even|diffuse|ambient|no direction", text) else ""


def shot_staging(shot):
    """Normalised staging of a shot, or None when it has no usable one."""
    raw = shot.get("staging") if isinstance(shot, dict) else None
    if not isinstance(raw, dict):
        return None
    subjects = []
    for entry in raw.get("subjects") or []:
        if not isinstance(entry, dict) or not _text(entry.get("name")):
            continue
        subjects.append({
            "name": _text(entry.get("name")),
            "position": normalize_position(entry.get("screen_position")),
            "facing": normalize_direction(entry.get("facing")),
            # "Rin, then the ferry": the opening look is the first one
            "eyeline": re.split(r",?\s+(?:and\s+)?then\s+", _text(entry.get("eyeline")))[0],
            "travel": normalize_direction(entry.get("travel")),
        })
    if not subjects:
        return None

    def reason(key):
        text = _text(raw.get(key))
        return "" if text.lower() in ("none", "no", "false", "n/a") else text

    return {
        "subjects": subjects,
        "camera_angle": _text(raw.get("camera_angle")),
        "background": _text(raw.get("background")).rstrip(". "),
        "light": _text(raw.get("light")).rstrip(". "),
        "light_from": normalize_light_from(raw.get("light_from")),
        "light_change": reason("light_change"),
        "line_cross": reason("line_cross"),
        "direct_address": _flag(raw.get("direct_address")),
    }


def _looks_at_camera(eyeline):
    return eyeline.lower().strip(" .") in _CAMERA_WORDS


def _shot_problems(staging):
    """Contradictions inside one shot."""
    problems = []
    subjects = staging["subjects"]
    by_name = {s["name"]: s for s in subjects}

    for s in subjects:
        if s["position"] == "off-screen":
            continue
        if _looks_at_camera(s["eyeline"]) and not staging["direct_address"]:
            problems.append(
                f"{s['name']} looks into the camera; give them an eyeline inside the scene "
                f"(a person, object or off-screen point)")
        if s["travel"] and s["facing"] == _OPPOSITE[s["travel"]] and not staging["line_cross"]:
            problems.append(
                f"{s['name']} travels {s['travel']} but faces {s['facing']}; body and travel must "
                f"agree, or, if they turn during the shot, keep both and describe the turn in "
                f"\"line_cross\"")

        target_name = resolve_character_name(s["eyeline"], list(by_name)) if s["eyeline"] else None
        target = by_name.get(target_name)
        if not target or target is s:
            continue
        sides = (s["position"], target["position"])
        wrong = {("left", "right"): "screen-left", ("right", "left"): "screen-right"}.get(sides)
        if wrong and s["facing"] == wrong:
            problems.append(
                f"{s['name']} is on the {s['position']} looking at {target['name']} on the "
                f"{target['position']} but faces {s['facing']}, away from them")

    # Two people looking at each other cannot both face the lens
    for i, a in enumerate(subjects):
        for b in subjects[i + 1:]:
            mutual = (resolve_character_name(a["eyeline"], [b["name"]]) if a["eyeline"] else None) and \
                     (resolve_character_name(b["eyeline"], [a["name"]]) if b["eyeline"] else None)
            if mutual and a["facing"] == b["facing"] == "toward-camera":
                problems.append(
                    f"{a['name']} and {b['name']} look at each other but both face the camera; "
                    f"turn them toward one another")
    return problems


_FILLER = {"the", "and", "with", "into", "from", "behind", "toward", "beyond", "over", "end"}


def _same_place(a, b):
    """Whether two background descriptions show mostly the same things."""
    a, b = ({w for w in re.findall(r"[^\W\d_]{3,}", t.lower())} - _FILLER for t in (a, b))
    return bool(a and b) and len(a & b) / len(a | b) >= 0.6


def _camera_is_behind(subject, staging):
    """Whether the shot is taken from behind this person."""
    if subject["facing"] == "away-from-camera":
        return True
    name = re.escape(subject["name"])
    return bool(re.search(rf"\bbehind {name}\b|\bover {name}(?:'s|\u2019s)? \w*\s?shoulder",
                          staging["camera_angle"], re.IGNORECASE))


_SKY_SOURCE = re.compile(r"\b(sun|moon)\b", re.IGNORECASE)
_FOG = r"(?:fog|mist|haze)"
_FOG_MOTION = (r"(?:drift|roll|swirl|curl|creep|crawl|billow|churn|flow|pour|snak|ris|coil)"
               r"(?:s|es|ing|ling|e|ed|led)?")
_MOVING_FOG = re.compile(
    rf"\b{_FOG}(?:\s+(?!and\b|as\b|while\b|where\b)\w+){{0,2}}\s+{_FOG_MOTION}\b"
    rf"|\b{_FOG_MOTION}\s+(?:(?!in\b|into\b|through\b|from\b|out\b|over\b|toward\b|towards\b)\w+\s+)?{_FOG}\b"
    rf"|\b(?:wisps|tendrils|plumes|curls)\s+of\s+(?:\w+\s+)?{_FOG}\b", re.IGNORECASE)


def _picture_text(shot):
    """What a shot's prompts describe as visible: no speech, no sound sections."""
    video = re.split(r"overall_soundscape:", _text(shot.get("video_prompt")))[0]
    texts = [_text(shot.get("image_prompt")), _text(shot.get("motion_prompt")), video]
    return re.sub(r"<d>.*?</d>", " ", "\n".join(texts), flags=re.DOTALL)


def _fog_problems(shot):
    """Fog described as moving is rendered as steam pouring off the ground."""
    raw = shot.get("staging") if isinstance(shot.get("staging"), dict) else {}
    if _text(raw.get("light_change")).lower() not in ("", "none", "no", "false", "n/a"):
        return []
    match = _MOVING_FOG.search("\n".join(
        [_text(raw.get("background")), _text(raw.get("light")), _picture_text(shot)]))
    if not match:
        return []
    return [f"\"{match.group(0)}\" makes the fog look like steam; describe it as still, even haze that "
            f"hides distant things, not as an effect (or, if the story needs it to move, say so in "
            f"\"light_change\")"]


def _sky_problems(shot, staging):
    """The sun or moon named where this camera cannot see it: it gets drawn anyway."""
    names = " ".join(s["name"] for s in staging["subjects"])
    names += " " + " ".join(_text(c) for c in shot.get("characters") or [])
    if _SKY_SOURCE.search(names):       # a character called Sun or Moon
        return []
    problems = []
    match = _SKY_SOURCE.search(staging["light"])
    if match:
        problems.append(
            f"\"light\" names the {match.group(1).lower()}, which puts it in every shot; describe "
            f"only color, hardness and air there, and give the direction in \"light_from\"")
    if staging["light_from"] not in ("behind-camera", "even"):
        return problems
    match = _SKY_SOURCE.search(staging["background"] + "\n" + _picture_text(shot))
    if match:
        problems.append(
            f"the {match.group(1).lower()} is not in view (light_from is {staging['light_from']}) but "
            f"the prompts mention it, so it would be drawn; remove every mention of it")
    return problems


def _set_problems(staging, scene):
    """Background and light against the earlier shots of the scene.

    ``scene`` is that scene's memory: its light, and the background and light
    direction seen over each person's shoulder.
    """
    problems = []
    for key in ("background", "light", "light_from"):
        if not staging[key]:
            problems.append(f"missing \"{key}\" in staging")

    if staging["light"]:
        known = scene.get("light")
        if known and staging["light"].lower() != known.lower() and not staging["light_change"]:
            problems.append(f"the light differs from the scene's (\"{known}\"); copy that text "
                            f"word for word, or explain the change in \"light_change\"")
        else:
            scene["light"] = staging["light"]

    # Over A's shoulder onto B, then over B's onto A: the camera has turned round
    visible = [s for s in staging["subjects"] if s["position"] != "off-screen"]
    over = scene.setdefault("over", {})
    for near in visible:
        for far in visible:
            if near is far or not _camera_is_behind(near, staging) or _camera_is_behind(far, staging):
                continue
            opposite = over.get((far["name"], near["name"]))
            if opposite and opposite[1] == staging["light_from"] == "behind-people" \
                    and not staging["light_change"]:
                problems.append(
                    f"the light is behind {far['name']} here and was behind {near['name']} in the reverse "
                    f"angle; the source does not move, so it is now behind the camera or to one side")
            if opposite and _same_place(opposite[0], staging["background"]):
                problems.append(
                    f"this is the reverse angle of the earlier shot over {far['name']}'s shoulder but "
                    f"shows the same background (\"{opposite[0]}\"); describe what lies on the other side")
            over[(near["name"], far["name"])] = (staging["background"], staging["light_from"])
    return problems


def staging_problems(shots):
    """{list position: [problems]} for shots whose staging breaks film grammar.

    Checked scene by scene, in playing order: a shot with characters must be
    staged; a pair keeps its left/right order (180-degree rule); a moving
    subject keeps its screen direction. The last two may change when the shot
    explains it in ``line_cross``. The light stays the same, its direction turns
    with the camera, and a reverse angle shows the other side of the set. The
    sun is named only where it can be seen, and fog does not move.
    """
    problems = {}
    sets = {}
    sides, travel = {}, {}      # per scene: pair -> left-hand name; name -> direction
    for pos, shot in enumerate(shots or []):
        if not isinstance(shot, dict):
            continue
        staging = shot_staging(shot)
        fog = _fog_problems(shot)
        if staging is None:
            if shot.get("characters"):
                fog.insert(0, "missing \"staging\" for the characters in this shot")
            if fog:
                problems[pos] = fog
            continue

        found = _shot_problems(staging) + fog + _sky_problems(shot, staging)
        scene = str(shot.get("scene_id"))
        found += _set_problems(staging, sets.setdefault(scene, {}))
        scene_sides = sides.setdefault(scene, {})
        scene_travel = travel.setdefault(scene, {})
        explained = bool(staging["line_cross"])

        placed = [s for s in staging["subjects"] if s["position"] in ("left", "right")]
        for i, a in enumerate(placed):
            for b in placed[i + 1:]:
                if a["position"] == b["position"]:
                    continue
                left, right = (a, b) if a["position"] == "left" else (b, a)
                pair = frozenset((a["name"], b["name"]))
                known = scene_sides.get(pair)
                if known and known != left["name"] and not explained:
                    found.append(
                        f"{left['name']} and {right['name']} swapped sides since the earlier shot "
                        f"({known} was on the left); keep the camera on the same side of the line, "
                        f"or explain the change in \"line_cross\"")
                else:
                    scene_sides[pair] = left["name"]

        for s in staging["subjects"]:
            if not s["travel"]:
                continue
            known = scene_travel.get(s["name"])
            if known and s["travel"] == _OPPOSITE[known] and not explained:
                found.append(
                    f"{s['name']} was moving {known} and now moves {s['travel']}; keep the "
                    f"direction, or explain the turn in \"line_cross\"")
            else:
                scene_travel[s["name"]] = s["travel"]

        if found:
            problems[pos] = found
    return problems


def normalize_continuity_flags(shots):
    """Make ``continues_from_previous`` a real boolean, never set on the first
    shot of a scene (there is no earlier clip of that scene to continue)."""
    previous_scene = None
    for i, shot in enumerate(shots or []):
        if not isinstance(shot, dict):
            continue
        scene = str(shot.get("scene_id"))
        shot["continues_from_previous"] = (
            _flag(shot.get("continues_from_previous")) and i > 0 and scene == previous_scene)
        previous_scene = scene


_FACING_WORDS = {
    "screen-left": "facing screen left",
    "screen-right": "facing screen right",
    "toward-camera": "body turned toward the camera",
    "away-from-camera": "seen from behind, back to the camera",
}
_TRAVEL_WORDS = {
    "screen-left": "moving toward screen left",
    "screen-right": "moving toward screen right",
    "toward-camera": "moving toward the camera",
    "away-from-camera": "moving away from the camera, deeper into the scene",
}
# Never names the source or says where it is not: either would draw it
_LIGHT_WORDS = {
    "behind-people": "coming from behind, rimming their edges and leaving the near side darker",
    "behind-camera": "falling on them from the front",
    "screen-left": "coming from screen left",
    "screen-right": "coming from screen right",
    "overhead": "coming from above",
    "even": "even from all sides",
}
_POSITION_WORDS = {
    "left": "on the left of the frame",
    "center": "in the center of the frame",
    "right": "on the right of the frame",
}


def _prompt_label(name, prompt):
    """How the prompt itself calls a character, or None when it never does.

    The video model has no cast list: a name the prompt does not introduce
    means nothing to it. Full-reference prompts define ``<Subject N>`` lines,
    which beat the bare name.
    """
    short = re.sub(r"\s*\(.*?\)\s*", " ", name).strip() or name
    pattern = re.compile(rf"(?<!\w)(?:{re.escape(name)}|{re.escape(short)})(?!\w)", re.IGNORECASE)
    for match in re.finditer(r"^\s*(<Subject \d+>)([^\n]*)", prompt, re.MULTILINE):
        if pattern.search(match.group(2)[:120]):
            return match.group(1)
    return short if pattern.search(prompt) else None


def staging_sentence(shot):
    """One plain sentence per visible subject, plus the camera-gaze rule.

    '' when the shot is not staged or the prompt never names its subjects.
    """
    staging = shot_staging(shot)
    prompt = shot.get("video_prompt") or ""
    if staging is None or not prompt:
        return ""
    names = [s["name"] for s in staging["subjects"]]
    parts = []
    for s in staging["subjects"]:
        label = _prompt_label(s["name"], prompt)
        if s["position"] == "off-screen" or not label:
            continue
        bits = [_POSITION_WORDS.get(s["position"], ""), _FACING_WORDS.get(s["facing"], "")]
        if s["eyeline"] and not _looks_at_camera(s["eyeline"]):
            target = resolve_character_name(s["eyeline"], names)
            target_label = _prompt_label(target, prompt) if target else None
            bits.append(f"eyes on {target_label or s['eyeline']}")
        travel = _TRAVEL_WORDS.get(s["travel"], "")
        if travel and s["facing"] and s["facing"] != s["travel"]:
            travel = f"then turning and {travel}"    # the walk starts during the shot
        bits.append(travel)
        bits = [b for b in bits if b]
        if bits:
            parts.append(f"{label} is " + ", ".join(bits))
    if not parts:
        return ""
    sentence = f"{LOCK_PREFIX} " + "; ".join(parts) + "."
    if not staging["direct_address"]:
        sentence += " Nobody looks into the camera."
    if staging["background"]:
        sentence += f" In the background: {staging['background']}."
    if staging["light"]:
        direction = _LIGHT_WORDS.get(staging["light_from"])
        sentence += f" Light: {staging['light']}{', ' + direction if direction else ''}."
    return sentence


def apply_staging_lock(shots):
    """Write each shot's staging into its video_prompt, right after [Shot 1].

    Deterministic, so the geography reaches the video model even when the
    director's prose left it out. Idempotent; prompts that would pass the
    model's length limit are left alone. Returns the number of prompts changed.
    """
    changed = 0
    for shot in shots or []:
        if not isinstance(shot, dict):
            continue
        prompt = shot.get("video_prompt") or ""
        if LOCK_PREFIX in prompt:
            continue
        sentence = staging_sentence(shot)
        if not sentence:
            continue
        # The body's [Shot 1]: the format's first line and the retention
        # analysis mention the same tag before the description starts
        body = max(prompt.find("detailed_description:"),
                   prompt.find("integrated_multimodal_description:"))
        at = prompt.find("[Shot 1]", body) if body >= 0 else -1
        if at < 0:
            continue
        at += len("[Shot 1]")
        locked = f"{prompt[:at]} {sentence} {prompt[at:].lstrip(' ')}"
        if len(locked) > PROMPT_CHAR_LIMIT:
            continue
        shot["video_prompt"] = locked
        changed += 1
    return changed
