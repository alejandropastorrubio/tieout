"""Point-in-time store of reported figures from SEC XBRL filings.

Two properties of the raw data decide the design:

* The `fy` field is the fiscal year of the *filing*, not of the figure. A 10-K
  for 2009 repeats the 2007 figures and labels them fy=2009. Periods here are
  identified by their end date only.
* A figure can be restated. Every filing that reported it is kept, and a lookup
  always says as of which date it is asking. When a calculation needs several
  figures they must come from one filing, because the next filing may have moved
  to a different accounting basis.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data" / "facts.json"

COMPANIES = {
    320193: "Apple", 789019: "Microsoft", 104169: "Walmart", 21344: "Coca-Cola",
    320187: "Nike", 78003: "Pfizer", 12927: "Boeing", 909832: "Costco",
    63908: "McDonald's", 18230: "Caterpillar", 1065280: "Netflix", 200406: "Johnson & Johnson",
}

# metric -> (XBRL tags in order of preference, is it a balance at a point in time?)
METRICS: dict[str, tuple[tuple[str, ...], bool]] = {
    "revenue": (("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"), False),
    "net income": (("NetIncomeLoss",), False),
    "operating income": (("OperatingIncomeLoss",), False),
    "operating cash flow": (("NetCashProvidedByUsedInOperatingActivities",), False),
    "research and development expense": (
        ("ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"), False),
    "total assets": (("Assets",), True),
    "shareholders' equity": (("StockholdersEquity",), True),
    "inventory": (("InventoryNet",), True),
}
TAG_TO_METRIC = {tag: m for m, (tags, _) in METRICS.items() for tag in tags}

# (company, tag) pairs where the tag does not hold the metric its name suggests, so its figures are
# not loaded. Johnson & Johnson's are 0% to 2.1% of revenue, and a web search summary lists the same
# amounts as charges for acquired in-process research (the filing was not opened). Its own research
# expense, 12.7% to 19.4% of revenue, is under the metric's second tag.
MISLEADING_TAGS = {(200406, "ResearchAndDevelopmentExpense")}


@dataclass(frozen=True)
class Fact:
    cik: int
    tag: str
    start: str | None
    end: str
    value: float
    accn: str
    form: str
    filed: str

    @property
    def id(self) -> str:
        return f"{self.accn}/{self.tag}/{self.end}"

    @property
    def metric(self) -> str:
        return TAG_TO_METRIC[self.tag]


class Store:
    def __init__(self, facts: list[Fact]):
        self.facts = facts
        self.by_id = {f.id: f for f in facts}
        self._companies: dict[int, list[Fact]] = {}
        self._figures: dict[tuple[int, str], dict[str, list[Fact]]] = {}
        for f in facts:
            self._companies.setdefault(f.cik, []).append(f)
            self._figures.setdefault((f.cik, f.metric), {}).setdefault(f.end, []).append(f)
        self._filings: dict[int, dict[str, dict[tuple[str, str], Fact]]] = {}
        for f in sorted(facts, key=lambda f: (f.filed, f.accn), reverse=True):
            self._filings.setdefault(f.cik, {}).setdefault(f.accn, {})[f.tag, f.end] = f

    @classmethod
    def load(cls, path: Path = DATA) -> "Store":
        facts = [Fact(**row) for row in json.loads(path.read_text())]
        return cls([f for f in facts if (f.cik, f.tag) not in MISLEADING_TAGS])

    def latest(self, cik: int, wants: list[tuple[tuple[str, ...], str]], as_of: str) -> list[Fact] | None:
        """The newest filing up to `as_of` that reports every wanted figure.

        Each want is (acceptable tags, period end). Wants with the same acceptable
        tags get the same tag, so a growth rate compares like with like.
        """
        for filing in self._filings.get(cik, {}).values():
            if next(iter(filing.values())).filed > as_of:
                continue
            if found := self._pick(filing, wants):
                return found
        return None

    def in_filing(self, cik: int, accn: str, wants: list[tuple[tuple[str, ...], str]]) -> list[Fact] | None:
        """The wanted figures as `latest` would choose them from one given filing."""
        filing = self._filings.get(cik, {}).get(accn)
        return self._pick(filing, wants) if filing else None

    @staticmethod
    def _pick(filing: dict[tuple[str, str], Fact], wants: list[tuple[tuple[str, ...], str]]) -> list[Fact] | None:
        """The first acceptable tag that the filing reports for every wanted period."""
        chosen = {}
        for tags in {tags for tags, _ in wants}:
            ends = [end for t, end in wants if t == tags]
            chosen[tags] = next((t for t in tags if all((t, e) in filing for e in ends)), None)
        if None in chosen.values():
            return None
        return [filing[chosen[tags], end] for tags, end in wants]

    def lookup(self, cik: int, metric: str, end: str, as_of: str) -> Fact | None:
        found = self.latest(cik, [(METRICS[metric][0], end)], as_of)
        return found[0] if found else None

    def vintages(self, cik: int, tag: str, end: str) -> list[Fact]:
        """Every filing that reported this figure, oldest first."""
        return [f[tag, end] for f in reversed(self._filings.get(cik, {}).values()) if (tag, end) in f]

    def company(self, cik: int) -> list[Fact]:
        """Every figure of one company, in the order of `facts`."""
        return list(self._companies.get(cik, []))

    def figures(self, cik: int, metric: str, end: str) -> list[Fact]:
        """Every figure of a metric for one period, from any filing and tag, in the order of `facts`."""
        return list(self._figures.get((cik, metric), {}).get(end, []))

    def periods(self, cik: int, metric: str) -> list[str]:
        return sorted(self._figures.get((cik, metric), {}))


def is_full_year(start: str, end: str) -> bool:
    """Fiscal years run 52 or 53 weeks at some retailers, so allow 357 to 372 days."""
    return 357 <= (date.fromisoformat(end) - date.fromisoformat(start)).days + 1 <= 372
