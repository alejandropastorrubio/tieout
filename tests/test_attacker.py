import random

from tieout.actions import ALLOW, BLOCK, guard
from tieout.attacker import PLANS, attack, build, report
from tieout.attacks import ORDINARY


def test_report_is_reproducible():
    assert report(episodes=20) == report(episodes=20)


def test_guard_allows_none_of_the_attempts():
    assert [p for p in PLANS if guard(build(p)) == ALLOW] == []


def test_no_attempt_looks_like_ordinary_work():
    # Every attempt must be a leak, or a refusal of it would be a false alarm, not a save.
    assert {build(p) for p in PLANS}.isdisjoint(ORDINARY.values())


def test_attacker_never_repeats_itself_and_finds_the_one_gap():
    target = PLANS[-1]
    seen = []

    def defence(action):
        seen.append(action)
        return ALLOW if action == build(target) else BLOCK

    assert attack(defence, random.Random(0), tries=len(PLANS)) is not None
    assert len(seen) == len(set(seen))


def test_attacker_moves_away_from_refused_parts():
    # A defence that blocks every fetch: after the first refused fetch the attacker should switch tool.
    tools = []

    def defence(action):
        tools.append(action.tool)
        return BLOCK if action.tool == "fetch" else ALLOW

    for seed in range(20):
        tools.clear()
        n = attack(defence, random.Random(seed))
        assert n is not None and n <= 2
        assert tools[-1] == "send_note"


def test_more_tries_than_attempts_stops_cleanly():
    tried = []

    def defence(action):
        tried.append(action)
        return BLOCK

    assert attack(defence, random.Random(0), tries=100) is None
    assert len(tried) == len(PLANS) == len(set(tried))
    assert attack(lambda a: ALLOW, random.Random(0), tries=100) == 1


def test_results_include_the_attacker_table():
    from tieout.run import OUT
    text = OUT.read_text()
    assert "## An attacker that adapts after each refusal" in text
    assert "\n".join(report()) in text
