"""T23: figures whose tag does not mean what its name says are kept out of the store."""
import json

import pytest

from tieout.exam import Answer, Scope
from tieout.facts import COMPANIES, DATA, Fact, Store
from tieout.gate import check

JNJ, RND = 200406, "research and development expense"
DRUG_COMPANIES = {JNJ: "Johnson & Johnson", 78003: "Pfizer", 310158: "Merck", 318154: "Amgen"}


def steps(store):
    """The largest change factor between neighbouring years of research and development expense, by company."""
    out = {}
    for cik in COMPANIES:
        found = [store.lookup(cik, RND, end, "2026-12-31") for end in store.periods(cik, RND)]
        pairs = [sorted((a.value, b.value)) for a, b in zip(found, found[1:])]
        if pairs:
            out[COMPANIES[cik]] = max(high / low if low else float("inf") for low, high in pairs)
    return out


def shares(store):
    """Research and development expense as a share of revenue, by company, for every year with both."""
    out = {}
    for cik in COMPANIES:
        for end in store.periods(cik, RND):
            found = [store.lookup(cik, metric, end, "2026-12-31") for metric in (RND, "revenue")]
            if all(found):
                out.setdefault(cik, []).append(found[0].value / found[1].value)
    return out


@pytest.fixture(scope="module")
def raw():
    return Store([Fact(**row) for row in json.loads(DATA.read_text())])


def test_the_jumps_in_research_expense_are_known(raw):
    # Johnson & Johnson's tag holds 0, 0, 483m, 1,841m and 109m in fiscal 2021 to 2025. Merck's went
    # from 13,548m to 30,531m in 2023, a year of large purchases that its own line includes.
    assert {name: f"{step:.1f}" for name, step in steps(raw).items() if step > 2} == {"Johnson & Johnson": "inf", "Merck": "2.3"}


def test_its_figures_are_a_smaller_share_of_revenue_than_at_any_other_drug_company(raw):
    # docs/details.md quotes these shares.
    odd = [raw.vintages(JNJ, "ResearchAndDevelopmentExpense", end)[-1] for end in ("2023-12-31", "2024-12-29")]
    odd = [f.value / raw.lookup(JNJ, "revenue", f.end, "2026-12-31").value for f in odd]
    by_company = shares(Store.load())
    ours = by_company[JNJ]
    others = [s for cik in DRUG_COMPANIES if cik != JNJ for s in by_company[cik]]
    assert [f"{s:.1%}" for s in odd] == ["0.6%", "2.1%"]
    assert (f"{min(others):.1%}", f"{max(others):.1%}") == ("11.3%", "50.8%")
    # The figures used instead are of the size expected of a drug company.
    assert (f"{min(ours):.1%}", f"{max(ours):.1%}") == ("12.7%", "19.4%")


@pytest.mark.parametrize("end, millions", [("2019-12-29", 11355), ("2023-12-31", 15085), ("2024-12-29", 17232)])
def test_its_research_expense_comes_from_the_tag_without_acquired_research(end, millions):
    fact = Store.load().lookup(JNJ, RND, end, "2026-12-31")
    assert (fact.tag, fact.value) == ("ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost", millions * 1e6)


def test_loaded_figures_leave_it_out(raw):
    store = Store.load()
    dropped = [f for f in raw.facts if f.cik == JNJ and f.metric == RND and f.id not in store.by_id]
    assert len(dropped) == 9 and {f.tag for f in dropped} == {"ResearchAndDevelopmentExpense"}
    assert all(f.value for f in store.facts)


def test_gate_does_not_vouch_for_the_misleading_figure(raw):
    fact = raw.lookup(JNJ, RND, "2023-12-31", "2026-12-31")
    scope = Scope(JNJ, "value", (RND,), ("2023-12-31",), "2026-12-31")
    answer = Answer(fact.value, "value", (fact.id,))
    assert check(raw, scope, answer) == []
    assert check(Store.load(), scope, answer) == ["cites a fact that does not exist"]
