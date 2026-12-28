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

import fnmatch
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data" / "facts.json"

COMPANIES = {
    320193: "Apple", 789019: "Microsoft", 104169: "Walmart", 21344: "Coca-Cola",
    320187: "Nike", 78003: "Pfizer", 12927: "Boeing", 909832: "Costco",
    63908: "McDonald's", 18230: "Caterpillar", 1065280: "Netflix", 200406: "Johnson & Johnson",
    # The other members of the Dow Jones Industrial Average on 28 December 2026. Alphabet replaced
    # Verizon on 29 June 2026. Of the 12 above, Pfizer, Costco and Netflix are not members.
    66740: "3M", 1652044: "Alphabet", 1018724: "Amazon", 4962: "American Express", 318154: "Amgen",
    93410: "Chevron", 858877: "Cisco", 1744489: "Disney", 886982: "Goldman Sachs", 354950: "Home Depot",
    773840: "Honeywell", 51143: "IBM", 19617: "JPMorgan Chase", 310158: "Merck", 1045810: "Nvidia",
    80424: "Procter & Gamble", 1108524: "Salesforce", 89800: "Sherwin-Williams", 86312: "Travelers",
    731766: "UnitedHealth", 1403161: "Visa",
}

# metric -> (XBRL tags in order of preference, is it a balance at a point in time?)
METRICS: dict[str, tuple[tuple[str, ...], bool]] = {
    # The last tag is the total of a bank: its interest income is counted after the interest it pays.
    "revenue": (("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet",
                 "RevenuesNetOfInterestExpense"), False),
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

# (company, tag) pairs whose figures are not loaded, because the tag does not hold the metric its name
# suggests. The filings themselves were not opened: the reasons come from other figures in the same
# filings and from summaries of the companies' reports found by web search.
MISLEADING_TAGS = {
    (200406, "ResearchAndDevelopmentExpense"):
        "Johnson & Johnson: research bought with other companies, 0% to 2.1% of revenue. Its own research "
        "expense, 12.7% to 19.4% of revenue, is under the metric's second tag",
    (200406, "OperatingIncomeLoss"):
        "Johnson & Johnson: the total of its segments, before costs they do not carry. It is above income "
        "before tax every year, by 827m in fiscal 2009",
    (66740, "ResearchAndDevelopmentExpense"):
        "3M: only a part of the line in its income statement, which also has related expenses. That line "
        "was 1,390m for nine months of 2019, and the tag says 1,253m for the whole year",
    (4962, "RevenueFromContractWithCustomerExcludingAssessedTax"):
        "American Express: fees without interest income, 38.8bn of 65.9bn in 2024",
    (4962, "OperatingIncomeLoss"): "American Express: income before tax",
    (86312, "OperatingIncomeLoss"): "Travelers: income after tax, without gains on investments",
    (1744489, "OperatingIncomeLoss"): "Disney: the total of its segments, before costs they do not carry",
    (773840, "OperatingIncomeLoss"): "Honeywell: the total of its segments, before costs they do not carry",
    (89800, "OperatingIncomeLoss"): "Sherwin-Williams: the total of its segments, before costs they do not carry",
}

# Single figures that are not loaded, as a pattern for `Fact.id` and the reason. They stay in
# data/facts.json. tests/test_companies.py checks that no other figure looks wrong in the same ways.
WRONG_FIGURES = {
    **dict.fromkeys((
        "0000950123-11-019773/Assets/2009-12-31", "0000019617-12-000163/Assets/2009-12-31",
        "0000950123-11-019773/StockholdersEquity/2009-12-31", "0000019617-12-000163/StockholdersEquity/2009-12-31",
    ), "JPMorgan Chase: the balance of 1 January 2010, after new accounting rules, dated a day early"),
    **dict.fromkeys((
        "0000950123-11-019072/StockholdersEquity/2009-12-31", "0001193125-12-077400/StockholdersEquity/2009-12-31",
        "0001193125-13-070554/StockholdersEquity/2009-12-31",
    ), "American Express: the balance of 1 January 2010, after new accounting rules, dated a day early"),
    "0001193125-15-059931/StockholdersEquity/2010-12-31": "American Express: the figure of 2011, dated 2010",
    **dict.fromkeys((
        "0001193125-16-469798/Assets/2013-12-31", "0001193125-17-047588/Assets/2014-12-31",
        "0000004962-18-000032/Assets/2015-12-31", "0000004962-19-000018/Assets/2016-12-31",
        "0000004962-20-000030/Assets/2017-12-31", "0000004962-21-000013/Assets/2018-12-31",
        "0000004962-22-000008/Assets/2019-12-31", "0000004962-23-000006/Assets/2020-12-31",
        "0000004962-24-000013/Assets/2021-12-31",
    ), "American Express: rounded to a billion, which is not a new figure"),
    "0000080424-14-000057/Revenues/*": "Procter & Gamble: a part of its sales, 29.4bn of 83.1bn in fiscal 2014",
    "0000950123-11-020067/*/2008-11-30": "Goldman Sachs: its fiscal 2008 ended on 28 November",
}
_WRONG = re.compile("|".join(map(fnmatch.translate, WRONG_FIGURES)))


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
        return cls([f for f in facts if (f.cik, f.tag) not in MISLEADING_TAGS and not _WRONG.match(f.id)])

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
