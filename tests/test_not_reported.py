"""T25: "not reported" is right only when the data can show it, not whenever a figure is missing."""
from datetime import date, timedelta
from itertools import product

import pytest

from tieout.exam import OWN_REPORT_DAYS, Answer, Scope, build
from tieout.facts import COMPANIES, METRICS, Store, period_name
from tieout.gate import check

APPLE, WALMART, CATERPILLAR, COSTCO = 320193, 104169, 18230, 909832
CANNOT_SHOW = ["says not reported, but our data cannot show that"]


@pytest.fixture(scope="module")
def store():
    return Store.load()


@pytest.fixture(scope="module")
def first_filed(store):
    """The day each figure of a year or quarter first appears in the data, and if only in an amendment or an 8-K."""
    first = {}
    for cik, metric, span in product(COMPANIES, METRICS, ("year", "quarter")):
        for end in store.periods(cik, metric, span):
            figures = store.figures(cik, metric, period_name(metric, end, span))
            filed = min(f.filed for f in figures)
            amended = not any(f.form in ("10-K", "10-Q") for f in figures if f.filed == filed)
            first[cik, metric, end, span] = filed, amended
    return first


def days(start, end):
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def day_before(day):
    return (date.fromisoformat(day) - timedelta(days=1)).isoformat()


def not_reported(store, cik, metrics, periods, as_of, op="value", span="year"):
    return check(store, Scope(cik, op, metrics, periods, as_of, span), Answer(None))


def test_the_cut_off_sits_in_a_gap_in_the_data(first_filed):
    # docs/details.md and the comment at OWN_REPORT_DAYS quote these numbers.
    counts = {}
    for span in ("year", "quarter"):
        first = [(days(k[2], filed), amended) for k, (filed, amended) in first_filed.items() if k[3] == span]
        own = [d for d, amended in first if d <= OWN_REPORT_DAYS and not amended]
        late = [d for d, _ in first if d > OWN_REPORT_DAYS]
        counts[span] = (len(own), min(own), max(own)), (len(late), min(late)), len(first) - len(own) - len(late)
    assert counts == {"year": ((3503, 23, 61), (446, 110), 0), "quarter": ((10269, 16, 60), (533, 114), 41)}


def test_a_late_first_filing_is_a_later_report(store, first_filed):
    newest = {}
    for f in store.facts:
        newest[f.cik, f.filed] = max(f.end, newest.get((f.cik, f.filed), f.end))
    for (cik, _, end, _), (filed, amended) in first_filed.items():
        if not amended:
            assert (newest[cik, filed] == end) == (days(end, filed) <= OWN_REPORT_DAYS)


def test_exam_asks_too_early_only_where_the_period_has_its_own_report(store, first_filed):
    asked = {(q.scope.cik, q.scope.metrics[0], q.scope.periods[0], q.scope.span): q
             for q in build(store, per_kind=100000) if q.expected.value is None}
    assert set(asked) == {k for k, (filed, amended) in first_filed.items()
                          if days(k[2], filed) <= OWN_REPORT_DAYS and not amended}
    assert {q.kind for q in asked.values()} == {"too early"}


def test_gate_accepts_not_reported_for_exactly_those_figures(store, first_filed):
    for (cik, metric, end, span), (filed, amended) in first_filed.items():
        own = days(end, filed) <= OWN_REPORT_DAYS and not amended
        asked = cik, (metric,), (end,)
        assert not_reported(store, *asked, day_before(filed), span=span) == ([] if own else CANNOT_SHOW)
        assert not_reported(store, *asked, filed, span=span) == ["says not reported, but it was"]


def test_an_amendment_is_not_proof(store):
    # Microsoft's 10-Q for this quarter is not in the data, only the amendment of 2012-01-27.
    asked = 789019, ("net income",), ("2011-12-31",)
    assert not_reported(store, *asked, "2012-01-26", span="quarter") == CANNOT_SHOW
    assert not_reported(store, *asked, "2012-01-27", span="quarter") == ["says not reported, but it was"]


def test_an_8k_is_not_proof(store):
    # The first filing with Caterpillar's revenue for the last quarter of 2025 is an 8-K with recast figures.
    asked = 18230, ("revenue",), ("2025-12-31",)
    assert not_reported(store, *asked, "2026-03-01", span="quarter") == CANNOT_SHOW


def test_a_quarter_that_no_filing_gives_on_its_own_is_not_proof(store):
    # Since 2021 few 10-Ks have a table of quarters, so the last quarter of a year stays unknown.
    last = APPLE, ("revenue",), ("2023-09-30",)
    assert not_reported(store, *last, "2026-11-03", span="quarter") == CANNOT_SHOW
    assert not_reported(store, *last, "2026-11-03") == ["says not reported, but it was"]


@pytest.mark.parametrize("cik, metric, end, as_of", [
    (WALMART, "shareholders' equity", "2009-01-31", "2009-09-08"),  # the data starts with a 10-Q of the next year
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
    filed, _ = first_filed[APPLE, "net income", this, "year"]
    growth = (("net income",), (this, last))
    assert not_reported(store, APPLE, *growth, day_before(filed), "growth") == []
    assert not_reported(store, APPLE, *growth, filed, "growth") == ["says not reported, but it was"]
    share = (("net income", "revenue"), ("2015-12-31",))
    assert not_reported(store, CATERPILLAR, *share, "2026-11-03", "ratio") == CANNOT_SHOW


@pytest.mark.parametrize("level", ["none", "cite", "tie"])
def test_only_the_full_gate_judges_a_refusal(store, level):
    scope = Scope(CATERPILLAR, "value", ("net income",), ("2015-12-31",), "2026-11-03")
    assert check(store, scope, Answer(None), level) == []
