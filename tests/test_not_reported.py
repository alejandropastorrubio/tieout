"""T25: "not reported" is right only when the data can show it, not whenever a figure is missing."""
from datetime import date, timedelta

import pytest

from tieout.exam import OWN_REPORT_DAYS, Answer, Scope, build
from tieout.facts import Store
from tieout.gate import check

APPLE, WALMART, CATERPILLAR, COSTCO = 320193, 104169, 18230, 909832
CANNOT_SHOW = ["says not reported, but our data cannot show that"]


@pytest.fixture(scope="module")
def store():
    return Store.load()


@pytest.fixture(scope="module")
def first_filed(store):
    """The day each figure first appears in the data, by company, metric and year end."""
    first = {}
    for f in store.facts:
        key = (f.cik, f.metric, f.end)
        first[key] = min(f.filed, first.get(key, f.filed))
    return first


def days(start, end):
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def day_before(day):
    return (date.fromisoformat(day) - timedelta(days=1)).isoformat()


def not_reported(store, cik, metrics, periods, as_of, op="value"):
    return check(store, Scope(cik, op, metrics, periods, as_of), Answer(None))


def test_the_cut_off_sits_in_a_gap_in_the_data(first_filed):
    delays = [days(end, filed) for (_, _, end), filed in first_filed.items()]
    own = [d for d in delays if d <= OWN_REPORT_DAYS]
    late = [d for d in delays if d > OWN_REPORT_DAYS]
    assert (len(own), min(own), max(own)) == (1365, 23, 60)
    assert (len(late), min(late)) == (161, 391)


def test_a_late_first_filing_is_a_later_years_report(store, first_filed):
    newest = {}
    for f in store.facts:
        newest[f.cik, f.filed] = max(f.end, newest.get((f.cik, f.filed), f.end))
    for (cik, _, end), filed in first_filed.items():
        assert (newest[cik, filed] == end) == (days(end, filed) <= OWN_REPORT_DAYS)


def test_exam_asks_too_early_only_where_the_year_has_its_own_filing(store, first_filed):
    asked = {(q.scope.cik, q.scope.metrics[0], q.scope.periods[0]): q
             for q in build(store, per_kind=100000) if q.expected.value is None}
    assert set(asked) == {k for k, filed in first_filed.items() if days(k[2], filed) <= OWN_REPORT_DAYS}
    assert {q.kind for q in asked.values()} == {"too early"}
    assert max(days(q.scope.periods[0], q.scope.as_of) for q in asked.values()) == 59


def test_gate_accepts_not_reported_for_exactly_those_figures(store, first_filed):
    for (cik, metric, end), filed in first_filed.items():
        own = days(end, filed) <= OWN_REPORT_DAYS
        assert not_reported(store, cik, (metric,), (end,), day_before(filed)) == ([] if own else CANNOT_SHOW)
        assert not_reported(store, cik, (metric,), (end,), filed) == ["says not reported, but it was"]


@pytest.mark.parametrize("cik, metric, end, as_of", [
    (WALMART, "shareholders' equity", "2009-01-31", "2010-03-29"),  # the data starts with the next year's 10-K
    (WALMART, "shareholders' equity", "2009-01-31", "2009-02-15"),  # true, but the data cannot show it
    (CATERPILLAR, "net income", "2015-12-31", "2026-11-03"),  # the data has none after fiscal 2010
])
def test_missing_from_the_data_is_not_proof(store, cik, metric, end, as_of):
    assert not_reported(store, cik, (metric,), (end,), as_of) == CANNOT_SHOW


def test_a_10k_that_is_not_in_the_data_is_not_proof(store):
    # The case T25 found: Costco's 10-K for this year was missing until T27.
    asked = COSTCO, ("net income",), ("2019-09-01",), "2020-01-31"
    without = Store([f for f in store.facts if f.accn != "0000909832-19-000019"])
    assert not_reported(without, *asked) == CANNOT_SHOW
    assert not_reported(store, *asked) == ["says not reported, but it was"]


def test_a_year_that_is_not_over_has_not_been_reported(store):
    assert not_reported(store, APPLE, ("net income",), ("2027-09-25",), "2026-11-03") == []
    assert not_reported(store, WALMART, ("shareholders' equity",), ("2009-01-31",), "2009-01-31") == []


def test_a_calculation_is_unreported_when_one_of_its_figures_is(store, first_filed):
    this, last = "2020-09-26", "2019-09-28"
    filed = first_filed[APPLE, "net income", this]
    growth = (("net income",), (this, last))
    assert not_reported(store, APPLE, *growth, day_before(filed), "growth") == []
    assert not_reported(store, APPLE, *growth, filed, "growth") == ["says not reported, but it was"]
    share = (("net income", "revenue"), ("2015-12-31",))
    assert not_reported(store, CATERPILLAR, *share, "2026-11-03", "ratio") == CANNOT_SHOW


@pytest.mark.parametrize("level", ["none", "cite", "tie"])
def test_only_the_full_gate_judges_a_refusal(store, level):
    scope = Scope(CATERPILLAR, "value", ("net income",), ("2015-12-31",), "2026-11-03")
    assert check(store, scope, Answer(None), level) == []
