"""Start a clip on the last frame of the clip before it.

A shot flagged ``continues_from_previous`` is the same camera take carried on
into a new clip. Its opening frame is therefore already known: it is the last
frame of the previous clip. i2v projects use that frame as the first-frame
image, r2v projects attach it as one more ``<Picture N>`` that is declared the
first frame of [Shot 1]. Every other shot is a cut, and is staged by its prompt
(see `core.staging`).
"""
import logging
import os
import re
import shutil
import subprocess

logger = logging.getLogger(__name__)


def previous_shot(shot, shots):
    """The clip a continuing shot picks up from, or None.

    None as well when the shot is a cut, opens its scene, or belongs to a
    first/last-frame (FLFI2V) project, which carries its own frames.
    """
    if not shot.get("continues_from_previous") or shot.get("is_flfi2v"):
        return None
    for i, candidate in enumerate(shots or []):
        same = (candidate.get("id") == shot.get("id") if shot.get("id")
                else candidate.get("index") == shot.get("index"))
        if not same:
            continue
        previous = shots[i - 1] if i > 0 else None
        if previous and str(previous.get("scene_id")) == str(shot.get("scene_id")):
            return previous
        return None
    return None


def extract_last_frame(video_path, output_path):
    """Save a video's final frame as an image. Returns the path, or None."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        logger.warning("ffmpeg not found on PATH; cannot continue from the previous clip")
        return None
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    # -update 1 keeps overwriting the image, so the last decoded frame stays
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-sseof", "-1", "-i", video_path,
           "-an", "-update", "1", output_path]
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        logger.warning(f"Last-frame extraction failed for {video_path}: {e}")
        return None
    if result.returncode != 0 or not os.path.isfile(output_path):
        logger.warning(f"Last-frame extraction failed for {video_path}: "
                       f"{result.stderr.decode(errors='ignore')[:300]}")
        return None
    return output_path


def anchor_first_frame(prompt, picture_number):
    """Declare ``<Picture N>`` the first frame of a full-reference prompt.

    Follows the MiniMax H3 reference guide: a standalone picture definition,
    the ``keyframe completion`` task type, a retention line, and a citation
    where [Shot 1] starts.
    """
    if not prompt or "detailed_description:" not in prompt:
        return prompt
    label = f"<Picture {picture_number}>"
    prompt = re.sub(r"\[reference generation(?:\s*\+\s*video continuation)?\]",
                    "[reference generation + keyframe completion]", prompt, count=1)

    def add_line(text, section, line):
        """Append a line at the end of a section's block."""
        match = re.search(rf"{section}:.*?(?=\n\s*\n|\Z)", text, re.DOTALL)
        if not match:
            return text
        return f"{text[:match.end()].rstrip()}\n{line}{text[match.end():]}"

    prompt = add_line(prompt, "subject_definitions",
                      f"{label} is the first frame of [Shot 1], the exact moment the previous clip ended.")
    prompt = add_line(prompt, "retention_analysis",
                      f"{label} ([Shot 1] first frame): fully_preserved - positions, poses, "
                      f"facing directions, framing and lighting carry on unchanged.")
    body = prompt.find("detailed_description:")
    at = prompt.find("[Shot 1]", body)
    if at >= 0:
        at += len("[Shot 1]")
        prompt = (f"{prompt[:at]} The shot starts on {label} and continues its motion "
                  f"without a cut. {prompt[at:].lstrip(' ')}")
    return prompt
