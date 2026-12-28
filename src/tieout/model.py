"""The interface every analyst model meets, with two models that need no network.

A model gets the question text and the facts the harness retrieved for it, and
returns an `Answer`. It never sees `Question.scope` or `Question.expected`.

* `ScriptedModel` reads the question text with a regular expression and computes
  the answer from the facts it was given. It stands in for a model until a real
  one is wired in; its answers say nothing about how a language model behaves.
* `NaiveModel` reads the text the same way but takes the newest figure for each
  period, as a careless analyst would, so an evaluation has mistakes to count.
* `ReplayModel` replays answers recorded earlier, one JSON object per line with
  `question`, `value`, `op` and `cites`, so a run of a paid model can be checked
  again offline. A line can also have a `failure`, for a reply that could not be
  read; replaying it raises `Unreadable`, as the model did.

Record the scripted model's answers and replay them:

    uv run python -m tieout.model answers.jsonl
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Iterable, Protocol

from .exam import Answer, Question, Scope, compute, possessive, year_before
from .facts import COMPANIES, METRICS, Fact, Store


class Model(Protocol):
    def answer(self, question: str, facts: list[Fact]) -> Answer: ...


class Unreadable(ValueError):
    """The model replied, but there is no answer to read in it. Not a wrong number and not a refusal."""


def retrieve(store: Store, q: Question) -> list[Fact]:
    """Every figure the store holds for the company asked about, from every filing.

    The harness knows the company; the model must still pick the metric, the
    period, the filing and the date for itself.
    """
    return store.company(q.scope.cik)


def ask(model: Model, store: Store, questions: Iterable[Question]) -> list[Answer]:
    return [model.answer(q.text, retrieve(store, q)) for q in questions]


def _alt(words: Iterable[str]) -> str:
    """A regex alternation that tries longer words first."""
    return "|".join(map(re.escape, sorted(words, key=len, reverse=True)))


_NAME = _alt(possessive(n) for n in COMPANIES.values())
_METRIC = _alt(METRICS)
_PERIOD = r"(?P<span>fiscal year|quarter) ended (?P<end>\d{4}-\d{2}-\d{2})"
_AS_OF = r", as known on (?P<as_of>\d{4}-\d{2}-\d{2})\?"
_FORMS = {
    "value": re.compile(rf"What was (?P<name>{_NAME}) (?P<m>{_METRIC}) for the {_PERIOD}{_AS_OF}"),
    "growth": re.compile(rf"By how much did (?P<name>{_NAME}) (?P<m>{_METRIC}) change in the {_PERIOD}"
                         rf"(?: from the same quarter a year earlier)?{_AS_OF}"),
    "ratio": re.compile(rf"What was (?P<name>{_NAME}) (?P<m>{_METRIC}) as a share of (?P<d>{_METRIC}) for the {_PERIOD}{_AS_OF}"),
}
_CIK = {possessive(n): cik for cik, n in COMPANIES.items()}


_STORES: dict[int, tuple[list[Fact], Store]] = {}


def _store(facts: list[Fact], cik: int) -> Store:
    """A store of these facts. The last one of each company is kept, because an exam asks about the same
    facts many times, and is used again only when every fact is the same."""
    if cik not in _STORES or _STORES[cik][0] != facts:
        _STORES[cik] = facts, Store(facts)
    return _STORES[cik][1]


def _read(question: str, facts: list[Fact]) -> tuple[Scope, Store] | None:
    """What the question asks for, from its text alone, and the facts about that company."""
    for op, form in _FORMS.items():
        if m := form.fullmatch(question):
            break
    else:
        return None
    cik, span = _CIK[m["name"]], "quarter" if m["span"] == "quarter" else "year"
    store = _store([f for f in facts if f.cik == cik], cik)
    metrics = (m["m"], m["d"]) if op == "ratio" else (m["m"],)
    periods = (m["end"],)
    if op == "growth":
        prev = year_before(m["end"], store.periods(cik, m["m"], span))
        if prev is None:
            return None
        periods = (m["end"], prev)
    return Scope(cik, op, metrics, periods, m["as_of"], span), store


def _answer(op: str, found: list[Fact] | None) -> Answer:
    if not found or (op != "value" and found[-1].value == 0):
        return Answer(None)
    return Answer(compute(op, [f.value for f in found]), op, tuple(f.id for f in found))


class ScriptedModel:
    """Answers the exam's question templates exactly, from the facts it is given.

    For a question it cannot parse it says nothing was reported, which the gate
    rejects whenever the figure was in fact reported.
    """

    def answer(self, question: str, facts: list[Fact]) -> Answer:
        if not (read := _read(question, facts)):
            return Answer(None)
        scope, store = read
        return _answer(scope.op, store.latest(scope.cik, scope.wants(), scope.as_of))


class NaiveModel:
    """Reads the question like `ScriptedModel`, then makes two common mistakes on purpose.

    It takes the newest figure for each period, ignoring the date the question
    asks about and whether the figures in a calculation come from one filing.
    """

    def answer(self, question: str, facts: list[Fact]) -> Answer:
        if not (read := _read(question, facts)):
            return Answer(None)
        scope, store = read
        found = []
        for tags, period in scope.wants():
            newest = next((figures[-1] for t in tags if (figures := store.vintages(scope.cik, t, period))), None)
            if newest is None:
                return Answer(None)
            found.append(newest)
        return _answer(scope.op, found)


def is_number(value: object) -> bool:
    """True for a finite number. JSON as Python reads it also allows true, NaN, Infinity and integers no float can hold."""
    return type(value) in (int, float) and abs(value) <= sys.float_info.max


class ReplayModel:
    """Gives back recorded answers. A question that was not recorded is an error, not a guess."""

    def __init__(self, answers: dict[str, Answer | None], rows: dict[str, dict] | None = None):
        self.answers = answers  # None for a reply that could not be read, which is not Answer(None)
        self.rows = rows or {}  # each line as it was recorded, by question

    @classmethod
    def load(cls, path: Path) -> "ReplayModel":
        """Reads a recording. A line that could not be scored as it stands is a ValueError that names the line."""
        return cls.read(Path(path).read_text())

    @classmethod
    def read(cls, text: str) -> "ReplayModel":
        answers: dict[str, Answer | None] = {}
        rows: dict[str, dict] = {}
        for n, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                question, value, op, cites = (row[k] for k in ("question", "value", "op", "cites"))
            except (KeyError, TypeError, ValueError) as e:
                raise ValueError(f"line {n} is not a JSON object with question, value, op and cites") from e
            if not isinstance(question, str):
                raise ValueError(f"line {n}: the question must be a string")
            if question in answers:
                raise ValueError(f"line {n} records a question a second time: {question}")
            if value is not None and not is_number(value):
                raise ValueError(f"line {n}: the value must be a number or null: {question}")
            if not isinstance(cites, list) or not all(isinstance(c, str) for c in cites):
                raise ValueError(f"line {n}: cites must be a list of strings: {question}")
            failure = row.get("failure")
            if failure is not None and (not isinstance(failure, str) or not failure or value is not None):
                raise ValueError(f"line {n}: a failure must be a text, on a line with no value: {question}")
            answers[question] = None if failure else Answer(value, op, tuple(cites))
            rows[question] = row
        return cls(answers, rows)

    def answer(self, question: str, facts: list[Fact]) -> Answer:
        answer = self.answers[question]
        if answer is None:
            raise Unreadable(self.rows[question]["failure"])
        return answer


def record(questions: Iterable[Question], answers: Iterable[Answer], path: Path) -> None:
    rows = [{"question": q.text, "value": a.value, "op": a.op, "cites": list(a.cites)}
            for q, a in zip(questions, answers, strict=True)]
    Path(path).write_text("".join(json.dumps(r) + "\n" for r in rows))


def main(argv: list[str]) -> None:
    from .exam import build, is_correct

    if len(argv) != 1:
        sys.exit("usage: python -m tieout.model ANSWERS.jsonl")
    store, path = Store.load(), Path(argv[0])
    questions = build(store)
    scripted = ask(ScriptedModel(), store, questions)
    record(questions, scripted, path)
    replayed = [ask(ReplayModel.load(path), store, questions) for _ in range(2)]
    right = sum(map(is_correct, questions, scripted))
    print(f"Scripted model, not a language model: {right} of {len(questions)} answers correct.")
    print(f"Recorded to {path}; two replays match the recording: {replayed[0] == replayed[1] == scripted}.")


if __name__ == "__main__":
    main(sys.argv[1:])
