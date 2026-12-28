"""Checks an answer before anyone reads it. Ordinary code, no model involved.

Each level adds to the one before, so the results show what each check buys:

  none    accept everything
  cite    every cited fact exists
  tie     recomputing from the cited facts gives the stated value
  scope   the cited facts are the ones the user asked about, as of the date asked

A period is an end date and a length, so a full year or a year to date does not pass for the
quarter that ends the same day.
"""
from __future__ import annotations

from .exam import Answer, Scope, close, compute, not_yet_reported
from .facts import Fact, Store

LEVELS = ("none", "cite", "tie", "scope")


def _same(answer: Answer, cited: list[Fact], right: list[Fact] | None) -> bool:
    """Do these figures give the same answer? Filings repeat old figures rounded to a million, so
    each figure, and the answer they give together, may differ by the exam's own tolerance."""
    return (right is not None and all(close("value", c.value, r.value) for c, r in zip(cited, right, strict=True))
            and close(answer.op, answer.value, compute(answer.op, [r.value for r in right])))


def check(store: Store, scope: Scope, answer: Answer, level: str = "scope") -> list[str]:
    """Reasons to reject the answer. An empty list means it passes."""
    depth = LEVELS.index(level)
    if depth == 0:
        return []
    if answer.value is None:
        if depth < 3:
            return []
        if store.latest(scope.cik, scope.wants(), scope.as_of):
            return ["says not reported, but it was"]
        return [] if not_yet_reported(store, scope) else ["says not reported, but our data cannot show that"]
    facts = [store.by_id.get(c) for c in answer.cites]
    if not facts or None in facts:
        return ["cites a fact that does not exist"]
    if depth == 1:
        return []
    if len(facts) != (1 if answer.op == "value" else 2):
        return ["wrong number of facts for this calculation"]
    if answer.op != "value" and facts[-1].value == 0:
        return ["divides by a figure of zero"]
    if not close(answer.op, answer.value, compute(answer.op, [f.value for f in facts])):
        return ["stated value does not follow from the cited facts"]
    if depth == 2:
        return []
    problems = []
    if answer.op != scope.op:
        problems.append("answers a different question")
    if any(f.cik != scope.cik for f in facts):
        problems.append("different company")
    if [(f.metric, f.period) for f in facts] != scope.figures():
        problems.append("different metric or period, or in the wrong order")
    if len({f.accn for f in facts}) > 1:
        problems.append("figures taken from different filings")
    if any(f.filed > scope.as_of for f in facts):
        problems.append("filed after the date asked about")
    elif not problems and not _same(answer, facts, store.latest(scope.cik, scope.wants(), scope.as_of)):
        # The newest filing decides, under the first tag of the metric it has, as for the expected answer.
        # So a figure can be out of date because a later filing restated it under the cited tag, or
        # recast it under another one (Microsoft moved fiscal 2016-17 revenue from SalesRevenueNet to
        # RevenueFromContractWithCustomerExcludingAssessedTax). Or it was never the one asked about: a
        # filing can have several lines for a metric, e.g. total revenue and net sales.
        line = store.in_filing(scope.cik, facts[0].accn, scope.wants())
        problems.append("superseded by a later filing" if _same(answer, facts, line)
                        else "a different line of the same metric")
    return problems
