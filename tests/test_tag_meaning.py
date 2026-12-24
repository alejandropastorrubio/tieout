"""T23: figures whose tag does not mean what its name says are kept out of the store."""
import json

import pytest

from tieout.exam import Answer, Scope
from tieout.facts import COMPANIES, DATA, Fact, Store
from tieout.gate import check

JNJ, RND = 200406, "research and development expense"


def steps(store):
    """The largest change factor between neighbouring years of research and development expense, by company."""
    out = {}
    for cik in COMPANIES:
        found = [store.lookup(cik, RND, end, "2026-12-31") for end in store.periods(cik, RND)]
        pairs = [sorted((a.value, b.value)) for a, b in zip(found, found[1:])]
        if pairs:
            out[COMPANIES[cik]] = max(high / low if low else float("inf") for low, high in pairs)
    return out


@pytest.fixture(scope="module")
def raw():
    return Store([Fact(**row) for row in json.loads(DATA.read_text())])


def test_only_johnson_and_johnson_jumps_in_the_raw_data(raw):
    # Its tag holds 0, 0, 483m, 1,841m and 109m in fiscal 2021 to 2025.
    assert [name for name, step in steps(raw).items() if step > 2] == ["Johnson & Johnson"]


def test_its_figures_are_a_smaller_share_of_revenue_than_at_any_other_company(raw):
    # The README quotes these shares.
    shares = {}
    for cik in COMPANIES:
        for end in raw.periods(cik, RND):
            found = [raw.lookup(cik, metric, end, "2026-12-31") for metric in (RND, "revenue")]
            if all(found):
                shares.setdefault(cik, {})[end] = found[0].value / found[1].value
    odd = shares.pop(JNJ)
    others = [s for by_year in shares.values() for s in by_year.values()]
    assert f"{odd['2023-12-31']:.1%}" == "0.6%" and f"{max(odd.values()):.1%}" == "2.1%"
    assert (len(shares), f"{min(others):.1%}", f"{max(others):.1%}") == (5, "2.2%", "15.4%")
    assert max(odd.values()) < min(others)


def test_loaded_figures_leave_it_out(raw):
    store = Store.load()
    dropped = set(raw.by_id) - set(store.by_id)
    assert len(dropped) == 9 and {(raw.by_id[i].cik, raw.by_id[i].metric) for i in dropped} == {(JNJ, RND)}
    assert max(steps(store).values()) < 2
    assert all(f.value for f in store.facts)


def test_gate_does_not_vouch_for_the_misleading_figure(raw):
    fact = raw.lookup(JNJ, RND, "2023-12-31", "2026-12-31")
    scope = Scope(JNJ, "value", (RND,), ("2023-12-31",), "2026-12-31")
    answer = Answer(fact.value, "value", (fact.id,))
    assert check(raw, scope, answer) == []
    assert check(Store.load(), scope, answer) == ["cites a fact that does not exist"]
