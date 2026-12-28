"""T31: the Mistral model, with made-up replies. Nothing here touches the network."""
import email.message
import http.client
import io
import json
import ssl
import traceback
import urllib.error
import urllib.request

import pytest

from tieout import mistral
from tieout.exam import Answer
from tieout.mistral import KEY, TRIES, URL, ApiError, MistralModel, parse, post, read
from tieout.model import Unreadable

# No four characters in a row are hexadecimal, or a memory address in a repr could hold them by chance.
FAKE = "Zq8vWxKyTjRnPmHsLgVuQzXk"
GOOD = {"value": 0.5, "op": "ratio", "cites": ["a", "b"]}


def body(content, finish="stop", **other):
    return {"model": "mistral-5-nano-2612", "choices": [{"finish_reason": finish, "message": {"content": content}}],
            "usage": {"prompt_tokens": 900, "completion_tokens": 40}, **other}


def model(reply, seen=None):
    def send(payload):
        if seen is not None:
            seen.append(payload)
        return reply
    return MistralModel("mistral-5-nano", lambda q, facts: [{"role": "user", "content": q}], send=send)


@pytest.fixture(autouse=True)
def fake_key(monkeypatch):
    monkeypatch.setenv(KEY, FAKE)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to open a connection")
    monkeypatch.setattr("socket.socket.connect", refuse)
    monkeypatch.setattr("socket.create_connection", refuse)


class Api:
    """Plays back responses in order: a dict or bytes is a reply, an exception is raised."""

    def __init__(self, *responses):
        self.responses, self.requests, self.waits = list(responses), [], []

    def open(self, request, timeout):
        self.requests.append(request)
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return io.BytesIO(r if isinstance(r, bytes) else json.dumps(r).encode())

    def post(self, payload):
        return post(payload, self.open, self.waits.append)


def http_error(code, text="", **headers):
    found = email.message.Message()
    for k, v in headers.items():
        found[k.replace("_", "-")] = v
    return urllib.error.HTTPError(URL, code, "reason", found, io.BytesIO(text.encode()))


# What it asks for, and how it reads the reply


def test_it_asks_for_json_that_follows_the_schema():
    seen = []
    assert model(body(json.dumps(GOOD)), seen).answer("How much?", []) == Answer(0.5, "ratio", ("a", "b"))
    (sent,) = seen
    assert sent["model"] == "mistral-5-nano" and sent["messages"] == [{"role": "user", "content": "How much?"}]
    assert sent["response_format"]["type"] == "json_schema"
    assert sent["response_format"]["json_schema"]["schema"]["required"] == ["value", "op", "cites"]


def test_it_keeps_the_name_the_api_returns_and_what_the_reply_cost():
    usage = {"prompt_tokens": 900, "completion_tokens": 40, "prompt_tokens_details": {"cached_tokens": 800}}
    reply = model(body(json.dumps(GOOD), usage=usage)).ask("How much?", [])
    assert (reply.model, reply.prompt_tokens, reply.completion_tokens, reply.cached_tokens) == (
        "mistral-5-nano-2612", 900, 40, 800)
    assert reply.text == json.dumps(GOOD)


def test_the_reasoning_is_not_part_of_the_answer():
    chunks = [{"type": "thinking", "thinking": [{"type": "text", "text": '{"value": 1}'}]},
              {"type": "text", "text": json.dumps(GOOD)}]
    assert read(body(chunks)).answer == Answer(0.5, "ratio", ("a", "b"))


def test_not_reported_is_an_answer_and_not_a_failure():
    reply = read(body('{"value": null, "op": "value", "cites": []}'))
    assert (reply.answer, reply.failure) == (Answer(None), None)


@pytest.mark.parametrize("finish, failure", [
    ("length", "cut off before the end"), ("model_length", "cut off before the end"),
    ("tool_calls", "stopped early (tool_calls)")])
def test_a_reply_that_did_not_finish_is_a_failure_even_if_it_can_be_read(finish, failure):
    cut = body(json.dumps(GOOD), finish)
    assert (read(cut).answer, read(cut).failure) == (None, failure)
    with pytest.raises(Unreadable, match="cut off|stopped early"):
        model(cut).answer("How much?", [])


@pytest.mark.parametrize("text, failure", [
    ("", "not JSON"), ("The answer is 5.", "not JSON"), ('{"value": 5, "op": "val', "not JSON"),
    ('```json\n{"value": 5, "op": "value", "cites": []}\n```', "not JSON"), ("[" * 100_000, "not JSON"),
    ('{"value": 1, "value": 2, "op": "value", "cites": []}', "the same field twice"),
    ("[]", "JSON without"), ("5", "JSON without"), ('{"value": 5, "op": "value"}', "JSON without"),
    ('{"value": "5", "op": "value", "cites": []}', "not a number"),
    ('{"value": true, "op": "value", "cites": []}', "not a number"),
    ('{"value": NaN, "op": "value", "cites": []}', "not a number"),
    ('{"value": 1e999, "op": "value", "cites": []}', "not a number"),
    ('{"value": 5, "op": "sum", "cites": []}', "unknown kind"), ('{"value": 5, "op": [], "cites": []}', "unknown kind"),
    ('{"value": 5, "op": "value", "cites": "a"}', "not a list"), ('{"value": 5, "op": "value", "cites": [1]}', "not a list")])
def test_a_reply_that_cannot_be_read_is_a_failure_and_not_a_number(text, failure):
    with pytest.raises(Unreadable, match=failure):
        parse(text)
    reply = read(body(text))
    assert reply.answer is None and failure in reply.failure
    assert reply.text == text and reply.completion_tokens == 40  # kept, and paid for


@pytest.mark.parametrize("broken", [
    {}, [], {"choices": []}, body(None, usage=None), {**body("{}"), "choices": [{"message": {}}]}, body([{"text": "x"}]),
    body(5), body({"text": "{}"}), body(["{}"]),
    *(body("{}", usage={"prompt_tokens": n, "completion_tokens": 4}) for n in (None, "12", -5, 1.5, True)),
    body("{}", usage={"prompt_tokens": 9, "completion_tokens": 4, "prompt_tokens_details": {"cached_tokens": "x"}})])
def test_a_response_of_another_shape_is_the_apis_failure_and_not_the_models(broken):
    with pytest.raises(ApiError, match="expected shape"):
        read(broken)


def test_a_reply_the_api_broke_off_is_not_the_models_failure():
    with pytest.raises(ApiError, match="stopped the reply with an error"):
        read(body(json.dumps(GOOD), "error"))


# Sending


def test_it_sends_one_post_with_the_key_in_the_header_only():
    api = Api(body("{}"))
    assert api.post({"model": "m"}) == body("{}")
    (request,) = api.requests
    assert (request.full_url, request.get_method()) == (URL, "POST")
    assert request.get_header("Authorization") == f"Bearer {FAKE}"
    assert json.loads(request.data) == {"model": "m"}


@pytest.mark.parametrize("busy", [
    http_error(429), http_error(503), urllib.error.URLError("down"), TimeoutError(), ConnectionResetError(),
    http.client.IncompleteRead(b""), http.client.RemoteDisconnected(), b"<html>busy</html>", b"[" * 100_000])
def test_it_tries_again_when_the_api_is_busy(busy):
    api = Api(busy, body("{}"))
    assert api.post({}) == body("{}")
    assert api.waits == [1]


def test_it_says_what_kind_of_connection_problem_it_was():
    api = Api(*[urllib.error.URLError(ssl.SSLCertVerificationError("details")) for _ in range(TRIES)])
    with pytest.raises(ApiError, match=r"no response \(SSLCertVerificationError\)"):
        api.post({})


def test_it_waits_longer_each_time_and_gives_up():
    api = Api(*[http_error(429, "slow down") for _ in range(TRIES)])
    with pytest.raises(ApiError, match=f"HTTP 429: slow down, after {TRIES} tries") as e:
        api.post({})
    assert (api.waits, api.responses, e.value.status) == ([1, 2, 4, 8, 16], [], 429)


@pytest.mark.parametrize("header, wait", [("20", 20), ("0", 1), ("9999", 60), ("inf", 60), ("nan", 1), ("-5", 1),
                                          ("Mon, 28 Dec 2026 07:00:00 GMT", 1)])
def test_it_waits_as_long_as_the_api_asks_within_reason(header, wait):
    api = Api(http_error(429, Retry_After=header), body("{}"))
    api.post({})
    assert api.waits == [wait]


@pytest.mark.parametrize("code", [400, 401, 402, 403, 404, 422, 302])
def test_it_does_not_repeat_a_request_the_api_refused(code):
    api = Api(http_error(code, "no"))
    with pytest.raises(ApiError, match=f"HTTP {code}") as e:
        api.post({})
    assert (len(api.requests), api.waits, e.value.status) == (1, [], code)


def test_a_redirect_is_not_followed():
    # urllib would send the Authorization header on to the new address.
    request = urllib.request.Request(URL, b"{}", {"Authorization": f"Bearer {FAKE}"})
    for code in (301, 302, 303, 307, 308):
        assert mistral._NoRedirect().redirect_request(request, None, code, "", {}, "https://elsewhere.example") is None


# The key


def test_without_a_key_nothing_is_sent(monkeypatch):
    for value in (None, "", "  "):
        monkeypatch.delenv(KEY, raising=False) if value is None else monkeypatch.setenv(KEY, value)
        api = Api()
        with pytest.raises(ApiError, match=f"{KEY} is not set"):
            api.post({})
        assert api.requests == []


@pytest.mark.parametrize("key", [FAKE + "\nX: y", FAKE + "\u2026", FAKE + " " + FAKE])
def test_a_key_that_http_would_refuse_is_not_shown(monkeypatch, key):
    monkeypatch.setenv(KEY, key)
    api = Api()
    with pytest.raises(ApiError) as e:
        api.post({})
    assert api.requests == [] and FAKE not in "".join(traceback.format_exception(e.value))


@pytest.mark.parametrize("responses", [
    [body(json.dumps(GOOD))],
    [body("no")],
    [http_error(429, f"key {FAKE} is over its limit"), body(json.dumps(GOOD))],
    [http_error(503, f"Bearer {FAKE}") for _ in range(TRIES)],
    [http_error(400, f'{{"detail": "bad request from {FAKE}"}}')],
    [http_error(401, f"invalid key {FAKE[:4]}...{FAKE[-4:]}")],
    [http_error(403, FAKE)],
    [http_error(400, f"Incorrect API key provided: {FAKE[:4]}...{FAKE[-4:]}")],
    [http_error(402, f"key ending {FAKE[-6:]}")],
    [http_error(422, f"key {FAKE[:12]} {FAKE[12:]}")],
    [http_error(429, f"{FAKE[:4]}*** is over its limit") for _ in range(TRIES)],
    [OSError(f"proxy refused Bearer {FAKE}") for _ in range(TRIES)],
    [{"detail": FAKE}],
], ids=["answer", "unreadable", "busy then answer", "busy", "bad request", "bad key", "forbidden", "masked key",
        "end of the key", "broken key", "masked key, busy", "no connection", "odd response"])
def test_the_key_is_in_nothing_that_comes_out(responses, capsys, caplog):
    api = Api(*responses)
    m = MistralModel("mistral-5-nano", lambda q, facts: [{"role": "user", "content": q}], send=api.post)
    seen = [repr(m), repr(vars(m)), json.dumps(m.request("How much?", []))]
    try:
        seen.append(repr(m.ask("How much?", [])))
    except ApiError as e:
        seen += ["".join(traceback.format_exception(e)), repr(e), repr(vars(e))]
    out = "".join([*seen, *capsys.readouterr(), caplog.text])
    assert len(api.requests) >= 1 and all(r.get_header("Authorization") == f"Bearer {FAKE}" for r in api.requests)
    for i in range(len(FAKE) - 3):
        assert FAKE[i:i + 4] not in out
