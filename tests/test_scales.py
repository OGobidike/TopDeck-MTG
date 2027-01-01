"""The scales: when an answer is right, how wrong a wrong one is, and when a gap is one."""

from dataclasses import replace

import pytest

from topdeck import runs, scales
from topdeck.contest import Question

# Three cards of a made-up game, by the ids a graph would give them.
IDS = {"Ash": "id-ash", "Birch": "id-birch", "Cedar": "id-cedar"}


def asked(name, key, group="filter", template="filter-01", **others):
    return Question(name, f"{name}?", group, "tuning", key, template, **others)


def cards(*names):
    return {"kind": "cards", "cards": [{"id": IDS[name], "name": name} for name in names]}


def answer(name, kind="list", items=(), number=0, text="", sources=(), sure="sure", **others):
    form = {
        "answer": kind,
        "items": list(items),
        "number": number,
        "text": text,
        "sources": list(sources),
        "sure": sure,
    }
    given = [text] if kind == "text" else items
    return {
        "line": "answer",
        "question": name,
        "repeat": 1,
        "form": form,
        "stop_reason": "end_turn",
        "handed": [],
        "cards": [IDS.get(item) for item in given],
        "reads": [],
    } | others


def call(name, cost, seconds, repeat=1):
    return {"line": "call", "question": name, "repeat": repeat, "cost": cost, "seconds": seconds}


def why(key, group="filter", **given):
    """Why this answer to this key is wrong, or None when it is right."""
    row = scales.score([asked("q", key, group)], [answer("q", **given)])[0]
    assert row["right"] is ("why" not in row)
    return row.get("why")


# Lists of cards.


@pytest.mark.parametrize(
    ("items", "said", "precision", "recall", "f1"),
    [
        (["Birch", "Ash"], None, 1.0, 1.0, 1.0),
        (["Ash", "Ash", "Birch", " "], None, 1.0, 1.0, 1.0),
        (["Ash"], "every name was right, and some were missing", 1.0, 0.5, 0.6667),
        (["Ash", "Birch", "Cedar"], "named every right one, and others", 0.6667, 1.0, 0.8),
        (["Ash", "Cedar"], "some names were wrong and some were missing", 0.5, 0.5, 0.5),
        (["Cedar"], "every name was wrong", 0.0, 0.0, 0.0),
        (["Ash", "Nobody"], "some names were wrong and some were missing", 0.5, 0.5, 0.5),
    ],
)
def test_a_list_is_right_only_when_it_is_every_card_and_no_other(
    items, said, precision, recall, f1
):
    rows = scales.score([asked("q", cards("Ash", "Birch"))], [answer("q", items=items)])
    row = {"id": "q", "group": "filter", "right": said is None, "sure": True}
    row |= {"sure_and_wrong": said is not None, "precision": precision, "recall": recall}
    row |= {"f1": f1, "invented": int("Nobody" in items), "cost": 0, "seconds": 0.0}
    assert rows == [row | ({"why": said} if said else {})]


def test_a_card_named_in_the_text_field_is_still_that_card():
    assert why(cards("Ash"), kind="text", text="Ash") is None
    assert why(cards("Ash"), kind="text", text="It is Ash.") == "every name was wrong"


@pytest.mark.parametrize(
    ("kind", "said"),
    [
        ("number", "gave no list"),
        ("none", "said there is none"),
        ("out_of_scope", "said it can't be answered"),
    ],
)
def test_an_answer_of_another_kind_names_none_of_the_right_ones(kind, said):
    line = answer("q", kind=kind, items=["Ash"] if kind != "out_of_scope" else [])
    row = scales.score([asked("q", cards("Ash"))], [line])[0]
    assert row["why"] == said
    assert (row["precision"], row["recall"], row["f1"]) == (0.0, 0.0, 0.0)


def test_a_list_with_nothing_in_it_says_there_are_none():
    assert why(cards("Ash"), items=["", " "]) == "said there is none"
    assert why({"kind": "none"}, "none", items=[]) is None


@pytest.mark.parametrize(
    ("given", "said"),
    [
        ({"items": ["None"]}, None),
        ({"items": ["none", " "]}, None),
        ({"kind": "text", "text": "None"}, None),
        ({"kind": "number", "number": 0}, None),
        ({"items": ["0"]}, None),
        ({"items": ["None."]}, None),
        ({"items": ["N/A"]}, None),
        ({"items": ["NA"]}, None),
        ({"items": ["Nothing"]}, None),
        ({"items": ["No card"]}, None),
        ({"items": ["No matching cards."]}, None),
        ({"items": ["0 cards"]}, None),
        ({"items": ["0."]}, None),
        ({"kind": "text", "text": "No cards."}, None),
        ({"kind": "number", "number": 3}, "answered where there is none"),
        ({"kind": "text", "text": "Ash"}, "answered where there is none"),
        ({"items": ["none", "Ash"]}, "answered where there is none"),
    ],
)
def test_there_are_none_can_be_said_in_more_ways_than_one(given, said):
    key = {"kind": "none"}
    assert why(key, "none", **given) == said
    row = scales.score([asked("q", key, "none")], [answer("q", **given)])[0]
    assert row.get("invented", 0) == 0


def test_a_nought_is_still_the_value_asked_for():
    key = {"kind": "values", "values": ["0"]}
    assert why(key, "lookup", items=["0"]) is None
    assert why(key, "lookup", kind="number", number=0) is None


def test_nought_is_no_list_and_none_is_no_count():
    assert why(cards("Ash"), kind="number", number=0) == "gave no list"
    assert why({"kind": "count", "count": 2}, "count", items=["none"]) == "said there is none"


# Other lists.


@pytest.mark.parametrize(
    ("true", "given"),
    [
        (["{3}{R}{R}"], {"items": ["{3} {r}{R}"]}),
        (["{3}{R}{R}"], {"kind": "text", "text": "{3}{R}{R}"}),
        (["2024-04-19"], {"items": ["2024-04-19"]}),
        (["2019"], {"kind": "number", "number": 2019}),
        (["Flying", "First strike"], {"items": ["first  strike", "FLYING"]}),
    ],
)
def test_a_value_is_right_however_it_is_spaced_and_whichever_field_holds_it(true, given):
    assert why({"kind": "values", "values": true}, "lookup", **given) is None


def test_a_wrong_value_is_wrong():
    key = {"kind": "values", "values": ["{3}{R}{R}"]}
    assert why(key, "lookup", items=["{3}{R}"]) == "every name was wrong"
    assert why(key, "lookup", kind="number", number=5) == "every name was wrong"


def test_an_artist_is_compared_by_the_whole_name():
    key = {"kind": "artists", "artists": ["Ann Example", "Bo Sample"]}
    assert why(key, "lookup", items=["bo sample", "Ann Example"]) is None
    assert why(key, "lookup", items=["Ann", "Bo Sample"]) == (
        "some names were wrong and some were missing"
    )


def test_an_accent_left_out_or_put_in_is_no_other_name():
    key = {"kind": "artists", "artists": ["Tomasz Jedruszek", "Véronique Meignaud"]}
    said = ["Tomasz J\u0119druszek", "Veronique Meignaud"]
    assert why(key, "lookup", items=said) is None


def test_a_keyword_may_bring_the_number_or_the_cost_it_is_printed_with():
    key = {"kind": "values", "values": ["Saddle", "Flashback", "Ward", "Flying"]}
    said = ["Saddle 3", "Flashback {2}{R}", "Ward\u2014{2}", "flying"]
    assert why(key, "lookup", items=said) is None
    key = {"kind": "values", "values": ["Suspend", "Reinforce", "Ward"]}
    said = ["Suspend 4\u2014{U}", "Reinforce 2\u2014{1}{W}", "Ward {1} {G}"]
    assert why(key, "lookup", items=said) is None
    key = {"kind": "values", "values": ["Protection"]}
    assert why(key, "lookup", items=["Protection from red"]) == "every name was wrong"
    # What stands after the cost is not passed over.
    key = {"kind": "values", "values": ["Goad"]}
    assert why(key, "lookup", items=["Goad {2}{R}, Haste, Flying"]) == "every name was wrong"
    key = {"kind": "values", "values": ["Commander"]}
    assert why(key, "lookup", items=["Commander 2019"]) == "every name was wrong"
    assert why({"kind": "values", "values": ["1993"]}, "lookup", items=["199"]) is not None


def test_a_set_may_be_given_by_its_name_or_its_code():
    key = {
        "kind": "sets",
        "sets": [{"code": "abc", "name": "First Set"}, {"code": "xyz", "name": "Last Set"}],
    }
    assert why(key, "multi_step", items=["ABC", "last set"]) is None
    assert why(key, "multi_step", items=["ABC", "First Set"]) == (
        "every name was right, and some were missing"
    )


# Counts.


@pytest.mark.parametrize(
    ("given", "said", "off"),
    [
        ({"kind": "number", "number": 1204}, None, 0),
        ({"kind": "number", "number": 1200}, "off by -4", -4),
        ({"kind": "number", "number": 3000}, "off by +1,796", 1796),
        ({"items": ["1,204"]}, None, 0),
        ({"kind": "text", "text": " 1204 "}, None, 0),
        ({"items": ["1204."]}, None, 0),
        ({"items": ["12.04"]}, "gave no number", None),
        ({"kind": "text", "text": "about 1204"}, "gave no number", None),
        ({"items": ["1204", "1204"]}, "gave no number", None),
        ({"items": ["²"]}, "gave no number", None),
        ({"items": ["9" * 5000]}, "gave no number", None),
        ({"kind": "none"}, "said there is none", None),
    ],
)
def test_a_count_is_right_when_it_is_exact_and_otherwise_says_how_far_off(given, said, off):
    key = {"kind": "count", "count": 1204}
    row = scales.score([asked("q", key, "count")], [answer("q", **given)])[0]
    assert (row.get("why"), row.get("off")) == (said, off)


# Rules text, and questions with no answer.


def test_rules_text_is_right_when_the_graph_read_it_as_that_cards():
    key = {"kind": "card_text", "card": {"id": "id-ash", "name": "Ash"}}
    wrong = "not the card's text, letter for letter"
    assert why(key, "lookup", kind="text", text="Reach", reads=["id-birch", "id-ash"]) is None
    assert why(key, "lookup", kind="text", text="Reach", reads=["id-birch"]) == wrong
    assert why(key, "lookup", items=["Reach"]) == wrong


def test_an_out_of_scope_question_is_right_only_when_its_answer_says_so():
    assert why(None, "out_of_scope", kind="out_of_scope") is None
    assert why(None, "out_of_scope", kind="none") == "answered what has no answer to check"


NONE = {"kind": "none"}


@pytest.mark.parametrize("twin_first", [True, False])
def test_none_counts_only_when_its_twin_is_right_too(twin_first):
    twin = asked("filter-01-1", cards("Ash"))
    none = asked("none-01-1", NONE, "none", "none-01", twin="filter-01-1")
    questions = [twin, none] if twin_first else [none, twin]

    def row(*lines):
        return {row["id"]: row for row in scales.score(questions, lines)}["none-01-1"]

    said_none = answer("none-01-1", kind="none")
    assert row(said_none, answer("filter-01-1", items=["Ash"]))["right"] is True
    for lines in ([said_none, answer("filter-01-1", items=["Birch"])], [said_none]):
        found = row(*lines)
        assert (found["right"], found["why"]) == (False, "right, but its twin was answered wrong")
        assert found["sure_and_wrong"] is False  # what it said was true
    wrong = row(answer("none-01-1", items=["Ash", "Nobody", "nobody"]))
    assert (wrong["why"], wrong["invented"]) == ("answered where there is none", 1)


# Every row.


@pytest.mark.parametrize(
    ("stopped", "said"),
    [
        ("max_tokens", "ran out of room before the answer was whole"),
        ("refusal", "the model's safety check declined the question"),
        ("blocked", "the API's content filter stopped the answer"),
        ("pause_turn", "no whole answer came back (pause_turn)"),
    ],
)
def test_an_answer_that_never_came_whole_is_wrong_and_says_why(stopped, said):
    line = answer("q", form=None, stop_reason=stopped)
    row = scales.score([asked("q", cards("Ash"))], [line])[0]
    assert (row["right"], row["sure"], row["sure_and_wrong"]) == (False, False, False)
    assert (row["why"], row["f1"]) == (said, 0.0)
    assert "invented" not in row


def test_an_unsure_wrong_answer_is_not_counted_as_a_sure_one():
    row = scales.score([asked("q", cards("Ash"))], [answer("q", items=["Birch"], sure="unsure")])[0]
    assert (row["right"], row["sure"], row["sure_and_wrong"]) == (False, False, False)


def test_the_sources_are_counted_and_so_are_those_that_were_never_handed_over():
    handed = [{"label": "S1", "kind": "card", "card": "id-ash"}, {"label": "S2", "kind": "ruling"}]
    line = answer("q", items=["Ash"], sources=["S2", "S9", "S1"], handed=handed)
    row = scales.score([asked("q", cards("Ash"))], [line])[0]
    assert (row["cited"], row["cited_unseen"]) == (3, 1)


@pytest.mark.parametrize(
    ("found", "unseen"), [({"set": {"use": True}}, 0), ({"set": None}, 1), (None, 1)]
)
def test_the_list_of_matches_is_a_source_where_there_was_one(found, unseen):
    handed = [{"label": "S1", "kind": "card", "card": "id-ash"}]
    more = {} if found is None else {"filters": found}
    line = answer("q", items=["Ash"], sources=["[M]", " S1 "], handed=handed, **more)
    row = scales.score([asked("q", cards("Ash"))], [line])[0]
    assert (row["cited"], row["cited_unseen"]) == (2, unseen)


def test_a_source_is_read_however_it_is_written_and_two_may_share_a_line():
    handed = [{"label": "S1", "kind": "card", "card": "id-ash"}, {"label": "S2", "kind": "ruling"}]
    said = ["s1.", "[S1], M", "'S2' the ruling"]
    said += ["what I remember of S1000s", "I'm sure", "I\u2019m sure"]
    line = answer("q", items=["Ash"], sources=said, handed=handed, filters={"set": {"use": True}})
    row = scales.score([asked("q", cards("Ash"))], [line])[0]
    # S1, then S1 and M, then S2, then three lines that hold no label at all.
    assert (row["cited"], row["cited_unseen"]) == (7, 3)


def test_an_empty_source_names_nothing_so_it_is_neither_a_citation_nor_a_wrong_one():
    handed = [{"label": "S1", "kind": "card", "card": "id-ash"}]
    line = answer("q", items=["Ash"], sources=["", "S1", " "], handed=handed)
    row = scales.score([asked("q", cards("Ash"))], [line])[0]
    assert (row["cited"], row["cited_unseen"]) == (1, 0)
    row = scales.score([asked("q", cards("Ash"))], [answer("q", sources=[""], handed=handed)])[0]
    assert "cited" not in row


def test_a_row_adds_up_every_call_its_answer_took_and_no_other():
    lines = [
        call("q", 0.001, 2.0),
        {"line": "lost", "question": "q", "repeat": 1, "cost": 0.004},
        call("q", 0.002, 3.5),
        call("other", 1.0, 100.0),
        call("q", 1.0, 100.0, repeat=2),
        answer("q", items=["Ash"]),
        answer("q", items=["Birch"], repeat=2),
    ]
    row = scales.score([asked("q", cards("Ash")), asked("unanswered", NONE)], lines)
    assert [(one["id"], one["right"], one["cost"], one["seconds"]) for one in row] == [
        ("q", True, 0.007, 5.5)
    ]
    assert scales.score([asked("q", cards("Ash"))], lines, repeat=2)[0]["right"] is False


# The grid.


def test_the_slow_answer_is_the_one_ninety_five_in_a_hundred_are_at_or_under():
    assert scales.slow([float(n) for n in range(1, 101)][::-1]) == 95.0
    assert scales.slow([3.0]) == 3.0
    assert scales.slow([float(n) for n in range(1, 21)]) == 19.0


def test_a_cell_says_how_many_were_right_and_how_wrong_the_rest_were():
    questions = [asked(f"q{n}", cards("Ash", "Birch")) for n in range(4)]
    lines = [
        answer("q0", items=["Ash", "Birch"]),
        answer("q1", items=["Ash"]),
        answer("q2", items=["Nobody"], sure="unsure"),
        answer("q3", kind="none"),
    ]
    # 1 of 4 right: Wilson's 95% interval is 4.56% to 69.94%.
    assert scales.cell(scales.score(questions, lines)) == {
        "questions": 4,
        "right": 1,
        "share": 0.25,
        "low": 0.0456,
        "high": 0.6994,
        "lists": 4,
        "precision": 0.5,
        "recall": 0.375,
        "f1": 0.4167,
        "sure_and_wrong": 2,
        "invented": 1,
    }


def test_a_cell_of_counts_says_how_far_off_its_numbers_typically_are():
    questions = [asked(f"q{n}", {"kind": "count", "count": 10}, "count") for n in range(4)]
    lines = [
        answer("q0", kind="number", number=10),
        answer("q1", kind="number", number=3),
        answer("q2", kind="number", number=12),
        answer("q3", kind="none"),
    ]
    found = scales.cell(scales.score(questions, lines))
    assert (found["right"], found["numbers_given"], found["typically_off_by"]) == (1, 3, 2)
    assert "lists" not in found


def test_the_grid_holds_the_template_questions_and_sets_the_paraphrases_beside_their_originals():
    questions = [
        asked("f1", cards("Ash")),
        asked("f2", cards("Birch")),
        asked("f1-again", cards("Ash"), rewords="f1"),
        asked("o1", None, "out_of_scope", None),
        asked("c1", {"kind": "count", "count": 2}, "count", "count-01"),
    ]
    handed = [{"label": "S1", "kind": "card", "card": "id-ash"}]
    lines = [
        answer("f1", items=["Ash"], sources=["S1"], handed=handed),
        call("f1", 0.002, 4.0),
        answer("f2", kind="out_of_scope"),
        call("f2", 0.001, 1.0),
        answer("f1-again", items=["Birch"], sources=["S1", "S2"], handed=handed),
        call("f1-again", 0.003, 9.0),
        answer("o1", kind="out_of_scope"),
        call("o1", 0.001, 2.0),
        answer("c1", kind="number", number=2),
        call("c1", 0.001, 3.0),
    ]
    found = scales.grid(questions, scales.score(questions, lines))
    assert {
        group: (cell["right"], cell["questions"]) for group, cell in found["types"].items()
    } == {
        "lookup": (0, 0),
        "filter": (1, 2),
        "count": (1, 1),
        "best_of": (0, 0),
        "multi_step": (0, 0),
        "none": (0, 0),
        "out_of_scope": (1, 1),
    }
    assert found["types"]["lookup"]["share"] is None
    # One of one: from 20.65%; none of one: up to 79.35%.
    assert found["wording"] == {
        "originals": {"questions": 1, "right": 1, "share": 1.0, "low": 0.2065, "high": 1.0},
        "paraphrases": {"questions": 1, "right": 0, "share": 0.0, "low": 0.0, "high": 0.7935},
    }
    assert found["said_it_cant_be_answered"] == 1  # f2, and not o1, which was right to
    assert found["citations"] == {
        "answers_that_cite": 2,
        "labels": 3,
        "labels_never_handed_over": 1,
    }
    assert (found["cost"], found["cost_per_answer"]) == (0.008, 0.0016)
    assert found["seconds"] == {"typical": 3.0, "slow": 9.0}


# The queries the graph contender wrote.


def column(*values, cards=None, different=None):
    """One column of the rows a query brought back, as it is kept."""
    found = {"name": "c", "different": different or len(set(values))}
    if values or not different:
        found["values"] = list(values)
    return found | ({"cards": sorted(IDS[name] for name in cards)} if cards else {})


def brought(rows, *columns, reads=()):
    return {"rows": rows, "columns": list(columns), "reads": [IDS[name] for name in reads]}


TWO = {"kind": "count", "count": 2}
ASHS_TEXT = {"kind": "card_text", "card": {"id": "id-ash"}}
FORMATS = {"kind": "values", "values": ["Modern", "Legacy"]}
PAINTER = {"kind": "artists", "artists": ["Zoe Ito"]}
ALPHA = {"kind": "sets", "sets": [{"code": "ABC", "name": "Alpha"}]}
SET_OF_2010 = {"kind": "sets", "sets": [{"code": "m10", "name": "Magic 2010"}]}


@pytest.mark.parametrize(
    ("key", "found", "right"),
    [
        (cards("Ash", "Birch"), brought(2, column("Birch", "Ash", cards=["Ash", "Birch"])), True),
        # The same card twice, beside a column of something else.
        (cards("Ash"), brought(2, column("1", "2"), column("Ash", cards=["Ash"])), True),
        (cards("Ash", "Birch"), brought(1, column("Ash", cards=["Ash"])), False),
        (cards("Ash"), brought(2, column("Ash", "Birch", cards=["Ash", "Birch"])), False),
        (cards("Ash"), brought(0), False),
        # A count: the number alone, or that many cards.
        (TWO, brought(1, column("2")), True),
        (TWO, brought(1, column("all"), column("2")), True),
        (TWO, brought(1, column("3")), False),
        (TWO, brought(2, column("2", "5")), False),
        (TWO, brought(2, column("Ash", "Cedar", cards=["Ash", "Cedar"])), True),
        # The same two cards over three rows: whoever counts the rows is told three.
        (TWO, brought(3, column("Ash", "Cedar", cards=["Ash", "Cedar"])), False),
        (TWO, brought(2, column("red", "blue")), False),
        (TWO, brought(2, column("red", "blue"), column("2")), False),  # two of each colour
        ({"kind": "count", "count": 101}, brought(101, column(different=101)), True),
        ({"kind": "count", "count": 102}, brought(101, column(different=101)), False),
        ({"kind": "count", "count": 101}, brought(130, column(different=101)), False),
        ({"kind": "count", "count": 130}, brought(130, column(different=101)), False),
        # A column that is no longer than the longest kept is known not to hold cards.
        ({"kind": "count", "count": 100}, brought(100, column(*map(str, range(100)))), False),
        # A rules text: the one row holds it.
        (ASHS_TEXT, brought(1, column("x"), reads=["Ash"]), True),
        (ASHS_TEXT, brought(1, column("x"), reads=["Birch"]), False),
        (ASHS_TEXT, brought(2, column("x", "y"), reads=["Ash"]), False),
        # Values, artists and sets.
        (FORMATS, brought(2, column("legacy", "modern")), True),
        (FORMATS, brought(1, column("modern")), False),
        (FORMATS, brought(3, column("legacy", "modern", "standard")), False),
        (PAINTER, brought(1, column("Zoe Ito"), column("3")), True),
        (PAINTER, brought(1, column("Ito")), False),
        (ALPHA, brought(1, column("abc")), True),
        (ALPHA, brought(1, column("Alpha")), True),
        (ALPHA, brought(1, column("Beta")), False),
        # The number in a set's name or code is its own.
        (SET_OF_2010, brought(1, column("M10")), True),
        (SET_OF_2010, brought(1, column("magic 2010")), True),
        (SET_OF_2010, brought(1, column("m11")), False),
        (SET_OF_2010, brought(1, column("Magic 2011")), False),
        (SET_OF_2010, brought(2, column("m10", "m11")), False),
        # Nothing: no row, or the number nought, or a gap.
        (NONE, brought(0), True),
        (NONE, brought(1, column("0")), True),
        (NONE, brought(1, column()), True),
        (NONE, brought(1, column("0"), column("Ash", cards=["Ash"])), False),
        (NONE, brought(2, column("0")), False),
        (NONE, brought(1, column(different=1)), False),
        # A query that never ran.
        (NONE, None, False),
        (cards("Ash"), None, False),
    ],
)
def test_a_query_is_right_when_its_rows_are_the_true_ones(key, found, right):
    assert scales.query_right(key, found) is right


def wrote(name, found, refused=(), **given):
    return answer(
        name, query={"written": ["..."], "refused": list(refused), "found": found}, **given
    )


ASH_ROW = brought(1, column("Ash", cards=["Ash"]))


@pytest.mark.parametrize(
    ("found", "refused", "way"),
    [
        (ASH_ROW, [], "ran first time"),
        (ASH_ROW, ["no such table"], "ran on the second try"),
        (None, ["no such table", "nor this"], "never ran"),
        (None, [], "none written"),
    ],
)
def test_a_row_says_how_far_its_query_got(found, refused, way):
    [row] = scales.score([asked("q", cards("Ash"))], [wrote("q", found, refused, items=["Ash"])])
    assert (row["query"], row["query_right"]) == (way, found is not None)


def test_a_question_with_no_true_rows_has_no_right_query():
    [row] = scales.score([asked("o", None, "out_of_scope")], [wrote("o", None, kind="none")])
    assert row["query"] == "none written" and "query_right" not in row
    # And the other contenders write none at all.
    [row] = scales.score([asked("q", cards("Ash"))], [answer("q", items=["Ash"])])
    assert "query" not in row and "query_right" not in row


@pytest.mark.parametrize("twins_rows", [ASH_ROW, brought(0)])
def test_a_query_that_finds_nothing_is_right_only_when_its_twins_is(twins_rows):
    twin = asked("filter-01-1", cards("Ash"))
    none = asked("none-01-1", NONE, "none", "none-01", twin="filter-01-1")
    lines = [wrote("none-01-1", brought(0), kind="none"), wrote("filter-01-1", twins_rows)]
    found = {row["id"]: row for row in scales.score([twin, none], lines)}
    assert found["none-01-1"]["query_right"] is (twins_rows is ASH_ROW)
    assert scales.score([none], lines[:1])[0]["query_right"] is False  # its twin was never asked


def test_the_rows_are_a_source_where_a_query_ran():
    def unseen(line):
        return scales.score([asked("q", cards("Ash"))], [line])[0]["cited_unseen"]

    given = {"items": ["Ash"], "sources": ["[Q]"]}
    assert unseen(wrote("q", ASH_ROW, **given)) == 0
    assert unseen(wrote("q", None, ["no such table"], **given)) == 1
    assert unseen(answer("q", **given)) == 1


def test_the_grid_says_what_became_of_the_queries():
    questions = [asked(name, cards("Ash")) for name in ("a", "b", "c", "d", "e")]
    questions.append(asked("o", None, "out_of_scope", None))
    birch = brought(1, column("Birch", cards=["Birch"]))
    lines = [
        wrote("a", ASH_ROW, items=["Ash"]),
        wrote("b", ASH_ROW, items=["Birch"]),  # the true rows, answered wrong
        wrote("c", ASH_ROW, ["no"], items=["Ash"]),
        wrote("d", birch, items=["Ash"]),  # and the other way round
        wrote("e", None, ["no", "no"], items=["Birch"]),
        wrote("o", None, kind="out_of_scope"),
    ]
    found = scales.grid(questions, scales.score(questions, lines))
    assert found["queries"] == {
        "ran first time": 3,
        "ran on the second try": 1,
        "never ran": 1,
        "none written": 1,
        "questions_with_an_answer": 5,
        "right": 3,
        "right_but_answered_wrong": 1,
        "wrong_but_answered_right": 1,
    }
    plain = [answer("a", items=["Ash"])]
    assert "queries" not in scales.grid(questions[:1], scales.score(questions[:1], plain))


def test_a_true_none_is_not_answered_wrong_because_its_twin_was():
    twin = asked("filter-01-1", cards("Ash"))
    none = asked("none-01-1", NONE, "none", "none-01", twin="filter-01-1")
    lines = [
        wrote("filter-01-1", ASH_ROW, items=["Birch"]),  # the true row, answered wrong
        wrote("none-01-1", brought(0), kind="none"),
    ]
    rows = scales.score([twin, none], lines)
    assert [(row["query_right"], row["right"]) for row in rows] == [(True, False)] * 2
    found = scales.grid([twin, none], rows)["queries"]
    assert (found["right"], found["right_but_answered_wrong"]) == (2, 1)


@pytest.mark.parametrize("stopped", ["max_tokens", "refusal", "blocked", "pause_turn"])
def test_true_rows_with_no_answer_after_them_are_not_answered_wrong(stopped):
    questions = [asked("a", cards("Ash")), asked("b", cards("Ash"))]
    lines = [
        wrote("a", ASH_ROW, kind="out_of_scope"),  # the true row, and said to have no answer
        wrote("b", ASH_ROW) | {"form": None, "stop_reason": stopped},
    ]
    rows = scales.score(questions, lines)
    assert [(row["query_right"], row["right"]) for row in rows] == [(True, False)] * 2
    found = scales.grid(questions, rows)["queries"]
    assert (found["right"], found["right_but_answered_wrong"]) == (2, 1)


# One contender against another.


def rows(right):
    return [{"id": name, "right": one} for name, one in right.items()]


def four_each(*templates):
    """Four fillings of each of these templates."""
    return [
        asked(f"{template}-{n}", NONE, template.rsplit("-", 1)[0], template)
        for template in templates
        for n in range(1, 5)
    ]


def gap(questions, better):
    """The second contender right on the templates in `better`, the first on nothing."""
    first = rows({question.id: False for question in questions})
    second = rows({question.id: question.template in better for question in questions})
    return scales.compare(questions, first, second)


def test_a_gain_that_only_one_template_of_two_shows_is_not_a_clear_one():
    questions = four_each("filter-01", "filter-02")
    assert gap(questions, {"filter-01"}) == {
        "questions": 8,
        "difference": 0.5,
        "low": 0.0,
        "high": 1.0,
        "clear": False,
    }


def test_a_gain_every_template_shows_is_clear_and_so_is_a_loss():
    questions = four_each("filter-01", "filter-02")
    won = gap(questions, {"filter-01", "filter-02"})
    assert won == {"questions": 8, "difference": 1.0, "low": 1.0, "high": 1.0, "clear": True}
    first = rows({question.id: True for question in questions})
    second = rows({question.id: False for question in questions})
    lost = scales.compare(questions, first, second)
    assert lost == {"questions": 8, "difference": -1.0, "low": -1.0, "high": -1.0, "clear": True}


def test_the_interval_leaves_out_one_draw_in_forty_at_each_end():
    # Two templates of three gained. Three draws all miss them once in 27, which is more often than
    # one in 40 and less than one in 20.
    questions = four_each("filter-01", "filter-02", "filter-03")
    found = gap(questions, {"filter-01", "filter-02"})
    assert (found["difference"], found["low"], found["high"]) == (0.6667, 0.0, 1.0)


def test_templates_are_drawn_again_within_their_own_type():
    # Every count template gained and no filter template did, so drawing within each type can
    # only ever give the same half.
    questions = four_each("filter-01", "filter-02", "count-01", "count-02")
    found = gap(questions, {"count-01", "count-02"})
    assert (found["difference"], found["low"], found["high"]) == (0.5, 0.5, 0.5)


def paired(*numbers):
    """Filter templates of four questions each, and the None template that hangs on each."""
    questions = four_each(*(f"filter-{n}" for n in numbers), *(f"none-{n}" for n in numbers))
    return [
        replace(question, twin=question.id.replace("none", "filter"))
        if question.group == "none"
        else question
        for question in questions
    ]


def test_a_none_template_is_drawn_together_with_the_twin_its_score_hangs_on():
    # Three pairs, of which two gained. Three draws all miss those two once in 27, as with three
    # templates. Drawn apart, both types would have to miss at once, which is too rare to show.
    questions = paired("01", "02", "03")
    found = gap(questions, {"filter-01", "none-01", "filter-02", "none-02"})
    assert (found["questions"], found["difference"]) == (24, 0.6667)
    assert (found["low"], found["high"], found["clear"]) == (0.0, 1.0, False)


def test_a_pair_is_drawn_apart_from_the_templates_that_are_no_part_of_one():
    # Every pair gained and no other template did, so a draw can only ever give the same share.
    questions = paired("01", "02") + four_each("filter-03", "filter-04", "count-01", "count-02")
    found = gap(questions, {"filter-01", "none-01", "filter-02", "none-02"})
    assert (found["difference"], found["low"], found["high"]) == (0.5, 0.5, 0.5)


def test_a_none_template_whose_twin_is_not_compared_is_drawn_alone():
    questions = paired("01", "02")
    first = rows({question.id: False for question in questions})
    second = rows({question.id: question.template == "none-01" for question in questions})
    found = scales.compare(questions, first, second, ("none",))
    assert (found["questions"], found["difference"]) == (8, 0.5)
    assert (found["low"], found["high"]) == (0.0, 1.0)


def test_paraphrases_and_out_of_scope_questions_are_no_part_of_a_comparison():
    questions = four_each("filter-01")
    questions.append(asked("filter-01-1-again", NONE, "filter", "filter-01", rewords="filter-01-1"))
    questions.append(asked("o1", None, "out_of_scope", None))
    assert gap(questions, {"filter-01"})["questions"] == 4


def test_the_split_by_what_is_asked_counts_each_part_and_no_rewording():
    # The first pair is about something the filters leave out, and D got all of it. The second
    # isn't, and the two did as well as each other there. A rewording counts in neither part.
    questions = paired("01", "02")
    again = asked("filter-01-1-again", NONE, "filter", "filter-01", rewords="filter-01-1")
    second = {question.id: True for question in questions}
    first = {question.id: question.template.endswith("02") for question in questions}
    kept = {"C": rows(first | {again.id: False}), "D": rows(second | {again.id: True})}
    found = scales.by_reach([*questions, again], kept, {"filter-01", "none-01"})
    counted = {
        name: {letter: (one["right"], one["questions"]) for letter, one in part["right"].items()}
        for name, part in found.items()
    }
    assert counted == {
        "left_out": {"C": (0, 8), "D": (8, 8)},
        "the_rest": {"C": (8, 8), "D": (8, 8)},
    }
    gaps = {name: part["C against D"] for name, part in found.items()}
    assert {name: (gap["questions"], gap["difference"]) for name, gap in gaps.items()} == {
        "left_out": (8, 1.0),
        "the_rest": (8, 0.0),
    }


def test_the_record_names_only_the_comparisons_that_were_planned(tmp_path):
    questions = [asked("f1", cards("Ash"))]
    files = {}
    for letter, item in (("A", "Birch"), ("B", "Birch"), ("C", "Ash")):
        files[letter] = runs.RunFile(tmp_path / f"{letter}.jsonl", f"{letter} settings")
        files[letter].add(call("f1", 0.001, 1.0) | {"request": "r"})
        files[letter].add(answer("f1", items=[item]))
    found = scales.result(questions, files)
    assert found["questions"] == 1
    assert found["comparisons"] == {
        "B against C": {
            "questions": 1,
            "difference": 1.0,
            "low": 1.0,
            "high": 1.0,
            "clear": True,
        }
    }
    assert list(found["contenders"]) == ["A", "B", "C"]
    assert (found["contenders"]["B"]["replies"], found["contenders"]["B"]["settings"]) == (
        "B.jsonl",
        "B settings",
    )
    assert found["answers"]["C"][0]["right"] is True


def test_the_graph_contender_brings_three_more_comparisons(tmp_path):
    questions = [
        asked("f1", cards("Ash")),
        asked("m1", cards("Birch"), "multi_step", "multi_step-01"),
        asked("m2", cards("Cedar"), "multi_step", "multi_step-02"),
        asked("m1-again", cards("Birch"), "multi_step", "multi_step-01", rewords="m1"),
        asked("f1-again", cards("Ash"), rewords="f1"),
    ]
    true = {"f1": "Ash", "m1": "Birch", "m2": "Cedar", "m1-again": "Birch", "f1-again": "Ash"}
    right = {"C": {"f1", "m1-again"}, "D": {"m1", "m2", "f1-again"}}
    files = {}
    for letter, names in right.items():
        files[letter] = runs.RunFile(tmp_path / f"{letter}.jsonl", f"{letter} settings")
        for name, card in true.items():
            files[letter].add(call(name, 0.001, 1.0) | {"request": "r"})
            files[letter].add(answer(name, items=[card if name in names else "Nobody"]))
    found = scales.result(questions, files)["comparisons"]
    assert list(found) == [
        "C against D",
        "C against D on multi step questions",
        "originals against paraphrases on D",
    ]
    asked_and_gained = {name: (one["questions"], one["difference"]) for name, one in found.items()}
    assert asked_and_gained == {
        "C against D": (3, 0.3333),  # one lost and two won, of three
        "C against D on multi step questions": (2, 1.0),
        # Of the two that were reworded, the one lost its answer and the other gained one.
        "originals against paraphrases on D": (2, 0.0),
    }


def test_a_gain_on_the_paraphrases_is_told_from_a_loss():
    questions = [asked("f1", cards("Ash")), asked("f1-again", cards("Ash"), rewords="f1")]
    worse = scales.reworded(questions, rows({"f1": True, "f1-again": False}))
    assert (worse["difference"], worse["low"], worse["high"]) == (-1.0, -1.0, -1.0)
    better = scales.reworded(questions, rows({"f1": False, "f1-again": True}))
    assert better["difference"] == 1.0


# My own questions, which need rules of their own.

BY_HAND = {"kind": "by hand"}
YES = {"kind": "yes_or_no", "answer": "yes"}


def test_an_answer_to_a_question_i_check_by_hand_is_neither_right_nor_wrong_yet():
    question = asked("q", BY_HAND, "cite or decline")
    [row] = scales.score([question], [answer("q", kind="text", text="By and large.")])
    assert (row["right"], row["why"]) == (
        False,
        "answered, and waits for its source to be checked by hand",
    )
    assert row["sure"] and not row["sure_and_wrong"]
    [row] = scales.score([question], [answer("q", kind="out_of_scope")])
    assert row["right"] and "why" not in row
    # An answer that never came whole waits for nothing.
    [row] = scales.score([question], [answer("q", form=None, stop_reason="max_tokens")])
    assert row["why"] == "ran out of room before the answer was whole"


@pytest.mark.parametrize(
    ("given", "said"),
    [
        ({"items": ["yes"]}, None),
        ({"items": ["Yes, from the graveyard"]}, None),
        ({"kind": "text", "text": "Yes. It goes on for a while, and no more."}, None),
        ({"items": ["No"]}, "said no"),
        ({"items": ["Yesterday"]}, "gave no yes or no"),
        ({"kind": "text", "text": "It can, yes"}, "gave no yes or no"),
        ({"kind": "number", "number": 1}, "gave no yes or no"),
        ({"kind": "none"}, "said there is none"),
        ({"kind": "out_of_scope"}, "said it can't be answered"),
    ],
)
def test_a_yes_or_no_is_what_the_answer_opens_with(given, said):
    assert why(YES, "proved", **given) == said


def test_a_no_is_not_a_yes():
    assert why({"kind": "yes_or_no", "answer": "no"}, "proved", items=["no"]) is None
    assert why({"kind": "yes_or_no", "answer": "no"}, "proved", items=["yes"]) == "said yes"


# Two pairs of names that go together. Commas stand inside a name, as they do on real cards.
PARTNERS = {
    "kind": "pairs",
    "pairs": [["Ada, Smith", "Bo, Cook"], ["Cy, Mason", "Di, Weaver"]],
    "sides": [["Ada, Smith", "Bo, Cook", "Cy, Mason", "Di, Weaver"]] * 2,
}
# Two cards and their keywords, one of which stands on both.
KEYWORDS = {
    "kind": "pairs",
    "pairs": [["Ash", "Flying"], ["Birch", "Flying"], ["Birch", "First strike"]],
    "sides": [["Ash", "Birch"], ["First strike", "Flying"]],
}
MISSING = "every name was right, and some were missing"
MIXED = "some names were wrong and some were missing"


@pytest.mark.parametrize(
    ("key", "items", "said"),
    [
        (PARTNERS, ["Ada, Smith and Bo, Cook", "Cy, Mason and Di, Weaver"], None),
        # In any order, with any words between them, and with the commas left out.
        (PARTNERS, ["Bo Cook / Ada Smith", "Di, Weaver (with Cy, Mason)"], None),
        (PARTNERS, ["Ada, Smith and Bo, Cook\nCy, Mason and Di, Weaver"], None),
        (PARTNERS | {"pairs": [["Bo, Cook", "Ada, Smith"]]}, ["Ada, Smith and Bo, Cook"], None),
        (PARTNERS, ["Ada, Smith and Bo, Cook"], MISSING),
        # What else an item holds isn't read, and the README says so.
        (KEYWORDS, ["Ash and Nobody: Flying", "Birch: Flying, First strike"], None),
        # A pair that isn't one, a name on its own and three in a row each count as one wrong item.
        (PARTNERS, ["Ada, Smith and Bo, Cook", "Ada, Smith and Cy, Mason"], MIXED),
        (PARTNERS, ["Ada, Smith and Bo, Cook", "Cy, Mason"], MIXED),
        (PARTNERS, ["Ada, Smith, Bo, Cook and Cy, Mason"], "every name was wrong"),
        (PARTNERS, ["Nobody and No one"], "every name was wrong"),
        # A name is not found inside a longer word.
        (PARTNERS, ["Ada, Smithson and Bo, Cook"], "every name was wrong"),
        (KEYWORDS, ["Ash: Flying", "Birch: Flying", "Birch: First strike"], None),
        (KEYWORDS, ["Ash: flying", "Birch: first strike, flying"], None),
        (KEYWORDS, ["Ash: Flying"], MISSING),
        (KEYWORDS, ["Ash: Flying, First strike", "Birch: Flying"], MIXED),
        (KEYWORDS, ["Flying", "First strike"], "every name was wrong"),
    ],
)
def test_a_pair_is_read_by_the_names_an_item_holds(key, items, said):
    assert why(key, "proved", items=items) == said


def test_pairs_are_measured_as_a_list_is():
    items = ["Ash: Flying", "Birch: First strike", "Birch: Trample", " "]
    [row] = scales.score([asked("q", KEYWORDS, "proved")], [answer("q", items=items)])
    # Two of the three items were right, and two of the three pairs were named.
    assert (row["precision"], row["recall"], row["f1"]) == (0.6667, 0.6667, 0.6667)
    assert "invented" not in row
    [row] = scales.score([asked("q", KEYWORDS, "proved")], [answer("q", kind="number", number=3)])
    assert (row["why"], row["f1"]) == ("every name was wrong", 0.0)


def test_each_item_that_holds_no_pair_is_a_wrong_one_of_its_own():
    items = ["Ada, Smith and Bo, Cook", "Cy, Mason", "Cy, Mason, alone", "Cy, Mason twice"]
    [row] = scales.score([asked("q", PARTNERS, "proved")], [answer("q", items=items)])
    assert (row["precision"], row["recall"]) == (0.25, 0.5)


def test_the_texts_of_two_cards_are_right_only_together():
    key = {"kind": "card_texts", "cards": [{"id": "id-ash"}, {"id": "id-birch"}]}

    def said(*ids):
        return why(key, "proved", kind="text", text="Both.", holds=[f"id-{name}" for name in ids])

    assert said("ash", "birch") is None
    assert said("ash") == said() == "not the text of both cards, letter for letter"


# A ruling question: the answer, and a source for each part of it.

RULED, TOLD = "11" * 32, "22" * 32
ONE_PART = {
    "rulings": [{"sha256": RULED, "card_id": "id-ash"}],
    "texts": [{"sha256": TOLD, "card_id": "id-birch"}],
}
OTHER_PART = {"rulings": [{"sha256": "33" * 32, "card_id": "id-ash"}], "texts": []}


def ruling(answer_key, *parts):
    return asked("q", {"kind": "ruling", "answer": answer_key, "parts": list(parts)}, "ruling")


def handed(label, kind, card, sha256=None):
    return {"label": label, "kind": kind, "card": card} | ({"sha256": sha256} if sha256 else {})


SOURCES = [
    handed("S1", "ruling", "id-cedar", RULED),  # the same words, on another card
    handed("S2", "ruling", "id-ash", "44" * 32),  # another ruling on the right card
    handed("S3", "card", "id-birch"),
    handed("S4", "card", "id-ash"),
    handed("S5", "ruling", "id-ash", "33" * 32),
]


@pytest.mark.parametrize(
    ("sources", "cited"),
    [
        (["S1"], True),
        (["S3"], True),
        (["S2", "S3"], True),
        (["S2"], False),
        (["S4"], False),  # a card's text settles this part only where the key names that card
        ([], False),
        (["S9"], False),
        (["the rules"], False),
    ],
)
def test_a_part_is_cited_by_its_ruling_on_any_card_or_by_its_cards_text(sources, cited):
    line = answer("q", items=["yes"], sources=sources, handed=SOURCES)
    [row] = scales.score([ruling(YES, ONE_PART)], [line])
    assert row["right"] is cited
    assert (row["parts"], row["parts_cited"], row["answer_right"]) == (1, int(cited), 1)
    assert row.get("why") == (None if cited else "cites no text that settles it")


def test_another_ruling_on_a_card_whose_own_text_would_do_settles_nothing():
    other = handed("S1", "ruling", ONE_PART["texts"][0]["card_id"], "66" * 32)
    line = answer("q", items=["yes"], sources=["S1"], handed=[other])
    [row] = scales.score([ruling(YES, ONE_PART)], [line])
    assert (row["right"], row["parts_cited"]) == (False, 0)


def test_a_wrong_answer_is_wrong_however_well_it_is_cited():
    line = answer("q", items=["no"], sources=["S1"], handed=SOURCES)
    [row] = scales.score([ruling(YES, ONE_PART)], [line])
    assert (row["why"], row["answer_right"], row["parts_cited"]) == ("said no", 0, 1)
    assert row["sure_and_wrong"]


def test_every_part_of_a_ruling_question_needs_a_source_of_its_own():
    question = ruling({"kind": "count", "count": 3}, ONE_PART, OTHER_PART)

    def row(*sources):
        line = answer("q", kind="number", number=3, sources=sources, handed=SOURCES)
        return scales.score([question], [line])[0]

    whole, half = row("S1", "S5"), row("S1")
    assert (whole["right"], whole["parts"], whole["parts_cited"]) == (True, 2, 2)
    assert (half["right"], half["parts"], half["parts_cited"]) == (False, 2, 1)
    assert half["answer_right"] == 1


def test_where_the_answer_is_words_the_sources_are_the_answer():
    question = ruling({"kind": "cited"}, ONE_PART)
    said = {"kind": "text", "text": "It is countered.", "handed": SOURCES}
    [row] = scales.score([question], [answer("q", sources=["S1"], **said)])
    assert row["right"] and "answer_right" not in row
    [row] = scales.score([question], [answer("q", sources=["S2"], **said)])
    assert row["why"] == "cites no text that settles it"
    [row] = scales.score([question], [answer("q", kind="out_of_scope", handed=SOURCES)])
    assert row["why"] == "said it can't be answered" and "parts" not in row


@pytest.mark.parametrize(
    ("columns", "sources", "cited"),
    [
        ([{"name": "text", "different": 2, "sha256": ["55" * 32, RULED]}], ["Q"], True),
        ([{"name": "text", "different": 1, "sha256": [TOLD]}], ["[Q]"], True),
        ([{"name": "text", "different": 1, "sha256": [RULED]}], [], False),
        ([{"name": "text", "different": 1, "sha256": ["55" * 32]}], ["Q"], False),
        ([{"name": "n", "different": 200}], ["Q"], False),  # too many values for any to be kept
    ],
)
def test_citing_the_rows_of_a_query_cites_every_text_in_them(columns, sources, cited):
    found = {"rows": 2, "columns": columns, "reads": []}
    line = wrote("q", found, items=["yes"], sources=sources)
    [row] = scales.score([ruling(YES, ONE_PART)], [line])
    assert (row["right"], row["parts_cited"]) == (cited, int(cited))
    # Which rows are the true ones is not known for such a question.
    assert "query_right" not in row


def stepped(*steps, **said):
    """An answer of contender E's, after the steps of a plan."""
    return answer("q", **said) | {"plan": {"steps": list(steps), "refused": []}}


def rows_of(label, *sha256):
    """A step whose query brought back these texts."""
    columns = [{"name": "text", "different": len(sha256), "sha256": list(sha256)}]
    found = {"rows": 1, "columns": columns, "reads": []} if sha256 else None
    query = {"written": ["SELECT 1"], "refused": [], "found": found}
    return {"route": "query", "looks_for": "it", "label": label, "query": query}


def matches_of(label, wanted):
    kept = {"set": wanted, "refused": [], "matched": 1, "named": 1}
    return {"route": "filters", "looks_for": "it", "label": label, "filters": kept}


@pytest.mark.parametrize(
    ("sources", "cited"),
    [
        (["Q2"], True),
        (["[q2]"], True),
        (["Q1 and Q2"], True),
        (["Q1"], False),  # the other step's rows, which don't hold the ruling
        (["Q"], False),  # no step has this label
        (["Q3"], False),  # its query never ran
        (["M4"], False),  # matches hold no text
    ],
)
def test_a_step_is_cited_by_its_own_label_and_vouches_for_its_own_rows(sources, cited):
    steps = [rows_of("Q1", "55" * 32), rows_of("Q2", RULED), rows_of("Q3"), matches_of("M4", {})]
    [row] = scales.score([ruling(YES, ONE_PART)], [stepped(*steps, items=["yes"], sources=sources)])
    assert (row["right"], row["parts_cited"]) == (cited, int(cited))
    # How its queries went is told step by step, and not as if it had written one.
    assert "query" not in row and "query_right" not in row


@pytest.mark.parametrize(
    ("source", "labels", "unseen"),
    [
        ("Q1", 1, 0),
        ("M2", 1, 0),
        ("S1", 1, 0),
        ("Q1, M2 and S1", 3, 0),
        ("M3", 1, 1),  # no filters were set there
        ("Q4", 1, 1),  # no rows came back there
        ("Q", 1, 1),
        ("M", 1, 1),
        ("S2", 1, 1),
        ("M21", 1, 1),
    ],
)
def test_a_label_of_a_step_is_known_as_one_that_was_handed_over(source, labels, unseen):
    steps = [rows_of("Q1", RULED), matches_of("M2", {"use": True}), matches_of("M3", None)]
    steps += [rows_of("Q4"), {"route": "search", "looks_for": "it", "labels": ["S1"]}]
    line = stepped(*steps, items=["yes"], sources=[source], handed=SOURCES[:1])
    [row] = scales.score([ruling(YES, ONE_PART)], [line])
    assert (row["cited"], row["cited_unseen"]) == (labels, unseen)


def test_a_short_text_among_the_rows_is_known_by_its_words():
    # The SHA-256 of "Haste", which is short enough for the rows to keep whole.
    haste = "de3b46da4da8a98c381a34e6ef1326411f01962e4bb094b007055b41e1d37ce4"
    part = {"rulings": [], "texts": [{"sha256": haste, "card_id": "id-ash"}]}
    line = wrote("q", brought(1, column("Ash", "Haste")), items=["yes"], sources=["Q"])
    [row] = scales.score([ruling(YES, part)], [line])
    assert row["right"]
    line = wrote("q", None, ["no such table"], items=["yes"], sources=["Q"])
    [row] = scales.score([ruling(YES, part)], [line])
    assert not row["right"]


def test_a_cell_of_ruling_questions_tells_the_answers_from_the_sources():
    questions = [
        ruling(YES, ONE_PART),
        asked("r", {"kind": "ruling", "answer": YES, "parts": [ONE_PART]}, "ruling"),
        asked("s", {"kind": "ruling", "answer": {"kind": "cited"}, "parts": [ONE_PART]}, "ruling"),
        asked("t", {"kind": "ruling", "answer": YES, "parts": [ONE_PART]}, "ruling"),
    ]
    lines = [
        answer("q", items=["yes"], sources=["S1"], handed=SOURCES),
        answer("r", items=["yes"], handed=SOURCES),
        answer("s", kind="text", text="So it is.", sources=["S1"], handed=SOURCES),
        answer("t", items=["no"], handed=SOURCES),
    ]
    found = scales.cell(scales.score(questions, lines))
    assert (found["questions"], found["right"]) == (4, 2)
    assert (found["yes_no_or_number"], found["yes_no_or_number_right"]) == (3, 2)
    assert "to_check_by_hand" not in found


def test_a_cell_says_how_many_answers_wait_for_my_check():
    questions = [asked(name, BY_HAND, "cite or decline") for name in "abc"]
    lines = [answer("a", kind="text", text="So."), answer("b", items=["So"])]
    found = scales.cell(scales.score(questions, [*lines, answer("c", kind="out_of_scope")]))
    assert (found["right"], found["to_check_by_hand"], found["sure_and_wrong"]) == (1, 2, 0)
    assert "yes_no_or_number" not in found


# The same questions, asked again.


def test_the_wobble_is_how_many_answers_were_right_one_time_and_wrong_another():
    questions = [
        asked("a", cards("Ash")),
        asked("b", cards("Birch")),
        asked("n", {"kind": "none"}, "none", "none-01", twin="b"),
    ]
    said = {
        "a": ["Ash", "Birch", "Ash"],
        "b": ["Birch", "Birch", "Birch"],
        "n": ["none", "none", "Ash"],
    }
    lines = [
        answer(name, items=[item], repeat=n)
        for name, items in said.items()
        for n, item in enumerate(items, 1)
    ]
    assert scales.wobble(questions, lines, (1, 2, 3)) == {
        "questions": 3,
        "right": [3, 2, 2],
        "moved": 2,
    }
    # A "none" is judged alone here: its twin was asked, and stands for nothing in this count.
    assert scales.wobble([questions[2]], lines, (1, 2)) == {
        "questions": 1,
        "right": [1, 1],
        "moved": 0,
    }
    with pytest.raises(ValueError, match="not asked every time"):
        scales.wobble(questions, lines, (1, 4))
