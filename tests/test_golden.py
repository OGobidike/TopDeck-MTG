"""The golden questions: the templates as written, the record of their true answers, and
the engine that fills them, tested on the invented cards."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import psycopg
import pytest

from topdeck import golden
from topdeck.golden import Library, Template
from topdeck.snapshot import SNAPSHOT_DATE

MEANINGS = {
    "as_of": "As of {snapshot}.",
    "counted": "Only cards that count.",
    "ties": "Ties are all the answer.",
}
TIE_RULE = "When several tie for the top, every one of them is the answer."


def template(**changes) -> Template:
    base = {
        "id": "filter-x",
        "type": "filter",
        "text": "Which {colour} creatures cost {mana_value} or less?",
        "answer": "cards",
        "words": ("colour: among the card's colours",),
        "slots": {"colour": "colour", "mana_value": "mana_value"},
        "thresholds": {"mana_value": "or less"},
        "query": (
            "SELECT cards.card_id, cards.name FROM cards JOIN card_colour "
            "ON card_colour.card_id = cards.card_id AND card_colour.colour = %(colour)s "
            "WHERE cards.mana_value <= %(mana_value)s"
        ),
    }
    return Template(**(base | changes))


def faults(*templates: Template) -> list[str]:
    return golden.problems(Library(list(templates), dict(MEANINGS)))


# ------------------------------------------------------------------ the templates as written


@pytest.fixture(scope="module")
def library() -> Library:
    return golden.load(Path(__file__).parent.parent / golden.TEMPLATES)


def test_the_templates_as_written_have_no_problems(library):
    assert golden.problems(library) == []


def test_each_type_has_twelve_templates_and_every_filter_has_a_none_twin(library):
    for kind in golden.TYPES:
        assert sum(t.type == kind for t in library.templates) == golden.TEMPLATES_PER_TYPE
    twins = sorted(t.twin for t in library.templates if t.type == "none")
    assert twins == sorted(t.id for t in library.templates if t.type == "filter")


def test_no_proving_query_names_a_community_table(library):
    for each in library.templates:
        if each.type != "none":
            assert golden.tables_read(each.query) <= golden.ALLOWED_TABLES, each.id


def test_every_template_writes_out_its_words_in_full(library):
    for each in library.templates:
        words = golden.words_of(library, each)
        assert words[0] == (
            f"Every fact is as of the card files of {SNAPSHOT_DATE}: what was printed, and "
            "what was legal or banned, is what those files say. A printing in them counts "
            "even when its release date is later than that day."
        )
        assert words[1] == library.meanings["counted"]
        for word in words:
            for pointer in ("header", ".toml", "this file", "as filter-", "pins them", "pins it"):
                assert pointer not in word.lower(), (each.id, word)
            assert "{snapshot}" not in word
        assert (TIE_RULE in words) == (each.type == "best_of"), each.id


def test_a_none_template_has_its_twins_words_and_says_the_answer_is_none(library):
    by_id = library.by_id()
    for each in library.templates:
        if each.type == "none":
            twin_words = golden.words_of(library, by_id[each.twin])
            words = golden.words_of(library, each)
            assert words[: len(twin_words)] == twin_words
            assert words[-1] == "The answer is none: no card matches."


def test_every_keyword_template_keeps_to_cards_whose_keywords_are_their_own(library):
    for each in library.templates:
        if "card_keyword" in golden.tables_read(each.query):
            assert golden.keeps_to_one_face(each.query), each.id
            assert "keyword_faces" in each.shared, each.id


def test_the_shared_words_pin_printings_promos_split_cards_and_the_date(library):
    meanings = library.meanings
    assert "showcase or borderless version is a printing" in meanings["printing"]
    assert "Promo sets are sets of their own, and their dates count" in meanings["promo_sets"]
    assert "mana value is the total of both halves' costs" in meanings["front_face"]
    assert "power and toughness are its front face's" in meanings["front_face"]
    assert "{snapshot}" in meanings["as_of"]
    assert "release date is later than that day" in meanings["as_of"]
    # Cards found only in joke sets or Planechase decks: left out by the census, and said.
    assert "only in joke sets such as Unfinity" in meanings["counted"]
    assert "Planechase and Archenemy decks" in meanings["printing"]
    assert "a melded card's is the total of its two halves' costs" in meanings["mana_value"]
    # A joint credit is a name of its own, as the graph keeps it, and never asked about.
    assert "counts for neither person" in meanings["illustrated"]
    assert "never a joint credit" in meanings["artist"]
    assert "position(' & ' IN artists.name) = 0" in golden.DOMAINS["artist"]
    for each in library.templates:
        assert "alone or with others" not in " ".join(golden.words_of(library, each))


def test_the_mirrored_templates_share_a_family(library):
    families = golden.family_of(library)
    for one, other in (
        ("filter-02", "count-01"),
        ("filter-12", "count-07"),
        ("filter-09", "count-11"),
        ("filter-05", "best_of-03"),
        ("multi_step-06", "best_of-07"),
        ("best_of-06", "best_of-12"),
        ("best_of-02", "best_of-12"),
        ("filter-07", "count-10"),
    ):
        assert families[one] == families[other], (one, other)
    for each in library.templates:
        if each.type == "none":
            assert families[each.id] == families[each.twin]


def test_half_of_each_type_is_held_back_and_a_family_never_splits(library):
    sides = golden.split(library)
    for kind in golden.TYPES:
        kept = [sides[t.id] for t in library.templates if t.type == kind]
        assert kept.count("tuning") == kept.count("held_back") == golden.TEMPLATES_PER_TYPE // 2
    by_family: dict[str, set[str]] = {}
    for template_id, family in golden.family_of(library).items():
        by_family.setdefault(family, set()).add(sides[template_id])
    assert all(len(found) == 1 for found in by_family.values())
    assert golden.split(golden.load(Path(__file__).parent.parent / golden.TEMPLATES)) == sides


def lookups(*families: str | None) -> Library:
    return Library(
        [
            template(id=f"lookup-{n}", type="lookup", family=family)
            for n, family in enumerate(families, start=1)
        ],
        dict(MEANINGS),
    )


def test_the_split_moves_whole_families_and_refuses_one_it_cannot_halve():
    sides = golden.split(lookups("pair", "pair", None, None))
    assert sides["lookup-1"] == sides["lookup-2"]
    assert sides["lookup-3"] == sides["lookup-4"] != sides["lookup-1"]
    with pytest.raises(golden.NoSplit):
        golden.split(lookups("three", "three", "three", None))


# ------------------------------------------------------------------ what the written check refuses


def test_a_query_that_names_a_community_table_is_refused():
    bad = template(query=template().query.replace("card_colour", "card_oracle_tag"))
    assert any("community tables" in fault for fault in faults(bad))


def test_a_query_that_names_a_table_outside_the_graph_is_refused():
    bad = template(query=template().query + " AND EXISTS (SELECT 1 FROM pg_user)")
    assert any("outside the graph" in fault for fault in faults(bad))


def test_a_query_that_reads_the_rulings_must_keep_to_the_official_ones():
    bad = template(query=template().query + " AND EXISTS (SELECT 1 FROM rulings)")
    assert any("official ones" in fault for fault in faults(bad))
    good = template(
        query=template().query
        + " AND EXISTS (SELECT 1 FROM rulings WHERE rulings.method = 'given')"
    )
    assert not any("official ones" in fault for fault in faults(good))


def test_a_query_that_reads_keywords_must_leave_out_cards_with_another_face():
    query = template().query + (
        " AND EXISTS (SELECT 1 FROM card_keyword WHERE card_keyword.card_id = cards.card_id)"
    )
    assert any("another face" in f for f in faults(template(query=query)))
    kept = template(query=query + " AND " + golden.ONE_FACE_KEYWORDS, shared=("keyword_faces",))
    found = golden.problems(Library([kept], MEANINGS | {"keyword_faces": "x"}))
    assert not any("another face" in f or "keyword_faces" in f for f in found)


KEYWORD_QUERY = (
    "SELECT cards.card_id, cards.name FROM cards JOIN card_colour "
    "ON card_colour.card_id = cards.card_id AND card_colour.colour = %(colour)s "
    "JOIN card_keyword ON card_keyword.card_id = cards.card_id "
    "WHERE cards.mana_value <= %(mana_value)s"
)
KEYWORD_DODGES = {
    "kept to one face only in a comment": f"{KEYWORD_QUERY}\n  -- AND {golden.ONE_FACE_KEYWORDS}",
    "kept to one face only in a block comment": (
        f"{KEYWORD_QUERY} /* AND {golden.ONE_FACE_KEYWORDS} */"
    ),
    "kept to one face or always true": f"{KEYWORD_QUERY} AND (true OR {golden.ONE_FACE_KEYWORDS})",
    "kept to one face or some other way": (
        f"{KEYWORD_QUERY} AND (cards.mana_value > 100 OR {golden.ONE_FACE_KEYWORDS})"
    ),
}


@pytest.mark.parametrize("how", sorted(KEYWORD_DODGES))
def test_the_written_check_wants_the_one_face_rule_as_a_part_of_the_where(how):
    sneaky = template(query=KEYWORD_DODGES[how], shared=("keyword_faces",))
    found = golden.problems(Library([sneaky], MEANINGS | {"keyword_faces": "x"}))
    assert any("another face" in f for f in found)
    kept = template(
        query=f"{KEYWORD_QUERY} AND {golden.ONE_FACE_KEYWORDS}", shared=("keyword_faces",)
    )
    found = golden.problems(Library([kept], MEANINGS | {"keyword_faces": "x"}))
    assert not any("another face" in f for f in found)


def test_a_template_that_dates_a_first_printing_must_share_what_a_printing_is():
    meanings = MEANINGS | {name: "x" for name in (*golden.FIRST_PRINTED, "printing")}
    query = template().query + " AND cards.first_printed < '2000-01-01'"
    for shared in ((), ("first_printed",)):
        found = golden.problems(Library([template(query=query, shared=shared)], meanings))
        assert any("'printing'" in f for f in found), shared
    found = golden.problems(Library([template(query=query)], meanings))
    assert any("without sharing what that means" in f for f in found)
    for name in golden.FIRST_PRINTED:
        alone = template(shared=(name,))
        assert any("'printing'" in f for f in golden.problems(Library([alone], meanings)))
    kept = template(query=query, shared=("first_printed", "printing"))
    assert not any("first printing" in f for f in golden.problems(Library([kept], meanings)))


def test_every_template_that_dates_a_first_printing_shares_what_a_printing_is(library):
    dated = [t for t in library.templates if set(golden.FIRST_PRINTED) & set(t.shared)]
    assert len(dated) >= 10
    assert all("printing" in t.shared for t in dated)


def test_blanks_slots_and_query_parameters_must_agree():
    assert any("blanks and its slots" in f for f in faults(template(text="Which creatures?")))
    unused = template(query="SELECT cards.card_id, cards.name FROM cards")
    assert any("never uses colour" in f for f in faults(unused))
    stray = template(query=template().query + " AND cards.name = %(name)s")
    assert any("its query uses ['name']" in f for f in faults(stray))
    unknown = template(slots={"colour": "colour", "mana_value": "no_such_domain"})
    assert any("not a domain" in f for f in faults(unknown))


def test_a_template_that_says_nothing_about_its_words_is_refused():
    assert any("what its words mean" in f for f in faults(template(words=())))


def test_a_shared_meaning_must_be_written_once():
    assert any("not written" in f for f in faults(template(shared=("no_such",))))
    twice = Library([template()], dict(MEANINGS), repeated=["colour"])
    assert any("written twice" in f for f in golden.problems(twice))
    missing = golden.problems(Library([template()], {}))
    assert any("'as_of'" in f for f in missing) and any("'ties'" in f for f in missing)


def test_a_none_template_must_twin_a_filter_once_and_change_one_of_its_blanks():
    filt = template()
    count = template(id="count-x", type="count", answer="count")
    assert any(
        "not a Filter template" in f
        for f in faults(
            filt,
            count,
            template(id="none-x", type="none", twin="count-x", change="colour", text="", query=""),
        )
    )
    assert any(
        "not a blank" in f
        for f in faults(
            filt,
            template(id="none-x", type="none", twin="filter-x", change="power", text="", query=""),
        )
    )
    twice = [
        template(id=f"none-{n}", type="none", twin="filter-x", change="colour", text="", query="")
        for n in (1, 2)
    ]
    assert any("already has a None twin" in f for f in faults(filt, *twice))
    assert any("has no None twin" in f for f in faults(filt))
    own = template(
        id="none-x", type="none", twin="filter-x", change="colour", family="mine", query=""
    )
    assert any("takes its twin's family" in f for f in faults(filt, own))


def test_the_tables_a_query_names_leave_out_the_names_its_own_with_gives():
    query = (
        "WITH matches AS (SELECT card_id FROM cards), more AS (SELECT 1 FROM sets) "
        "SELECT * FROM matches JOIN printings USING (card_id) WHERE x IN (SELECT 1 FROM more)"
    )
    assert golden.tables_read(query) == {"cards", "sets", "printings"}


def test_words_inside_a_string_are_not_read_as_tables():
    pattern = "SELECT cards.name FROM cards WHERE cards.rules_text ~* 'protection from everything'"
    assert golden.tables_read(pattern) == {"cards"}
    doubled = "SELECT 1 FROM cards WHERE cards.name = 'it''s from sets' AND true"
    assert golden.tables_read(doubled) == {"cards"}
    escaped = "SELECT E'it\\'s from sets' FROM cards"
    assert golden.tables_read(escaped) == {"cards"}
    assert golden.tables_read("SELECT $$from sets$$ FROM cards") == {"cards"}


def test_a_quote_mark_in_a_comment_or_a_quoted_name_hides_no_table():
    # Each quote mark below would open a string that swallows the community table after
    # it, if comments and quoted names were not set aside first.
    for query in (
        "-- the card's own text\nSELECT 1 FROM cards JOIN card_oracle_tag ON true WHERE x = 'y'",
        "SELECT 1 FROM cards /* it's */ JOIN card_oracle_tag ON true WHERE x = 'y'",
        "SELECT 1 FROM \"it's\" JOIN card_oracle_tag ON true WHERE x = 'y'",
    ):
        assert "card_oracle_tag" in golden.tables_read(query), query
    # A table named only in a comment is still read: the check errs toward refusing.
    assert "art_tags" in golden.tables_read("SELECT 1 FROM cards -- FROM art_tags")


def test_a_condition_splits_into_its_top_level_parts():
    assert golden.conjuncts("(rulings.method = 'given'::text)") == [
        "rulings.method = 'given'::text"
    ]
    assert golden.conjuncts("((a = 'x AND y'::text) AND (b OR c))") == [
        "a = 'x AND y'::text",
        "b OR c",
    ]
    either = "(method = 'given'::text) OR (method = 'wotc'::text)"
    assert golden.conjuncts(f"({either})") == [either]


# ------------------------------------------------------------------ what makes a fair question


def test_a_list_answer_must_hold_one_to_twenty_five_items():
    rows = [(f"id-{n:02d}", f"Card {n:02d}") for n in range(golden.LIST_MAX + 1)]
    assert golden.answer_of("cards", []) is None
    assert golden.answer_of("cards", rows[:1])["cards"] == [{"id": "id-00", "name": "Card 00"}]
    assert len(golden.answer_of("cards", rows[: golden.LIST_MAX])["cards"]) == golden.LIST_MAX
    assert golden.answer_of("cards", rows) is None


def test_a_count_must_be_at_least_one_and_a_card_text_question_names_one_card():
    assert golden.answer_of("count", [(0,)]) is None
    assert golden.answer_of("count", [(7,)]) == {"kind": "count", "count": 7}
    assert golden.answer_of("card_text", [("a", "A"), ("b", "B")]) is None
    assert golden.answer_of("card_text", [("a", "A")]) == {
        "kind": "card_text",
        "card": {"id": "a", "name": "A"},
    }


def test_a_best_of_answer_must_rank_some_candidate_below_the_top():
    assert golden.best_of_answer("cards", [("a", "A", 1)]) is None
    assert golden.best_of_answer("cards", [("a", "A", 2), ("b", "B", 2)]) is None
    assert golden.best_of_answer("cards", [("a", "A", 3), ("b", "B", 3)])["cards"] == [
        {"id": "a", "name": "A"},
        {"id": "b", "name": "B"},
    ]
    assert golden.best_of_answer("artists", [("Ann", 2)]) == {
        "kind": "artists",
        "artists": ["Ann"],
    }
    assert golden.best_of_answer("cards", []) is None


def test_a_best_of_answer_with_more_than_five_tied_at_the_top_is_refused():
    rows = [(f"id-{n}", f"Card {n}", 9) for n in range(golden.TIE_MAX + 1)]
    assert golden.TIE_MAX == 5
    assert golden.best_of_answer("cards", rows) is None
    assert len(golden.best_of_answer("cards", rows[: golden.TIE_MAX])["cards"]) == golden.TIE_MAX


def test_a_threshold_blank_must_cut_at_least_one_card():
    # White creatures here cost 1, 2 and 5, so "costs 5 or less" or "6 or less" cut none.
    def prove(filling):
        return [(f"w{c}", f"White {c}") for c in (1, 2, 5) if c <= filling["mana_value"]]

    each = template()
    assert golden.cuts(each, prove, {"colour": "W", "mana_value": 2})
    assert not golden.cuts(each, prove, {"colour": "W", "mana_value": 5})
    assert not golden.cuts(each, prove, {"colour": "W", "mana_value": 6})
    # A Best-of ranking is compared by its top alone: the pool may grow, the top not.
    best = template(type="best_of", answer="cards")
    top = [("a", "A")]

    def ranking(filling):
        return [(*row, 3 if filling["mana_value"] < 9 else 7) for row in top]

    assert not golden.cuts(best, ranking, {"colour": "W", "mana_value": 2})


def test_the_thresholds_a_template_names_are_the_ones_its_text_says():
    assert not any("thresholds" in f for f in faults(template()))
    assert any("thresholds should be" in f for f in faults(template(thresholds={})))
    wrong = template(thresholds={"mana_value": "or more"})
    assert any("thresholds should be" in f for f in faults(wrong))


def test_no_value_of_a_blank_sits_in_more_than_two_kept_fillings():
    kept = [{"raw": {"colour": "W", "mana_value": n}} for n in (1, 2)]
    assert golden.SAME_VALUE_MAX == 2
    assert golden.crowded({"colour": "W", "mana_value": 3}, kept)
    assert not golden.crowded({"colour": "R", "mana_value": 3}, kept)
    assert not golden.crowded({"colour": "W", "mana_value": 3}, kept[:1])


def test_a_none_template_widens_only_to_the_wider_range_of_its_own_blank():
    filt = template()
    good = template(
        id="none-x",
        type="none",
        twin="filter-x",
        change="mana_value",
        within="any_mana_value",
        text="",
        query="",
    )
    assert not any("wider range" in f for f in faults(filt, good))
    bad = replace(good, within="any_power")
    assert any("'any_power' is not the wider range of 'mana_value'" in f for f in faults(filt, bad))


def test_repeated_rows_count_once_and_answers_come_sorted():
    rows = [("b", "Zebra"), ("a", "Aardvark"), ("b", "Zebra")]
    assert [c["name"] for c in golden.answer_of("cards", rows)["cards"]] == ["Aardvark", "Zebra"]
    assert golden.answer_of("artists", [("Kev",), ("Ann",), ("Kev",)])["artists"] == ["Ann", "Kev"]


def test_two_blanks_from_one_domain_are_asked_once_in_the_domains_own_order():
    pair = template(slots={"one": "mana_value", "other": "mana_value"}, text="{one} and {other}")
    values = {"mana_value": [(n, str(n)) for n in (2, 10, 3)]}
    assert golden.allowed(pair, {"one": 2, "other": 10}, values)
    assert golden.allowed(pair, {"one": 10, "other": 3}, values)
    assert not golden.allowed(pair, {"one": 3, "other": 10}, values)
    assert not golden.allowed(pair, {"one": 2, "other": 2}, values)


def test_the_draw_comes_out_the_same_both_ways_and_never_repeats(monkeypatch):
    values = {
        "colour": [(code, code) for code in "WUBRG"],
        "mana_value": [(n, str(n)) for n in range(8)],
    }
    whole = list(golden.fillings_in_order(template(), values))
    assert whole == list(golden.fillings_in_order(template(), values))
    assert len(whole) == 40 and len({golden.key(f) for f in whole}) == 40
    monkeypatch.setattr(golden, "ALL_AT_ONCE", 1)
    drawn = list(golden.fillings_in_order(template(), values))
    assert drawn == list(golden.fillings_in_order(template(), values))
    assert sorted(map(golden.key, drawn)) == sorted(map(golden.key, whole))


# ------------------------------------------------------------------ a None value, worked by hand

NONE_VALUES = {
    "colour": [("W", "white"), ("R", "red")],
    "mana_value": [(n, str(n)) for n in (1, 2, 3)],
    "any_mana_value": [(n, str(n)) for n in range(10)],
}


def none_for(cards: set[tuple[str, int]], within: str | None = None, taken=frozenset()):
    """The None value for "Which white creatures have a mana value of exactly 2?" in a
    world holding only these (colour, mana value) cards."""
    twin = template(slots={"colour": "colour", "mana_value": "mana_value"})
    none = template(id="none-x", type="none", twin="filter-x", change="mana_value", within=within)

    def empty(filling):
        return (filling["colour"], filling["mana_value"]) not in cards

    raw = {"colour": "W", "mana_value": 2}
    return golden.none_filling(empty, none, twin, raw, NONE_VALUES, taken)


def test_a_none_value_must_leave_every_other_blank_able_to_match():
    # White 1 is empty, and red 1 or white 2 would match: the emptiness comes from the
    # blanks together.
    # White 3 is empty too, but no card of any colour has 3, so it is never chosen.
    assert none_for({("W", 2), ("R", 1)}) == ({"colour": "W", "mana_value": 1}, "mana_value")
    assert none_for({("W", 2), ("R", 2)}) is None


def test_a_none_filling_already_taken_is_never_chosen_again():
    # White 1 and white 3 are both fair: red 1 and red 3 match, and so does white 2.
    cards = {("W", 2), ("R", 1), ("R", 3)}
    first, _ = none_for(cards)
    second, _ = none_for(cards, taken={golden.key(first)})
    assert {first["mana_value"], second["mana_value"]} == {1, 3}
    assert none_for(cards, taken={golden.key(first), golden.key(second)}) is None


def test_the_wider_range_is_tried_only_when_no_ordinary_value_works():
    cards = {("W", 2), ("R", 1), ("R", 8)}
    assert none_for(cards, "any_mana_value") == ({"colour": "W", "mana_value": 1}, "mana_value")
    cards = {("W", 2), ("R", 2), ("R", 8)}
    assert none_for(cards) is None
    assert none_for(cards, "any_mana_value") == (
        {"colour": "W", "mana_value": 8},
        "any_mana_value",
    )


# ------------------------------------------------------------------ the record


@pytest.fixture(scope="module")
def record() -> dict:
    return json.loads((Path(__file__).parent.parent / "results/golden.json").read_text())


def test_the_record_holds_four_questions_for_every_template(record, library):
    assert len(record["questions"]) == len(library.templates) * golden.FILLINGS == 288
    by_template = {}
    for question in record["questions"]:
        by_template.setdefault(question["template"], []).append(question["id"])
    for each in library.templates:
        assert by_template[each.id] == [f"{each.id}-{n}" for n in range(1, golden.FILLINGS + 1)]


def test_the_records_templates_are_the_ones_on_disk(record, library):
    assert record["templates"] == golden.summary(library)
    assert record["seed"] == golden.SEED
    assert record["snapshot"] == SNAPSHOT_DATE
    assert record["fillings_per_template"] == golden.FILLINGS
    assert record["list_max"] == golden.LIST_MAX
    by_id = library.by_id()
    for entry in record["templates"]:
        proving = by_id[entry.get("twin", entry["id"])]
        assert entry["query_sha256"] == hashlib.sha256(proving.query.encode()).hexdigest()


def test_every_question_sits_on_its_templates_side(record, library):
    sides = golden.split(library)
    for question in record["questions"]:
        assert question["split"] == sides[question["template"]]
    for kind, side in golden.tally(record).items():
        assert side == {"tuning": 24, "held_back": 24}, kind


def test_the_held_back_questions_are_sealed_by_their_hashes(record):
    held = [q for q in record["questions"] if q["split"] == "held_back"]
    assert len(held) == 144
    for question in held:
        assert set(question) == {"id", "template", "type", "split"}
    assert len(record["held_back_sha256"]) == 64
    for question in record["questions"]:
        if question["split"] == "tuning":
            assert {"text", "filling", "answer"} <= set(question)


def test_every_tuning_answer_is_a_fair_one(record):
    answers: dict[str, list] = {}
    for question in record["questions"]:
        if question["split"] != "tuning":
            continue
        answer = question["answer"]
        if answer["kind"] in golden.LISTS:
            items = answer[answer["kind"]]
            assert 1 <= len(items) <= golden.LIST_MAX, question["id"]
        if answer["kind"] == "count":
            assert answer["count"] >= 1, question["id"]
        if question["type"] == "best_of":
            assert len(answer[answer["kind"]]) <= golden.TIE_MAX, question["id"]
        assert (answer["kind"] == "none") == (question["type"] == "none"), question["id"]
        answers.setdefault(question["template"], []).append(answer)
    for template_id, given in answers.items():
        if not template_id.startswith("none"):
            assert all(a != b for n, a in enumerate(given) for b in given[n + 1 :]), template_id


def test_no_value_of_a_blank_is_used_more_than_twice_in_a_tuning_template(record):
    used: dict[tuple[str, str, str], int] = {}
    for question in record["questions"]:
        if question["split"] == "tuning" and question["type"] != "none":
            for slot, value in question["filling"].items():
                place = (question["template"], slot, json.dumps(value))
                used[place] = used.get(place, 0) + 1
    assert used and max(used.values()) <= golden.SAME_VALUE_MAX


def test_each_tuning_none_question_is_its_twin_with_one_blank_changed(record, library):
    questions = {q["id"]: q for q in record["questions"]}
    by_id = library.by_id()
    for question in record["questions"]:
        if question["type"] != "none" or question["split"] != "tuning":
            continue
        twin = questions[question["twin"]]
        template_of = by_id[question["template"]]
        assert twin["template"] == template_of.twin
        assert twin["id"].rsplit("-", 1)[1] == question["id"].rsplit("-", 1)[1]
        changed = {k for k in twin["filling"] if twin["filling"][k] != question["filling"][k]}
        assert changed == {template_of.change}, question["id"]


def test_the_record_keeps_no_rules_text(record):
    for question in record["questions"]:
        if question.get("answer", {}).get("kind") == "card_text":
            assert set(question["answer"]["card"]) == {"id", "name"}
    assert "rules_text" not in json.dumps(record)


# ------------------------------------------------------------------ the engine on invented cards

SMALL = '''
[meanings]
as_of = "Every fact is as of the card files of {snapshot}."
counted = "Only cards that count are asked about or counted."
ties = "When several tie for the top, every one of them is the answer."
colour = "{colour}: that colour is among the card's colours."

[[template]]
id = "lookup-t"
type = "lookup"
text = "What does {card} do?"
answer = "card_text"
words = ["do: its rules text"]
slots = { card = "card" }
query = "SELECT card_id, name FROM cards WHERE card_id = %(card)s AND rules_text <> ''"

[[template]]
id = "filter-t"
type = "filter"
text = "Which {colour} creatures cost {mana_value} or less?"
answer = "cards"
shared = ["colour"]
slots = { colour = "colour", mana_value = "mana_value" }
thresholds = { mana_value = "or less" }
query = """
SELECT cards.card_id, cards.name FROM cards
JOIN card_colour ON card_colour.card_id = cards.card_id AND card_colour.colour = %(colour)s
JOIN card_type ON card_type.card_id = cards.card_id AND card_type.type = 'Creature'
WHERE cards.mana_value <= %(mana_value)s
"""

[[template]]
id = "count-t"
type = "count"
text = "How many {colour} creatures are there?"
answer = "count"
shared = ["colour"]
slots = { colour = "any_colour" }
query = """
SELECT count(*) FROM card_colour
JOIN card_type ON card_type.card_id = card_colour.card_id AND card_type.type = 'Creature'
WHERE card_colour.colour = %(colour)s
"""

[[template]]
id = "best_of-t"
type = "best_of"
text = "Which {colour} creature has the highest power?"
answer = "cards"
words = ["power: whole numbers only"]
slots = { colour = "any_colour" }
query = """
WITH matches AS (
    SELECT cards.card_id, cards.name, cards.power_number FROM cards
    JOIN card_colour ON card_colour.card_id = cards.card_id AND card_colour.colour = %(colour)s
    JOIN card_type ON card_type.card_id = cards.card_id AND card_type.type = 'Creature'
    WHERE cards.power_number IS NOT NULL
)
SELECT card_id, name, (SELECT count(*) FROM matches) FROM matches
WHERE power_number = (SELECT max(power_number) FROM matches)
"""

[[template]]
id = "multi_step-t"
type = "multi_step"
text = "Which artists have illustrated a printing of {card}?"
answer = "artists"
words = ["illustrated: credited on a real printing"]
slots = { card = "card" }
query = """
SELECT DISTINCT artists.name FROM artists
JOIN printing_artist ON printing_artist.artist_id = artists.artist_id
JOIN printings ON printings.printing_id = printing_artist.printing_id
WHERE printings.card_id = %(card)s
"""

[[template]]
id = "none-t"
type = "none"
twin = "filter-t"
change = "mana_value"
within = "any_mana_value"
words = ["The answer is none: no card matches."]
'''

SMALL_DOMAINS = {
    "colour": "SELECT code, code FROM colours WHERE code IN ('W', 'R') ORDER BY code",
    "any_colour": "SELECT 'W', 'W'",
    "mana_value": "SELECT 2, '2'",
    "any_mana_value": "SELECT n, n::text FROM generate_series(0, 3) AS n ORDER BY 1",
    "card": "SELECT card_id, name FROM cards WHERE name = 'Mossback Elder'",
}


@pytest.fixture
def small(tmp_path, monkeypatch) -> Library:
    """One template of each type, each blank held to so few values that every answer can
    be worked out by hand. With one template of a type, none is for tuning: all six are
    held back."""
    folder = tmp_path / "templates"
    folder.mkdir()
    (folder / "small.toml").write_text(SMALL)
    monkeypatch.setattr(golden, "TEMPLATES_PER_TYPE", 1)
    monkeypatch.setattr(golden, "FILLINGS", 1)
    monkeypatch.setattr(golden, "DOMAINS", dict(SMALL_DOMAINS))
    return golden.load(folder)


def test_a_set_of_another_size_is_checked_against_its_own(small, monkeypatch):
    monkeypatch.setattr(golden, "TEMPLATES_PER_TYPE", 12)
    assert "lookup has 1 templates, not 12" in golden.problems(small)
    assert golden.problems(small, 1) == []
    assert "lookup has 1 templates, not 2" in golden.problems(small, 2)


@pytest.mark.db
def test_a_set_may_name_the_side_of_each_template_itself(invented_graph, small, monkeypatch):
    connection, schema, _ = invented_graph
    monkeypatch.setattr(golden, "TEMPLATES_PER_TYPE", 12)
    sides = {template.id: "held_back" for template in small.templates} | {"count-t": "tuning"}
    built = golden.build(connection, small, schema, sides, 1)
    assert {q["template"]: q["split"] for q in built["questions"]} == sides
    assert {t["id"]: t["split"] for t in built["templates"]} == sides


def with_query(library: Library, template_id: str, query: str) -> Library:
    return Library(
        [replace(t, query=query) if t.id == template_id else t for t in library.templates],
        library.meanings,
    )


@pytest.mark.db
def test_each_true_answer_is_what_its_query_gives_on_the_invented_cards(invented_graph, small):
    connection, schema, _ = invented_graph
    built = golden.build(connection, small, schema)
    answers = {q["template"]: (q["text"], q["answer"]) for q in built["questions"]}

    assert answers["lookup-t"][1]["card"]["name"] == "Mossback Elder"
    # Red is never drawn: costing 2 or less cuts no red creature, and no change of its
    # cost leaves a None twin whose emptiness comes from the blanks together.
    text, answer = answers["filter-t"]
    assert text == "Which white creatures cost 2 or less?"
    assert [c["name"] for c in answer["cards"]] == [
        "Old Road Sentinel",
        "Village Lamplighter // Lamplit Horror",
    ]
    assert answers["count-t"][1] == {"kind": "count", "count": 3}
    # Two white creatures tie at power 2 and a third has power 1: both are the answer.
    assert [c["name"] for c in answers["best_of-t"][1]["cards"]] == [
        "Old Road Sentinel",
        "The Wandering Archivist",
    ]
    assert answers["multi_step-t"][1]["artists"] == ["Invented Artist", "Second Artist"]


@pytest.mark.db
def test_a_none_question_changes_one_blank_until_nothing_matches(invented_graph, small):
    connection, schema, _ = invented_graph
    built = golden.build(connection, small, schema)
    (none,) = [q for q in built["questions"] if q["type"] == "none"]
    # Costing 0 or less is empty for every colour, so 1 is chosen: a red creature costs 1,
    # and a white one costs 2.
    assert none["text"] == "Which white creatures cost 1 or less?"
    assert none["answer"] == {"kind": "none"}
    assert none["twin"] == "filter-t-1"
    assert none["filling"] == {"colour": "W", "mana_value": 1}


@pytest.mark.db
def test_the_same_graph_always_gives_the_same_questions(invented_graph, small):
    connection, schema, _ = invented_graph
    first = golden.build(connection, small, schema)
    assert golden.differences(golden.build(connection, small, schema), first) == []


@pytest.mark.db
def test_a_template_that_cannot_be_filled_fairly_is_refused(invented_graph, small, monkeypatch):
    connection, schema, _ = invented_graph
    monkeypatch.setattr(golden, "LIST_MAX", 1)
    with pytest.raises(golden.TooNarrow, match="filter-t gave only 0 fair fillings"):
        golden.build(connection, small, schema)


@pytest.mark.db
def test_a_best_of_question_ranking_one_card_is_refused(invented_graph, small):
    connection, schema, _ = invented_graph
    # Cinderpot Raider is the only red creature with a whole-number power.
    golden.DOMAINS["any_colour"] = "SELECT 'R', 'R'"
    with pytest.raises(golden.TooNarrow, match="best_of-t gave only 0 fair fillings"):
        golden.build(connection, small, schema)


@pytest.mark.db
def test_the_questions_of_a_template_have_different_answers(invented_graph, small, monkeypatch):
    connection, schema, _ = invented_graph
    monkeypatch.setattr(golden, "FILLINGS", 2)
    golden.DOMAINS["card"] = "SELECT card_id, name FROM cards ORDER BY card_id"
    same = Template(
        id="lookup-s",
        type="lookup",
        text="What is said of {card}?",
        answer="values",
        words=("said: the same of every card",),
        slots={"card": "card"},
        query="SELECT 'the same' WHERE %(card)s IS NOT NULL",
    )
    cut = Library([same, *(t for t in small.templates if t.type != "lookup")], small.meanings)
    with pytest.raises(golden.TooNarrow, match="lookup-s gave only 1 fair fillings of 2"):
        golden.build(connection, cut, schema)


BASE = """
SELECT cards.card_id, cards.name FROM cards
JOIN card_colour ON card_colour.card_id = cards.card_id AND card_colour.colour = %(colour)s
JOIN card_type ON card_type.card_id = cards.card_id AND card_type.type = 'Creature'
{extra_join}{extra_from}
WHERE cards.mana_value <= %(mana_value)s{extra_where}
"""


def bypass(prefix="", extra_from="", extra_join="", extra_where="") -> str:
    return prefix + BASE.format(
        extra_from=extra_from, extra_join=extra_join, extra_where=extra_where
    )


BYPASSES = {
    "a comma join": bypass(extra_from=", card_oracle_tag"),
    "a quoted name": bypass(
        extra_join='JOIN "card_oracle_tag" ON "card_oracle_tag".card_id = cards.card_id'
    ),
    "a comment for a space": bypass(
        extra_join="JOIN/**/card_oracle_tag ON card_oracle_tag.card_id = cards.card_id"
    ),
    "a WITH that borrows a table's name": bypass(
        prefix="WITH x AS (SELECT count(*) AS n FROM oracle_tags), oracle_tags AS (SELECT 1)",
        extra_where="\n  AND (SELECT n FROM x) >= 0",
    ),
    "the rulings by a comma, unfiltered": bypass(
        extra_from=", rulings", extra_where="\n  AND rulings.card_id = cards.card_id"
    ),
    "the rulings kept official only in a comment": bypass(
        extra_join="JOIN rulings ON rulings.card_id = cards.card_id -- AND rulings.method = 'given'"
    ),
    "the rulings kept official or not": bypass(
        extra_join="JOIN rulings ON rulings.card_id = cards.card_id"
        " AND (rulings.method = 'given' OR rulings.method = 'scryfall')"
    ),
    "the keywords by a comma, of every face": bypass(
        extra_from=", card_keyword", extra_where="\n  AND card_keyword.card_id = cards.card_id"
    ),
    "the keywords by a quoted name, of every face": bypass(
        extra_join='JOIN "card_keyword" ON "card_keyword".card_id = cards.card_id'
    ),
    "a table read whole as text": bypass(
        extra_where="\n  AND length(table_to_xml('card_oracle_tag', true, false, '')::text) > 0"
    ),
    "a query run from text built in pieces": bypass(
        extra_where="\n  AND length(query_to_xml('SELECT * FROM ' || 'oracle_tags', "
        "true, false, '')::text) > 0"
    ),
    "a text-search function that runs a query": bypass(
        extra_where="\n  AND EXISTS (SELECT ts_stat('SELECT to_tsvector(name) FR' || "
        "'OM oracle_tags'))"
    ),
    "a WITH that deletes": bypass(
        prefix="WITH gone AS (DELETE FROM card_colour WHERE colour = 'U' RETURNING 1)",
        extra_where="\n  AND (SELECT count(*) FROM gone) >= 0",
    ),
}


@pytest.mark.db
@pytest.mark.parametrize("how", sorted(BYPASSES))
def test_the_planner_refuses_every_way_round_the_written_check(invented_graph, small, how):
    connection, schema, _ = invented_graph
    sneaky = with_query(small, "filter-t", BYPASSES[how])
    assert golden.problems(sneaky) == [], "the written check alone would let it through"
    with pytest.raises(golden.Refused, match="filter-t: (reads|calls|writes)"):
        golden.build(connection, sneaky, schema)


PLANNED_KEYWORDS = KEYWORD_QUERY.replace("cards.mana_value <= %(mana_value)s", "true")


@pytest.mark.db
@pytest.mark.parametrize(
    "how",
    sorted(KEYWORD_DODGES)
    + ["a second scan of the cards, not kept to one face", "no scan of the cards at all"],
)
def test_the_planner_refuses_keywords_not_kept_to_one_face(invented_graph, how):
    connection, schema, _ = invented_graph
    query = KEYWORD_DODGES.get(how, "").replace("cards.mana_value <= %(mana_value)s", "true")
    if how == "a second scan of the cards, not kept to one face":
        query = (
            f"SELECT other.card_id, other.name FROM cards AS other "
            f"JOIN card_keyword ON card_keyword.card_id = other.card_id "
            f"WHERE EXISTS (SELECT 1 FROM cards JOIN card_colour "
            f"ON card_colour.card_id = cards.card_id AND card_colour.colour = %(colour)s "
            f"WHERE {golden.ONE_FACE_KEYWORDS})"
        )
    elif how == "no scan of the cards at all":
        query = "SELECT card_id FROM card_keyword WHERE %(colour)s::text IS NOT NULL"
    shared = ("keyword_faces",)
    with connection.cursor() as cursor:
        cursor.execute(f"SET search_path TO {schema}")
        filling = {"colour": "G"}
        kept = f"{PLANNED_KEYWORDS} AND {golden.ONE_FACE_KEYWORDS}"
        assert golden.plan_problems(cursor, kept, filling, schema, shared) == []
        assert golden.plan_problems(cursor, query, filling, schema, shared) == [
            "reads keywords that may come from another face"
        ]
    connection.rollback()


BLUE = "SELECT count(*) FROM {}.card_colour WHERE colour = 'U'"


@pytest.mark.db
def test_a_query_that_writes_leaves_the_graph_as_it_was(database_url, invented_graph, small):
    connection, schema, _ = invented_graph
    with psycopg.connect(database_url) as fresh:
        (before,) = fresh.execute(BLUE.format(schema)).fetchone()
    assert before > 0
    sneaky = with_query(small, "filter-t", BYPASSES["a WITH that deletes"])
    with pytest.raises(golden.Refused, match="filter-t: writes or locks rows"):
        golden.build(connection, sneaky, schema)
    connection.rollback()
    with psycopg.connect(database_url) as fresh:
        assert fresh.execute(BLUE.format(schema)).fetchone() == (before,)


@pytest.mark.db
def test_the_build_is_read_only_even_past_the_planner(
    database_url, invented_graph, small, monkeypatch
):
    connection, schema, _ = invented_graph
    monkeypatch.setattr(golden, "plan_problems", lambda *args, **kwargs: [])
    sneaky = with_query(small, "filter-t", BYPASSES["a WITH that deletes"])
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        golden.build(connection, sneaky, schema)
    connection.rollback()
    with psycopg.connect(database_url) as fresh:
        assert fresh.execute(BLUE.format(schema)).fetchone()[0] > 0
    # The read-only rule ends with the build: the connection can write again after it.
    golden.build(connection, small, schema)
    with connection.cursor() as cursor:
        cursor.execute(f"UPDATE {schema}.card_colour SET source = source WHERE false")


@pytest.mark.db
def test_the_planner_lets_through_a_query_that_keeps_to_the_official_rulings(invented_graph):
    connection, schema, _ = invented_graph
    query = bypass(
        extra_join="JOIN rulings ON rulings.card_id = cards.card_id AND rulings.method = 'given'"
    )
    with connection.cursor() as cursor:
        cursor.execute(f"SET search_path TO {schema}")
        filling = {"colour": "G", "mana_value": 2}
        assert golden.plan_problems(cursor, query, filling, schema) == []
        assert golden.plan_problems(cursor, query, filling, "elsewhere") != []


@pytest.mark.db
def test_a_link_that_is_not_given_stops_the_build_before_any_filling(invented_graph, small):
    connection, schema, _ = invented_graph
    with connection.cursor() as cursor:
        # Scryfall's own rulings are no fault: the planner keeps every query to Wizards'.
        assert cursor.execute(
            f"SELECT count(*) FROM {schema}.rulings WHERE method = 'scryfall'"
        ).fetchone() != (0,)
        assert golden.not_given(cursor, schema) == []
        cursor.execute(
            f"UPDATE {schema}.card_colour SET method = 'extracted' "
            f"WHERE ctid = (SELECT ctid FROM {schema}.card_colour LIMIT 1)"
        )
    with pytest.raises(golden.Refused, match=r"card_colour holds links that are not given \(1 of"):
        golden.build(connection, small, schema)


@pytest.mark.db
def test_the_seal_keeps_the_held_back_questions_out_of_the_record(invented_graph, small):
    connection, schema, _ = invented_graph
    built = golden.build(connection, small, schema)
    record, sealed = golden.seal(built)
    held = [q for q in built["questions"] if q["split"] == "held_back"]
    assert len(held) == 6 and sealed["questions"] == sorted(held, key=lambda q: q["id"])
    text = json.dumps(record, ensure_ascii=False)
    for question in held:
        assert question["text"] not in text
        assert json.dumps(question["answer"], ensure_ascii=False) not in text
        assert json.dumps(question["filling"], ensure_ascii=False) not in text
    by_id = {q["id"]: q for q in record["questions"]}
    for question in held:
        assert by_id[question["id"]] == {name: question[name] for name in golden.SEALED_KEYS}
    assert record["held_back_sha256"] == golden.digest(sealed["questions"])


@pytest.mark.db
def test_the_hash_check_catches_a_changed_held_back_answer(invented_graph, small):
    connection, schema, _ = invented_graph
    record, _ = golden.seal(golden.build(connection, small, schema))
    with connection.cursor() as cursor:
        # The Archivist now tops the white creatures alone: one held-back answer changes.
        cursor.execute(
            f"UPDATE {schema}.cards SET power_number = 5 WHERE name = 'The Wandering Archivist'"
        )
    again, _ = golden.seal(golden.build(connection, small, schema))
    # Every question is held back here, so the one line that differs is the hash over
    # the half: no held-back question is named by what changed in it.
    found = golden.differences(again, record)
    assert found == [
        f"held_back_sha256: {record['held_back_sha256']!r} recorded, "
        f"{again['held_back_sha256']!r} now"
    ]


@pytest.mark.db
def test_a_changed_tuning_answer_is_named_question_by_question(invented_graph, small):
    connection, schema, _ = invented_graph
    built = golden.build(connection, small, schema)
    for question in built["questions"]:
        question["split"] = "tuning"
    record, _ = golden.seal(built)
    edited = json.loads(json.dumps(record))
    edited["questions"][1]["answer"] = {"kind": "count", "count": 99}
    edited["questions"].pop()
    found = golden.differences(record, edited)
    assert any(line.endswith("differs in its answer") for line in found)
    assert any("not in the record" in line for line in found)


@pytest.mark.db
def test_the_command_writes_the_record_and_the_sealed_half_then_checks_them(
    database_url, invented_graph, small, card_files, source_files, tmp_path, capsys
):
    from topdeck.cli import build_golden

    _, schema, _ = invented_graph
    results, sealed = tmp_path / "golden.json", tmp_path / "sealed" / "held-back.json"
    arguments = {
        "url": database_url,
        "schema": schema,
        "folder": tmp_path / "templates",
        "sealed_file": sealed,
        "data": card_files[0],
        "files": (card_files[1], card_files[2], source_files[0]),
    }
    assert build_golden(results, True, **arguments) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == f"Recorded in {results}."
    record, held = json.loads(results.read_text()), json.loads(sealed.read_text())
    assert record["held_back_sha256"] == held["held_back_sha256"]
    assert held["held_back_sha256"] == golden.digest(held["questions"])
    sealed.unlink()
    assert build_golden(results, False, **arguments) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        f"Every true answer matches {results}: the tuning questions whole, "
        "the held-back half by its hash."
    )
