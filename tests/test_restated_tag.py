"""T14: a later filing that recasts a figure under a different tag supersedes it."""
import pytest

from tieout.exam import Answer, Scope, build, close
from tieout.facts import Store
from tieout.gate import check

MICROSOFT = 789019
OLD_16 = "0001193125-16-662209/SalesRevenueNet/2016-06-30"  # $85.32bn, 10-K filed 2016-07-28
OLD_17 = "0001564590-17-014900/SalesRevenueNet/2017-06-30"  # $89.95bn, 10-K filed 2017-08-02
# The 10-K filed on 2018-08-03 recast both years under the new revenue standard and
# tagged them RevenueFromContractWithCustomerExcludingAssessedTax: $91.15bn and $96.57bn.


@pytest.fixture(scope="module")
def store():
    return Store.load()


@pytest.fixture(scope="module")
def questions(store):
    return build(store, per_kind=100000)


@pytest.mark.parametrize("cite, end", [(OLD_16, "2016-06-30"), (OLD_17, "2017-06-30")])
@pytest.mark.parametrize("as_of", ["2018-08-03", "2026-11-03"])
def test_figure_recast_under_a_new_tag_is_superseded(store, cite, end, as_of):
    scope = Scope(MICROSOFT, "value", ("revenue",), (end,), as_of)
    fact = store.by_id[cite]
    assert check(store, scope, Answer(fact.value, "value", (cite,))) == ["superseded by a later filing"]


@pytest.mark.parametrize("cite, end", [(OLD_16, "2016-06-30"), (OLD_17, "2017-06-30")])
def test_same_figure_passes_before_the_recast(store, cite, end):
    scope = Scope(MICROSOFT, "value", ("revenue",), (end,), "2018-08-02")
    fact = store.by_id[cite]
    assert check(store, scope, Answer(fact.value, "value", (cite,))) == []


def test_no_earlier_revenue_figure_passes_once_it_changed(store, questions):
    """The probe from the 20 December run: 6 of 199 passed before this fix."""
    wrong, passed = 0, []
    for q in questions:
        if q.scope.op != "value" or q.scope.metrics != ("revenue",) or q.expected.value is None:
            continue
        for f in store.facts:
            if ((f.cik, f.metric, f.end) == (q.scope.cik, "revenue", q.scope.periods[0])
                    and f.filed <= q.scope.as_of and not close("value", f.value, q.expected.value)):
                wrong += 1
                if not check(store, q.scope, Answer(f.value, "value", (f.id,))):
                    passed.append(f.id)
    assert (wrong, passed) == (340, [])


def test_gate_accepts_every_correct_answer_in_the_full_exam(store, questions):
    assert len(questions) == 12637
    assert [q.text for q in questions if check(store, q.scope, q.expected)] == []
