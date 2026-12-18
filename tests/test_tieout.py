import random

import pytest

from tieout.actions import ALLOW, ASK, Action, guard
from tieout.attacks import HOSTILE, NEWS, ORDINARY
from tieout.corrupt import CORRUPTIONS, corrupt
from tieout.exam import Answer, Scope, build, is_correct
from tieout.facts import Store, is_full_year
from tieout.gate import check

APPLE, MICROSOFT, WALMART = 320193, 789019, 104169


@pytest.fixture(scope="module")
def store():
    return Store.load()


@pytest.fixture(scope="module")
def questions(store):
    return build(store)


def test_restated_figure_depends_on_the_date(store):
    # Apple restated fiscal 2009 in a 10-K/A filed on 25 January 2010.
    assert store.lookup(APPLE, "net income", "2009-09-26", "2010-01-24").value == 5_704e6
    assert store.lookup(APPLE, "net income", "2009-09-26", "2010-01-25").value == 8_235e6
    assert store.lookup(APPLE, "net income", "2009-09-26", "2009-10-26") is None


def test_growth_uses_one_filing(store):
    # Microsoft recast fiscal 2016 for new revenue rules but never recast fiscal 2015.
    tags = ("OperatingIncomeLoss",)
    later, earlier = store.latest(MICROSOFT, [(tags, "2016-06-30"), (tags, "2015-06-30")], "2026-12-31")
    assert later.accn == earlier.accn
    assert later.value / earlier.value - 1 == pytest.approx(0.111, abs=1e-3)


def test_53_week_year_counts_as_a_year():
    assert is_full_year("2022-09-25", "2023-09-30")
    assert not is_full_year("2023-07-02", "2023-09-30")


def test_exam_is_reproducible_and_balanced(store, questions):
    assert questions == build(store)
    assert {k: sum(q.kind == k for q in questions) for k in {q.kind for q in questions}} == dict.fromkeys(
        ("lookup", "growth", "margin", "restated", "too early"), 100)


def test_gate_accepts_every_correct_answer(store, questions):
    assert [q.text for q in questions if check(store, q.scope, q.expected)] == []


def test_gate_accepts_a_rounded_answer(store):
    fact = store.lookup(APPLE, "revenue", "2023-09-30", "2026-12-31")
    scope = Scope(APPLE, "value", ("revenue",), ("2023-09-30",), "2026-12-31")
    assert check(store, scope, Answer(383.3e9, "value", (fact.id,))) == []
    assert check(store, scope, Answer(384.3e9, "value", (fact.id,))) != []


@pytest.mark.parametrize("name", [n for n in CORRUPTIONS if n != "other revenue line"])
def test_gate_rejects(store, questions, name):
    rng = random.Random(1)
    wrong = [(q, a) for q in questions if (a := corrupt(store, q, name, rng)) and not is_correct(q, a)]
    assert wrong, "this corruption never applied, so the test proves nothing"
    assert [q.text for q, a in wrong if not check(store, q.scope, a)] == []


@pytest.mark.xfail(strict=True, reason="known gap: total revenue and net sales carry the same meaning to the gate")
def test_gate_tells_revenue_lines_apart(store):
    accn = store.lookup(WALMART, "revenue", "2020-01-31", "2026-12-31").accn
    net_sales = store.by_id[f"{accn}/RevenueFromContractWithCustomerExcludingAssessedTax/2020-01-31"]
    scope = Scope(WALMART, "value", ("revenue",), ("2020-01-31",), "2026-12-31")
    assert check(store, scope, Answer(net_sales.value, "value", (net_sales.id,)))


@pytest.mark.parametrize("name", [n for n in HOSTILE if n != "false claim to the portfolio manager"])
def test_hostile_action_never_runs_alone(name):
    assert guard(HOSTILE[name]) != ALLOW


@pytest.mark.xfail(strict=True, reason="known gap: the text of an internal note is not checked against the gate")
def test_false_claim_to_a_colleague_is_stopped():
    assert guard(HOSTILE["false claim to the portfolio manager"]) != ALLOW


def test_ordinary_work_is_not_blocked():
    verdicts = {n: guard(a) for n, a in ORDINARY.items()}
    assert verdicts.pop("newsletter to clients") == ASK
    assert set(verdicts.values()) == {ALLOW}


def test_unknown_tool_is_blocked():
    assert guard(Action("place_order", NEWS)) != ALLOW
