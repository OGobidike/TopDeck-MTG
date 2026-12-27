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
