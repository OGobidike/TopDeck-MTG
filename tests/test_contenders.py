"""The contenders: what each is told and handed, and what is kept of its answers."""

import hashlib
import json
import re
from dataclasses import fields, replace

import pytest
from conftest import FakeEmbedder, database_required

from topdeck import claude, contenders, embed, golden, search
from topdeck.contenders import Passage
from topdeck.filters import Bound, FilterRefused, Filters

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

NOTHING_SET = {
    "use": True,
    "colours": [],
    "colour_identity": [],
    "types": [],
    "supertypes": [],
    "subtypes": [],
    "keywords": [],
    "formats": [],
    "mana_value": {"op": "any", "value": 0},
    "power": {"op": "any", "value": 0},
    "toughness": {"op": "any", "value": 0},
    "one_face": False,
}
ANSWER = {
    "answer": "list",
    "items": ["Cinderpot Raider"],
    "number": 0,
    "text": "",
    "sources": ["S1"],
    "sure": "sure",
}


@pytest.fixture
def prompts(root):
    return contenders.read_prompts(
        root / contenders.PROMPTS,
        root / contenders.WORDS,
    )


class Asked:
    """A stand-in for the model: replies in order, and every request it was sent."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    def __call__(self, request):
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, claude.Reply):
            return reply
        return claude.Reply(json.dumps(reply), "end_turn", 1, 1)

    @property
    def contents(self):
        return [request["messages"][0]["content"] for request in self.requests]


class Handed:
    """A stand-in for the graph and the search."""

    def __init__(self, matched=(0, []), passages=None):
        self.matched, self.asked_for = matched, []
        self.passages = (
            passages
            if passages is not None
            else [
                Passage("S1", "card", "id-1", "Cinderpot Raider\n{R}\nCreature"),
                Passage("S2", "ruling", "id-1", "Cinderpot Raider\nIt burns.\nTwice."),
            ]
        )

    def closest(self, question):
        return self.passages

    def matches(self, wanted):
        self.asked_for.append(wanted)
        if isinstance(self.matched, Exception):
            raise self.matched
        return self.matched


# What they are told.


def test_every_contender_answers_under_the_same_rules_and_the_same_meanings(prompts):
    told = {letter: prompts.answer(letter) for letter in "ABC"}
    for letter, text in told.items():
        assert text.startswith(prompts.role + "\n\n" + prompts.contenders[letter])
        assert text.endswith(prompts.answering.strip() + "\n\n" + prompts.meanings)
        assert (prompts.given in text) is (letter != "A")
    assert prompts.set_filters() == "\n\n".join(
        [prompts.role, prompts.filters.strip(), prompts.meanings]
    )


def test_a_meaning_that_holds_for_some_questions_only_is_told_with_that_said(tmp_path):
    words = tmp_path / "words.toml"
    words.write_text('[meanings]\none = "One."\ntwo = "{set}: two."\n')
    told = contenders.meanings(words, {"two": "{set}: any."}, {"three": "Three."})
    assert told.splitlines()[1:] == ["- One.", "- set: any.", "- Three."]
    # A slip in a name is not passed over.
    for instead, also in (({"tow": "x"}, {}), ({}, {"one": "x"})):
        with pytest.raises(ValueError, match="a meaning in the wrong place"):
            contenders.meanings(words, instead, also)


def test_the_meanings_are_the_shared_ones_with_their_blanks_as_words(tmp_path):
    words = tmp_path / "words.toml"
    words.write_text(
        '[meanings]\nas_of = "As of {snapshot}."\ncard = "{creature_type}: a {card}, {2}."\n'
    )
    assert contenders.meanings(words) == (
        "What the words of the questions mean:\n- As of 2026-11-21.\n- creature type: a card, {2}."
    )


def is_in(question: str, told: str) -> bool:
    """Whether a question stands somewhere, its blanks still empty or filled with anything."""
    words, told = " ".join(question.split()), " ".join(told.split())
    pieces = re.split(r"\{\w+\}", words.casefold().rstrip("?"))
    return bool(re.search(".{1,60}?".join(re.escape(piece) for piece in pieces), told))


def test_a_question_is_known_again_whatever_its_blanks_hold(root):
    texts = {one.id: one.text for one in golden.load(root / golden.TEMPLATES).templates}
    record = json.loads((root / "results/golden.json").read_text(encoding="utf-8"))
    asked = [one for one in record["questions"] if "text" in one and texts[one["template"]]]
    assert len(asked) == 120
    for question in asked:
        told = f"some words\n- as in: {question['text']} and more".casefold()
        assert is_in(texts[question["template"]], told), question["id"]
        assert is_in(texts[question["template"]], texts[question["template"]].casefold())
    assert not is_in("Which {colour} cards fit?", "which cards are they, and do they fit?")
    assert is_in("Which {colour} cards fit?", "as in: which  red\ncards\n fit?")


def test_no_prompt_holds_a_question_or_a_word_of_a_held_back_template(prompts, root):
    library = golden.load(root / golden.TEMPLATES)
    sides = golden.split(library)
    held = [one for one in library.templates if sides[one.id] == golden.HELD_BACK]
    assert len(held) == 36
    told = "\n".join([*(prompts.answer(letter) for letter in "ABC"), prompts.set_filters()])
    told = told.casefold()
    texts = {one.id: one.text for one in library.templates}
    for template in held:
        # A question with no answer is worded as its twin is, and its twin is held back too.
        assert template.text or (template.twin and sides[template.twin] == golden.HELD_BACK)
        assert not is_in(template.text or texts[template.twin], told), template.id
        for words in template.words:  # what it says of its own words
            assert words.casefold() not in told, template.id
    record = json.loads((root / "results/golden.json").read_text(encoding="utf-8"))
    for question in record["questions"]:
        assert question.get("text", "not here").casefold() not in told, question["id"]


# The log of what they are told.


def test_todays_words_and_settings_are_the_last_revision_in_the_log(prompts):
    assert {letter: contenders.revision(letter, prompts) for letter in "ABC"} == {
        "A": 1,
        "B": 1,
        "C": 1,
    }
    assert [entry["number"] for entry in prompts.revisions] == [1]


def test_a_revision_that_changes_the_others_leaves_a_contenders_replies_be(prompts):
    now = {letter: contenders.fingerprint(letter, prompts) for letter in "ABC"}

    def log(*others):
        entries = [{"number": n, "fingerprints": now | old} for n, old in enumerate(others, 1)]
        logged = replace(prompts, revisions=tuple(entries))
        return [contenders.revision(letter, logged) for letter in "ABC"]

    assert log({"C": "old"}, {"C": "older"}, {}) == [1, 1, 3]
    assert log({"B": "old", "C": "old"}, {"C": "older"}, {}) == [1, 2, 3]
    # Words taken back are asked under again: the file between holds other replies.
    assert log({}, {"A": "old"}, {}) == [3, 1, 1]


def test_a_change_that_is_not_logged_stops_everything(prompts):
    changed = replace(prompts, role="You are a wizard.")
    now = contenders.fingerprint("B", changed)
    with pytest.raises(contenders.NotLogged) as raised:
        contenders.revision("B", changed)
    assert str(raised.value) == (
        "What contender B is told, or how it is asked, has changed since revision 1 was logged. "
        f"Add a revision to questions/prompts.toml, with its reason and this fingerprint: {now}"
    )


def prints(prompts):
    return {letter: contenders.fingerprint(letter, prompts) for letter in "ABC"}


@pytest.mark.parametrize(
    ("field", "moved"),
    [
        ("role", "ABC"),
        ("answering", "ABC"),
        ("meanings", "ABC"),
        ("given", "BC"),
        ("filters", "C"),
        ("filters_again", "C"),
        ("revisions", ""),
    ],
)
def test_every_word_a_contender_is_told_moves_its_fingerprint_and_no_others(prompts, field, moved):
    was = getattr(prompts, field)
    changed = replace(prompts, **{field: (*was, {}) if field == "revisions" else was + " {why}"})
    before, after = prints(prompts), prints(changed)
    assert "".join(letter for letter in "ABC" if before[letter] != after[letter]) == moved
    assert {one.name for one in fields(prompts)} == {
        "role",
        "answering",
        "given",
        "contenders",
        "filters",
        "filters_again",
        "meanings",
        "revisions",
    }


@pytest.mark.parametrize("letter", ["A", "B", "C"])
def test_a_contenders_own_words_move_its_own_fingerprint(prompts, letter):
    own = prompts.contenders | {letter: "Guess."}
    before, after = prints(prompts), prints(replace(prompts, contenders=own))
    assert [one for one in "ABC" if before[one] != after[one]] == [letter]


@pytest.mark.parametrize(
    ("module", "name", "value", "moved"),
    [
        (claude, "MODEL", "another-model", "ABC"),
        (claude, "EFFORT", "high", "ABC"),
        (claude, "MAX_TOKENS", 100, "ABC"),
        (contenders, "ANSWER_FORM", {"type": "object", "properties": {}}, "ABC"),
        (contenders, "PASSAGE", "{label} {what} {text}", "BC"),
        (contenders, "WHAT", {"card": "a card", "ruling": "a ruling"}, "BC"),
        (contenders, "METHOD", "vector", "BC"),
        (embed, "MODEL", "another-embedder", "BC"),
        (embed, "QUESTION_PREFIX", "", "BC"),
        (search, "TOP", 6, "BC"),
        (search, "POOL", 51, "BC"),
        (search, "RRF_K", 61, "BC"),
        (contenders, "NO_PASSAGES", "Nothing.", "BC"),
        (contenders, "MATCH", "{name}", "C"),
        (contenders, "COLOURLESS", "no colour", "C"),
        (contenders, "MATCHES_NAMED", 10, "C"),
    ],
)
def test_every_setting_that_shapes_a_reply_moves_the_fingerprints_it_shapes(
    prompts, monkeypatch, module, name, value, moved
):
    before = prints(prompts)
    monkeypatch.setattr(module, name, value)
    after = prints(prompts)
    assert "".join(letter for letter in "ABC" if before[letter] != after[letter]) == moved


def test_the_made_up_question_shows_every_way_what_is_handed_over_is_written(prompts):
    asked = [request["messages"][0]["content"] for request in contenders.written_out("C", prompts)]
    assert (
        "The five closest cards:\n\n"
        "[S1] a card, as it reads today\n"
        "A card\n{1}\nLegendary Creature — Elf\nIt does nothing.\n1/1\n\n"
        "[S2] an official ruling on a card\nA card\nIt still does nothing.\n\n"
        "The filters: colours: white, blue; legal in modern; mana_value <= 2000; one_face\n\n"
        "[M] Cards that match them: 2,000. The first 2 by name:\n"
        "A card; white and blue; Legendary Creature — Elf; mana value 1; 1/1\n"
        "Another card; colourless; Artifact; mana value 0\n\n"
        "The question: Which made-up cards fit?"
    ) in asked


@pytest.mark.parametrize("letter", ["A", "B", "C"])
def test_a_contenders_layout_moves_its_own_fingerprint(prompts, monkeypatch, letter):
    before = prints(prompts)
    monkeypatch.setitem(contenders.MESSAGES, letter, "{question}?")
    after = prints(prompts)
    assert [one for one in "ABC" if before[one] != after[one]] == [letter]


# What they are handed.


def test_the_closed_book_is_handed_the_question_alone(prompts):
    asked = Asked(ANSWER)
    found = contenders.closed_book("Which card has Haste?", prompts, asked, None)
    assert asked.requests == [
        claude.request(prompts.answer("A"), "Which card has Haste?", contenders.ANSWER_FORM)
    ]
    assert found == contenders.Answered(ANSWER, "end_turn", [], None)


CLOSEST = """The five closest cards:

[S1] a card, as it reads today
Cinderpot Raider
{R}
Creature

[S2] an official ruling on a card
Cinderpot Raider
It burns.
Twice.

"""


def test_the_search_hands_over_its_passages_and_then_the_question(prompts):
    asked, handed = Asked(ANSWER), Handed()
    found = contenders.with_search("Which card has {Haste}?", prompts, asked, handed)
    assert asked.requests == [
        claude.request(
            prompts.answer("B"),
            CLOSEST + "The question: Which card has {Haste}?",
            contenders.ANSWER_FORM,
        )
    ]
    assert found == contenders.Answered(ANSWER, "end_turn", handed.passages, None)


def test_a_search_that_finds_nothing_says_so(prompts):
    asked = Asked(ANSWER)
    contenders.with_search("Which?", prompts, asked, Handed(passages=[]))
    assert asked.contents == [
        "The five closest cards:\n\nThe search found no card.\n\nThe question: Which?"
    ]


def test_the_filters_are_set_used_and_handed_back_with_every_match(prompts):
    wanted = NOTHING_SET | {
        "colours": ["red", "green"],
        "keywords": ["Haste"],
        "power": {"op": ">=", "value": 2},
        "formats": [{"format": "Modern", "status": "legal"}],
        "one_face": True,
    }
    lines = ["Cinderpot Raider; red; Creature; mana value 1; 2/1", "Old Road Sentinel; green"]
    asked, handed = Asked(wanted, ANSWER), Handed((2, lines))
    found = contenders.with_filters("Which?", prompts, asked, handed)
    assert handed.asked_for == [
        Filters(
            colours=("red", "green"),
            keywords=("Haste",),
            power=Bound(">=", 2),
            formats=(("Modern", "legal"),),
            one_face=True,
        )
    ]
    assert asked.requests == [
        claude.request(prompts.set_filters(), "The question: Which?", contenders.FILTER_FORM),
        claude.request(
            prompts.answer("C"),
            CLOSEST
            + "The filters: colours: red, green; keywords: Haste; legal in Modern; power >= 2; "
            "one_face\n\n[M] Cards that match them: 2.\n"
            "Cinderpot Raider; red; Creature; mana value 1; 2/1\nOld Road Sentinel; green\n\n"
            "The question: Which?",
            contenders.ANSWER_FORM,
        ),
    ]
    assert found.filters == {"set": wanted, "refused": [], "matched": 2, "named": 2}


def handed_on(prompts, *replies, matched=(0, [])):
    """What contender C is told of its filters, and what is kept of them."""
    asked = Asked(*replies, ANSWER)
    found = contenders.with_filters("Which?", prompts, asked, Handed(matched))
    assert asked.replies == []
    last = asked.contents[-1].removeprefix(CLOSEST).removesuffix("\n\nThe question: Which?")
    return last, found.filters, asked.contents[1:-1]


HASTE = NOTHING_SET | {"keywords": ["Haste"]}


def test_a_contender_that_sets_no_filters_is_told_there_are_no_matches(prompts):
    last, kept, again = handed_on(prompts, HASTE | {"use": False})
    assert last == (
        "The filters: none were set\n\nYou asked for no filters, so no matches were looked up. "
        "That says nothing about what cards there are."
    )
    assert kept == {"set": None, "refused": [], "matched": None, "named": 0}
    assert again == []


def test_no_match_is_a_count_of_nought(prompts):
    last, kept, _ = handed_on(prompts, HASTE)
    assert last == "The filters: keywords: Haste\n\n[M] Cards that match them: 0."
    assert kept == {"set": HASTE, "refused": [], "matched": 0, "named": 0}


def test_more_matches_than_are_named_are_still_counted(prompts):
    last, kept, _ = handed_on(prompts, HASTE, matched=(1748, ["One", "Two"]))
    assert last == (
        "The filters: keywords: Haste\n\n[M] Cards that match them: 1,748. The first 2 by name:\n"
        "One\nTwo"
    )
    assert kept == {"set": HASTE, "refused": [], "matched": 1748, "named": 2}


def test_filters_that_cannot_be_used_go_back_once_with_the_reason(prompts):
    last, kept, again = handed_on(prompts, HASTE, HASTE, matched=FilterRefused("no {such} thing"))
    assert again == [
        f"The question: Which?\n\nYou set: {json.dumps(HASTE)}\n\n"
        "Your filters could not be used: no {such} thing. Set them once more."
    ]
    assert last == (
        "The filters: none were set\n\nNo filters could be used, so no matches were looked up. "
        "That says nothing about what cards there are."
    )
    assert kept == {
        "set": None,
        "refused": ["no {such} thing", "no {such} thing"],
        "matched": None,
        "named": 0,
    }


def test_a_filter_form_cut_short_is_asked_for_once_more(prompts):
    cut = claude.Reply('{"use": tr', "max_tokens", 1, 1)
    last, kept, again = handed_on(prompts, cut, HASTE, matched=(1, ["One"]))
    assert again == [
        "The question: Which?\n\n"
        "Your filters could not be used: the form did not come back whole. Set them once more."
    ]
    assert last == "The filters: keywords: Haste\n\n[M] Cards that match them: 1.\nOne"
    assert kept["refused"] == ["the form did not come back whole"] and kept["set"] == HASTE


@pytest.mark.parametrize("contender", ["A", "B", "C"])
def test_an_answer_cut_short_is_kept_as_no_form_with_why_it_stopped(prompts, contender):
    replies = [HASTE] if contender == "C" else []
    asked = Asked(*replies, claude.Reply("{", "max_tokens", 1, 1))
    found = contenders.CONTENDERS[contender]("Which?", prompts, asked, Handed())
    assert (found.form, found.stop_reason) == (None, "max_tokens")


# The names.


@pytest.mark.parametrize(
    ("said", "meant"),
    [
        ("  Goblin   King ", "goblin king"),
        ("Tinker\u2019s Errand", "tinker's errand"),
        ("LIM-DÛL", "lim-dul"),
        ("lim\u2013du\u0302l", "lim-dul"),  # another dash, and the accent as a letter of its own
        ("\u00c6ther Vial", "aether vial"),
        ("Ratonhnhak\u00e9\ua789ton", "ratonhnhake:ton"),
        ("Fire/Ice", "fire // ice"),
        ("Fire  /  Ice", "fire // ice"),
        ("Fire // Ice", "fire // ice"),
        ("Jegantha, the Wellspring", "jegantha the wellspring"),
        ("Jegantha the Wellspring", "jegantha the wellspring"),
        ('Dr. Example\'s "Best", Now!', "dr example's best now"),
        ("1,000.5", "1000.5"),
        ("Example\u2019s 1000 Arrows", "example's 1000 arrows"),
        ("Example's 1,000 Arrows", "example's 1000 arrows"),
        ("Who? Example 7. 8! Go", "who example 7 8 go"),
    ],
)
def test_a_name_is_compared_without_what_a_keyboard_or_a_habit_changes(said, meant):
    assert contenders.plain(said) == meant


def test_a_ruling_is_kept_by_whose_it_is_and_the_fingerprint_of_its_words():
    assert Passage("S2", "ruling", "id-1", "A card\nIt burns.\nTwice.").record() == {
        "label": "S2",
        "kind": "ruling",
        "card": "id-1",
        "sha256": hashlib.sha256(b"It burns.\nTwice.").hexdigest(),
    }
    assert Passage("S1", "card", "id-1", "A card\n{R}").record() == {
        "label": "S1",
        "kind": "card",
        "card": "id-1",
    }


# With the graph and the search.


@pytest.fixture
def cards(invented_graph, search_schema):
    connection, schema, _ = invented_graph
    search.prepare(connection)
    search.build(connection, FakeEmbedder(), "f" * 64, schema, search_schema)
    connection.commit()
    return contenders.Cards(connection, FakeEmbedder(), schema, search_schema)


@pytest.fixture
def ids(cards):
    rows = cards._connection.execute(
        contenders.sql.SQL("SELECT name, card_id::text FROM {}.cards").format(
            contenders.sql.Identifier(cards._graph)
        )
    ).fetchall()
    return dict(rows)


@pytest.mark.db
def test_the_closest_cards_come_with_their_own_text_and_the_rulings_that_were_found(cards, ids):
    found = cards.closest("Lady of the Frozen Vault power")
    assert [passage.label for passage in found] == [f"S{n}" for n in range(1, len(found) + 1)]
    lady = [passage for passage in found if passage.card_id == ids["Lady of the Frozen Vault"]]
    assert lady[0].kind == "card" and lady[0].text.startswith("Lady of the Frozen Vault\n{1}{G}{U}")
    # Each of the five cards once, whichever of its passages was found.
    assert sum(passage.kind == "card" for passage in found) == 5
    for passage in found:
        name = next(name for name, card_id in ids.items() if card_id == passage.card_id)
        assert passage.text.startswith(name.split(" // ")[0])
    rulings = [passage for passage in found if passage.kind == "ruling"]
    assert rulings and all(
        found[found.index(ruling) - 1].card_id == ruling.card_id for ruling in rulings
    )


@pytest.mark.db
def test_a_question_is_searched_for_once_and_every_contender_is_handed_the_same(cards, monkeypatch):
    first = cards.closest("a goblin with haste")
    monkeypatch.setattr(search, "find", None)
    assert cards.closest("a goblin with haste") is first
    with pytest.raises(TypeError):
        cards.closest("another question")


@pytest.mark.db
def test_the_matches_are_counted_and_written_out_in_name_order(cards):
    assert cards.matches(Filters(types=("Creature",), mana_value=Bound("<=", 2))) == (
        5,
        [
            "Cinderpot Raider; red; Creature — Goblin Warrior; mana value 1; 2/1",
            "Hedge Tinker // Tinker's Errand; blue; Creature — Artificer Gnome; mana value 2; 1/3",
            "Mossback Elder; green; Creature — Druid Elf; mana value 2; 1/1",
            "Old Road Sentinel; white; Creature — Human Soldier; mana value 2; 2/2",
            "Village Lamplighter // Lamplit Horror; white; Creature — Human Scout; mana value 2; "
            "1/2",
        ],
    )


@pytest.mark.db
def test_a_card_with_no_power_and_a_card_of_two_colours_are_written_plainly(cards):
    _, lines = cards.matches(Filters(types=("Instant",)))
    assert lines == ["Kindle // Quench; blue and red; Instant Sorcery; mana value 3"]


@pytest.mark.db
def test_past_the_limit_the_matches_are_counted_and_not_named(cards, monkeypatch):
    monkeypatch.setattr(contenders, "MATCHES_NAMED", 1)
    assert cards.matches(Filters(types=("Creature",), mana_value=Bound("<=", 2))) == (
        5,
        ["Cinderpot Raider; red; Creature — Goblin Warrior; mana value 1; 2/1"],
    )


@pytest.mark.db
def test_a_name_leads_to_its_card_by_its_full_name_or_by_either_of_two(cards, ids):
    names = [
        "cinderpot raider",
        "Hedge Tinker // Tinker\u2019s Errand",
        "Hedge Tinker",
        "Tinker's Errand",
        "Goblin",
        "",
    ]
    tinker = ids["Hedge Tinker // Tinker's Errand"]
    assert cards.ids(names) == [ids["Cinderpot Raider"], tinker, tinker, tinker, None, None]


@pytest.mark.db
def test_a_second_name_that_two_cards_have_leads_to_neither(cards, ids):
    cards._connection.execute(
        contenders.sql.SQL(
            "UPDATE {}.cards SET name = split_part(name, ' // ', 1) || ' // Same' "
            "WHERE name LIKE %s OR name LIKE %s"
        ).format(contenders.sql.Identifier(cards._graph)),
        ("Hedge Tinker%", "Village Lamplighter%"),
    )
    tinker = ids["Hedge Tinker // Tinker's Errand"]
    assert cards.ids(["Same", "Hedge Tinker"]) == [None, tinker]


@pytest.mark.db
def test_a_front_faces_name_that_is_another_cards_full_name_is_left_to_that_card(cards, ids):
    cards._connection.execute(
        contenders.sql.SQL("UPDATE {}.cards SET name = 'Hedge Tinker' WHERE card_id = %s").format(
            contenders.sql.Identifier(cards._graph)
        ),
        (ids["Mossback Elder"],),
    )
    assert cards.ids(["Hedge Tinker"]) == [ids["Mossback Elder"]]


@pytest.mark.db
def test_a_quoted_text_is_its_cards_only_letter_for_letter(cards, ids):
    elder = [ids["Mossback Elder"]]
    assert cards.reads("{T}: Add {G}.") == elder
    assert cards.reads("  {T}:\nAdd   {G}. ") == elder
    assert cards.reads("{T}: add {G}.") == cards.reads("{T}: Add {G}") == cards.reads(" ") == []


@pytest.mark.db
def test_a_text_quoted_in_the_wrong_field_is_still_that_text(cards, ids):
    def reads(**said):
        answered = contenders.Answered(ANSWER | said, "end_turn", [])
        return contenders.answer_line("q1", 1, answered, cards)["reads"]

    text, elder = "{T}: Add {G}.", [ids["Mossback Elder"]]
    assert reads(answer="text", items=[], text=text) == elder
    assert reads(answer="list", items=[text], text="") == elder
    assert reads(answer="list", items=[text, "Goblin"], text="") == []
    assert reads(answer="none", items=[], text="") == []


@pytest.mark.db
def test_what_is_kept_of_an_answer_needs_no_graph_to_be_scored(cards, ids):
    passages = [Passage("S1", "card", "id-1", "A card\n{R}")]
    form = ANSWER | {"items": ["Cinderpot Raider", "Nobody"], "text": "{T}: Add {G}."}
    line = contenders.answer_line(
        "q1", 2, contenders.Answered(form, "end_turn", passages, {"set": None}), cards
    )
    assert line == {
        "line": "answer",
        "question": "q1",
        "repeat": 2,
        "form": form,
        "stop_reason": "end_turn",
        "handed": [{"label": "S1", "kind": "card", "card": "id-1"}],
        "cards": [ids["Cinderpot Raider"], None],
        "reads": [],  # the text of an answer that isn't a text is not looked at
        "filters": {"set": None},
    }
    quoted = contenders.Answered(form | {"answer": "text"}, "end_turn", [])
    assert contenders.answer_line("q1", 1, quoted, cards)["reads"] == [ids["Mossback Elder"]]
    cut = contenders.answer_line("q1", 1, contenders.Answered(None, "max_tokens", []), cards)
    assert cut == {
        "line": "answer",
        "question": "q1",
        "repeat": 1,
        "form": None,
        "stop_reason": "max_tokens",
        "handed": [],
    }
