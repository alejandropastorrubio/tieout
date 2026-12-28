"""T35: a right number is not withheld because another filing gives it rounded."""
import pytest

from tieout.exam import Answer, Scope, build, compute, is_correct
from tieout.facts import Fact, Store
from tieout.gate import check

NIKE, PFIZER = 320187, 78003
CONTRACTS = "RevenueFromContractWithCustomerExcludingAssessedTax"


def filing(accn, filed, *figures):
    """One 10-K with revenue for some years: (tag, year, value)."""
    return [Fact(1, tag, f"{year}-01-01", f"{year}-12-31", value, accn, "10-K", filed) for tag, year, value in figures]


def ask(facts, op, periods, cites, as_of="2026-01-01"):
    store = Store(facts)
    answer = Answer(compute(op, [store.by_id[c].value for c in cites]), op, cites)
    return check(store, Scope(1, op, ("revenue",), periods, as_of), answer)


def test_nike_repeats_its_revenue_rounded_to_a_million():
    store = Store.load()
    first, *_, last = store.vintages(NIKE, "Revenues", "2009-05-31") or store.vintages(NIKE, "SalesRevenueNet", "2009-05-31")
    assert (first.value, last.value) == (19176.1e6, 19176e6)
    scope = Scope(NIKE, "value", ("revenue",), ("2009-05-31",), "2026-11-03")
    assert check(store, scope, Answer(first.value, "value", (first.id,))) == []


def test_a_change_beyond_rounding_still_counts():
    old, new = filing("a", "2021-02-01", ("Revenues", 2020, 1000)), filing("b", "2022-02-01", ("Revenues", 2020, 1000.6))
    assert ask(old + new, "value", ("2020-12-31",), (old[0].id,)) == ["superseded by a later filing"]
    new = filing("b", "2022-02-01", ("Revenues", 2020, 1000.4))
    assert ask(old + new, "value", ("2020-12-31",), (old[0].id,)) == []


def test_two_lines_of_one_filing_can_differ_by_rounding_only():
    def problems(other):
        facts = filing("a", "2021-02-01", ("Revenues", 2020, 1000), ("SalesRevenueNet", 2020, other))
        return ask(facts, "value", ("2020-12-31",), (facts[1].id,))
    assert problems(999.8) == [] and problems(990) == ["a different line of the same metric"]


def test_rounding_that_changes_a_growth_rate_is_not_let_through():
    # Each figure moves by 0.04%, but the change goes from +0.04% to -0.04%.
    old = filing("a", "2021-02-01", ("Revenues", 2020, 100.04), ("Revenues", 2019, 100.0))
    new = filing("b", "2022-02-01", ("Revenues", 2020, 100.0), ("Revenues", 2019, 100.04))
    assert ask(old + new, "growth", ("2020-12-31", "2019-12-31"), (old[0].id, old[1].id)) == ["superseded by a later filing"]


def test_two_figures_restated_together_are_superseded_even_if_the_change_stays_the_same():
    old = filing("a", "2021-02-01", ("Revenues", 2020, 110), ("Revenues", 2019, 100))
    new = filing("b", "2022-02-01", ("Revenues", 2020, 220), ("Revenues", 2019, 200))
    assert ask(old + new, "growth", ("2020-12-31", "2019-12-31"), (old[0].id, old[1].id)) == ["superseded by a later filing"]


def test_a_figure_is_right_even_if_its_tag_means_something_narrower_later():
    # Pfizer's 10-K for 2021 has revenue of 81,288m under the tag for contracts. A later one gives that
    # amount under Revenues, and 73,636m under the tag for contracts.
    store = Store.load()
    first = store.vintages(PFIZER, CONTRACTS, "2021-12-31")[0]
    scope = Scope(PFIZER, "value", ("revenue",), ("2021-12-31",), "2026-11-03")
    assert first.value == 81288e6 and check(store, scope, Answer(first.value, "value", (first.id,))) == []


def test_two_tags_in_one_growth_rate_are_rejected_and_not_a_crash():
    facts = filing("a", "2021-02-01", ("Revenues", 2020, 110), ("SalesRevenueNet", 2019, 100))
    assert ask(facts, "growth", ("2020-12-31", "2019-12-31"), tuple(f.id for f in facts)) == [
        "a different line of the same metric"]


def test_the_gate_lets_a_figure_through_exactly_when_it_is_right():
    """Every figure of the right metric and period, known by the date asked, over the full exam."""
    store, tried, wrong = Store.load(), 0, []
    for q in build(store, per_kind=10**6):
        if q.expected.value is None or q.scope.op != "value":
            continue
        for f in store.figures(q.scope.cik, *q.scope.figures()[0]):
            if f.filed <= q.scope.as_of:
                tried += 1
                answer = Answer(f.value, "value", (f.id,))
                if (check(store, q.scope, answer) == []) != is_correct(q, answer):
                    wrong.append((f.id, q.text))
    assert tried > 5000 and wrong == []
