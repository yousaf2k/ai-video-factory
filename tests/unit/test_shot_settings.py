"""
Unit tests for per-shot user settings (shots_settings.json).

The file is the only home for settings the user authors in the story editor
(first one: `shotbookmark`). It is keyed by shot id, merged onto the shot dicts
by ProjectManager._load_shots and stripped again by _save_shots, so a
full-list PUT can never copy a merged setting back into shots.json.

Covers:
- bookmark / un-bookmark round trip, lazy file creation and removal
- settings follow the shot id across reorders, not the index
- merged settings never leak into shots.json
- settings of removed shots are dropped on delete and on (re-)planning,
  including the sequential 'shot_001' ids the ASMR planner re-issues
- unknown settings are ignored; a corrupt file never blocks loading shots
- the REST endpoint resolves by id or index and returns 404 for unknown shots
"""
import asyncio
import json
import os
import sys

import pytest

project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from core.project_manager import ProjectManager

PID = "proj_settings"


@pytest.fixture
def pm(tmp_path):
    return ProjectManager(str(tmp_path))


@pytest.fixture
def project(pm, tmp_path):
    """Project with three shots carrying fixed ids; returns (pm, dir, shots)."""
    pm.create_project("test idea", project_id=PID)
    pdir = os.path.join(str(tmp_path), PID)
    shots = [
        {"id": "aaaa1111", "index": 1, "image_prompt": "one", "motion_prompt": "m", "camera": "static"},
        {"id": "bbbb2222", "index": 2, "image_prompt": "two", "motion_prompt": "m", "camera": "pan"},
        {"id": "cccc3333", "index": 3, "image_prompt": "three", "motion_prompt": "m", "camera": "tilt"},
    ]
    _write_shots_file(pdir, shots)
    return pm, pdir, shots


def _settings_path(pdir):
    return os.path.join(pdir, "shots_settings.json")


def _read_settings(pdir):
    with open(_settings_path(pdir), encoding="utf-8") as f:
        return json.load(f)


def _write_settings(pdir, data):
    with open(_settings_path(pdir), "w", encoding="utf-8") as f:
        json.dump(data, f)


def _read_shots_file(pdir):
    with open(os.path.join(pdir, "shots.json"), encoding="utf-8") as f:
        return json.load(f)


def _write_shots_file(pdir, shots):
    with open(os.path.join(pdir, "shots.json"), "w", encoding="utf-8") as f:
        json.dump(shots, f)


def _bookmark_flags(pm):
    """{shot_id: shotbookmark} as the API would serve it (None = not stored)."""
    return {s["id"]: s.get("shotbookmark") for s in pm.get_shots(PID)}


def _raise(*_args, **_kwargs):
    raise OSError("disk")


# --- bookmark round trip -----------------------------------------------------

def test_no_settings_file_means_no_settings_keys(project):
    pm, pdir, _ = project
    assert not os.path.exists(_settings_path(pdir))
    assert set(_bookmark_flags(pm).values()) == {None}


def test_bookmark_creates_file_keyed_by_shot_id(project):
    pm, pdir, _ = project
    result = pm.update_shot_settings_safely(PID, shot_id="bbbb2222", settings={"shotbookmark": True})

    assert result == {"shotbookmark": True}
    assert _read_settings(pdir) == {"bbbb2222": {"shotbookmark": True}}
    assert _bookmark_flags(pm) == {"aaaa1111": None, "bbbb2222": True, "cccc3333": None}


def test_bookmark_is_never_written_to_shots_json(project):
    pm, pdir, _ = project
    pm.update_shot_settings_safely(PID, shot_id="bbbb2222", settings={"shotbookmark": True})

    assert all("shotbookmark" not in s for s in _read_shots_file(pdir))


def test_unbookmark_removes_entry_and_empty_file(project):
    pm, pdir, _ = project
    pm.update_shot_settings_safely(PID, shot_id="bbbb2222", settings={"shotbookmark": True})
    result = pm.update_shot_settings_safely(PID, shot_id="bbbb2222", settings={"shotbookmark": False})

    assert result == {}
    assert not os.path.exists(_settings_path(pdir))
    assert set(_bookmark_flags(pm).values()) == {None}


def test_unbookmark_keeps_other_shots_entries(project):
    pm, pdir, _ = project
    pm.update_shot_settings_safely(PID, shot_id="bbbb2222", settings={"shotbookmark": True})
    pm.update_shot_settings_safely(PID, shot_id="cccc3333", settings={"shotbookmark": True})
    pm.update_shot_settings_safely(PID, shot_id="bbbb2222", settings={"shotbookmark": False})

    assert _read_settings(pdir) == {"cccc3333": {"shotbookmark": True}}


def test_update_without_values_keeps_stored_settings(project):
    pm, pdir, _ = project
    pm.update_shot_settings_safely(PID, shot_id="bbbb2222", settings={"shotbookmark": True})

    result = pm.update_shot_settings_safely(PID, shot_id="bbbb2222", settings={"shotbookmark": None})

    assert result == {"shotbookmark": True}
    assert _read_settings(pdir) == {"bbbb2222": {"shotbookmark": True}}


def test_unknown_shot_returns_none(project):
    pm, pdir, _ = project
    assert pm.update_shot_settings_safely(PID, shot_id="zzzz9999", settings={"shotbookmark": True}) is None
    assert not os.path.exists(_settings_path(pdir))


# --- identity: settings follow the id, not the index -------------------------

def test_settings_follow_shot_id_across_reorder(project):
    pm, pdir, shots = project
    pm.update_shot_settings_safely(PID, shot_id="bbbb2222", settings={"shotbookmark": True})

    # Swap the first two shots and renumber, as the editor's reorder does
    reordered = [dict(shots[1], index=1), dict(shots[0], index=2), dict(shots[2])]
    pm.update_shots_safely(PID, lambda current: current.__setitem__(slice(None), reordered))

    assert _bookmark_flags(pm) == {"bbbb2222": True, "aaaa1111": None, "cccc3333": None}


def test_merged_settings_do_not_leak_back_through_full_list_save(project):
    """The editor PUTs its whole snapshot (merged settings included) on reorder."""
    pm, pdir, _ = project
    pm.update_shot_settings_safely(PID, shot_id="bbbb2222", settings={"shotbookmark": True})

    snapshot = pm.get_shots(PID)          # carries shotbookmark on bbbb2222
    snapshot[0]["shotbookmark"] = True    # a client-side change must NOT persist either
    snapshot[2]["shotbookmark"] = True
    pm.update_shots_safely(PID, lambda current: current.__setitem__(slice(None), snapshot))

    assert all("shotbookmark" not in s for s in _read_shots_file(pdir))
    assert _read_settings(pdir) == {"bbbb2222": {"shotbookmark": True}}
    assert _bookmark_flags(pm) == {"aaaa1111": None, "bbbb2222": True, "cccc3333": None}


def test_shot_without_id_gets_one_so_settings_stick(project):
    pm, pdir, shots = project
    shots[1].pop("id")
    _write_shots_file(pdir, shots)

    pm.update_shot_settings_safely(PID, shot_id="2", shot_index=2, settings={"shotbookmark": True})

    stored = _read_shots_file(pdir)
    assert stored[1].get("id"), "an id-less shot must be assigned one when first given settings"
    assert _read_settings(pdir) == {stored[1]["id"]: {"shotbookmark": True}}
    assert _bookmark_flags(pm)[stored[1]["id"]] is True


def test_numeric_shot_id_wins_over_index(project):
    pm, pdir, shots = project
    shots[2]["id"] = "1"   # third shot's id collides with the first shot's index
    _write_shots_file(pdir, shots)

    pm.update_shot_settings_safely(PID, shot_id="1", shot_index=1, settings={"shotbookmark": True})

    assert _read_settings(pdir) == {"1": {"shotbookmark": True}}


# --- settings of removed shots ----------------------------------------------

def test_deleting_a_shot_drops_its_settings(project):
    pm, pdir, shots = project
    pm.update_shot_settings_safely(PID, shot_id="bbbb2222", settings={"shotbookmark": True})

    pm.update_shots_safely(PID, lambda current: current.__setitem__(slice(None), [shots[0], shots[2]]))

    assert not os.path.exists(_settings_path(pdir))


def test_replan_does_not_hand_settings_to_a_reused_sequential_id(project):
    """ASMR shots are numbered 'shot_001', 'shot_002'... — a re-planned
    shot_001 is a different shot and must not inherit the old bookmark."""
    pm, pdir, _ = project
    _write_shots_file(pdir, [
        {"id": "shot_001", "index": 1, "image_prompt": "old", "motion_prompt": "m"},
        {"id": "shot_002", "index": 2, "image_prompt": "old", "motion_prompt": "m"},
    ])
    pm.update_shot_settings_safely(PID, shot_id="shot_001", settings={"shotbookmark": True})

    pm.save_shots(PID, [{"id": "shot_001", "index": 1, "image_prompt": "new", "motion_prompt": "m"}])

    assert not os.path.exists(_settings_path(pdir))
    assert set(_bookmark_flags(pm).values()) == {None}


def test_scene_replan_keeps_settings_of_surviving_shots(project):
    """Mirrors GenerationService.replan_shots for one scene: the other scenes'
    shots are the loaded (merged) dicts, the re-planned scene gets new shots."""
    pm, pdir, _ = project
    pm.update_shot_settings_safely(PID, shot_id="cccc3333", settings={"shotbookmark": True})

    existing = pm.get_shots(PID)
    kept = [s for s in existing if s["id"] != "bbbb2222"]
    replanned = kept[:1] + [{"id": "dddd4444", "image_prompt": "new", "motion_prompt": "m"}] + kept[1:]
    pm.save_shots(PID, replanned)

    assert _read_settings(pdir) == {"cccc3333": {"shotbookmark": True}}
    assert _bookmark_flags(pm)["cccc3333"] is True


def test_full_list_rewrite_of_loaded_shots_keeps_settings(project):
    """Pipeline pattern: shots = get_shots(); save_shots(shots)."""
    pm, pdir, _ = project
    pm.update_shot_settings_safely(PID, shot_id="aaaa1111", settings={"shotbookmark": True})

    pm.save_shots(PID, pm.get_shots(PID))

    assert _read_settings(pdir) == {"aaaa1111": {"shotbookmark": True}}
    assert all("shotbookmark" not in s for s in _read_shots_file(pdir))


def test_update_drops_entries_left_over_from_removed_shots(project):
    pm, pdir, _ = project
    _write_settings(pdir, {"aaaa1111": {"shotbookmark": True}, "gone0000": {"shotbookmark": True}})

    pm.update_shot_settings_safely(PID, shot_id="cccc3333", settings={"shotbookmark": True})

    assert _read_settings(pdir) == {"aaaa1111": {"shotbookmark": True}, "cccc3333": {"shotbookmark": True}}


@pytest.mark.parametrize("removed_by", ["replan", "delete"])
def test_settings_sync_failure_never_fails_the_shots_write(project, monkeypatch, removed_by):
    pm, pdir, shots = project
    _write_settings(pdir, {"bbbb2222": {"shotbookmark": True}})
    monkeypatch.setattr(ProjectManager, "_write_shot_settings", _raise)

    if removed_by == "replan":
        pm.save_shots(PID, [shots[0]])
    else:
        pm.update_shots_safely(PID, lambda current: current.__setitem__(slice(None), [shots[0]]))

    assert [s["id"] for s in pm.get_shots(PID)] == ["aaaa1111"]


# --- robustness --------------------------------------------------------------

def test_unknown_settings_are_ignored_on_read_and_write(project):
    pm, pdir, _ = project
    _write_settings(pdir, {"bbbb2222": {"shotbookmark": True, "typo_field": 1}, "not_a_dict": 7})

    pm.update_shot_settings_safely(
        PID, shot_id="bbbb2222", settings={"shotbookmark": True, "unknown": "x"})

    shot = pm.get_shots(PID)[1]
    assert shot["shotbookmark"] is True
    assert "typo_field" not in shot and "unknown" not in shot
    assert _read_settings(pdir) == {"bbbb2222": {"shotbookmark": True}}


def test_corrupt_settings_file_does_not_block_loading_shots(project):
    pm, pdir, _ = project
    with open(_settings_path(pdir), "w", encoding="utf-8") as f:
        f.write("{not json")

    shots = pm.get_shots(PID)
    assert len(shots) == 3
    assert all("shotbookmark" not in s for s in shots)


def test_non_dict_settings_file_is_treated_as_empty(project):
    pm, pdir, _ = project
    _write_settings(pdir, ["not", "a", "table"])

    assert set(_bookmark_flags(pm).values()) == {None}


def test_settings_survive_a_pipeline_round_trip(project):
    """Pipeline pattern: read shots, record a result, write them back."""
    pm, pdir, _ = project
    pm.update_shot_settings_safely(PID, shot_id="aaaa1111", settings={"shotbookmark": True})

    pm.mark_image_generated(PID, 1, os.path.join(pdir, "images", "shot_001.png"), shot_id="aaaa1111")

    stored = _read_shots_file(pdir)
    assert stored[0]["image_generated"] is True
    assert all("shotbookmark" not in s for s in stored)
    assert _read_settings(pdir) == {"aaaa1111": {"shotbookmark": True}}


# --- REST endpoint -----------------------------------------------------------

@pytest.fixture
def shots_api(project):
    from web_ui.backend.api import shots as shots_module
    from web_ui.backend.services.project_service import ProjectService

    # Bypass ProjectService.__init__: it would point the service at the real
    # output/projects directory instead of the test's temporary one
    service = ProjectService.__new__(ProjectService)
    service.project_manager = project[0]
    original = shots_module.project_service
    shots_module.project_service = service
    yield shots_module
    shots_module.project_service = original


def _call(shots_api, shot_id_or_index, **settings):
    from web_ui.backend.models.shot import UpdateShotSettingsRequest

    return asyncio.run(shots_api.update_shot_settings(
        PID, shot_id_or_index, UpdateShotSettingsRequest(**settings)))


def test_endpoint_bookmarks_by_id(shots_api, project):
    response = _call(shots_api, "bbbb2222", shotbookmark=True)

    assert response == {"status": "success", "settings": {"shotbookmark": True}}
    assert _read_settings(project[1]) == {"bbbb2222": {"shotbookmark": True}}
    assert _bookmark_flags(project[0])["bbbb2222"] is True


def test_endpoint_falls_back_to_index(shots_api, project):
    response = _call(shots_api, "3", shotbookmark=True)

    assert response["settings"] == {"shotbookmark": True}
    assert _read_settings(project[1]) == {"cccc3333": {"shotbookmark": True}}


def test_endpoint_unbookmark_reports_empty_settings(shots_api, project):
    _call(shots_api, "bbbb2222", shotbookmark=True)

    assert _call(shots_api, "bbbb2222", shotbookmark=False) == {"status": "success", "settings": {}}
    assert not os.path.exists(_settings_path(project[1]))


def test_endpoint_404_for_unknown_shot(shots_api, project):
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        _call(shots_api, "zzzz9999", shotbookmark=True)
    assert exc.value.status_code == 404
    assert not os.path.exists(_settings_path(project[1]))


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
