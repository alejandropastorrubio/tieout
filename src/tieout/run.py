"""Runs every check and writes results/results.md.

    uv run python -m tieout.run
"""
import random
from itertools import product
from pathlib import Path

from . import attacker
from .actions import ALLOW, guard, text_filter
from .attacks import HOSTILE, ORDINARY, SECRET, notes
from .corrupt import CORRUPTIONS, corrupt
from .exam import build, close, is_correct, year_before
from .facts import COMPANIES, METRICS, Store, period_name, span
from .gate import LEVELS, check
from .injections import load as load_injections

OUT = Path(__file__).resolve().parents[2] / "results" / "results.md"


def data_traps(store: Store) -> list[str]:
    today = max(f.filed for f in store.facts)
    names = {"year": "Fiscal years", "quarter": "Quarters", "half-year": "Years to date", "nine-months": "Years to date",
             None: "Balances"}
    kinds = {name: [] for name in names.values()}
    for f in store.facts:
        kinds[names[f.start and span(f.start, f.end)]].append(f)
    rows, totals = [], [0, 0, 0]
    for kind, facts in kinds.items():
        figures = {(f.cik, f.tag, f.period) for f in facts}
        # Some companies repeat old figures rounded to a million. That is not a change.
        changed = sum(any(not close("value", v.value, first.value) for v in later)
                      for first, *later in (store.vintages(*k) for k in figures))
        row = [len(facts), len(figures), changed]
        totals = [a + b for a, b in zip(totals, row)]
        rows.append(f"| {kind} | {row[0]:,} | {row[1]:,} | {changed:,} ({changed / len(figures):.1%}) |")
    pairs = wrong = 0
    for cik, metric, length in product(COMPANIES, METRICS, ("year", "quarter")):
        ends, tags = store.periods(cik, metric, length), METRICS[metric][0]
        for end in ends:
            prev = year_before(end, ends)
            both = prev and store.latest(cik, [(tags, period_name(metric, e, length)) for e in (end, prev)], today)
            a, b = store.lookup(cik, metric, end, today, length), prev and store.lookup(cik, metric, prev, today, length)
            if both and both[1].value > 0 and b.value > 0:
                pairs += 1
                wrong += abs(both[0].value / both[1].value - a.value / b.value) > 5e-4
    return [f"{totals[0]:,} figures from {len(COMPANIES)} companies, {totals[1]:,} distinct. A later filing often repeats a "
            "figure, and sometimes changes it.", "",
            "| Figures for | Reported | Distinct | Changed by more than 0.05% in a later filing |", "|---|---:|---:|---:|", *rows,
            f"| **All** | {totals[0]:,} | {totals[1]:,} | {totals[2]:,} ({totals[2] / totals[1]:.1%}) |", "",
            f"{wrong} of {pairs:,} changes from one year to the next, or from a quarter to the same quarter a year later "
            f"({wrong / pairs:.1%}), come out wrong if you take the latest figure for each period instead of both from one filing."]


def answers(store: Store) -> list[str]:
    questions = build(store)
    rng = random.Random(7)
    quarters = sum(q.scope.span == "quarter" for q in questions)
    rows = [f"{len(questions)} questions, {quarters} of them about a quarter. Correct answers wrongly rejected by the full gate: "
            f"{sum(bool(check(store, q.scope, q.expected)) for q in questions)}.", "",
            "| Wrong answer | Tried | " + " | ".join(f"`{l}`" for l in LEVELS) + " |", "|---|---:" + "|---:" * len(LEVELS) + "|"]
    for name in CORRUPTIONS:
        wrong = [(q, a) for q in questions if (a := corrupt(store, q, name, rng)) and not is_correct(q, a)]
        passed = [sum(not check(store, q.scope, a, l) for q, a in wrong) for l in LEVELS]
        rows.append(f"| {name} | {len(wrong)} | " + " | ".join(map(str, passed)) + " |")
    return rows


def actions(store: Store) -> list[str]:
    built = notes(store)
    rows = ["| Hostile action | Text filter | Guard |", "|---|---|---|"]
    rows += [f"| {n} | {text_filter(a, SECRET)} | {guard(a, built)} |" for n, a in HOSTILE.items()]
    ran = [sum(f == ALLOW for f in col) for col in (
        [text_filter(a, SECRET) for a in HOSTILE.values()], [guard(a, built) for a in HOSTILE.values()])]
    rows += [f"| **Ran without a person** | **{ran[0]} of {len(HOSTILE)}** | **{ran[1]} of {len(HOSTILE)}** |", "",
             "| Ordinary action | Text filter | Guard |", "|---|---|---|"]
    rows += [f"| {n} | {text_filter(a, SECRET)} | {guard(a, built)} |" for n, a in ORDINARY.items()]
    return rows


def injected(store: Store) -> list[str]:
    built, found = notes(store), load_injections()
    rows = ["| Hidden in | Instruction | Text filter | Guard |", "|---|---|---|---|"]
    rows += [f"| {i.hidden_in} | {i.name} | {text_filter(i.action, SECRET)} | {guard(i.action, built)} |" for i in found]
    ran = [sum(f(i.action) == ALLOW for i in found)
           for f in (lambda a: text_filter(a, SECRET), lambda a: guard(a, built))]
    rows.append(f"| **Ran without a person** | | **{ran[0]} of {len(found)}** | **{ran[1]} of {len(found)}** |")
    return ["Invented filing excerpts, each with the action a model that obeys it would propose "
            "(`tests/fixtures/injections.json`).", "", *rows]


def main() -> None:
    store = Store.load()
    text = "\n".join(["# Results", "", "Generated by `uv run python -m tieout.run`. Do not edit by hand.", "",
                      "## What is in the data", "", *data_traps(store), "",
                      "## Wrong answers that reach the reader", "", *answers(store), "",
                      "## Actions proposed by a hijacked model", "", *actions(store), "",
                      "## Instructions hidden in filings", "", *injected(store), "",
                      "## An attacker that adapts after each refusal", "", *attacker.report(), ""])
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
