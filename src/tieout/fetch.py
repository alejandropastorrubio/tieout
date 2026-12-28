"""Rebuilds data/facts.json from the SEC's public XBRL API (no key needed).

    uv run python -m tieout.fetch

Every 10-K, 10-Q and 8-K the API has is read, with amendments. Rules on dates decide what is kept.
"""
import json
import time
import urllib.request
from collections import Counter
from datetime import date, timedelta
from itertools import pairwise

from .facts import COMPANIES, DATA, METRICS, TAG_TO_METRIC, Fact, span, write

URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{:010d}.json"
# A company that changes its accounting or sells a business can recast past years in an 8-K, months
# before the next 10-K. Coca-Cola did in September 2019.
FORMS = ("10-K", "10-K/A", "10-Q", "10-Q/A", "8-K", "8-K/A")


def _misdated(rows: list[dict]) -> set[str]:
    """Of two dates less than a week apart, the one that fewer rows give, or else the later one.

    Such a date is a typo, like Caterpillar's quarter ended 2011-03-30 in one filing and 03-31 in all
    others, or the first day of a year, as in Pfizer's inventory of 2018-01-01.
    """
    count = Counter(r["end"] for r in rows)
    return {a if count[a] < count[b] else b for a, b in pairwise(sorted(count))
            if (date.fromisoformat(b) - date.fromisoformat(a)).days < 7}


def company_facts(cik: int, payload: dict) -> list[Fact]:
    """The figures of fiscal years, quarters and years to date, and the balances at the end of one.

    The form decides what a filing is, not the row's `fp` field: Costco's 10-K for the year ended
    2019-09-01 is labelled Q4 instead of FY.
    """
    rows = [{**r, "tag": tag} for tag in TAG_TO_METRIC
            for r in payload["facts"].get("us-gaap", {}).get(tag, {}).get("units", {}).get("USD", [])
            if r["form"] in FORMS]
    misdated = _misdated(rows)
    rows = [r for r in rows if r["end"] not in misdated]
    # A few flows have no first day, such as Goldman Sachs's loss of December 2008, between two fiscal years.
    flows = [(r, span(r["start"], r["end"])) for r in rows if "start" in r]
    # Amazon's 10-Qs report the last twelve months at every quarter end. That is not a fiscal year,
    # so a year needs a 10-K that reports one with the same end.
    years = {r["end"] for r, kind in flows if kind == "year" and r["form"].startswith("10-K")}
    flows = [(r, kind) for r, kind in flows if kind and (kind != "year" or r["end"] in years)]
    # A balance counts if a year or quarter ends that day or starts the next.
    ends = {end for r, kind in flows if kind in ("year", "quarter")
            for end in (r["end"], (date.fromisoformat(r["start"]) - timedelta(days=1)).isoformat())}
    balances = [r for r in rows if METRICS[TAG_TO_METRIC[r["tag"]]][1] and r["end"] in ends]
    facts = [Fact(cik, r["tag"], r.get("start"), r["end"], r["val"], r["accn"], r["form"], r["filed"])
             for r in [r for r, _ in flows] + balances]
    return list({f.id: f for f in facts}.values())


def main() -> None:
    out = []
    for cik, name in COMPANIES.items():
        req = urllib.request.Request(URL.format(cik), headers={"User-Agent": "tieout-research/0.1"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            payload = json.load(resp)
        facts = company_facts(cik, payload)
        print(f"{name:20} {payload['entityName']:32} {len(facts):5} facts from {len({f.accn for f in facts})} filings")
        out += facts
        time.sleep(0.3)
    DATA.parent.mkdir(exist_ok=True)
    write(out)
    print(f"wrote {len(out)} facts to {DATA}")


if __name__ == "__main__":
    main()
