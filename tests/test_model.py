import pytest

from tieout.exam import Answer, build, is_correct
from tieout.facts import Store
from tieout.gate import check
from tieout.model import ReplayModel, ScriptedModel, ask, record, retrieve


@pytest.fixture(scope="module")
def store():
    return Store.load()


@pytest.fixture(scope="module")
def questions(store):
    return build(store)


@pytest.fixture(scope="module")
def scripted(store, questions):
    return ask(ScriptedModel(), store, questions)


def test_scripted_model_answers_the_exam_from_the_text_alone(questions, scripted):
    # The scripted model is built to be right; this pins that it reads the text, not the scope.
    assert [q.text for q, a in zip(questions, scripted) if not is_correct(q, a)] == []


def test_scripted_answers_pass_the_gate(store, questions, scripted):
    assert [q.text for q, a in zip(questions, scripted) if check(store, q.scope, a)] == []


def test_model_gets_only_the_company_asked_about(store, questions):
    q = questions[0]
    assert {f.cik for f in retrieve(store, q)} == {q.scope.cik}


def test_unparsed_question_gets_no_number(store, questions):
    assert ScriptedModel().answer("What is the weather in London?", retrieve(store, questions[0])) == Answer(None)


def test_replay_gives_the_same_answers_twice(tmp_path, store, questions, scripted):
    path = tmp_path / "answers.jsonl"
    record(questions, scripted, path)
    first, second = (ask(ReplayModel.load(path), store, questions) for _ in range(2))
    assert first == second == scripted


def test_replay_refuses_a_question_it_did_not_record(tmp_path, store, questions, scripted):
    path = tmp_path / "answers.jsonl"
    record(questions[:1], scripted[:1], path)
    with pytest.raises(KeyError):
        ReplayModel.load(path).answer(questions[1].text, [])
