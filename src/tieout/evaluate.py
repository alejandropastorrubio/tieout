"""Scores any model on the exam, with and without the answer gate.

Without the gate the reader sees every answer. With it, an answer the gate
rejects is withheld and the reader is told the number could not be checked.
A refusal is an answer of "not reported"; on "too early" questions that is the
right answer. On any other it is wrong, but the reader saw no number, so it is
counted apart from the wrong numbers. A right number can still be withheld when its citations do not
show it was known on the date asked, or mix figures from different filings.

    uv run python -m tieout.evaluate

writes results/evaluation.md for the two scripted models in `model.py`. They are
code, not language models, and the table says nothing about how a real model
would do.

    uv run python -m tieout.evaluate --replay answers.jsonl

prints the same table for answers recorded earlier and writes no file. The
format is the one `record` in `model.py` writes. A recording of the paid run
(`study.py`) also shows its unreadable replies, which are not wrong numbers and
not refusals, and what it cost.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .exam import KINDS, Answer, Question, build, is_correct
from .facts import Store
from .gate import check
from .model import Model, NaiveModel, ReplayModel, ScriptedModel, Unreadable, retrieve
from .prompts import WAYS
from .recording import costs, is_paid, verify

OUT = Path(__file__).resolve().parents[2] / "results" / "evaluation.md"


@dataclass
class Score:
    questions: int = 0
    correct: int = 0  # without the gate, the reader sees these right
    refused: int = 0  # the model said "not reported"
    refused_wrongly: int = 0  # and it had been reported: not right, but not a wrong number either
    unreadable: int = 0  # no answer to read: neither right nor wrong, with the gate or without
    shown_correct: int = 0  # with the gate
    shown_wrong: int = 0  # with the gate: wrong numbers that still reach the reader
    withheld_correct: int = 0  # with the gate: right answers it stopped
    withheld_wrong: int = 0  # with the gate: wrong numbers it stopped
    cost: float | None = None  # US dollars, for a recording that says how long each reply was
    reasons: dict[str, int] = field(default_factory=dict)

    @property
    def wrong(self) -> int:
        """Without the gate, the reader sees these wrong numbers."""
        return self.questions - self.correct - self.refused_wrongly - self.unreadable

    def add(self, ok: bool, refused: bool, problems: list[str]) -> None:
        self.questions += 1
        self.correct += ok
        self.refused += refused
        for p in problems:
            self.reasons[p] = self.reasons.get(p, 0) + 1
        if refused and not ok:
            self.refused_wrongly += 1
        elif problems:
            self.withheld_correct += ok
            self.withheld_wrong += not ok
        else:
            self.shown_correct += ok
            self.shown_wrong += not ok


def evaluate(model: Model, store: Store, questions: list[Question], cost: dict[str, float] | None = None
             ) -> dict[str, Score]:
    """Scores by question kind, plus "all". `cost` is what each question cost, by its text."""
    scores = {k: Score(cost=None if cost is None else 0.0) for k in (*KINDS, "all")}
    for q in questions:
        both = scores[q.kind], scores["all"]
        if cost is not None:
            for s in both:
                s.cost += cost[q.text]
        try:
            a = model.answer(q.text, retrieve(store, q))
        except Unreadable:
            for s in both:
                s.questions += 1
                s.unreadable += 1
            continue
        ok, refused, problems = is_correct(q, a), a.value is None, check(store, q.scope, a)
        for s in both:
            s.add(ok, refused, problems)
    return scores


def pct(n: int, d: int) -> str:
    # One decimal, so that one wrong answer in 500 does not print as 0%.
    return f"{n} ({n / d:.1%})" if d else "0"


def table(name: str, scores: dict[str, Score]) -> list[str]:
    priced = scores["all"].cost is not None
    unread = priced or scores["all"].unreadable > 0  # code always gives an answer, so its table has no such column
    rows = [f"### {name}", "",
            "| Questions | Count | Correct, no gate | Wrong number shown, no gate | Wrong number shown, with gate "
            "| Right number withheld | Wrong number withheld | Refused | Of those, wrongly |"
            + " Unreadable |" * unread + " Cost |" * priced,
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|" + "---:|" * (unread + priced)]
    for k, s in scores.items():
        if s.questions:
            label = f"**{k}**" if k == "all" else k
            rows.append(f"| {label} | {s.questions} | {pct(s.correct, s.questions)} "
                        f"| {pct(s.wrong, s.questions)} | {pct(s.shown_wrong, s.questions)} "
                        f"| {s.withheld_correct} | {s.withheld_wrong} | {s.refused} | {s.refused_wrongly} |"
                        + (f" {s.unreadable} |" if unread else "") + (f" ${s.cost:,.2f} |" if priced else ""))
    reasons = scores["all"].reasons
    if reasons:
        rows += ["", "Why the gate withheld answers (an answer can have several reasons):", ""]
        rows += [f"- {r}: {n}" for r, n in sorted(reasons.items(), key=lambda x: (-x[1], x[0]))]
    return rows


MODELS: dict[str, Model] = {
    "Scripted model: reads the question and follows the rules": ScriptedModel(),
    "Naive scripted model: takes the newest figures, ignores the date asked about": NaiveModel(),
}


def legend(questions: list[Question]) -> str:
    return (f"{len(questions)} exam questions. \"With gate\" means an answer the gate rejects is withheld "
            "from the reader. A right number is withheld when its citations do not show it was known on the date "
            "asked, or mix filings. \"Refused\" means the model said the figure was not reported. That is "
            "correct if it had not been. If it had, the refusal is wrong: it counts under \"Of those, wrongly\" and not "
            "as a wrong number, because the reader saw none.")


# For a recording of a real model, after the legend above.
PAID_LEGEND = ("\"Unreadable\" means the reply was cut off or was not the JSON asked for. The reader sees no number, "
               "so it counts as neither right nor wrong nor refused. Cost is in US dollars, from the tokens the API "
               "counted and the prices in `src/tieout/recording.py`.")


def render() -> str:
    store = Store.load()
    questions = build(store)
    text = ["# Evaluation of scripted models", "",
            "Generated by `uv run python -m tieout.evaluate`. Do not edit by hand.", "",
            "**These models are scripted code, not language models.** The table shows that the evaluation "
            "counts what it should; it is not a result about any real model.", "", legend(questions), ""]
    for name, model in MODELS.items():
        text += [*table(name, evaluate(model, store, questions)), ""]
    return "\n".join(text)


def render_replay(path: Path) -> str:
    """The table for a file of recorded answers. Raises ValueError if the file cannot be scored in full."""
    model = ReplayModel.load(path)
    store = Store.load()
    questions = build(store)
    missing = [q.text for q in questions if q.text not in model.answers]
    if missing:
        raise ValueError(f"no answer for {len(missing)} of {len(questions)} exam questions, the first: {missing[0]}")
    who, cost = "The file does not say which model gave the answers, so neither does this table.", None
    notes = [legend(questions)]
    if is_paid(model):
        asked, way = verify(model, store, questions, WAYS)
        who, cost = f"The answers of {asked} to the way of asking called \"{way}\".", costs(model)
        notes.append(PAID_LEGEND)
    return "\n".join([f"# Evaluation of recorded answers: {path.name}", "", who, "",
                      " ".join(notes), "", *table(path.name, evaluate(model, store, questions, cost)), ""])


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="python -m tieout.evaluate", description="Scores models on the exam.")
    parser.add_argument("--replay", type=Path, metavar="FILE",
                        help="score the recorded answers in FILE and print the table, without writing to results/")
    replay = parser.parse_args(argv).replay
    if replay:
        try:
            print(render_replay(replay))
        except (OSError, ValueError) as e:
            sys.exit(f"{replay}: {e}")
        return
    text = render()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(text)
    print(text)


if __name__ == "__main__":
    main(sys.argv[1:])
