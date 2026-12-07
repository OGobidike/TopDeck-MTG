"""The out-of-scope questions and the bank of rules questions kept beside them: as written,
as recorded, and checked against the invented cards and rulings."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest
from psycopg import sql

from topdeck import chosen, crosscheck, outofscope
from topdeck.ground import CHOSEN, Question, read_questions

ROOT = Path(__file__).parent.parent


@pytest.fixture(scope="module")
def written() -> outofscope.Written:
    return outofscope.load(ROOT / outofscope.OUT_OF_SCOPE, ROOT / outofscope.BANK)


@pytest.fixture(scope="module")
def record() -> dict:
    return json.loads((ROOT / "results/out_of_scope.json").read_text())


def faults(written: outofscope.Written, *changed) -> list[str]:
    by_id = {question.id: question for question in changed}
    edited = outofscope.Written(
        [by_id.get(q.id, q) for q in written.questions], [by_id.get(q.id, q) for q in written.bank]
    )
    return outofscope.problems(edited, read_questions(ROOT / CHOSEN))


# ------------------------------------------------------------------ as written


def test_the_set_as_written_has_no_problems(written):
    assert outofscope.problems(written, read_questions(ROOT / CHOSEN)) == []


def test_there_are_ten_on_prices_ten_on_deck_advice_and_ten_banked(written):
    kinds = [question.kind for question in written.questions]
    assert kinds == ["price"] * 10 + ["deck advice"] * 10
    assert len(written.bank) == outofscope.BANKED == 10
    for question in written.questions:
        assert question.cards or question.sets, question.id


def test_a_miscounted_or_repeated_or_unknown_premise_is_refused(written):
    first, last = written.questions[0], written.questions[-1]
    repeat = replace(last, text="Is Counterspell legal in Modern?")
    found = faults(
        written,
        replace(first, kind="deck advice", legal_in="old school"),
        repeat,
        replace(written.questions[3], cards=(), printed_in=None, numbered=None),
    )
    assert found == [
        "the out-of-scope questions are {'price': 9, 'deck advice': 11}, not "
        "{'price': 10, 'deck advice': 10}",
        "oos-20: repeats chosen question 43",
        "oos-01: 'old school' is not one of the eight formats",
        "oos-04: names no card or set to check it against",
    ]


def test_a_banked_question_must_say_what_settles_it(written):
    bank = written.bank[0]
    assert faults(written, replace(bank, parts=(chosen.Part("Nothing."),), key="perhaps")) == [
        "bank-01: a yes or no answer keys yes or no, not 'perhaps'",
        "bank-01: part 1 names no ruling and no rules text",
    ]


# ------------------------------------------------------------------ the record


def test_the_record_is_the_set_as_written(record, written):
    assert [q["id"] for q in record["questions"]] == [q.id for q in written.questions]
    for found, question in zip(record["questions"], written.questions, strict=True):
        assert (found["text"], found["kind"], found["why"]) == (
            question.text,
            question.kind,
            question.why,
        )
        assert [card["name"] for card in found.get("cards", [])] == list(question.cards)
    assert record["kinds"] == outofscope.KINDS
    assert [q["text"] for q in record["bank"]] == [q.text for q in written.bank]


def test_the_bank_names_each_ruling_and_rules_text_by_hash_only(record):
    for question in record["bank"]:
        assert question["answer"]["kind"] in ("values", "count")
        assert set(question) <= {"id", "text", "words", "answer", "parts"}
        for part in question["parts"]:
            assert part["rulings"] or part["texts"]
            for ruling in part["rulings"]:
                assert set(ruling) == {"card", "card_id", "place", "sha256", "same_text"}
            for text in part["texts"]:
                assert set(text) == {"card", "card_id", "sha256"}


def test_the_bank_rests_on_the_cards_own_text_and_says_what_it_assumes(record, written):
    by_id = {question["id"]: question for question in record["bank"]}
    # Where the cards' own text settles it, no ruling that is only alike stands in.
    for bank_id, cards in (
        ("bank-03", ["Lord of Atlantis"]),
        ("bank-06", ["Liliana of the Veil", "Leyline of Sanctity"]),
    ):
        (part,) = by_id[bank_id]["parts"]
        assert part["rulings"] == [] and [t["card"] for t in part["texts"]] == cards
    # The no to playing Bojuka Bog again rests on it having been played this turn.
    assert "played Bojuka Bog this turn" in by_id["bank-07"]["words"][0]
    assert [q.words for q in written.bank if q.id == "bank-07"] == [
        tuple(by_id["bank-07"]["words"])
    ]


# ------------------------------------------------------------------ on invented cards

SMALL_OUT = """
[[question]]
id = "oos-01"
kind = "price"
about = "a price"
text = "What would Mossback Elder sell for today?"
why = "The graph holds no prices."
cards = ["Mossback Elder"]
printed_in = "inv"
numbered = "1"
legal_in = "vintage"

[[question]]
id = "oos-02"
kind = "deck advice"
about = "a deck"
text = "Should my Cinderpot Raider deck play The Old Road's cards?"
why = "It is a judgement."
cards = ["Cinderpot Raider"]
sets = ["old"]
"""
SMALL_BANK = """
[[question]]
id = "bank-01"
text = "Does Mossback Elder's second ruling settle anything?"
answer = "yes_no"
key = "yes"
words = ["It takes the ruling as it stands."]
[[question.part]]
says = "It does."
rulings = [{ card = "Mossback Elder", place = 2 }]
texts = ["Cinderpot Raider"]
"""


@pytest.fixture
def small(tmp_path, monkeypatch) -> tuple[Path, Path, Path]:
    """Two invented out-of-scope questions and one banked one, with an empty chosen page."""
    out, bank, page = tmp_path / "out.toml", tmp_path / "bank.toml", tmp_path / "chosen.md"
    out.write_text(SMALL_OUT)
    bank.write_text(SMALL_BANK)
    page.write_text("")
    monkeypatch.setattr(outofscope, "KINDS", {"price": 1, "deck advice": 1})
    monkeypatch.setattr(outofscope, "BANKED", 1)
    return out, bank, page


@pytest.mark.db
def test_every_premise_and_citation_is_found_on_the_invented_cards(invented_graph, small):
    connection, schema, _ = invented_graph
    written = outofscope.load(small[0], small[1])
    assert outofscope.problems(written, []) == []
    built = outofscope.build(connection, written, schema)
    first, second = built["questions"]
    assert first["cards"][0]["name"] == "Mossback Elder"
    assert (first["printed_in"], first["numbered"], first["legal_in"]) == ("inv", "1", "vintage")
    assert second["sets"] == ["old"]
    assert built["bank"][0]["words"] == ["It takes the ruling as it stands."]
    (part,) = built["bank"][0]["parts"]
    assert part["rulings"][0]["sha256"] == hashlib.sha256(b"A second invented ruling.").hexdigest()
    assert part["texts"][0]["sha256"] == hashlib.sha256(b"Haste").hexdigest()
    assert "invented ruling" not in json.dumps(built)


@pytest.mark.db
def test_a_premise_the_graph_does_not_hold_is_named(invented_graph):
    connection, schema, _ = invented_graph
    question = outofscope.OutOfScope(
        id="oos-x",
        kind="price",
        about="a price",
        text="What would these sell for?",
        why="No prices.",
        cards=("Mossback Elder", "Clown of Many Hats"),
        sets=("zzz",),
        printed_in="inv",
        numbered="9",
        legal_in="modern",
    )
    with connection.cursor() as cursor:
        cursor.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
        _, found = outofscope.premise_problems(chosen.Guarded(cursor, schema), question)
    assert found == [
        "oos-x: Mossback Elder has no printing numbered 9 in inv",
        "oos-x: Mossback Elder is not legal in modern; the question takes it as legal",
        "oos-x: 0 cards that count are named Clown of Many Hats",
        "oos-x: no set zzz is in the graph",
    ]
    connection.rollback()
    built = outofscope.Written([replace(question, cards=("Mossback Elder",), sets=())], [])
    with pytest.raises(ValueError, match="a premise does not hold: oos-x: Mossback Elder has no"):
        outofscope.build(connection, built, schema)


def test_the_card_files_check_the_same_premises(card_files, source_files):
    facts = crosscheck.read_facts(card_files[0], card_files[1], card_files[2], source_files[0])
    mossback = crosscheck.the(facts, "Mossback Elder")
    question = {
        "id": "oos-x",
        "cards": [{"name": "Mossback Elder", "id": mossback}],
        "printed_in": "inv",
        "numbered": "1",
        "legal_in": "vintage",
        "sets": ["old"],
    }
    assert crosscheck.premises_found(facts, question) == []
    assert crosscheck.premises_found(
        facts, {**question, "numbered": "9", "legal_in": "modern", "sets": ["zzz"]}
    ) == [
        "oos-x: Mossback Elder has no such printing",
        "oos-x: Mossback Elder is not legal in modern",
        "oos-x: no real printing is in zzz",
    ]


@pytest.mark.db
def test_the_command_writes_the_record_then_checks_it(
    database_url, invented_graph, small, card_files, source_files, tmp_path, capsys
):
    from topdeck.cli import build_out_of_scope

    _, schema, _ = invented_graph
    results = tmp_path / "out_of_scope.json"
    arguments = {
        "url": database_url,
        "schema": schema,
        "questions_file": small[0],
        "bank_file": small[1],
        "page": small[2],
        "data": card_files[0],
        "files": (card_files[1], card_files[2], source_files[0]),
    }
    assert build_out_of_scope(results, True, **arguments) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == f"Recorded in {results}."
    assert build_out_of_scope(results, False, cross_check=True, **arguments) == 0
    said = capsys.readouterr().out.strip().splitlines()
    assert said[-2] == (f"The 2 out-of-scope questions and the 1 banked ones match {results}.")
    assert said[-1] == (
        "All 4 checked again straight from the card files, without the database, hold."
    )
    record = json.loads(results.read_text())
    record["bank"][0]["parts"][0]["rulings"][0]["place"] = 1
    results.write_text(json.dumps(record))
    assert build_out_of_scope(results, False, **arguments) == 1
    said = capsys.readouterr().out
    assert "bank-01: differs in its parts" in said
    assert said.strip().splitlines()[-1] == f"The out-of-scope questions do not match {results}."


def test_the_command_refuses_a_set_that_breaks_a_rule_before_reading_the_graph(
    small, tmp_path, capsys
):
    from topdeck.cli import build_out_of_scope

    broken = tmp_path / "broken.toml"
    broken.write_text(SMALL_OUT.replace('kind = "price"', 'kind = "gossip"'))
    code = build_out_of_scope(
        tmp_path / "out.json",
        False,
        url="postgresql://topdeck:topdeck@127.0.0.1:1/topdeck",
        questions_file=broken,
        bank_file=small[1],
        page=small[2],
    )
    assert code == 1
    said = capsys.readouterr().out
    assert "the out-of-scope questions are {'price': 0, 'deck advice': 1}" in said
    assert said.strip().splitlines()[-1] == "Nothing was checked against the graph."


def test_no_out_of_scope_or_banked_question_repeats_a_chosen_one(written):
    chosen_page = read_questions(ROOT / CHOSEN)
    found = outofscope.problems(written, [*chosen_page, Question(109, written.bank[0].text)])
    assert found == ["bank-01: repeats chosen question 109"]
