"""
Story stages — the shared vocabulary of the staged story flow.

A story is written in stages, each with its own director: the master script,
then the scenes broken down from it, then the shots. The scene stage reads the
master script that was saved before it, so a project records which script text
its scenes were last saved against; when the script is edited or regenerated
afterwards the scenes are out of date until they are generated again.

Pure helpers only (no project files are read or written here), so the storage,
API and model layers can all use them.
"""
import hashlib

# Project metadata keys
SCENE_DIRECTOR_KEY = "scene_director"
MASTER_SCRIPT_DIRECTOR_KEY = "master_script_director"
MASTER_SCRIPT_HASH_KEY = "master_script_hash"

# What the scene director was called before the master script got its own
# director type (``story_agent`` is the older spelling of the two)
LEGACY_SCENE_DIRECTOR_KEYS = ("story_director", "story_agent")


def master_script_hash(text) -> str:
    """Short digest of a master script's text; surrounding whitespace is ignored."""
    return hashlib.sha256(str(text or "").strip().encode("utf-8")).hexdigest()[:16]


def scenes_are_stale(meta, story) -> bool:
    """True when scenes exist but were last saved against a different master script.

    Never true without scenes or without a script. A project saved before the
    staged flow has no recorded hash and counts as up to date.
    """
    if not isinstance(story, dict):
        return False
    script = story.get("master_script")
    if not (story.get("scenes") or []) or not str(script or "").strip():
        return False
    recorded = (meta or {}).get(MASTER_SCRIPT_HASH_KEY)
    return bool(recorded) and recorded != master_script_hash(script)


def normalize_director_keys(meta: dict) -> bool:
    """Move a project's pre-rename director keys to their new names, in place.

    ``story_director`` (and the older ``story_agent``) became ``scene_director``
    when the master script got its own director type. The old keys are removed
    so the new spelling is what gets saved back. Returns True when a key moved.
    """
    if not isinstance(meta, dict):
        return False
    changed = False
    for old_key in LEGACY_SCENE_DIRECTOR_KEYS:
        if old_key in meta:
            if not meta.get(SCENE_DIRECTOR_KEY) and meta.get(old_key):
                meta[SCENE_DIRECTOR_KEY] = meta[old_key]
            del meta[old_key]
            changed = True
    return changed
