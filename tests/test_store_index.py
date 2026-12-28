"""T28: the store is indexed once, so the exam's cost grows with the data and not with its square."""
from dataclasses import replace

from tieout import exam
from tieout.exam import build
from tieout.facts import COMPANIES, METRICS, Store, span


class CountedList(list):
    """A list that counts how many times someone goes through it."""
    passes = 0

    def __iter__(self):
        self.passes += 1
        return super().__iter__()


def test_the_indexes_hold_what_a_search_of_every_fact_finds():
    store = Store.load()
    for cik in COMPANIES:
        assert store.company(cik) == [f for f in store.facts if f.cik == cik]
        for metric in METRICS:
            found = [f for f in store.facts if (f.cik, f.metric) == (cik, metric)]
            for period in {f.period for f in found}:
                assert store.figures(cik, metric, period) == [f for f in found if f.period == period]
            ends = [store.periods(cik, metric, kind) for kind in ("year", "quarter")]
            if METRICS[metric][1]:
                assert sorted(sum(ends, [])) == sorted({f.end for f in found})  # each balance is one or the other
            else:
                assert ends == [sorted({f.end for f in found if span(f.start, f.end) == kind}) for kind in ("year", "quarter")]


def test_what_is_not_in_the_data_gives_empty_lists():
    store = Store([])
    assert store.company(1) == store.periods(1, "revenue") == store.figures(1, "revenue", "2020-12-31") == []


def test_changing_a_returned_list_does_not_change_the_store():
    store = Store.load()
    cik = next(iter(COMPANIES))
    end = store.periods(cik, "revenue")[0]
    for get in (lambda: store.company(cik), lambda: store.figures(cik, "revenue", end), lambda: store.periods(cik, "revenue")):
        before = get()
        get().clear()
        assert before and get() == before


def test_the_exam_goes_through_the_facts_once_however_many_companies_there_are(monkeypatch):
    """Counted instead of timed, because a time depends on the machine."""
    facts = Store.load().facts
    copies = [{cik + n * 10**8: name for cik, name in COMPANIES.items()} for n in range(4)]
    four_times = {cik: name for copy in copies for cik, name in copy.items()}
    big = Store([replace(f, cik=f.cik + n * 10**8, accn=f"{n}-{f.accn}") for n in range(4) for f in facts])
    small = len(build(Store(facts), per_kind=10**6))
    monkeypatch.setattr(exam, "COMPANIES", four_times)
    big.facts = CountedList(big.facts)
    assert len(build(big, per_kind=10**6)) == 4 * small
    assert big.facts.passes == 1
