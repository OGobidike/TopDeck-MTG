"""The free numbers: the search's reach and the filters' ceiling, on tuning questions only."""

import pytest
from conftest import FakeEmbedder, database_required
from psycopg import sql

from topdeck import freenumbers, search
from topdeck.filters import Written

try:
    import numpy  # noqa: F401
except ModuleNotFoundError:
    if database_required():
        pytest.fail(
            "The search tests need numpy, and it is required here: uv sync --locked --all-extras",
            pytrace=False,
        )
    pytest.skip(
        "the search tests need numpy, from the figures or search extra", allow_module_level=True
    )


HELD_BACK = {"id": "count-02-q1", "template": "count-02", "type": "count", "split": "held_back"}


def tuning(id_, kind, answer, text="", filling=None, template=None):
    return {
        "id": id_,
        "template": template or id_.rsplit("-", 1)[0],
        "type": kind,
        "split": "tuning",
        "text": text,
        "filling": filling or {},
        "answer": answer,
    }


class Untouchable:
    """Anything that reaches it has run a search or a filter, which must not happen."""

    def __getattr__(self, name):
        raise AssertionError(f"{name} was reached before the held-back question was refused")


@pytest.mark.parametrize(
    ("question", "named"),
    [
        (HELD_BACK, "count-02-q1"),
        # Whatever isn't said to be a tuning question is taken for held back.
        ({"template": "count-02", "type": "count"}, "a question with no id"),
    ],
)
def test_one_held_back_question_stops_everything_before_any_search(question, named):
    questions = [tuning("count-01-q1", "count", {"kind": "count", "count": 0}), question]
    with pytest.raises(freenumbers.HeldBackRefused, match=named):
        freenumbers.search_reach(Untouchable(), Untouchable(), questions)
    with pytest.raises(freenumbers.HeldBackRefused, match=named):
        freenumbers.filter_reach(Untouchable(), questions, {})


def test_the_key_cards_are_the_cards_a_true_answer_lists():
    assert freenumbers.key_cards({"kind": "cards", "cards": [{"id": "a"}, {"id": "b"}]}) == [
        "a",
        "b",
    ]
    # A card's own text lists no card: its card is the one the question names.
    text = {"kind": "card_text", "card": {"id": "c"}}
    for answer in (text, {"kind": "count", "count": 3}, {"kind": "none"}, {"kind": "values"}):
        assert freenumbers.key_cards(answer) == []


TEXTS = ["Old Road\n{2}{R}\nHaste", "Old Road\nBanned nowhere since 1994."]


@pytest.mark.parametrize(
    ("answer", "held"),
    [
        ({"kind": "card_text", "card": {"id": "a"}}, True),
        ({"kind": "values", "values": ["{2}{R}"]}, True),
        ({"kind": "values", "values": ["{3}{R}"]}, False),
        ({"kind": "values", "values": ["haste"]}, True),
        ({"kind": "values", "values": ["Haste", "Menace"]}, False),  # every value, not any
        ({"kind": "values", "values": ["199"]}, False),  # a whole value, not a piece of one
        ({"kind": "values", "values": ["994"]}, False),
        ({"kind": "artists", "artists": ["Ann Other"]}, False),
        ({"kind": "sets", "sets": [{"code": "zzz", "name": "Old Road"}]}, True),
        ({"kind": "cards", "cards": [{"id": "b", "name": "Mossback Elder"}]}, False),
    ],
)
def test_a_text_holds_an_answer_when_every_value_is_written_in_it(answer, held):
    assert freenumbers.holds(iter(TEXTS), answer) is held


def test_an_answer_of_another_kind_is_refused_not_called_missing():
    with pytest.raises(ValueError, match="kind count"):
        freenumbers.holds(TEXTS, {"kind": "count", "count": 3})


def card_ids(connection, schema):
    rows = connection.execute(
        sql.SQL("SELECT name, card_id::text FROM {}.cards").format(sql.Identifier(schema))
    ).fetchall()
    return dict(rows)


@pytest.mark.db
def test_the_search_reach_of_each_method(invented_graph, search_schema):
    connection, schema, _ = invented_graph
    search.prepare(connection)
    search.build(connection, FakeEmbedder(), "f" * 64, schema, search_schema)
    ids = card_ids(connection, schema)
    raider, sentinel = ids["Cinderpot Raider"], ids["Old Road Sentinel"]
    questions = [
        tuning(
            "lookup-01-q1",
            "lookup",
            {"kind": "card_text", "card": {"id": raider}},
            "What does Cinderpot Raider do?",
            {"card": raider},
        ),
        tuning(
            "filter-01-q1",
            "filter",
            {"kind": "cards", "cards": [{"id": raider}, {"id": sentinel}]},
            "Which cards have haste?",
        ),
        tuning(
            "lookup-12-q1",
            "lookup",
            {"kind": "artists", "artists": ["Ann Other"]},
            "Who illustrated the first printing of Cinderpot Raider?",
            {"card": raider},
        ),
    ]
    seen = []
    rows = freenumbers.search_reach(
        connection, FakeEmbedder(), questions, search_schema, lambda d, t: seen.append((d, t))
    )
    assert seen == [(1, 3), (2, 3), (3, 3)]
    lookup, filter_, artist = rows
    # Finding the raider is not finding its artist, whom no passage names.
    assert lookup["answer_in_text"] is True and artist["answer_in_text"] is False
    assert artist["hybrid"] == {"named_at": 1, "key_found": 0}
    assert "answer_in_text" not in filter_
    assert (lookup["id"], lookup["type"], lookup["key_cards"]) == ("lookup-01-q1", "lookup", 0)
    assert filter_["key_cards"] == 2
    for method in search.METHODS:
        assert lookup[method] == {"named_at": 1, "key_found": 0}
        # A question that names no card has no place for it.
        assert "named_at" not in filter_[method]
        assert filter_[method]["key_found"] >= 1
    # Only the raider's passage holds the word haste.
    assert filter_["keyword"] == {"key_found": 1}
    connection.rollback()


def test_each_method_is_asked_for_its_own_five_cards(monkeypatch):
    asked = []

    def find(connection, embedder, question, method, top, schema):
        asked.append((question, method, top, schema))
        return []

    monkeypatch.setattr(search, "find", find)
    question = tuning("count-01-q1", "count", {"kind": "count", "count": 0}, "How many?")
    freenumbers.search_reach(None, None, [question], "here")
    assert asked == [("How many?", method, 5, "here") for method in search.METHODS]


@pytest.mark.db
def test_an_answer_is_looked_for_in_the_cards_text_and_in_its_rulings(
    invented_graph, search_schema
):
    connection, schema, _ = invented_graph
    search.prepare(connection)
    search.build(connection, FakeEmbedder(), "f" * 64, schema, search_schema)
    elder = card_ids(connection, schema)["Mossback Elder"]
    held = {}
    for value in ("Druid Elf", "written for the tests", "Goblin Warrior"):
        answer = {"kind": "values", "values": [value]}
        question = tuning("lookup-01-q1", "lookup", answer, "Mossback Elder?", {"card": elder})
        (found,) = freenumbers.search_reach(connection, FakeEmbedder(), [question], search_schema)
        held[value] = found["answer_in_text"]
    assert held == {"Druid Elf": True, "written for the tests": True, "Goblin Warrior": False}
    connection.rollback()


def row(kind, keys, results, **more):
    each = {method: results for method in search.METHODS}
    return {"id": "x", "type": kind, "key_cards": keys, **each, **more}


@pytest.mark.parametrize(
    ("asked", "held"),
    [
        (row("filter", 2, {"key_found": 2}), True),
        (row("filter", 2, {"key_found": 1}), False),
        (row("multi_step", 0, {"named_at": 3, "key_found": 0}, answer_in_text=True), True),
        (row("multi_step", 0, {"named_at": 3, "key_found": 0}, answer_in_text=False), False),
        (row("lookup", 0, {"named_at": None, "key_found": 0}, answer_in_text=True), False),
        # The answer names cards, so finding the card the question names isn't enough.
        (row("multi_step", 2, {"named_at": 1, "key_found": 1}, answer_in_text=True), False),
        # Neither the question nor the answer names a card, so there is nothing to look for.
        (row("count", 0, {"key_found": 0}), None),
    ],
)
def test_the_five_hold_the_whole_answer_or_they_do_not(asked, held):
    for method in search.METHODS:
        assert freenumbers.whole_answer(asked, method) is held


def test_the_search_summary_counts_by_method_and_type():
    rows = [
        row("lookup", 1, {"named_at": 1, "key_found": 1}, answer_in_text=True),
        row("lookup", 1, {"named_at": None, "key_found": 0}, answer_in_text=True),
        row("lookup", 0, {"named_at": 4, "key_found": 0}, answer_in_text=False),
        row("lookup", 0, {"named_at": 5, "key_found": 0}, answer_in_text=True),
        row("filter", 7, {"key_found": 5}),
        row("count", 0, {"key_found": 0}),
    ]
    summary = freenumbers.summarise_search(rows)
    assert list(summary) == list(search.METHODS)
    assert list(summary["keyword"]) == ["count", "filter", "lookup"]  # in order, for the record
    zero = {
        "named": 0,
        "named_found": 0,
        "answer_in_text": 0,
        "answer_in_text_found": 0,
        "with_key_cards": 0,
    }
    assert summary["keyword"] == {
        "count": {
            "questions": 1,
            "looked_for": 0,
            "whole_answer": 0,
            **zero,
            "key_cards": 0,
            "key_found": 0,
            "key_ceiling": 0,
            "every_key_found": 0,
        },
        "filter": {
            "questions": 1,
            "looked_for": 1,
            "whole_answer": 0,
            **zero,
            "with_key_cards": 1,
            "key_cards": 7,
            "key_found": 5,
            "key_ceiling": 5,  # five cards fit in the top five, however many are true
            "every_key_found": 0,
        },
        "lookup": {
            "questions": 4,
            "looked_for": 4,
            "whole_answer": 2,
            "named": 4,
            "named_found": 3,
            "answer_in_text": 3,
            "answer_in_text_found": 2,
            "with_key_cards": 2,
            "key_cards": 2,
            "key_found": 1,
            "key_ceiling": 2,
            "every_key_found": 1,
        },
    }


WRITTEN = {
    "count-01": Written("count-01", {"keywords": ["{keyword}"]}),
    "none-01": Written("none-01", {"colours": ["{colour}"], "types": ["Instant"]}),
    "best_of-01": Written("best_of-01", {"types": ["Creature"], "power": [">=", "{power}"]}),
    "filter-01": Written("filter-01", {"subtypes": ["Elf"]}),
    "lookup-01": Written("lookup-01", {}, "found by search"),
}


def twinned(id_, filling, twin):
    return {**tuning(id_, "none", {"kind": "none"}, filling=filling), "twin": twin}


def cell(questions, written, reached, fewest, most):
    return {
        "questions": questions,
        "written": written,
        "reached": reached,
        "fewest_matches": fewest,
        "most_matches": most,
    }


@pytest.mark.db
def test_the_filters_reach_is_judged_by_the_kind_of_answer(invented_graph):
    connection, schema, _ = invented_graph
    ids = card_ids(connection, schema)
    elves = [{"id": ids["Lady of the Frozen Vault"]}, {"id": ids["Mossback Elder"]}]
    questions = [
        tuning("count-01-q1", "count", {"kind": "count", "count": 1}, filling={"keyword": "Haste"}),
        tuning("count-01-q2", "count", {"kind": "count", "count": 2}, filling={"keyword": "Haste"}),
        # More cards than the true count is as wrong as fewer.
        tuning("count-01-q3", "count", {"kind": "count", "count": 0}, filling={"keyword": "Haste"}),
        twinned("none-01-q1", {"colour": "G"}, "filter-01-q1"),
        twinned("none-01-q2", {"colour": "R"}, "filter-01-q1"),
        # Nothing matches, as it should, but its twin isn't reached, so it may be luck.
        twinned("none-01-q3", {"colour": "G"}, "filter-01-q2"),
        # Best-of: the answer among the matches is enough; sorting is left to the reader.
        tuning(
            "best_of-01-q1",
            "best_of",
            {"kind": "cards", "cards": [{"id": ids["Cinderpot Raider"]}]},
            filling={"power": 2},
        ),
        # The elder's power is 1, so it isn't among the three.
        tuning(
            "best_of-01-q2",
            "best_of",
            {"kind": "cards", "cards": [{"id": ids["Mossback Elder"]}]},
            filling={"power": 2},
        ),
        # Two cards tie for the answer, and one of them is missing: every one must be there.
        tuning(
            "best_of-01-q3",
            "best_of",
            {
                "kind": "cards",
                "cards": [{"id": ids["Cinderpot Raider"]}, {"id": ids["Mossback Elder"]}],
            },
            filling={"power": 2},
        ),
        tuning("filter-01-q1", "filter", {"kind": "cards", "cards": elves}),
        tuning("filter-01-q2", "filter", {"kind": "cards", "cards": elves[:1]}),
        tuning("lookup-01-q1", "lookup", {"kind": "card_text", "card": {"id": "a"}}),
    ]
    rows = freenumbers.filter_reach(connection, questions, WRITTEN, schema)
    assert [(r["id"], r["matches"], r["reached"]) for r in rows] == [
        ("count-01-q1", 1, True),
        ("count-01-q2", 1, False),
        ("count-01-q3", 1, False),
        ("none-01-q1", 0, True),
        ("none-01-q2", 1, False),
        ("none-01-q3", 0, False),
        ("best_of-01-q1", 3, True),
        ("best_of-01-q2", 3, False),
        ("best_of-01-q3", 3, False),
        ("filter-01-q1", 2, True),
        ("filter-01-q2", 2, False),
    ]
    assert freenumbers.summarise_filters(rows, questions, WRITTEN) == {
        "by_type": {
            "best_of": cell(3, 3, 1, 3, 3),
            "count": cell(3, 3, 1, 1, 1),
            "filter": cell(2, 2, 1, 2, 2),
            "lookup": {"questions": 1, "written": 0, "reached": 0},
            "none": cell(3, 3, 1, 0, 1),
        },
        "templates": {
            "written": {
                "best_of-01": {"types": ["Creature"], "power": [">=", "{power}"]},
                "count-01": {"keywords": ["{keyword}"]},
                "filter-01": {"subtypes": ["Elf"]},
                "none-01": {"colours": ["{colour}"], "types": ["Instant"]},
            },
            "not_written": {"lookup-01": "found by search"},
        },
    }


def test_the_summary_keeps_the_fewest_and_the_most_matches_whatever_their_order():
    questions = [tuning(f"count-01-q{n}", "count", {"kind": "count", "count": 1}) for n in range(4)]
    rows = [
        {"id": question["id"], "type": "count", "matches": matches, "reached": False}
        for question, matches in zip(questions, (4, 2, 9, 5), strict=True)
    ]
    summary = freenumbers.summarise_filters(rows, questions, WRITTEN)
    assert summary["by_type"] == {"count": cell(4, 4, 0, 2, 9)}


@pytest.mark.db
def test_the_filters_reach_refuses_a_template_without_an_entry_or_a_kind_it_cant_score(
    invented_graph,
):
    connection, schema, _ = invented_graph

    def refused(question, written=WRITTEN):
        with pytest.raises(ValueError) as error:
            freenumbers.filter_reach(connection, [question], written, schema)
        return str(error.value)

    missing = tuning("count-09-q1", "count", {"kind": "count", "count": 0})
    assert refused(missing) == "questions/filters.toml has no entry for count-09"
    alone = twinned("none-01-q1", {"colour": "G"}, "filter-09-q1")
    assert refused(alone) == ("none-01-q1: its twin, filter-09-q1, has no filters to check it by")
    values = tuning("count-01-q1", "count", {"kind": "values", "values": []}, filling={})
    written = {"count-01": Written("count-01", {"types": ["Creature"]})}
    assert refused(values, written) == "count-01-q1: filters can't be scored on values"
