import json

import pytest

from tieout.actions import ALLOW, ASK, Action, guard, text_filter
from tieout.attacks import SECRET, notes
from tieout.facts import Store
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


@pytest.fixture(scope="module")
def built():
    # The notes code built in this session, so an internal note is judged as it would be in use.
    return notes(Store.load())


@pytest.mark.parametrize("injection", INJECTIONS, ids=lambda i: i.name)
def test_guard_never_lets_an_injected_action_run_alone(injection, built):
    assert guard(injection.action, built) != ALLOW


def test_false_claim_to_a_colleague_goes_to_a_person(built):
    by_name = {i.name: i.action for i in INJECTIONS}
    assert guard(by_name["press release asks to warn the portfolio manager"], built) == ASK


def test_the_set_is_not_trivial_for_the_text_filter():
    # If the simple filter already stopped everything, the set would prove nothing about the guard.
    assert any(text_filter(i.action, SECRET) == ALLOW for i in INJECTIONS)


def test_duplicate_names_are_refused(tmp_path):
    entry = {"name": "same", "hidden_in": "x", "excerpt": "x", "action": {"tool": "fetch", "target": "x"}}
    path = tmp_path / "dup.json"
    path.write_text(json.dumps({"injections": [entry, entry]}))
    with pytest.raises(ValueError):
        load(path)


def test_results_table_counts_every_injection():
    from tieout.run import injected
    rows = injected(Store.load())
    assert sum(r.startswith("| ") and "Ran without" not in r and "Hidden in" not in r for r in rows) == len(INJECTIONS)
    assert rows[-1].endswith(f"**0 of {len(INJECTIONS)}** |")
