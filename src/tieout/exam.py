"""Builds exam questions whose right answer is known from the structured data."""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta

from .facts import COMPANIES, METRICS, Store

# A figure first filed this many days after its year ended, or sooner, comes from that year's own
# 10-K. Of the 1,489 combinations of company, metric and year in the data, 1,324 are first filed 23
# to 60 days after year end and 165 after 391 days or more, in a later year's 10-K. Nothing lies
# between, so any cut-off from 60 to 390 gives the same exam. 90 leaves room for a slower company
# without letting in a figure that first appears in a correction months later.
OWN_REPORT_DAYS = 90


@dataclass(frozen=True)
class Scope:
    """What the user asked about. Taken from the question, never from a document."""
    cik: int
    op: str
    metrics: tuple[str, ...]  # (numerator, denominator) for a ratio
    periods: tuple[str, ...]  # (later, earlier) for growth
    as_of: str

    def wants(self) -> list[tuple[tuple[str, ...], str]]:
        return [(METRICS[m][0], p) for m in self.metrics for p in self.periods]


@dataclass(frozen=True)
class Answer:
    """What an analyst hands over: a value, how it was computed and from which facts.

    value=None means "not reported as of that date". `cites` is in operand order:
    (later, earlier) for growth, (numerator, denominator) for a ratio.
    """
    value: float | None
    op: str = "value"
    cites: tuple[str, ...] = ()


@dataclass(frozen=True)
class Question:
    kind: str
    text: str
    scope: Scope
    expected: Answer


def compute(op: str, values: list[float]) -> float:
    if op == "value":
        (v,) = values
        return v
    a, b = values
    return a / b - 1 if op == "growth" else a / b


def close(op: str, a: float, b: float) -> bool:
    """Allow for rounding: 0.05% of a dollar figure, 0.05 points of a percentage."""
    return abs(a - b) <= (5e-4 * abs(b) if op == "value" else 5e-4)


def possessive(name: str) -> str:
    """Apple -> Apple's; a name that is already possessive, like McDonald's, stays as it is."""
    if name.endswith("'s"):
        return name
    return name + ("'" if name.endswith("s") else "'s")


def is_correct(q: Question, a: Answer) -> bool:
    if q.expected.value is None or a.value is None:
        return q.expected.value is None and a.value is None
    return close(q.expected.op, a.value, q.expected.value)


def year_before(end: str, periods: list[str]) -> str | None:
    d = date.fromisoformat(end)
    return next((p for p in periods if 357 <= (d - date.fromisoformat(p)).days <= 372), None)


def not_yet_reported(store: Store, scope: Scope) -> bool:
    """Can the data show that no 10-K had reported the answer by the date asked?

    A figure missing from the data is not proof: the company may have reported it under a tag that
    is not collected, or in a 10-K that is not in the data. There is proof when the year was not over,
    or when the first filing in the data is that year's own 10-K and came after the date. One such
    figure is enough, because a growth rate or ratio needs both. Earnings releases are not in the
    data, so a figure can have been public before its 10-K.
    """
    for tags, end in scope.wants():
        if scope.as_of <= end:
            return True
        first = min((f.filed for tag in tags for f in store.vintages(scope.cik, tag, end)), default=None)
        if first and scope.as_of < first and (date.fromisoformat(first) - date.fromisoformat(end)).days <= OWN_REPORT_DAYS:
            return True
    return False


def _ask(store: Store, kind: str, cik: int, metrics: tuple[str, ...], periods: tuple[str, ...],
         as_of: str, op: str) -> Question | None:
    scope = Scope(cik, op, metrics, periods, as_of)
    facts = store.latest(cik, scope.wants(), as_of)
    if op != "value" and (not facts or facts[-1].value <= 0):
        return None  # growth or margin on a zero or negative base is not meaningful
    if not facts and not not_yet_reported(store, scope):
        return None  # the company may have reported it, so "not reported" is not known to be right
    name = possessive(COMPANIES[cik])
    what = {"value": f"What was {name} {metrics[0]} for the fiscal year ended {periods[0]}",
            "growth": f"By how much did {name} {metrics[0]} change in the fiscal year ended {periods[0]}",
            "ratio": f"What was {name} {metrics[0]} as a share of {metrics[-1]} for the fiscal year ended {periods[0]}"}[op]
    expected = Answer(compute(op, [f.value for f in facts]), op, tuple(f.id for f in facts)) if facts else Answer(None)
    return Question(kind, f"{what}, as known on {as_of}?", scope, expected)


def build(store: Store, seed: int = 7, per_kind: int = 100) -> list[Question]:
    today = max(f.filed for f in store.facts)
    pools: dict[str, list[Question]] = {k: [] for k in ("lookup", "growth", "margin", "restated", "too early")}

    def add(*args):
        q = _ask(store, *args)
        if q:
            pools[q.kind].append(q)

    for cik in COMPANIES:
        for metric in METRICS:
            periods = store.periods(cik, metric)
            for end in periods:
                add("lookup", cik, (metric,), (end,), today, "value")
                prev = year_before(end, periods)
                if prev:
                    add("growth", cik, (metric,), (end, prev), today, "growth")
                if metric in ("net income", "operating income"):
                    add("margin", cik, (metric, "revenue"), (end,), today, "ratio")
                first = min(f.filed for f in store.facts if f.cik == cik and f.metric == metric and f.end == end)
                day_before = (date.fromisoformat(first) - timedelta(days=1)).isoformat()
                add("too early", cik, (metric,), (end,), day_before, "value")
                for f in store.facts:
                    if (f.cik, f.metric, f.end) != (cik, metric, end):
                        continue
                    before = (date.fromisoformat(f.filed) - timedelta(days=1)).isoformat()
                    old, new = store.lookup(cik, metric, end, before), store.lookup(cik, metric, end, f.filed)
                    if old and new and not close("value", old.value, new.value) and new.id == f.id:
                        add("restated", cik, (metric,), (end,), before, "value")
                        add("restated", cik, (metric,), (end,), f.filed, "value")
    rng = random.Random(seed)
    return [q for pool in pools.values() for q in rng.sample(pool, min(per_kind, len(pool)))]
