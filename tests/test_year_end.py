"""T26 and T27: which rows of a 10-K count as figures of a fiscal year."""
from datetime import date

import pytest

from tieout.facts import COMPANIES, METRICS, Store
from tieout.fetch import annual_facts

CATERPILLAR, COSTCO, PFIZER = 18230, 909832, 78003


@pytest.fixture(scope="module")
def store():
    return Store.load()


def test_no_two_periods_of_a_figure_are_less_than_a_year_apart(store):
    # Caterpillar and Pfizer also report inventory on 2018-01-01, one day after their year end.
    for cik in COMPANIES:
        for metric in METRICS:
            ends = [date.fromisoformat(p) for p in store.periods(cik, metric)]
            assert all((b - a).days >= 357 for a, b in zip(ends, ends[1:])), (COMPANIES[cik], metric)


@pytest.mark.parametrize("cik", [CATERPILLAR, PFIZER])
def test_the_year_end_inventory_is_still_there(store, cik):
    assert "2017-12-31" in store.periods(cik, "inventory")
    assert "2018-01-01" not in store.periods(cik, "inventory")


def test_costco_2019_comes_from_its_own_10k(store):
    # The SEC labels every row of this filing Q4 instead of FY.
    for metric, millions in (("revenue", 152703), ("net income", 3659), ("total assets", 45400)):
        fact = store.lookup(COSTCO, metric, "2019-09-01", "2019-10-11")
        assert (fact.accn, fact.value) == ("0000909832-19-000019", millions * 1e6)


def row(start, end, val, **other):
    period = {"end": end} if start is None else {"start": start, "end": end}
    return {**period, "val": val, "accn": "0000000000-20-000001", "fy": 2019, "fp": "FY", "form": "10-K",
            "filed": "2020-02-01", **other}


def ends(tag, **tags):
    payload = {"facts": {"us-gaap": {t: {"units": {"USD": rows}} for t, rows in tags.items()}}}
    return [f["end"] for f in annual_facts(320193, payload) if f["tag"] == tag]


def test_the_form_decides_and_not_the_fiscal_period_label():
    rows = [row("2019-01-01", "2019-12-31", 1, fp="Q4"), row("2018-01-01", "2018-12-31", 2, form="10-Q")]
    assert ends("NetIncomeLoss", NetIncomeLoss=rows) == ["2019-12-31"]


def test_a_quarter_inside_a_10k_is_not_a_year():
    rows = [row("2019-01-01", "2019-12-31", 1), row("2019-10-01", "2019-12-31", 2), row("2019-01-01", "2019-09-30", 3)]
    assert ends("NetIncomeLoss", NetIncomeLoss=rows) == ["2019-12-31"]


def test_a_balance_needs_a_year_that_ends_that_day_or_starts_the_next():
    balances = [row(None, d, 1) for d in ("2018-12-31", "2019-01-01", "2019-09-30", "2019-12-31")]
    income = [row("2019-01-01", "2019-12-31", 1)]
    assert ends("Assets", Assets=balances, NetIncomeLoss=income) == ["2018-12-31", "2019-12-31"]
