"""T32: the runner for the paid run, with a made-up API. Nothing here touches the network."""
import email.message
import io
import json
import threading
import urllib.error
from collections import Counter

import pytest

from tieout import evaluate, mistral, study
from tieout.exam import Answer, build, is_correct
from tieout.facts import Store
from tieout.mistral import KEY, URL
from tieout.model import NaiveModel, ReplayModel, retrieve
from tieout.recording import PRICES, cost, costs, verify
from tieout.study import Budget, Stop, Study, lock, main, whole_lines

FAKE = "fake-key-QwErTyUiOpZxCvBnMmLk"
STORE = Store.load()
EXAM = build(STORE)[::25]  # 20 questions of every kind; the first run asks 10


def prompt(style):
    return lambda question, facts: [{"role": "system", "content": f"{style}\n" + "\n".join(f.id for f in facts[:20])},
                                    {"role": "user", "content": question}]


WAYS = {"rules": prompt("Mind the date."), "plain": prompt("Answer.")}
PARTS = len(PRICES) * len(WAYS)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to open a connection")
    monkeypatch.setattr("socket.socket.connect", refuse)
    monkeypatch.setattr("socket.create_connection", refuse)
    monkeypatch.setenv(KEY, FAKE)
    monkeypatch.setattr(mistral, "LONGEST_WAIT", 0)
    monkeypatch.setattr(study, "PAUSES", (0, 0, 0))


def http_error(code, text="no"):
    return urllib.error.HTTPError(URL, code, "reason", email.message.Message(), io.BytesIO(text.encode()))


def said(a):
    """An answer as a model writes it: amounts in millions, as in the table of figures it is shown."""
    amount = a.value is not None and a.op == "value"
    return json.dumps({"value": a.value / 1e6 if amount else a.value, "op": a.op, "cites": a.cites})


class Api:
    """Answers from the exam, unless `reply` gives something else for request number n: a text for
    what the model writes, a dict to change the response, or an exception to raise."""

    def __init__(self, reply=lambda n, question: None, tokens=lambda payload, size: (1000, 50)):
        self.reply, self.tokens, self.sent, self._one = reply, tokens, [], threading.Lock()

    def open(self, request, timeout):
        assert request.get_header("Authorization") == f"Bearer {FAKE}"
        payload = json.loads(request.data)
        style, question = payload["messages"][0]["content"].split("\n")[0], payload["messages"][1]["content"]
        with self._one:
            self.sent.append((payload["model"], style, question))
            other = self.reply(len(self.sent), question)
        if isinstance(other, BaseException):
            raise other
        a = next(q.expected for q in EXAM if q.text == question)
        text = other if isinstance(other, str) else said(a)
        prompt_tokens, completion_tokens = self.tokens(payload, len(request.data))
        body = {"model": payload["model"] + "-exact", "choices": [{"finish_reason": "stop", "message": {"content": text}}],
                "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}}
        return io.BytesIO(json.dumps(body | (other if isinstance(other, dict) else {})).encode())


def run(out, api, *args, exam=EXAM, ways=WAYS):
    main(list(args), (STORE, exam), ways, out, api.open)


def files(out):
    return sorted((out / "study").glob("*.*.jsonl"))


def rows(out):
    return [json.loads(text) for p in files(out) for text in whole_lines(p).splitlines()]


def ledger(out):
    return Budget(out / "study" / "spending.jsonl", 0)


# Before anything is sent


def test_without_a_limit_it_shows_the_expected_cost_and_sends_nothing(tmp_path, capsys):
    api = Api()
    run(tmp_path, api)
    printed = capsys.readouterr().out
    assert "expected cost" in printed and "NOT CONFIRMED" in printed and "Nothing was sent" in printed
    assert api.sent == [] and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("args", [["--limit", "0"], ["--limit", "-5"], ["--limit", "nan"], ["--limit", "inf"],
                                  ["--limit", "five"], ["--limit"], ["--rest"], ["--report", "--limit", "5"]])
def test_it_refuses_a_limit_that_is_no_limit(tmp_path, args):
    api = Api()
    with pytest.raises(SystemExit) as e:
        run(tmp_path, api, *args)
    assert e.value.code == 2 and api.sent == [] and list(tmp_path.iterdir()) == []


def test_the_expected_cost_is_printed_before_the_first_request(tmp_path, capsys):
    before = []
    run(tmp_path, Api(lambda n, q: before.append(capsys.readouterr().out) if n == 1 else None), "--limit", "5")
    assert "expected cost" in before[0]


def test_the_rest_does_not_start_before_the_first_questions(tmp_path):
    api = Api()
    with pytest.raises(SystemExit, match="the first 10 questions come before the rest"):
        run(tmp_path, api, "--limit", "5", "--rest")
    assert api.sent == []


def test_without_a_key_it_stops_and_nothing_counts_as_spent(tmp_path, monkeypatch):
    monkeypatch.delenv(KEY)
    with pytest.raises(SystemExit, match=f"{KEY} is not set"):
        run(tmp_path, Api(), "--limit", "5")
    assert rows(tmp_path) == [] and ledger(tmp_path).total == 0


# The first 10, then the rest


def test_ten_questions_first_and_the_rest_on_request(tmp_path, capsys):
    api = Api()
    run(tmp_path, api, "--limit", "5")
    first = {q for _, _, q in api.sent}
    assert len(api.sent) == 10 * PARTS and len(first) == 10
    assert {q.kind for q in EXAM if q.text in first} == {q.kind for q in EXAM}
    assert "not a result yet" in capsys.readouterr().out and not (tmp_path / "study.md").exists()

    run(tmp_path, api, "--limit", "5")  # the same command again asks nothing
    assert len(api.sent) == 10 * PARTS

    run(tmp_path, api, "--limit", "5", "--rest")
    assert Counter(api.sent) == {(m, s, q.text): 1 for m in PRICES for s in ("Mind the date.", "Answer.") for q in EXAM}
    assert "The study is complete" in capsys.readouterr().out and (tmp_path / "study.md").exists()


def test_after_the_first_questions_the_expected_cost_uses_the_real_tokens(tmp_path):
    run(tmp_path, Api(tokens=lambda payload, size: (3000, 700)), "--limit", "5")
    now = Study(STORE, EXAM, WAYS, tmp_path / "study")
    part = ("mistral-large-4", "plain")
    left = now.left(part)
    assert len(left) == 10
    assert now.expected(part, left) == pytest.approx(cost("mistral-large-4", 30_000, 7_000), rel=0.1)


# What is recorded


def test_a_line_holds_the_answer_and_what_it_took_to_get_it(tmp_path):
    run(tmp_path, Api(lambda n, q: "I think it was 5." if n % 2 else None), "--limit", "5")
    assert [p.name for p in files(tmp_path)] == sorted(f"{m}.{w}.jsonl" for m in PRICES for w in WAYS)
    for r in rows(tmp_path):
        q = next(q for q in EXAM if q.text == r["question"])
        assert (r["model"], r["prompt_tokens"], r["completion_tokens"]) == (r["asked"] + "-exact", 1000, 50)
        if r["failure"]:
            assert (r["failure"], r["value"], r["text"]) == ("not JSON", None, "I think it was 5.")
        else:
            assert is_correct(q, Answer(r["value"], r["op"])) and tuple(r["cites"]) == q.expected.cites
    assert sum(bool(r["failure"]) for r in rows(tmp_path)) == 5 * PARTS


def test_each_reply_is_on_the_disk_before_the_next_question(tmp_path):
    seen = []

    def reply(n, question):
        seen.append((n, len(rows(tmp_path))))
    run(tmp_path, Api(reply), "--limit", "5")
    # Four models ask at once, so at most three other replies can still be on their way.
    assert all(recorded >= n - len(PRICES) for n, recorded in seen)


# Stopping and going on


@pytest.mark.parametrize("problem, message", [
    (lambda: http_error(401), "HTTP 401"), (lambda: http_error(400, "bad"), "HTTP 400: bad"),
    (lambda: {"choices": []}, "expected shape"), (KeyboardInterrupt, "you pressed Ctrl-C")])
def test_a_stopped_run_goes_on_without_asking_twice(tmp_path, problem, message):
    api = Api(lambda n, q: problem() if n == 30 else None)
    with pytest.raises(SystemExit, match=message):
        run(tmp_path, api, "--limit", "5")
    recorded = rows(tmp_path)
    assert 26 <= len(recorded) < 10 * PARTS and not any(r["failure"] for r in recorded)  # not the model's failure
    unanswered = api.sent[29]
    run(tmp_path, api, "--limit", "5")
    assert Counter(api.sent) == {**Counter(set(api.sent)), unanswered: 2} and len(set(api.sent)) == 10 * PARTS
    assert len(rows(tmp_path)) == 10 * PARTS


@pytest.mark.parametrize("keep, again", [(0.5, 1), (1.0, 0)], ids=["half a line", "only the line break is missing"])
def test_it_goes_on_after_a_crash_cut_the_last_line(tmp_path, keep, again):
    api = Api()
    run(tmp_path, api, "--limit", "5")
    path = files(tmp_path)[0]
    *whole, last = path.read_bytes().splitlines(keepends=True)
    path.write_bytes(b"".join(whole) + last[:-1][:int(len(last) * keep)])
    run(tmp_path, api, "--limit", "5")
    assert len(api.sent) == 10 * PARTS + again
    assert len(path.read_text().splitlines()) == 10 and len(ReplayModel.load(path).answers) == 10


def test_a_line_damaged_anywhere_else_stops_the_run(tmp_path):
    api = Api()
    run(tmp_path, api, "--limit", "5")
    path = files(tmp_path)[0]
    path.write_text(path.read_text().replace('"question"', '"quest', 1))
    with pytest.raises(SystemExit, match=f"{path.name}: line 1 is not a JSON object"):
        run(tmp_path, api, "--limit", "5", "--rest")
    assert len(api.sent) == 10 * PARTS


def test_two_runs_at_the_same_time_are_refused(tmp_path):
    api, held = Api(), lock(tmp_path / "study" / "run.lock")
    with pytest.raises(SystemExit, match="another run is already using"):
        run(tmp_path, api, "--limit", "5")
    held.close()
    assert api.sent == []
    run(tmp_path, api, "--limit", "5")


# The limit


@pytest.mark.parametrize("limit", [0.05, 0.3, 0.7])
def test_it_never_goes_over_the_limit_even_if_every_reply_costs_the_most_it_can(tmp_path, limit):
    api = Api(tokens=lambda payload, size: (size, payload["max_tokens"]))
    with pytest.raises(SystemExit, match="would go over the limit"):
        run(tmp_path, api, "--limit", str(limit))
    assert len(rows(tmp_path)) == len(api.sent) > 0
    assert ledger(tmp_path).total == pytest.approx(
        sum(cost(r["asked"], r["prompt_tokens"], r["completion_tokens"]) for r in rows(tmp_path)))
    for _ in range(5):  # what was spent before counts, so trying again does not help
        with pytest.raises(SystemExit, match="would go over the limit"):
            run(tmp_path, api, "--limit", str(limit))
    assert ledger(tmp_path).total <= limit


def test_a_limit_below_one_request_sends_nothing(tmp_path):
    api = Api()
    with pytest.raises(SystemExit, match="would go over the limit"):
        run(tmp_path, api, "--limit", "0.0001")
    assert api.sent == []


@pytest.mark.parametrize("problem, billed", [
    (lambda: http_error(429), False), (lambda: http_error(503), False), (lambda: urllib.error.URLError("offline"), False),
    (lambda: http_error(504), True), (TimeoutError, True), (ConnectionResetError, True)])
def test_a_request_without_an_answer_counts_at_the_most_it_could_cost(tmp_path, problem, billed):
    api = Api(lambda n, q: problem() if n == 1 else None)
    run(tmp_path, api, "--limit", "5")
    answered = sum(cost(r["asked"], 1000, 50) for r in rows(tmp_path))
    assert len(api.sent) == 10 * PARTS + 1 and len(rows(tmp_path)) == 10 * PARTS
    assert (ledger(tmp_path).total > answered + 0.001) == billed
    assert ledger(tmp_path).total == pytest.approx(answered + sum(ledger(tmp_path).set_aside.values()))


def test_it_waits_for_a_busy_api_and_stops_if_it_stays_busy(tmp_path, capsys):
    tries = mistral.TRIES + 1  # one more than for a single request, so it has to pause
    nano = lambda: [m for m, _, _ in api.sent if m == "mistral-5-nano"]
    api = Api(lambda n, q: http_error(429) if api.sent[-1][0] == "mistral-5-nano" and len(nano()) <= tries else None)
    run(tmp_path, api, "--limit", "5")
    assert "mistral-5-nano: the API is busy (HTTP 429)" in capsys.readouterr().out
    assert len(rows(tmp_path)) == 10 * PARTS and len(api.sent) == 10 * PARTS + tries
    busy = Api(lambda n, q: http_error(429))
    with pytest.raises(SystemExit, match="HTTP 429"):
        run(tmp_path, busy, "--limit", "5", "--rest")
    assert len(rows(tmp_path)) == 10 * PARTS and ledger(tmp_path).set_aside == {}


def test_the_budget_survives_a_crash_and_a_lost_file(tmp_path):
    path = tmp_path / "spending.jsonl"
    budget = Budget(path, 1.0)
    budget.settle(budget.reserve(0.4), 0.1)
    budget.reserve(0.5)  # no answer: the program ends here
    path.write_text(path.read_text() + '{"request": 3, "at_m')  # nothing was sent before this line was whole
    again = Budget(path, 1.0)
    assert again.total == pytest.approx(0.6) and again.last == 2
    with pytest.raises(Stop, match="limit"):
        again.reserve(0.41)
    path.unlink()
    assert Budget(path, 1.0, recorded=0.1).total == 0.1


def test_a_damaged_budget_is_not_a_fresh_start(tmp_path):
    run(tmp_path, Api(), "--limit", "5")
    path = tmp_path / "study" / "spending.jsonl"
    path.write_text(path.read_text().replace('"at_most"', '"at_mo', 1))
    with pytest.raises(SystemExit, match="line 1 is damaged, so what was spent is not known"):
        run(tmp_path, Api(), "--limit", "5", "--rest")


# A recording only counts for the exam and the prompts it was made with


def test_a_recording_is_neither_continued_nor_scored_after_a_change(tmp_path, monkeypatch):
    api = Api()
    run(tmp_path, api, "--limit", "5")
    other_exam = EXAM[:-1]
    other_ways = WAYS | {"plain": prompt("Answer!")}
    for args in (["--limit", "5", "--rest"], ["--limit", "5"], ["--report"], []):
        with pytest.raises(SystemExit, match="recorded with another exam"):
            run(tmp_path, api, *args, exam=other_exam)
        with pytest.raises(SystemExit, match="plain.jsonl: it was recorded with another prompt, other figures or other"):
            run(tmp_path, api, *args, ways=other_ways)
    monkeypatch.setitem(mistral.SCHEMA, "title", "answer")
    with pytest.raises(SystemExit, match="rules.jsonl: it was recorded with another prompt"):
        run(tmp_path, api, "--report")
    assert len(api.sent) == 10 * PARTS


def test_a_recording_under_the_name_of_another_is_refused(tmp_path):
    run(tmp_path, Api(), "--limit", "5")
    a, b = files(tmp_path)[:2]
    b.write_text(a.read_text())
    with pytest.raises(SystemExit, match="it holds the replies of"):
        run(tmp_path, Api(), "--report")
    b.write_text("".join(a.read_text().splitlines(keepends=True)[:5]) + "".join(
        files(tmp_path)[2].read_text().splitlines(keepends=True)[5:]))
    with pytest.raises(SystemExit, match="2 pairs of model and way"):
        run(tmp_path, Api(), "--report")


# The report


def careless(n, question):
    """A model that makes the mistakes of `NaiveModel`, cannot be read on one question and gives up on another."""
    if question == EXAM[3].text:
        return '{"value": 12'
    if question == EXAM[7].text:
        return '{"value": null, "op": "value", "cites": []}'
    return said(NaiveModel().answer(question, retrieve(STORE, next(q for q in EXAM if q.text == question))))


def test_the_report_counts_what_the_replies_were(tmp_path, monkeypatch, capsys):
    api = Api(careless)
    run(tmp_path, api, "--limit", "5")
    run(tmp_path, api, "--limit", "5", "--rest")
    naive = evaluate.evaluate(NaiveModel(), STORE, [q for q in EXAM if q not in (EXAM[3], EXAM[7])])["all"]
    assert naive.wrong > 0 and naive.withheld_correct > 0  # so the numbers below say something
    assert EXAM[7].expected.value is not None  # so giving up on it was wrong, but no wrong number
    price = 20 * cost("mistral-large-4", 1000, 50)
    line = (f"| mistral-large-4 (in the replies: mistral-large-4-exact) | plain | 20 | {evaluate.pct(naive.correct, 20)} "
            f"| {evaluate.pct(naive.wrong, 20)} | 0 (0.0%) | {naive.withheld_correct} | {naive.refused + 1} "
            f"| {naive.refused_wrongly + 1} | 1 | ${price:.2f} |")
    report = (tmp_path / "study.md").read_text()
    assert line in report and "| Unreadable | Cost |" in report

    # One file of the study, with the command for any recording.
    capsys.readouterr()
    monkeypatch.setattr(evaluate, "build", lambda store: EXAM)
    monkeypatch.setattr(evaluate, "WAYS", WAYS)
    path = tmp_path / "study" / "mistral-large-4.plain.jsonl"
    evaluate.main(["--replay", str(path)])
    printed = capsys.readouterr().out
    assert "The answers of mistral-large-4 to the way of asking called \"plain\"." in printed
    assert f"| **all** | 20 | {evaluate.pct(naive.correct, 20)} | {evaluate.pct(naive.wrong, 20)} |" in printed
    assert f"| {naive.refused + 1} | {naive.refused_wrongly + 1} | 1 | ${price:.2f} |" in printed
    monkeypatch.setattr(evaluate, "build", lambda store: EXAM[1:])
    with pytest.raises(SystemExit, match="recorded with another exam"):
        evaluate.main(["--replay", str(path)])


def test_replayed_replies_are_the_ones_the_model_gave(tmp_path):
    run(tmp_path, Api(careless), "--limit", "5")
    recording = ReplayModel.load(tmp_path / "study" / "mistral-5-nano.rules.jsonl")
    assert verify(recording, STORE, EXAM, WAYS) == ("mistral-5-nano", "rules")
    assert sum(costs(recording).values()) == pytest.approx(10 * cost("mistral-5-nano", 1000, 50))


def test_cached_tokens_cost_less():
    price = PRICES["mistral-5-flash"]
    assert cost("mistral-5-flash", 1_000_000, 0, 1_000_000) == pytest.approx(price.cached)
    assert cost("mistral-5-flash", 1_000_000, 1_000_000, 400_000) == pytest.approx(
        0.6 * price.input + 0.4 * price.cached + price.output)
    assert cost("mistral-5-flash", 10, 0, 99) == cost("mistral-5-flash", 10, 0, 10)  # never below zero


# The key


@pytest.mark.parametrize("problem", [
    lambda: None, lambda: "no JSON", lambda: http_error(429, FAKE), lambda: http_error(400, f"bad key {FAKE[:6]}...{FAKE[-4:]}"),
    lambda: OSError(f"Bearer {FAKE}"), lambda: {"choices": FAKE}, lambda: RuntimeError("a bug"), KeyboardInterrupt])
def test_the_key_is_in_no_file_and_no_output(tmp_path, capsys, problem):
    try:
        run(tmp_path, Api(lambda n, q: problem()), "--limit", "5")
        said = ""
    except (SystemExit, RuntimeError) as e:
        said = f"{e} {e!r}"
    captured = capsys.readouterr()
    everything = said + captured.out + captured.err + "".join(p.read_text() for p in tmp_path.rglob("*") if p.is_file())
    assert "expected cost" in everything
    assert not any(FAKE[i:i + 4] in everything for i in range(len(FAKE) - 3) if FAKE[i:i + 4] not in ("fake", "-key"))
