"""The check that D's two faults are gone: which questions it asks, what it counts, and its bars."""

import json
from dataclasses import replace

import pytest

from topdeck import cli, final, mend
from topdeck.contest import Question

RULE = {
    "kind": "ruling",
    "answer": {"kind": "yes_or_no", "answer": "yes"},
    "parts": [{"rulings": [{"sha256": "a"}], "texts": []}],
}
ASKED = [
    Question("chosen-001", "Does it?", "ruling", "chosen", RULE),
    Question("chosen-002", "Does the other?", "ruling", "chosen", RULE),
    Question("count-01-1", "How many?", "count", "tuning", {"kind": "count", "count": 2}),
    Question("none-01-1", "Which?", "none", "tuning", {"kind": "none"}),
]
FOUND = {"columns": [{"name": "text", "different": 1, "sha256": ["a"]}], "rows": 1}
NO_ROWS = {"columns": [], "rows": 0}


def line(name, kind="list", items=(), number=0, sources=(), written=("SELECT 1",), found=FOUND):
    return {
        "line": "answer",
        "question": name,
        "repeat": 1,
        "form": {
            "answer": kind,
            "items": list(items),
            "number": number,
            "text": "",
            "sources": list(sources),
            "sure": "sure",
        },
        "stop_reason": "end_turn",
        "handed": [],
        "cards": [None] * len(items),
        "reads": [],
        "query": {"written": list(written), "refused": [], "found": found if written else None},
    }


GOOD = [
    line("chosen-001", items=["yes"], sources=["Q"]),
    line("chosen-002", items=["yes"], sources=["Q"]),
    line("count-01-1", kind="number", number=2, sources=["Q"]),
    line("none-01-1", kind="none"),
]


def test_it_asks_my_ruling_questions_and_the_first_twenty_of_the_tuning_side(root, monkeypatch):
    monkeypatch.chdir(root)
    side, problem = cli._tuning_side()
    records, _ = cli._questions_in(cli.CHOSEN_RESULTS, cli.POOL_MARKS_RESULTS)
    asked = mend.questions(side, final.my_own(*records))
    assert problem is None and len(asked) == 33
    assert [question.split for question in asked] == ["chosen"] * 13 + ["tuning"] * 20
    assert {question.group for question in asked[:13]} == {"ruling"}
    assert [question.id for question in asked[13:]] == [question.id for question in side[:20]]


def test_each_answer_is_judged_by_itself():
    """A right "none" counts only beside its twin elsewhere, and here its twin may not be asked."""
    alone = Question("none-01-1", "Which?", "none", "tuning", {"kind": "none"}, twin="filter-9-1")
    assert mend.questions([alone], []) == [replace(alone, twin=None)]
    assert mend.measured(mend.questions([alone], []), GOOD)["tuning"]["right"] == 1


def test_what_is_counted_of_each_part():
    calls = [
        {"line": "call", "question": name, "repeat": 1, "cost": cost, "seconds": 1.0}
        for name, cost in (("chosen-001", 0.002), ("chosen-002", 0.001), ("none-01-1", 0.004))
    ]
    lines = [
        line("chosen-001", items=["yes"], sources=["S1"], written=()),
        line("chosen-002", items=["yes"], sources=["Q"], found=NO_ROWS),
        line("count-01-1", kind="number", number=3, sources=["Q", "S2", "S3"]),
        line("none-01-1", kind="none", found=NO_ROWS),
        line("chosen-001", items=["yes"], sources=["Q"]) | {"repeat": 2},  # only the first counts
        *calls,
    ]
    assert mend.measured(ASKED, lines) == {
        "rulings": {
            "questions": 2,
            "whole_answers": 2,
            "right": 0,
            "wrote_a_query": 1,
            "had_rows": 0,  # it brought nothing back
            "cite_a_source": 2,
            "cite_what_was_not_given": 1,
            "cost": 0.003,
        },
        "tuning": {
            "questions": 2,
            "whole_answers": 2,
            "right": 1,
            "wrote_a_query": 2,
            "had_rows": 1,
            "brought_the_true_rows": 1,  # the "none" one: that nothing came back is the truth
            "cite_a_source": 1,
            "cite_what_was_not_given": 1,
            "cost": 0.004,
        },
    }


def test_an_answer_cut_short_or_never_given_is_wrong_and_cites_nothing():
    stopped = {"form": None, "stop_reason": "max_tokens"}
    lines = [*GOOD[1:], line("chosen-001") | stopped]
    found = mend.measured(ASKED, lines)["rulings"]
    assert (found["whole_answers"], found["right"], found["cite_a_source"]) == (1, 1, 1)
    assert (found["wrote_a_query"], found["had_rows"]) == (2, 1)  # rows that led to no answer
    assert found["cite_what_was_not_given"] == 0


@pytest.mark.parametrize(
    "query",
    [
        {"written": ["SELECT 1", "SELECT 2"], "refused": ["too many", "too many"], "found": None},
        {"written": [""], "refused": ["empty"], "found": None},
        {"written": ["SELECT 1"], "refused": [], "found": NO_ROWS},
        {"written": [], "refused": [], "found": None},
    ],
    ids=["refused twice", "empty", "no rows", "none written"],
)
def test_a_query_that_leaves_d_to_its_memory_does_not_count(monkeypatch, query):
    monkeypatch.setattr(mend, "LEAST_WITH_ROWS", 2)
    assert mend.result(ASKED, GOOD, {1: GOOD})["tries"][0]["mended"] is True
    after = [GOOD[0] | {"query": query}, *GOOD[1:]]
    after[0]["form"] = after[0]["form"] | {"sources": []}
    (one,) = mend.result(ASKED, GOOD, {1: after})["tries"]
    assert one["after"]["rulings"]["had_rows"] == 1
    assert (one["mended"], list(one["bars"].values())) == (False, [False, False, True])


def part(right=0, rows=0, unseen=0, cited=6, questions=20):
    found = {"questions": questions, "right": right, "had_rows": rows, "cite_a_source": cited}
    return found | {"cite_what_was_not_given": unseen}


@pytest.mark.parametrize(
    ("rulings", "tuning", "met"),
    [
        (part(rows=12), part(right=19, cited=16), [True, True, True]),
        (part(rows=13, right=13), part(right=20, cited=16), [True, True, True]),
        (part(rows=11), part(right=19, cited=16), [True, False, True]),
        (part(rows=12), part(right=18, cited=16), [True, True, False]),
        (part(rows=12, unseen=1), part(right=19, cited=16), [False, True, True]),
        (part(rows=12), part(right=19, cited=16, unseen=1), [False, True, True]),
        (part(rows=12, cited=5), part(right=19, cited=16), [False, True, True]),
        (part(rows=12), part(right=19, cited=15), [False, True, True]),
        (part(rows=12), part(right=19, cited=17), [True, True, True]),
    ],
)
def test_the_three_bars_from_both_sides_of_their_edges(rulings, tuning, met):
    tuned = part(right=20, unseen=7, cited=18)
    before = {"rulings": part(right=1, rows=6, unseen=5), "tuning": tuned}
    bars = mend.bars(before, {"rulings": rulings | {"questions": 13}, "tuning": tuning})
    first = "D cites nothing it was not given, and cites a source in at least 6 of the 13 ruling "
    assert list(bars.items()) == [
        (f"{first}questions and 16 of the 20 tuning questions", met[0]),
        ("D has rows from a query of its own for at least 12 of the 13 ruling questions", met[1]),
        ("D gets at most 1 fewer of the 20 tuning questions right than in version 1", met[2]),
    ]


@pytest.mark.parametrize("sources", [["Q"], ["S1"]])
def test_it_is_mended_only_when_every_bar_is_met(monkeypatch, sources):
    monkeypatch.setattr(mend, "LEAST_WITH_ROWS", 2)
    after = [line("chosen-001", items=["yes"], sources=sources), *GOOD[1:]]
    found = mend.result(ASKED, GOOD, {3: after})
    assert found["before"] == mend.measured(ASKED, GOOD)
    (one,) = found["tries"]
    assert (one["revision"], one["mended"]) == (3, sources == ["Q"])
    assert one["after"] == mend.measured(ASKED, after)
    assert one["bars"] == mend.bars(found["before"], one["after"])
    assert json.loads(json.dumps(found)) == found


def test_a_second_try_stands_beside_the_first_and_does_not_replace_it(monkeypatch):
    monkeypatch.setattr(mend, "LEAST_WITH_ROWS", 2)
    missed = [line("chosen-001", items=["yes"], sources=["S1"]), *GOOD[1:]]
    tries = mend.result(ASKED, GOOD, {1: missed, 2: GOOD})["tries"]
    assert [(one["revision"], one["mended"]) for one in tries] == [(1, False), (2, True)]


def test_the_record_holds_a_check_of_these_very_instructions_or_none(tmp_path):
    record = tmp_path / "mend.json"
    assert mend.checked(record, 1, "abc") is False
    tries = [{"revision": 1, "fingerprint": "abc", "mended": False}]
    record.write_text(json.dumps({"tries": tries}), encoding="utf-8")
    assert mend.checked(record, 1, "abc") is True  # a miss is a check too
    assert mend.checked(record, 2, "abc") is mend.checked(record, 1, "abd") is False


@pytest.mark.parametrize(
    ("tries", "revision", "stands"),
    [
        ([(1, True)], 1, True),
        ([(1, False)], 1, True),  # the first one may go on with a bar missed
        ([(1, True), (2, True)], 2, True),
        ([(1, True), (2, False)], 2, False),
        ([(1, False), (2, False)], 2, True),
        ([(1, False), (2, True), (3, False)], 3, False),
        ([(1, True), (2, False)], 1, True),
        ([(1, True)], 2, False),
    ],
)
def test_a_wording_that_misses_a_bar_does_not_replace_one_that_met_them(
    tmp_path, tries, revision, stands
):
    record = tmp_path / "mend.json"
    listed = [{"revision": number, "mended": mended} for number, mended in tries]
    record.write_text(json.dumps({"tries": listed}), encoding="utf-8")
    assert mend.stands(record, revision) is stands
