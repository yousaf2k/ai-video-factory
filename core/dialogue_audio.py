"""
Dialogue audio — generate the spoken dialogue of a scene as audio files.

Movie scenes carry `dialogue: [{speaker, line, delivery}]`. This module renders
those lines to speech, per scene:

- **ComfyUI (Drama3, default)** — the scene's lines are compiled into a drama
  script (`<|speaker:N|>` tags, square-bracket cues carrying each character's
  `voice_type` and the line's `[delivery]`) and rendered by the `drama3_dialogue`
  workflow. Characters with an encoded Drama3 voice
  (`character["drama3_voice"]`) are wired into the workflow's voice slots, so
  every scene speaks with the same cloned voice; speakers without one get a
  seed-shaped invented voice. `output_mode="combined"` renders the whole scene
  in one take ("one take per speaker"); `"per_line"` renders one clip per line
  and stitches them.
- **Edge-TTS (local) / ElevenLabs** — one TTS call per line with the
  speaker's resolved voice (request override → character `tts_voice` →
  `config.TTS_VOICE`), then the clips are stitched into the scene file with
  `DIALOGUE_LINE_GAP` silence between lines.

Files land in the project's `dialogue/` dir:
- combined: `scene_{tag}_{version:03d}.mp3`
- per line: `scene_{tag}_line_{ii:02d}_{version:03d}.mp3`

Story metadata written by the caller (generation_service): `dialogue_path`,
`dialogue_paths`, `dialogue_line_paths`, `dialogue_seed`.
"""

import json
import os
import shutil

import config
from core.logger_config import get_logger
from core.dialogue import scene_dialogue
from core.character_matching import resolve_character_name

logger = get_logger(__name__)

# Drama3 supports up to 16 speaker slots (voices.voice0..15); the shipped
# dialogue workflow wires injectable LoadVoice nodes for the first five —
# further speakers fall back to seed-shaped invented voices.
MAX_SPEAKER_SLOTS = 16

VALID_SPEAKERS_MODES = (
    "one take per line",
    "one take per line, hearing the line before",
    "one take per speaker",
    "together",
)


def resolve_speaker_slots(lines):
    """Map each distinct speaker to a stable Drama3 slot index.

    First-appearance order keeps the mapping deterministic across
    regenerations, so a sticky seed reproduces the same invented voices.
    Returns ({speaker: slot}, [speakers in first-appearance order]).
    """
    slot_by_speaker = {}
    speakers = []
    for entry in lines:
        speaker = (entry.get("speaker") or "").strip() or "Narrator"
        if speaker not in slot_by_speaker and len(slot_by_speaker) < MAX_SPEAKER_SLOTS:
            slot_by_speaker[speaker] = len(slot_by_speaker)
            speakers.append(speaker)
        elif speaker not in slot_by_speaker:
            # Over the slot cap: keep the speaker list complete for the
            # return value, but no slot (invented voice)
            speakers.append(speaker)
    return slot_by_speaker, speakers


def _find_character(speaker, characters):
    """Tolerant cast lookup for a dialogue speaker."""
    if not characters:
        return None
    names = [c.get("name", "") for c in characters if isinstance(c, dict)]
    matched = resolve_character_name(speaker, names)
    if not matched:
        return None
    for char in characters:
        if isinstance(char, dict) and char.get("name", "") == matched:
            return char
    return None


def resolve_line_voice(speaker, voices, characters):
    """Resolve the TTS voice for one speaker (edge-tts / ElevenLabs path).

    Order: request override (`voices` map) → the character's `tts_voice`
    field → the project default (`config.TTS_VOICE`).
    """
    override = (voices or {}).get(speaker)
    if override:
        return override
    char = _find_character(speaker, characters)
    if char and (char.get("tts_voice") or "").strip():
        return char["tts_voice"].strip()
    return getattr(config, "TTS_VOICE", "en-US-AriaNeural")


def build_drama_script(lines, characters, slot_by_speaker=None):
    """Compile scene dialogue lines into a Drama3 multi-speaker script.

    - Each line is prefixed with its `<|speaker:N|>` tag.
    - Acting/voice cues go in **square brackets** at line start (Drama3's
      documented cue syntax — no "Direction:"/"Line:" scaffolding): the first
      line of a speaker carries the character's `voice_type` (free natural
      language — shapes invented voices and documents intent for cloned
      ones), and `delivery` becomes a bracketed acting cue on the line.
      Both present → one combined bracket.

    Returns the script text.
    """
    if slot_by_speaker is None:
        slot_by_speaker, _ = resolve_speaker_slots(lines)

    parts = []
    seen_speakers = set()
    for entry in lines:
        speaker = (entry.get("speaker") or "").strip() or "Narrator"
        line_text = (entry.get("line") or "").strip()
        if not line_text:
            continue
        delivery = (entry.get("delivery") or "").strip()
        slot = slot_by_speaker.get(speaker)

        cues = []
        if speaker not in seen_speakers:
            seen_speakers.add(speaker)
            char = _find_character(speaker, characters)
            voice_type = (char.get("voice_type") or "").strip() if char else ""
            if voice_type:
                cues.append(voice_type)
        if delivery:
            cues.append(delivery)
        cue_prefix = f"[{', '.join(cues)}] " if cues else ""

        speaker_tag = f"<|speaker:{slot}|> " if slot is not None else ""
        parts.append(f"{speaker_tag}{cue_prefix}{line_text}")

    return "\n".join(parts)


def build_single_line_script(entry, slot_by_speaker, characters):
    """Drama script for one line (per-line Drama3 mode / shot-level renders)."""
    return build_drama_script([entry], characters, slot_by_speaker)


def _find_scene(scenes, scene_id):
    """Find a scene by its scene_id label (text compare; scene_id is an
    opaque '1'/'2'/... string for new projects, legacy numbers otherwise)."""
    for scene in scenes or []:
        if isinstance(scene, dict) and str(scene.get('scene_id')) == str(scene_id):
            return scene
    return None


def _next_dialogue_version(dialogue_dir, scene_tag):
    """Next version for the combined file `scene_{tag}_???.mp3`.

    Exactly three digits after the scene tag — deliberately NOT matching the
    `scene_{tag}_line_ii_vvv.mp3` per-line files.
    """
    import glob
    pattern = os.path.join(dialogue_dir, f"scene_{scene_tag}_???.mp3")
    versions = []
    for f in glob.glob(pattern):
        try:
            versions.append(int(os.path.basename(f).split("_")[-1].split(".")[0]))
        except (ValueError, IndexError):
            continue
    return (max(versions) + 1) if versions else 1


def _resolve_speakers_mode(speakers_mode, speaker_count):
    """Resolve the Drama3 `speakers` take mode ("auto" by speaker count)."""
    mode = (speakers_mode or getattr(config, "DIALOGUE_SPEAKERS_MODE", "auto")).strip()
    if mode and mode != "auto":
        if mode not in VALID_SPEAKERS_MODES:
            logger.warning(f"Unknown speakers mode '{mode}'; falling back to auto")
        else:
            return mode
    return "one take per speaker" if speaker_count > 1 else "one take per line"


def _resolve_voice_guidance(voice_guidance):
    if voice_guidance is None:
        return getattr(config, "DIALOGUE_VOICE_GUIDANCE", 1.0)
    return voice_guidance


def _generate_drama3_call(
    drama_text, output_path, workflow_config,
    voice_by_slot=None, speakers_mode="one take per line",
    voice_guidance=1.0, seed=None, timeout=1200
):
    """One Drama3 render: inject script/options/voices, submit, copy the mp3.

    Returns the output path on success, None on failure.
    """
    from core.comfy_client import (
        submit, wait_for_prompt_completion, get_output_file_path
    )
    from core.voice_references import apply_drama3_voice_slots

    try:
        workflow_path = workflow_config.get("workflow_path")
        if not workflow_path or not os.path.exists(workflow_path):
            logger.error(f"Dialogue workflow file missing: {workflow_path}")
            return None
        with open(workflow_path, "r", encoding="utf-8") as f:
            workflow = json.load(f)

        text_node_id = workflow_config.get("text_node_id")
        if text_node_id and text_node_id in workflow:
            node_inputs = workflow[text_node_id].get("inputs", {})
            for key in ("text", "string", "value", "text_input"):
                if key in node_inputs:
                    workflow[text_node_id]["inputs"][key] = drama_text
                    break

        generate_inputs = workflow.get(text_node_id, {}).get("inputs", {})
        if "speakers" in generate_inputs:
            generate_inputs["speakers"] = speakers_mode
        if "voice_guidance" in generate_inputs and voice_guidance is not None:
            generate_inputs["voice_guidance"] = voice_guidance

        slot_result = apply_drama3_voice_slots(workflow, workflow_config, voice_by_slot or {})
        if slot_result["injected"]:
            logger.info(f"Drama3 voice slots injected: {slot_result['injected']}")
        if slot_result["pruned"]:
            logger.info(f"Drama3 voice slots pruned (invented voices): {slot_result['pruned']}")

        if seed is not None:
            from core.workflow_loader import inject_seed
            inject_seed(workflow, workflow_config.get("seed_node_id"), seed)

        from core.workflow_steps import apply_saved_steps
        apply_saved_steps(workflow, workflow_config, 'tts', 'dialogue')

        result = submit(workflow)
        prompt_id = result.get("prompt_id")
        if not prompt_id:
            logger.error("No prompt_id returned from ComfyUI for dialogue render")
            return None

        wait_result = wait_for_prompt_completion(prompt_id, timeout=timeout)
        if not wait_result.get("success"):
            logger.error(f"Dialogue render failed: {wait_result.get('error', 'Unknown error')}")
            return None

        audio_outputs = [o for o in wait_result.get("outputs", []) if o.get("type") == "audio"]
        if not audio_outputs:
            logger.error("Dialogue render produced no audio output")
            return None
        audio_info = audio_outputs[0]
        full_source = get_output_file_path(
            audio_info.get("filename", ""),
            subfolder=audio_info.get("subfolder"),
            file_type="audio")
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        shutil.copy2(full_source, output_path)
        return output_path
    except Exception as e:
        logger.error(f"Drama3 dialogue render failed: {e}")
        import traceback
        traceback.print_exc()
        return None


def _stitch_audio(clip_paths, gap_seconds, output_path):
    """Concatenate audio clips with `gap_seconds` silence between them (ffmpeg).

    Re-encodes to mp3 so clips from different providers (edge-tts, ElevenLabs,
    Drama3) concatenate cleanly. Returns the output path, or None when ffmpeg
    is unavailable or fails.
    """
    if not clip_paths:
        return None
    if len(clip_paths) == 1 and gap_seconds <= 0:
        shutil.copy2(clip_paths[0], output_path)
        return output_path

    import subprocess
    import tempfile

    if shutil.which("ffmpeg") is None:
        logger.error("ffmpeg not found on PATH — cannot stitch dialogue clips")
        return None

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            silence_path = os.path.join(tmp_dir, "gap.mp3")
            gap = max(0.0, float(gap_seconds))
            subprocess.run(
                ["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                 "-t", str(gap), "-c:a", "libmp3lame", "-q:a", "9", silence_path],
                check=True, capture_output=True, timeout=60)

            list_path = os.path.join(tmp_dir, "concat.txt")
            entries = []
            for i, clip in enumerate(clip_paths):
                entries.append(f"file '{os.path.abspath(clip).replace(chr(92), '/')}'")
                if i < len(clip_paths) - 1 and gap > 0:
                    entries.append(f"file '{silence_path.replace(chr(92), '/')}'")
            with open(list_path, "w", encoding="utf-8") as f:
                f.write("\n".join(entries))

            os.makedirs(os.path.dirname(output_path), exist_ok=True)
            subprocess.run(
                ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_path,
                 "-c:a", "libmp3lame", "-q:a", "2", output_path],
                check=True, capture_output=True, timeout=600)
        return output_path
    except Exception as e:
        logger.error(f"Failed to stitch dialogue audio: {e}")
        return None


def _generate_scene_lines_tts(
    lines, characters, voices,
    dialogue_dir, scene_tag, version, tts_method, tts_workflow, seed
):
    """Per-line TTS via narration's dispatcher (edge-tts / ElevenLabs).

    Returns the relative paths of the successfully generated line clips
    (empty when every line failed).
    """
    from core.narration_generator import generate_narration_audio

    successful_rel = []
    for index, entry in enumerate(lines, start=1):
        speaker = (entry.get("speaker") or "").strip() or "Narrator"
        line_text = (entry.get("line") or "").strip()
        if not line_text:
            continue
        voice = resolve_line_voice(speaker, voices, characters)
        line_name = f"scene_{scene_tag}_line_{index:02d}_{version:03d}.mp3"
        line_path = os.path.join(dialogue_dir, line_name)
        # Per-line seed keeps deterministic backends reproducible if one is
        # ever routed here; edge-tts/ElevenLabs ignore it.
        line_seed = (seed + index) if seed is not None else None
        generated = generate_narration_audio(
            line_text, line_path,
            tts_method=tts_method, tts_workflow=tts_workflow,
            voice=voice, seed=line_seed)
        if generated:
            successful_rel.append(f"dialogue/{line_name}")
        else:
            logger.warning(f"Dialogue line {index} ({speaker}) failed to generate")
    return successful_rel


def generate_scene_dialogue(
    project_id, scene_id,
    tts_method=None, tts_workflow=None, voices=None,
    output_mode=None, speakers_mode=None, voice_guidance=None, seed=None
):
    """Generate the dialogue audio for one scene, with versioning.

    Args:
        project_id: Project identifier
        scene_id: The scene's scene_id label from story.json
        tts_method: "comfyui" (Drama3) / "local" (edge-tts) / "elevenlabs";
            None = config.DIALOGUE_TTS_METHOD
        tts_workflow: Voice workflow override key (comfyui; default: the
            "dialogue" entry of config.VOICE_REFERENCE_WORKFLOWS)
        voices: Optional {speaker: voice} overrides (edge-tts/ElevenLabs)
        output_mode: "combined" (default) or "per_line" (line clips + stitched
            scene file)
        speakers_mode: Drama3 take mode; None/"auto" resolves by speaker count
        voice_guidance: Drama3 voice_guidance override
        seed: Sticky Drama3 seed

    Returns:
        {"status": "success", "rel_path", "line_paths", "version", "speakers"}
        or {"status": "error", "message"}
    """
    from core.project_manager import ProjectManager
    from core.scene_ids import scene_file_tag

    try:
        project_mgr = ProjectManager()
        project_dir = project_mgr.get_project_dir(project_id)
        story_path = os.path.join(project_dir, "story.json")
        with open(story_path, "r", encoding="utf-8") as f:
            story = json.load(f)

        scenes = story.get("scenes", [])
        scene = _find_scene(scenes, scene_id)
        if scene is None:
            return {"status": "error", "message": f"Scene {scene_id} not found in story"}

        lines = [dict(entry) for entry in scene_dialogue(scene) if (entry.get("line") or "").strip()]
        if not lines:
            return {"status": "error", "message": f"Scene {scene_id} has no dialogue lines"}

        characters = story.get("characters", []) or []
        tts_method = tts_method or getattr(config, "DIALOGUE_TTS_METHOD", "comfyui")
        output_mode = output_mode or "combined"
        voices = voices or {}
        slot_by_speaker, speakers = resolve_speaker_slots(lines)

        dialogue_dir = project_mgr.get_dialogue_dir(project_id)
        os.makedirs(dialogue_dir, exist_ok=True)
        scene_tag = scene_file_tag(scene_id)
        version = _next_dialogue_version(dialogue_dir, scene_tag)

        combined_name = f"scene_{scene_tag}_{version:03d}.mp3"
        combined_path = os.path.join(dialogue_dir, combined_name)
        rel_path = f"dialogue/{combined_name}"

        if tts_method == "comfyui":
            workflow_key = tts_workflow or "dialogue"
            workflow_config = config.VOICE_REFERENCE_WORKFLOWS.get(workflow_key)
            if not workflow_config:
                return {"status": "error",
                        "message": f"Voice workflow '{workflow_key}' not configured"}

            # Wire each character's encoded Drama3 voice into its slot
            voice_by_slot = {}
            for speaker, slot in slot_by_speaker.items():
                if slot is None or slot >= len(workflow_config.get("voice_slot_node_ids", {})):
                    continue
                char = _find_character(speaker, characters)
                if char and (char.get("drama3_voice") or "").strip():
                    voice_by_slot[slot] = char["drama3_voice"].strip()

            resolved_mode = _resolve_speakers_mode(speakers_mode, len(slot_by_speaker))
            guidance = _resolve_voice_guidance(voice_guidance)

            if output_mode == "per_line":
                line_paths, successful = [], []
                for index, entry in enumerate(lines, start=1):
                    line_name = f"scene_{scene_tag}_line_{index:02d}_{version:03d}.mp3"
                    line_path = os.path.join(dialogue_dir, line_name)
                    drama_text = build_single_line_script(entry, slot_by_speaker, characters)
                    line_seed = (seed + index) if seed is not None else None
                    generated = _generate_drama3_call(
                        drama_text, line_path, workflow_config,
                        voice_by_slot=voice_by_slot,
                        speakers_mode="one take per line",
                        voice_guidance=guidance, seed=line_seed, timeout=600)
                    if generated:
                        line_paths.append(f"dialogue/{line_name}")
                        successful.append(line_path)
                if not successful:
                    return {"status": "error", "message": "All dialogue line renders failed"}
                stitched = _stitch_audio(
                    successful, getattr(config, "DIALOGUE_LINE_GAP", 0.6), combined_path)
                if not stitched:
                    # Keep the line clips, but without a combined file there is
                    # nothing to place in the editor
                    return {"status": "error",
                            "message": "Line clips rendered but stitching failed (ffmpeg?)"}
            else:
                drama_text = build_drama_script(lines, characters, slot_by_speaker)
                generated = _generate_drama3_call(
                    drama_text, combined_path, workflow_config,
                    voice_by_slot=voice_by_slot,
                    speakers_mode=resolved_mode,
                    voice_guidance=guidance, seed=seed, timeout=1200)
                if not generated:
                    return {"status": "error", "message": "Dialogue render failed"}
                line_paths = []
        else:
            # edge-tts / ElevenLabs — one call per line, then stitch
            line_paths = _generate_scene_lines_tts(
                lines, characters, voices,
                dialogue_dir, scene_tag, version, tts_method, tts_workflow, seed)
            if not line_paths:
                return {"status": "error", "message": "All dialogue line TTS calls failed"}
            abs_line_paths = [
                os.path.join(dialogue_dir, os.path.basename(p)) for p in line_paths
            ]
            stitched = _stitch_audio(
                abs_line_paths, getattr(config, "DIALOGUE_LINE_GAP", 0.6), combined_path)
            if not stitched:
                return {"status": "error",
                        "message": "Line clips rendered but stitching failed (ffmpeg?)"}

        logger.info(f"Scene {scene_tag} dialogue audio ready: {rel_path}")
        return {
            "status": "success",
            "rel_path": rel_path,
            "line_paths": line_paths,
            "version": version,
            "speakers": speakers,
        }
    except Exception as e:
        logger.error(f"Error generating dialogue audio for scene {scene_id}: {e}")
        import traceback
        traceback.print_exc()
        return {"status": "error", "message": str(e)}
