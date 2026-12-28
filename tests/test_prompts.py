"""T33: the two ways of asking. The texts are part of the study, so a change to them has to be on purpose."""
import hashlib
import json
import re

import pytest

from tieout.exam import Answer, build, is_correct
from tieout import prompts
from tieout.facts import COMPANIES, METRICS, Fact, Store
from tieout.gate import check
from tieout.mistral import MistralModel
from tieout.model import ScriptedModel
from tieout.prompts import FORM, WAYS, in_our_terms, table

RULES, PLAIN = WAYS["rules"], WAYS["plain"]


@pytest.fixture(scope="module")
def store():
    return Store.load()


@pytest.fixture(scope="module")
def questions(store):
    return build(store)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]


@pytest.mark.parametrize("way, expected", [("rules", "5ce411d4007c0d94"), ("plain", "84a2e02b021cd4f9")])
def test_the_texts_are_the_ones_the_study_fixed(way, expected):
    # If this fails, answers recorded with the old text say nothing about the new one.
    assert digest(WAYS[way].instructions) == expected


def test_the_decimals_asked_for_are_enough_to_be_right(questions):
    # With two decimals most right answers would count as wrong, and the study would measure our wording.
    asked = [q for q in questions if q.scope.op != "value" and q.expected.value is not None]
    right = {n: sum(is_correct(q, Answer(round(q.expected.value, n), q.scope.op)) for q in asked) for n in (2, 4)}
    assert right[4] == len(asked) and right[2] < len(asked) / 4
    assert all("at least four decimals" in way.instructions for way in WAYS.values())


def test_only_the_rules_differ(store, questions):
    q = questions[0]
    facts = store.company(q.scope.cik)
    (rules, same), (plain, also) = RULES(q.text, facts), PLAIN(q.text, facts)
    assert same == also and same["content"].endswith(f"\nQuestion: {q.text}")
    assert plain["content"] == FORM and rules["content"].startswith(FORM)
    assert "newest filing" in rules["content"] and "filing, up to" not in plain["content"]


def test_the_rules_name_the_tags_in_the_order_the_gate_uses():
    for metric, (tags, _) in METRICS.items():
        assert (f"- {metric}: {', then '.join(tags)}\n" in RULES.instructions) == (len(tags) > 1)


def facts_shown(text, cik):
    """The figures a reader can take from the table's text alone, with the label as the only id."""
    found, filing, period = {}, None, None
    for line in text.splitlines():
        if m := re.fullmatch(r"Filing (\S+), form (\S+), filed on (\S+)", line):
            filing, period = m, None
        elif m := re.fullmatch(r"(?:(\S+) to|on) (\S+)", line):
            period = m
        elif m := re.fullmatch(r"(F\d+) (\S+) (-?\d+(?:\.\d+)?)", line):
            found[m[1]] = Fact(cik, m[2], period[1], period[2], float(m[3]), filing[1], filing[2], filing[3])
        else:
            assert line == "", line
    return found


def test_the_table_is_enough_to_answer_every_question(store, questions):
    # A reader that follows the rules and sees only the text gets every answer right, and the gate lets it through.
    shown, scripted = {}, ScriptedModel()
    for q in questions:
        facts = store.company(q.scope.cik)
        if q.scope.cik not in shown:
            shown[q.scope.cik] = facts_shown(table(facts), q.scope.cik)
        found = shown[q.scope.cik]
        assert len(found) == len(facts)
        labels = {f.id: label for label, f in found.items()}
        a = scripted.answer(q.text, list(found.values()))
        a = in_our_terms(Answer(a.value, a.op, tuple(labels[c] for c in a.cites)), facts)
        assert a.cites == q.expected.cites and is_correct(q, a)
        assert check(store, q.scope, a) == []


@pytest.mark.parametrize("dollars, shown", [
    (5704000000, "5704"), (2925295000, "2925.295"), (-500000, "-0.5"), (0, "0"), (1, "0.000001"), (-6995000000, "-6995"),
    (3875393000000, "3875393"), (19176100000, "19176.1"), (1000000.0, "1"), (10000000, "10")])
def test_millions_are_exact(dollars, shown):
    assert prompts._millions(dollars) == shown


def test_every_figure_can_be_read_back_from_the_table(store):
    for cik in COMPANIES:
        facts = store.company(cik)
        shown = facts_shown(table(facts), cik)
        ids = in_our_terms(Answer(1, "value", tuple(shown)), facts).cites
        assert len(set(ids)) == len(facts)
        for i, seen in zip(ids, shown.values(), strict=True):
            fact = store.by_id[i]
            assert abs(seen.value * 1e6 - fact.value) <= 1e-12 * abs(fact.value)
            assert (fact.tag, fact.start, fact.end, fact.accn, fact.filed) == (
                seen.tag, seen.start, seen.end, seen.accn, seen.filed)


def test_labels_do_not_depend_on_the_order_of_the_facts(store):
    facts = store.company(320193)
    assert table(facts) == table(facts[::-1])


def cited(cites, facts):
    return in_our_terms(Answer(1, "value", cites), facts).cites


@pytest.mark.parametrize("cite", ["F0", "F999999", "F-1", "F1.5", "", "Assets", "F\u0661", "0001193125-09-214859"])
def test_a_label_that_is_not_in_the_table_stays_as_it_is(store, cite):
    assert cited((cite,), store.company(320193)) == (cite,)


def test_a_label_can_come_with_brackets_or_without_the_letter(store):
    facts = store.company(320193)
    assert len({*cited(("F2", "[F2]", "2", " F2 ", "f2"), facts)}) == 1 and "F2" not in cited(("F2",), facts)


def test_only_amounts_are_turned_into_dollars():
    assert [in_our_terms(Answer(v, op), []).value for v, op in ((5, "value"), (0.5, "growth"), (0.5, "ratio"))] == [5e6, 0.5, 0.5]
    assert in_our_terms(Answer(None), []) == Answer(None)


def test_a_value_too_large_in_dollars_is_unreadable_and_not_infinity():
    text = json.dumps({"value": 1e305, "op": "value", "cites": []})
    reply = MistralModel("m", PLAIN, send=lambda payload: {
        "choices": [{"finish_reason": "stop", "message": {"content": text}}],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1}}).ask("How much?", [])
    assert (reply.answer, reply.failure) == (None, "the value is not a number")


def test_the_model_answers_in_our_terms(store):
    facts, seen = store.company(320193), []
    label, fact = next(iter(facts_shown(table(facts), 320193).items()))

    def send(payload):
        seen.append(payload)
        text = json.dumps({"value": fact.value, "op": "value", "cites": [label]})
        return {"choices": [{"finish_reason": "stop", "message": {"content": text}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
    answer = MistralModel("mistral-5-nano", PLAIN, send=send).answer("How much?", facts)
    assert (store.by_id[answer.cites[0]].tag, answer.value) == (fact.tag, fact.value * 1e6)
    assert seen[0]["messages"] == PLAIN("How much?", facts)
