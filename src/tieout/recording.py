"""What a recording of a paid run holds, what it cost, and whether it still counts.

`study.py` writes one JSON object per reply: the answer as `ReplayModel` in
`model.py` reads it, plus the fields in `FIELDS` below. Two of those are
fingerprints. `exam` changes when any question or expected answer changes, and
`request` when anything sent to the model does: the prompt, the figures in it or
the settings. A recording is continued or scored only while both still match, so
answers to one exam are never counted on another.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import astuple, dataclass

from .exam import Question
from .facts import Store
from .mistral import MistralModel, Prompt, Reply
from .model import ReplayModel, retrieve


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens."""
    input: float
    cached: float  # the part of the input the API had seen shortly before
    output: float


# NOT CONFIRMED. These come from search excerpts read on 28 December 2026; Mistral's own page was not
# opened. For mistral-large-4 the sources disagree: a list price of 1.36, 0.14 and 4.18, or half of it,
# which was a launch offer in October and is still shown in December. The higher one is used, because a
# price that is too high ends the run early and one that is too low goes over the limit. The expected
# cost, the limit and the cost in the report all rest on this table, so compare it with Mistral's price
# list before the paid run.
PRICES = {
    "ministral-3b-2512": Price(0.10, 0.01, 0.10),
    "mistral-5-nano": Price(0.105, 0.0125, 0.30),
    "mistral-5-flash": Price(0.21, 0.025, 0.60),
    "mistral-large-4": Price(1.36, 0.14, 4.18),
}

FIELDS = {
    "failure": (str, type(None)),  # why the reply could not be read, or null
    "text": (str,),  # what the model wrote
    "asked": (str,),  # the model asked for
    "model": (str,),  # the name the API returned
    "way": (str,),  # the way of asking
    "prompt_tokens": (int,), "completion_tokens": (int,), "cached_tokens": (int,),
    "seconds": (int, float),  # from the first request to the reply, waits included
    "exam": (str,), "request": (str,),  # the fingerprints
}


def cost(asked: str, prompt_tokens: float, completion_tokens: float, cached_tokens: float = 0) -> float:
    """In US dollars."""
    price, cached_tokens = PRICES[asked], min(cached_tokens, prompt_tokens)
    return ((prompt_tokens - cached_tokens) * price.input + cached_tokens * price.cached
            + completion_tokens * price.output) / 1e6


def _digest(data) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]


def exam_id(questions: list[Question]) -> str:
    return _digest([astuple(q) for q in questions])


def request_id(payload: dict) -> str:
    return _digest(payload)


def line(q: Question, reply: Reply, asked: str, way: str, payload: dict, exam: str, seconds: float) -> str:
    """One reply, as it is written to the file."""
    a = reply.answer
    return json.dumps({
        "question": q.text, "value": a.value if a else None, "op": a.op if a else "value",
        "cites": list(a.cites) if a else [], "failure": reply.failure, "text": reply.text,
        "asked": asked, "model": reply.model, "way": way,
        "prompt_tokens": reply.prompt_tokens, "completion_tokens": reply.completion_tokens,
        "cached_tokens": reply.cached_tokens, "seconds": round(seconds, 1),
        "exam": exam, "request": request_id(payload)}) + "\n"


def is_paid(recording: ReplayModel) -> bool:
    """Does it come from `study.py`, and not from `record` in `model.py`?"""
    return any(not {"asked", "exam", "request"}.isdisjoint(row) for row in recording.rows.values())


def costs(recording: ReplayModel) -> dict[str, float]:
    """What the reply to each question cost."""
    return {text: cost(r["asked"], r["prompt_tokens"], r["completion_tokens"], r["cached_tokens"])
            for text, r in recording.rows.items()}


def verify(recording: ReplayModel, store: Store, questions: list[Question], ways: dict[str, Prompt]) -> tuple[str, str]:
    """The model and the way of asking of a recording. A ValueError says why it no longer counts."""
    exam, by_text = exam_id(questions), {q.text: q for q in questions}
    parts = set()
    for text, row in recording.rows.items():
        if bad := [k for k, types in FIELDS.items() if type(row.get(k, ...)) not in types]:
            raise ValueError(f"{', '.join(bad)} missing or of the wrong type: {text}")
        if row["asked"] not in PRICES or row["way"] not in ways:
            raise ValueError(f"{row['asked']}, {row['way']} is not part of the study: {text}")
        if min(row["prompt_tokens"], row["completion_tokens"], row["cached_tokens"]) < 0:
            raise ValueError(f"a negative number of tokens: {text}")
        if row["exam"] != exam or text not in by_text:
            raise ValueError("it was recorded with another exam, so its answers cannot be continued or scored on this one")
        parts.add((row["asked"], row["way"]))
        payload = MistralModel(row["asked"], ways[row["way"]]).request(text, retrieve(store, by_text[text]))
        if row["request"] != request_id(payload):
            raise ValueError("it was recorded with another prompt, other figures or other settings than the code has now, "
                             f"so it cannot be continued or scored: {text}")
    if len(parts) != 1:
        raise ValueError(f"it holds {len(parts)} pairs of model and way of asking instead of one")
    return parts.pop()
