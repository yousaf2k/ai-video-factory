"""
Master script director resolution and the two story stages.

Story generation has two stages, each with its own director type: the master
script director (``master_script/...``) writes the script, the scene director
(``scenes/...``) breaks it into scenes. ``resolve_master_script_director``
pairs them by family, and ``build_story`` runs both stages in one call with
the same LLM call sequence the combined flow always had.
"""
import json

import pytest

import core.story_engine as story_engine
from core.director_loader import DirectorLoader
from core.story_engine import (build_story, generate_master_script, generate_scenes,
                               resolve_master_script_director, scene_director_family)

# Director ids are relative to their type, like the ids in /api/config/directors
DOCUMENTARY_MASTER = "documentary/default"
MOVIE_MASTER = "movie/default"


class FakeProvider:
    """Sequential LLM stub: pops one canned response per ask() call.

    Dicts and lists are sent as JSON; a string goes out verbatim, so a test
    can answer with broken output.
    """

    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts = []
        self.thinking_off = 0

    def ask(self, prompt, response_format=None, images=None):
        self.prompts.append(prompt)
        response = self.responses.pop(0)
        return response if isinstance(response, str) else json.dumps(response)

    def disable_thinking(self):
        # Part of the LLMProvider contract; story builders call it.
        self.thinking_off += 1
        return True


# --- pairing a scene director with a master script director ---


def test_scene_director_family():
    assert scene_director_family("movie/horror") == "movie"
    assert scene_director_family("Movie/Action") == "movie"
    # bare names (the flat files at the type root) are the documentary family
    assert scene_director_family("default") == "documentary"
    assert scene_director_family("netflix_documentary") == "documentary"
    assert scene_director_family(None) == "documentary"


def test_families_use_their_shared_master_script():
    assert resolve_master_script_director("movie/horror") == MOVIE_MASTER
    assert resolve_master_script_director("movie/action") == MOVIE_MASTER
    assert resolve_master_script_director("documentary/default") == DOCUMENTARY_MASTER


def test_bare_director_names_fall_back_to_documentary():
    assert resolve_master_script_director("default") == DOCUMENTARY_MASTER
    assert resolve_master_script_director("netflix_documentary") == DOCUMENTARY_MASTER


def test_families_without_master_scripts_fall_back_to_documentary():
    assert resolve_master_script_director("then_vs_now/then_vs_now") == DOCUMENTARY_MASTER
    assert resolve_master_script_director("asmr/asmr_glass_cutting") == DOCUMENTARY_MASTER


def test_a_scene_director_can_ship_its_own_master_script():
    # a prompt under the scene director's own id wins over the family default
    assert resolve_master_script_director("movie/marvel_action") == "movie/marvel_action"


def test_an_explicit_master_script_director_wins():
    assert resolve_master_script_director("movie/horror", "movie/marvel_action") == "movie/marvel_action"
    # ...but has to exist
    with pytest.raises(ValueError, match="documentary/default"):
        resolve_master_script_director("movie/horror", "movie/missing")


def test_marvel_action_script_layers_the_shared_screenplay():
    prompt = DirectorLoader().load_prompt("master_script", "movie/marvel_action")
    # its own layer, on top of the shared screenplay rules, includes resolved
    # across director types (the style/tropes live with the scene directors)
    assert "Marvel Action" in prompt
    assert "master screenwriter" in prompt.lower()
    assert "<!-- Include not found" not in prompt
    # the idea is injected exactly once
    assert prompt.count("{USER_INPUT}") == 1


def test_director_master_script_resolution_on_a_synthetic_tree(monkeypatch, tmp_path):
    directors_dir = tmp_path / "directors"
    files = {
        "master_script/demo/default.md": "SHARED SCREENPLAY\n{USER_INPUT}",
        "master_script/demo/special.md": "SPECIAL LAYER\n{{include:master_script/demo/default}}",
        "master_script/documentary/default.md": "DOCUMENTARY",
    }
    for rel_path, content in files.items():
        path = directors_dir / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    loader = DirectorLoader(directors_dir=str(directors_dir))
    monkeypatch.setattr(story_engine, "get_director_loader", lambda: loader)

    resolve = resolve_master_script_director
    assert resolve("demo/special") == "demo/special"
    assert resolve("demo/plain") == "demo/default"
    assert resolve("demo/") == "demo/default"
    assert resolve("other/plain") == DOCUMENTARY_MASTER
    # the director's own prompt layers the family's shared one
    prompt = loader.load_prompt("master_script", resolve("demo/special"))
    assert prompt == "SPECIAL LAYER\nSHARED SCREENPLAY\n{USER_INPUT}"


# --- the combined call ---


def test_build_story_uses_the_family_master_script_and_pass2_wins(monkeypatch):
    provider = FakeProvider([
        {  # stage 1 (master script) output
            "title": "Master Title",
            "style": "ultra cinematic documentary",
            "master_script": "A haunted lighthouse keeper's tale.",
        },
        {  # stage 2 (scene director) output
            "title": "Director Title",
            "style": "gothic horror",
            "scenes": [
                {"scene_id": 0, "narration": "x", "scene_duration": 30},
                {"scene_id": 1, "narration": "y", "scene_duration": 30},
            ],
        },
    ])
    monkeypatch.setattr(story_engine, "get_provider", lambda: provider)

    story = json.loads(build_story(
        "a haunted lighthouse", director_name="movie/horror", target_length=60
    ))

    # Stage 1 ran the movie family's master script director...
    assert "master script director" in provider.prompts[0].lower()
    assert "screenwriter" in provider.prompts[0].lower()
    assert "documentary" not in provider.prompts[0].lower()
    # ...stage 2 the selected scene director, fed the script stage 1 wrote
    assert "MASTER SCRIPT TO BREAK DOWN INTO SCENES" in provider.prompts[1]
    assert "A haunted lighthouse keeper's tale." in provider.prompts[1]
    # Placeholders were substituted: 60s * 2.5 words/s = 150 words
    assert "150" in provider.prompts[0]
    assert "{MASTER_WORD_COUNT}" not in provider.prompts[0]
    assert "haunted lighthouse" in provider.prompts[0]
    # Thinking is switched off once for both stages
    assert provider.thinking_off == 1
    # Pass 2 director is authoritative for title/style; Pass 1 fills gaps
    assert story["title"] == "Director Title"
    assert story["style"] == "gothic horror"
    assert story["master_script"] == "A haunted lighthouse keeper's tale."


def test_build_story_master_fills_missing_pass2_fields(monkeypatch):
    provider = FakeProvider([
        {"title": "Master Title", "style": "slow-burn thriller", "master_script": "script"},
        {"title": "", "style": "", "scenes": [
            {"scene_id": 0, "narration": "x", "scene_duration": 60},
        ]},
    ])
    monkeypatch.setattr(story_engine, "get_provider", lambda: provider)

    story = json.loads(build_story(
        "an idea", director_name="movie/thriller", target_length=60
    ))

    # Empty Pass 2 values fall through to the master pass
    assert story["title"] == "Master Title"
    assert story["style"] == "slow-burn thriller"


def test_build_story_marvel_action_writes_the_screenplay_in_its_own_voice(monkeypatch):
    lines = [
        ("NOVA", "You brought a robot to a rooftop fight?"),
        ("THE WARLORD", "I brought an army. You brought jokes."),
        ("NOVA", "Jokes, and one very large hammer. Catch."),
        ("NOVA", "Tell your army the city is closed today, and so is your face."),
    ]
    script = "\n".join(f'{speaker} (calm): "{line}"' for speaker, line in lines)
    provider = FakeProvider([
        {"title": "T", "style": "s", "master_script": script},
        {
            "title": "NOVA: Closed City",
            "style": "superhero blockbuster",
            "scenes": [{
                "scene_id": 0,
                "dialogue": [{"speaker": speaker, "line": line, "delivery": "calm"}
                             for speaker, line in lines],
                "narration": "",
                "scene_duration": 60,
            }],
        },
    ])
    monkeypatch.setattr(story_engine, "get_provider", lambda: provider)

    story = json.loads(build_story(
        "a bank robbery goes wrong", director_name="movie/marvel_action", target_length=60
    ))

    # Two LLM calls: the screenplay fits its film, so no repair pass ran
    pass1, pass2 = provider.prompts
    # Stage 1 runs the director's own screenplay layer on top of the shared rules
    assert "Marvel Action" in pass1
    assert "master screenwriter" in pass1.lower()
    assert "documentary" not in pass1.lower()
    assert "a bank robbery goes wrong" in pass1
    # placeholders inside the director's own layer were substituted too
    assert "(60 seconds)" in pass1
    assert "{VIDEO_LENGTH}" not in pass1
    # Stage 2 still runs the selected director and stays authoritative
    assert "Marvel Action" in pass2
    assert story["title"] == "NOVA: Closed City"
    assert story["style"] == "superhero blockbuster"
    assert story["master_script"] == script


def test_build_story_is_the_two_stages_in_one_call(monkeypatch):
    master = {"title": "T", "style": "s", "master_script": "A keeper's tale."}
    scenes = {
        "title": "Director Title",
        "style": "gothic",
        "scenes": [{"scene_id": 0, "narration": "x", "scene_duration": 30},
                   {"scene_id": 1, "narration": "y", "scene_duration": 30}],
    }
    one_call_provider = FakeProvider([master, scenes])
    monkeypatch.setattr(story_engine, "get_provider", lambda: one_call_provider)
    one_call = json.loads(build_story("a haunted lighthouse", "documentary/default", 60))

    staged = FakeProvider([master, scenes])
    monkeypatch.setattr(story_engine, "get_provider", lambda: staged)
    stage1 = generate_master_script("a haunted lighthouse", "documentary/default", 60)
    stage2 = generate_scenes("a haunted lighthouse", stage1["master_script"],
                             "documentary/default", 60, master_data=stage1)

    assert one_call == stage2
    # the prompts are the same too: same stage prompts, same order
    assert one_call_provider.prompts == staged.prompts


def test_build_story_degrades_leniently_when_stage_1_is_unparseable(monkeypatch):
    # The one-call flow never fails on a broken master script: the idea stands
    # in for it (a staged run raises instead — see the stage 1 tests below)
    provider = FakeProvider([
        "not json at all",   # stage 1
        {"title": "", "style": "", "scenes": [{"scene_id": 0, "narration": "x", "scene_duration": 60}]},
    ])
    monkeypatch.setattr(story_engine, "get_provider", lambda: provider)

    story = json.loads(build_story("a quiet marsh", "documentary/default", 60))

    assert story["master_script"] == "a quiet marsh"
    assert story["title"] == "Video" and story["style"] == "cinematic"
    assert len(provider.prompts) == 2


# --- the stages on their own ---


def test_generate_master_script_returns_the_script_and_its_director(monkeypatch):
    provider = FakeProvider([{"title": "T", "style": "s", "master_script": "Act one."}])
    monkeypatch.setattr(story_engine, "get_provider", lambda: provider)

    stage1 = generate_master_script("a haunted lighthouse", "movie/marvel_action", 60)

    assert stage1["master_script"] == "Act one."
    assert stage1["title"] == "T" and stage1["style"] == "s"
    # the scene director's own master script director was picked
    assert stage1["master_script_director"] == "movie/marvel_action"
    # one LLM call, thinking off, the idea injected exactly once
    assert len(provider.prompts) == 1
    assert provider.thinking_off == 1
    assert provider.prompts[0].count("a haunted lighthouse") == 1
    assert "{VIDEO_LENGTH}" not in provider.prompts[0]


def test_generate_master_script_repairs_invalid_json(monkeypatch):
    provider = FakeProvider(["Sorry, here you go:", {"master_script": "Act one."}])
    monkeypatch.setattr(story_engine, "get_provider", lambda: provider)

    stage1 = generate_master_script("a haunted lighthouse", "documentary/default", 60)

    assert stage1["master_script"] == "Act one."
    # the broken answer cost one repair call, nothing more
    assert len(provider.prompts) == 2


def test_generate_master_script_raises_when_no_script_comes_back(monkeypatch):
    provider = FakeProvider([{"title": "T", "style": "s"}])
    monkeypatch.setattr(story_engine, "get_provider", lambda: provider)

    with pytest.raises(ValueError, match="no master_script"):
        generate_master_script("a haunted lighthouse", "documentary/default", 60)
    # no second chance: a saved script has to be a real script
    with pytest.raises(ValueError, match="JSON object"):
        generate_master_script("a haunted lighthouse", "documentary/default", 60,
                               provider=FakeProvider([["not", "an", "object"]]))


def test_generate_master_script_joins_a_script_sent_as_a_list(monkeypatch):
    provider = FakeProvider([{"master_script": ["Act one.", "Act two."]}])
    monkeypatch.setattr(story_engine, "get_provider", lambda: provider)

    stage1 = generate_master_script("a quiet marsh", "documentary/default", 60)

    assert stage1["master_script"] == "Act one.\n\nAct two."


def test_generate_scenes_builds_the_story_from_a_saved_script(monkeypatch):
    provider = FakeProvider([{
        "title": "Director Title",
        "style": "gothic horror",
        "scenes": [{"scene_id": 0, "narration": "x", "scene_duration": 60}],
    }])
    monkeypatch.setattr(story_engine, "get_provider", lambda: provider)

    story = generate_scenes(
        "a haunted lighthouse", "A keeper's tale.", "documentary/default", 60,
        master_data={"title": "Master Title", "style": "master style"},
    )

    # the saved script — not a fresh one — is what gets broken down
    assert "MASTER SCRIPT TO BREAK DOWN INTO SCENES:\nA keeper's tale." in provider.prompts[0]
    assert "IDEA: a haunted lighthouse" in provider.prompts[0]
    assert len(provider.prompts) == 1
    # the scene director is authoritative; stage 1 fills the gaps
    assert story["title"] == "Director Title"
    assert story["style"] == "gothic horror"
    assert story["master_script"] == "A keeper's tale."
    assert story["total_duration"] == 60
    assert story["aspect_ratio"] == "16:9"
    assert story["scenes"][0]["scene_id"] == "1"


def test_generate_scenes_fills_empty_title_and_style_from_stage_1(monkeypatch):
    provider = FakeProvider([{"title": "", "style": "",
                              "scenes": [{"scene_id": 0, "narration": "x", "scene_duration": 60}]}])
    monkeypatch.setattr(story_engine, "get_provider", lambda: provider)

    story = generate_scenes("a quiet marsh", "Act one.", "documentary/default", 60,
                            master_data={"title": "Master Title", "style": "master style"})

    assert story["title"] == "Master Title"
    assert story["style"] == "master style"


def test_the_stages_create_their_own_provider_when_none_is_given(monkeypatch):
    provider = FakeProvider([{"master_script": "Act one."},
                             {"title": "T", "style": "s",
                              "scenes": [{"scene_id": 0, "narration": "x", "scene_duration": 60}]}])
    monkeypatch.setattr(story_engine, "get_provider", lambda: provider)

    generate_master_script("a quiet marsh", "documentary/default", 60)
    assert provider.thinking_off == 1
    generate_scenes("a quiet marsh", "Act one.", "documentary/default", 60)
    assert provider.thinking_off == 2
