"""
Character voice references — Drama3 voice cloning pipeline.

Every character (and the voice-only Narrator) can carry a voice reference: a
short clip either generated as a "test voice" (Drama3 invents a voice shaped by
the character's `voice_type` and a sticky seed) or uploaded by the user. The
clip is then encoded once into a reusable Drama3 voice file on the ComfyUI
server (`output/drama3_voices/`), so every dialogue and narration render speaks
with the same cloned voice via Drama3LoadVoice slots.

Workflows live in `workflow/voice/` (node IDs configured in
`config.VOICE_REFERENCE_WORKFLOWS`):

- `drama3_voice_test.json`  — one run produces the test clip AND the encoded
  voice: Drama3Generate ([voice_test_text]) → Drama3Decode → SaveAudioAdvanced
  ([audio_out]) and → Drama3EncodeVoice ([voice_transcript]) → Drama3SaveVoice
  ([voice_save]). The transcript is the cue-free sample text, so no ASR pass.
- `drama3_voice_encode.json` — for uploaded clips with unknown words:
  Drama3LoadReferenceAudio ([ref_audio_in]) → Qwen3-ASR → Drama3EncodeVoice →
  Drama3SaveVoice.
- `drama3_dialogue.json` — multi-speaker dialogue TTS with per-speaker
  Drama3LoadVoice slots ([voice_slot_N]); unused slots are pruned at run time.

See `core/dialogue_audio.py` for the dialogue generation that consumes the
encoded voices.
"""

import json
import os
import re

import config
from core.logger_config import get_logger

logger = get_logger(__name__)

# Reuse the narration TTS plumbing (submit/wait/output copy). ComfyUI calls
# stay function-level so the module imports cleanly without a running server.


def _strip_delivery_cues(text):
    """Remove [delivery] style bracket cues the voice must not speak."""
    from core.narration_generator import _strip_bracket_tags
    return _strip_bracket_tags(text)


def sanitize_voice_name(name):
    """Character display name → safe Drama3 voice file prefix."""
    slug = re.sub(r"[^a-z0-9]+", "_", (name or "").lower()).strip("_")
    return f"char_{slug or 'unnamed'}"


def ensure_narrator_character(story):
    """Ensure the story carries a voice-only Narrator character.

    Appends `{"name": "Narrator", "voice_only": True}` when the story has no
    voice-only character yet (append-only, so existing character indices stay
    valid). Returns True when a Narrator was added.
    """
    if not isinstance(story, dict):
        return False
    characters = story.get("characters")
    if not isinstance(characters, list):
        characters = []
        story["characters"] = characters
    for char in characters:
        if isinstance(char, dict) and char.get("voice_only"):
            return False
    characters.append({
        "name": "Narrator",
        "voice_only": True,
        "voice_type": story.get("narrator_voice_type") or "",
    })
    return True


def find_voice_only_character(story):
    """Return the story's voice-only (Narrator) character dict, or None."""
    for char in (story.get("characters") or []):
        if isinstance(char, dict) and char.get("voice_only"):
            return char
    return None


def _next_voice_version(voices_dir, character_index):
    """Next version number for `voice_{idx:03d}_*.mp3` clips on disk."""
    import glob
    pattern = os.path.join(voices_dir, f"voice_{character_index:03d}_*.*")
    versions = []
    for f in glob.glob(pattern):
        try:
            versions.append(int(os.path.basename(f).split("_")[-1].split(".")[0]))
        except (ValueError, IndexError):
            continue
    return (max(versions) + 1) if versions else 1


def _load_voice_workflow(kind):
    """Load a workflow JSON from config.VOICE_REFERENCE_WORKFLOWS[kind]."""
    workflow_config = config.VOICE_REFERENCE_WORKFLOWS.get(kind)
    if not workflow_config:
        raise ValueError(f"Voice reference workflow '{kind}' not configured")
    workflow_path = workflow_config.get("workflow_path")
    if not workflow_path or not os.path.exists(workflow_path):
        raise ValueError(f"Voice reference workflow file missing: {workflow_path}")
    with open(workflow_path, "r", encoding="utf-8") as f:
        return json.load(f), workflow_config


def _inject_text(workflow, node_id, text):
    """Inject text into a node's string input (same key order as narration,
    plus Drama3EncodeVoice's `transcript` input for the voice-test workflow)."""
    if node_id and node_id in workflow:
        node_inputs = workflow[node_id].get("inputs", {})
        for key in ("text", "string", "value", "text_input", "transcript"):
            if key in node_inputs:
                workflow[node_id]["inputs"][key] = text
                return True
    return False


def _find_saved_voice_file(prompt_id, expected_prefix):
    """Locate the Drama3 voice file Drama3SaveVoice wrote for this prompt.

    Scans the raw history outputs of the prompt for any string ending in
    `.safetensors` that contains the expected prefix. Falls back to the
    deterministic first-save name (`{prefix}_00001_.safetensors`) when the
    node reports no filename.
    """
    from core.comfy_client import http_session, current_server

    fallback = f"{expected_prefix}_00001_.safetensors"

    def _scan(value):
        found = []
        if isinstance(value, str):
            if value.endswith(".safetensors") and expected_prefix in os.path.basename(value):
                found.append(os.path.basename(value))
        elif isinstance(value, dict):
            for v in value.values():
                found.extend(_scan(v))
        elif isinstance(value, list):
            for v in value:
                found.extend(_scan(v))
        return found

    try:
        base_url = current_server().url
        response = http_session.get(f"{base_url}/history/{prompt_id}", timeout=10)
        if response.status_code == 200:
            history = response.json()
            prompt_data = history.get(prompt_id, {})
            for match in _scan(prompt_data.get("outputs", {})):
                return match
    except Exception as e:
        logger.warning(f"Could not scan history for saved Drama3 voice: {e}")

    logger.info(f"Drama3SaveVoice reported no filename; assuming first save '{fallback}'")
    return fallback


def generate_character_voice(project_id, character_index, sample_text=None, seed=None):
    """Generate a test voice clip for a character and encode it as a Drama3 voice.

    One Drama3 run: the sample line is spoken (voice invented, shaped by the
    character's `voice_type` Direction note and the seed), saved as the
    character's reference clip, then encoded into a reusable Drama3 voice file.

    Args:
        project_id: Project identifier
        character_index: Index into story.json `characters`
        sample_text: Optional override for the spoken sample line
            (delivery cues in brackets are allowed; they are stripped from the
            encoding transcript)
        seed: Drama3 seed (None = keep the character's `voice_seed` when set,
            else roll fresh via the workflow's baked seed)

    Returns:
        {"status": "success", "voice_ref_path", "drama3_voice", "version"}
        or {"status": "error", "message"}
    """
    from core.project_manager import ProjectManager

    try:
        project_mgr = ProjectManager()
        project_dir = project_mgr.get_project_dir(project_id)
        story_path = os.path.join(project_dir, "story.json")
        with open(story_path, "r", encoding="utf-8") as f:
            story = json.load(f)

        characters = story.get("characters", [])
        if not isinstance(characters, list) or character_index < 0 or character_index >= len(characters):
            return {"status": "error", "message": f"Character index {character_index} not found in story"}
        character = characters[character_index]
        name = character.get("name", f"Character {character_index}")
        voice_type = (character.get("voice_type") or "").strip()

        # The sample line: the voice description rides in square brackets —
        # Drama3's cue syntax — shaping the invented voice; brackets are
        # never spoken, so the encoding transcript is the cue-free line
        line = (sample_text or "").strip() or (
            f"This is my voice. I will speak every line written for me, "
            f"in any mood the scene demands. Listen closely — this is the "
            f"voice you will hear throughout the film."
        )
        spoken_text = f"[{voice_type}] {line}" if voice_type else line
        transcript = _strip_delivery_cues(spoken_text)

        workflow, workflow_config = _load_voice_workflow("test")
        _inject_text(workflow, workflow_config.get("text_node_id"), spoken_text)
        _inject_text(workflow, workflow_config.get("transcript_node_id"), transcript)
        if seed is None:
            seed = character.get("voice_seed")
        if seed is not None:
            from core.workflow_loader import inject_seed
            inject_seed(workflow, workflow_config.get("seed_node_id"), seed)

        voice_prefix = sanitize_voice_name(name)
        save_node_id = workflow_config.get("voice_save_node_id")
        if save_node_id and save_node_id in workflow:
            workflow[save_node_id]["inputs"]["name"] = voice_prefix

        from core.comfy_client import (
            submit, wait_for_prompt_completion, get_output_file_path
        )
        result = submit(workflow)
        prompt_id = result.get("prompt_id")
        if not prompt_id:
            return {"status": "error", "message": "No prompt_id returned from ComfyUI"}

        wait_result = wait_for_prompt_completion(prompt_id, timeout=600)
        if not wait_result.get("success"):
            return {"status": "error",
                    "message": f"Voice generation failed: {wait_result.get('error', 'Unknown error')}"}

        # 1. The reference clip (audio output of [audio_out])
        audio_outputs = [o for o in wait_result.get("outputs", []) if o.get("type") == "audio"]
        if not audio_outputs:
            return {"status": "error", "message": "Voice workflow produced no audio output"}
        audio_info = audio_outputs[0]
        full_source = get_output_file_path(
            audio_info.get("filename", ""),
            subfolder=audio_info.get("subfolder"),
            file_type="audio")

        # 2. The encoded Drama3 voice file name
        drama3_voice = _find_saved_voice_file(prompt_id, voice_prefix)

        # Persist: clip into the project's voices/ dir, voice name into story
        import shutil
        voices_dir = project_mgr.get_voices_dir(project_id)
        os.makedirs(voices_dir, exist_ok=True)
        version = _next_voice_version(voices_dir, character_index)
        filename = f"voice_{character_index:03d}_{version:03d}.mp3"
        clip_path = os.path.join(voices_dir, filename)
        shutil.copy2(full_source, clip_path)
        rel_path = f"voices/{filename}"

        def set_character_voice(story_data):
            chars = story_data.get("characters", [])
            if not isinstance(chars, list) or character_index >= len(chars):
                raise ValueError(f"Character index {character_index} not found in story")
            target = chars[character_index]
            target["voice_reference_path"] = rel_path
            target["drama3_voice"] = drama3_voice
            if seed is not None:
                target["voice_seed"] = seed

        project_mgr.update_story_safely(project_id, set_character_voice)

        logger.info(f"Character '{name}' voice ready: clip {rel_path}, Drama3 voice {drama3_voice}")
        return {
            "status": "success",
            "voice_ref_path": rel_path,
            "drama3_voice": drama3_voice,
            "version": version,
        }
    except Exception as e:
        logger.error(f"Error generating voice for character {character_index}: {e}")
        import traceback
        traceback.print_exc()
        return {"status": "error", "message": str(e)}


def encode_voice_reference(project_id, character_index, clip_path, voice_name=None):
    """Encode an existing (usually uploaded) voice reference clip as a Drama3 voice.

    Runs the `drama3_voice_encode` workflow: the clip is placed in the ComfyUI
    server's input dir, Qwen3-ASR transcribes it, Drama3EncodeVoice + SaveVoice
    store it under a character-derived name.

    Returns:
        {"status": "success", "drama3_voice"} or {"status": "error", "message"}
    """
    from core.project_manager import ProjectManager

    try:
        project_mgr = ProjectManager()
        project_dir = project_mgr.get_project_dir(project_id)
        story_path = os.path.join(project_dir, "story.json")
        with open(story_path, "r", encoding="utf-8") as f:
            story = json.load(f)
        characters = story.get("characters", [])
        if not isinstance(characters, list) or character_index < 0 or character_index >= len(characters):
            return {"status": "error", "message": f"Character index {character_index} not found in story"}
        name = characters[character_index].get("name", f"Character {character_index}")

        abs_clip = config.resolve_path(clip_path)
        if not os.path.exists(abs_clip):
            return {"status": "error", "message": f"Voice clip not found: {clip_path}"}

        workflow, workflow_config = _load_voice_workflow("encode")

        from core.comfy_client import prepare_comfyui_input_file
        ref_audio_node_id = workflow_config.get("ref_audio_node_id")
        if not ref_audio_node_id or ref_audio_node_id not in workflow:
            return {"status": "error", "message": "Encode workflow has no [ref_audio_in] node"}
        server_path = prepare_comfyui_input_file(abs_clip)
        workflow[ref_audio_node_id]["inputs"]["audio"] = server_path

        voice_prefix = sanitize_voice_name(voice_name or name)
        save_node_id = workflow_config.get("voice_save_node_id")
        if save_node_id and save_node_id in workflow:
            workflow[save_node_id]["inputs"]["name"] = voice_prefix

        from core.comfy_client import submit, wait_for_prompt_completion
        result = submit(workflow)
        prompt_id = result.get("prompt_id")
        if not prompt_id:
            return {"status": "error", "message": "No prompt_id returned from ComfyUI"}

        wait_result = wait_for_prompt_completion(prompt_id, timeout=600)
        if not wait_result.get("success"):
            return {"status": "error",
                    "message": f"Voice encoding failed: {wait_result.get('error', 'Unknown error')}"}

        drama3_voice = _find_saved_voice_file(prompt_id, voice_prefix)

        def set_drama3_voice(story_data):
            chars = story_data.get("characters", [])
            if not isinstance(chars, list) or character_index >= len(chars):
                raise ValueError(f"Character index {character_index} not found in story")
            chars[character_index]["drama3_voice"] = drama3_voice

        project_mgr.update_story_safely(project_id, set_drama3_voice)
        logger.info(f"Character '{name}' Drama3 voice encoded: {drama3_voice}")
        return {"status": "success", "drama3_voice": drama3_voice}
    except Exception as e:
        logger.error(f"Error encoding voice reference for character {character_index}: {e}")
        import traceback
        traceback.print_exc()
        return {"status": "error", "message": str(e)}


def apply_narration_voice_slot(workflow, voice_file):
    """Wire (or prune) the optional narrator voice slot in a TTS workflow.

    Finds the workflow's [voice_in] Drama3LoadVoice node, the Drama3Generate
    input that consumes it, and either injects the encoded voice filename or
    prunes both — an empty combo value would fail server validation, and a
    pruned slot makes Drama3 invent a seed-shaped voice.

    Workflows without a Drama3LoadVoice/[voice_in] node are left untouched.

    Returns:
        {"injected": [...], "pruned": [...]} slot indexes (0 or empty)
    """
    slot_node = None
    for node_id, node in workflow.items():
        if not isinstance(node, dict):
            continue
        title = (node.get("_meta", {}).get("title", "") or "").lower()
        if node.get("class_type") == "Drama3LoadVoice" or "[voice_in]" in title:
            slot_node = node_id
            break
    if not slot_node:
        return {"injected": [], "pruned": []}

    # The generate-node input wired to this slot ("voices.voiceN")
    gen_node_id = gen_key = None
    for node_id, node in workflow.items():
        if not isinstance(node, dict) or not isinstance(node.get("inputs"), dict):
            continue
        for key, val in node["inputs"].items():
            if isinstance(val, list) and len(val) == 2 and str(val[0]) == str(slot_node):
                gen_node_id, gen_key = node_id, key
                break
        if gen_node_id:
            break

    if voice_file:
        workflow[slot_node]["inputs"]["voice"] = voice_file
        # A wired reference only shapes the take when voice_guidance pulls the
        # model toward it — the workflow default (0) lets the voice drift, so
        # wiring a narrator voice also raises guidance (config-overridable)
        gen_inputs = workflow.get(gen_node_id, {}).get("inputs") if gen_node_id else None
        if gen_inputs is not None and "voice_guidance" in gen_inputs:
            gen_inputs["voice_guidance"] = getattr(
                config, "NARRATOR_VOICE_GUIDANCE", 1.0)
        logger.info(f"Narrator voice slot wired: {voice_file} "
                    f"(voice_guidance={gen_inputs.get('voice_guidance') if gen_inputs else 'n/a'})")
        return {"injected": [0], "pruned": []}

    workflow.pop(slot_node, None)
    if gen_node_id and gen_key:
        workflow[gen_node_id]["inputs"].pop(gen_key, None)
        logger.info("Narrator voice slot pruned (model invents the voice)")
    return {"injected": [], "pruned": [0]}


def apply_drama3_voice_slots(workflow, workflow_config, voice_by_slot):
    """Wire character voices into a workflow's Drama3LoadVoice slots.

    Slots listed in `workflow_config["voice_slot_node_ids"]` ({slot: node_id})
    get the given voice filename; slots without a voice are PRUNED — the
    LoadVoice node is removed and the `voices.voiceN` input popped from the
    Drama3Generate node (an empty combo value would fail server validation,
    and an unconnected slot makes Drama3 invent a voice).

    Args:
        workflow: Loaded workflow dict (API format)
        workflow_config: Entry from config.VOICE_REFERENCE_WORKFLOWS /
            config.TTS_WORKFLOWS carrying "voice_slot_node_ids"
        voice_by_slot: {int slot index: Drama3 voice filename}

    Returns:
        {"injected": [...], "pruned": [...]} slot indexes
    """
    slot_cfg = workflow_config.get("voice_slot_node_ids") or {}
    injected, pruned = [], []

    generate_node_id = workflow_config.get("text_node_id")
    if not generate_node_id or generate_node_id not in workflow:
        for node_id, node in workflow.items():
            if isinstance(node, dict) and node.get("class_type") == "Drama3Generate":
                generate_node_id = node_id
                break

    for slot_str, node_id in slot_cfg.items():
        slot = int(slot_str)
        voice_name = voice_by_slot.get(slot)
        gen_input_key = f"voices.voice{slot_str}"
        if generate_node_id and generate_node_id in workflow:
            gen_inputs = workflow[generate_node_id].get("inputs", {})
        else:
            gen_inputs = None

        if voice_name and node_id in workflow:
            workflow[node_id]["inputs"]["voice"] = voice_name
            injected.append(slot)
        else:
            workflow.pop(node_id, None)
            if gen_inputs is not None and gen_input_key in gen_inputs:
                gen_inputs.pop(gen_input_key, None)
            pruned.append(slot)

    return {"injected": injected, "pruned": pruned}
