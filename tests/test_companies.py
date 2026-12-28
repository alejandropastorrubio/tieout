"""T29: the companies in the data, and the figures of theirs that are left out because they mislead."""
from collections import Counter
from fnmatch import fnmatchcase

import pytest

from tieout.exam import close
from tieout.facts import COMPANIES, METRICS, MISLEADING_TAGS, ROUNDED, WRONG_FIGURES, Store, read
from tieout.fetch import company_facts

CIK = {name: cik for cik, name in COMPANIES.items()}
ANY_DAY = "9999-12-31"


@pytest.fixture(scope="module")
def raw():
    return Store(read())


@pytest.fixture(scope="module")
def store():
    return Store.load()


def vintages(store):
    """Every reported value of each figure, oldest first."""
    return [store.vintages(*k) for k in {(f.cik, f.tag, f.period) for f in store.facts}]


def test_all_30_members_of_the_dow_are_there(store):
    assert len(set(COMPANIES.values()) - {"Pfizer", "Costco", "Netflix"}) == 30
    assert "Alphabet" in CIK and "Verizon" not in CIK  # it replaced Verizon on 29 June 2026
    assert all(store.periods(cik, metric) for cik in COMPANIES for metric in ("revenue", "net income", "total assets"))


def test_no_two_figures_share_an_id(raw):
    assert len(raw.by_id) == len(raw.facts)


# Billions of dollars as the companies announced them, from summaries of their results found by web
# search on 28 December 2026. The filings were not opened.
@pytest.mark.parametrize("name, end, announced", [
    ("3M", "2024-12-31", {"revenue": "24.6", "operating cash flow": "1.8"}),
    ("Alphabet", "2024-12-31", {"revenue": "350.0", "net income": "100.1", "operating income": "112.4"}),
    ("Amazon", "2024-12-31", {"revenue": "638.0", "net income": "59.2", "operating income": "68.6",
                              "operating cash flow": "115.9"}),
    ("American Express", "2024-12-31", {"revenue": "65.9", "net income": "10.1"}),
    ("Amgen", "2024-12-31", {"revenue": "33.4", "operating income": "7.3", "research and development expense": "6.0"}),
    ("Chevron", "2024-12-31", {"net income": "17.7", "operating cash flow": "31.5"}),
    ("Cisco", "2025-07-26", {"revenue": "56.7", "operating cash flow": "14.2"}),
    ("Disney", "2024-09-28", {"revenue": "91.4", "net income": "5.0"}),
    ("Goldman Sachs", "2024-12-31", {"revenue": "53.5", "net income": "14.3"}),
    ("Home Depot", "2025-02-02", {"revenue": "159.5", "net income": "14.8", "operating income": "21.5"}),
    ("Honeywell", "2025-12-31", {"revenue": "37.4"}),
    ("IBM", "2024-12-31", {"revenue": "62.8", "net income": "6.0", "operating cash flow": "13.4",
                           "research and development expense": "7.5"}),
    ("JPMorgan Chase", "2024-12-31", {"revenue": "177.6", "net income": "58.5", "shareholders' equity": "344.8"}),
    ("Merck", "2024-12-31", {"revenue": "64.2", "net income": "17.1"}),
    ("Nvidia", "2025-01-26", {"revenue": "130.5", "net income": "72.9", "operating income": "81.5"}),
    ("Procter & Gamble", "2025-06-30", {"revenue": "84.3", "operating cash flow": "17.8"}),
    ("Salesforce", "2025-01-31", {"revenue": "37.9", "operating income": "7.2", "operating cash flow": "13.1"}),
    ("Sherwin-Williams", "2024-12-31", {"revenue": "23.1", "net income": "2.7", "operating cash flow": "3.2"}),
    ("Travelers", "2024-12-31", {"revenue": "46.4", "net income": "5.0"}),
    ("UnitedHealth", "2024-12-31", {"revenue": "400.3", "net income": "14.4", "operating income": "32.3",
                                    "operating cash flow": "24.2"}),
    ("Visa", "2025-09-30", {"revenue": "40.0", "net income": "20.1"}),
])
def test_the_figures_are_those_the_company_announced(store, name, end, announced):
    # As first filed: Honeywell and others recast some of these years later.
    found = {}
    for metric in announced:
        first = min(store.figures(CIK[name], metric, end), key=lambda f: f.filed).filed
        found[metric] = f"{store.lookup(CIK[name], metric, end, first).value / 1e9:.1f}"
    assert found == announced


def test_every_figure_left_out_is_in_the_raw_data_and_not_in_the_store(raw, store):
    for cik, tag in MISLEADING_TAGS:
        assert any((f.cik, f.tag) == (cik, tag) for f in raw.facts), (COMPANIES[cik], tag)
    for pattern in WRONG_FIGURES:
        assert any(fnmatchcase(i, pattern) for i in raw.by_id), pattern
    left_out = [f for f in raw.facts if f.id not in store.by_id]
    reasons = Counter("tag" if (f.cik, f.tag) in MISLEADING_TAGS else "figure" if any(fnmatchcase(f.id, p) for p in WRONG_FIGURES)
                      else "rounded" if (f.cik, f.tag) in ROUNDED else "none" for f in left_out)
    # docs/details.md quotes these numbers.
    assert (len(raw.facts), len(store.facts), reasons) == (47177, 46348, {"tag": 680, "figure": 109, "rounded": 40})


# In each case the newest filing says something else, and the answer would have been wrong.
@pytest.mark.parametrize("name, metric, end, millions", [
    ("JPMorgan Chase", "total assets", "2009-12-31", 2031989),  # not 2,119,673, the balance a day later
    ("JPMorgan Chase", "shareholders' equity", "2009-12-31", 165365),  # not 160,845
    ("American Express", "shareholders' equity", "2009-12-31", 14406),  # not 12,637
    ("American Express", "shareholders' equity", "2010-12-31", 16230),  # not 18,794, the figure of 2011
    ("American Express", "total assets", "2013-12-31", 153375),  # not 153,000
    ("American Express", "revenue", "2024-12-31", 65949),  # not 38,825, without interest
    ("Procter & Gamble", "revenue", "2014-06-30", 74401),  # recast twice, but never 29,400
    ("Goldman Sachs", "net income", "2008-11-28", 2322),
])
def test_what_a_misleading_figure_would_have_replaced(raw, store, name, metric, end, millions):
    assert store.lookup(CIK[name], metric, end, ANY_DAY).value == millions * 1e6
    left_out = {f.id for f in raw.figures(CIK[name], metric, end)} - set(store.by_id)
    assert left_out or name == "Goldman Sachs"


def test_goldman_sachs_has_one_fiscal_2008(store):
    assert [p for p in store.periods(CIK["Goldman Sachs"], "net income") if p.startswith("2008")] == ["2008-11-28"]


@pytest.mark.parametrize("name", ["American Express", "Disney", "Goldman Sachs", "Honeywell", "Johnson & Johnson",
                                  "JPMorgan Chase", "Sherwin-Williams", "Travelers"])
def test_a_company_without_a_true_operating_income_has_none(store, name):
    assert store.periods(CIK[name], "operating income") == []


def test_no_later_filing_only_rounds_a_figure(raw, store):
    """A figure in billions, from a text or a side table, is not a new figure."""
    def rounded(store):
        return {(COMPANIES[v[0].cik], v[0].metric) for v in vintages(store) for i, new in enumerate(v) for old in v[:i]
                if not close("value", new.value, old.value) and new.value in (round(old.value, -8), round(old.value, -9))}
    # Coca-Cola's changes are real: 1,963m and 2,037m for two quarters of 2017 make the 4,000m of the half year,
    # and all three quarters of 2011 rose by 3m, one of them to 2,800m.
    # Procter & Gamble's four quarters of fiscal 2017, one of them 2,900m, make its recast year.
    real = {("Coca-Cola", "operating income"), ("Coca-Cola", "net income"), ("Procter & Gamble", "operating income")}
    assert rounded(raw) == real | {("American Express", "total assets"), ("American Express", "shareholders' equity"),
                                   ("IBM", "revenue"), ("3M", "research and development expense")}
    assert rounded(store) == real


def test_the_revenue_line_used_is_never_the_smaller_one(raw, store):
    """The first tag that a filing reports is the one the exam expects, so it has to be the total."""
    tags = METRICS["revenue"][0]

    def smaller(store):
        lines = {}
        for f in store.facts:
            if f.metric == "revenue":
                lines.setdefault((f.cik, f.accn, f.period), {})[f.tag] = f.value
        return {(COMPANIES[cik], period[:4]) for (cik, _, period), found in lines.items()
                if (used := next(found[t] for t in tags if t in found)) < max(found.values())
                and not close("value", used, max(found.values()))}
    # Chevron's total of 2020 counts the losses of companies it owns in part, so it is below its sales.
    assert smaller(store) == {("Chevron", "2020")}
    assert {name for name, _ in smaller(raw) - smaller(store)} == {"American Express", "Procter & Gamble"}


def test_a_row_without_a_first_day_is_not_a_year():
    # Goldman Sachs reports a loss for December 2008, between two fiscal years, with only its last day.
    row = {"end": "2008-12-31", "val": -780, "accn": "0000950123-11-020067", "form": "10-K", "filed": "2011-03-01"}
    payload = {"facts": {"us-gaap": {"NetIncomeLoss": {"units": {"USD": [row]}}}}}
    assert company_facts(886982, payload) == []
