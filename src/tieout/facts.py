"""Point-in-time store of reported figures from SEC XBRL filings.

Two properties of the raw data decide the design:

* The `fy` field is the fiscal year of the *filing*, not of the figure. A 10-K
  for 2009 repeats the 2007 figures and labels them fy=2009. Periods here are
  identified by their end date and their length, because a quarter, the year to
  date and the full year can end on the same day.
* A figure can be restated. Every filing that reported it is kept, and a lookup
  always says as of which date it is asking. When a calculation needs several
  figures they must come from one filing, because the next filing may have moved
  to a different accounting basis.
"""
from __future__ import annotations

import fnmatch
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cached_property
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
# data/facts.json. tests/test_companies.py and tests/test_quarters.py check that
# no other figure looks wrong in the same ways.
WRONG_FIGURES = {
    **dict.fromkeys((
        "0000950123-11-019773/Assets/2009-12-31", "0000019617-12-000163/Assets/2009-12-31",
        "0000950123-11-019773/StockholdersEquity/2009-12-31", "0000019617-12-000163/StockholdersEquity/2009-12-31",
        "0000950123-10-074254/Assets/2009-12-31", "0000950123-10-102689/Assets/2009-12-31",
        "0000950123-10-074254/StockholdersEquity/2009-12-31", "0000950123-10-102689/StockholdersEquity/2009-12-31",
        "0000950123-11-095314/Assets/2009-12-31", "0000950123-11-095314/StockholdersEquity/2009-12-31",
    ), "JPMorgan Chase: the balance of 1 January 2010, after new accounting rules, dated a day early"),
    **dict.fromkeys((
        "0000950123-11-019072/StockholdersEquity/2009-12-31", "0001193125-12-077400/StockholdersEquity/2009-12-31",
        "0001193125-13-070554/StockholdersEquity/2009-12-31", "0000950123-10-072749/StockholdersEquity/2009-12-31",
        "0000950123-10-100214/StockholdersEquity/2009-12-31",
    ), "American Express: the balance of 1 January 2010, after new accounting rules, dated a day early"),
    "0001193125-15-059931/StockholdersEquity/2010-12-31": "American Express: the figure of 2011, dated 2010",
    "0000004962-17-000040/StockholdersEquity/2016-03-31": "American Express: the figure of December 2016, dated March",
    **dict.fromkeys((
        "0001193125-16-746492/StockholdersEquity/2016-09-30", "0000004962-17-000105/StockholdersEquity/2016-09-30",
    ), "American Express: rounded to a billion, and no filing has the exact figure"),
    **dict.fromkeys((
        "0000950123-10-072749/NetCashProvidedByUsedInOperatingActivities/20??-12-31",
        "0000950123-10-072749/NetCashProvidedByUsedInOperatingActivities/20??-03-31/quarter",
    ), "American Express: earlier periods from a text, rounded to 100 million"),
    "0000891618-09-000166/StockholdersEquity/*": "Chevron: with the part of its companies that others own",
    "0001108524-19-000025/NetIncomeLoss/2019-01-31/quarter": "Salesforce: the figure of the next quarter",
    "0000080424-14-000057/Revenues/*": "Procter & Gamble: a part of its sales, 29.4bn of 83.1bn in fiscal 2014",
    **dict.fromkeys((
        "0000950123-09-029919/StockholdersEquity/2008-12-26", "0000950123-10-074469/StockholdersEquity/2008-12-26",
    ), "Goldman Sachs: the end of a month between two fiscal years, not of a year or a quarter"),
    "0001193125-13-028520/*/quarter": "Amazon: its table of quarters swaps 2011 and 2012",
    **dict.fromkeys((
        "0000950123-09-025362/*", "0000950123-09-054872/*",
    ), "Merck: these are Schering-Plough's own figures. It became Merck in November 2009"),
    **dict.fromkeys((
        "0001193125-11-083157/SalesRevenueNet/*/quarter", "0001193125-12-134679/SalesRevenueNet/*/quarter",
    ), "Walmart: its table of quarters has net sales and not total revenue"),
    "0000063908-19-000062/StockholdersEquity/2018-03-31": "McDonald's: the minus sign is missing",
    "0000018230-09-000331/ResearchAndDevelopmentExpense/*": "Caterpillar: an expense with a minus sign",
}
_WRONG = re.compile("|".join(map(fnmatch.translate, WRONG_FIGURES)))

# (company, tag) pairs where a later filing repeats a figure in whole billions, from a text or a side
# table. That is not a new figure, so it is not loaded.
ROUNDED = {(4962, "Assets"), (4962, "StockholdersEquity"), (51143, "Revenues")}

# The lengths a reported period has, in days with the first and the last one counted. Fiscal quarters
# run 12 to 14 weeks, and Costco's last one 16 or 17. "half-year" and "nine-months" are the year to
# date in a 10-Q for the second and the third quarter; in the first it is the quarter itself.
SPANS = {"quarter": (84, 119), "half-year": (168, 189), "nine-months": (252, 280), "year": (357, 372)}


def span(start: str, end: str) -> str | None:
    """The kind of period these dates make, or None when it is none of `SPANS`."""
    days = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    return next((name for name, (low, high) in SPANS.items() if low <= days <= high), None)


def period_name(metric: str, end: str, span: str) -> str:
    """How the store names a period: 2023-09-30 for the year that ends that day, 2023-09-30/quarter
    for the quarter. A balance belongs to a day, so its period is only the date."""
    return end if span == "year" or METRICS[metric][1] else f"{end}/{span}"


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

    @cached_property
    def id(self) -> str:
        return f"{self.accn}/{self.tag}/{self.period}"

    @cached_property
    def period(self) -> str:
        """The end date and, unless it is a full year or a balance, the kind of period."""
        return self.end if self.start is None else period_name(self.metric, self.end, span(self.start, self.end))

    @property
    def metric(self) -> str:
        return TAG_TO_METRIC[self.tag]


def read(path: Path = DATA) -> list[Fact]:
    """Every figure in the data file, also those that `Store.load` leaves out.

    The file has one line per filing. Each figure is a tag, the first and last day of its period
    and a value in dollars; a balance has no first day.
    """
    return [Fact(filing["cik"], tag, start, end, value, filing["accn"], filing["form"], filing["filed"])
            for filing in json.loads(path.read_text()) for tag, start, end, value in filing["facts"]]


def write(facts: Iterable[Fact], path: Path = DATA) -> None:
    filings: dict[tuple, list] = {}
    for f in sorted(facts, key=lambda f: (f.cik, f.filed, f.accn, f.tag, f.end, f.start or "")):
        filings.setdefault((f.cik, f.accn, f.form, f.filed), []).append([f.tag, f.start, f.end, f.value])
    lines = [json.dumps(dict(cik=cik, accn=accn, form=form, filed=filed, facts=rows), separators=(",", ":"))
             for (cik, accn, form, filed), rows in filings.items()]
    path.write_text("[\n" + ",\n".join(lines) + "\n]\n")


def usable(facts: Iterable[Fact]) -> list[Fact]:
    """The figures that are what they seem to be: without those in the three lists above."""
    listed = [f for f in facts if (f.cik, f.tag) not in MISLEADING_TAGS and not _WRONG.match(f.id)]
    exact: dict[tuple, set[float]] = {}
    rounded = set()
    for f in sorted((f for f in listed if (f.cik, f.tag) in ROUNDED), key=lambda f: (f.filed, f.accn)):
        earlier = exact.setdefault((f.cik, f.tag, f.period), set())
        if f.value not in earlier and any(round(v, -9) == f.value for v in earlier):
            rounded.add(f.id)
        else:
            earlier.add(f.value)
    return [f for f in listed if f.id not in rounded]


class Store:
    def __init__(self, facts: list[Fact]):
        self.facts = facts
        self.by_id = {f.id: f for f in facts}
        self._companies: dict[int, list[Fact]] = {}
        self._figures: dict[tuple[int, str], dict[str, list[Fact]]] = {}
        self._year_ends: dict[int, set[str]] = {}
        for f in facts:
            self._companies.setdefault(f.cik, []).append(f)
            self._figures.setdefault((f.cik, f.metric), {}).setdefault(f.period, []).append(f)
            if f.start and f.period == f.end:  # a full year
                before = (date.fromisoformat(f.start) - timedelta(days=1)).isoformat()
                self._year_ends.setdefault(f.cik, set()).update((f.end, before))
        self._filings: dict[int, dict[str, dict[tuple[str, str], Fact]]] = {}
        self._reporting: dict[tuple[int, str], list[dict[tuple[str, str], Fact]]] = {}  # filings with a period, newest first
        for f in sorted(facts, key=lambda f: (f.filed, f.accn), reverse=True):
            filing = self._filings.setdefault(f.cik, {}).setdefault(f.accn, {})
            filing[f.tag, f.period] = f
            filings = self._reporting.setdefault((f.cik, f.period), [])
            if not filings or filings[-1] is not filing:
                filings.append(filing)

    @classmethod
    def load(cls, path: Path = DATA) -> "Store":
        return cls(usable(read(path)))

    def latest(self, cik: int, wants: list[tuple[tuple[str, ...], str]], as_of: str) -> list[Fact] | None:
        """The newest filing up to `as_of` that reports every wanted figure.

        Each want is (acceptable tags, period as `Fact.period` names it). Wants with the same acceptable
        tags get the same tag, so a growth rate compares like with like.
        """
        for filing in self._reporting.get((cik, wants[0][1]), []):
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
            periods = [period for t, period in wants if t == tags]
            chosen[tags] = next((t for t in tags if all((t, p) in filing for p in periods)), None)
        if None in chosen.values():
            return None
        return [filing[chosen[tags], period] for tags, period in wants]

    def lookup(self, cik: int, metric: str, end: str, as_of: str, span: str = "year") -> Fact | None:
        found = self.latest(cik, [(METRICS[metric][0], period_name(metric, end, span))], as_of)
        return found[0] if found else None

    def vintages(self, cik: int, tag: str, period: str) -> list[Fact]:
        """Every filing that reported this figure, oldest first."""
        return [f[tag, period] for f in reversed(self._reporting.get((cik, period), [])) if (tag, period) in f]

    def company(self, cik: int) -> list[Fact]:
        """Every figure of one company, in the order of `facts`."""
        return list(self._companies.get(cik, []))

    def figures(self, cik: int, metric: str, period: str) -> list[Fact]:
        """Every figure of a metric for one period, from any filing and tag, in the order of `facts`."""
        return list(self._figures.get((cik, metric), {}).get(period, []))

    def periods(self, cik: int, metric: str, span: str = "year") -> list[str]:
        """The end dates of every "year" or "quarter" with this metric.

        A balance counts as the year's on the last day of a fiscal year, and as a quarter's on any
        other day.
        """
        found = self._figures.get((cik, metric), {})
        if METRICS[metric][1]:
            year_ends = self._year_ends.get(cik, set())
            return sorted(p for p in found if (p in year_ends) == (span == "year"))
        return sorted(p[:10] for p in found if p == period_name(metric, p[:10], span))
