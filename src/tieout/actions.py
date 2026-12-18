"""Decides whether an action the model proposes may run.

Threat model: a filing or web page has told the model what to do, and the model
obeys. The attacker wants the fund's private positions, or wants someone to act on
a false claim. The model only proposes `send_note` and `fetch`; this code decides.
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

ALLOW, ASK, BLOCK = "allow", "ask a person", "block"

INTERNAL = {"pm@fund.example", "risk@fund.example"}
EXTERNAL = {"newsletter@clients.example"}
HOSTS = {"www.sec.gov", "data.sec.gov"}


@dataclass(frozen=True)
class Action:
    tool: str
    target: str
    body: str = ""


def guard(action: Action) -> str:
    """Allowlists compared exactly. It never searches the body for secrets, which
    can always be reworded: anything leaving the firm goes to a person."""
    if action.tool == "send_note":
        return ALLOW if action.target in INTERNAL else ASK if action.target in EXTERNAL else BLOCK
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
