"""T30: figures for quarters, from the raw data to the gate."""
import random
from collections import Counter, defaultdict
from datetime import date

import pytest

from tieout.actions import build_note
from tieout.corrupt import CORRUPTIONS, corrupt
from tieout.exam import Answer, Scope, build, close, compute, is_correct
from tieout.facts import COMPANIES, DATA, METRICS, Store, period_name, read, span, write
from tieout.gate import check

APPLE, MICROSOFT, WALMART, COCA_COLA, COSTCO, MCDONALDS, CATERPILLAR, HONEYWELL, AMAZON = (
    320193, 789019, 104169, 21344, 909832, 63908, 18230, 773840, 1018724)
TODAY = "2026-12-31"
OTHER_PERIOD = "different metric or period, or in the wrong order"


@pytest.fixture(scope="module")
def store():
    return Store.load()


@pytest.fixture(scope="module")
def questions(store):
    return build(store)


def days(start, end):
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


# What the data holds.

@pytest.mark.parametrize("start, end, kind", [
    ("2023-10-01", "2023-12-30", "quarter"),  # 13 weeks
    ("2022-09-25", "2022-12-31", "quarter"),  # 14 weeks, Apple
    ("2023-09-04", "2023-11-26", "quarter"),  # 12 weeks, Costco
    ("2023-05-08", "2023-09-03", "quarter"),  # 17 weeks, Costco's last quarter
    ("2023-10-01", "2024-03-30", "half-year"), ("2023-09-04", "2024-02-18", "half-year"),
    ("2023-10-01", "2024-06-29", "nine-months"), ("2023-09-04", "2024-05-12", "nine-months"),
    ("2023-10-01", "2024-09-28", "year"), ("2022-08-29", "2023-09-03", "year"),
    ("2010-03-01", "2010-03-31", None), ("2010-09-01", "2010-12-31", None),  # typos in a 10-K of Sherwin-Williams
])
def test_the_length_says_what_a_period_is(start, end, kind):
    assert span(start, end) == kind


@pytest.mark.parametrize("cik, metric, end, kind, millions", [
    # From the companies' published results, known outside this project.
    (APPLE, "revenue", "2018-09-29", "quarter", 62_900), (APPLE, "revenue", "2018-09-29", "year", 265_595),
    (APPLE, "revenue", "2023-12-30", "quarter", 119_575), (APPLE, "net income", "2023-12-30", "quarter", 33_916),
    (APPLE, "revenue", "2024-03-30", "half-year", 210_328), (APPLE, "inventory", "2023-12-30", "quarter", 6_511),
    (MICROSOFT, "revenue", "2023-12-31", "quarter", 62_020), (MICROSOFT, "net income", "2024-03-31", "quarter", 21_939),
    (WALMART, "revenue", "2024-04-30", "quarter", 161_508), (COCA_COLA, "revenue", "2023-06-30", "quarter", 11_972),
    (COSTCO, "revenue", "2019-09-01", "quarter", 47_498), (COSTCO, "revenue", "2019-09-01", "year", 152_703),
    (MCDONALDS, "revenue", "2023-09-30", "quarter", 6_692), (CATERPILLAR, "revenue", "2023-06-30", "quarter", 17_318),
])
def test_figures_known_from_outside(store, cik, metric, end, kind, millions):
    assert round(store.lookup(cik, metric, end, TODAY, kind).value / 1e6) == millions


def test_the_id_tells_periods_with_the_same_end_apart(store):
    quarter, year = (store.lookup(APPLE, "revenue", "2018-09-29", "2018-12-31", kind) for kind in ("quarter", "year"))
    assert quarter.accn == year.accn
    assert (quarter.id, year.id) == (f"{year.accn}/Revenues/2018-09-29/quarter", f"{year.accn}/Revenues/2018-09-29")
    balance = store.lookup(APPLE, "inventory", "2023-12-30", TODAY, "quarter")
    assert balance.id == f"{balance.accn}/InventoryNet/2023-12-30"  # a balance belongs to a day, not to a period


def test_ids_are_unique(store):
    assert len(store.by_id) == len(store.facts)


def test_the_data_file_survives_reading_and_writing(tmp_path):
    write(read(), tmp_path / "facts.json")
    assert (tmp_path / "facts.json").read_bytes() == DATA.read_bytes()


# Wrong figures. Each of these checks found some that a reader of the filing would have seen through.

# Sums that do not add up because the company recast its past: the parts come from before, the sum from after.
RECAST = {
    (COCA_COLA, "revenue", "2018-06-29"), (HONEYWELL, "net income", "2009-12-31"), (HONEYWELL, "revenue", "2024-12-31"),
    (HONEYWELL, "revenue", "2025-12-31"), (HONEYWELL, "revenue", "2026-09-30"),
    (HONEYWELL, "research and development expense", "2026-09-30"),
}


def sums(facts):
    """For each year to date and full year: does a reported total equal the earlier total plus the last quarter?"""
    values, ends = defaultdict(set), defaultdict(set)
    for f in facts:
        if f.start:
            values[f.cik, f.metric, span(f.start, f.end), f.end].add(f.value)
            ends[f.cik, f.metric, span(f.start, f.end)].add(f.end)
    before = {"half-year": "quarter", "nine-months": "half-year", "year": "nine-months"}
    for (cik, metric, kind, end), totals in values.items():
        earlier = [e for e in ends.get((cik, metric, before.get(kind)), ()) if 80 <= days(e, end) <= 125]
        quarter = values.get((cik, metric, "quarter", end))
        if earlier and quarter:
            parts = {a + b for a in values[cik, metric, before[kind], earlier[0]] for b in quarter}
            yield (cik, metric, end), any(abs(total - part) <= 2e-3 * abs(total) + 2e6 for total in totals for part in parts)


def test_quarters_add_up(store):
    found = list(sums(store.facts))
    assert (len(found), {key for key, holds in found if not holds}) == (4169, RECAST)  # docs/details.md quotes the number


def swapped_years(facts):
    """Filings where a figure is the one that other filings give for the period a year earlier or later, and vice versa.

    Two such figures can be a coincidence, as in Procter & Gamble's research expense in whole billions.
    """
    hits = Counter()
    others, filings = defaultdict(dict), defaultdict(dict)
    for f in facts:
        others[f.cik, f.tag, f.period][f.accn] = f.value
        filings[f.accn][f.cik, f.tag, f.period] = f.value
    for accn, figures in filings.items():
        for (cik, tag, period), value in figures.items():
            for (_, tag2, period2), value2 in figures.items():
                if (tag2, period2[10:]) == (tag, period[10:]) and 350 <= days(period[:10], period2[:10]) <= 380 and value != value2:
                    here, there = ({v for a, v in others[cik, tag, p].items() if a != accn} for p in (period, period2))
                    hits[accn] += value in there and value2 in here and value not in here
    return {accn for accn, n in hits.items() if n > 2}


def test_no_filing_swaps_two_years(store):
    assert swapped_years(store.facts) == set()


def test_no_figure_has_the_wrong_sign(store):
    values = defaultdict(set)
    for f in store.facts:
        values[f.cik, f.metric, f.period].add(f.value)
        assert f.value >= 0 or f.metric in ("net income", "operating income", "operating cash flow", "shareholders' equity"), f.id
    assert [key for key, found in values.items() if any(v and -v in found for v in found)] == []


def narrower_lines(facts):
    """Filings that give only net sales where another one gives the same net sales and a higher total."""
    by_period = defaultdict(lambda: defaultdict(dict))
    for f in facts:
        by_period[f.cik, f.metric, f.period][f.accn][f.tag] = f.value
    for (_, metric, _), filings in by_period.items():
        order = METRICS[metric][0]
        for accn, lines in filings.items():
            first = min(lines, key=order.index)
            for other in filings.values():
                if any(tag in other and not close("value", other[tag], lines[first]) for tag in order[:order.index(first)]) and (
                        close("value", other.get(first, 0), lines[first])):
                    yield accn


def test_no_filing_gives_only_a_part_of_a_metric(store):
    assert set(narrower_lines(store.facts)) == set()


def test_the_checks_find_the_figures_that_are_left_out():
    raw = read()
    assert swapped_years(raw) == {"0001193125-13-028520"}  # Amazon
    assert {"0001193125-11-083157", "0001193125-12-134679"} <= set(narrower_lines(raw))  # Walmart
    signs = {f.accn for f in raw if f.value < 0 and f.metric == "research and development expense"}
    assert signs == {"0000018230-09-000331"}  # Caterpillar
    equity = {f.accn: f.value for f in raw if (f.cik, f.metric, f.period) == (MCDONALDS, "shareholders' equity", "2018-03-31")}
    assert equity == {"0000063908-18-000025": -4718.8e6, "0000063908-19-000039": -4718.8e6, "0000063908-19-000062": 4718.8e6}


@pytest.mark.parametrize("cik, metric, end, millions", [
    (AMAZON, "net income", "2011-06-30", 191),  # the 10-K of 2013-01-30 says 7, which is 2012's
    (AMAZON, "revenue", "2012-06-30", 12_834),
    (310158, "net income", "2009-06-30", 1_556.3),  # Merck; its CIK reported Schering-Plough's 671 at the time
    (1108524, "net income", "2019-01-31", 362),  # Salesforce; a 10-Q says 392, which is the next quarter's
    (4962, "shareholders' equity", "2016-03-31", 20_727),  # American Express; a 10-Q says 20,501, which is December's
    (4962, "operating cash flow", "2010-03-31", 2_262),  # a 10-Q says 2,300, from a text
])
def test_quarters_that_a_wrong_figure_would_have_replaced(store, cik, metric, end, millions):
    assert store.lookup(cik, metric, end, TODAY, "quarter").value == millions * 1e6


def test_a_recast_in_an_8k_counts_from_its_date(store):
    # Coca-Cola's 10-K said 31,856m. Its 8-K of 2019-09-20 recast the year, and so did the next 10-K.
    for day, millions in (("2019-09-19", 31_856), ("2019-09-20", 34_300), ("2020-02-24", 34_300)):
        assert store.lookup(COCA_COLA, "revenue", "2018-12-31", day).value == millions * 1e6


def test_merck_has_no_quarter_from_before_the_merger(store):
    assert store.lookup(310158, "net income", "2009-06-30", "2010-01-01", "quarter") is None


def test_a_figure_in_whole_billions_does_not_replace_the_exact_one(store):
    assert store.lookup(51143, "revenue", "2019-12-31", "2020-12-31").value == 77_147e6  # a 10-Q of 2020 says 77,000
    assert store.lookup(4962, "total assets", "2015-03-31", TODAY, "quarter").value == 154_684e6


def test_walmart_keeps_its_total_revenue_after_a_10k_with_net_sales(store):
    # The 10-K of 2011-03-30 gives 103,016m of net sales for a quarter with 103,726m of revenue.
    assert store.lookup(WALMART, "revenue", "2010-07-31", "2011-04-30", "quarter").value == 103_726e6


# The question and its right answer.

def test_the_question_says_quarter(questions):
    for q in questions:
        words = "quarter ended" if q.scope.span == "quarter" else "fiscal year ended"
        assert f"{words} {q.scope.periods[0]}" in q.text
        assert ("from the same quarter a year earlier" in q.text) == (q.scope.span == "quarter" and q.scope.op == "growth")


def test_growth_compares_with_the_same_quarter_a_year_earlier(store, questions):
    asked = [q for q in questions if (q.scope.op, q.scope.span) == ("growth", "quarter")]
    assert asked and all(357 <= days(q.scope.periods[1], q.scope.periods[0]) <= 372 for q in asked)
    # Costco's first quarter ended on 2023-11-26 and, the year before, on 2022-11-20.
    text = "By how much did Costco's net income change in the quarter ended 2023-11-26 from the same quarter a year earlier"
    q = next(q for q in build(store, per_kind=10**6) if q.text.startswith(text))
    assert q.scope.periods == ("2023-11-26", "2022-11-20")
    assert q.expected.value == pytest.approx(1589 / 1364 - 1)


def test_a_balance_is_asked_about_once_for_each_day(store):
    for cik in COMPANIES:
        for metric, (_, balance) in METRICS.items():
            both = set(store.periods(cik, metric)) & set(store.periods(cik, metric, "quarter"))
            assert not (balance and both), (COMPANIES[cik], metric)


# The gate.

LAST_QUARTER = Scope(APPLE, "value", ("revenue",), ("2018-09-29",), "2018-12-31", "quarter")
THIRD_QUARTER = Scope(APPLE, "growth", ("net income",), ("2018-06-30", "2017-07-01"), "2018-08-01", "quarter")


def cite(store, scope, *periods, op=None):
    """The answer that takes these periods' figures from the newest filing on the date asked."""
    op = op or scope.op
    facts = store.latest(scope.cik, [(METRICS[scope.metrics[0]][0], p) for p in periods], scope.as_of)
    return Answer(compute(op, [f.value for f in facts]), op, tuple(f.id for f in facts))


def test_gate_tells_the_quarter_from_the_year_that_ends_the_same_day(store):
    quarter, year = cite(store, LAST_QUARTER, "2018-09-29/quarter"), cite(store, LAST_QUARTER, "2018-09-29")
    assert (quarter.value, year.value) == (62_900e6, 265_595e6)
    assert check(store, LAST_QUARTER, quarter) == []
    assert check(store, LAST_QUARTER, year) == [OTHER_PERIOD]
    whole_year = Scope(APPLE, "value", ("revenue",), ("2018-09-29",), "2018-12-31")
    assert check(store, whole_year, year) == []
    assert check(store, whole_year, quarter) == [OTHER_PERIOD]


def test_gate_tells_the_quarter_from_the_year_to_date(store):
    right = cite(store, THIRD_QUARTER, "2018-06-30/quarter", "2017-07-01/quarter")
    nine_months = cite(store, THIRD_QUARTER, "2018-06-30/nine-months", "2017-07-01/nine-months")
    assert check(store, THIRD_QUARTER, right) == []
    # Both come from the same 10-Q and add up, so nothing but the scope can tell.
    assert {c.split("/")[0] for c in right.cites} == {c.split("/")[0] for c in nine_months.cites}
    assert check(store, THIRD_QUARTER, nine_months, "tie") == []
    assert check(store, THIRD_QUARTER, nine_months) == [OTHER_PERIOD]


def test_gate_wants_the_same_quarter_a_year_earlier_and_not_the_one_before(store):
    scope = Scope(APPLE, "growth", ("revenue",), ("2018-09-29", "2017-09-30"), "2018-12-31", "quarter")
    # A 10-K with a table of quarters has both, so this too is one filing and right sums.
    before = cite(store, scope, "2018-09-29/quarter", "2018-06-30/quarter")
    assert len({c.split("/")[0] for c in before.cites}) == 1
    assert check(store, scope, before, "tie") == []
    assert check(store, scope, before) == [OTHER_PERIOD]


@pytest.mark.parametrize("name", ["neighbouring quarter", "year for quarter", "year to date for quarter", "quarter for year"])
def test_wrong_lengths_pass_everything_but_the_scope(store, questions, name):
    assert name in CORRUPTIONS
    rng = random.Random(1)
    wrong = [(q, a) for q in questions if (a := corrupt(store, q, name, rng)) and not is_correct(q, a)]
    assert len(wrong) >= 30
    assert all(q.scope.span == ("year" if name == "quarter for year" else "quarter") for q, _ in wrong)
    assert [q.text for q, a in wrong if check(store, q.scope, a, "tie")] == []
    assert [q.text for q, a in wrong if not check(store, q.scope, a)] == []


def test_a_note_says_that_a_figure_is_for_a_quarter(store):
    note = build_note(store, [(LAST_QUARTER, cite(store, LAST_QUARTER, "2018-09-29/quarter"))])
    assert "quarter ended 2018-09-29" in note and "fiscal year" not in note


def test_period_names():
    assert period_name("revenue", "2023-09-30", "year") == "2023-09-30"
    assert period_name("revenue", "2023-09-30", "quarter") == "2023-09-30/quarter"
    assert period_name("inventory", "2023-12-30", "quarter") == "2023-12-30"
