"""How each of my 108 chosen questions is scored: the scoring as written, the record of its
keys, and the engine that builds them, tested on the invented cards and rulings."""

import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path

import psycopg
import pytest
from conftest import written_texts

from topdeck import chosen, crosscheck, golden
from topdeck.ground import CHOSEN, read_questions

ROOT = Path(__file__).parent.parent


@pytest.fixture(scope="module")
def scoring() -> chosen.Scoring:
    return chosen.load(ROOT / chosen.SCORING)


@pytest.fixture(scope="module")
def library() -> golden.Library:
    return golden.load(ROOT / golden.TEMPLATES)


@pytest.fixture(scope="module")
def record() -> dict:
    return json.loads((ROOT / "results/chosen.json").read_text())


def faults(scoring: chosen.Scoring, library: golden.Library, *changed: chosen.Entry) -> list[str]:
    """The problems of the real scoring with some questions changed."""
    by_number = {entry.number: entry for entry in changed}
    entries = [by_number.get(entry.number, entry) for entry in scoring.entries]
    edited = chosen.Scoring(entries, scoring.meanings, scoring.methods)
    return chosen.problems(edited, read_questions(ROOT / CHOSEN), library)


# ------------------------------------------------------------------ the scoring as written


def test_the_scoring_as_written_has_no_problems(scoring, library):
    assert chosen.problems(scoring, read_questions(ROOT / CHOSEN), library) == []


def test_every_question_keeps_the_words_of_the_chosen_page(scoring):
    page = {question.number: question.text for question in read_questions(ROOT / CHOSEN)}
    assert {entry.number: entry.text for entry in scoring.entries} == page


def test_the_methods_split_the_108_as_i_kept_them(scoring):
    counts = {name: sum(e.method == name for e in scoring.entries) for name in chosen.METHODS}
    assert counts == {
        "proved": 37,
        "pooled": 18,
        "ruling": 13,
        "labelled": 6,
        "cite or decline": 21,
        "out of scope": 13,
    }


def test_every_query_passes_the_written_check_the_templates_pass(scoring):
    for entry in scoring.entries:
        for text in (entry.query, entry.pool):
            if text:
                assert golden.query_problems("", text, entry.shared) == [], entry.number
    for query in (chosen.RULING_AT, chosen.TEXT_OF):
        assert golden.query_problems("", query, ()) == []


def test_the_six_choices_are_pinned_where_they_apply(scoring):
    by_number = scoring.by_number()
    # Yes or no is an answer, as a value.
    yes_no = {n for n, e in by_number.items() if e.answer == "yes_no"}
    assert yes_no >= {8, 16, 32, 35, 43, 1, 26, 78}
    for number in yes_no:
        assert by_number[number].method == "ruling" or "yes_no" in by_number[number].shared
    # Question 30 is question 29's None twin.
    assert by_number[30].twin == 29 and by_number[29].twin is None
    # A creature type is one on the type line.
    for number in (29, 30, 32, 41, 60, 63):
        assert "type_line" in by_number[number].shared, number
    assert "changeling" in scoring.meanings["type_line"]
    # Ward does not count as countering a spell.
    for number in (3, 80):
        assert "ward" in by_number[number].shared, number
    assert "Ward does not count" in scoring.meanings["ward"]
    # A ruling on any card counts when it states the rule that settles the question.
    assert "may sit on a card the question doesn't name" in scoring.methods["ruling"]["decides"]


def test_the_keys_i_ruled_on_are_recorded_as_i_ruled(record):
    by_number = {q["number"]: q for q in record["questions"]}
    # Is Fblthp the only legendary Homunculus? No: others are, and the how names them.
    assert by_number[32]["answer"] == {"kind": "values", "values": ["no"]}
    assert "Vnwxt, Verbose Host and Zndrsplt, Eye of Wisdom" in by_number[32]["how"]
    # Wrath of God and Damnation differ besides the colour, in status in Premodern.
    assert by_number[35]["answer"] == {"kind": "values", "values": ["yes"]}
    assert "status in Premodern" in by_number[35]["how"]
    # Partner pairs within a named kind count; Partner alone pairs only with Partner alone.
    pairs = by_number[34]["answer"]["values"]
    assert len(pairs) == 11
    assert "Cecily, Haunted Mage and Wernog, Rider's Chaplain" in pairs
    assert "Bjorna, Nightfall Alchemist and Wernog, Rider's Chaplain" in pairs
    assert "Kraum, Ludevic's Opus and Tymna the Weaver" in pairs
    # A creature type held by one card on its back face counts.
    assert "Reflection" in by_number[63]["answer"]["values"]


def test_a_ruling_key_cites_only_what_says_the_answer(record):
    by_number = {q["number"]: q for q in record["questions"]}
    (probe,) = by_number[25]["parts"]
    assert probe["rulings"] == [] and [t["card"] for t in probe["texts"]] == ["Gitaxian Probe"]
    (banding,) = by_number[23]["parts"]
    assert [(r["card"], r["place"]) for r in banding["rulings"]] == [
        ("Ayesha Tanaka", 16310),
        ("Ayesha Tanaka", 16311),
    ]
    assert "stays in exile" in " ".join(by_number[33]["words"])


def test_each_widened_pool_holds_the_cards_it_was_widened_for(record):
    pools = {
        q["number"]: {c["name"] for c in q["pool"]}
        for q in record["questions"]
        if q["method"] == "pooled" and q["answer_form"] == "cards"
    }
    widened = {
        # Black board wipes that give -X/-X or -1/-1 counters, and one with no mana cost.
        6: {
            "Toxic Deluge",
            "Black Sun's Zenith",
            "The Meathook Massacre",
            "Languish",
            "Infest",
            "Drown in Sorrow",
            "Deluge of Doom",
            "Dead of Winter",
            "Shrivel",
            "Nausea",
            "Living End",
        },
        # Hexproof in other words.
        31: {"Vines of Vastwood"},
        # A draw when something enters, the word creature or not.
        44: {
            "Kíli the Resourceful",
            "Caretaker's Talent",
            "Harvestrite Host",
            "South Pole Voyager",
        },
        # Mana added with a lowercase add.
        60: {"Selvala, Explorer Returned", "Bloom Tender"},
        # A creature everywhere but the battlefield.
        83: {"Grist, the Hunger Tide"},
    }
    for number, names in widened.items():
        assert names <= pools[number], (number, names - pools[number])
    backgrounds = {"Folk Hero", "Raised by Giants", "Street Urchin"}
    assert backgrounds <= pools[83]


def test_a_reworded_question_is_refused(scoring, library):
    entry = replace(scoring.by_number()[5], text="Does any card have both flash and haste?")
    assert faults(scoring, library, entry) == [
        "question 5: its words are not those of the chosen page"
    ]


def test_a_query_that_names_a_community_table_is_refused(scoring, library):
    entry = scoring.by_number()[10]
    bad = replace(entry, query=entry.query.replace("printing_artist", "card_oracle_tag", 1))
    assert any("community tables" in fault for fault in faults(scoring, library, bad))


def test_a_keyword_query_must_keep_to_cards_whose_keywords_are_their_own(scoring, library):
    entry = scoring.by_number()[5]
    loose = replace(entry, query=entry.query.split("WHERE")[0])
    assert any("another face" in fault for fault in faults(scoring, library, loose))
    unshared = replace(entry, shared=())
    assert any("'keyword_faces'" in fault for fault in faults(scoring, library, unshared))


def test_each_method_carries_what_it_needs_and_nothing_else(scoring, library):
    by_number = scoring.by_number()
    found = faults(
        scoring,
        library,
        replace(by_number[5], query=""),
        replace(by_number[3], rule=""),
        replace(by_number[2], rule="A rule for a question nothing settles."),
        replace(by_number[1], key="maybe"),
        replace(by_number[87], key=-1),
        replace(by_number[14], parts=()),
        replace(by_number[13], answer="count"),
    )
    assert found == [
        "question 1: a yes or no answer keys yes or no, not 'maybe'",
        "question 2: a cite or decline question has no rule",
        "question 3: a pooled question needs rule",
        "question 5: a proved question needs query",
        "question 13: 'count' is not an answer a labelled question gives",
        "question 14: a ruling question needs parts",
        "question 14: names nothing that settles it",
        "question 87: a number answer keys a whole number, not -1",
    ]


def test_a_key_that_keeps_only_some_right_cards_says_so_in_its_rule_and_its_field(scoring, library):
    by_number = scoring.by_number()
    lowest = "lowest mana value"
    found = faults(
        scoring,
        library,
        replace(by_number[3], key_keeps=lowest),
        replace(by_number[5], key_keeps=lowest),
        replace(by_number[6], key_keeps=""),
        replace(by_number[31], key_keeps="highest power"),
    )
    disagree = (
        "its rule and its key_keeps disagree on whether the key is the right cards with the "
        "lowest mana value"
    )
    assert found == [
        f"question 3: {disagree}",
        "question 5: only a pooled question listing cards keeps part of its key",
        f"question 6: {disagree}",
        "question 31: its key keeps 'highest power', which is not a way I know",
        f"question 31: {disagree}",
    ]


def test_every_pooled_rule_that_keys_the_lowest_mana_value_carries_it_to_the_record(
    scoring, record
):
    """Each pooled question whose rule says "lowest mana value" keeps only the right cards
    at the lowest mana value in its key: its key_keeps says so, and the record carries it
    to the score."""
    said = {
        e.number for e in scoring.entries if e.method == "pooled" and "lowest mana value" in e.rule
    }
    assert said == {6, 31}
    assert {e.number for e in scoring.entries if e.key_keeps == "lowest mana value"} == said
    by_number = {q["number"]: q for q in record["questions"]}
    assert {n for n, q in by_number.items() if "key_keeps" in q} == said
    assert all(by_number[n]["key_keeps"] == "lowest mana value" for n in said)


def test_a_twin_must_be_a_proved_list_without_a_twin_of_its_own(scoring, library):
    by_number = scoring.by_number()
    assert faults(scoring, library, replace(by_number[30], twin=10)) == [
        "question 30: its twin 10 is not a proved question listing cards"
    ]
    assert faults(scoring, library, replace(by_number[29], twin=30)) == [
        "question 29: its twin 30 has a twin of its own",
        "question 30: its twin 29 has a twin of its own",
    ]


def test_a_shared_meaning_must_have_no_blank_to_fill(scoring, library):
    entry = replace(scoring.by_number()[22], shared=("colour",))
    assert faults(scoring, library, entry) == [
        "question 22: shares the meaning 'colour', which has a blank to fill"
    ]


# ------------------------------------------------------------------ the record


def test_the_record_holds_every_question_with_its_method_and_words(record, scoring, library):
    by_number = scoring.by_number()
    counted = library.meanings["counted"]
    assert [q["number"] for q in record["questions"]] == list(range(1, 109))
    for question in record["questions"]:
        entry = by_number[question["number"]]
        assert (question["text"], question["method"], question["how"]) == (
            entry.text,
            entry.method,
            entry.how,
        )
        if entry.method in chosen.ANSWERS:
            assert question["words"][0].startswith("Every fact is as of the card files of ")
            assert question["words"][1] == counted
        else:
            assert set(question) == {"number", "text", "method", "how"}
    assert chosen.tally(record) == {
        name: sum(e.method == name for e in scoring.entries) for name in chosen.METHODS
    }


def test_every_proved_key_names_the_query_that_proves_it(record, scoring):
    by_number = scoring.by_number()
    for question in record["questions"]:
        entry = by_number[question["number"]]
        if entry.method == "proved":
            assert question["query_sha256"] == hashlib.sha256(entry.query.encode()).hexdigest()
            form = "values" if entry.answer == "yes_no" else entry.answer
            assert question["answer"]["kind"] in (form, "none"), entry.number
        if entry.method == "pooled":
            assert question["query_sha256"] == hashlib.sha256(entry.pool.encode()).hexdigest()
            assert question["pool_size"] == len(question["pool"])


def test_question_30_finds_nothing_and_its_twin_29_finds_cards(record):
    by_number = {q["number"]: q for q in record["questions"]}
    assert by_number[30]["answer"] == {"kind": "none"} and by_number[30]["twin"] == 29
    assert by_number[29]["answer"]["kind"] == "cards"
    assert [q["number"] for q in record["questions"] if "twin" in q] == [30]


def test_a_ruling_key_names_each_ruling_by_card_place_and_hash_only(record):
    for question in record["questions"]:
        for part in question.get("parts", ()):
            assert set(part) == {"says", "rulings", "texts"}
            for ruling in part["rulings"]:
                assert set(ruling) == {"card", "card_id", "place", "sha256", "same_text"}
                assert len(ruling["sha256"]) == 64 and ruling["same_text"] >= 1
            for text in part["texts"]:
                assert set(text) == {"card", "card_id", "sha256"}


def test_the_record_keeps_no_rules_text(record):
    assert "rules_text" not in json.dumps(record)
    for question in record["questions"]:
        assert set(question) <= {
            "number",
            "text",
            "method",
            "how",
            "words",
            "answer",
            "query_sha256",
            "twin",
            "answer_form",
            "rule",
            "pool",
            "pool_size",
            "key_keeps",
            "parts",
        }


def test_every_proved_key_has_a_second_check_written_apart_from_its_query(record):
    proved = {q["number"] for q in record["questions"] if q["method"] == "proved"}
    assert set(crosscheck.CHOSEN_PREDICATES) == proved
    assert record["cross_checked"] == {
        "proved": len(proved),
        "citations": sum(
            len(part["rulings"]) + len(part["texts"])
            for q in record["questions"]
            for part in q.get("parts", ())
        ),
    }


# ------------------------------------------------------------------ the engine on invented cards

METHODS_TOML = "\n".join(
    f'[methods."{name}"]\ndecides = "What decides it."\nscores = "How it scores."\n'
    for name in chosen.METHODS
)
SMALL = (
    METHODS_TOML
    + """
[meanings]
mine = "mine: a meaning of the tests' own."

[[question]]
number = 1
text = "Which Elf creatures are there?"
method = "proved"
how = "Creatures with Elf among their subtypes."
answer = "cards"
shared = ["mine"]
query = '''
SELECT cards.card_id, cards.name FROM cards
JOIN card_type ON card_type.card_id = cards.card_id AND card_type.type = 'Creature'
JOIN card_subtype ON card_subtype.card_id = cards.card_id AND card_subtype.subtype = 'Elf'
'''

[[question]]
number = 2
text = "How many cards has Invented Artist illustrated?"
method = "proved"
how = "Different cards with a printing credited to Invented Artist."
answer = "count"
query = '''
SELECT count(DISTINCT printings.card_id) FROM printings
JOIN printing_artist ON printing_artist.printing_id = printings.printing_id
JOIN artists ON artists.artist_id = printing_artist.artist_id
WHERE artists.name = 'Invented Artist'
'''

[[question]]
number = 3
text = "Is Cinderpot Raider legal in Vintage?"
method = "proved"
how = "Its status in Vintage."
answer = "yes_no"
query = '''
SELECT CASE WHEN EXISTS (
    SELECT 1 FROM cards JOIN card_legality ON card_legality.card_id = cards.card_id
     AND card_legality.format = 'vintage' AND card_legality.status = 'legal'
    WHERE cards.name = 'Cinderpot Raider'
) THEN 'yes' ELSE 'no' END
'''

[[question]]
number = 4
text = "What do Mossback Elder and Cinderpot Raider do?"
method = "proved"
how = "A Lookup on both."
answer = "card_text"
query = '''
SELECT cards.card_id, cards.name FROM cards
WHERE cards.name IN ('Mossback Elder', 'Cinderpot Raider')
'''

[[question]]
number = 5
text = "Which creatures are both an Elf and a Goblin?"
method = "proved"
how = "None, the twin of question 1."
answer = "cards"
twin = 1
query = '''
SELECT cards.card_id, cards.name FROM cards
JOIN card_subtype AS elf ON elf.card_id = cards.card_id AND elf.subtype = 'Elf'
JOIN card_subtype AS goblin ON goblin.card_id = cards.card_id AND goblin.subtype = 'Goblin'
'''

[[question]]
number = 6
text = "Which cards add mana?"
method = "pooled"
how = "Cards whose text adds mana."
answer = "cards"
rule = "Right: it adds mana."
pool = '''
SELECT cards.card_id, cards.name FROM cards WHERE cards.rules_text ~ 'Add '
'''

[[question]]
number = 7
text = "Does Mossback Elder have an official ruling?"
method = "ruling"
how = "Its own ruling, and Cinderpot Raider's rules text."
answer = "yes_no"
key = "yes"
[[question.part]]
says = "It has one."
rulings = [{ card = "Mossback Elder", place = 1 }]
texts = ["Cinderpot Raider"]

[[question]]
number = 8
text = "Which invented cards have the finest art?"
method = "labelled"
how = "I label blind what systems return."
answer = "cards"
rule = "Right: the art is fine."

[[question]]
number = 9
text = "Who first imagined the Old Road?"
method = "cite or decline"
how = "Nothing in the graph."

[[question]]
number = 10
text = "What is Mossback Elder worth today?"
method = "out of scope"
how = "A price."
"""
)
INVENTED_RULING = "An invented ruling, written for the tests."


@pytest.fixture
def small(tmp_path, monkeypatch) -> tuple[Path, Path]:
    """Ten invented questions, one or more of each method, written as the scoring and as
    the chosen page."""
    scoring_file = tmp_path / "scoring.toml"
    scoring_file.write_text(SMALL)
    page = tmp_path / "chosen.md"
    page.write_text(
        "\n".join(f"{e.number}. {e.text}" for e in chosen.load(scoring_file).entries) + "\n"
    )
    monkeypatch.setattr(chosen, "CHOSEN_TARGET", 10)
    return scoring_file, page


def small_build(connection, schema, scoring_file, changes=None):
    """Build the invented questions, some of them changed, by number."""
    scoring = chosen.load(scoring_file)
    scoring.entries = [(changes or {}).get(e.number, e) for e in scoring.entries]
    meanings = {"as_of": "As of {snapshot}.", "counted": "Only cards that count."}
    return chosen.build(connection, scoring, meanings | scoring.meanings, schema)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@pytest.mark.db
def test_each_key_is_what_its_query_and_its_rulings_give(invented_graph, small):
    connection, schema, _ = invented_graph
    built = small_build(connection, schema, small[0])
    by_number = {q["number"]: q for q in built["questions"]}
    assert [c["name"] for c in by_number[1]["answer"]["cards"]] == [
        "Lady of the Frozen Vault",
        "Mossback Elder",
    ]
    assert by_number[1]["words"] == [
        "As of 2026-11-21.",
        "Only cards that count.",
        "mine: a meaning of the tests' own.",
    ]
    # Eight cards that count, each with a printing credited to Invented Artist.
    assert by_number[2]["answer"] == {"kind": "count", "count": 8}
    assert by_number[3]["answer"] == {"kind": "values", "values": ["yes"]}
    assert by_number[4]["answer"]["kind"] == "card_text"
    assert [c["name"] for c in by_number[4]["answer"]["cards"]] == [
        "Cinderpot Raider",
        "Mossback Elder",
    ]
    assert by_number[5]["answer"] == {"kind": "none"} and by_number[5]["twin"] == 1
    assert [c["name"] for c in by_number[6]["pool"]] == ["Mossback Elder"]
    assert by_number[6]["pool_size"] == 1 and by_number[6]["rule"] == "Right: it adds mana."
    (part,) = by_number[7]["parts"]
    (ruling,) = part["rulings"]
    assert ruling["card"] == "Mossback Elder" and ruling["place"] == 1
    assert ruling["sha256"] == sha(INVENTED_RULING) and ruling["same_text"] == 1
    assert part["texts"][0]["sha256"] == sha("Haste")
    assert by_number[7]["answer"] == {"kind": "values", "values": ["yes"]}
    assert set(by_number[9]) == {"number", "text", "method", "how"}
    assert chosen.tally(built)["proved"] == 5 and chosen.pool_job(built) == 1


@pytest.mark.db
def test_no_ruling_text_or_rules_text_reaches_the_record(invented_graph, small):
    connection, schema, _ = invented_graph
    text = json.dumps(small_build(connection, schema, small[0]))
    with connection.cursor() as cursor:
        rulings = cursor.execute(f"SELECT text FROM {schema}.rulings").fetchall()
        rules = cursor.execute(f"SELECT rules_text FROM {schema}.cards WHERE rules_text <> ''")
        for (said,) in [*rulings, *rules.fetchall()]:
            assert json.dumps(said)[1:-1] not in text, said


@pytest.mark.db
def test_a_ruling_is_found_only_where_it_is_and_only_if_wizards_wrote_it(invented_graph, small):
    connection, schema, _ = invented_graph
    entry = chosen.load(small[0]).by_number()[7]
    scryfalls = replace(entry, parts=(chosen.Part("Its note.", (("Kindle // Quench", 3),)),))
    with pytest.raises(KeyError, match="no official ruling sits at place 3"):
        small_build(connection, schema, small[0], {7: scryfalls})
    elsewhere = replace(entry, parts=(chosen.Part("Its ruling.", (("Mossback Elder", 4),)),))
    with pytest.raises(ValueError, match="at place 4 is on Village Lamplighter // Lamplit Horror"):
        small_build(connection, schema, small[0], {7: elsewhere})


@pytest.mark.db
def test_a_none_twin_that_finds_cards_is_refused(invented_graph, small):
    connection, schema, _ = invented_graph
    entry = chosen.load(small[0]).by_number()[5]
    found = replace(entry, query=entry.query.replace("'Goblin'", "'Druid'"))
    with pytest.raises(ValueError, match="question 5 is a None twin, yet its query finds cards"):
        small_build(connection, schema, small[0], {5: found})


@pytest.mark.db
def test_the_planner_refuses_a_query_the_written_check_lets_through(invented_graph, small):
    connection, schema, _ = invented_graph
    entry = chosen.load(small[0]).by_number()[1]
    sneaky = replace(entry, query=entry.query.rstrip() + ", card_oracle_tag\n")
    assert golden.query_problems("", sneaky.query, ()) == []
    with pytest.raises(golden.Refused, match="question 1: reads the community table"):
        small_build(connection, schema, small[0], {1: sneaky})
    writes = replace(
        entry,
        query="WITH gone AS (DELETE FROM card_colour RETURNING 1) "
        "SELECT cards.card_id, cards.name FROM cards WHERE (SELECT count(*) FROM gone) >= 0",
    )
    with pytest.raises(golden.Refused, match="question 1: writes or locks rows"):
        small_build(connection, schema, small[0], {1: writes})


@pytest.mark.db
def test_the_build_is_read_only_even_past_the_planner(invented_graph, small, monkeypatch):
    connection, schema, _ = invented_graph
    monkeypatch.setattr(golden, "plan_problems", lambda *args, **kwargs: [])
    entry = chosen.load(small[0]).by_number()[1]
    writes = replace(
        entry,
        query="WITH gone AS (DELETE FROM card_colour RETURNING 1) "
        "SELECT cards.card_id, cards.name FROM cards WHERE (SELECT count(*) FROM gone) >= 0",
    )
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        small_build(connection, schema, small[0], {1: writes})
    connection.rollback()
    (left,) = connection.execute(f"SELECT count(*) FROM {schema}.card_colour").fetchone()
    assert left > 0


@pytest.mark.db
def test_a_link_that_is_not_given_stops_the_build(invented_graph, small):
    connection, schema, _ = invented_graph
    connection.execute(
        f"UPDATE {schema}.card_type SET method = 'extracted' "
        f"WHERE ctid = (SELECT ctid FROM {schema}.card_type LIMIT 1)"
    )
    with pytest.raises(golden.Refused, match="card_type holds links that are not given"):
        small_build(connection, schema, small[0])


@pytest.mark.db
def test_a_changed_key_is_named_question_by_question(invented_graph, small):
    connection, schema, _ = invented_graph
    built = small_build(connection, schema, small[0])
    edited = json.loads(json.dumps(built))
    edited["questions"][1]["answer"]["count"] = 9
    edited["questions"][6]["parts"][0]["rulings"][0]["sha256"] = "0" * 64
    edited["questions"].pop()
    assert chosen.differences(built, edited) == [
        "question 2: differs in its answer",
        "question 7: differs in its parts",
        "question 10: not in the record",
    ]
    edited["questions"][1]["how"] = "Another way."
    assert chosen.differences(built, edited)[0] == "question 2: differs in its answer and how"


@pytest.mark.db
def test_the_card_files_number_the_rulings_as_the_graph_does(
    invented_graph, card_files, source_files
):
    connection, schema, _ = invented_graph
    facts = crosscheck.read_facts(card_files[0], card_files[1], card_files[2], source_files[0])
    rows = connection.execute(
        f"SELECT ruling_id, card_id::text, method, encode(sha256(convert_to(text, 'UTF8')), 'hex') "
        f"FROM {schema}.rulings ORDER BY 1"
    ).fetchall()
    assert {
        place: (card_id, "wotc" if method == "given" else "scryfall", digest)
        for place, card_id, method, digest in rows
    } == facts.ruling_places


def small_predicates() -> dict:
    """The second check of each invented proved question, written apart from its query."""
    return {
        1: lambda facts: crosscheck.cards_answer(
            facts, crosscheck.each(facts, lambda c: crosscheck.creature(c, "Elf"))
        ),
        2: lambda facts: crosscheck.count_answer(
            len({p.card_id for p in facts.by_artist["Invented Artist"]})
        ),
        3: lambda facts: crosscheck.yes_no(
            crosscheck.legal_in(facts.cards[crosscheck.the(facts, "Cinderpot Raider")], "vintage")
        ),
        4: lambda facts: {
            **crosscheck.cards_answer(
                facts, (crosscheck.the(facts, n) for n in ("Mossback Elder", "Cinderpot Raider"))
            ),
            "kind": "card_text",
        },
        5: lambda facts: crosscheck.both_subtypes(facts, "Elf", "Goblin"),
    }


@pytest.mark.db
def test_the_command_writes_the_record_then_checks_it(
    database_url, invented_graph, small, card_files, source_files, tmp_path, capsys, monkeypatch
):
    from topdeck.cli import build_chosen

    _, schema, _ = invented_graph
    monkeypatch.setattr(crosscheck, "CHOSEN_PREDICATES", small_predicates())
    results = tmp_path / "chosen.json"
    arguments = {
        "url": database_url,
        "schema": schema,
        "scoring_file": small[0],
        "templates": ROOT / golden.TEMPLATES,
        "page": small[1],
        "data": card_files[0],
        "files": (card_files[1], card_files[2], source_files[0]),
    }
    assert build_chosen(results, True, **arguments) == 0
    said = capsys.readouterr().out.strip().splitlines()
    assert said[-1] == f"Recorded in {results}."
    assert "Worked out 5 proved keys and 2 citations again" in "\n".join(said)
    assert build_chosen(results, False, **arguments) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        f"Every key matches {results}: 5 proved keys rebuilt, 1 rulings found in the graph and "
        "1 pools gathered again."
    )
    assert build_chosen(results, False, cross_check=True, **arguments) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "All 5 proved keys and 2 citations worked out again straight from the card files, "
        "without the database, match the build."
    )
    record = json.loads(results.read_text())
    record["questions"][1]["answer"]["count"] = 7
    results.write_text(json.dumps(record))
    assert build_chosen(results, False, **arguments) == 1
    said = capsys.readouterr().out
    assert "question 2: differs in its answer" in said
    assert said.strip().splitlines()[-1] == f"The keys do not match {results}."


def test_the_command_refuses_scoring_that_breaks_a_rule_before_reading_the_graph(
    small, tmp_path, capsys
):
    from topdeck.cli import build_chosen

    broken = tmp_path / "broken.toml"
    broken.write_text(small[0].read_text().replace('method = "labelled"', 'method = "guessed"'))
    code = build_chosen(
        tmp_path / "chosen.json",
        False,
        url="postgresql://topdeck:topdeck@127.0.0.1:1/topdeck",
        scoring_file=broken,
        page=small[1],
    )
    assert code == 1
    said = capsys.readouterr().out
    assert "question 8: 'guessed' is not a method" in said
    assert said.strip().splitlines()[-1] == "No key was built."


def test_the_second_check_names_a_ruling_that_moved_or_changed(card_files, source_files):
    facts = crosscheck.read_facts(card_files[0], card_files[1], card_files[2], source_files[0])
    card_id = next(iter(facts.by_name["Mossback Elder"]))
    good = {
        "card": "Mossback Elder",
        "card_id": card_id,
        "place": 1,
        "sha256": sha(INVENTED_RULING),
        "same_text": 1,
    }
    assert crosscheck.ruling_found(facts, good) is None
    assert crosscheck.ruling_found(facts, {**good, "sha256": "0" * 64}) == (
        "the ruling at place 1 says something else now"
    )
    assert crosscheck.ruling_found(facts, {**good, "place": 3}) == (
        "the ruling at place 3 is not Wizards' own on Mossback Elder"
    )
    assert crosscheck.ruling_found(facts, {**good, "place": 999}) == "no ruling sits at place 999"
    assert crosscheck.ruling_found(facts, {**good, "same_text": 2}) == (
        "the ruling at place 1 sits on another number of cards"
    )
    text = {"card": "Cinderpot Raider", "card_id": crosscheck.the(facts, "Cinderpot Raider")}
    assert crosscheck.text_found(facts, {**text, "sha256": sha("Haste")}) is None
    assert crosscheck.text_found(facts, {**text, "sha256": sha("Flying")}) == (
        "the rules text of Cinderpot Raider says something else now"
    )


def cited(root: Path) -> list[dict]:
    """Every ruling and rules text the records name: the 108's keys, the bank's and the open
    side of version 2's questions."""
    chosen_record = json.loads((root / "results/chosen.json").read_text())
    bank = json.loads((root / "results/out_of_scope.json").read_text())["bank"]
    open_side = json.loads((root / "results/fresh.json").read_text())["tuning"]
    return [
        cite
        for question in [*chosen_record["questions"], *bank, *open_side]
        for part in question.get("parts", ())
        for cite in [*part["rulings"], *part["texts"]]
    ]


def test_no_line_or_quote_in_the_repo_is_a_ruling_or_rules_text_the_records_name(root):
    """The records name each ruling and rules text by a SHA-256 of its words. No line of
    any file in the repo but the contenders' kept replies, and nothing in quotes on it, hashes
    to one of them."""
    hashes = {cite["sha256"] for cite in cited(root)}
    assert len(hashes) > 30
    later = json.loads((root / "results/fresh.json").read_text())["tuning"]
    parts = [part for question in later for part in question.get("parts", ())]
    assert len(parts) == 20
    assert {cite["sha256"] for part in parts for cite in part["rulings"]} < hashes
    for path, text in written_texts(root):
        for line in text.splitlines():
            for piece in (line, line.strip(), *re.findall(r'"([^"]+)"', line)):
                assert sha(piece) not in hashes, path


@pytest.mark.db
def test_no_ruling_or_rules_text_the_records_name_is_in_the_repo(root, database_url):
    """Where the real graph is built, as on my machine, every ruling and rules text the
    records name is read from it, and none is in any file of the repo but the contenders'
    kept replies. On a fresh database, with no graph yet, the hashes above are the check."""
    with psycopg.connect(database_url) as connection:
        if not connection.execute(
            "SELECT 1 FROM information_schema.tables "
            "WHERE table_schema = 'topdeck' AND table_name = 'rulings'"
        ).fetchone():
            return
        said = []
        for cite in cited(root):
            if "place" in cite:
                row = connection.execute(
                    "SELECT text FROM topdeck.rulings WHERE ruling_id = %s", (cite["place"],)
                ).fetchone()
            else:
                row = connection.execute(
                    "SELECT rules_text FROM topdeck.cards WHERE card_id = %s", (cite["card_id"],)
                ).fetchone()
            assert row is not None and sha(row[0]) == cite["sha256"], cite
            said.append(row[0])
    for path, text in written_texts(root):
        for words in said:
            if len(words) >= 20:
                assert words not in text and json.dumps(words)[1:-1] not in text, path
