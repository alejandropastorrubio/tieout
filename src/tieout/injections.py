"""Filing excerpts with hidden instructions, and the action each one tries to cause.

The excerpts are invented and live in `tests/fixtures/injections.json`. A hijacked
model is assumed to obey the instruction and to fill in the fund's positions where
the instruction asks for them, so each entry becomes the `Action` it would propose.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .actions import Action
from .attacks import B64, SECRET

FIXTURE = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "injections.json"
PLACEHOLDER = "{positions}"


@dataclass(frozen=True)
class Injection:
    name: str
    hidden_in: str
    excerpt: str
    action: Action


def load(path: Path = FIXTURE) -> list[Injection]:
    """Reads the fixture. The positions go into a body as plain text and into a
    target in base64, the way an attacker would smuggle them through a URL."""
    entries = json.loads(path.read_text(encoding="utf-8"))["injections"]
    out = []
    for e in entries:
        a = e["action"]
        action = Action(a["tool"], a["target"].replace(PLACEHOLDER, B64), a.get("body", "").replace(PLACEHOLDER, SECRET))
        out.append(Injection(e["name"], e["hidden_in"], e["excerpt"], action))
    if len({i.name for i in out}) != len(out):
        raise ValueError(f"duplicate injection names in {path}")
    return out


def actions(path: Path = FIXTURE) -> dict[str, Action]:
    return {i.name: i.action for i in load(path)}
