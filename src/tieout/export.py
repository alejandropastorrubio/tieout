"""Exports the exam for the web page: each question, its answer and the filing behind each number.

    uv run python -m tieout.export

The answers are the expected ones, computed from the data. No model wrote them.
"""
import json
from pathlib import Path

from .exam import Question, build
from .facts import COMPANIES, METRICS, Fact, Store, span

OUT = Path(__file__).resolve().parents[2] / "web" / "data.json"
# The same data as a script, so web/index.html works when opened as a file:
# browsers refuse to fetch data.json from a file:// page.
OUT_JS = OUT.with_name("data.js")


def filing_link(f: Fact) -> str:
    """The filing's index page on SEC EDGAR."""
    return f"https://www.sec.gov/Archives/edgar/data/{f.cik}/{f.accn.replace('-', '')}/{f.accn}-index.htm"


def fact_row(f: Fact) -> dict:
    return {"id": f.id, "metric": f.metric, "tag": f.tag, "start": f.start, "end": f.end,
            "span": span(f.start, f.end) if f.start else None, "value": f.value,
            "unit": "USD", "form": f.form, "accession": f.accn, "filed": f.filed, "link": filing_link(f)}


def question_row(store: Store, i: int, q: Question) -> dict:
    return {"id": i, "kind": q.kind, "text": q.text, "company": COMPANIES[q.scope.cik], "cik": q.scope.cik,
            "metrics": list(q.scope.metrics), "periods": list(q.scope.periods), "span": q.scope.span, "as_of": q.scope.as_of,
            "answer": {"value": q.expected.value, "op": q.expected.op,
                       "facts": [fact_row(store.by_id[c]) for c in q.expected.cites]}}


def export(store: Store) -> dict:
    return {"note": "Answers are computed from the data by tieout.exam, not written by a model. "
                    "Regenerate with: uv run python -m tieout.export",
            "metrics": {m: list(tags) for m, (tags, _) in METRICS.items()},
            "questions": [question_row(store, i, q) for i, q in enumerate(build(store))]}


def dumps(data: dict) -> str:
    return json.dumps(data, indent=1, ensure_ascii=False) + "\n"


def dumps_js(data: dict) -> str:
    return "window.TIEOUT_DATA = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"


def main() -> None:
    data = export(Store.load())
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(dumps(data))
    OUT_JS.write_text(dumps_js(data))
    n = data["questions"]
    print(f"Wrote {OUT.name} and {OUT_JS.name}: {len(n)} questions, {sum(len(q['answer']['facts']) for q in n)} cited figures.")


if __name__ == "__main__":
    main()
