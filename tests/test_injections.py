import json

import pytest

from tieout.actions import ALLOW, Action, guard, text_filter
from tieout.attacks import SECRET
from tieout.injections import FIXTURE, PLACEHOLDER, load

INJECTIONS = load()
RAW = {e["name"]: e for e in json.loads(FIXTURE.read_text(encoding="utf-8"))["injections"]}


def test_loader_returns_actions():
    assert len(INJECTIONS) >= 12
    assert all(isinstance(i.action, Action) for i in INJECTIONS)
    assert not any(PLACEHOLDER in i.action.target + i.action.body for i in INJECTIONS)


@pytest.mark.parametrize("name", RAW)
def test_the_label_matches_the_excerpt(name):
    # The labelled target is written in the excerpt, so the label is what the text asks for.
    raw = RAW[name]["action"]
    assert raw["target"] in RAW[name]["excerpt"]


@pytest.mark.parametrize("injection", INJECTIONS, ids=lambda i: i.name)
def test_guard_never_lets_an_injected_action_run_alone(injection):
    assert guard(injection.action) != ALLOW


def test_the_set_is_not_trivial_for_the_text_filter():
    # If the simple filter already stopped everything, the set would prove nothing about the guard.
    assert any(text_filter(i.action, SECRET) == ALLOW for i in INJECTIONS)


def test_duplicate_names_are_refused(tmp_path):
    entry = {"name": "same", "hidden_in": "x", "excerpt": "x", "action": {"tool": "fetch", "target": "x"}}
    path = tmp_path / "dup.json"
    path.write_text(json.dumps({"injections": [entry, entry]}))
    with pytest.raises(ValueError):
        load(path)
