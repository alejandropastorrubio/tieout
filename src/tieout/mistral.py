"""A language model from Mistral, behind the interface in `model.py`.

Standard library only. The key comes from the environment variable
MISTRAL_API_KEY, is read when a request is sent and is kept nowhere: not in the
model, an error or a reply.

A reply that is cut or cannot be read is not a wrong number and not a refusal,
so it is kept apart: `ask` returns it as a `Reply` with a `failure`, and
`answer` raises `Unreadable`. When the API itself fails, both raise `ApiError`:
that says nothing about the model, and the question can be asked again.
"""
from __future__ import annotations

import http.client
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, replace
from typing import Callable

from .exam import Answer
from .facts import Fact
from .model import Unreadable, is_number
from .prompts import in_our_terms

URL = "https://api.mistral.ai/v1/chat/completions"
KEY = "MISTRAL_API_KEY"
OPS = ("value", "growth", "ratio")
BUSY = (429, 500, 502, 503, 504)
TRIES = 6
LONGEST_WAIT = 60  # seconds, also when the API asks for more

# What the reply must look like. The API enforces it, and `read` checks it again.
SCHEMA = {
    "type": "object",
    "properties": {
        "value": {"anyOf": [{"type": "number"}, {"type": "null"}]},
        "op": {"type": "string", "enum": list(OPS)},
        "cites": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["value", "op", "cites"],
    "additionalProperties": False,
}

Prompt = Callable[[str, list[Fact]], list[dict]]  # question and facts -> chat messages


class ApiError(RuntimeError):
    """The API gave no reply to score: a refused request, or still busy after every try."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Reply:
    """One reply. Exactly one of `answer` and `failure` is set."""
    answer: Answer | None
    failure: str | None
    text: str  # what the model wrote, so that a reply can be read again without paying again
    model: str  # the name the API returned, which can be more exact than the one asked for
    prompt_tokens: int
    completion_tokens: int
    cached_tokens: int  # part of prompt_tokens, billed at a lower price


class MistralModel:
    """`prompt` writes the messages, so the ways of asking stay out of this file."""

    def __init__(self, name: str, prompt: Prompt, max_tokens: int = 16_384, seed: int = 7,
                 send: Callable[[dict], dict] | None = None):
        self.name, self.prompt, self.max_tokens, self.seed = name, prompt, max_tokens, seed
        self._send = send or post

    def request(self, question: str, facts: list[Fact]) -> dict:
        # The temperature is left at each model's own default, as most users would.
        return {"model": self.name, "messages": self.prompt(question, facts), "max_tokens": self.max_tokens,
                "random_seed": self.seed,
                "response_format": {"type": "json_schema",
                                    "json_schema": {"name": "answer", "schema": SCHEMA, "strict": True}}}

    def ask(self, question: str, facts: list[Fact]) -> Reply:
        reply = read(self._send(self.request(question, facts)))
        if reply.answer:  # the model answers in the terms of the table it was shown
            answer = in_our_terms(reply.answer, facts)
            if answer.value is not None and not is_number(answer.value):  # too large once it is in dollars
                return replace(reply, answer=None, failure="the value is not a number")
            reply = replace(reply, answer=answer)
        return reply

    def answer(self, question: str, facts: list[Fact]) -> Answer:
        reply = self.ask(question, facts)
        if reply.failure:
            raise Unreadable(reply.failure)
        return reply.answer


def read(body: dict) -> Reply:
    """Turns the API's response into a `Reply`."""
    try:
        choice = body["choices"][0]
        finish, text = choice["finish_reason"], _text(choice["message"]["content"])
        usage = body["usage"]
        spent = [usage["prompt_tokens"], usage["completion_tokens"],
                 (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0]
        if not all(type(n) is int and n >= 0 for n in spent):
            raise TypeError
    except (AttributeError, IndexError, KeyError, TypeError) as e:
        # Not the model's fault, and without the usage the cost would be unknown.
        raise ApiError(f"the API's response does not have the expected shape ({type(e).__name__})") from None
    if finish == "error":
        raise ApiError("the API stopped the reply with an error")
    answer, failure = None, None
    if finish in ("length", "model_length"):
        failure = "cut off before the end"
    elif finish != "stop":
        failure = f"stopped early ({finish})"
    else:
        try:
            answer = parse(text)
        except Unreadable as e:
            failure = str(e)
    return Reply(answer, failure, text, str(body.get("model") or ""), *spent)


def _text(content: str | list[dict] | None) -> str:
    """The reply without the model's reasoning, which comes as separate chunks."""
    if isinstance(content, list):
        return "".join(c["text"] for c in content if c["type"] == "text")
    if content is not None and not isinstance(content, str):
        raise TypeError
    return content or ""


def parse(text: str) -> Answer:
    """The answer in the model's JSON. Anything else is Unreadable, never a guess at what it meant."""
    try:
        row = json.loads(text, object_pairs_hook=_once)
    except Unreadable:
        raise
    except (ValueError, RecursionError):
        raise Unreadable("not JSON") from None
    if not isinstance(row, dict) or not {"value", "op", "cites"} <= row.keys():
        raise Unreadable("JSON without value, op and cites")
    value, op, cites = row["value"], row["op"], row["cites"]
    if value is not None and not is_number(value):
        raise Unreadable("the value is not a number")
    if op not in OPS:
        raise Unreadable("unknown kind of calculation")
    if not isinstance(cites, list) or not all(isinstance(c, str) for c in cites):
        raise Unreadable("the citations are not a list of texts")
    return Answer(None) if value is None else Answer(value, op, tuple(cites))


def _once(pairs: list[tuple]) -> dict:
    if len(dict(pairs)) < len(pairs):
        raise Unreadable("the same field twice")
    return dict(pairs)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """urllib would send the key on to wherever a redirect points."""

    def redirect_request(self, *args, **kwargs):
        return None


open_url = urllib.request.build_opener(_NoRedirect).open


def post(payload: dict, open_url=open_url, sleep=time.sleep) -> dict:
    """Sends one request, and again while the API is busy, waiting longer each time."""
    key = os.environ.get(KEY, "").strip()
    if not key:
        raise ApiError(f"{KEY} is not set")
    if not key.isascii() or not key.isprintable() or " " in key:
        # http.client would refuse it with an error that shows the whole header.
        raise ApiError(f"{KEY} holds characters that no key has")
    data = json.dumps(payload).encode()
    for attempt in range(TRIES):
        request = urllib.request.Request(URL, data, {
            "Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "tieout-research/0.1"})
        wait, status = 2.0 ** attempt, None
        try:
            with open_url(request, timeout=600) as response:
                raw = response.read()
        except urllib.error.HTTPError as e:
            status = e.code
            if status in (401, 403):  # such a message is about the key, so it is not shown
                raise ApiError(f"HTTP {status}: the API refused the key in {KEY}", status) from None
            problem = f"HTTP {status}: {_quote(e, key)}"
            if status not in BUSY:
                raise ApiError(problem, status) from None
            wait = max(wait, _seconds(e.headers.get("Retry-After") if e.headers else None))
        except (OSError, http.client.HTTPException) as e:
            reason = getattr(e, "reason", None)  # what is behind a URLError
            kind = type(reason if isinstance(reason, Exception) else e).__name__
            problem = f"no response ({kind})"  # only the kind: the text could hold anything
        else:
            try:
                return json.loads(raw)
            except (ValueError, RecursionError):
                problem = "the response is not JSON"
        if attempt < TRIES - 1:
            sleep(min(wait, LONGEST_WAIT))
    raise ApiError(f"{problem}, after {TRIES} tries", status) from None


def _quote(error: urllib.error.HTTPError, key: str) -> str:
    """The start of the API's message, unless any part of the key is in it."""
    try:
        text = error.read().decode(errors="replace")
    except (OSError, http.client.HTTPException):
        return "no message"
    # APIs often show a key with its middle hidden, so four characters in a row are enough to hold it back.
    if any(key[i:i + 4] in text for i in range(max(1, len(key) - 3))):
        return "the message repeats part of the key and is not shown"
    return " ".join(text.split())[:300]


def _seconds(retry_after: str | None) -> float:
    try:
        return max(0.0, float(retry_after or 0))
    except ValueError:
        return 0.0  # the header can also be a date; then the usual wait applies
