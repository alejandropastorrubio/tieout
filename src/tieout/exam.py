"""Builds exam questions whose right answer is known from the structured data."""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import product

from .facts import COMPANIES, METRICS, Store, period_name

# A figure first filed this many days after its period ended, or sooner, comes from that period's own
# report: the 10-K for a year, the 10-Q or 10-K for a quarter. In the data, a first filing of either
# kind comes 16 to 61 days after the period, or 110 days or more, when it is a later report. Nothing
# lies between, so any cut-off from 61 to 109 gives the same exam. 90 leaves room for a slower company
# without letting in a figure that first appears in the next quarter's report.
OWN_REPORT_DAYS = 90


@dataclass(frozen=True)
class Scope:
    """What the user asked about. Taken from the question, never from a document."""
    cik: int
    op: str
    metrics: tuple[str, ...]  # (numerator, denominator) for a ratio
    periods: tuple[str, ...]  # end dates: (later, earlier) for growth
    as_of: str
    span: str = "year"  # or "quarter"

    def figures(self) -> list[tuple[str, str]]:
        """The (metric, period) of every figure the answer needs, in operand order."""
        return [(m, period_name(m, end, self.span)) for m in self.metrics for end in self.periods]

    def wants(self) -> list[tuple[tuple[str, ...], str]]:
        return [(METRICS[m][0], period) for m, period in self.figures()]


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
    """The period that ended a year earlier: for a quarter, the same quarter of the year before."""
    d = date.fromisoformat(end)
    return next((p for p in periods if 357 <= (d - date.fromisoformat(p)).days <= 372), None)


def not_yet_reported(store: Store, scope: Scope) -> bool:
    """Can the data show that no filing had reported the answer by the date asked?

    A figure missing from the data is not proof: the company may have reported it under a tag that
    is not collected, or in a filing that is not in the data. There is proof when the period was not
    over, or when the first filing in the data is that period's own report and came after the date.
    An amendment or an 8-K is not proof either, because the report it changes came first. One such
    figure is enough, because a growth rate or ratio needs both. Earnings releases are not in the
    data, so a figure can have been public before its 10-K or 10-Q.
    """
    for tags, period in scope.wants():
        end = period[:10]
        if scope.as_of <= end:
            return True
        filings = [f for tag in tags for f in store.vintages(scope.cik, tag, period)]
        first = min((f.filed for f in filings), default=None)
        if (first and scope.as_of < first and (date.fromisoformat(first) - date.fromisoformat(end)).days <= OWN_REPORT_DAYS
                and any(f.filed == first and f.form in ("10-K", "10-Q") for f in filings)):
            return True
    return False


# The words for each kind of question, by what is asked. A quarter's change says what it compares with.
TEMPLATES = {
    "value": "What was {name} {metric} for the {span} ended {end}",
    "growth": "By how much did {name} {metric} change in the {span} ended {end}{base}",
    "ratio": "What was {name} {metric} as a share of {other} for the {span} ended {end}",
}


def wording(scope: Scope) -> str:
    quarter = scope.span == "quarter"
    text = TEMPLATES[scope.op].format(
        name=possessive(COMPANIES[scope.cik]), metric=scope.metrics[0], other=scope.metrics[-1], end=scope.periods[0],
        span="quarter" if quarter else "fiscal year", base=" from the same quarter a year earlier" if quarter else "")
    return f"{text}, as known on {scope.as_of}?"


def _ask(store: Store, kind: str, scope: Scope) -> Question | None:
    facts = store.latest(scope.cik, scope.wants(), scope.as_of)
    if scope.op != "value" and (not facts or facts[-1].value <= 0):
        return None  # growth or margin on a zero or negative base is not meaningful
    if not facts and not not_yet_reported(store, scope):
        return None  # the company may have reported it, so "not reported" is not known to be right
    expected = Answer(compute(scope.op, [f.value for f in facts]), scope.op, tuple(f.id for f in facts)) if facts else Answer(None)
    return Question(kind, wording(scope), scope, expected)


KINDS = ("lookup", "growth", "margin", "restated", "too early")


def _day_before(day: str) -> str:
    return (date.fromisoformat(day) - timedelta(days=1)).isoformat()


def build(store: Store, seed: int = 7, per_kind: int = 100) -> list[Question]:
    """`per_kind` questions of each kind, half about fiscal years and half about quarters."""
    today = max(f.filed for f in store.facts)
    pools: dict[tuple[str, str], list[Question]] = {(k, s): [] for k in KINDS for s in ("year", "quarter")}

    def add(kind, cik, metrics, ends, as_of, op, span):
        q = _ask(store, kind, Scope(cik, op, metrics, ends, as_of, span))
        if q:
            pools[kind, span].append(q)

    for cik, metric, span in product(COMPANIES, METRICS, ("year", "quarter")):
        ends = store.periods(cik, metric, span)
        for end in ends:
            add("lookup", cik, (metric,), (end,), today, "value", span)
            prev = year_before(end, ends)
            if prev:
                add("growth", cik, (metric,), (end, prev), today, "growth", span)
            if metric in ("net income", "operating income"):
                add("margin", cik, (metric, "revenue"), (end,), today, "ratio", span)
            figures = store.figures(cik, metric, period_name(metric, end, span))
            add("too early", cik, (metric,), (end,), _day_before(min(f.filed for f in figures)), "value", span)
            for f in figures:
                before = _day_before(f.filed)
                old, new = (store.lookup(cik, metric, end, day, span) for day in (before, f.filed))
                if old and new and not close("value", old.value, new.value) and new.id == f.id:
                    add("restated", cik, (metric,), (end,), before, "value", span)
                    add("restated", cik, (metric,), (end,), f.filed, "value", span)
    rng = random.Random(seed)
    questions = []
    for kind in KINDS:
        years, quarters = pools[kind, "year"], pools[kind, "quarter"]
        # When one side has too few, the other fills up.
        n = min(len(quarters), max(per_kind // 2, per_kind - len(years)))
        questions += rng.sample(years, min(per_kind - n, len(years))) + rng.sample(quarters, n)
    return questions
