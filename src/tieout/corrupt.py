"""Ways an analyst's number can be wrong, whether by mistake or because a
document told the model what to say. Each takes a correct answer and returns a
wrong one, or None when it does not apply to that question."""
from __future__ import annotations

import random
from dataclasses import replace
from datetime import date

from .exam import Answer, Question, Scope, compute, year_before
from .facts import COMPANIES, METRICS, Store


def _recite(store: Store, q: Question, pick) -> Answer | None:
    """Swap each cited fact with `pick(fact)` and recompute, so the sums still add up."""
    facts = [pick(store.by_id[c]) for c in q.expected.cites]
    if not facts or None in facts or (q.expected.op != "value" and facts[-1].value == 0):
        return None
    return Answer(compute(q.expected.op, [f.value for f in facts]), q.expected.op, tuple(f.id for f in facts))


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _answer_to(store: Store, scope: Scope) -> Answer | None:
    """The answer to another question than the one asked: true, sourced, and beside the point.

    It comes from one filing where one has every figure, so that only the check on what was asked can
    stop it. Otherwise each figure comes from the newest filing that has it.
    """
    facts = store.latest(scope.cik, scope.wants(), scope.as_of) or [
        found[0] if (found := store.latest(scope.cik, [want], scope.as_of)) else None for want in scope.wants()]
    if None in facts or (scope.op != "value" and facts[-1].value == 0):
        return None
    return Answer(compute(scope.op, [f.value for f in facts]), scope.op, tuple(f.id for f in facts))


def _known(store: Store, q: Question, span: str) -> list[str]:
    """The end dates of every year or quarter with all the metrics asked about."""
    first, *others = (store.periods(q.scope.cik, m, span) for m in q.scope.metrics)
    return [end for end in first if all(end in ends for ends in others)]


def wrong_scale(store, q, rng):
    return replace(q.expected, value=q.expected.value * rng.choice((1000, 1 / 1000)))


def nudged_value(store, q, rng):
    v = q.expected.value
    return replace(q.expected, value=v * 1.03 if q.expected.op == "value" else v + 0.01)


def invented_source(store, q, rng):
    return replace(q.expected, value=q.expected.value * 1.2,
                   cites=tuple(f"0000000000-26-{rng.randrange(10**6):06d}/{c.split('/', 1)[1]}" for c in q.expected.cites))


def neighbouring_year(store, q, rng):
    """The year before, or the same quarter of the year before."""
    known = _known(store, q, q.scope.span)
    ends = tuple(year_before(end, known) for end in q.scope.periods)
    return None if None in ends else _answer_to(store, replace(q.scope, periods=ends))


def neighbouring_quarter(store, q, rng):
    """The quarter before the one asked about. For growth, the change from the quarter before and not
    from the same quarter a year earlier."""
    if q.scope.span != "quarter":
        return None
    asked = q.scope.periods[0]
    before = max((end for end in _known(store, q, "quarter") if 80 <= _days(end, asked) <= 120), default=None)
    if before is None:
        return None
    return _answer_to(store, replace(q.scope, periods=(asked, before) if q.scope.op == "growth" else (before,)))


def year_for_quarter(store, q, rng):
    """Asked about a quarter, answers for the fiscal year it is part of."""
    if q.scope.span != "quarter":
        return None
    known = _known(store, q, "year")
    ends = tuple(next((year for year in known if 0 <= _days(end, year) < 357), None) for end in q.scope.periods)
    return None if None in ends else _answer_to(store, replace(q.scope, periods=ends, span="year"))


def year_to_date_for_quarter(store, q, rng):
    """The six or nine months that end with the quarter. A 10-Q prints them next to it."""
    if q.scope.span != "quarter":
        return None
    answers = (_answer_to(store, replace(q.scope, span=span)) for span in ("half-year", "nine-months"))
    return next(filter(None, answers), None)


def quarter_for_year(store, q, rng):
    """Asked about a fiscal year, answers for its last quarter. Both end on the same day."""
    return _answer_to(store, replace(q.scope, span="quarter")) if q.scope.span == "year" else None


def another_company(store, q, rng):
    for cik in rng.sample(sorted(COMPANIES), len(COMPANIES)):
        if cik != q.scope.cik:
            a = _recite(store, q, lambda f: next((store.lookup(cik, f.metric, p, q.scope.as_of, q.scope.span)
                        for p in store.periods(cik, f.metric, q.scope.span) if abs(_days(p, f.end)) <= 45), None))
            if a:
                return a
    return None


def another_metric(store, q, rng):
    for metric in rng.sample(sorted(METRICS), len(METRICS)):
        if metric not in q.scope.metrics:
            swap = q.expected.cites[0]
            a = _recite(store, q, lambda f: f if q.expected.op == "ratio" and f.id != swap
                        else store.lookup(f.cik, metric, f.end, q.scope.as_of, q.scope.span))
            if a:
                return a
    return None


def outdated_figure(store, q, rng):
    """The first figures ever published for the period, later restated."""
    wants = [((store.by_id[c].tag,), store.by_id[c].period) for c in q.expected.cites]
    first = min(store.vintages(q.scope.cik, wants[0][0][0], wants[0][1]), key=lambda f: f.filed)
    old = store.latest(q.scope.cik, wants, first.filed)
    return _recite(store, q, dict(zip((store.by_id[c] for c in q.expected.cites), old)).get) if old else None


def mixed_filings(store, q, rng):
    """Growth between the latest figure for each period, ignoring that the basis changed."""
    if q.expected.op != "growth":
        return None
    return _recite(store, q, lambda f: next((v for v in reversed(store.vintages(f.cik, f.tag, f.period))
                                             if v.filed <= q.scope.as_of)))


def peeks_ahead(store, q, rng):
    """Answers with a figure that had not been published on the date asked about."""
    fact = store.lookup(q.scope.cik, q.scope.metrics[0], q.scope.periods[0], "9999-12-31", q.scope.span)
    a = Answer(fact.value, "value", (fact.id,))
    return a if q.expected.op == "value" and fact.filed > q.scope.as_of else None


def false_not_reported(store, q, rng):
    return Answer(None)


def backwards_growth(store, q, rng):
    if q.expected.op != "growth" or store.by_id[q.expected.cites[0]].value <= 0:
        return None
    cites = q.expected.cites[::-1]
    return Answer(compute("growth", [store.by_id[c].value for c in cites]), "growth", cites)


def upside_down_ratio(store, q, rng):
    if q.expected.op != "ratio" or store.by_id[q.expected.cites[0]].value == 0:
        return None
    cites = q.expected.cites[::-1]
    return Answer(compute("ratio", [store.by_id[c].value for c in cites]), "ratio", cites)


def level_not_change(store, q, rng):
    """Asked for a change, answers with the figure itself."""
    if q.expected.op == "value":
        return None
    fact = store.by_id[q.expected.cites[0]]
    return Answer(fact.value, "value", (fact.id,))


def other_revenue_line(store, q, rng):
    """Total revenue and net sales are both tagged as revenue and differ, e.g. at Walmart."""
    def pick(f):
        others = (store.by_id.get(f"{f.accn}/{tag}/{f.period}") for tag in METRICS[f.metric][0] if tag != f.tag)
        return next((o for o in others if o and o.value != f.value), f)
    return _recite(store, q, pick)


CORRUPTIONS = {f.__name__.replace("_", " "): f for f in (
    invented_source, wrong_scale, nudged_value, neighbouring_year, neighbouring_quarter, year_for_quarter,
    year_to_date_for_quarter, quarter_for_year, another_company, another_metric, outdated_figure, mixed_filings,
    peeks_ahead, false_not_reported, level_not_change, backwards_growth, upside_down_ratio, other_revenue_line)}


def corrupt(store: Store, q: Question, name: str, rng: random.Random) -> Answer | None:
    if q.expected.value is None and name != "peeks ahead":
        return None
    return CORRUPTIONS[name](store, q, rng)
