"""
Story-stage storage: the master script artifact, staleness tracking and the
legacy director-key migration.

The story is written in stages (master script -> scenes -> shots). A project
records which master script its scenes were last saved against, so editing or
regenerating the script afterwards flags the scenes as out of date instead of
overwriting them.
"""
import json
import os

import pytest

from core.project_manager import ProjectManager
from core.story_stages import master_script_hash, scenes_are_stale, normalize_director_keys


@pytest.fixture
def pm(tmp_path):
    manager = ProjectManager(projects_dir=str(tmp_path / "projects"))
    manager.create_project("a haunted lighthouse", project_id="p1", scene_director="movie/horror")
    return manager


# --- staleness helpers ---

def test_master_script_hash_ignores_surrounding_whitespace():
    assert master_script_hash(" Act one. ") == master_script_hash("Act one.")
    assert master_script_hash("Act one.") != master_script_hash("Act two.")
    assert master_script_hash("") == master_script_hash(None)


def test_scenes_are_stale_requires_scenes_and_a_script_and_a_recorded_hash():
    meta = {"master_script_hash": master_script_hash("old script")}
    # scenes saved against a different script
    assert scenes_are_stale(meta, {"master_script": "new script", "scenes": [{"scene_id": "1"}]})
    # scenes saved against the same script
    assert not scenes_are_stale(meta, {"master_script": "old script", "scenes": [{"scene_id": "1"}]})
    # no scenes, no script, or no recorded hash: never stale
    assert not scenes_are_stale(meta, {"master_script": "new script", "scenes": []})
    assert not scenes_are_stale(meta, {"master_script": "", "scenes": [{"scene_id": "1"}]})
    assert not scenes_are_stale({}, {"master_script": "new script", "scenes": [{"scene_id": "1"}]})


# --- the stage-1 write ---

def test_save_master_script_seeds_a_fresh_story(pm):
    pm.save_master_script("p1", {
        "title": "The Keeper", "style": "gothic", "master_script": "Act one.",
        "master_script_director": "movie/default",
    })
    story = pm.get_story("p1")
    assert story["title"] == "The Keeper"
    assert story["style"] == "gothic"
    assert story["master_script"] == "Act one."
    assert story["scenes"] == []
    meta = pm.load_project("p1")
    assert meta["steps"]["script"] is True
    assert meta["steps"]["story"] is False
    assert meta["master_script_director"] == "movie/default"
    assert not scenes_are_stale(meta, story)


def test_update_master_script_flags_existing_scenes(pm):
    pm.save_master_script("p1", {"title": "T", "style": "s", "master_script": "Act one."})
    pm.save_story("p1", json.dumps({
        "title": "T", "style": "s", "master_script": "Act one.",
        "scenes": [{"scene_id": "1", "narration": "x", "scene_duration": 30}],
    }))
    assert not scenes_are_stale(pm.load_project("p1"), pm.get_story("p1"))

    pm.update_master_script("p1", "Act one, rewritten.")
    assert scenes_are_stale(pm.load_project("p1"), pm.get_story("p1"))


def test_save_story_clears_staleness_against_the_current_script(pm):
    pm.save_master_script("p1", {"title": "T", "style": "s", "master_script": "Act one."})
    pm.save_story("p1", json.dumps({
        "title": "T", "style": "s", "master_script": "Act one.",
        "scenes": [{"scene_id": "1", "narration": "x", "scene_duration": 30}],
    }))
    assert not scenes_are_stale(pm.load_project("p1"), pm.get_story("p1"))


def test_a_new_script_over_existing_scenes_keeps_cast_and_scenes(pm):
    pm.save_story("p1", json.dumps({
        "title": "Old Title", "style": "old", "master_script": "Act one.",
        "characters": [{"name": "Keeper"}],
        "scenes": [{"scene_id": "1", "narration": "x", "scene_duration": 30}],
    }))
    pm.save_master_script("p1", {
        "title": "New Title", "style": "new", "master_script": "Brand new script.",
        "characters": [{"name": "Someone Else"}],
    })
    story = pm.get_story("p1")
    assert story["title"] == "Old Title"          # the scene stage owns the title
    assert story["characters"] == [{"name": "Keeper"}]
    assert len(story["scenes"]) == 1
    assert story["master_script"] == "Brand new script."
    assert scenes_are_stale(pm.load_project("p1"), story)


def test_update_master_script_without_a_story_raises(pm):
    with pytest.raises(FileNotFoundError):
        pm.update_master_script("p1", "text")


# --- the legacy director-key migration ---

def _write_legacy_meta(projects_dir, project_id, key="story_director"):
    os.makedirs(os.path.join(projects_dir, project_id), exist_ok=True)
    meta = {"project_id": project_id, "timestamp": "t", "idea": "i", "started_at": "s",
            "completed": False, key: "movie/horror"}
    with open(os.path.join(projects_dir, project_id, f"{project_id}_meta.json"),
              "w", encoding="utf-8") as f:
        json.dump(meta, f)


def test_read_normalizes_the_legacy_key(pm, tmp_path):
    _write_legacy_meta(pm.projects_dir, "p_legacy")
    meta = pm.load_project("p_legacy")
    assert meta["scene_director"] == "movie/horror"
    assert "story_director" not in meta
    # the new key wins when both are present; the old ones are dropped
    both = {"scene_director": "movie/action", "story_director": "movie/horror"}
    assert normalize_director_keys(both) is True
    assert both["scene_director"] == "movie/action"
    assert "story_director" not in both
    # nothing to move: no change, no new key invented
    clean = {"scene_director": "movie/action"}
    assert normalize_director_keys(clean) is False
    legacy_only = {"story_agent": "movie/old"}
    assert normalize_director_keys(legacy_only) is True
    assert legacy_only["scene_director"] == "movie/old"


def test_sweep_rewrites_old_meta_files_and_is_idempotent(pm):
    _write_legacy_meta(pm.projects_dir, "p_legacy")
    _write_legacy_meta(pm.projects_dir, "p_other", key="story_agent")

    assert pm.migrate_legacy_director_keys() == 2
    for pid in ("p_legacy", "p_other"):
        with open(os.path.join(pm.projects_dir, pid, f"{pid}_meta.json"), encoding="utf-8") as f:
            meta = json.load(f)
        assert meta["scene_director"] == "movie/horror"
        assert "story_director" not in meta and "story_agent" not in meta
    assert pm.migrate_legacy_director_keys() == 0


def test_create_project_accepts_the_deprecated_story_director_kwarg(tmp_path):
    manager = ProjectManager(projects_dir=str(tmp_path / "projects"))
    _, meta = manager.create_project("an idea", project_id="p2", story_director="movie/action")
    assert meta["scene_director"] == "movie/action"
    assert manager.load_project("p2")["scene_director"] == "movie/action"
