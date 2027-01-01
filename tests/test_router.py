"""Version 2's fifth card: contender D as if it had been asked twice, the sheets and the limit of
contender E's run, and what is worked out from its answers, on made-up ones scored by hand."""

import copy
import json
from statistics import fmean

import pytest
from test_baseline import CALL, RECORD, agreed, answered, entry, in_no_order, line

from topdeck import baseline, contenders, router, runs


def names(one):
    return list(zip(one["form"]["items"], one["cards"], strict=True))


# D asked twice.


def test_two_lists_are_joined_into_one_that_names_each_card_once():
    first, second = line("meaning-01", ["a", "b", None]), line("meaning-01", ["c", None, "b", None])
    first["form"] |= {"items": ["A", "Bee", "Nobody"], "sources": ["Q"], "sure": "unsure"}
    second["form"]["items"] = ["C", "NOBODY", "B", "No one"]
    kept = copy.deepcopy((first, second))
    one = router.joined(first, second)
    # The name that no card bears counts once, however it is written, as a card does.
    assert names(one) == [("A", "a"), ("Bee", "b"), ("Nobody", None), ("C", "c"), ("No one", None)]
    assert (one["form"]["answer"], one["form"]["text"], one["form"]["sources"]) == ("list", "", [])
    assert one["form"]["sure"] == "unsure"
    assert (first, second) == kept


def test_a_card_named_in_a_text_is_joined_to_a_list():
    said = line("meaning-01", ["a"], kind="text")
    said["form"] |= {"text": "A", "items": []}
    listed = line("meaning-01", ["b"])
    for one in (router.joined(said, listed), router.joined(listed, said)):
        assert sorted(names(one)) == [("A", "a"), ("Card b", "b")]
        assert (one["form"]["answer"], one["form"]["text"]) == ("list", "")


NO_LIST = {
    "cut short": {"form": None, "stop_reason": "max_tokens"},
    "out of scope": line("meaning-01", [], kind="out_of_scope"),
    "none": line("meaning-01", [], kind="none"),
    "an empty list": line("meaning-01", []),
    "a name no card bears": line("meaning-01", [None]),
}


@pytest.mark.parametrize("empty", NO_LIST.values(), ids=NO_LIST)
def test_an_answer_that_names_no_card_adds_nothing(empty):
    empty = line("meaning-01", []) | empty
    listed = line("meaning-01", ["a", None])
    assert router.joined(empty, listed) is listed
    assert router.joined(listed, empty) is listed
    other = line("meaning-01", [], kind="out_of_scope")
    assert router.joined(empty, other) is empty and router.joined(other, empty) is other


def test_each_of_the_three_answers_comes_first_once_and_second_once():
    assert router.PAIRS == ((1, 2), (2, 3), (3, 1))
    file = answered("D", ["ab", "a", "cn"], ["a", "", "f"], ("no", "yes", "no"))
    kept = copy.deepcopy(file.lines)
    lines = router.twice(baseline.questions(RECORD), file.lines)
    assert file.lines == kept
    found = {(one["question"], one["repeat"]): one for one in baseline.answers(lines)}
    assert len(found) == len(baseline.answers(lines)) == 9
    assert [found["meaning-01", repeat]["cards"] for repeat in (1, 2, 3)] == [
        ["a", "b"],
        ["a", "c", "n"],
        ["c", "n", "a", "b"],
    ]
    assert [found["mixed-01", repeat]["cards"] for repeat in (1, 2, 3)] == [
        ["a"],
        ["f"],
        ["f", "a"],
    ]
    # A ruling's answer is no list of cards, so the first of the two stands, with its source.
    said = [found["ruling-01", repeat]["form"] for repeat in (1, 2, 3)]
    assert [(form["items"], form["sources"]) for form in said] == [
        (["no"], ["S1"]),
        (["yes"], ["S1"]),
        (["no"], ["S1"]),
    ]
    # That holds where the two name cards as well.
    about = [line("ruling-01", cards, repeat=repeat) for repeat, cards in ((1, "a"), (2, "b"))]
    about.append(line("ruling-01", "c", repeat=3))
    lists = router.twice([baseline.questions(RECORD)[-1]], about)
    assert [one["cards"] for one in lists] == [["a"], ["b"], ["c"]]
    # Both answers are paid for, whether or not the second one is used.
    for number, pair in enumerate(router.PAIRS, start=1):
        paid = [one["cost"] for one in lines if one["line"] == "call" and one["repeat"] == number]
        each = [one["cost"] for one in kept if one["line"] == "call" and one["repeat"] in pair]
        assert sorted(paid) == sorted(each) and len(paid) == 6


# The marks.


def test_the_sheets_hold_what_only_e_named_and_as_much_that_was_marked_before():
    marks = {
        "questions": [
            entry(yes="abc", no="n"),
            entry(yes="a", without="f", question="mixed-01"),
        ]
    }
    lines = [
        line("meaning-01", "as"),
        line("meaning-01", "st", repeat=2),
        line("mixed-01", "a"),
        line("ruling-01", "z"),
    ]
    found = router.to_mark(RECORD, marks, lines)
    # Nothing new was named for the second question, and a ruling is scored by code.
    assert list(found) == ["meaning-01"]
    [cards] = found.values()
    assert {"s", "t"} < set(cards) < set("abcnst") and len(cards) == 4
    # In the order of a sheet, which shows nothing of which is new.
    assert cards == in_no_order(cards, lambda card: f"meaning-01|{card}") != sorted(cards)
    lines.append(line("mixed-01", "bcd", repeat=3))
    # Where fewer were marked before than are new, all of them stand beside the new ones.
    assert set(router.to_mark(RECORD, marks, lines)["mixed-01"]) == set("abcdf")
    assert router.to_mark(RECORD, marks, lines[2:4]) == {}


# The limit.


def test_the_card_has_a_limit_of_its_own_that_leaves_out_ds_check(tmp_path):
    def write(name, *paid):
        words = (json.dumps(CALL | {"question": about, "cost": cost}) for about, cost in paid)
        (tmp_path / name).write_text("".join(f"{one}\n" for one in words), encoding="utf-8")

    def limited(cap):
        most, own = router.limited(tmp_path, {"old-1", "old-2"}, cap)
        return round(most, 6), round(own, 6)

    assert router.LIMIT == 2.5
    assert limited(10.0) == (2.5, 0.0)
    write("tuning-D-r2.jsonl", ("new", 1.0))
    write("v2-baseline-D-r2.jsonl", ("new", 0.5))
    write("v2-tuning-D-r2.jsonl", ("old-1", 0.2), ("old-2", 0.1))
    # What earlier cards spent is not this one's, and neither is what D's check has paid for.
    assert limited(10.0) == (4.3, 0.0)
    write("v2-router-E-r3.jsonl", ("old-1", 0.3), ("new", 0.1))
    write("v2-tuning-D-r2.jsonl", ("old-1", 0.2), ("old-2", 0.1), ("new", 0.05))
    write("v2-tuning-E-r3.jsonl", ("old-1", 0.02), ("new", 0.01))
    # What it has spent itself doesn't move its limit, and the cap still holds.
    assert limited(10.0) == (4.3, 0.48)
    assert limited(3.0) == (3.0, 0.48)
    assert runs.spent_so_far(tmp_path) == pytest.approx(2.28)


# What E planned.


def step(route, written=1, refused=0, found=True):
    """A step of a plan, as it is kept."""
    one = {"route": route, "looks_for": "haste", "label": "Q1"}
    if route == "query":
        rows = {"rows": 1, "cards": ["a"], "columns": []} if found else None
        one["query"] = {
            "written": ["SELECT"] * written,
            "refused": ["why"] * refused,
            "found": rows,
        }
    return one


def planned(question, *steps, repeat=1, refused=(), cards="a"):
    one = line(question, cards, repeat=repeat)
    del one["query"]
    return one | {"plan": {"steps": list(steps), "refused": list(refused)}}


def test_the_plans_are_counted_for_each_kind_of_question():
    lines = [
        planned("meaning-01", step("query"), step("search"), step("query", 2, 1)),
        planned("meaning-01", step("query", 2, 2, found=False), step("filters"), repeat=2),
        planned("meaning-01", step("query"), step("filters"), repeat=3, refused=["why"]),
        planned("ruling-01", step("query", 0, 0, found=False)),
        planned("ruling-01", refused=["why", "why"], repeat=2),
        CALL,
    ]
    found = router.plans(baseline.questions(RECORD), lines)
    none = {"ran first time": 0, "ran on the second try": 0, "never ran": 0, "none written": 0}
    assert found == {
        "meaning": {
            "plans": 3,
            "sent_back": 1,
            "routes": {"query": 4, "search": 1, "filters": 2},
            "in_order": {"query, filters": 2, "query, search, query": 1},
            "queries": {
                "ran first time": 2,
                "ran on the second try": 1,
                "never ran": 1,
                "none written": 0,
            },
        },
        "mixed": {
            "plans": 0,
            "sent_back": 0,
            "routes": {"query": 0, "search": 0, "filters": 0},
            "in_order": {},
            "queries": none,
        },
        "ruling": {
            "plans": 2,
            "sent_back": 1,
            "routes": {"query": 1, "search": 0, "filters": 0},
            "in_order": {"": 1, "query": 1},
            "queries": none | {"none written": 1},
        },
    }
    assert list(found["meaning"]["in_order"]) == ["query, filters", "query, search, query"]
    assert list(found["ruling"]["in_order"]) == ["", "query"]
    assert list(found["meaning"]["routes"]) == list(contenders.ROUTES)


# The scores.


def test_the_average_is_given_with_each_question_left_out():
    scores = {"one": 1.0, "two": 0.5, "three": 0.0}
    assert router.without_each(scores) == {"one": 0.25, "two": 0.5, "three": 0.75}


@pytest.mark.parametrize(
    ("right", "f1", "holds"),
    [
        (17.0, 0.76, [True, True]),
        (16.99, 0.76, [False, True]),
        (17.0, 0.7599, [True, False]),
        (20.0, 0.1, [True, False]),
        (0.0, 1.0, [False, True]),
    ],
)
def test_the_two_bars_were_set_before_the_run(right, f1, holds):
    assert router.bars(right, f1, 20) == dict(
        zip(
            [
                "E has at least 17 of the 20 rulings right on average",
                "its F1 on Meaning and Mixed is at least 0.76",
            ],
            holds,
            strict=True,
        )
    )


@pytest.fixture
def run():
    """E and D on three made-up questions, and the marks. The cards that count are a, b and c for
    the first and a for the second."""
    e = answered("E", ["abc", "abc", "ab"], ["a", "af", "a"])
    for one in baseline.answers(e.lines):
        del one["query"]
        one["plan"] = {"steps": [step("query")], "refused": []}
    files = {"E": e, "D": answered("D", ["ab", "a", "an"], ["a", "", "a"], ("no", "yes", "no"))}
    both = {"questions": {"meaning-01": agreed("abd", "cn"), "mixed-01": agreed("ae", "f")}}
    marks = {
        "questions": [
            entry(yes="abc", no="n"),
            entry(yes="a", without="f", question="mixed-01"),
        ],
        "queries": [],
        "marked_twice": {"cards": 4, "cards_the_same": 3, "queries": 9, "queries_the_same": 9},
    }
    return files, both, marks


def test_e_is_scored_beside_d_once_and_d_twice_against_the_same_cards(run, monkeypatch):
    monkeypatch.setattr(router, "LEAST_RULINGS", 1)
    files, both, marks = run
    found = router.result(RECORD, files, both, marks)
    assert list(found["contenders"]) == ["E", "D", "D twice"]
    # With 3 cards that count, a list of r right cards among n names has an F1 of 2r / (n + 3).
    meaning = {
        "E": [1, 1, 4 / 5],
        "D": [4 / 5, 1 / 2, 2 / 5],
        "D twice": [4 / 5, 2 / 5, 4 / 6],
    }
    mixed = {"E": [1, 2 / 3, 1], "D": [1, 0, 1], "D twice": [1, 1, 1]}
    for name, column in found["contenders"].items():
        assert column["meaning"]["f1_by_round"] == [round(f, 4) for f in meaning[name]]
        assert column["mixed"]["f1_by_round"] == [round(f, 4) for f in mixed[name]]
        assert found["f1_by_question"]["meaning-01"][name] == round(fmean(meaning[name]), 4)
        # With two questions, what is left without the one is the other.
        assert found["f1_without_each"]["mixed-01"][name] == round(fmean(meaning[name]), 4)
        assert found["f1_without_each"]["meaning-01"][name] == round(fmean(mixed[name]), 4)
    right = {name: one["ruling"]["right_by_round"] for name, one in found["contenders"].items()}
    assert right == {"E": [1, 1, 1], "D": [1, 0, 1], "D twice": [1, 0, 1]}
    # Of the three cards both helpers let count, D named two in its first and its third round.
    came = {name: one["agreed_by_round"] for name, one in found["contenders"].items()}
    assert came == {"E": [3, 3, 3], "D": [3, 1, 2], "D twice": [3, 2, 3]}
    once, again = (found["contenders"][name]["cost_per_answer"] for name in ("D", "D twice"))
    assert again == pytest.approx(2 * once, abs=2e-6)
    assert found["rounds"] == 3
    assert found["questions"] == {"meaning": 1, "mixed": 1, "ruling": 1}
    assert found["agreed_cards"] == 5
    assert found["marks"] == {
        "cards": 6,
        "count": 4,
        "marked_twice": {"cards": 4, "cards_the_same": 3},
    }
    assert found["cut_off"] == {"E": 0, "D": 0}
    assert found["plans"]["ruling"]["routes"] == {"query": 3, "search": 0, "filters": 0}
    assert list(found["bars"].values()) == [True, True] and found["ready_as_it_stands"] is True
    assert set(found["answers"]) == {"E", "D", "D twice"}
    assert [len(rows) for rows in found["answers"]["E"]] == [3, 3, 3]


def test_answers_that_ran_out_of_room_are_counted_apart_for_e_and_d(run):
    files, both, marks = run
    answers = {
        name: [one for one in file.lines if one["line"] == "answer"] for name, file in files.items()
    }
    for name, count in {"E": 2, "D": 1}.items():
        for one in answers[name][:count]:
            one |= {"form": None, "cards": [], "stop_reason": "max_tokens"}
    # No whole answer either, but not for want of room.
    answers["D"][-1] |= {"form": None, "cards": [], "stop_reason": "refusal"}
    assert router.result(RECORD, files, both, marks)["cut_off"] == {"E": 2, "D": 1}


@pytest.mark.parametrize(("bar", "least"), [("LEAST_RULINGS", 1.1), ("LEAST_F1", 0.92)])
def test_e_is_ready_only_when_both_bars_hold(run, monkeypatch, bar, least):
    """Its average here is 41 / 45, or 0.9111, and it has the one ruling right every time."""
    monkeypatch.setattr(router, "LEAST_RULINGS", 1)
    monkeypatch.setattr(router, "LEAST_F1", 0.91)
    assert router.result(RECORD, *run)["ready_as_it_stands"] is True
    monkeypatch.setattr(router, bar, least)
    assert router.result(RECORD, *run)["ready_as_it_stands"] is False
