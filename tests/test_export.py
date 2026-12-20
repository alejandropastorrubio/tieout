import json
import re

import pytest

from tieout.exam import compute
from tieout.export import OUT, OUT_JS, dumps, dumps_js, export
from tieout.facts import Store

LINK = re.compile(r"^https://www\.sec\.gov/Archives/edgar/data/(\d+)/(\d{18})/(\d{10}-\d{2}-\d{6})-index\.htm$")


@pytest.fixture(scope="module")
def built():
    return export(Store.load())


def test_committed_file_is_up_to_date(built):
    assert OUT.read_text() == dumps(built), "web/data.json is stale: run uv run python -m tieout.export"
    assert OUT_JS.read_text() == dumps_js(built), "web/data.js is stale: run uv run python -m tieout.export"


def test_every_number_carries_a_filing_link(built):
    store = Store.load()
    for q in built["questions"]:
        a = q["answer"]
        assert (a["value"] is None) == (not a["facts"])
        for f in a["facts"]:
            m = LINK.match(f["link"])
            assert m, f["link"]
            assert int(m[1]) == q["cik"] and m[2] == f["accession"].replace("-", "") and m[3] == f["accession"]
            assert store.by_id[f["id"]].value == f["value"]


def test_answers_follow_from_the_cited_figures(built):
    for q in built["questions"]:
        a = q["answer"]
        if a["facts"]:
            assert a["value"] == compute(a["op"], [f["value"] for f in a["facts"]])


def test_file_is_plain_json():
    data = json.loads(OUT.read_text())
    assert len(data["questions"]) > 0
