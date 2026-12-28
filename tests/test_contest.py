"""The contest: which questions may be asked, in which order, and what a run is likely to cost."""

import json
from collections import Counter
from dataclasses import replace
from itertools import groupby
from pathlib import Path
from types import SimpleNamespace

import pytest

from topdeck import claude, contenders, contest, runs
from topdeck.contest import Question
from topdeck.freenumbers import HeldBackRefused

ANSWER = {
    "answer": "none",
    "items": [],
    "number": 0,
    "text": "",
    "sources": [],
    "sure": "unsure",
}


@pytest.fixture
def records(root):
    return [
        json.loads((root / "results" / name).read_text(encoding="utf-8"))
        for name in ("golden.json", "paraphrases.json", "out_of_scope.json")
    ]


@pytest.fixture
def side(records):
    return contest.tuning_side(*records)


@pytest.fixture
def prompts(root):
    return contenders.read_prompts(root / contenders.PROMPTS, root / contenders.WORDS)


# Which questions.


def test_the_tuning_side_is_every_question_that_may_be_asked_before_the_final_run(side):
    assert len(side) == len({question.id for question in side}) == 204
    assert Counter(question.kind for question in side) == {
        "lookup": 24,
        "filter": 24,
        "count": 24,
        "best_of": 24,
        "multi_step": 24,
        "none": 24,
        "out_of_scope": 20,
        "paraphrase": 40,
    }
    assert {question.split for question in side} == {"tuning"}
    assert all(
        question.text and (question.key or question.group == "out_of_scope") for question in side
    )


def test_a_question_with_no_answer_names_the_twin_that_must_be_right_too(side):
    asked = {question.id: question for question in side}
    for question in side:
        if question.group == "none":
            assert question.key == {"kind": "none"}
            assert asked[question.twin].group == "filter"
            # The interval reads the twin's template off its id.
            assert question.twin.rpartition("-")[0] == asked[question.twin].template
        else:
            assert question.twin is None


def test_a_paraphrase_keeps_its_originals_answer_and_not_its_words(side):
    asked = {question.id: question for question in side}
    again = [question for question in side if question.rewords]
    assert len({question.rewords for question in again}) == 40
    for question in again:
        original = asked[question.rewords]
        assert question == replace(
            original, id=original.id + "-again", text=question.text, rewords=original.id
        )
        assert question.text != original.text


def test_a_held_back_question_is_refused_before_anything_is_asked(side, prompts, tmp_path):
    held = replace(side[5], id="filter-02-3", split="held-back")
    with pytest.raises(HeldBackRefused) as raised:
        contest.ask([side[0], held], None, None, None, None, None)
    assert str(raised.value) == (
        "Only the tuning side may be asked before the final run, and one question here is not on "
        "it: filter-02-3."
    )


def test_a_paraphrase_from_the_other_side_is_refused_wherever_it_is_listed(records):
    golden_record, paraphrases, out_of_scope = records
    moved = [*paraphrases["tuning"][1:], paraphrases["tuning"][0] | {"split": "held-back"}]
    side = contest.tuning_side(golden_record, paraphrases | {"tuning": moved}, out_of_scope)
    with pytest.raises(HeldBackRefused, match="-again"):
        contest.ask(side, None, None, None, None, None)


def test_every_held_back_question_of_the_record_is_left_out(records, side):
    held = {entry["id"] for entry in records[0]["questions"] if entry["split"] != "tuning"}
    assert len(held) == 144
    assert not held & {question.id for question in side}
    assert not held & {question.rewords for question in side}


# The order.


def plain_question(name, group="lookup", **others):
    return Question(name, f"{name}?", group, "tuning", {"kind": "count", "count": 1}, **others)


def test_the_questions_take_turns_by_kind_whatever_order_they_came_in(side):
    kinds = [question.kind for question in side[:20]]
    a_turn = ["lookup", "filter", "count", "best_of", "multi_step", "none", "out_of_scope"]
    a_turn.append("paraphrase")
    assert kinds == a_turn * 2 + a_turn[:4]
    assert contest.in_order(side[::-1]) == side
    assert contest.SAMPLE == 20


def test_a_kind_that_runs_out_gives_its_turn_away():
    asked = [plain_question("a", "count"), *(plain_question(name) for name in "bcd")]
    assert [question.kind for question in contest.in_order(asked)] == [
        "lookup",
        "count",
        "lookup",
        "lookup",
    ]
    assert contest.in_order([]) == []


def test_within_a_kind_the_order_is_that_of_a_hash_so_no_template_comes_in_a_block():
    # Their SHA-256 begin 382e, fff0 and 1621.
    asked = [
        plain_question(name, "filter") for name in ("filter-01-1", "filter-01-2", "filter-02-1")
    ]
    assert [question.id for question in contest.in_order(asked)] == [
        "filter-02-1",
        "filter-01-1",
        "filter-01-2",
    ]


# The files.


def test_each_revision_of_each_contender_has_a_file_of_its_own(prompts, tmp_path):
    files = contest.open_files(("A", "C"), prompts, tmp_path)
    assert {letter: file.path for letter, file in files.items()} == {
        "A": tmp_path / "tuning-A-r1.jsonl",
        "C": tmp_path / "tuning-C-r1.jsonl",
    }
    assert files["C"].settings == contenders.fingerprint("C", prompts)
    final = contest.open_files(("D",), prompts, tmp_path, "final")
    assert final["D"].path == tmp_path / "final-D-r2.jsonl"
    with pytest.raises(contenders.NotLogged):
        contest.open_files(("A",), replace(prompts, role="You guess."), tmp_path)


def test_only_the_question_about_two_cards_has_their_texts_looked_for():
    two = {"kind": "card_texts", "cards": [{"id": "1", "name": "A"}, {"id": "2", "name": "B"}]}
    one = {"kind": "card_text", "card": {"id": "1", "name": "A"}}
    asked = plain_question("two")
    assert contest.texts_of(replace(asked, key=two)) == ("1", "2")
    for key in (one, two | {"kind": "cards"}, {"kind": "count", "count": 2}, None):
        assert contest.texts_of(replace(asked, key=key)) == ()


# A run.


class Free:
    """A stand-in for the model that remembers which question it was asked, in order."""

    def __init__(self, fails=()):
        self.asked, self.fails = [], fails

    def send(self, request):
        content = request["messages"][0]["content"]
        self.asked.append(content)
        if any(name in content for name in self.fails):
            raise claude.Refused("the API answered 529")
        return claude.Reply(json.dumps(ANSWER), "end_turn", 1_000, 100)


CARDS = SimpleNamespace(ids=lambda names: [None] * len(names), reads=lambda text: [])


@pytest.fixture
def files(tmp_path):
    return {letter: runs.RunFile(tmp_path / f"{letter}.jsonl", letter) for letter in "XY"}


@pytest.fixture
def two_contenders(monkeypatch):
    """Two contenders that ask the question as it stands, each in its own words."""

    def one(letter):
        def answer(question, prompts, ask, cards):
            reply = ask({"messages": [{"content": f"{letter}: {question}"}], "max_tokens": 100})
            return contenders.Answered(reply.filled(contenders.ANSWER_FORM), reply.stop_reason, [])

        return answer

    monkeypatch.setattr(contenders, "CONTENDERS", {letter: one(letter) for letter in "XY"})


def ask(questions, files, model, **others):
    others = {"wait": lambda seconds: None, "workers": 1, "purse": runs.Purse(0.0)} | others
    return contest.ask(questions, files, None, model, CARDS, **others)


def test_the_contenders_take_turns_and_no_answer_is_asked_for_twice(two_contenders, files):
    asked = [plain_question(name) for name in ("one", "two")]
    model, told = Free(), []
    assert ask(asked, files, model, told=lambda *how_far: told.append(how_far)) == {}
    assert model.asked == ["X: one?", "Y: one?", "X: two?", "Y: two?"]
    assert told[-1] == (4, 4)
    assert files["X"].answers["two", 1] == {
        "line": "answer",
        "question": "two",
        "repeat": 1,
        "form": ANSWER,
        "stop_reason": "end_turn",
        "handed": [],
        "cards": [],
        "reads": [],
        "settings": "X",
    }
    again = Free()
    asked.append(plain_question("three"))
    # Another day, from the files alone.
    later = {letter: runs.RunFile(file.path, letter) for letter, file in files.items()}
    assert ask(asked, later, again) == {}
    assert again.asked == ["X: three?", "Y: three?"]


def test_a_question_the_api_never_answered_is_named_and_asked_again_next_time(
    two_contenders, files
):
    asked = [plain_question(name) for name in ("one", "two")]
    assert ask(asked, files, Free(fails=["Y: one"])) == {"Y on one": "the API answered 529"}
    model = Free()
    assert ask(asked, files, model) == {}
    assert model.asked == ["Y: one?"]


def test_only_a_run_that_says_the_seal_is_open_may_ask_a_held_back_question(two_contenders, files):
    held = [plain_question("one"), replace(plain_question("two"), split="held_back")]
    model = Free()
    with pytest.raises(HeldBackRefused):
        ask(held, files, model)
    assert model.asked == []
    assert ask(held, files, model, opened=True) == {}
    assert model.asked == ["X: one?", "Y: one?", "X: two?", "Y: two?"]


def test_my_own_questions_are_asked_only_by_a_run_that_names_their_side(two_contenders, files):
    mine = [replace(plain_question("one"), split="chosen")]
    held = replace(plain_question("two"), split="held_back")
    model = Free()
    for asked, sides in ((mine, {}), ([*mine, held], {"sides": ("tuning", "chosen")})):
        with pytest.raises(HeldBackRefused):
            ask(asked, files, model, **sides)
    assert model.asked == []
    assert ask(mine, files, model, sides=("tuning", "chosen")) == {}
    assert model.asked == ["X: one?", "Y: one?"]


def test_the_replies_of_each_version_have_files_of_their_own():
    names = [
        contest.run_path("D", 1, Path("runs"), contest.run_name(run, version)).as_posix()
        for run, version in (("tuning", 1), ("final", 1), ("tuning", 2))
    ]
    assert names == [
        "runs/tuning-D-r1.jsonl",
        "runs/final-D-r1.jsonl",
        "runs/v2-tuning-D-r1.jsonl",
    ]


def test_the_later_times_a_question_is_asked_are_kept_apart_from_the_first(two_contenders, files):
    asked = [plain_question(name) for name in ("one", "two")]
    assert ask(asked, files, Free()) == {}
    model = Free(fails=["Y: two"])
    assert ask(asked, files, model, repeats=(2, 3)) == {
        "Y on two, time 2": "the API answered 529",
        "Y on two, time 3": "the API answered 529",
    }
    a_round = ["X: one?", "Y: one?", "X: two?", "Y: two?"]
    assert [content for content, tries in groupby(model.asked)] == a_round * 2
    assert list(files["X"].answers) == [
        *(("one", 1), ("two", 1)),
        *(("one", 2), ("two", 2)),
        *(("one", 3), ("two", 3)),
    ]
    later = Free()
    assert ask(asked, files, later, repeats=(2, 3)) == {}
    assert later.asked == ["Y: two?", "Y: two?"]


# What a run is likely to cost.


def test_the_estimate_gives_each_kind_what_its_own_answers_cost(tmp_path):
    asked = [
        plain_question("l1"),
        plain_question("l2"),
        plain_question("l3"),
        plain_question("c1", "count"),
        plain_question("c2", "count"),
        plain_question("l1-again", rewords="l1"),
    ]
    file = runs.RunFile(tmp_path / "X.jsonl", "X")

    def spend(name, *costs, answered=True):
        for cost in costs:
            file.add({"line": "call", "question": name, "repeat": 1, "request": "r", "cost": cost})
        if answered:
            file.add({"line": "answer", "question": name, "repeat": 1})

    spend("l1", 0.01)
    spend("l2", 0.02, 0.03)  # two calls, one answer
    spend("c1", 0.10)
    spend("c2", 0.50, answered=False)  # paid for, and still without an answer: left out
    assert contest.estimate(asked, file) is None  # no paraphrase has been answered yet
    spend("l1-again", 0.04)
    # 3 lookups at (0.01 + 0.05) / 2, 2 counts at 0.10 and 1 paraphrase at 0.04.
    assert contest.estimate(asked, file) == pytest.approx(0.09 + 0.20 + 0.04)
    # Two more times is twice that, and an answer given a second time joins its kind's average.
    assert contest.estimate(asked, file, (2, 3)) == pytest.approx(2 * 0.33)
    file.add({"line": "call", "question": "c1", "repeat": 2, "request": "r", "cost": 0.30})
    file.add({"line": "answer", "question": "c1", "repeat": 2})
    assert contest.estimate(asked, file, (2, 3)) == pytest.approx(2 * (0.09 + 2 * 0.20 + 0.04))
