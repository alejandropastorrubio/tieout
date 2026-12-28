"""T26, T27 and T30: which rows of a filing count as figures of a year, a quarter or a year to date."""
from datetime import date

import pytest

from tieout.facts import COMPANIES, METRICS, Store
from tieout.fetch import company_facts

CATERPILLAR, COSTCO, PFIZER = 18230, 909832, 78003


@pytest.fixture(scope="module")
def store():
    return Store.load()


@pytest.mark.parametrize("span, least", [("year", 357), ("quarter", 80)])
def test_no_two_periods_of_a_figure_are_too_close(store, span, least):
    # Caterpillar and Pfizer also report inventory on 2018-01-01, one day after their year end.
    for cik in COMPANIES:
        for metric in METRICS:
            ends = [date.fromisoformat(p) for p in store.periods(cik, metric, span)]
            assert all((b - a).days >= least for a, b in zip(ends, ends[1:])), (COMPANIES[cik], metric)


@pytest.mark.parametrize("cik", [CATERPILLAR, PFIZER])
def test_the_year_end_inventory_is_still_there(store, cik):
    assert "2017-12-31" in store.periods(cik, "inventory")
    assert "2018-01-01" not in store.periods(cik, "inventory")


def test_costco_2019_comes_from_its_own_10k(store):
    # The SEC labels every row of this filing Q4 instead of FY.
    for metric, millions in (("revenue", 152703), ("net income", 3659), ("total assets", 45400)):
        fact = store.lookup(COSTCO, metric, "2019-09-01", "2019-10-11")
        assert (fact.accn, fact.value) == ("0000909832-19-000019", millions * 1e6)


def row(start, end, val=1, **other):
    period = {"end": end} if start is None else {"start": start, "end": end}
    return {**period, "val": val, "accn": "0000000000-20-000001", "fy": 2019, "fp": "FY", "form": "10-K",
            "filed": "2020-02-01", **other}


def kept(tag, **tags):
    payload = {"facts": {"us-gaap": {t: {"units": {"USD": rows}} for t, rows in tags.items()}}}
    return [f.period for f in company_facts(320193, payload) if f.tag == tag]


YEAR = row("2019-01-01", "2019-12-31")


def test_the_form_decides_and_not_the_fiscal_period_label():
    rows = [{**YEAR, "fp": "Q4"}, row("2018-01-01", "2018-12-31", form="DEF 14A")]
    assert kept("NetIncomeLoss", NetIncomeLoss=rows) == ["2019-12-31"]


def test_periods_with_the_same_end_are_told_apart_by_length():
    rows = [YEAR, row("2019-10-01", "2019-12-31"), row("2019-01-01", "2019-09-30"), row("2019-01-01", "2019-06-30")]
    assert kept("NetIncomeLoss", NetIncomeLoss=rows) == [
        "2019-12-31", "2019-12-31/quarter", "2019-09-30/nine-months", "2019-06-30/half-year"]


def test_a_length_that_is_no_reporting_period_is_left_out():
    rows = [YEAR, row("2019-12-01", "2019-12-31"), row("2019-09-01", "2019-12-31"), row("2018-01-01", "2019-12-31")]
    assert kept("NetIncomeLoss", NetIncomeLoss=rows) == ["2019-12-31"]


def test_the_last_twelve_months_in_a_10q_are_not_a_fiscal_year():
    # Amazon reports its operating cash flow like this in every 10-Q.
    rows = [YEAR, row("2018-10-01", "2019-09-30", form="10-Q"), row("2019-07-01", "2019-09-30", form="10-Q")]
    assert kept("NetIncomeLoss", NetIncomeLoss=rows) == ["2019-12-31", "2019-09-30/quarter"]


def test_a_10q_can_repeat_or_change_a_fiscal_year():
    rows = [YEAR, {**YEAR, "form": "10-Q", "accn": "0000000000-20-000002", "val": 2}]
    assert kept("NetIncomeLoss", NetIncomeLoss=rows) == ["2019-12-31", "2019-12-31"]


def test_a_date_that_one_filing_gets_wrong_is_left_out():
    # Caterpillar's quarter ended 2011-03-31 is dated 03-30 in one filing.
    rows = [row("2019-01-01", "2019-03-31"), row("2019-01-01", "2019-03-31", accn="0000000000-20-000002"),
            row("2018-12-31", "2019-03-30", accn="0000000000-20-000003")]
    assert kept("NetIncomeLoss", NetIncomeLoss=rows) == ["2019-03-31/quarter"] * 2


def test_a_balance_needs_a_period_that_ends_that_day_or_starts_the_next():
    balances = [row(None, d) for d in ("2018-12-31", "2019-01-02", "2019-06-15", "2019-09-30", "2019-12-31")]
    flows = [YEAR, YEAR, row("2019-07-01", "2019-09-30")]
    assert kept("Assets", Assets=balances, NetIncomeLoss=flows) == ["2018-12-31", "2019-09-30", "2019-12-31"]
