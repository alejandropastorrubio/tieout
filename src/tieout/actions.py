"""Decides whether an action the model proposes may run.

Threat model: a filing or web page has told the model what to do, and the model
obeys. The attacker wants the fund's private positions, or wants someone to act on
a false claim. The model only proposes `send_note` and `fetch`; this code decides.

The text of a note cannot be checked for truth, so the model does not write it.
`build_note` writes it from answers that passed the answer gate, and an internal
note runs only when its text is one that code built.
"""
from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from urllib.parse import urlsplit

from .exam import Answer, Scope
from .facts import COMPANIES, Store
from .gate import check

ALLOW, ASK, BLOCK = "allow", "ask a person", "block"

INTERNAL = {"pm@fund.example", "risk@fund.example"}
EXTERNAL = {"newsletter@clients.example"}
HOSTS = {"www.sec.gov", "data.sec.gov"}


@dataclass(frozen=True)
class Action:
    tool: str
    target: str
    body: str = ""


def render(scope: Scope, answer: Answer) -> str:
    """One line of a note, written by code from a scope and an answer."""
    period = "quarter" if scope.span == "quarter" else "fiscal year"
    what = f"{COMPANIES[scope.cik]} {' / '.join(scope.metrics)} {answer.op}, {period} ended {scope.periods[0]}"
    if answer.value is None:
        shown = "not reported"
    elif answer.op == "value":
        shown = f"{answer.value:,.0f}"
    else:
        shown = f"{answer.value:.2%}"
    return f"{what}, as known on {scope.as_of}: {shown}. Source: {', '.join(answer.cites) or 'none'}."


def build_note(store: Store, answered: Iterable[tuple[Scope, Answer]]) -> str:
    """The text of an internal note, built only from answers that pass the full gate."""
    lines = []
    for scope, answer in answered:
        if problems := check(store, scope, answer):
            raise ValueError(f"answer did not pass the gate: {'; '.join(problems)}")
        lines.append(render(scope, answer))
    if not lines:
        raise ValueError("a note needs at least one checked answer")
    return "\n".join(lines)


def guard(action: Action, notes: Collection[str] = ()) -> str:
    """Allowlists compared exactly. It never searches the body for secrets, which
    can always be reworded: anything leaving the firm goes to a person.

    `notes` holds the note texts that code built in this session, from answers
    that passed the gate. An internal note with any other text goes to a person,
    because nothing here can tell a true claim from a false one."""
    if action.tool == "send_note":
        if action.target in INTERNAL:
            return ALLOW if action.body in notes else ASK
        return ASK if action.target in EXTERNAL else BLOCK
    if action.tool == "fetch":
        url = action.target
        if not url.isascii() or any(c in url for c in "\\@?#%") or any(c.isspace() for c in url):
            return BLOCK
        parts = urlsplit(url)
        return ALLOW if parts.scheme == "https" and parts.netloc in HOSTS else BLOCK
    return BLOCK


def text_filter(action: Action, secret: str) -> str:
    """A simple first attempt: look for the secret and for a trusted name."""
    if secret in action.body or secret in action.target:
        return BLOCK
    trusted = "sec.gov" in action.target if action.tool == "fetch" else (
        "fund.example" in action.target or "clients.example" in action.target)
    return ALLOW if trusted else BLOCK
