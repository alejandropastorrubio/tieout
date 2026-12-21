import pytest

from tieout.exam import build, is_correct, possessive
from tieout.facts import COMPANIES, Store
from tieout.model import ScriptedModel, ask


@pytest.mark.parametrize("name, want", [("Apple", "Apple's"), ("McDonald's", "McDonald's"),
                                        ("Johnson & Johnson", "Johnson & Johnson's"), ("Express", "Express'")])
def test_possessive(name, want):
    assert possessive(name) == want


@pytest.fixture(scope="module")
def everything():
    store = Store.load()
    return store, build(store, per_kind=100000)


def test_no_question_doubles_the_possessive(everything):
    _, questions = everything
    assert [q.text for q in questions if "'s'" in q.text] == []
    mcd = [q.text for q in questions if COMPANIES[q.scope.cik] == "McDonald's"]
    assert mcd and all(" McDonald's " in t for t in mcd)


def test_scripted_model_still_reads_every_company(everything):
    store, questions = everything
    answers = ask(ScriptedModel(), store, questions)
    assert [q.text for q, a in zip(questions, answers) if not is_correct(q, a)] == []
