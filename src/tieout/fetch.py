"""Rebuilds data/facts.json from the SEC's public XBRL API (no key needed).

    uv run python -m tieout.fetch
"""
import json
import time
import urllib.request
from datetime import date, timedelta

from .facts import COMPANIES, DATA, METRICS, TAG_TO_METRIC, is_full_year

URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{:010d}.json"


def _annual_reports(payload: dict, tag: str) -> list[dict]:
    """The tag's rows from 10-K filings.

    The form decides, not the row's `fp` field: Costco's 10-K for the year ended
    2019-09-01 is labelled Q4 instead of FY.
    """
    units = payload["facts"].get("us-gaap", {}).get(tag, {}).get("units", {})
    return [r for r in units.get("USD", []) if r["form"] in ("10-K", "10-K/A")]


def annual_facts(cik: int, payload: dict) -> list[dict]:
    reports = {tag: _annual_reports(payload, tag) for tag in TAG_TO_METRIC}
    flows = {tag: [r for r in rows if "start" in r and is_full_year(r["start"], r["end"])]
             for tag, rows in reports.items() if not METRICS[TAG_TO_METRIC[tag]][1]}
    # A balance counts if a full year ends that day or starts the next. A 10-K can also carry one
    # from another day: Caterpillar and Pfizer give inventory on 2018-01-01, after an accounting change.
    year_ends = {r["end"] for rows in flows.values() for r in rows}
    year_ends |= {(date.fromisoformat(r["start"]) - timedelta(days=1)).isoformat() for rows in flows.values() for r in rows}
    return [dict(cik=cik, tag=tag, start=r.get("start"), end=r["end"], value=r["val"],
                 accn=r["accn"], form=r["form"], filed=r["filed"])
            for tag, rows in reports.items()
            for r in flows.get(tag, [r for r in rows if r["end"] in year_ends])]


def main() -> None:
    out = []
    for cik, name in COMPANIES.items():
        req = urllib.request.Request(URL.format(cik), headers={"User-Agent": "tieout-research/0.1"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            payload = json.load(resp)
        rows = annual_facts(cik, payload)
        print(f"{name:20} {payload['entityName']:32} {len(rows):5} annual facts")
        out += rows
        time.sleep(0.3)
    out.sort(key=lambda r: (r["cik"], r["tag"], r["end"], r["filed"], r["accn"]))
    DATA.parent.mkdir(exist_ok=True)
    DATA.write_text("[\n" + ",\n".join(json.dumps(r, separators=(",", ":")) for r in out) + "\n]\n")
    print(f"wrote {len(out)} facts to {DATA}")


if __name__ == "__main__":
    main()
