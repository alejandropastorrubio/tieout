import json

import pytest

from tieout.exam import Answer, build, is_correct
from tieout.facts import Store
from tieout.gate import check
from tieout.model import ReplayModel, ScriptedModel, Unreadable, ask, record, retrieve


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


ROW = {"question": "Q?", "value": 1.5, "op": "value", "cites": ["a/b/c"]}


def test_load_accepts_numbers_refusals_and_blank_lines(tmp_path):
    path = tmp_path / "answers.jsonl"
    rows = [ROW, ROW | {"question": "Whole?", "value": -3}, ROW | {"question": "None?", "value": None, "cites": []}]
    path.write_text("\n\n".join(map(json.dumps, rows)) + "\n")
    assert ReplayModel.load(path).answers == {
        "Q?": Answer(1.5, "value", ("a/b/c",)), "Whole?": Answer(-3, "value", ("a/b/c",)), "None?": Answer(None)}


def test_a_reply_that_could_not_be_read_is_not_replayed_as_not_reported(tmp_path):
    path = tmp_path / "answers.jsonl"
    refused = ROW | {"question": "Refused?", "value": None, "cites": [], "failure": None}
    cut = ROW | {"question": "Cut?", "value": None, "cites": [], "failure": "cut off before the end"}
    path.write_text(json.dumps(refused) + "\n" + json.dumps(cut) + "\n")
    replay = ReplayModel.load(path)
    assert replay.answer("Refused?", []) == Answer(None)
    with pytest.raises(Unreadable, match="cut off before the end"):
        replay.answer("Cut?", [])


@pytest.mark.parametrize("line, message", [
    (json.dumps(ROW), r"line 2 records a question a second time: Q\?"),
    (json.dumps(ROW | {"value": 2.5}), r"line 2 records a question a second time: Q\?"),
    *((json.dumps(ROW | {"question": "R?", "value": v}), r"line 2: the value must be a number or null: R\?")
      for v in ("12", "", True, [1.0], {}, float("nan"), float("inf"), 10**400)),
    *((json.dumps(ROW | {"question": "R?", "cites": c}), r"line 2: cites must be a list of strings: R\?")
      for c in ("a/b/c", None, [["a/b/c"]], [5], [None], {"a/b/c": 1})),
    *((json.dumps(ROW | {"question": "R?", "value": None, "failure": f}), "line 2: a failure must be a text")
      for f in ("", False, 1, ["cut"])),
    (json.dumps(ROW | {"question": "R?", "failure": "cut off"}), "line 2: a failure must be a text, on a line with no value"),
    (json.dumps(ROW | {"question": ["R?"]}), "line 2: the question must be a string"),
    *((text, "line 2 is not a JSON object with question, value, op and cites")
      for text in ("hello", "[1, 2]", '"text"', "7", "null", '{"question": "R?", "value": 1}', '{"question": ')),
])
def test_load_rejects_a_line_it_cannot_score(tmp_path, line, message):
    path = tmp_path / "answers.jsonl"
    path.write_text(json.dumps(ROW) + "\n" + line + "\n")
    with pytest.raises(ValueError, match=message):
        ReplayModel.load(path)


def test_a_scripted_model_does_not_remember_facts_it_is_no_longer_given():
    store = Store.load()
    question = "What was Apple's net income for the fiscal year ended 2009-09-26, as known on 2026-11-03?"
    facts, model = store.company(320193), ScriptedModel()
    now = model.answer(question, facts)
    before = model.answer(question, [f for f in facts if f.filed < "2010-01-01"])
    assert (before.value, now.value) == (5704e6, 8235e6)
    assert model.answer(question, []) == Answer(None) and model.answer(question, facts) == now
