"""Version 2's baseline: what it asks, the sheets it is marked on, and what is worked out from the
marks, on made-up answers whose scores are worked out by hand."""

import copy
import hashlib
import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest

from topdeck import baseline, cli, contenders, fresh, search

RECORD = {
    "tuning": [
        {
            "id": "meaning-01",
            "kind": "meaning",
            "split": "tuning",
            "text": "Which cards hurry?",
            "rule": "Right: cards with haste. Wrong: the rest.",
        },
        {
            "id": "mixed-01",
            "kind": "mixed",
            "split": "tuning",
            "text": "Which red cards hurry?",
            "rule": "Right: cards that hurry. Wrong: the rest.",
            "query": "SELECT card_id FROM red",
            "shared": [],
        },
        {
            "id": "ruling-01",
            "kind": "ruling",
            "split": "tuning",
            "text": "May it hurry?",
            "answer": {"kind": "values", "values": ["no"]},
            "parts": [{"rulings": [{"sha256": "r"}], "texts": []}],
        },
    ]
}
QUERY = "SELECT name FROM cards WHERE rules_text LIKE '%haste%'"
BY_A_TAG = "SELECT name FROM cards WHERE card_id IN (SELECT card_id FROM card_tag)"


def line(question, cards=(), kind="list", repeat=1, held=(), query=QUERY, rows=None, **others):
    """An answer that names these cards by their ids, after a query that brought back `held`."""
    form = {"answer": kind, "items": [f"Card {card}" for card in cards], "number": 0, "text": ""}
    found = None
    if held is not None:
        found = {"rows": len(held) if rows is None else rows, "cards": list(held), "columns": []}
    return {
        "line": "answer",
        "question": question,
        "repeat": repeat,
        "form": form | {"sources": [], "sure": "sure"},
        "stop_reason": "end_turn",
        "handed": [],
        "cards": list(cards),
        "reads": [],
        "query": {"written": [query] if query else [], "refused": [], "found": found},
    } | others


CALL = {"line": "call", "cost": 0.00123, "seconds": 1.0}


def entry(yes="", no="", without="", question="meaning-01"):
    """A marked question, each letter a card: those marked y, those marked n, and those marked y
    that lack the fact the question asks for."""
    mixed = question == "mixed-01"
    cards = [{"id": card, "name": f"Card {card}", "mark": "y"} for card in yes + without]
    cards += [{"id": card, "name": f"Card {card}", "mark": "n"} for card in no]
    for card in cards if mixed else ():
        card["fact"] = card["id"] not in without
    made = baseline.made_under(RECORD["tuning"][1 if mixed else 0])
    return {"id": question, "made_under": made, "cards": cards}


def agreed(count="", miss=""):
    return {
        side: [{"id": card, "name": f"Card {card}"} for card in cards]
        for side, cards in (("count", count), ("miss", miss))
    }


NONE_AGREED = agreed()


# The questions.


def test_it_asks_the_32_open_questions_and_each_kind_among_the_first_five(root, monkeypatch):
    monkeypatch.chdir(root)
    side, problem = cli._baseline_side()
    assert problem is None and len(side) == 32
    assert Counter(one.group for one in side) == {"ruling": 20, "meaning": 6, "mixed": 6}
    assert {one.split for one in side} == {"tuning"}
    assert {one.group for one in side[:5]} == {"ruling", "meaning", "mixed"}
    # What marks settle has no key before them. What a ruling settles is scored like my own.
    assert {one.key is None for one in side if one.group != "ruling"} == {True}
    kinds = Counter(one.key["answer"]["kind"] for one in side if one.group == "ruling")
    assert kinds == {"yes_or_no": 18, "count": 2}
    assert {one.key["kind"] for one in side if one.group == "ruling"} == {"ruling"}


def test_the_agreed_cards_on_record_are_four_and_four_for_each_open_question(root):
    record = json.loads((root / baseline.AGREED).read_text(encoding="utf-8"))
    fresh = json.loads((root / "results/fresh.json").read_text(encoding="utf-8"))
    open_ones = {one["id"] for one in fresh["tuning"] if one["kind"] in ("meaning", "mixed")}
    assert set(record) == {"snapshot", "questions"} and record["snapshot"] == fresh["snapshot"]
    assert set(record["questions"]) == open_ones and len(open_ones) == 12
    for sides in record["questions"].values():
        assert {side: len(cards) for side, cards in sides.items()} == {"count": 4, "miss": 4}
        both = [card["id"] for cards in sides.values() for card in cards]
        assert len(set(both)) == 8
        assert all(set(card) == {"id", "name"} for cards in sides.values() for card in cards)


# What was named, and the sheets.


def test_what_an_answer_names_is_the_cards_its_names_lead_to():
    assert baseline.named(line("meaning-01", "ab")) == {"a", "b"}
    assert baseline.named(line("meaning-01", ["a", None])) == {"a"}
    assert baseline.named(line("meaning-01", kind="none")) == set()
    assert baseline.named(line("meaning-01", kind="number")) == set()
    assert baseline.named(line("meaning-01", kind="out_of_scope")) == set()
    one = line("meaning-01", "a", kind="text")
    one["form"]["text"] = "Card a"
    assert baseline.named(one) == {"a"}
    # A list that says "none" says there are none, whatever card is called that.
    says_none = line("meaning-01", "a")
    says_none["form"]["items"] = ["None"]
    assert baseline.named(says_none) == set()
    assert baseline.named(line("meaning-01") | {"form": None}) == set()


def in_no_order(those, words):
    """The order of a sheet's rows, worked out here again: by a hash, and by nothing else."""

    def place(one):
        return hashlib.sha256(f"{fresh.SEED}|sheet|{words(one)}".encode()).hexdigest()

    return sorted(those, key=place)


def test_a_card_is_marked_once_for_a_question_whoever_named_it_and_however_often():
    first = [line("meaning-01", "ab"), line("meaning-01", "ca", repeat=2), line("mixed-01", "a")]
    second = [line("ruling-01", "z"), line("meaning-01", "b", repeat=3), dict(CALL)]
    found = baseline.brought(RECORD, first + second)
    assert {question: sorted(cards) for question, cards in found.items()} == {
        "meaning-01": ["a", "b", "c"],
        "mixed-01": ["a"],
    }
    # The order is the same whoever is read first, and isn't the order they were named in.
    assert baseline.brought(RECORD, second + first) == found
    many = "abcdefgh"
    shuffled = in_no_order(many, lambda card: f"meaning-01|{card}")
    assert shuffled not in (list(many), list(many)[::-1])
    assert baseline.brought(RECORD, [line("meaning-01", many)])["meaning-01"] == shuffled
    # A question nobody named a card for still has its sheet, with nothing on it.
    assert baseline.brought(RECORD, []) == {"meaning-01": [], "mixed-01": []}


def test_a_query_is_marked_once_and_only_where_rows_came_back():
    refused = line("mixed-01", held=None, query="SELECT refused")
    tried_twice = line("mixed-01", "a", held="a")
    tried_twice["query"]["written"] = ["SELECT first", "SELECT second"]
    lines = [
        line("mixed-01", held="a"),
        line("mixed-01", repeat=2),
        line("meaning-01", held="a", query="SELECT other"),
        line("ruling-01", held="a", query="SELECT a ruling"),
        refused,
        tried_twice,
        line("mixed-01", held=None, query=None),
    ]
    found = baseline.its_queries(RECORD, lines)
    assert sorted(found) == [
        ("meaning-01", "SELECT other"),
        ("mixed-01", QUERY),
        ("mixed-01", "SELECT second"),
    ]
    many = [("mixed-01", f"SELECT {number}") for number in range(8)]
    shuffled = in_no_order(many, "|".join)
    assert shuffled not in (many, many[::-1])
    lines = [line(question, held="a", query=query) for question, query in many]
    assert baseline.its_queries(RECORD, lines) == shuffled


TEXTS = {"a": "Card a\nHaste", "b": "Card b\nReach"}


def test_what_the_marker_is_told_stands_here_by_hand():
    assert baseline.HOW == (
        "Mark every card y if what stands after Right counts it and nothing after Wrong rules it "
        "out, and n if not. Go by the card's own words and this rule alone. Where the question "
        "also asks for a fact, such as a colour or a power, leave that aside: code checks it."
    )
    assert baseline.HOW_QUERIES == (
        "Each query was written to answer the question beside it, and the rule says which cards "
        "count. A query can choose cards by the words of their rules text, and by other things, "
        "such as a type, a colour, a number, a set, a keyword, an official ruling or a community "
        "tag. Look at those other things alone. Mark the query n if any of them could leave out a "
        "card that counts, and y if none could. Where the question asks for a fact as well, only "
        "the cards that have it count, and the query under proved_by finds every one of those. "
        "Leave aside what the query looks for in the rules text, a LIMIT on the whole of it, and "
        "any card it lets through wrongly. A LIMIT further in, which cuts a list before the last "
        "step, is one of the other things."
    )
    assert baseline.YES_OR_NO == {"y": True, "n": False}


def sheets_of(cards=None, queries=(("mixed-01", QUERY), ("meaning-01", BY_A_TAG))):
    cards = {"meaning-01": ["b", "a"], "mixed-01": ["a"]} if cards is None else cards
    return baseline.sheets(RECORD, cards, list(queries), TEXTS)


def test_a_sheet_holds_the_rule_and_the_cards_words_and_no_word_of_who_named_them():
    found = sheets_of()
    assert list(found) == ["meaning-01", "mixed-01", "queries"]
    assert found["meaning-01"] == {
        "question": "Which cards hurry?",
        "rule": "Right: cards with haste. Wrong: the rest.",
        "how": baseline.HOW,
        "rows": [
            {"row": 1, "card": "Card b\nReach", "mark": ""},
            {"row": 2, "card": "Card a\nHaste", "mark": ""},
        ],
    }
    assert found["queries"] == {
        "how": baseline.HOW_QUERIES,
        "rows": [
            {
                "row": 1,
                "question": "Which red cards hurry?",
                "rule": "Right: cards that hurry. Wrong: the rest.",
                "proved_by": "SELECT card_id FROM red",
                "query": QUERY,
                "mark": "",
            },
            # This one asks for no fact, so there is no query that proves one.
            {
                "row": 2,
                "question": "Which cards hurry?",
                "rule": "Right: cards with haste. Wrong: the rest.",
                "query": BY_A_TAG,
                "mark": "",
            },
        ],
    }


def filled(sheet, marks):
    sheet = copy.deepcopy(sheet)
    for row, mark in zip(sheet["rows"], marks, strict=True):
        row["mark"] = mark
    return sheet


def test_marks_are_read_only_from_the_very_sheet_that_would_be_written_now():
    now = sheets_of()["meaning-01"]
    assert not baseline.has_marks(now)
    assert baseline.has_marks(filled(now, ["", "n"]))
    # What can't be told is taken for a mark, so it isn't written over.
    gone = filled(now, "ny")
    del gone["rows"][0]["mark"]
    for odd in (gone, {}, {"rows": 3}, {"rows": [1]}, [], filled(now, ["", None])):
        assert baseline.has_marks(odd)
    with pytest.raises(ValueError, match="^meaning-01: row 1 is marked None, not y or n$"):
        baseline.marks_on("meaning-01", gone, now)
    assert baseline.marks_on("meaning-01", filled(now, "ny"), now) == [False, True]

    other_words = (
        "meaning-01: this isn't the sheet as it would be written now, so its marks may be on "
        "other words. Move it aside, write it again and mark it again"
    )
    another_rule = filled(now, "ny") | {"rule": "Right: all."}
    another_card = filled(now, "ny")
    another_card["rows"][0]["card"] = "Card c"
    turned = filled(now, "ny")
    turned["rows"].reverse()
    one_gone = filled(now, "ny")
    del one_gone["rows"][1]
    for spoilt in (another_rule, another_card, turned, one_gone, {}, {"rows": 3}, {"rows": [1]}):
        with pytest.raises(ValueError) as refused:
            baseline.marks_on("meaning-01", spoilt, now)
        assert str(refused.value) == other_words
    for mark in ("", "Y", "yes", None, True, ["y"], {"y": "n"}):
        with pytest.raises(ValueError) as refused:
            baseline.marks_on("meaning-01", filled(now, ["y", mark]), now)
        assert str(refused.value) == f"meaning-01: row 2 is marked {mark!r}, not y or n"


@pytest.mark.db
def test_the_graph_gives_the_names_the_words_and_who_has_the_fact(invented_graph):
    connection, schema, _ = invented_graph
    raider, elder = (f"00000000-0000-4000-8000-00000000000{n}" for n in (2, 1))
    record = copy.deepcopy(RECORD)
    record["tuning"][1]["query"] = "SELECT card_id FROM card_colour WHERE colour = 'G'"
    cards = {"meaning-01": [raider], "mixed-01": [raider, elder]}
    names, texts, facts = baseline.look_up(connection, record, cards, schema)
    assert names == {raider: "Cinderpot Raider", elder: "Mossback Elder"}
    # The search holds rulings as well, and a sheet shows the card's own words alone.
    kinds = Counter(
        (passage.kind, passage.card_id) for passage in search.read_passages(connection, schema)
    )
    assert any(kind != "card" for kind, _ in kinds)
    assert set(texts) == {card for kind, card in kinds if kind == "card"}
    for card in names:
        assert texts[card].startswith(names[card])
    others = {
        p.card_id: p.text for p in search.read_passages(connection, schema) if p.kind != "card"
    }
    assert others and all(texts[card] != text for card, text in others.items())
    assert list(facts) == ["mixed-01"]
    assert elder in facts["mixed-01"] and raider not in facts["mixed-01"]


# The marks on record.


def test_the_graph_says_who_has_the_fact_and_the_marks_say_the_rest():
    cards = {"meaning-01": ["b", "a"], "mixed-01": ["a", "b"]}
    marks = {"meaning-01": [False, True], "mixed-01": [True, True]}
    names = {"a": "Card a", "b": "Card b"}
    found = baseline.recorded(RECORD, cards, marks, names, {"mixed-01": {"b", "z"}})
    assert [one["cards"] for one in found] == [
        [{"id": "b", "name": "Card b", "mark": "n"}, {"id": "a", "name": "Card a", "mark": "y"}],
        [
            {"id": "a", "name": "Card a", "mark": "y", "fact": False},
            {"id": "b", "name": "Card b", "mark": "y", "fact": True},
        ],
    ]
    assert [baseline.counting(one) for one in found] == [{"a"}, {"b"}]
    # The words the marks were made by: another question or another rule has another hash.
    assert len({one["made_under"] for one in found}) == 2
    assert found[0]["made_under"] == contenders.words_hash(
        "Which cards hurry?\nRight: cards with haste. Wrong: the rest."
    )


def test_an_agreed_card_counts_only_where_the_marks_say_nothing_of_it():
    one = entry(yes="a", no="b")
    assert baseline.known(one, agreed("bcd")) == {"a", "c", "d"}


def test_a_query_that_filled_a_limit_of_its_own_is_told_by_its_rows():
    def full(query, rows):
        return baseline.at_its_limit(query, rows)

    assert full("SELECT name FROM cards LIMIT 40", 40)
    assert not full("SELECT name FROM cards LIMIT 40", 39)
    assert not full("SELECT name FROM cards", 40)
    assert not full("SELECT name FROM cards WHERE power_number = 40", 40)
    assert full("SELECT * FROM (SELECT name FROM cards LIMIT 7) AS few ORDER BY name", 7)
    assert full("WITH few AS (SELECT name FROM cards LIMIT 7) SELECT name FROM few", 7)
    assert full("(SELECT name FROM a LIMIT 3) UNION ALL (SELECT name FROM b LIMIT 5)", 5)
    assert not full("SELECT name FROM cards LIMIT ALL", 5)
    assert full("SELECT name FROM cards LIMIT 0", 0)
    # Whether one of these was reached can't be read off the rows, so it counts as reached.
    assert full("SELECT name FROM cards LIMIT 9::int", 3)
    assert full("SELECT name FROM cards ORDER BY name FETCH FIRST 9 ROWS WITH TIES", 11)
    assert full("SELECT name FROM (SELECT name FROM cards LIMIT 2 + 5) AS few LIMIT 40", 3)


def test_a_query_that_looks_into_the_rules_text_is_told_by_its_columns():
    def reads(query, *came):
        return baseline.reads_the_words(query, {"columns": [{"name": name} for name in came]})

    for looks in (
        QUERY,
        "SELECT name FROM faces f WHERE f.rules_text ~ 'haste'",
        "SELECT name, rules_text AS words FROM cards WHERE power_number > 3",
        "WITH few AS (SELECT name FROM faces WHERE rules_text ILIKE '%dies%') SELECT * FROM few",
        "SELECT name FROM a WHERE card_id IN (SELECT card_id FROM cards WHERE rules_text = 'x')",
    ):
        assert reads(looks, "name"), looks
    for blind in (
        BY_A_TAG,
        "SELECT name FROM cards WHERE power_number > 3 AND name <> 'rules_text'",
        "SELECT count(*), name FROM cards GROUP BY name",
        # What was ruled about a card isn't printed on it.
        "SELECT name, r.text FROM cards JOIN rulings r USING (card_id) WHERE r.text ~ 'dies'",
    ):
        assert not reads(blind, "name"), blind
    # What a star stood for is told by the columns that came back.
    star = "SELECT c.* FROM cards c"
    assert reads(star, "card_id", "rules_text") and not reads(star, "card_id", "text")


# Why D missed what it missed. In each case the cards that count are a and b, the marks say that n
# doesn't, and f would count but lacks the fact.
NAMES = ["Card a", "Card b", "No Such Card", "no such card", "None"]
CASES = {
    "it named both": (line("mixed-01", "ab", held="ab"), {}),
    "its query brought neither": (line("mixed-01"), {baseline.OTHER_WORDS: 2}),
    "its query brought one": (line("mixed-01", "a", held="a"), {baseline.OTHER_WORDS: 1}),
    "it passed one over": (line("mixed-01", "b", held="xaby"), {baseline.PASSED_OVER: 1}),
    "it named none of its rows": (line("mixed-01", kind="none", held="ab"), {"passed": 2}),
    "it only named what was not in its rows": (
        line("mixed-01", ["n"], held="ab"),
        {"passed": 2, baseline.FROM_MEMORY: 1},
    ),
    "it stopped before one": (line("mixed-01", "a", held="axb"), {baseline.CUT_SHORT: 1}),
    "its query was full": (
        line("mixed-01", "a", held="a", query=f"{QUERY} LIMIT 9", rows=9),
        {baseline.CUT_SHORT: 1},
    ),
    "its query was not full": (
        line("mixed-01", "a", held="a", query=f"{QUERY} LIMIT 9", rows=8),
        {baseline.OTHER_WORDS: 1},
    ),
    "it named one the rule leaves out": (
        line("mixed-01", "abn", held="abn"),
        {baseline.MISTAKEN: 1},
    ),
    "it named one without the fact": (
        line("mixed-01", "abf", held="abf"),
        {baseline.WRONG_FACT: 1},
    ),
    "it named what no card is called, in two spellings, and none": (
        line("mixed-01", held="ab")
        | {"cards": ["a", "b", None, None, None]}
        | {"form": line("mixed-01", ["a", "b", "x", "X", "x"])["form"] | {"items": NAMES}},
        {baseline.WRONG_NAME: 1},
    ),
    # A name no card bears may be the card it seems to have passed over.
    "it may have misspelt the one": (
        line("mixed-01", ["b", None], held="xaby"),
        {baseline.WRONG_NAME: 1},
    ),
    "it can have misspelt one of the two": (
        line("mixed-01", ["y", None], held="abxy"),
        {baseline.WRONG_NAME: 1, "passed": 1, baseline.MISTAKEN: 1},
    ),
    "it can't have misspelt what it never had": (
        line("mixed-01", ["b", None], held="b"),
        {baseline.WRONG_NAME: 1, baseline.OTHER_WORDS: 1},
    ),
    "no name it gave is a card's": (
        line("mixed-01", [None, None], held="ab", form=line("mixed-01", "qz")["form"]),
        {baseline.NO_LIST: 2, baseline.WRONG_NAME: 2},
    ),
    "it chose by a tag": (
        line("mixed-01", "bn", held="nxab", query=BY_A_TAG),
        {baseline.NOT_ITS_WORDS: 2},
    ),
    "its tag brought neither": (
        line("mixed-01", held="x", query=BY_A_TAG),
        {baseline.NOT_ITS_WORDS: 2},
    ),
    "it named three from memory": (
        line("mixed-01", "anf", held=None),
        {baseline.NO_ROWS: 1, baseline.FROM_MEMORY: 1, baseline.WRONG_FACT: 1},
    ),
    "it had no rows": (line("mixed-01", "a", held=None), {baseline.NO_ROWS: 1}),
    "its rows named no cards": (
        line("mixed-01", "a", rows=3)
        | {"query": {"written": [QUERY], "found": {"rows": 3, "cards": None}}},
        {baseline.NO_ROWS: 1},
    ),
    "no whole answer came": (line("mixed-01", held="ab") | {"form": None}, {baseline.NO_LIST: 2}),
    "it gave a number": (line("mixed-01", kind="number", held="ab"), {baseline.NO_LIST: 2}),
    # What it left in the other field is no name it gave.
    "it gave a number beside a name": (
        line("mixed-01", [None], kind="number", held="ab"),
        {baseline.NO_LIST: 2},
    ),
    "it said none beside a name": (
        line("mixed-01", [None], kind="none", held="ab"),
        {"passed": 2},
    ),
    "it called it out of scope": (
        line("mixed-01", kind="out_of_scope", held="ab"),
        {baseline.NO_LIST: 2},
    ),
}


@pytest.mark.parametrize("case", CASES)
def test_each_card_that_was_missed_or_wrong_has_one_cause(case):
    given, expected = CASES[case]
    expected = {baseline.PASSED_OVER if key == "passed" else key: n for key, n in expected.items()}
    one = entry(yes="a", no="n", without="f", question="mixed-01")
    # Nobody else named b, so it counts by the helpers' word alone.
    assert baseline.causes(given, one, agreed("ab", "x")) == expected


def test_a_card_lost_by_something_else_than_the_words_is_not_a_matter_of_reading():
    one = entry(yes="ab", question="mixed-01")
    lost = line("mixed-01", "a", held="a")
    found = baseline.causes(lost, one, NONE_AGREED, by_its_words=False)
    assert found == {baseline.NOT_ITS_WORDS: 1}
    # The mark is on what the query left out. What it brought, D read.
    brought = baseline.causes(
        line("mixed-01", "bn", held="abn"),
        entry(yes="ab", no="n", question="mixed-01"),
        NONE_AGREED,
        by_its_words=False,
    )
    assert brought == {baseline.PASSED_OVER: 1, baseline.MISTAKEN: 1}
    # What a full LIMIT or a list that stops explains is told that way first.
    full = line("mixed-01", "a", held="a", query="SELECT 1 LIMIT 1")
    stopped = line("mixed-01", "a", held="ab")
    for given in (full, stopped):
        found = baseline.causes(given, one, NONE_AGREED, by_its_words=False)
        assert found == {baseline.CUT_SHORT: 1}


def test_three_causes_are_a_matter_of_reading_and_seven_are_not():
    assert len(baseline.CAUSES) == 10
    assert set(baseline.CAUSES) - set(baseline.READING) == {
        "it named a card without the fact",
        "its query chose by something else than the rules text",
        "it named a card that wasn't in its rows",
        "a name no card bears",
        "a list cut short",
        "it had no rows with cards in them",
        "it gave no list of cards",
    }
    assert baseline.READING == (
        "its query looked for other words",
        "its query brought the card, and it passed it over",
        "it named a card from its rows that the rule doesn't count",
    )


# The bars.

READ, OTHER = baseline.OTHER_WORDS, baseline.WRONG_FACT


@pytest.mark.parametrize(
    ("score", "came", "why", "holds"),
    [
        (0.7499, 48, {READ: 1}, [True, True]),
        (0.75, 36, {READ: 1}, [False, True]),
        (0.75, 35.67, {READ: 1}, [True, True]),
        (1.0, 0, {READ: 1}, [True, True]),
        (0.5, 40, {READ: 5, OTHER: 5}, [True, True]),
        (0.5, 40, {READ: 5, OTHER: 6}, [True, False]),
        (0.5, 40, {OTHER: 1}, [True, False]),
        (0.5, 40, {READ: 1, baseline.PASSED_OVER: 1, baseline.MISTAKEN: 1, OTHER: 3}, [True] * 2),
        # Nothing was missed, so nothing calls for anything.
        (0.5, 40, {}, [True, False]),
    ],
)
def test_the_bars_stand_where_they_were_set(score, came, why, holds):
    found = baseline.bars(score, came, why)
    assert list(found) == [
        "D scores under 0.75 on the 12 Meaning and Mixed questions, or names fewer than 36 of the "
        "48 agreed cards",
        "at least half of the cards D missed or got wrong come from how it read the rules text",
    ]
    assert list(found.values()) == holds


# The whole of it.


def file_of(letter, lines):
    calls = [
        CALL
        | {"question": one["question"], "repeat": one["repeat"]}
        | {"cost": CALL["cost"] + number * number / 1_000_000}
        for number, one in enumerate(lines)
    ]
    return SimpleNamespace(
        path=Path(f"v2-baseline-{letter}-r1.jsonl"), settings=letter * 4, lines=lines + calls
    )


def answered(letter, meaning, mixed, ruling=("no", "no", "no"), **others):
    """Three rounds of one contender: the cards it named, and what it said of the ruling."""
    lines = []
    for repeat in (1, 2, 3):
        cites = {"handed": [{"label": "S1", "sha256": "r", "kind": "ruling", "card_id": "a"}]}
        said = line("ruling-01", [None], repeat=repeat) | cites
        said["form"] |= {"items": [ruling[repeat - 1]], "sources": ["S1"]}
        lines += [
            line("meaning-01", meaning[repeat - 1], repeat=repeat, **others),
            line("mixed-01", mixed[repeat - 1], repeat=repeat, **others),
            said,
        ]
    return file_of(letter, lines)


def marked_queries(file, marks):
    """D's queries as the record has them, each marked y but for those given a mark."""
    return [
        {"question": q, "query": contenders.words_hash(query), "mark": marks.get((q, query), "y")}
        for q, query in baseline.its_queries(RECORD, file.lines)
    ]


@pytest.fixture
def whole():
    """Two contenders' answers to the three made-up questions, the agreed cards and the marks. The
    cards that count are a, b and c for the one and a for the other."""
    files = {
        "C": answered("C", ["abc", "abc", "abc"], ["a", "a", "f"]),
        "D": answered("D", ["ab", "a", "an"], ["a", "", "a"], ("no", "yes", "no"), held="abn"),
    }
    both = {"questions": {"meaning-01": agreed("abd", "cn"), "mixed-01": agreed("ae", "f")}}
    marks = {
        "questions": [
            entry(yes="abc", no="n"),
            entry(yes="a", without="f", question="mixed-01"),
        ],
        "queries": marked_queries(files["D"], {("mixed-01", QUERY): "n"}),
    }
    cards = baseline.brought(RECORD, [one for file in files.values() for one in file.lines])
    for one in marks["questions"]:
        one["cards"].sort(key=lambda card: cards[one["id"]].index(card["id"]))
    return files, both, marks


def test_the_record_is_what_the_answers_and_the_marks_give(whole):
    files, both, marks = whole
    assert baseline.problems(RECORD, files, both, marks) == []
    found = baseline.result(RECORD, files, both, marks)
    assert found["rounds"] == 3
    assert found["questions"] == {"meaning": 1, "mixed": 1, "ruling": 1}
    assert found["agreed_cards"] == 5
    c, d = found["contenders"]["C"], found["contenders"]["D"]
    assert c["replies"] == "v2-baseline-C-r1.jsonl" and c["settings"] == "CCCC"

    # The ruling is right only with the right answer and the text that settles it.
    assert c["ruling"] == {
        "questions": 1,
        "right_by_round": [1, 1, 1],
        "answer_right_by_round": [1, 1, 1],
        "moved": 0,
    }
    assert d["ruling"]["right_by_round"] == [1, 0, 1] and d["ruling"]["moved"] == 1

    # D named ab, a and an of abc: F1 4/5, 1/2 and 2/5.
    assert d["meaning"] == {
        "questions": 1,
        "f1_by_round": [0.8, 0.5, 0.4],
        "precision": 0.8333,
        "recall": 0.4444,
        "f1": 0.5667,
    }
    assert c["meaning"]["f1_by_round"] == [1.0, 1.0, 1.0]
    # On the Mixed one the only card that counts is a. Card f lacks the fact.
    assert c["mixed"]["f1_by_round"] == [1.0, 1.0, 0.0]
    assert d["mixed"]["f1_by_round"] == [1.0, 0.0, 1.0]
    assert d["both"]["questions"] == 2
    assert d["both"]["f1_by_round"] == [0.9, 0.25, 0.7] and d["both"]["f1"] == 0.6167

    # Of the agreed cards, abd and ae: C named ab and a in two rounds, then ab alone.
    assert c["agreed_by_round"] == [3, 3, 2] and d["agreed_by_round"] == [3, 1, 2]
    # Nine calls: 9 x 0.00123, and 0, 1, 4 ... 64 millionths more.
    assert d["cost"] == 0.0113 and d["cost_per_answer"] == 0.001253
    assert found["answers"]["D"][1][0]["f1"] == 0.5

    # Four cards came back for the one and two for the other. Of those the helpers had marked
    # alike, c and f are marked otherwise than they did.
    assert found["marks"] == {
        "cards": 6,
        "count": 4,
        "agreed_cards_that_came_back": 6,
        "marked_as_the_helpers_did": 4,
    }


def test_what_d_missed_is_counted_over_the_three_rounds_and_read_by_the_bars(whole):
    files, both, marks = whole
    found = baseline.result(RECORD, files, both, marks)
    # For the one, c and d were never in its rows (3 rounds, 6 cards). Of its rows a, b and n it
    # named ab, then a, then a and n: b stood past the last one it named once, and before it once.
    # For the other, e was never in its rows, and its query is marked as leaving cards out by
    # something else than its words (3).
    # In the second round it named nothing, and a stood in its rows.
    assert found["why_d_missed"] == {
        "its query looked for other words": 6,
        "its query brought the card, and it passed it over": 2,
        "it named a card from its rows that the rule doesn't count": 1,
        "it named a card without the fact": 0,
        "its query chose by something else than the rules text": 3,
        "it named a card that wasn't in its rows": 0,
        "a name no card bears": 0,
        "a list cut short": 1,
        "it had no rows with cards in them": 0,
        "it gave no list of cards": 0,
    }
    assert list(found["bars"].values()) == [True, True]
    assert found["links_are_called_for"] is True
    # With the query's mark turned, the same three are a matter of reading.
    marks["queries"] = marked_queries(files["D"], {})
    turned = baseline.result(RECORD, files, both, marks)["why_d_missed"]
    assert turned["its query looked for other words"] == 9
    assert turned["its query chose by something else than the rules text"] == 0


def test_a_mark_on_a_query_is_for_that_query_alone(whole):
    files, both, marks = whole
    another = QUERY.replace("haste", "attack")
    [last] = [
        one
        for one in baseline.answers(files["D"].lines)
        if (one["question"], one["repeat"]) == ("mixed-01", 3)
    ]
    last["query"]["written"] = [another]
    marks["queries"] = marked_queries(files["D"], {("mixed-01", QUERY): "n"})
    assert baseline.problems(RECORD, files, both, marks) == [] and len(marks["queries"]) == 3
    why = baseline.result(RECORD, files, both, marks)["why_d_missed"]
    assert why["its query chose by something else than the rules text"] == 2
    assert why["its query looked for other words"] == 7


@pytest.mark.parametrize(
    ("under", "least", "holds"),
    [(0.6166, 2, False), (0.6167, 2, True), (0.0, 2, False), (0.0, 3, True)],
)
def test_the_first_bar_reads_d_on_both_kinds_over_all_three_rounds(
    whole, monkeypatch, under, least, holds
):
    """D's F1 on the two questions is 0.61666... over the rounds, and it named 3, 1 and 2 of the
    agreed cards. C did better on both."""
    files, both, marks = whole
    monkeypatch.setattr(baseline, "UNDER", under)
    monkeypatch.setattr(baseline, "LEAST_AGREED", least)
    found = baseline.result(RECORD, files, both, marks)
    assert list(found["bars"].values()) == [holds, True]


def test_the_averages_are_kept_to_four_places():
    def row(group, f1, precision, recall):
        return {"group": group, "f1": f1, "precision": precision, "recall": recall}

    rounds = [
        [row("meaning", 2 / 3, 1 / 3, 1 / 7), row("mixed", 1.0, 1.0, 1.0)],
        [row("meaning", 0.0, 0.0, 0.0), row("ruling", 1.0, 1.0, 1.0)],
        [row("meaning", 1 / 3, 1 / 3, 1 / 7)],
    ]
    assert baseline._over_rounds(rounds, ("meaning",)) == {
        "questions": 1,
        "f1_by_round": [0.6667, 0.0, 0.3333],
        "precision": 0.2222,
        "recall": 0.0952,
        "f1": 0.3333,
    }


def test_one_bar_alone_calls_for_nothing(whole, monkeypatch):
    files, both, marks = whole
    monkeypatch.setattr(baseline, "LEAST_READING", 0.95)
    found = baseline.result(RECORD, files, both, marks)
    assert list(found["bars"].values()) == [True, False]
    assert found["links_are_called_for"] is False


def test_where_nothing_that_was_named_counts_every_list_scores_nought(whole):
    files, both, marks = whole
    for card in marks["questions"][0]["cards"]:
        card["mark"] = "n"
    found = baseline.result(RECORD, files, both, marks)
    for letter in "CD":
        assert found["contenders"][letter]["meaning"]["f1"] == 0


def test_answers_that_never_came_whole_score_nought_and_break_nothing(whole):
    """Blocked, cut short or refused: the form is missing, and with it every name."""
    files, both, marks = whole
    gone = [line(one["id"], repeat=n, held=None) for one in RECORD["tuning"] for n in (1, 2, 3)]
    for one in gone:
        one["form"] = None
        del one["cards"], one["reads"]
    files["D"] = file_of("D", gone)
    marks["questions"][0] = entry(yes="abc")
    cards = baseline.brought(RECORD, files["C"].lines)
    for one in marks["questions"]:
        one["cards"].sort(key=lambda card: cards[one["id"]].index(card["id"]))
    marks["queries"] = []
    assert baseline.problems(RECORD, files, both, marks) == []
    found = baseline.result(RECORD, files, both, marks)
    assert found["contenders"]["D"]["both"]["f1"] == 0
    assert found["contenders"]["D"]["agreed_by_round"] == [0, 0, 0]
    ruling = found["contenders"]["D"]["ruling"]
    assert ruling["right_by_round"] == ruling["answer_right_by_round"] == [0, 0, 0]
    assert ruling["moved"] == found["contenders"]["D"]["invented"] == 0
    # a, b, c and d for the one, a and e for the other, three times each.
    assert (
        found["why_d_missed"]["it gave no list of cards"]
        == sum(found["why_d_missed"].values())
        == 18
    )
    assert list(found["bars"].values()) == [True, False]


def spoil(marks, what):
    first, second = marks["questions"]
    if what == "another rule":
        first["made_under"] = "0" * 64
    elif what == "a mark that is none":
        first["cards"][0]["mark"] = ["y"]
    elif what == "a query's mark that is none":
        marks["queries"][0]["mark"] = {}
    elif what == "a card gone":
        del second["cards"][0]
    elif what == "another order":
        first["cards"].reverse()
    elif what == "no mark":
        first["cards"][0]["mark"] = ""
    elif what == "a query gone":
        marks["queries"] = []
    elif what == "no mark on a query":
        marks["queries"][0]["mark"] = ""
    elif what == "a question gone":
        del marks["questions"][0]


@pytest.mark.parametrize(
    ("what", "said"),
    [
        ("another rule", "meaning-01: its marks were made under another question or rule"),
        ("a card gone", "mixed-01: the cards with marks are not the ones the answers name"),
        ("another order", "meaning-01: the cards with marks are not the ones the answers name"),
        ("no mark", "meaning-01: a card has no mark"),
        ("a mark that is none", "meaning-01: a card has no mark"),
        ("a query's mark that is none", "a query has no mark"),
        ("a query gone", "the queries with marks are not the ones D had rows from"),
        ("no mark on a query", "a query has no mark"),
        ("a question gone", "the questions that are marked are not the ones on record"),
    ],
)
def test_marks_that_do_not_fit_the_answers_are_told(whole, what, said):
    files, both, marks = whole
    spoil(marks, what)
    assert baseline.problems(RECORD, files, both, marks) == [said]


def test_the_agreed_cards_must_be_of_the_same_questions(whole):
    files, both, marks = whole
    del both["questions"]["mixed-01"]
    assert baseline.problems(RECORD, files, both, marks) == [
        "the questions that are marked are not the ones on record"
    ]


def test_the_run_has_a_limit_of_its_own_beside_the_cap(tmp_path):
    def write(name, *costs):
        words = "".join(json.dumps(CALL | {"cost": cost}) + "\n" for cost in costs)
        (tmp_path / name).write_text(words, encoding="utf-8")

    def limited(cap):
        most, own = baseline.limited(tmp_path, "v2-baseline", cap)
        return round(most, 6), round(own, 6)

    assert limited(10.0) == (1.0, 0.0)
    write("tuning-A-r1.jsonl", 2.0, 0.4)
    assert limited(10.0) == (3.4, 0.0)
    write("v2-baseline-A-r1.jsonl", 0.1)
    write("v2-baseline-D-r2.jsonl", 0.2, 0.05)
    # What the run has spent itself doesn't move its limit, and the cap still holds.
    assert limited(10.0) == (3.4, 0.35)
    assert limited(3.0) == (3.0, 0.35)


# The retry.


def test_a_second_lot_of_sheets_holds_what_is_new_and_as_much_that_is_not():
    def those(question, letters):
        return [(question, letter) for letter in letters]

    every = (
        those("one", "abcdef") + those("two", "abc") + those("three", "ab") + those("four", "xy")
    )
    before = {*those("one", "acdf"), *those("two", "abc"), *those("three", "a"), ("one", "gone")}
    found = baseline.unmarked(every, before)

    def chosen(question, letters, count):
        """Worked out here again: by a hash, and by nothing else."""

        def place(letter):
            return hashlib.sha256(f"{fresh.SEED}|again|{question}|{letter}".encode()).hexdigest()

        return sorted(letters, key=place)[:count]

    # Two are new for the first question, so two of the four old ones stand beside them. The
    # second has nothing new. The third has one of each, and nothing was marked for the fourth.
    old = chosen("one", "acdf", 2)
    assert old not in (["a", "c"], ["c", "a"])  # which any slice of the list would have given
    assert found == [
        *[("one", letter) for letter in "abcdef" if letter in "be" or letter in old],
        *those("three", "ab"),
        *those("four", "xy"),
    ]
    assert baseline.unmarked(every, set()) == every
    assert baseline.unmarked(every, set(every)) == []


@pytest.fixture
def again(whole):
    """D asked once more. For the first question it now names d as well, and e for the second."""
    files, both, marks = whole
    another = QUERY.replace("haste", "attack")
    held = {"held": "abcde", "query": another}
    ruling = ("no", "no", "yes")
    return answered("D", ["abcd", "ad", "a"], ["ae", "a", "e"], ruling, **held)


def test_the_retrys_sheets_hold_the_new_cards_and_queries_beside_old_ones(whole, again):
    files, _, _ = whole
    cards, queries = baseline.to_mark(RECORD, files, again)
    assert {question: len(those) for question, those in cards.items()} == {
        "meaning-01": 2,
        "mixed-01": 2,
    }
    assert "d" in cards["meaning-01"] and set(cards["meaning-01"]) < set("abcdn")
    assert "e" in cards["mixed-01"] and set(cards["mixed-01"]) < set("aef")
    # In the order of a sheet, which shows nothing of which is new.
    for question, those in cards.items():
        assert those == in_no_order(those, lambda card, question=question: f"{question}|{card}")
    attack = QUERY.replace("haste", "attack")
    everything = {(q, query) for q in ("meaning-01", "mixed-01") for query in (QUERY, attack)}
    assert set(queries) == everything and len(queries) == 4
    # What was named before is not marked again where nothing new stands beside it.
    assert baseline.to_mark(RECORD, files, files["D"]) == ({}, [])


def second_marks(cards, queries, said):
    """The marks on the retry's sheets, each y but for those given a mark."""
    return {
        "questions": [
            {
                "id": question,
                "made_under": entry(question=question)["made_under"],
                "cards": [
                    {"id": card, "name": f"Card {card}", "mark": said.get((question, card), "y")}
                    | ({"fact": card != "f"} if question == "mixed-01" else {})
                    for card in those
                ],
            }
            for question, those in cards.items()
        ],
        "queries": [
            {
                "question": question,
                "query": contenders.words_hash(query),
                "mark": said.get((question, query), "y"),
            }
            for question, query in queries
        ],
    }


def test_the_first_mark_stands_where_a_card_was_marked_twice(whole, again):
    files, _, first = whole
    cards, queries = baseline.to_mark(RECORD, files, again)
    [old] = [card for card in cards["meaning-01"] if card != "d"]
    [other] = [card for card in cards["mixed-01"] if card != "e"]
    turned = "n" if old != "n" else "y"
    other_mark = {"a": "y", "f": "y"}[other]
    # The old card of the first question gets the other mark this time. The query that was marked
    # n for the second question stays n, and the one for the first is turned.
    said = {("meaning-01", old): turned, ("mixed-01", other): other_mark}
    said |= {("mixed-01", QUERY): "n", ("meaning-01", QUERY): "n"}
    second = second_marks(cards, queries, said)
    assert baseline.unfit(RECORD, cards, queries, second) == []
    kept = copy.deepcopy(first)
    both = baseline.together(first, second)
    assert first == kept  # and the marks on record are not touched by it
    assert both["marked_twice"] == {
        "cards": 2,
        "cards_the_same": 1,
        "queries": 2,
        "queries_the_same": 1,
    }
    for entry_now, entry_then, new in zip(
        both["questions"], first["questions"], ("d", "e"), strict=True
    ):
        assert entry_now["cards"][:-1] == entry_then["cards"]
        assert entry_now["cards"][-1]["id"] == new and entry_now["cards"][-1]["mark"] == "y"
    assert both["queries"][: len(first["queries"])] == first["queries"]
    attack = contenders.words_hash(QUERY.replace("haste", "attack"))
    assert [one["query"] for one in both["queries"][len(first["queries"]) :]] == [attack] * 2


def test_how_often_the_two_lots_of_marks_say_the_same():
    def lot(cards, queries):
        return {
            "questions": [{"id": "q", "cards": [{"id": c, "mark": m} for c, m in cards.items()]}],
            "queries": [{"question": "q", "query": c, "mark": m} for c, m in queries.items()],
        }

    first = lot(dict(zip("abcde", "ynyny", strict=True)), dict(zip("stuvw", "yynny", strict=True)))
    second = lot({"a": "y", "b": "n", "c": "n", "x": "y"}, dict(zip("stuvz", "yynyn", strict=True)))
    assert baseline.together(first, second)["marked_twice"] == {
        "cards": 3,
        "cards_the_same": 2,
        "queries": 4,
        "queries_the_same": 3,
    }


def test_the_new_wording_is_kept_only_if_all_three_rules_hold():
    def kept(rounds, was, now, same, twice):
        said = baseline.keeps(
            {"both": {"f1": was}},
            {"both": {"f1": now}, "ruling": {"right_by_round": rounds}},
            20,
            {"cards": twice, "cards_the_same": same},
        )
        assert list(said) == [
            "D has at least 15 of the 20 rulings right on average",
            "its F1 on Meaning and Mixed is no lower than before",
            "at least 90% of the cards marked twice got the same mark",
        ]
        return list(said.values())

    assert kept([15, 15, 15], 0.6385, 0.6385, 9, 10) == [True, True, True]
    assert kept([15, 15, 14], 0.6385, 0.7, 10, 10) == [False, True, True]
    assert kept([16, 14, 15], 0.6385, 0.6384, 10, 10) == [True, False, True]
    assert kept([20, 20, 20], 0.6385, 0.7, 899, 1000) == [True, True, False]
    assert kept([20, 20, 20], 0.6385, 0.7, 0, 0) == [True, True, True]  # nothing was new


def test_the_retry_scores_d_before_and_after_against_the_same_cards(whole, again, monkeypatch):
    monkeypatch.setattr(baseline, "LEAST_RULINGS", 0.66)
    files, both, first = whole
    second = second_marks(*baseline.to_mark(RECORD, files, again), {("meaning-01", "n"): "n"})
    found = baseline.retried(RECORD, files, again, both, first, second)
    assert list(found["contenders"]) == ["C", "D", "D again"] == list(found["answers"])
    c, d, now = found["contenders"].values()
    # a, b, c and d count for the first question now, and a and e for the second. So what D named
    # first, ab, a and an, has F1 2/3, 2/5 and 1/3, and a, nothing and a have 2/3, 0 and 2/3.
    assert d["meaning"]["f1_by_round"] == [0.6667, 0.4, 0.3333]
    assert d["mixed"]["f1_by_round"] == [0.6667, 0.0, 0.6667]
    # The second time abcd, ad and a have 1, 2/3 and 2/5, and ae, a and e have 1, 2/3 and 2/3.
    assert now["meaning"]["f1_by_round"] == [1.0, 0.6667, 0.4]
    assert now["mixed"]["f1_by_round"] == [1.0, 0.6667, 0.6667]
    assert c["meaning"]["f1_by_round"] == [0.8571] * 3  # abc, of four
    # Of the agreed cards, abd and ae: ab and a, then a, then a and a. Then abd and ae, ad and a,
    # and a and e.
    assert (d["agreed_by_round"], now["agreed_by_round"]) == ([3, 1, 2], [5, 3, 2])
    assert (d["settings"], now["settings"]) == ("DDDD", "DDDD")
    assert found["marks"]["cards"] == 8 and found["marks"]["count"] == 6
    assert found["marks"]["marked_twice"]["cards"] == 2
    assert list(found["why_d_missed"]) == ["D", "D again"]

    # Its rulings were right in two rounds of three.
    assert now["ruling"]["right_by_round"] == [1, 1, 0]
    assert found["kept_if"] == baseline.keeps(d, now, 1, {"cards": 2, "cards_the_same": 2})
    assert found["the_new_wording_is_kept"] is all(found["kept_if"].values()) is True
    assert (
        found["bars"]
        == baseline.result(RECORD, {"D": again}, both, baseline.together(first, second))["bars"]
    )


def test_the_verdict_comes_from_the_answers_that_stand(whole, again, monkeypatch):
    """The first result calls for links here, by its own marks. The second one doesn't."""
    files, both, first = whole
    second = second_marks(*baseline.to_mark(RECORD, files, again), {})
    monkeypatch.setattr(baseline, "UNDER", 0.7)
    monkeypatch.setattr(baseline, "LEAST_AGREED", 0)

    def verdict(least, alike=0):
        monkeypatch.setattr(baseline, "LEAST_RULINGS", least)
        monkeypatch.setattr(baseline, "LEAST_ALIKE", alike)
        found = baseline.retried(RECORD, files, again, both, first, second)
        return list(found["bars"].values()), found["links_are_called_for"]

    # The second answers have F1 0.7333 on average, over the bar of this test.
    assert baseline.result(RECORD, files, both, first)["links_are_called_for"] is True
    bars, calls = verdict(0)
    assert (bars[0], calls) == (False, False)
    assert verdict(15) == (bars, True)
    assert verdict(0, alike=101) == (bars, True)
    # Then the marks made for it count for nothing either. By the first ones alone the first
    # answers have F1 0.6167, and by both lots 0.4556, which would call for links here.
    monkeypatch.setattr(baseline, "UNDER", 0.6)
    assert verdict(15) == (bars, False)
    everyones = baseline.together(first, second)
    assert baseline.result(RECORD, files, both, everyones)["links_are_called_for"] is True
