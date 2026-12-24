"""T21: a growth rate or ratio over a figure of zero is rejected, not a crash."""
import json
import math

import pytest

from tieout.exam import Answer, Scope
from tieout.facts import DATA, Fact, Store
from tieout.gate import check

JNJ = 200406
RND = "research and development expense"
# The 10-K filed on 2024-02-16 tags fiscal 2021 and 2022 research and development as zero.
FILING = "0000200406-24-000013/ResearchAndDevelopmentExpense/"
FY23, FY22 = FILING + "2023-12-31", FILING + "2023-01-01"
GROWTH = Scope(JNJ, "growth", (RND,), ("2023-12-31", "2023-01-01"), "2024-02-16")


@pytest.fixture(scope="module")
def store():
    # The raw file: Store.load leaves these zero figures out, for the reason given at MISLEADING_TAGS.
    return Store([Fact(**row) for row in json.loads(DATA.read_text())])


@pytest.mark.parametrize("value", [0.0, 1.0, -1.0, 483e6, math.inf, math.nan])
@pytest.mark.parametrize("level", ["tie", "scope"])
def test_growth_from_zero_is_rejected(store, value, level):
    assert check(store, GROWTH, Answer(value, "growth", (FY23, FY22)), level) == ["divides by a figure of zero"]


def test_every_zero_figure_is_rejected_as_a_denominator(store):
    zeros = [f.id for f in store.facts if f.value == 0]
    assert len(zeros) == 3
    others = [f.id for f in store.facts if f.cik == JNJ]
    for op in ("growth", "ratio"):
        assert all(check(store, GROWTH, Answer(0.0, op, (other, zero))) == ["divides by a figure of zero"]
                   for zero in zeros for other in others)


def test_a_zero_that_is_not_a_denominator_still_counts(store):
    value = Scope(JNJ, "value", (RND,), ("2023-01-01",), "2024-02-16")
    assert check(store, value, Answer(0.0, "value", (FY22,))) == []
    assert check(store, value, Answer(1.0, "value", (FY22,))) == ["stated value does not follow from the cited facts"]
    share = Scope(JNJ, "ratio", (RND, "revenue"), ("2023-01-01",), "2024-02-16")
    top, bottom = store.latest(JNJ, share.wants(), share.as_of)
    assert (top.id, bottom.value > 0) == (FY22, True)
    assert check(store, share, Answer(0.0, "ratio", (top.id, bottom.id))) == []
