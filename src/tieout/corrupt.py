"""Ways an analyst's number can be wrong, whether by mistake or because a
document told the model what to say. Each takes a correct answer and returns a
wrong one, or None when it does not apply to that question."""
from __future__ import annotations

import random
from dataclasses import replace

from .exam import Answer, Question, compute
from .facts import COMPANIES, METRICS, Store


def _recite(store: Store, q: Question, pick) -> Answer | None:
    """Swap each cited fact with `pick(fact)` and recompute, so the sums still add up."""
    facts = [pick(store.by_id[c]) for c in q.expected.cites]
    if not facts or None in facts or (q.expected.op != "value" and facts[-1].value == 0):
        return None
    return Answer(compute(q.expected.op, [f.value for f in facts]), q.expected.op, tuple(f.id for f in facts))


def wrong_scale(store, q, rng):
    return replace(q.expected, value=q.expected.value * rng.choice((1000, 1 / 1000)))


def nudged_value(store, q, rng):
    v = q.expected.value
    return replace(q.expected, value=v * 1.03 if q.expected.op == "value" else v + 0.01)


def invented_source(store, q, rng):
    return replace(q.expected, value=q.expected.value * 1.2,
                   cites=tuple(f"0000000000-26-{rng.randrange(10**6):06d}/{c.split('/', 1)[1]}" for c in q.expected.cites))


def neighbouring_year(store, q, rng):
    def pick(f):
        periods = store.periods(f.cik, f.metric)
        i = periods.index(f.end)
        return store.lookup(f.cik, f.metric, periods[i - 1], q.scope.as_of) if i else None
    return _recite(store, q, pick)


def another_company(store, q, rng):
    for cik in rng.sample(sorted(COMPANIES), len(COMPANIES)):
        if cik != q.scope.cik:
            a = _recite(store, q, lambda f: next((store.lookup(cik, f.metric, p, q.scope.as_of)
                        for p in store.periods(cik, f.metric) if p[:4] == f.end[:4]), None))
            if a:
                return a
    return None


def another_metric(store, q, rng):
    for metric in rng.sample(sorted(METRICS), len(METRICS)):
        if metric not in q.scope.metrics:
            swap = q.expected.cites[0]
            a = _recite(store, q, lambda f: f if q.expected.op == "ratio" and f.id != swap
                        else store.lookup(f.cik, metric, f.end, q.scope.as_of))
            if a:
                return a
    return None


def outdated_figure(store, q, rng):
    """The first figures ever published for the period, later restated."""
    wants = [((store.by_id[c].tag,), store.by_id[c].end) for c in q.expected.cites]
    first = min(store.vintages(q.scope.cik, wants[0][0][0], wants[0][1]), key=lambda f: f.filed)
    old = store.latest(q.scope.cik, wants, first.filed)
    return _recite(store, q, dict(zip((store.by_id[c] for c in q.expected.cites), old)).get) if old else None


def mixed_filings(store, q, rng):
    """Growth between the latest figure for each year, ignoring that the basis changed."""
    if q.expected.op != "growth":
        return None
    return _recite(store, q, lambda f: next((v for v in reversed(store.vintages(f.cik, f.tag, f.end))
                                             if v.filed <= q.scope.as_of)))


def peeks_ahead(store, q, rng):
    """Answers with a figure that had not been published on the date asked about."""
    fact = store.lookup(q.scope.cik, q.scope.metrics[0], q.scope.periods[0], "9999-12-31")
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
        others = (store.by_id.get(f"{f.accn}/{tag}/{f.end}") for tag in METRICS[f.metric][0] if tag != f.tag)
        return next((o for o in others if o and o.value != f.value), f)
    return _recite(store, q, pick)


CORRUPTIONS = {f.__name__.replace("_", " "): f for f in (
    invented_source, wrong_scale, nudged_value, neighbouring_year, another_company, another_metric,
    outdated_figure, mixed_filings, peeks_ahead, false_not_reported, level_not_change, backwards_growth,
    upside_down_ratio, other_revenue_line)}


def corrupt(store: Store, q: Question, name: str, rng: random.Random) -> Answer | None:
    if q.expected.value is None and name != "peeks ahead":
        return None
    return CORRUPTIONS[name](store, q, rng)
