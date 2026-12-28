"""The two ways of asking a language model an exam question.

Both show the same table of figures and the same instructions for the form of
the reply. Only one explains the rules on dates and filings that the exam and
the gate follow; the other leaves the model with the question, as an analyst
would.

The texts are fixed before the paid run and do not change after it
(docs/decisions/2026-12-24-real-models.md). `tests/test_prompts.py` fails if a
word changes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from itertools import groupby

from .exam import Answer
from .facts import METRICS, Fact

FORM = """\
You answer questions about a US company from the figures in its SEC filings.

You get a table with the figures. It is grouped by filing, with the day each filing was made, and then by period: \
the first and the last day, or a single day for a balance. Each line has a label, the XBRL tag and the value in \
millions of US dollars.

Reply with one JSON object and nothing else:
- "value": the answer as a number. Give an amount in millions of US dollars, as in the table, with all its decimals. \
Give a change or a share as a fraction with at least four decimals, so 0.1234 for 12.34% and -0.0512 for a fall of \
5.12%. Use null if the figure had not been reported.
- "op": "value" for a figure as it stands in the table, "growth" for a change between two periods, "ratio" for one \
figure as a share of another.
- "cites": the labels of the lines the answer comes from. One label for "value". For "growth", the later period and \
then the earlier one. For "ratio", the part and then the whole. An empty list if the value is null.
"""


def _several_tags() -> str:
    """The metrics with more than one tag, and the order in which the exam and the gate take them."""
    return "\n".join(f"   - {metric}: {', then '.join(tags)}" for metric, (tags, _) in METRICS.items() if len(tags) > 1)


RULES = f"""\

Follow these rules:
1. "As known on" a day means: use only filings made on or before that day. Ignore every later filing, even if it \
corrects the figure.
2. A later filing can restate a figure. Use the newest filing, up to that day, that has every figure you need.
3. For a change or a share, take both figures from that one filing. For a change, both must have the same tag.
4. If that filing has a metric under more than one tag, use the first of these that it has for every period you need:
{_several_tags()}
5. The period must be the one in the question. A quarter, the year to date and a full year can end on the same day, so \
look at the first day too. A quarter lasts three months, or up to four at some companies. A balance has one day, the last of the period. The change \
of a quarter is against the same quarter a year earlier, not the quarter before.
6. If no filing up to that day has every figure you need, the value is null.
"""


@dataclass(frozen=True)
class Prompt:
    """One way of asking."""
    instructions: str

    def __call__(self, question: str, facts: list[Fact]) -> list[dict]:
        # The question comes last, so questions about the same company share the start of the text,
        # which the API can bill at a lower price.
        return [{"role": "system", "content": self.instructions},
                {"role": "user", "content": f"{table(facts)}\nQuestion: {question}"}]


WAYS = {"rules": Prompt(FORM + RULES), "plain": Prompt(FORM)}


def _in_order(facts: list[Fact]) -> list[Fact]:
    """By filing, oldest first. The order depends only on the figures, so a label always means the same line."""
    return sorted(facts, key=lambda f: (f.filed, f.accn, f.end, f.start or "", f.tag))


def table(facts: list[Fact]) -> str:
    """Each filing and each period is written once, because models are paid by the digit."""
    lines, numbered = [], enumerate(_in_order(facts), 1)
    for (filed, accn, form), filing in groupby(numbered, key=lambda x: (x[1].filed, x[1].accn, x[1].form)):
        lines.append(f"\nFiling {accn}, form {form}, filed on {filed}")
        for (end, start), figures in groupby(filing, key=lambda x: (x[1].end, x[1].start)):
            lines.append(f"{start} to {end}" if start else f"on {end}")
            lines += [f"F{n} {f.tag} {_millions(f.value)}" for n, f in figures]
    return "\n".join(lines).strip() + "\n"


def _millions(dollars: float) -> str:
    """Exact, without zeros that say nothing: 5704, 2925.295, -0.5."""
    whole, rest = divmod(abs(Decimal(str(dollars))), 1_000_000)
    decimals = f"{rest / 1_000_000:.6f}"[1:].rstrip("0").rstrip(".")
    return f"{'-' if dollars < 0 else ''}{whole:.0f}{decimals}"


def in_our_terms(answer: Answer, facts: list[Fact]) -> Answer:
    """The model's answer with dollars for millions, and the ids of the figures for their labels.

    A label that is not in the table stays as it is, and the gate rejects it as a fact that does
    not exist.
    """
    ordered, cites = _in_order(facts), []
    for cite in answer.cites:
        label = re.fullmatch(r"\[?F?(\d{1,6})\]?", cite.strip(), re.ASCII | re.IGNORECASE)
        n = int(label[1]) if label else 0
        cites.append(ordered[n - 1].id if 1 <= n <= len(ordered) else cite)
    amount = answer.op == "value" and answer.value is not None
    return Answer(answer.value * 1e6 if amount else answer.value, answer.op, tuple(cites))
