"""Rebuilds data/facts.json from the SEC's public XBRL API (no key needed).

    uv run python -m tieout.fetch
"""
import json
import time
import urllib.request

from .facts import COMPANIES, DATA, METRICS, TAG_TO_METRIC, is_full_year

URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{:010d}.json"


def annual_facts(cik: int, payload: dict) -> list[dict]:
    rows = {}
    for tag, metric in TAG_TO_METRIC.items():
        units = payload["facts"].get("us-gaap", {}).get(tag, {}).get("units", {})
        balance = METRICS[metric][1]
        for r in units.get("USD", []):
            if r["form"] not in ("10-K", "10-K/A") or r["fp"] != "FY":
                continue
            if not balance and not is_full_year(r["start"], r["end"]):
                continue
            row = dict(cik=cik, tag=tag, start=r.get("start"), end=r["end"], value=r["val"],
                       accn=r["accn"], form=r["form"], filed=r["filed"])
            rows[(tag, r["end"], r["accn"])] = row
    return list(rows.values())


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
