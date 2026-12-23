"""
Story-stage HTTP routes and agent tools: generate the master script, read and
edit it, generate the scenes from it — plus the guards that keep the staged
flow away from the single-pass project types.
"""
import json
import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import core.story_engine as story_engine
from web_ui.backend.api import stories as stories_module
from web_ui.backend.api import config_api as config_api_module

PROJECT_ID = "project_stagetest"


class FakeProvider:
    """Sequential LLM stub: pops one canned response per ask() call."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts = []

    def ask(self, prompt, response_format=None, images=None):
        self.prompts.append(prompt)
        return json.dumps(self.responses.pop(0))

    def disable_thinking(self):
        return True


SCRIPT = {"title": "The Keeper", "style": "gothic horror",
          "master_script": "A lighthouse keeper watches a storm.",
          "characters": [{"name": "The Keeper"}]}
SCENES = {"title": "The Keeper", "style": "gothic horror",
          "scenes": [{"scene_id": 0, "narration": "The storm arrives.", "scene_duration": 60}]}


@pytest.fixture
def staged_env(tmp_path, monkeypatch):
    """A movie project in a temp dir with the stage routers mounted."""
    projects_dir = str(tmp_path / "projects")
    os.makedirs(os.path.join(projects_dir, PROJECT_ID), exist_ok=True)
    stories_module.project_manager.projects_dir = projects_dir
    stories_module.project_service.project_manager.projects_dir = projects_dir
    stories_module.project_manager.create_project(
        "a lighthouse keeper", project_id=PROJECT_ID, scene_director="movie/horror")
    stories_module.project_manager.update_meta_safely(
        PROJECT_ID, lambda m: m.update({"project_type": 3}))

    app = FastAPI()
    app.include_router(stories_module.router)
    app.include_router(stories_module.script_router)
    app.include_router(stories_module.scenes_router)
    app.include_router(config_api_module.router)
    return TestClient(app), projects_dir


def _meta(projects_dir):
    with open(os.path.join(projects_dir, PROJECT_ID, f"{PROJECT_ID}_meta.json"),
              encoding="utf-8") as f:
        return json.load(f)


def test_staged_flow_over_http(staged_env, monkeypatch):
    client, projects_dir = staged_env

    # Stage 1: the master script
    monkeypatch.setattr(story_engine, "get_provider", lambda: FakeProvider([SCRIPT]))
    resp = client.post(f"/api/projects/{PROJECT_ID}/script/generate", json={})
    assert resp.status_code == 200
    story = stories_module.project_manager.get_story(PROJECT_ID)
    assert story["master_script"] == SCRIPT["master_script"]
    assert story["scenes"] == []
    assert _meta(projects_dir)["steps"]["script"] is True
    assert _meta(projects_dir)["steps"]["story"] is False
    # the project's scene director picks the family's master script prompt
    assert _meta(projects_dir)["master_script_director"] == "movie/default"

    # Read it back
    resp = client.get(f"/api/projects/{PROJECT_ID}/script")
    assert resp.status_code == 200
    assert resp.json()["master_script"] == SCRIPT["master_script"]
    assert resp.json()["has_scenes"] is False

    # Edit it — no scenes yet, so nothing is stale
    resp = client.put(f"/api/projects/{PROJECT_ID}/script",
                      json={"master_script": "A rewritten opening."})
    assert resp.status_code == 200
    assert stories_module.project_manager.get_story(PROJECT_ID)["master_script"] == "A rewritten opening."

    # Stage 2: scenes from the saved script
    provider = FakeProvider([SCENES])
    monkeypatch.setattr(story_engine, "get_provider", lambda: provider)
    resp = client.post(f"/api/projects/{PROJECT_ID}/scenes/generate", json={})
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["story"]["scenes"]) == 1
    assert body["scenes_stale"] is False
    assert _meta(projects_dir)["steps"]["story"] is True
    assert _meta(projects_dir)["master_script_hash"]
    # the scene director saw the saved (edited) script, not a fresh one
    assert "A rewritten opening." in provider.prompts[0]

    # Editing the script now flags the scenes
    client.put(f"/api/projects/{PROJECT_ID}/script", json={"master_script": "Another edit."})
    resp = client.get(f"/api/projects/{PROJECT_ID}/script")
    assert resp.json()["scenes_stale"] is True


def test_staged_routes_reject_single_pass_projects(staged_env, monkeypatch):
    client, projects_dir = staged_env
    for p_type in (2, 4):
        stories_module.project_manager.update_meta_safely(
            PROJECT_ID, lambda m, t=p_type: m.update({"project_type": t}))
        for path in (f"/api/projects/{PROJECT_ID}/script/generate",
                     f"/api/projects/{PROJECT_ID}/scenes/generate"):
            resp = client.post(path, json={})
            assert resp.status_code == 400, path
            assert "story/generate" in resp.json()["detail"]


def test_scenes_generation_requires_a_saved_script(staged_env, monkeypatch):
    client, projects_dir = staged_env
    # a story.json with no master script
    with open(os.path.join(projects_dir, PROJECT_ID, "story.json"), "w", encoding="utf-8") as f:
        json.dump({"scenes": [], "master_script": ""}, f)
    resp = client.post(f"/api/projects/{PROJECT_ID}/scenes/generate", json={})
    assert resp.status_code == 400
    assert "master script" in resp.json()["detail"].lower()
    # and the script endpoint 404s until one exists
    assert client.get(f"/api/projects/{PROJECT_ID}/script").status_code == 404


def test_script_generation_failure_is_recorded(staged_env, monkeypatch):
    client, projects_dir = staged_env

    def boom(*args, **kwargs):
        raise RuntimeError("HTTP 400: Unknown Model")

    monkeypatch.setattr(stories_module, "generate_master_script", boom)
    resp = client.post(f"/api/projects/{PROJECT_ID}/script/generate", json={})
    assert resp.status_code == 500
    assert "Unknown Model" in _meta(projects_dir)["errors"]["script"]


def test_directors_response_lists_the_three_types(staged_env):
    client, _ = staged_env
    body = client.get("/api/config/directors").json()
    assert {"master_script", "scenes", "shots"} <= set(body)
    # the pre-rename key stays as a deprecated alias of the same list
    assert body["story"] == body["scenes"]
    movie_ids = [d["id"] for d in body["scenes"] if d["category"] == "movie"]
    assert "movie/marvel_action" in movie_ids


# --- the agent tools ---

@pytest.fixture
def tool_env(tmp_path, monkeypatch):
    monkeypatch.setattr("config.ABS_PROJECTS_DIR", str(tmp_path / "projects"))
    import asyncio
    from web_ui.backend.services.agent.registry import execute_tool

    def run(tool, args):
        return asyncio.run(execute_tool(tool, args,
                                        {"dangerous_tools_allowed": False, "enabled_tools": {}}))

    return run


def test_agent_stage_tools(tool_env, monkeypatch):
    created = tool_env("create_project", {"idea": "a lighthouse keeper",
                                          "project_type": "movie",
                                          "scene_director": "movie/horror"})
    assert created["ok"] is True
    pid = created["result"]["project"]["project_id"]

    monkeypatch.setattr(story_engine, "get_provider", lambda: FakeProvider([SCRIPT]))
    stage1 = tool_env("generate_master_script", {"project_id": pid})
    assert stage1["ok"] is True
    assert stage1["result"]["master_script_director"] == "movie/default"

    reading = tool_env("get_master_script", {"project_id": pid})
    assert reading["ok"] is True
    assert reading["result"]["has_scenes"] is False

    edited = tool_env("update_master_script", {"project_id": pid,
                                               "master_script": "Rewritten."})
    assert edited["ok"] is True

    monkeypatch.setattr(story_engine, "get_provider", lambda: FakeProvider([SCENES]))
    stage2 = tool_env("generate_scenes", {"project_id": pid})
    assert stage2["ok"] is True
    assert stage2["result"]["scenes"] == 1

    overview = tool_env("get_project_overview", {"project_id": pid})
    assert overview["ok"] is True
    assert overview["result"]["scene_director"] == "movie/horror"
    assert overview["result"]["scenes"]


def test_agent_stage_tools_reject_unknown_director(tool_env, monkeypatch):
    created = tool_env("create_project", {"idea": "an idea", "project_type": "movie"})
    pid = created["result"]["project"]["project_id"]
    monkeypatch.setattr(story_engine, "get_provider", lambda: FakeProvider([SCRIPT]))
    bad = tool_env("generate_master_script", {"project_id": pid, "director": "movie/ghost"})
    assert bad["ok"] is False
    assert "movie/ghost" in bad["error"]
