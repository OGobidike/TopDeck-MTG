"""Version 2's new questions: the draw, the rules each question keeps to, the comparison of the
two helpers, the seal, and the command. Every question here is made up for the tests."""

import copy
import hashlib
import json
from pathlib import Path

import psycopg
import pytest
from test_golden import SMALL, SMALL_DOMAINS

from topdeck import cli, fresh, golden

ROOT = Path(__file__).parent.parent
YES = {"kind": "values", "values": ["yes"]}
NO = {"kind": "values", "values": ["no"]}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def by_seed(*parts: str) -> str:
    """The seed's order, worked out apart from the module's own function."""
    return sha("|".join(("topdeck-fresh-2026-12-28", *parts)))


# ------------------------------------------------------------------ the draw


KEY = "a made-up key, of 32 characters."

RULINGS = [
    (1, "aaa", "Alpha Bear", "The first invented rule."),
    (2, "bbb", "Beta Bear", "The second invented rule."),
    (3, "ccc", "Gamma Bear", "The first invented rule."),
    (4, "ddd", "Delta Bear", "The third invented rule."),
    (5, "ddd", "Delta Bear", "The fourth invented rule."),
]


def test_each_different_ruling_is_drawn_once_in_the_seeds_order():
    drawn = fresh.draw(RULINGS, KEY)
    texts = {text for *_, text in RULINGS}
    assert [one["sha256"] for one in drawn] == sorted(
        map(sha, texts), key=lambda said: by_seed("ruling", KEY, said)
    )
    assert fresh.draw(list(reversed(RULINGS)), KEY) == drawn


def test_a_text_on_two_cards_is_drawn_on_the_one_the_seed_names():
    (one,) = [d for d in fresh.draw(RULINGS, KEY) if d["sha256"] == sha("The first invented rule.")]
    first = by_seed("card", KEY, sha("The first invented rule."), "aaa")
    third = by_seed("card", KEY, sha("The first invented rule."), "ccc")
    assert (one["place"], one["card"]) == (
        (1, "Alpha Bear") if first < third else (3, "Gamma Bear")
    )


def test_the_seed_says_which_way_a_yes_or_no_question_comes_out():
    many = [(n, str(n), f"Card {n}", f"Invented rule number {n}.") for n in range(400)]
    drawn = fresh.draw(many, KEY)
    for one in drawn:
        odd = int(by_seed("answer", KEY, one["sha256"]), 16) % 2
        assert one["wanted"] == ("no" if odd else "yes")
    assert 160 < sum(one["wanted"] == "yes" for one in drawn) < 240


def test_a_ruling_that_settled_an_older_question_is_not_drawn():
    left = fresh.draw(RULINGS, KEY, used=[sha("The first invented rule.")])
    assert {one["place"] for one in left} == {2, 4, 5}


def test_the_draw_hangs_on_its_key_and_not_on_the_seed_alone():
    many = [(n, str(n), f"Card {n}", f"Invented rule number {n}.") for n in range(50)]
    one, other = fresh.draw(many, KEY), fresh.draw(many, KEY[::-1])
    assert [d["place"] for d in one] != [d["place"] for d in other]
    assert {d["place"]: d["wanted"] for d in one} != {d["place"]: d["wanted"] for d in other}
    with pytest.raises(ValueError, match="the draw's key needs 32 characters or more"):
        fresh.draw(many, KEY[:31])


def test_the_twenty_mixed_questions_share_ten_facts_two_each():
    facts = fresh.facts_in_order()
    assert len(facts) == 20 and set(facts) == set(fresh.FACTS)
    assert all(facts.count(fact) == 2 for fact in fresh.FACTS)
    assert facts != sorted(facts) and facts == fresh.facts_in_order()


# ------------------------------------------------------------------ words shared with a ruling


@pytest.mark.parametrize(
    ("question", "ruling", "names", "longest"),
    [
        ("Can I pay two life twice?", "You may pay two life only once.", (), 3),
        ("Is it gone?", "Nothing alike.", (), 0),
        # The name goes, and the words on both sides of it count as one run.
        ("When Alpha Bear dies do I draw?", "When Alpha Bear dies do nothing.", ("Alpha Bear",), 3),
        ("Does Kira block?", "Kira, Bold One does block.", ("Kira, Bold One",), 2),
        ("Does Night exile it?", "Does Night exile it", ("Day // Night",), 3),
        ("I DON\u2019T know", "i don't know", (), 3),
        ("a b c a b c d", "a b c d", (), 4),
        ("Bear with me", "Bear with me", (), 3),
        ("Does it hit Alpha Bear?", "If it hit Alpha Bear", ("Alpha Bear",), 2),
        ("Bear Alpha Bear Bear", "Bear Bear", ("Alpha Bear", "Alpha"), 2),
        # A name with no word in it takes nothing out.
        ("a b", "a b", ("\u2026",), 2),
    ],
)
def test_the_longest_run_of_shared_words(question, ruling, names, longest):
    assert fresh.shared_run(question, ruling, names) == longest


# ------------------------------------------------------------------ a whole made-up set


def cite(place: int) -> dict:
    return {
        "card": f"Card {place}",
        "card_id": str(place),
        "place": place,
        "sha256": sha(f"rule {place}"),
        "same_text": 1,
    }


def ruling(number: int, answer: dict, split: str = "tuning") -> dict:
    return {
        "id": f"ruling-{number:02d}",
        "kind": "ruling",
        "split": split,
        "text": f"Does made-up rule number {number} hold?",
        "how": "Its ruling settles it.",
        "answer": answer,
        "parts": [{"says": f"What rule {number} says.", "rulings": [cite(number)], "texts": []}],
    }


def meaning(number: int, split: str = "tuning") -> dict:
    return {
        "id": f"meaning-{number:02d}",
        "kind": "meaning",
        "split": split,
        "text": f"Which cards do made-up thing number {number}?",
        "answer_form": "cards",
        "rule": "Right: the card itself does the made-up thing. Wrong: it only talks of it.",
    }


def mixed(number: int, split: str = "tuning") -> dict:
    return {
        "id": f"mixed-{number:02d}",
        "kind": "mixed",
        "split": split,
        "text": f"Which red cards do made-up thing number {number}?",
        "answer_form": "cards",
        "rule": "Right: the card itself does the made-up thing. Wrong: it only talks of it.",
        "facts": fresh.FACTS[number % len(fresh.FACTS)],
        "shared": [],
        "query": "SELECT cards.card_id, cards.name FROM cards "
        "JOIN card_colour ON card_colour.card_id = cards.card_id WHERE card_colour.colour = 'R'",
        "meet": 7,
    }


def from_template(kind: str, number: int) -> dict:
    return {
        "id": f"{kind}-{13 + (number - 1) // 4}-{1 + (number - 1) % 4}",
        "kind": kind,
        "split": "held_back",
        "text": f"A made-up {kind} question, number {number}?",
        "answer": {"kind": "none"},
    }


def side(kind, maker, tuning, held) -> list[dict]:
    return [maker(n, "tuning" if n <= tuning else "held_back") for n in range(1, tuning + held + 1)]


RIGHT, WRONG = "Right: the card itself does the made-up thing.", "Wrong: it only talks of it."
RULE = f"{RIGHT} {WRONG}"
NO_RULE = "its definition doesn't say what counts as right and what as wrong"
MADE = {
    "rulings": {
        "drawn_from": 500,
        "looked_at": 90,
        "skipped": {"states no rule to ask about": 20},
        "doubted": {"skipped": 3, "reworded": 2, "kept": 1},
        "written": 70,
        "same_ruling": 65,
        "dropped": {"the second answer differs": 4, "not needed": 6},
    },
    "definitions": {
        "cards_marked": 8,
        "that_count": 4,
        "must_agree": 7,
        "marked_alike": 310,
        "written_again": 1,
    },
    "second_way": 48,
    "opened": {"stayed": 0, "left": 0},
    "reworded": 0,
}


def whole_set() -> list[dict]:
    """148 made-up questions: 8 yes, 8 no and 4 numbers for tuning, and twice that held back."""
    answers = [YES] * 8 + [NO] * 8 + [{"kind": "count", "count": 3}] * 4
    rulings = [
        ruling(n, answers[(n - 1) % 20], "tuning" if n <= 20 else "held_back") for n in range(1, 61)
    ]
    templated = [from_template(kind, n) for kind in golden.TYPES for n in range(1, 9)]
    return [
        *rulings,
        *side("meaning", meaning, 6, 14),
        *side("mixed", mixed, 6, 14),
        *templated,
    ]


@pytest.fixture
def sealed_set() -> tuple[dict, dict]:
    return fresh.seal(whole_set(), "made-up templates", "a made-up second way", KEY, MADE)


def test_a_whole_set_passes(sealed_set):
    record, sealed = sealed_set
    assert fresh.check(record, sealed) == [] and fresh.check(record) == []
    assert len(record["tuning"]) == 32 and len(record["held_back"]) == 116


def test_the_record_keeps_only_the_id_and_kind_of_a_held_back_question(sealed_set):
    record, sealed = sealed_set
    text = json.dumps(record)
    assert all(set(one) == {"id", "kind"} for one in record["held_back"])
    for question in sealed["questions"]:
        assert question["text"] not in text
    assert "made-up templates" not in text and "second way" not in text and KEY not in text


def test_the_hash_covers_the_held_back_questions_and_all_behind_them(sealed_set):
    record, sealed = sealed_set
    body = {name: sealed[name] for name in ("questions", "templates", "second_way", "draw_key")}
    text = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    assert record["held_back_sha256"] == sha(text)
    wrong = ["the sealed questions do not match the record's hash"]
    for at in range(len(sealed["questions"])):
        for name in sealed["questions"][at]:
            spoilt = copy.deepcopy(sealed)
            spoilt["questions"][at][name] = "changed"
            assert fresh.check(record, spoilt) == wrong, name
    for name in ("templates", "second_way", "draw_key"):
        assert fresh.check(record, {**sealed, name: "changed"}) == wrong
    assert fresh.check(record, {**sealed, "held_back_sha256": "0" * 64}) == [
        "the sealed file names another hash than the record"
    ]


def spoil(record: dict, change) -> list[str]:
    spoilt = copy.deepcopy(record)
    change(spoilt)
    return fresh.check(spoilt)


def test_the_check_names_what_is_wrong_with_the_record(sealed_set):
    record, _ = sealed_set
    whole = whole_set()[30]
    assert spoil(record, lambda r: r.update(seed="another")) == [
        "seed: 'another' recorded, 'topdeck-fresh-2026-12-28' now"
    ]
    assert spoil(record, lambda r: r["held_back"].__setitem__(0, whole)) == [
        "the record keeps more of a held-back question than its id and kind"
    ]
    assert spoil(record, lambda r: r["tuning"].append(whole)) == [
        "a held-back question stands in the record in full"
    ]
    assert spoil(record, lambda r: r["held_back"].pop()) == [
        "none: {'tuning': 0, 'held_back': 7} in the record, not {'tuning': 0, 'held_back': 8}"
    ]
    assert spoil(record, lambda r: r["held_back"][1].update(r["held_back"][0])) == [
        "two questions share an id"
    ]
    assert spoil(record, lambda r: r["tuning"][0].update(answer=NO)) == [
        "the tuning ruling questions are not half yes and half no"
    ]


def test_the_record_holds_its_own_parts_and_nothing_else(sealed_set):
    """A sealed word could stand under any new name, so the message doesn't repeat it."""
    record, _ = sealed_set
    apart = ["the record lacks a part, or holds something else beside them"]
    assert spoil(record, lambda r: r.update(draw_key="made up")) == apart
    for part in (
        "snapshot",
        "sources_snapshot",
        "seed",
        "made",
        "held_back_sha256",
        "tuning",
        "held_back",
    ):
        assert spoil(record, lambda r, part=part: r.pop(part)) == apart


def test_the_record_names_the_sealed_questions_and_accounts_for_their_making(sealed_set):
    record, sealed = sealed_set
    for at, name in (
        (0, "ruling-99"),
        (0, "ruling-1"),
        (0, "ruling-61"),
        (-1, "none-15-1"),
        (-1, "none-14-0"),
        (-1, "none-14-5"),
        (-1, "a word"),
    ):
        renamed = copy.deepcopy(record)
        renamed["held_back"][at]["id"] = name
        assert fresh.check(renamed) == ["a question has an id that is none of the set's"]
    changed = copy.deepcopy(record)
    first, second = changed["held_back"][0], changed["held_back"][-1]
    first["kind"], second["kind"] = second["kind"], first["kind"]
    assert fresh.check(changed) == []
    assert fresh.check(changed, sealed) == [
        "the sealed questions are not the ones the record lists"
    ]
    assert spoil(record, lambda r: r["made"].update(second_way=47)) == [
        "not every template question was worked out a second way"
    ]


@pytest.mark.parametrize("value", ["", None, "0" * 63, "0" * 65, "g" * 64])
def test_the_record_holds_a_hash_of_the_held_back_side(value, sealed_set):
    record, _ = sealed_set
    assert spoil(record, lambda r: r.update(held_back_sha256=value)) == [
        "the record holds no hash of the held-back questions"
    ]


def test_each_fact_is_leant_on_twice_over_both_sides():
    questions = whole_set()
    held = [q for q in questions if q["kind"] == "mixed" and q["split"] == "held_back"]
    other = next(q for q in held if q["facts"] != held[0]["facts"])
    other["facts"] = held[0]["facts"]
    record, sealed = fresh.seal(questions, "t", "s", KEY, MADE)
    assert fresh.check(record) == []
    assert fresh.check(record, sealed) == [
        "the Mixed questions don't lean on the facts the seed gave them"
    ]


def test_the_numbers_are_counted_over_both_sides():
    """Twelve of the 60 may be answered with a number, and 14 may not, wherever they sit."""
    questions = whole_set()
    held = [q for q in questions if q["kind"] == "ruling" and q["split"] == "held_back"]
    for wanted in (YES, NO):
        next(q for q in held if q["answer"] == wanted)["answer"] = {"kind": "count", "count": 4}
    record, sealed = fresh.seal(questions, "t", "s", KEY, MADE)
    assert fresh.check(record) == []
    assert fresh.check(record, sealed) == [
        "more than 12 ruling questions are answered with a number"
    ]


def test_a_fault_of_the_tuning_side_is_named_once(sealed_set):
    questions = whole_set()
    questions[0]["answer"] = NO
    record, sealed = fresh.seal(questions, "t", "s", KEY, MADE)
    wrong = ["the tuning ruling questions are not half yes and half no"]
    assert fresh.check(record) == fresh.check(record, sealed) == wrong


def test_the_sealed_side_is_checked_against_the_tuning_side_too():
    questions = whole_set()
    questions[25]["text"] = questions[0]["text"].upper()
    record, sealed = fresh.seal(questions, "t", "s", KEY, MADE)
    assert fresh.check(record) == []
    assert fresh.check(record, sealed) == ["two questions have the same words"]
    questions = whole_set()
    questions[25]["parts"][0]["rulings"].append(cite(1))
    record, sealed = fresh.seal(questions, "t", "s", KEY, MADE)
    assert fresh.check(record, sealed) == ["one ruling settles two questions"]
    questions = whole_set()
    questions[20]["answer"] = NO
    record, sealed = fresh.seal(questions, "t", "s", KEY, MADE)
    assert fresh.check(record, sealed) == [
        "the held_back ruling questions are not half yes and half no"
    ]


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"looked_at": 91}, "the rulings looked at are not those skipped and those written"),
        (
            {"dropped": {"not needed": 9}},
            "the ruling questions written are not those dropped and those used",
        ),
        (
            {"skipped": {"it was dull": 20}},
            "a ruling was skipped or dropped for a reason that is not on the list",
        ),
        (
            {"dropped": {"it was dull": 10}, "same_ruling": 60},
            "a ruling was skipped or dropped for a reason that is not on the list",
        ),
    ],
)
def test_the_account_of_the_making_must_add_up(change, said):
    assert fresh.made_problems(MADE) == []
    assert fresh.made_problems({**MADE, "rulings": {**MADE["rulings"], **change}}) == [said]


@pytest.mark.parametrize(
    "spoiled",
    [
        {},
        {name: what for name, what in MADE.items() if name != "opened"},
        {**MADE, "note": "All of them are good."},
        {**MADE, "rulings": {**MADE["rulings"], "note": 1}},
        {**MADE, "definitions": {}},
        {**MADE, "opened": {"stayed": 0}},
        None,
        5,
        list(MADE),
        {**MADE, "opened": 9},
        {**MADE, "opened": ["stayed", "left"]},
    ],
)
def test_the_account_holds_every_part_and_nothing_beside(spoiled):
    assert fresh.made_problems(spoiled) == [
        "the account of the making lacks a part, or holds something else beside them"
    ]


def test_the_account_counts_no_more_than_there_are():
    said = "more questions rest on the same ruling for both helpers than passed"
    for same, found in ((66, []), (67, [said])):
        assert (
            fresh.made_problems({**MADE, "rulings": {**MADE["rulings"], "same_ruling": same}})
            == found
        )
    said = "more questions were open already than are for tuning"
    for stayed, found in ((32, []), (33, [said])):
        assert fresh.made_problems({**MADE, "opened": {"stayed": stayed, "left": 9}}) == found


@pytest.mark.parametrize(
    "doubted",
    [
        {},
        {"skipped": 3, "reworded": 2},
        {"skipped": 3, "reworded": 2, "kept": 1, "lost": 0},
        {"skipped": 21, "reworded": 0, "kept": 0},
        {"skipped": 0, "reworded": 70, "kept": 1},
        {"skipped": 0, "reworded": 1, "kept": 70},
    ],
)
def test_what_became_of_the_doubted_questions_must_add_up(doubted):
    changed = {**MADE, "rulings": {**MADE["rulings"], "doubted": doubted}}
    said = "what became of the doubted questions doesn't add up"
    assert fresh.made_problems(changed) == [said]


@pytest.mark.parametrize(
    "doubted",
    [{"skipped": 20, "reworded": 0, "kept": 0}, {"skipped": 0, "reworded": 69, "kept": 1}],
)
def test_as_many_doubted_questions_as_there_are_is_not_too_many(doubted):
    assert fresh.made_problems({**MADE, "rulings": {**MADE["rulings"], "doubted": doubted}}) == []


@pytest.mark.parametrize("value", ["35", None, -1, 1.0, True, {}, {"any words": 1}])
def test_the_account_holds_counts_and_nothing_else(value):
    said = ["the account of the making holds something that is not a count"]
    assert fresh.made_problems({**MADE, "reworded": value}) == said
    tested = {**MADE["definitions"], "written_again": value}
    assert fresh.made_problems({**MADE, "definitions": tested}) == said
    assert fresh.made_problems({**MADE, "opened": {"stayed": 0, "left": value}}) == said
    assert fresh.made_problems({**MADE, "rulings": {**MADE["rulings"], "written": value}}) == said
    doubted = {**MADE["rulings"]["doubted"], "kept": value}
    changed = {**MADE, "rulings": {**MADE["rulings"], "doubted": doubted}}
    assert fresh.made_problems(changed) == said


@pytest.mark.parametrize("part", ["skipped", "doubted", "dropped"])
def test_a_part_of_the_account_is_not_one_count(part):
    changed = {**MADE, "rulings": {**MADE["rulings"], part: 1}}
    said = ["the account of the making holds something that is not a count"]
    assert fresh.made_problems(changed) == said


@pytest.mark.parametrize(
    ("name", "true"), [("cards_marked", 8), ("that_count", 4), ("must_agree", 7)]
)
def test_the_definitions_were_tested_on_as_many_cards_as_the_rules_say(name, true):
    said = ["the definitions were not tested on as many cards as the rules say"]
    for value, found in ((true - 1, said), (true, []), (true + 1, said)):
        tested = {**MADE["definitions"], name: value}
        assert fresh.made_problems({**MADE, "definitions": tested}) == found


def test_no_more_was_looked_at_or_worded_anew_than_there_was():
    said = "more was looked at or worded anew than there was"
    for drawn, again, reworded, found in (
        (90, 40, 32, []),
        (89, 40, 32, [said]),
        (90, 41, 32, [said]),
        (90, 40, 33, [said]),
    ):
        made = {
            **MADE,
            "rulings": {**MADE["rulings"], "drawn_from": drawn},
            "definitions": {**MADE["definitions"], "written_again": again},
            "reworded": reworded,
        }
        assert fresh.made_problems(made) == found


@pytest.mark.parametrize(("alike", "wrong"), [(279, True), (280, False), (320, False), (321, True)])
def test_the_two_helpers_marked_enough_cards_alike(alike, wrong):
    """Forty definitions of eight cards are 320 cards, and seven of each eight are 280."""
    tested = {**MADE["definitions"], "marked_alike": alike}
    said = "the two helpers marked too few cards alike, or more than there were"
    assert fresh.made_problems({**MADE, "definitions": tested}) == [said] * wrong


def test_a_doubted_question_was_skipped_reworded_or_kept():
    written = {1: {"text": "Same words? "}, 2: {"text": "New words?"}, 4: {"text": "Newer?"}}
    first = {"1": " Same words?", "2": "Old words?", "3": "Gone?", "4": "Older?"}
    became = fresh.after_doubts(first, written, {3: "too close to another question"})
    assert became == {"skipped": 1, "reworded": 2, "kept": 1}
    with pytest.raises(ValueError, match="neither written nor skipped"):
        fresh.after_doubts({"9": "Lost?"}, written, {})


def test_every_template_question_is_worked_out_a_second_way():
    assert fresh.made_problems({**MADE, "second_way": 47}) == [
        "not every template question was worked out a second way"
    ]


# ------------------------------------------------------------------ the rules of one question


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"answer": {"kind": "values", "values": ["maybe"]}}, "is not a yes, a no or a whole"),
        ({"answer": {"kind": "count", "count": -1}}, "is not a yes, a no or a whole number"),
        ({"answer": {"kind": "count", "count": True}}, "is not a yes, a no or a whole number"),
        ({"answer": {"kind": "count", "count": 3, "more": 1}}, "is not a yes, a no or a whole"),
        ({"answer": {"kind": "values", "count": 3}}, "is not a yes, a no or a whole number"),
        ({"answer": {"kind": "cited"}}, "is not a yes, a no or a whole number"),
        ({"parts": []}, "must rest on one ruling, or on others that say the same alone"),
        (
            {"parts": [{"says": "It.", "rulings": [cite(n)], "texts": []} for n in (1, 2)]},
            "must rest on one ruling, or on others that say the same alone",
        ),
        ({"parts": [{"says": " ", "rulings": [cite(1)], "texts": []}]}, "says what it settles"),
        ({"parts": [{"says": "It.", "rulings": [], "texts": []}]}, "official rulings only"),
        ({"parts": [{"says": "It.", "rulings": [cite(1)], "texts": [cite(1)]}]}, "rulings only"),
        ({"parts": [{"says": "It.", "rulings": [cite(1), cite(1)], "texts": []}]}, "ruling twice"),
        ({"text": "It holds."}, "is not a question"),
        ({"split": "somewhere"}, "its kind or its side is not one there is"),
        ({"kind": "opinion"}, "its kind or its side is not one there is"),
        ({"more": 1}, "holds ['id', 'kind', 'split', 'text', 'how', 'answer', 'parts', 'more']"),
    ],
)
def test_a_ruling_question_that_breaks_a_rule_is_named(change, said):
    assert fresh.problems([ruling(1, YES)]) == []
    (found,) = fresh.problems([{**ruling(1, YES), **change}])
    assert found.startswith("ruling-01: ") and said in found


@pytest.mark.parametrize("name", fresh.RULING_KEEPS[3:])
def test_a_question_with_a_part_missing_is_named_and_not_read_further(name):
    short = {part: what for part, what in ruling(1, YES).items() if part != name}
    (found,) = fresh.problems([short])
    assert found.startswith("ruling-01: holds ")


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"answer_form": "values"}, "asks for something other than cards"),
        ({"rule": "The card itself does the made-up thing to someone."}, "definition doesn't say"),
        ({"rule": f"{RIGHT} It doesn't talk of it only."}, NO_RULE),
        ({"rule": f"Right: it does. {WRONG}"}, NO_RULE),
        ({"rule": f"{RIGHT} Wrong: the rest."}, NO_RULE),
        ({"rule": f"{RIGHT[7:]} {WRONG}"}, NO_RULE),
        ({"facts": "price"}, "leans on a fact that is not on the list"),
        ({"query": "SELECT card_id, tag_id FROM card_oracle_tag"}, "its query breaks a rule"),
        ({"meet": 0}, "no card meets its fact"),
        ({"text": "Red cards."}, "is not a question"),
    ],
)
def test_a_mixed_question_that_breaks_a_rule_is_named(change, said):
    assert fresh.problems([mixed(1), meaning(1)]) == []
    (found,) = fresh.problems([{**mixed(1), **change}])
    assert found.startswith("mixed-01: ") and said in found


def test_a_query_that_breaks_two_rules_is_named_once():
    query = "SELECT card_id FROM rulings JOIN card_oracle_tag USING (card_id)"
    assert len(golden.query_problems("it", query, ())) > 1
    assert fresh.problems([{**mixed(1), "query": query}]) == [
        "mixed-01: its query breaks a rule for the proving queries"
    ]


def test_nought_is_an_answer():
    assert fresh.problems([ruling(1, {"kind": "count", "count": 0})]) == []


def test_one_card_is_enough_to_meet_a_fact():
    assert fresh.problems([{**mixed(1), "meet": 1}]) == []


def test_a_meaning_question_holds_no_query():
    (found,) = fresh.problems([{**meaning(1), "query": "SELECT 1"}])
    assert found.startswith("meaning-01: holds ")


# ------------------------------------------------------------------ the second helper


def test_a_question_stays_only_when_both_reach_the_same_answer_from_the_same_ruling():
    one, number = ruling(1, YES), ruling(2, {"kind": "count", "count": 1})
    assert fresh.compare(one, {"answer": "yes", "rulings": [1]}) is None
    assert fresh.compare(number, {"answer": 1, "rulings": [2]}) is None
    assert fresh.compare(one, {"answer": "no", "rulings": [1]}) == "the second answer differs"
    assert fresh.compare(number, {"answer": True, "rulings": [2]}) == "the second answer differs"
    assert fresh.compare(one, {"answer": None, "rulings": []}) == "the second helper could not tell"


def test_a_ruling_only_the_second_helper_named_must_be_looked_at():
    one = ruling(1, YES)
    with pytest.raises(ValueError, match="a ruling the second helper named was not looked at"):
        fresh.compare(one, {"answer": "yes", "rulings": [1, 9]})
    assert fresh.compare(one, {"answer": "yes", "rulings": [1, 9]}, refused=[9]) is None
    assert (
        fresh.compare(one, {"answer": "yes", "rulings": [9]}, refused=[9])
        == "the two rest on different rulings"
    )
    assert (
        fresh.compare(one, {"answer": "yes", "rulings": []}) == "the two rest on different rulings"
    )


def test_a_definition_stands_when_seven_of_eight_cards_are_marked_alike():
    first = [True] * 4 + [False] * 4
    assert fresh.agreed(first, first)
    assert fresh.agreed(first, [False, *first[1:]])
    assert not fresh.agreed(first, [False, False, *first[2:]])
    for one, other in ((first[:7], first[:7]), (first[:7], first), (first, first[:7])):
        with pytest.raises(ValueError, match="a definition is tested on 8 cards"):
            fresh.agreed(one, other)


# ------------------------------------------------------------------ which are used, and the sides


def number(at: int) -> dict:
    return ruling(at, {"kind": "count", "count": at})


def test_the_sixty_are_the_first_that_passed_with_as_many_yes_as_no():
    passed = []
    for at in range(0, 120, 3):
        passed += [ruling(at, YES), ruling(at + 1, NO), number(at + 2)]
    used = fresh.choose(passed)
    answers = [fresh.answer_of(q) for q in used]
    assert len(used) == 60 and answers.count("yes") == answers.count("no") == 24
    assert used == [q for q in passed if q in used]
    assert [q["id"] for q in used if fresh.answer_of(q) == "yes"] == [
        f"ruling-{at:02d}" for at in range(0, 72, 3)
    ]
    assert [a for a in answers if type(a) is int] == list(range(2, 36, 3))


def test_an_odd_number_out_is_left_and_too_few_is_said():
    yes = [ruling(at, YES) for at in range(100, 130)]
    no = [ruling(at, NO) for at in range(200, 230)]
    three = [number(at) for at in range(3)]
    answers = [fresh.answer_of(q) for q in fresh.choose([*three, *yes, *no])]
    assert [a for a in answers if type(a) is int] == [0, 1]
    assert answers.count("yes") == answers.count("no") == 29
    with pytest.raises(fresh.TooFew, match="only 28 questions answered no passed, of 29"):
        fresh.choose([*three, *yes, *no[:28]])


@pytest.mark.parametrize("numbers", range(0, 13, 2))
def test_twenty_go_to_tuning_with_as_many_yes_as_no_on_each_side(numbers):
    each = (60 - numbers) // 2
    questions = [ruling(at, YES if at < each else NO) for at in range(2 * each)]
    questions += [number(at) for at in range(100, 100 + numbers)]
    sides = fresh.ruling_sides(questions)
    assert sides.count("tuning") == 20 and sides.count("held_back") == 40
    for name in ("tuning", "held_back"):
        ours = [fresh.answer_of(q) for q, s in zip(questions, sides, strict=True) if s == name]
        assert ours.count("yes") == ours.count("no")
    turned = fresh.ruling_sides(list(reversed(questions)))
    assert turned == list(reversed(sides))


def test_a_question_that_was_open_is_never_held_back():
    """What was read before the set was final goes to tuning first, whatever the seed says, and
    the rest of tuning is the seed's."""
    questions = [ruling(at, YES if at < 26 else NO) for at in range(52)]
    questions += [number(at) for at in range(100, 108)]
    free = fresh.ruling_sides(questions)
    held = [at for at, side in enumerate(free) if side == "held_back"]
    yes, numbers = [at for at in held if at < 26][:4], [at for at in held if at >= 52][:2]
    sides = fresh.ruling_sides(questions, [*yes, *numbers])
    tuning = {at for at, side in enumerate(sides) if side == "tuning"}
    ours = sorted(
        (at for at in range(26) if at not in yes),
        key=lambda at: by_seed("side", fresh.plain(questions[at]["text"])),
    )
    no = {at for at in range(26, 52) if free[at] == "tuning"}
    assert tuning == {*yes, *ours[:5], *no, *numbers} and len(tuning) == 20
    with pytest.raises(ValueError, match="a question that has been open would be held back"):
        fresh.ruling_sides(questions, range(10))

    named = [meaning(n) for n in range(1, 21)]
    held = [at for at, side in enumerate(fresh.named_sides(named)) if side == "held_back"]
    sides = fresh.named_sides(named, held[:6])
    assert [at for at, side in enumerate(sides) if side == "tuning"] == held[:6]
    with pytest.raises(ValueError, match="a question that has been open would be held back"):
        fresh.named_sides(named, held[:7])


def test_what_was_open_is_counted_as_still_in_or_taken_out():
    questions = [ruling(1, YES), ruling(2, NO), meaning(3)]
    opened = {"rulings": [1, 2, 9], "named": [4, 7]}
    assert fresh.still_open(opened, questions) == {"stayed": 4, "left": 1}
    assert fresh.still_open({"rulings": [], "named": [1, 40]}, questions)["stayed"] == 2
    for seats in ([0], [41], [4, 4]):
        with pytest.raises(ValueError, match="none of the 40, or is named twice"):
            fresh.still_open({"rulings": [], "named": seats}, questions)


def test_the_draw_says_which_rulings_and_answers_there_can_be():
    account = {"drawn_from": 5, "looked_at": 4}
    drawn = [
        {"place": at, "wanted": wanted}
        for at, wanted in enumerate(("yes", "no", "yes", "no", "yes"), start=1)
    ]
    good = [ruling(1, YES), ruling(2, NO), number(3), meaning(5)]
    assert fresh.draw_problems(drawn, good, account) == []
    assert fresh.draw_problems(drawn, [ruling(5, YES)], account) == [
        "ruling-05: rests on no ruling that the draw came to"
    ]
    assert fresh.draw_problems(drawn, [ruling(4, YES)], account) == [
        "ruling-04: comes out another way than the draw asked for"
    ]
    two = ruling(5, NO)
    two["parts"][0]["rulings"].append(cite(4))
    assert fresh.draw_problems(drawn, [two], account) == []
    assert fresh.draw_problems(drawn[:4], good, account) == [
        "the draw holds another number of rulings than the record says"
    ]


def test_the_ids_follow_the_seed_and_not_the_draw():
    questions = [meaning(n) for n in range(1, 21)]
    out = fresh.numbered(questions, fresh.named_sides(questions))
    assert [q["id"] for q in out] == [f"meaning-{n:02d}" for n in range(1, 21)]
    assert [q["text"] for q in out] == sorted(
        (q["text"] for q in questions), key=lambda text: by_seed("id", fresh.plain(text))
    )
    assert sum(q["split"] == "tuning" for q in out) == 6
    assert [q["text"] for q in out] != [q["text"] for q in questions]


# ------------------------------------------------------------------ against the invented graph


NEW_RULES = {
    20: ("Mossback Elder", "An elder counts its own moss before anything else is counted."),
    21: ("Cinderpot Raider", "The raider keeps its haste after the pot is broken."),
    22: ("Old Road Sentinel", "A sentinel on the old road never sleeps while it stands guard."),
    23: ("Mossback Elder", "Three separate mosses may grow on one elder at the same time."),
    24: ("The Wandering Archivist", "The archivist may read a page that has been burned."),
}


@pytest.fixture
def told(invented_graph):
    """The invented graph with five more official rulings, to draw from."""
    connection, schema, _ = invented_graph
    for place, (card, text) in NEW_RULES.items():
        connection.execute(
            f"INSERT INTO {schema}.rulings (ruling_id, card_id, card_source, author, "
            "published_at, text, method) SELECT %s, card_id, 'invented', 'wotc', '2026-01-01', "
            f"%s, 'given' FROM {schema}.cards WHERE name = %s",
            (place, text, card),
        )
    connection.commit()
    return connection, schema


@pytest.fixture
def small_sizes(monkeypatch):
    """A set small enough to work out by hand: two ruling questions, one of each other kind and
    one template of each type."""
    monkeypatch.setattr(fresh, "SIZES", {"ruling": (0, 2), "meaning": (0, 1), "mixed": (0, 1)})
    monkeypatch.setattr(fresh, "FACTS", ("colour",))
    monkeypatch.setattr(fresh, "TEMPLATES_PER_TYPE", 1)
    monkeypatch.setattr(golden, "FILLINGS", 1)
    monkeypatch.setattr(golden, "DOMAINS", dict(SMALL_DOMAINS))


def without_meanings(text: str) -> str:
    """The small templates alone, numbered from 13 as the real ones are, after version 1's 12."""
    return text[text.index("[[template]]") :].replace('-t"\n', '-13"\n')


def small_files(connection, schema) -> dict:
    """What the two helpers would have written for the small set."""
    connection.execute(f"SET search_path TO {schema}")
    drawn = fresh.draw(connection.execute(fresh.OFFICIAL).fetchall(), KEY)
    connection.rollback()
    rulings, second = [], {}
    for one in drawn:
        rulings.append(
            {
                "place": one["place"],
                "text": f"Made-up question {one['place']}?",
                "how": "Its ruling settles it.",
                "answer": one["wanted"],
                "parts": [{"says": "What it settles.", "rulings": [[one["card"], one["place"]]]}],
            }
        )
        second[str(one["place"])] = {"answer": one["wanted"], "rulings": [one["place"]]}
    marks = [True] * 4 + [False] * 4
    about = {"rule": RULE, "first": marks}
    templates = without_meanings(SMALL)
    built = fresh.template_questions(connection, templates, schema)
    return {
        "rulings.json": rulings,
        "skips.json": {},
        "second.json": second,
        "refused.json": {},
        "doubted.json": {},
        "opened.json": {"rulings": [], "named": []},
        "reworded.json": {},
        "named.json": [
            {"kind": "meaning", "text": "Which cards mean it?", "rewritten": True, **about}
            | {"second": marks},
            {"kind": "mixed", "text": "Which white cards mean it?", "rewritten": False, **about}
            | {"second": [False, *marks[1:]], "facts": "colour", "shared": ["colour"]}
            | {
                "query": "SELECT cards.card_id, cards.name FROM cards JOIN card_colour ON "
                "card_colour.card_id = cards.card_id AND card_colour.colour = 'W'"
            },
        ],
        "second_way.json": {q["id"]: q["answer"] for q in built},
        "templates.toml": templates,
        "second_way.py": "# made up\n",
        "draw_key.txt": KEY + "\n",
    }


@pytest.fixture
def small_made(told, small_sizes):
    connection, schema = told
    return connection, schema, small_files(connection, schema)


@pytest.mark.db
def test_the_record_is_made_from_what_the_two_helpers_wrote(small_made):
    connection, schema, files = small_made
    record, sealed = fresh.make(connection, files, [], [], schema)
    written = len(files["rulings.json"])
    assert record["made"] == {
        "rulings": {
            "drawn_from": written,
            "looked_at": written,
            "skipped": {},
            "doubted": {"skipped": 0, "reworded": 0, "kept": 0},
            "written": written,
            "same_ruling": written,
            "dropped": {"not needed": written - 2},
        },
        "definitions": {
            "cards_marked": 8,
            "that_count": 4,
            "must_agree": 7,
            "marked_alike": 15,
            "written_again": 1,
        },
        "second_way": 6,
        "opened": {"stayed": 0, "left": 0},
        "reworded": 0,
    }
    assert record["tuning"] == [] and len(record["held_back"]) == 10
    first = {fresh.answer_of(q): q for q in sealed["questions"] if q["kind"] == "ruling"}
    assert set(first) == {"yes", "no"}
    for wanted, question in first.items():
        place = next(one["place"] for one in files["rulings.json"] if one["answer"] == wanted)
        assert question["text"] == f"Made-up question {place}?"
    (white,) = [q for q in sealed["questions"] if q["kind"] == "mixed"]
    connection.execute(f"SET search_path TO {schema}")
    (count,) = connection.execute("SELECT count(*) FROM card_colour WHERE colour = 'W'").fetchone()
    assert white["meet"] == count > 0


def named_another(second: dict) -> None:
    next(iter(second.values()))["rulings"].append(999)


def change_files(files: dict, name: str, change) -> dict:
    spoilt = copy.deepcopy(files)
    change(spoilt[name])
    return spoilt


@pytest.mark.db
@pytest.mark.parametrize(
    ("name", "change", "said"),
    [
        ("rulings.json", lambda f: f.pop(0), "are not the first ones drawn"),
        ("rulings.json", lambda f: f[0].update(answer="maybe"), "comes out another way"),
        (
            "rulings.json",
            lambda f: f[0].update(parts=f[1]["parts"]),
            "doesn't rest on the ruling it was drawn from",
        ),
        (
            "rulings.json",
            lambda f: f[0]["parts"][0]["rulings"].append(["No Such Card", 999]),
            "^a written question names a ruling that is not on the card it says$",
        ),
        ("second.json", lambda f: named_another(f), "^a ruling the second helper named was not lo"),
        ("rulings.json", lambda f: f[0].update(text=f[1]["text"]), "the same words"),
        (
            "named.json",
            lambda f: f[1].update(first=[True] * 8),
            "^question 2 of the 40: the two helpers read its definition differently$",
        ),
        (
            "named.json",
            lambda f: f[0].update(first=[True] * 5 + [False] * 3),
            "^question 1 of the 40: its last test was not on 4 cards that count$",
        ),
        ("named.json", lambda f: f[1].update(shared=["not_there"]), "a meaning that is not writ"),
        ("named.json", lambda f: f[1].update(facts="set"), "the facts the seed gave them"),
        ("named.json", lambda f: f.pop(0), "0 meaning questions, not 1"),
        ("reworded.json", lambda f: f.update({"ruling-01": "Is it?"}), "^only a tuning question"),
        (
            "second_way.json",
            lambda f: f.update({"count-13-1": None}),
            "a second way is another one",
        ),
    ],
)
def test_what_the_helpers_wrote_is_refused_when_it_breaks_a_rule(small_made, name, change, said):
    connection, schema, files = small_made
    if said == "the same words":
        # Only the questions that are used are compared, so make the two used ones alike.
        used = [next(o for o in files[name] if o["answer"] == a) for a in ("yes", "no")]
        used[0]["text"] = used[1]["text"]
    with pytest.raises((ValueError, IndexError), match=said):
        broken = files if said == "the same words" else change_files(files, name, change)
        fresh.make(connection, broken, [], [], schema)


@pytest.mark.db
def test_a_skipped_ruling_is_counted_and_its_reason_must_be_on_the_list(small_made):
    connection, schema, files = small_made
    last = files["rulings.json"].pop()
    files["skips.json"] = {str(last["place"]): "states no rule to ask about"}
    record, _ = fresh.make(connection, files, [], [], schema)
    assert record["made"]["rulings"]["skipped"] == {"states no rule to ask about": 1}
    files["skips.json"] = {str(last["place"]): "it was dull"}
    with pytest.raises(ValueError, match="for a reason that is not on the list"):
        fresh.make(connection, files, [], [], schema)


@pytest.mark.db
def test_a_question_the_two_disagree_on_is_dropped_counted_and_never_used(small_made):
    connection, schema, files = small_made
    written = files["rulings.json"]
    places = [one["place"] for one in written if one["answer"] == "yes"]
    files["second.json"][str(places[0])]["answer"] = "no"
    record, sealed = fresh.make(connection, files, [], [], schema)
    assert record["made"]["rulings"]["dropped"] == {
        "the second answer differs": 1,
        "not needed": len(written) - 3,
    }
    texts = {question["text"] for question in sealed["questions"]}
    assert f"Made-up question {places[0]}?" not in texts
    assert f"Made-up question {places[1]}?" in texts


@pytest.mark.db
def test_a_question_answered_with_a_number_need_not_come_out_as_the_draw_asked(small_made):
    connection, schema, files = small_made
    last = files["rulings.json"][-1]
    last["answer"] = files["second.json"][str(last["place"])]["answer"] = 3
    record, _ = fresh.make(connection, files, [], [], schema)
    # One number alone is an odd one out, so it passes and isn't needed.
    assert record["made"]["rulings"]["dropped"] == {"not needed": len(files["rulings.json"]) - 2}
    kept = fresh.as_kept(connection, files["rulings.json"], schema)
    assert kept[-1]["answer"] == {"kind": "count", "count": 3}
    assert kept[0]["answer"] == {
        "kind": "values",
        "values": [files["rulings.json"][0]["answer"]],
    }


def test_a_tuning_question_is_reworded_where_it_stands_and_no_other_is():
    questions = whole_set()
    before = copy.deepcopy(questions)
    fresh.reword(questions, {"ruling-02": "Does it hold, in other words?"})
    before[1]["text"] = "Does it hold, in other words?"
    assert questions == before
    for name in ("ruling-21", "lookup-new-1", "ruling-99"):
        with pytest.raises(ValueError, match="only a tuning question may be reworded"):
            fresh.reword(questions, {name: "Does it?"})
    assert questions == before


@pytest.mark.db
def test_a_question_asked_before_is_refused(small_made):
    connection, schema, files = small_made
    with pytest.raises(ValueError, match="a new question was asked before"):
        fresh.make(connection, files, [], ["which cards MEAN it"], schema)


@pytest.mark.db
def test_the_graph_check_names_a_ruling_that_moved_and_words_it_shares(told):
    connection, schema = told
    card, said = NEW_RULES[21]
    run_of = {"id": "ruling-01", "kind": "ruling", "text": "Does it keep haste?"}

    def found(text="Does it keep haste?", says="It keeps it.", **change):
        with connection.transaction(force_rollback=True), connection.cursor() as cursor:
            run = fresh.read_only(connection, cursor, schema)
            good = fresh.chosen.cite_ruling(run, "t", card, 21)
        parts = [{"says": says, "rulings": [{**good, **change}], "texts": []}]
        return fresh.graph_problems(connection, [{**run_of, "text": text, "parts": parts}], schema)

    assert found() == []
    # Five words in a row pass and six don't.
    assert found(text="Its haste after the pot is what?") == [
        "ruling-01: repeats a ruling's own words"
    ]
    assert found(text="Its haste after the pot was what?") == []
    assert found(says=said) == ["ruling-01: repeats a ruling's own words"]
    assert found(sha256="0" * 64) == ["ruling-01: a ruling it rests on says something else"]
    assert found(place=20) == ["ruling-01: a ruling it rests on is no longer there"]
    assert found(place=999) == ["ruling-01: a ruling it rests on is no longer there"]


@pytest.mark.db
def test_the_graph_check_counts_the_cards_that_meet_a_fact(told):
    connection, schema = told
    question = mixed(1)
    connection.execute(f"SET search_path TO {schema}")
    (red,) = connection.execute("SELECT count(*) FROM card_colour WHERE colour = 'R'").fetchone()
    connection.rollback()
    assert fresh.graph_problems(connection, [{**question, "meet": red}], schema) == []
    assert fresh.graph_problems(connection, [{**question, "meet": red + 1}], schema) == [
        "mixed-01: another number of cards meet its fact"
    ]
    writes = "WITH gone AS (DELETE FROM card_colour RETURNING 1) SELECT card_id, name FROM cards"
    assert fresh.graph_problems(connection, [{**question, "query": writes}], schema) == [
        "mixed-01: the graph refuses its query"
    ]


@pytest.mark.db
def test_the_graph_is_only_read(told):
    connection, schema = told
    with connection.transaction(force_rollback=True), connection.cursor() as cursor:
        fresh.read_only(connection, cursor, schema)
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            cursor.execute("DELETE FROM rulings")


def test_a_new_template_adds_no_shared_meaning_and_takes_no_old_id():
    folder = ROOT / golden.TEMPLATES
    library = fresh.library_of(without_meanings(SMALL), folder)
    assert len(library.templates) == 6 and "as_of" in library.meanings
    with pytest.raises(ValueError, match="a new template adds a shared meaning"):
        fresh.library_of(SMALL, folder)
    old = golden.load(folder).templates[0].id
    with pytest.raises(ValueError, match="a new template takes the id of an old one"):
        fresh.library_of(without_meanings(SMALL).replace("lookup-13", old), folder)


# ------------------------------------------------------------------ the command


@pytest.fixture
def folder(small_made, tmp_path) -> tuple[str, Path]:
    """The small set as the helpers' folder, and the invented graph's schema."""
    _, schema, files = small_made
    for name, what in files.items():
        text = what if isinstance(what, str) else json.dumps(what)
        (tmp_path / name).write_text(text)
    return schema, tmp_path


@pytest.mark.db
def test_the_command_makes_checks_and_names_a_change(folder, tmp_path, database_url, capsys):
    schema, source = folder
    results, sealed = tmp_path / "out/fresh.json", tmp_path / "sealed/held.json"
    again = {"url": database_url, "schema": schema}
    assert cli.check_fresh(results, sealed, source, **again) == 0
    said = capsys.readouterr().out.strip().splitlines()
    assert said[0] == f"Recorded in {results}, with the held-back side sealed in {sealed}."
    assert said[2] == "10 new questions: 0 for tuning, 10 held back."
    for path in (results, sealed):
        kept = json.loads(path.read_text())
        assert path.read_text() == json.dumps(kept, indent=2, ensure_ascii=False) + "\n"
    assert said[-1] == (
        f"All 10 match {results} and the graph: the 0 for tuning whole, the 10 held back by "
        "their hash."
    )
    assert cli.check_fresh(results, sealed, **again) == 0
    capsys.readouterr()

    held = json.loads(sealed.read_text())
    held["questions"][0]["how"] = "Another reason."
    sealed.write_text(json.dumps(held))
    assert cli.check_fresh(results, sealed, **again) == 1
    said = capsys.readouterr().out
    assert "\nWhere it fails:\n  - the sealed questions do not match the record's hash\n" in said
    assert said.strip().splitlines()[-1] == f"The new questions do not match {results}."
    for question in held["questions"]:
        assert question["text"] not in said

    sealed.write_text("{")
    assert cli.check_fresh(results, sealed, **again) == 1
    assert capsys.readouterr().out.startswith(f"The record at {sealed} is not valid JSON: ")

    sealed.unlink()
    assert cli.check_fresh(results, sealed, **again) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        f"The 0 for tuning match {results} and the graph. The 10 held back are only listed "
        f"there: {sealed} is not here, so nothing else about them was checked."
    )


@pytest.mark.db
@pytest.mark.parametrize(
    ("key", "said"),
    [("z" * 32, "rests on no ruling that the draw came to"), ("", "the draw's key needs 32")],
)
def test_the_command_draws_again_with_the_sealed_key(
    key, said, folder, tmp_path, database_url, capsys
):
    """Every hash is right here, and only the key is another one."""
    schema, source = folder
    results, sealed = tmp_path / "fresh.json", tmp_path / "held.json"
    again = {"url": database_url, "schema": schema}
    assert cli.check_fresh(results, sealed, source, **again) == 0
    record, held = json.loads(results.read_text()), json.loads(sealed.read_text())
    held["draw_key"] = key
    held["held_back_sha256"] = golden.digest(fresh.sealed_body(held))
    record["held_back_sha256"] = held["held_back_sha256"]
    record["made"]["rulings"] |= {"looked_at": 2, "written": 2, "same_ruling": 2, "dropped": {}}
    results.write_text(json.dumps(record))
    sealed.write_text(json.dumps(held))
    capsys.readouterr()
    assert cli.check_fresh(results, sealed, **again) == 1
    assert said in capsys.readouterr().out


@pytest.mark.db
def test_the_command_checks_the_sealed_side_against_the_graph(
    folder, tmp_path, database_url, capsys
):
    """A sealed side whose hash is right, over a graph that has moved on."""
    schema, source = folder
    results, sealed = tmp_path / "fresh.json", tmp_path / "held.json"
    again = {"url": database_url, "schema": schema}
    assert cli.check_fresh(results, sealed, source, **again) == 0
    held = json.loads(sealed.read_text())["questions"]
    place = next(q for q in held if q["kind"] == "ruling")["parts"][0]["rulings"][0]["place"]
    with cli.graph.connect(database_url) as connection:
        connection.execute(
            f"UPDATE {schema}.rulings SET text = 'Moved on.' WHERE ruling_id = %s", (place,)
        )
        connection.execute(
            f"DELETE FROM {schema}.card_type WHERE card_id IN "
            f"(SELECT card_id FROM {schema}.cards WHERE name = 'Old Road Sentinel')"
        )
    capsys.readouterr()
    assert cli.check_fresh(results, sealed, **again) == 1
    said = capsys.readouterr().out
    assert ": a ruling it rests on says something else" in said
    assert "count-13-1: the graph gives another question or answer" in said


@pytest.mark.db
def test_nothing_is_recorded_when_what_was_written_breaks_a_rule(
    folder, tmp_path, database_url, capsys
):
    schema, source = folder
    (source / "second.json").write_text("{}")
    results, sealed = tmp_path / "out/fresh.json", tmp_path / "sealed/held.json"
    assert cli.check_fresh(results, sealed, source, url=database_url, schema=schema) == 1
    said = capsys.readouterr().out
    assert said.startswith("The new questions could not be built: ") and said.count("\n") == 1
    assert not results.exists() and not sealed.exists()


def test_a_graph_that_cannot_be_reached_is_no_pass(sealed_set, tmp_path, capsys):
    record, _ = sealed_set
    results = tmp_path / "fresh.json"
    results.write_text(json.dumps(record))
    nowhere = "postgresql://topdeck:topdeck@127.0.0.1:1/topdeck"
    assert cli.check_fresh(results, tmp_path / "none.json", url=nowhere) == 1
    said = capsys.readouterr().out
    assert "Could not reach the database" in said and "match" not in said


def test_the_command_names_twenty_faults_and_no_more(sealed_set, tmp_path, capsys):
    record, _ = copy.deepcopy(sealed_set)
    for question in record["tuning"]:
        question["kind"] = "opinion"
    results = tmp_path / "fresh.json"
    results.write_text(json.dumps(record))
    assert cli.check_fresh(results, tmp_path / "none.json") == 1
    assert capsys.readouterr().out.count("\n  - ") == 20


def test_the_sealed_side_is_not_checked_without_the_records_of_what_was_asked(
    sealed_set, tmp_path, monkeypatch, capsys
):
    record, sealed = sealed_set
    for name, what in (("fresh.json", record), ("held.json", sealed)):
        (tmp_path / name).write_text(json.dumps(what))
    monkeypatch.setattr(cli, "CHOSEN_RESULTS", tmp_path / "none.json")
    assert cli.check_fresh(tmp_path / "fresh.json", tmp_path / "held.json") == 1
    said = f"There is no record at {tmp_path / 'none.json'} to check against.\n"
    assert capsys.readouterr().out == said


def test_the_command_says_what_is_missing(tmp_path, capsys):
    assert cli.check_fresh(tmp_path / "none.json", tmp_path / "held.json") == 1
    assert capsys.readouterr().out == (
        f"There is no record at {tmp_path / 'none.json'} to check against.\n"
    )
    assert cli.check_fresh(tmp_path / "none.json", tmp_path / "held.json", tmp_path) == 1
    assert capsys.readouterr().out.startswith("Nothing was recorded: ")
    assert not (tmp_path / "held.json").exists()


@pytest.mark.parametrize(
    "name", ["GOLDEN_RESULTS", "CHOSEN_RESULTS", "OUT_OF_SCOPE_RESULTS", "PARAPHRASE_RESULTS"]
)
def test_nothing_is_made_while_a_record_of_what_was_asked_is_missing(name, tmp_path, monkeypatch):
    monkeypatch.setattr(cli, name, tmp_path / "gone.json")
    with pytest.raises(ValueError, match="^There is no record at .*gone.json to check against.$"):
        cli.asked_before()


def test_what_was_asked_before_is_read_from_every_record_of_version_1():
    used, asked = cli.asked_before()
    # Counted apart from the asserts: a failing one prints what it measures.
    rulings, whole = len(used), all(len(one) == 64 for one in used)
    questions, different = len(asked), len({fresh.plain(text) for text in asked})
    assert (rulings, whole) == (27, True)
    # 108 chosen, 20 out of scope, 10 in the bank, 288 from templates and 80 paraphrases.
    assert (questions, different) == (506, 506)


# ------------------------------------------------------------------ the record in the repo


def test_the_new_questions_on_record_keep_every_rule(root):
    record = json.loads((root / fresh.FRESH).read_text())
    assert fresh.check(record, None) == []
    assert (len(record["tuning"]), len(record["held_back"])) == (32, 116)
    asked = {fresh.plain(text) for text in cli.asked_before()[1]}
    assert not asked & {fresh.plain(question["text"]) for question in record["tuning"]}


def test_the_record_is_the_one_that_was_sealed(root):
    """Pinned by hand on the day of the sealing. Nobody can check the held-back side without its
    file, so this is what notices another hash, another id or another word in the open 32."""
    record = json.loads((root / fresh.FRESH).read_text())
    assert record["held_back_sha256"] == (
        "10f4d9b736498daf4c48d22d1867c98ec2ffca3cb046497edc4e6786a18b5e6d"
    )
    assert golden.digest(record) == (
        "47607f94043faacf3fd77f17ca106913c8f45d78f9cc3930100b342de5dfcf1c"
    )


def test_the_record_holds_no_word_of_a_held_back_question(root):
    record = json.loads((root / fresh.FRESH).read_text())
    assert all(set(one) == {"id", "kind"} for one in record["held_back"])
    assert all(question["split"] == "tuning" for question in record["tuning"])
    assert set(record) == {
        "snapshot",
        "sources_snapshot",
        "seed",
        "made",
        "held_back_sha256",
        "tuning",
        "held_back",
    }
    # Whoever holds the draw's key can draw again, so nothing says it is there.
    assert "key" not in json.dumps({**record, "tuning": []})
