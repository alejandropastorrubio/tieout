import json

import pytest

from tieout.evaluate import OUT, Score, evaluate, main, render, table
from tieout.exam import Answer, build
from tieout.facts import Store
from tieout.model import NaiveModel, ScriptedModel, Unreadable, ask, record


@pytest.fixture(scope="module")
def store():
    return Store.load()


@pytest.fixture(scope="module")
def questions(store):
    return build(store)


def test_counts_add_up(store, questions):
    for s in evaluate(NaiveModel(), store, questions).values():
        assert s.shown_correct + s.shown_wrong + s.withheld_correct + s.withheld_wrong + s.refused_wrongly == s.questions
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


@pytest.mark.parametrize("model", [ScriptedModel(), NaiveModel()])
def test_replay_prints_the_table_of_the_recorded_model_and_writes_nothing(tmp_path, capsys, store, questions, model):
    path = tmp_path / "answers.jsonl"
    record(questions, ask(model, store, questions), path)
    before = {p: p.read_bytes() for p in OUT.parent.iterdir()}
    main(["--replay", str(path)])
    printed = capsys.readouterr().out
    assert "\n".join(table("answers.jsonl", evaluate(model, store, questions))) in printed
    assert printed.startswith("# Evaluation of recorded answers: answers.jsonl\n")
    assert {p: p.read_bytes() for p in OUT.parent.iterdir()} == before
    assert list(tmp_path.iterdir()) == [path]


def test_replay_stops_with_a_message_when_the_file_cannot_be_scored(tmp_path, store, questions):
    path = tmp_path / "answers.jsonl"
    answers = ask(ScriptedModel(), store, questions)
    record(questions[:-1], answers[:-1], path)
    with pytest.raises(SystemExit, match="no answer for 1 of 500 exam questions"):
        main(["--replay", str(path)])
    record(questions, answers, path)
    first, *rest = path.read_text().splitlines()
    path.write_text("\n".join([json.dumps(json.loads(first) | {"value": "12"}), *rest]))
    with pytest.raises(SystemExit, match="line 1: the value must be a number or null"):
        main(["--replay", str(path)])
    path.write_text('{"question": "What was it?"}\n')
    with pytest.raises(SystemExit, match="line 1 is not a JSON object with question, value, op and cites"):
        main(["--replay", str(path)])
    with pytest.raises(SystemExit, match="No such file"):
        main(["--replay", str(tmp_path / "missing.jsonl")])


def test_one_wrong_answer_in_500_does_not_print_as_zero_percent():
    s = Score(questions=500, correct=499, shown_correct=499, shown_wrong=1)
    assert "| 499 (99.8%) | 1 (0.2%) | 1 (0.2%) |" in table("model", {"all": s})[-1]


class Mumbling:
    """`NaiveModel`, except that nobody can read every fifth reply."""

    def __init__(self):
        self.n = 0

    def answer(self, question, facts):
        self.n += 1
        if self.n % 5 == 0:
            raise Unreadable("not JSON")
        return NaiveModel().answer(question, facts)


class Timid:
    """`NaiveModel`, except that it says "not reported" to every third question."""

    def __init__(self):
        self.n = 0

    def answer(self, question, facts):
        self.n += 1
        return Answer(None) if self.n % 3 == 0 else NaiveModel().answer(question, facts)


def test_a_wrong_refusal_is_not_a_wrong_number(store, questions):
    s, asked = evaluate(Timid(), store, questions)["all"], questions[2::3]
    numbers = evaluate(NaiveModel(), store, [q for n, q in enumerate(questions, 1) if n % 3])["all"]
    reported = sum(q.expected.value is not None for q in asked)
    assert 0 < reported < len(asked) and numbers.refused == 0 and numbers.wrong > 0
    assert (s.refused, s.refused_wrongly) == (len(asked), reported)
    assert (s.wrong, s.shown_wrong, s.withheld_wrong) == (numbers.wrong, 0, numbers.withheld_wrong)
    assert s.correct == numbers.correct + len(asked) - reported
    assert s.reasons["says not reported, but it was"] == reported  # the gate stops them all


def test_unreadable_replies_are_neither_wrong_nor_refused(store, questions):
    cost = {q.text: 0.01 for q in questions}
    scores, rest = evaluate(Mumbling(), store, questions, cost), [q for n, q in enumerate(questions, 1) if n % 5]
    s, readable = scores["all"], evaluate(NaiveModel(), store, rest)["all"]
    assert (s.questions, s.unreadable) == (len(questions), len(questions) // 5)
    for count in ("correct", "wrong", "refused", "shown_correct", "shown_wrong", "withheld_correct", "withheld_wrong",
                  "refused_wrongly", "reasons"):
        assert getattr(s, count) == getattr(readable, count)
    assert readable.wrong > 0 and s.cost == pytest.approx(len(questions) * 0.01)
    lines = table("model", scores)
    assert lines[2].endswith("| Of those, wrongly | Unreadable | Cost |")
    assert [r for r in lines if r.startswith("| **all**")][0].endswith(f"| {s.refused} | {s.refused_wrongly} | {s.unreadable} | ${s.cost:.2f} |")
    unpriced = table("model", evaluate(Mumbling(), store, questions))
    assert unpriced[2].endswith("| Of those, wrongly | Unreadable |") and "$" not in "".join(unpriced)
    for rows in (lines, unpriced):
        assert len({r.count("|") for r in rows if r.startswith("|")}) == 1
