"""Scripted dialogue shared by the story pass and the shot planner.

Movie stories carry their spoken lines as a structured ``dialogue`` list on
every scene (``{speaker, line, delivery}`` in playing order). The screenplay
prompts ask for it; these helpers keep it well-formed and verify that lines
written at story level actually reach the shot ``video_prompt`` as
``<d>[Language] ...</d>`` speech - without that check the lines were silently
lost between passes and films came out nearly silent.
"""
import re
from difflib import SequenceMatcher

# Spoken words per second of screen time - every speech budget derives from
# it (a 10-word line needs ~4s), matching MiniMax H3's dialogue pacing.
SPEECH_WORDS_PER_SECOND = 2.5
# A breath after every spoken line, on top of the words themselves. Counting
# it is what keeps scenes and clips consistent: a scene of many short lines
# takes longer to play than its word count suggests.
DIALOGUE_PAUSE_SECONDS = 0.6
# Share of running time that may be spoken, for a scene and for a clip alike.
# Past it the lines run wall to wall and the video model rushes or clips them.
SPEECH_FIT_SHARE = 0.75


def speaking_seconds(texts):
    """Seconds a group of spoken texts takes to play: their words at the
    spoken-word rate plus a breath after each non-empty text."""
    spoken = [t for t in texts if t and str(t).strip()]
    if not spoken:
        return 0.0
    return (sum(count_words(t) for t in spoken) / SPEECH_WORDS_PER_SECOND
            + DIALOGUE_PAUSE_SECONDS * len(spoken))

# A scripted line counts as spoken when a <d> block equals it, contains it, or
# is this similar (tolerates a stray comma or a typo in a verbatim line).
_FUZZY_MATCH_RATIO = 0.92
# Shorter normalized lines are too generic for containment/fuzzy matching
# ("No." would match almost any answer), so they must match exactly.
_MIN_FUZZY_LENGTH = 12

_DIALOGUE_TAG_RE = re.compile(r"<d>(.*?)</d>", re.DOTALL | re.IGNORECASE)
# Bracketed cues, from a language tag ([Urdu], [unclear]) to a narration
# direction ([Ambient Horror Sounds: low wind, distant dog])
_LANGUAGE_TAG_RE = re.compile(r"\[[^\]\n]{1,40}\]")
_BRACKET_CUE_RE = re.compile(r"\[[^\]\n]{1,120}\]")
_QUOTED_LINE_RE = re.compile(r'"([^"\n]+)"')
# "SPEAKER (delivery): line" / "SPEAKER: \"line\"" / "NARRATOR (voice-over): ..."
_SPEAKER_LINE_RE = re.compile(r"^\s*([^:(\n]{1,60}?)\s*(?:\(([^)\n]*)\))?\s*:\s*(.+)$", re.DOTALL)
# Cue ending right before a quoted screenplay line, and the narrator's variant
_SPEECH_CUE_RE = re.compile(r"[^\s:][^:\n]{0,60}?:\s*$")
_NARRATOR_CUE_RE = re.compile(r"(?i)(?:^|\W)narrator\s*(?:\([^)\n]*\))?\s*:\s*$")


def count_words(text):
    """Word count of a spoken text: tokens holding at least one letter/digit.

    Bracketed cues (``[Urdu]``, ``[Silence]``, ``[Ambient Horror Sounds: low
    wind]``) are not spoken and do not count.
    """
    if not text:
        return 0
    text = _BRACKET_CUE_RE.sub(" ", str(text))
    return len([w for w in re.split(r"\s+", text) if any(ch.isalnum() for ch in w)])


def normalize_speech(text):
    """Comparison key for spoken text: casefolded letters and digits only.

    Drops ``[Language]`` tags, punctuation, quotes, dashes and whitespace, so a
    verbatim line still matches after a curly quote or a changed comma.
    """
    text = _LANGUAGE_TAG_RE.sub(" ", text or "")
    text = text.casefold()
    text = "".join(ch if ch.isalnum() else " " for ch in text)
    return " ".join(text.split())


def speech_matches(line, spoken):
    """True when `spoken` (a ``<d>`` block's text) carries the scripted `line`."""
    a, b = normalize_speech(line), normalize_speech(spoken)
    if not a:
        return False
    if a == b:
        return True
    if len(a) < _MIN_FUZZY_LENGTH or not b:
        return False
    if a in b:
        return True
    return SequenceMatcher(None, a, b).ratio() >= _FUZZY_MATCH_RATIO


def shot_dialogue(shot):
    """Texts of a shot's ``<d>`` speech blocks, in order."""
    if not isinstance(shot, dict):
        return []
    return [m.strip() for m in _DIALOGUE_TAG_RE.findall(shot.get("video_prompt") or "")]


# A trailing delivery cue at the end of a line ("... intrigue. He says in an
# off-screen voiceover while his lips remain completely closed:") — the span
# after the last sentence boundary that reaches a line-final colon. (Matching
# is leftmost, but the no-terminators span can only bridge the LAST boundary,
# so this always anchors on the cue's opening sentence break.)
_CUE_TAIL_RE = re.compile(r"(?s)(?<=[.!?…])[^.!?…]*:$")


def _strip_cue_tail(text):
    """Cut a trailing cue ("... He says ... closed:") from a line's prose.

    Returns the line up to the last sentence boundary; an empty string when
    the whole line is the cue (no earlier sentence to fall back to).
    """
    match = _CUE_TAIL_RE.search(text)
    if match:
        return text[:match.start()].rstrip()
    return ""


# "(S1)"-style speaker ids — stripped inline (the surrounding prose stays;
# dropping whole sentences over a tag erased real scene content, e.g. camera
# moves that merely mention the Narrator)
_SPEAKER_TAG_RE = re.compile(r"\s*\(\s*[Ss]\s*\d+\s*\)")

# Sentences that are actually ABOUT a voice ("an off-screen adult male voice
# ...; voice: Deep, smooth...", "He says in an off-screen voiceover: ...",
# "The voice of Chi She: deep and raspy."). Once the <d> speech is gone these
# still tell H3 a voice exists — and it will vocalize something — so the
# "No Dialog" strip drops them. A sentence that merely names or describes the
# Narrator visually is kept: prose beats a phantom voice hint.
_VOICE_HINT_RE = re.compile(
    r"\boff[\s-]*screen\b"    # off-screen voice(over) mentions
    r"|\bvoice\s*:\s"         # "...; voice: Deep, smooth, ..."
    r"|\bvoice[- ]?overs?\b"
    r"|\bthe voice of\b",     # the composer's bound-voice lines
    re.IGNORECASE,
)
# The bare word "voice(s)" — removed inline from surviving prose so voice
# descriptors ("deep, smooth, suspenseful male voice, measured pace") stop
# nudging H3 toward vocalizing. "voice-timbre" (the <Audio> reference lines)
# is protected by the hyphen guards.
_BARE_VOICE_RE = re.compile(r"(?<![\w-])voices?(?![-\w])", re.IGNORECASE)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def _drop_voice_sentences(line):
    """Remove voice-defining sentences from a line of prompt prose."""
    kept = [s for s in _SENTENCE_SPLIT_RE.split(line)
            if not _VOICE_HINT_RE.search(s)]
    return " ".join(kept).strip()


def strip_speech_tags(text):
    """Remove every ``<d>...</d>`` speech block from a prompt.

    Used by the "No Dialog" video option: MiniMax H3 speaks each ``<d>``
    block on the clip, so stripping them keeps the render silent and lets
    the user's own generated/uploaded dialogue audio carry the speech.
    A no-op for prompts without speech blocks.

    Also removed, because they still tell H3 a voice exists: delivery cues
    that introduced a block ("He says in an off-screen voiceover while his
    lips remain completely closed:") and voice-defining sentences ("an
    off-screen adult male voice ...; voice: Deep, smooth...", "The voice of
    ..."). ``(S1)``-style speaker-id tags are stripped inline while the
    prose around them survives. A cue is only recognised when directly
    adjacent to a ``<d>`` block, so section labels ("Camera:", "Audio:",
    "overall_soundscape:") are never touched. When the block shared its
    line with other prose (the composed r2v prompt keeps a whole
    description on one line), only the trailing cue fragment is cut — the
    prose survives.
    """
    if not text:
        return text or ""
    original = str(text)
    # Empty every block (DOTALL spans multi-line ones) but keep the newlines
    # the blocks occupied, so the per-line bookkeeping below stays aligned
    emptied = _DIALOGUE_TAG_RE.sub(lambda m: "\n" * m.group(0).count("\n"), original)
    lines = original.splitlines()
    cleaned_lines = emptied.splitlines()
    while len(cleaned_lines) < len(lines):
        cleaned_lines.append("")

    # Which original lines were part of a <d> block (multi-line blocks count
    # every line they span)
    part_of_block = []
    depth = 0
    for line in lines:
        opens = len(re.findall(r"<d>", line, re.IGNORECASE))
        closes = len(re.findall(r"</d>", line, re.IGNORECASE))
        part_of_block.append(bool(depth or opens or closes))
        depth = (depth + opens - closes) % 2

    def _next_line_has_dialogue(idx):
        """True when the next non-blank line carried a ``<d>`` block."""
        for j in range(idx + 1, len(lines)):
            if lines[j].strip():
                return part_of_block[j]
        return False

    kept = []
    for idx, line in enumerate(lines):
        cleaned = re.sub(r"[ \t]{2,}", " ", cleaned_lines[idx]).strip()
        if not cleaned:
            if part_of_block[idx]:
                # The block occupied this whole line — the line is gone
                continue
            kept.append("")  # preserve blank lines / paragraph breaks
            continue
        # "(S1)"-style speaker ids go, the prose around them stays
        cleaned = re.sub(r"[ \t]{2,}", " ", _SPEAKER_TAG_RE.sub("", cleaned)).strip()
        # Voice-defining sentences still promise H3 a voice — drop them
        # before the cue bookkeeping (this may empty the whole line)
        cleaned = _drop_voice_sentences(cleaned)
        if not cleaned:
            continue
        if cleaned.endswith(":"):
            if part_of_block[idx]:
                # The block shared this line with prose: cut only the cue
                # tail ("... intrigue. He says ... closed:") and keep the
                # prose — the line itself must survive
                cleaned = _strip_cue_tail(cleaned)
                if not cleaned:
                    continue
            elif _next_line_has_dialogue(idx):
                # A standalone cue line introducing the next line's block —
                # drop it with the speech it announces
                continue
        # The bare word "voice" goes too: descriptors inside surviving prose
        # ("deep, smooth, suspenseful male voice, measured pace") still nudge
        # H3 toward vocalizing. Tidy the punctuation the removal leaves.
        cleaned = _BARE_VOICE_RE.sub("", cleaned)
        cleaned = re.sub(r"\s+,", ",", cleaned)
        cleaned = re.sub(r",{2,}", ",", cleaned)
        cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
        kept.append(cleaned)
    stripped = "\n".join(kept)
    stripped = re.sub(r"\n{3,}", "\n\n", stripped)
    return stripped.strip()


def _strip_quotes(text):
    text = (text or "").strip()
    for a, b in (('“', '”'), ('‘', '’'), ('"', '"'), ("'", "'")):
        if len(text) >= 2 and text.startswith(a) and text.endswith(b):
            return text[1:-1].strip()
    return text


def _split_speaker_line(item):
    """(speaker, line, delivery) from a ``SPEAKER (delivery): "line"`` string."""
    match = _SPEAKER_LINE_RE.match(item.strip())
    if not match:
        return "", _strip_quotes(item), ""
    return match.group(1).strip(), _strip_quotes(match.group(3)), (match.group(2) or "").strip()


def normalize_dialogue(raw):
    """Well-formed ``[{speaker, line, delivery}]`` from whatever an LLM put in
    a scene's ``dialogue`` field.

    Accepts the object form, ``"SPEAKER (delivery): line"`` strings and a
    prose block of such lines; entries without a line are dropped.
    """
    if isinstance(raw, str):
        raw = [l for l in raw.splitlines() if l.strip()]
    entries = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict):
            line = str(item.get("line") or item.get("text") or item.get("dialogue") or "").strip()
            speaker = str(item.get("speaker") or item.get("character") or item.get("name") or "").strip()
            delivery = str(item.get("delivery") or item.get("direction") or "").strip()
        elif isinstance(item, str):
            speaker, line, delivery = _split_speaker_line(item)
        else:
            continue
        if line:
            entries.append({"speaker": speaker, "line": line, "delivery": delivery})
    return entries


def scene_dialogue(scene):
    """A scene's scripted dialogue entries (empty list when it has none)."""
    return normalize_dialogue(scene.get("dialogue")) if isinstance(scene, dict) else []


def scene_speaking_seconds(scene):
    """Seconds a scene's speech takes to play: every dialogue line (with its
    breath) plus the narrator's voice-over."""
    if not isinstance(scene, dict):
        return 0.0
    return (speaking_seconds([e["line"] for e in scene_dialogue(scene)])
            + count_words(scene.get("narration") or "") / SPEECH_WORDS_PER_SECOND)


def bound_voice_text(char):
    """A character's explicitly bound ``voice.text`` ('' when there is none)."""
    voice = char.get("voice") if isinstance(char, dict) else None
    return str(voice.get("text") or "").strip() if isinstance(voice, dict) else ""


def character_voice(char):
    """A story character's speaking voice: the bound ``voice.text``, else the
    ``voice_type`` the story directors write. Shot prompts copy it verbatim so
    separately generated clips keep the same voice."""
    if not isinstance(char, dict):
        return ""
    return bound_voice_text(char) or str(char.get("voice_type") or "").strip()


def normalize_scene_dialogue(story, force=False):
    """Clean up every scene's ``dialogue`` list in place; returns the total
    number of dialogue lines.

    Scenes that never carried the key are left untouched unless ``force`` —
    dialogue-layer directors (movie screenplays) get an explicit ``[]`` so the
    planner and the UI can rely on the field; narrated story families such as
    documentaries keep their scene shape unchanged.
    """
    if not isinstance(story, dict):
        return 0
    total = 0
    for scene in story.get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        if "dialogue" in scene or force:
            scene["dialogue"] = scene_dialogue(scene)
            total += len(scene["dialogue"])
    return total


def dialogue_word_count(scenes):
    """Total spoken words across the scenes' dialogue."""
    return sum(count_words(e["line"]) for s in scenes or [] for e in scene_dialogue(s))


def format_dialogue(entries, start=1):
    """Numbered ``N. SPEAKER (delivery): "line"`` lines for prompts and logs."""
    out = []
    for i, e in enumerate(entries or [], start):
        head = e.get("speaker") or "SPEAKER"
        if e.get("delivery"):
            head += f" ({e['delivery']})"
        out.append(f'{i}. {head}: "{e["line"]}"')
    return "\n".join(out)


def scripted_lines(text):
    """Dialogue lines of a master script screenplay: the quoted spans a
    ``SPEAKER (delivery):`` cue introduces. Narrator lines and quotes that are
    not speech (a sign, a scare quote) are left out."""
    lines, cued_any = [], False
    for match in _QUOTED_LINE_RE.finditer(text or ""):
        line = match.group(1).strip()
        if count_words(line) < 2:
            continue
        cue = text[text.rfind("\n", 0, match.start()) + 1:match.start()]
        if _NARRATOR_CUE_RE.search(cue):
            continue
        cued = bool(_SPEECH_CUE_RE.search(cue))
        cued_any = cued_any or cued
        lines.append((cued, line))
    # Prose without cues: every non-narrator quote is treated as a spoken line
    return [line for cued, line in lines if cued] if cued_any else [line for _, line in lines]


def missing_dialogue_lines(lines, scenes):
    """Scripted lines that no scene dialogue entry carries (verbatim)."""
    spoken = [e["line"] for s in scenes or [] for e in scene_dialogue(s)]
    return [line for line in lines or [] if not any(speech_matches(line, s) for s in spoken)]


def unplaced_dialogue(scenes, shots):
    """``{scene_id: [entries]}`` for scripted lines missing from the shots.

    A line is placed when a shot of its scene speaks it: one ``<d>`` block
    carries it, or the shot's blocks joined in order do (a line split across
    sub-shots with ``<scenetrans>``).
    """
    said = {}
    for shot in shots or []:
        if not isinstance(shot, dict):
            continue
        blocks = shot_dialogue(shot)
        said.setdefault(str(shot.get("scene_id")), []).extend(
            [normalize_speech(b) for b in blocks] + [normalize_speech(" ".join(blocks))])
    missing = {}
    for scene in scenes or []:
        entries = scene_dialogue(scene)
        if not entries:
            continue
        lost = [e for e in entries
                if not any(speech_matches(e["line"], s) for s in said.get(str(scene.get("scene_id")), []))]
        if lost:
            missing[scene.get("scene_id")] = lost
    return missing
