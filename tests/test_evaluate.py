import pytest

from tieout.evaluate import OUT, evaluate, render
from tieout.exam import build
from tieout.facts import Store
from tieout.model import NaiveModel, ScriptedModel


@pytest.fixture(scope="module")
def store():
    return Store.load()


@pytest.fixture(scope="module")
def questions(store):
    return build(store)


def test_counts_add_up(store, questions):
    for s in evaluate(NaiveModel(), store, questions).values():
        assert s.shown_correct + s.shown_wrong + s.withheld_correct + s.withheld_wrong == s.questions
        assert s.shown_correct + s.withheld_correct == s.correct


def test_scripted_model_is_right_and_never_withheld(store, questions):
    s = evaluate(ScriptedModel(), store, questions)["all"]
    assert (s.correct, s.withheld_correct, s.withheld_wrong) == (len(questions), 0, 0)


def test_gate_stops_every_mistake_of_the_naive_model(store, questions):
    scores = evaluate(NaiveModel(), store, questions)
    assert scores["all"].shown_wrong == 0
    assert scores["too early"].correct == 0  # it peeks ahead on every one, so the test has mistakes to catch
    assert scores["restated"].withheld_wrong > 0 and scores["growth"].withheld_wrong > 0


def test_committed_table_is_up_to_date_and_labelled_as_scripted():
    committed = OUT.read_text()
    assert render() == committed
    assert "scripted code, not language models" in committed
