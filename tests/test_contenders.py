"""The contenders: what each is told and handed, and what is kept of its answers."""

import hashlib
import json
import re
from dataclasses import fields, replace
from pathlib import Path

import pytest
from conftest import FakeEmbedder, as_first_told, database_required
from psycopg import sql

from topdeck import claude, contenders, embed, fence, golden, search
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


@pytest.fixture
def second(root):
    """What version 2 is told."""
    return contenders.read_prompts(root / contenders.VERSIONS[2], root / contenders.WORDS)


@pytest.fixture(params=contenders.VERSIONS, ids="version {}".format)
def either(request, root):
    """What each version is told, one after the other."""
    return contenders.read_prompts(
        root / contenders.VERSIONS[request.param], root / contenders.WORDS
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

    def __init__(self, matched=(0, []), passages=None, found=None):
        self.matched, self.asked_for = matched, []
        self.found = found or {}  # each query's rows, or the reason it is refused with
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

    def before_a_question(self):
        pass

    def rows(self, query):
        self.asked_for.append(query)
        if isinstance(self.found[query], Exception):
            raise self.found[query]
        return self.found[query]


# What they are told.


def test_every_contender_answers_under_the_same_rules_and_the_same_meanings(either):
    prompts = either
    told = {letter: prompts.answer(letter) for letter in prompts.letters}
    for letter, text in told.items():
        assert text.startswith(prompts.role + "\n\n" + prompts.contenders[letter])
        assert text.endswith(prompts.answering.strip() + "\n\n" + prompts.meanings)
        assert (prompts.given in text) is (letter != "A")
    assert prompts.set_filters() == "\n\n".join(
        [prompts.role, prompts.filters.strip(), prompts.meanings]
    )
    told = prompts.write_query()
    assert told.startswith(prompts.role + "\n\nWrite the PostgreSQL query whose rows answer")
    assert told.endswith(prompts.tables.strip() + "\n\n" + prompts.meanings)
    assert (
        "- A result of more than 1,000 rows, or of more than 100,000 characters, is refused" in told
    )
    assert "- It may run for 20 seconds." in told


def test_the_tables_the_model_is_told_of_are_the_views_it_can_read(either):
    prompts = either
    named = re.findall(r"(\w+) \((\w+(?:, \w+)*)\)", prompts.tables)
    told = {table: columns.split(", ") for table, columns in named}
    assert len(named) == len(told) == 22
    assert told == {
        # A column that is worked out goes by the name it is given.
        view: [re.split(r"\s+AS\s+", column)[-1] for column in re.split(r",\s+", columns)]
        for view, columns in fence.VIEWS.items()
    }


def test_a_meaning_that_holds_for_some_questions_only_is_told_with_that_said(tmp_path):
    words = tmp_path / "words.toml"
    words.write_text('[meanings]\none = "One."\ntwo = "{set}: two."\n')
    told = contenders.meanings(words, {"two": "{set}: any."}, {"three": "Three."})
    assert told.splitlines()[1:] == ["- One.", "- set: any.", "- Three."]
    # A slip in a name is not passed over.
    for instead, also in (({"tow": "x"}, {}), ({}, {"one": "x"})):
        with pytest.raises(ValueError, match="^second.toml has a meaning in the wrong place"):
            contenders.meanings(words, instead, also, Path("second.toml"))


def test_a_slip_in_version_2s_file_is_laid_at_its_own_door(root, tmp_path):
    words = (root / contenders.VERSIONS[2]).read_text(encoding="utf-8")
    assert words.count("\n[meanings.also]\n") == 1
    slipped = tmp_path / "prompts-v2.toml"
    slipped.write_text(
        words.replace("\n[meanings.also]\n", '\n[meanings.also]\nas_of = "x"\n'), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="prompts-v2.toml has a meaning in the wrong place"):
        contenders.read_prompts(slipped, root / contenders.WORDS)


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


def test_no_prompt_holds_a_question_or_a_word_of_a_held_back_template(either, root):
    prompts = either
    library = golden.load(root / golden.TEMPLATES)
    sides = golden.split(library)
    held = [one for one in library.templates if sides[one.id] == golden.HELD_BACK]
    assert len(held) == 36
    told = [prompts.answer(letter) for letter in prompts.letters]
    told = "\n".join([*told, prompts.set_filters(), prompts.write_query()])
    if "E" in prompts.letters:
        told = "\n".join([told, prompts.write_plan(), prompts.step, prompts.no_room])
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
    assert {letter: contenders.revision(letter, prompts) for letter in "ABCD"} == {
        "A": 1,
        "B": 1,
        "C": 1,
        "D": 2,  # it joined later, and the others' replies stood
    }
    assert [entry["number"] for entry in prompts.revisions] == [1, 2]


def test_version_2_is_version_1_but_for_what_its_log_says(prompts, root):
    """Its first revision changes two passages, its second what contender D alone is told, and its
    third brings in contender E."""
    second = contenders.read_prompts(root / contenders.VERSIONS[2], root / contenders.WORDS)
    assert {letter: contenders.revision(letter, second) for letter in second.letters} == {
        "A": 1,
        "B": 1,
        "C": 1,
        "D": 2,
        "E": 3,
    }
    assert [entry["number"] for entry in second.revisions] == [1, 2, 3]
    assert prompts.letters == contenders.LETTERS == ("A", "B", "C", "D")
    assert {letter: second.contenders[letter] for letter in "ABCD"} == prompts.contenders
    changed = [
        one.name
        for one in fields(prompts)
        if getattr(prompts, one.name) != getattr(second, one.name)
    ]
    of_e = ["plan", "plan_again", "step", "no_room"]
    before = ["answering", "contenders", "query", "revisions", "query_too_long"]
    assert changed == [*before, *of_e, "path"]
    assert [getattr(prompts, name) for name in of_e] == [None] * 4
    asked_for = (
        'settles the answer, as "S1", without the brackets. Leave it empty when you answer from '
        "memory.",
        "settles the answer. A label is what stands in square brackets at the head of each thing "
        "you were given: copy it exactly, without the brackets. Leave `sources` empty when you "
        "were given nothing, or when you answer from memory.",
    )
    assert prompts.answering.count(asked_for[0]) == 1
    assert second.answering == prompts.answering.replace(*asked_for)
    told = (
        "\n\nA question about how a card or a rule of the game works is one a query helps with, "
        "even when you think you know the answer. Bring back the rules text and the official "
        "rulings of every card it names. Where it asks how something works and names no card, "
        "look for the words it asks about in the texts of the official rulings."
        "\n\nA question that asks which cards do something is answered from the cards' own rules "
        "texts. Bring back the name and the rules text, one row for each card, and leave the "
        "rulings out: joined to a card, they repeat its text once for every ruling."
    )
    assert second.query.count(told) == 1
    assert second.query.replace(told, "") == prompts.query


def test_what_d_was_first_told_in_version_2_can_be_put_back_word_for_word(root, second, tmp_path):
    """Its answers under the first revision stay on record, so what it read then is shown here."""
    words = (root / contenders.VERSIONS[2]).read_text(encoding="utf-8")
    old = tmp_path / "prompts-v2.toml"
    old.write_text(as_first_told(words), encoding="utf-8")
    first = contenders.read_prompts(old, root / contenders.WORDS)
    logged = [entry["fingerprints"] for entry in second.revisions]
    now = prints(second)
    assert now == logged[2] and now.keys() - logged[1].keys() == {"E"}
    assert prints(first) == logged[0]
    assert {letter: now[letter] for letter in "ABCD"} == logged[1]
    assert logged[0] | {"D": "ac26d818ee49d0c0"} == logged[1]
    assert logged[0]["D"] == "f1a4e1fb8696c243"
    changed = {
        one.name for one in fields(first) if getattr(first, one.name) != getattr(second, one.name)
    }
    of_e = {"contenders", "plan", "plan_again", "step", "no_room"}
    assert changed == {"query", "query_too_long", "revisions", "path"} | of_e
    assert first.contenders | {"E": second.contenders["E"]} == second.contenders


TOO_MUCH = [("name", 1_200), ("rules_text", 55_012), ("ruling", 43_801)]


@pytest.mark.parametrize(
    ("rows", "columns", "why"),
    [
        (214, TOO_MUCH, "214 rows, with 55,012 in rules_text and 43,801 in ruling"),
        (1_000, TOO_MUCH[::-1], "1,000 rows, with 55,012 in rules_text and 43,801 in ruling"),
        (1, [("rules_text", 100_001)], "1 row, with 100,001 in rules_text"),
        (2, [("a", 0), ("b", 100_002)], "2 rows, with 100,002 in b"),
        (2, [("a", 60_000), ("b", 60_000)], "2 rows, with 60,000 in a and 60,000 in b"),
    ],
)
def test_a_result_with_too_much_text_is_refused_with_what_filled_it(
    prompts, root, rows, columns, why
):
    second = contenders.read_prompts(root / contenders.VERSIONS[2], root / contenders.WORDS)
    refused = fence.TooLong(rows, columns)
    assert second.refusal(refused) == (
        f"the result holds more than 100,000 characters. It got there after {why}. Ask for fewer "
        "rows, or leave out a column that the answer doesn't need"
    )
    # Version 1 heard the fence's own words, and its tables were scored under them.
    first = "the result holds more than 100,000 characters. Ask for fewer columns"
    assert prompts.refusal(refused) == str(refused) == first
    # What is refused for another reason is told as it is in both.
    assert {told.refusal(fence.Refused("why")) for told in (prompts, second)} == {"why"}


def test_d_hears_what_filled_the_result_and_its_fingerprint_covers_the_words(prompts, root):
    second = contenders.read_prompts(root / contenders.VERSIONS[2], root / contenders.WORDS)
    heard = (
        "Your query could not be used: the result holds more than 100,000 characters. It got "
        "there after 2,000 rows, with 60,000 in rules_text and 40,000 in ruling. Ask for fewer "
        "rows, or leave out a column that the answer doesn't need. Write it once more."
    )

    def times(letter, told):
        sent = contenders.written_out(letter, told)
        return sum(heard in request["messages"][0]["content"] for request in sent)

    assert times("D", second) == 1
    assert times("D", prompts) == sum(times(letter, second) for letter in "ABC") == 0


def test_no_label_stands_in_version_2_as_an_example(root):
    """The one that did was copied, for rows that had another."""
    second = contenders.read_prompts(root / contenders.VERSIONS[2], root / contenders.WORDS)
    for letter in second.letters:
        labels = set(re.findall(r"\b(?:S\d+|[MQ]\d*)\b", second.answer(letter)))
        assert labels == {"C": {"M"}, "D": {"Q"}}.get(letter, set())
    assert not re.findall(r"\b(?:S\d+|[MQ]\d*)\b", second.plan + second.step)


def test_a_revision_that_changes_the_others_leaves_a_contenders_replies_be(prompts):
    now = {letter: contenders.fingerprint(letter, prompts) for letter in "ABC"}

    def log(*others):
        entries = [{"number": n, "fingerprints": now | old} for n, old in enumerate(others, 1)]
        logged = replace(prompts, revisions=tuple(entries))
        return [contenders.revision(letter, logged) for letter in "ABC"]

    assert log({"C": "old"}, {"C": "older"}, {}) == [1, 1, 3]
    assert log({"B": "old", "C": "old"}, {"C": "older"}, {}) == [1, 2, 3]
    # Words that come back find their own replies again, so nobody is asked twice under them.
    assert log({}, {"A": "old"}, {}) == [1, 1, 1]
    assert log({"A": "older"}, {}, {"A": "old"}, {}) == [2, 1, 1]
    # Each wording is counted once, and a revision that doesn't name a contender gives it none.
    told = [{}, {"A": "old"}, {"A": "older"}, {"A": "old"}, {"A": "new"}]
    entries = [{"number": n, "fingerprints": prints} for n, prints in enumerate(told, 1)]
    logged = replace(prompts, revisions=tuple(entries))
    assert contenders.revisions("A", logged) == {2: "old", 3: "older", 5: "new"}


@pytest.mark.parametrize(
    ("version", "last", "file"),
    [(1, 2, "questions/prompts.toml"), (2, 3, "questions/prompts-v2.toml")],
)
def test_a_change_that_is_not_logged_stops_everything(root, monkeypatch, version, last, file):
    monkeypatch.chdir(root)
    changed = replace(
        contenders.read_prompts(contenders.VERSIONS[version]), role="You are a wizard."
    )
    now = contenders.fingerprint("B", changed)
    with pytest.raises(contenders.NotLogged) as raised:
        contenders.revision("B", changed)
    assert str(raised.value) == (
        "What contender B is told, or how it is asked, has changed since revision "
        f"{last} was logged. Add a revision to {file}, with its reason and this fingerprint: {now}"
    )


def prints(prompts):
    return {letter: contenders.fingerprint(letter, prompts) for letter in prompts.letters}


def moves(before, after):
    """The contenders whose fingerprint is another one now."""
    return "".join(letter for letter in before if before[letter] != after[letter])


def with_e(moved, prompts):
    """E is asked in all the ways the others are, so in version 2 what moves any of them moves
    it too."""
    return moved + "E" if moved and "E" in prompts.letters else moved


@pytest.mark.parametrize(
    ("field", "moved"),
    [
        ("role", "ABCD"),
        ("answering", "ABCD"),
        ("meanings", "ABCD"),
        ("given", "BCD"),
        ("filters", "C"),
        ("filters_again", "C"),
        ("query", "D"),
        ("query_again", "D"),
        ("query_too_long", "D"),
        ("tables", "D"),
        ("revisions", ""),
    ],
)
def test_every_word_a_contender_is_told_moves_its_fingerprint_and_no_others(either, field, moved):
    was = getattr(either, field) or ""  # version 1 has no words of its own for a long result
    changed = replace(either, **{field: (*was, {}) if field == "revisions" else was + " More."})
    assert moves(prints(either), prints(changed)) == with_e(moved, either)
    assert {one.name for one in fields(either)} == {
        "role",
        "answering",
        "given",
        "contenders",
        "filters",
        "filters_again",
        "query",
        "query_again",
        "query_too_long",
        "tables",
        "meanings",
        "revisions",
        "path",
        "plan",  # and these four are contender E's alone
        "plan_again",
        "step",
        "no_room",
    }


@pytest.mark.parametrize("field", ["plan", "plan_again", "step", "no_room"])
def test_what_only_e_is_told_moves_only_its_fingerprint(second, field):
    changed = replace(second, **{field: getattr(second, field) + " More."})
    assert moves(prints(second), prints(changed)) == "E"


@pytest.mark.parametrize("letter", ["A", "B", "C", "D", "E"])
def test_a_contenders_own_words_move_its_own_fingerprint(second, letter):
    own = second.contenders | {letter: "Guess."}
    assert moves(prints(second), prints(replace(second, contenders=own))) == letter


@pytest.mark.parametrize(
    ("module", "name", "value", "moved"),
    [
        (claude, "MODEL", "another-model", "ABCD"),
        (claude, "EFFORT", "high", "ABCD"),
        (claude, "MAX_TOKENS", 100, "ABCD"),
        (contenders, "ANSWER_FORM", {"type": "object", "properties": {}}, "ABCD"),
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
        (contenders, "ROWS", "R", "D"),
        (fence, "VIEWS", {"cards": "name"}, "D"),
        (fence, "PLAIN", {"intoClause": "a new table"}, "D"),
        (fence, "PARTS", {}, "D"),
        (fence, "FUNCTIONS", frozenset(["lower"]), "D"),
        (fence, "OPERATORS", frozenset("="), "D"),
        (fence, "TYPES", frozenset(["text"]), "D"),
        (fence, "SETTINGS", {}, "D"),
        (fence, "SECONDS", 21, "D"),
        (fence, "GRACE", 6, "D"),
        (fence, "ROWS", 1_001, "D"),
        (fence, "LETTERS", 100_001, "D"),
        (fence, "LONGEST_QUERY", 5_001, "D"),
    ],
)
def test_every_setting_that_shapes_a_reply_moves_the_fingerprints_it_shapes(
    either, monkeypatch, module, name, value, moved
):
    before = prints(either)
    monkeypatch.setattr(module, name, value)
    assert moves(before, prints(either)) == with_e(moved, either)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("STEPS", 2),
        ("HANDED", 199_999),
        ("ROUTES", {"query": "a question", "search": "a search", "filters": "filters"}),
        ("PLAN_FORM", {**contenders.PLAN_FORM, "description": "A plan."}),
        ("NO_PLAN", "Nothing was planned."),
        ("NO_ROOM_FOR_PASSAGES", "{passages} were found."),
    ],
)
def test_every_setting_of_a_plan_moves_es_fingerprint_alone(second, monkeypatch, name, value):
    before = prints(second)
    monkeypatch.setattr(contenders, name, value)
    assert moves(before, prints(second)) == "E"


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


@pytest.mark.parametrize("letter", ["A", "B", "C", "D", "E"])
def test_a_contenders_layout_moves_its_own_fingerprint(second, monkeypatch, letter):
    before = prints(second)
    monkeypatch.setitem(contenders.MESSAGES, letter, "{question}?")
    assert moves(before, prints(second)) == letter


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


GOBLINS = "SELECT name, power FROM cards WHERE name ~ 'Goblin'"
FOUND = fence.Result(["name", "power"], [["Goblin King", "2"], ["Goblin {Test}", None]])


def wrote(query="", use=True):
    return {"use": use, "query": query}


def test_the_query_is_written_run_and_handed_back_with_every_row(prompts):
    asked, handed = Asked(wrote(GOBLINS), ANSWER), Handed(found={GOBLINS: FOUND})
    found = contenders.with_query("Which?", prompts, asked, handed)
    assert handed.asked_for == [GOBLINS]
    assert asked.requests == [
        claude.request(prompts.write_query(), "The question: Which?", contenders.QUERY_FORM),
        claude.request(
            prompts.answer("D"),
            f"The query: {GOBLINS}\n\n[Q] Rows that came back: 2.\nname | power\n"
            "- Goblin King | 2\n- Goblin {Test} | NULL\n\nThe question: Which?",
            contenders.ANSWER_FORM,
        ),
    ]
    assert found == contenders.Answered(
        ANSWER, "end_turn", [], None, {"written": [GOBLINS], "refused": []}, FOUND
    )


def rows_handed_on(prompts, *replies, found=None):
    """What contender D is told of its rows, what is kept of its query, and what it was asked in
    between."""
    asked = Asked(*replies, ANSWER)
    answered = contenders.with_query("Which?", prompts, asked, Handed(found=found))
    assert asked.replies == []
    last = asked.contents[-1].removesuffix("\n\nThe question: Which?")
    return last, answered.query, answered.result, asked.contents[1:-1]


NO_ROWS = "so no rows came back. That says nothing about what cards there are."


def test_a_contender_that_writes_no_query_is_told_there_are_no_rows(prompts):
    assert rows_handed_on(prompts, wrote(GOBLINS, use=False)) == (
        f"The query: none was run\n\nYou wrote no query, {NO_ROWS}",
        {"written": [], "refused": []},
        None,
        [],
    )


def test_a_query_that_finds_nothing_is_not_one_that_never_ran(prompts):
    nothing = fence.Result([], [])
    assert rows_handed_on(prompts, wrote(GOBLINS), found={GOBLINS: nothing}) == (
        f"The query: {GOBLINS}\n\n[Q] Rows that came back: 0.",
        {"written": [GOBLINS], "refused": []},
        nothing,
        [],
    )


def test_a_query_that_is_refused_goes_back_once_with_the_reason(prompts):
    found = {"SELECT {1}": fence.Refused("no {such} thing"), GOBLINS: FOUND}
    last, kept, result, again = rows_handed_on(
        prompts, wrote("SELECT {1}"), wrote(GOBLINS), found=found
    )
    assert again == [
        "The question: Which?\n\nYou wrote: SELECT {1}\n\n"
        "Your query could not be used: no {such} thing. Write it once more."
    ]
    assert last.startswith(f"The query: {GOBLINS}\n\n[Q] Rows that came back: 2.\n")
    assert kept == {"written": ["SELECT {1}", GOBLINS], "refused": ["no {such} thing"]}
    assert result is FOUND

    # The second try is the last one.
    twice = {"SELECT {1}": fence.Refused("no"), "SELECT 2": fence.Refused("nor this")}
    last, kept, result, again = rows_handed_on(
        prompts, wrote("SELECT {1}"), wrote("SELECT 2"), found=twice
    )
    assert last == f"The query: none was run\n\nNo query could be run, {NO_ROWS}"
    assert kept == {"written": ["SELECT {1}", "SELECT 2"], "refused": ["no", "nor this"]}
    assert result is None and len(again) == 1


def test_a_query_form_cut_short_is_asked_for_once_more(prompts):
    cut = claude.Reply('{"use": tr', "max_tokens", 1, 1)
    last, kept, _, again = rows_handed_on(prompts, cut, wrote(GOBLINS), found={GOBLINS: FOUND})
    assert again == [
        "The question: Which?\n\n"
        "Your query could not be used: the form did not come back whole. Write it once more."
    ]
    assert last.startswith(f"The query: {GOBLINS}\n\n[Q] Rows")
    assert kept == {"written": [GOBLINS], "refused": ["the form did not come back whole"]}


# Contender E's plan, and its steps.


def planned(*steps):
    return {"steps": [{"route": route, "looks_for": words} for route, words in steps]}


class Searched(Handed):
    """One that finds other passages for other words, and says what it was asked for."""

    def closest(self, question):
        self.asked_for.append(question)
        return super().closest(question)


FINDS = {GOBLINS: FOUND}
HANDED_ROWS = (
    "[Q1] Rows that came back: 2.\nname | power\n- Goblin King | 2\n- Goblin {Test} | NULL"
)
THREE = planned(("query", "every Goblin"), ("search", "burns twice"), ("filters", "haste"))


def test_a_plan_is_written_first_then_carried_out_and_answered_from_once(second):
    asked = Asked(THREE, wrote(GOBLINS), HASTE, ANSWER)
    handed = Searched((1, ["Cinderpot Raider; red; Creature; mana value 1; 2/1"]), found=FINDS)
    found = contenders.with_plan("Which?", second, asked, handed)
    plan, query, set_to, last = asked.requests
    assert plan == claude.request(second.write_plan(), "The question: Which?", contenders.PLAN_FORM)
    assert query == claude.request(
        second.write_query(in_a_plan=True),
        "The question: Which?\n\nThis is step 1 of 3. It looks for: every Goblin",
        contenders.QUERY_FORM,
    )
    # A later step hears what the earlier ones asked and how much they brought, and not what.
    assert set_to == claude.request(
        second.set_filters(in_a_plan=True),
        "The question: Which?\n\nThis is step 3 of 3. It looks for: haste\n\n"
        "The steps before it:\n\n"
        f"Step 1, a query: every Goblin\nThe query: {GOBLINS}\n[Q1] Rows that came back: 2.\n\n"
        "Step 2, a search: burns twice\nPassages that came back: 2.",
        contenders.FILTER_FORM,
    )
    assert last == claude.request(
        second.answer("E"),
        "Your plan, and what each step brought back:\n\n"
        f"Step 1, a query: every Goblin\nThe query: {GOBLINS}\n{HANDED_ROWS}\n\n"
        "Step 2, a search: burns twice\n"
        "[S1] a card, as it reads today\nCinderpot Raider\n{R}\nCreature\n\n"
        "[S2] an official ruling on a card\nCinderpot Raider\nIt burns.\nTwice.\n\n"
        "Step 3, filters: haste\nThe filters: keywords: Haste\n"
        "[M3] Cards that match them: 1.\n"
        "Cinderpot Raider; red; Creature; mana value 1; 2/1\n\n"
        "The question: Which?",
        contenders.ANSWER_FORM,
    )
    # The search looks for the step's own words.
    assert handed.asked_for == [GOBLINS, "burns twice", Filters(keywords=("Haste",))]
    assert found == contenders.Answered(
        ANSWER,
        "end_turn",
        handed.passages,
        plan={
            "steps": [
                {
                    "route": "query",
                    "looks_for": "every Goblin",
                    "label": "Q1",
                    "query": {"written": [GOBLINS], "refused": []},
                },
                {"route": "search", "looks_for": "burns twice", "labels": ["S1", "S2"]},
                {
                    "route": "filters",
                    "looks_for": "haste",
                    "label": "M3",
                    "filters": {"set": HASTE, "refused": [], "matched": 1, "named": 1},
                },
            ],
            "refused": [],
        },
        results=(FOUND, None, None),
    )


def test_what_e_is_told_of_a_step_is_what_the_others_are_told_and_that_it_is_a_step(second):
    step = second.step.strip()
    assert second.write_plan() == "\n\n".join([second.role, second.plan.strip(), second.meanings])
    for told, alone in (
        (second.write_query(in_a_plan=True), second.write_query()),
        (second.set_filters(in_a_plan=True), second.set_filters()),
    ):
        assert told.count(step) == 1 and step not in alone
        assert told.replace(step + "\n\n", "") == alone


def test_the_labels_of_a_second_search_go_on_where_the_first_ones_ended(second):
    asked = Asked(planned(("search", "one"), ("query", "two"), ("search", "three")), wrote(GOBLINS))
    asked.replies.append(ANSWER)
    found = contenders.with_plan("Which?", second, asked, Handed(found=FINDS))
    assert [passage.label for passage in found.handed] == ["S1", "S2", "S3", "S4"]
    assert [step.get("labels") for step in found.plan["steps"]] == [
        ["S1", "S2"],
        None,
        ["S3", "S4"],
    ]
    assert found.plan["steps"][1]["label"] == "Q2"
    for label in (
        "[S1] a card",
        "[S2] an official",
        "[Q2] Rows",
        "[S3] a card",
        "[S4] an official",
    ):
        assert asked.contents[-1].count(label) == 1, label


CUT = claude.Reply('{"steps": [', "max_tokens", 1, 1)


@pytest.mark.parametrize(
    ("plan", "why"),
    [
        (CUT, "the form did not come back whole"),
        (planned(), "it has 0 steps, and may have from 1 to 3"),
        (planned(*[("search", "it")] * 4), "it has 4 steps, and may have from 1 to 3"),
        (planned(("query", "it"), ("search", " \n")), "step 2 doesn't say what it looks for"),
    ],
)
def test_a_plan_that_cannot_be_carried_out_goes_back_once_with_the_reason(second, plan, why):
    asked = Asked(plan, planned(("search", "burns")), ANSWER)
    found = contenders.with_plan("Which?", second, asked, Handed())
    said = "" if plan is CUT else f"You wrote: {json.dumps(plan)}\n\n"
    assert asked.contents[1] == (
        f"The question: Which?\n\n{said}Your plan could not be used: {why}. Write it once more."
    )
    assert asked.requests[1]["system"] == asked.requests[0]["system"]
    assert found.plan["refused"] == [why]
    assert [step["looks_for"] for step in found.plan["steps"]] == ["burns"]
    # With a second one that can't be used either, nothing is looked up, and E still answers.
    asked, handed = Asked(plan, plan, ANSWER), Searched()
    found = contenders.with_plan("Which?", second, asked, handed)
    assert asked.contents[2] == (
        "You wrote no plan that could be used, so nothing was looked up. That says nothing about "
        "what cards there are.\n\nThe question: Which?"
    )
    assert handed.asked_for == [] and found.handed == []
    assert found == contenders.Answered(
        ANSWER, "end_turn", [], plan={"steps": [], "refused": [why, why]}
    )


def test_a_step_that_fails_gets_one_retry_and_the_next_steps_go_on(second):
    plan = planned(("query", "every Goblin"), ("query", "every Elf"))
    bad, worse = "SELECT bad", "SELECT worse"
    finds = FINDS | {bad: fence.Refused("no such column"), worse: fence.Refused("no such table")}
    asked = Asked(plan, wrote(bad), wrote(worse), wrote(GOBLINS), ANSWER)
    found = contenders.with_plan("Which?", second, asked, Handed(found=finds))
    first = "The question: Which?\n\nThis is step 1 of 2. It looks for: every Goblin"
    assert asked.contents[1:3] == [
        first,
        f"{first}\n\nYou wrote: {bad}\n\n"
        "Your query could not be used: no such column. Write it once more.",
    ]
    nothing = (
        "Step 1, a query: every Goblin\nThe query: none was run\nNo query could be run, so no rows "
        "came back. That says nothing about what cards there are."
    )
    assert asked.contents[3] == (
        "The question: Which?\n\nThis is step 2 of 2. It looks for: every Elf\n\n"
        f"The steps before it:\n\n{nothing}"
    )
    assert nothing in asked.contents[4] and "\n[Q2] Rows that came back: 2." in asked.contents[4]
    assert [step["query"] for step in found.plan["steps"]] == [
        {"written": [bad, worse], "refused": ["no such column", "no such table"]},
        {"written": [GOBLINS], "refused": []},
    ]
    assert found.results == (None, FOUND)


def test_all_the_steps_together_hand_over_no_more_than_they_may(second, monkeypatch):
    """What comes back is counted as it is handed over, with its label and the names of its
    columns. What is too much is asked for again once, and what it took is not charged twice."""
    wide, words = "SELECT wide", "A card whose words are long. " * 4
    finds = FINDS | {wide: fence.Result(["text"], [[words]])}
    said = f"[Q2] Rows that came back: 1.\ntext\n- {words}"
    plan = planned(("query", "one"), ("query", "two"), ("filters", "three"))
    handed = (40, ["A matching card"] * 40)
    first = len(HANDED_ROWS)

    def carried_out(limit, *replies):
        monkeypatch.setattr(contenders, "HANDED", limit)
        asked = Asked(plan, wrote(GOBLINS), *replies, ANSWER)
        return asked, contenders.with_plan("Which?", second, asked, Handed(handed, found=finds))

    none = NOTHING_SET | {"use": False}
    asked, found = carried_out(first + len(said), wrote(wide), none)
    assert found.plan["steps"][1]["query"] == {"written": [wide], "refused": []}
    asked, found = carried_out(first + len(said) - 1, wrote(wide), wrote(GOBLINS), none)
    why = (
        f"it brought back {len(said)} characters, and there is room for {len(said) - 1}. "
        "Ask for less"
    )
    assert found.plan["steps"][1]["query"] == {"written": [wide, GOBLINS], "refused": [why]}
    assert asked.contents[3].endswith(
        f"\n\nYou wrote: {wide}\n\nYour query could not be used: {why}. Write it once more."
    )
    # Filters are held to what the two queries left.
    left = 2 * first + 100
    asked, found = carried_out(left, wrote(GOBLINS), HASTE, HASTE)
    matches = len("[M3] Cards that match them: 40.\n" + "\n".join(handed[1]))
    why = f"it brought back {matches} characters, and there is room for 100. Ask for less"
    assert found.plan["steps"][2]["filters"] == {
        "set": None,
        "refused": [why, why],
        "matched": None,
        "named": 0,
    }


def test_a_search_with_no_room_left_hands_over_nothing_and_says_so(second, monkeypatch):
    passages = Handed().passages
    length = len("\n\n".join(passage.written() for passage in passages))
    plan = planned(("search", "burns"))
    for room, count, labels in ((length, 2, ["S1", "S2"]), (length - 1, 2, []), (5, 1, [])):
        monkeypatch.setattr(contenders, "HANDED", room)
        asked = Asked(plan, ANSWER)
        found = contenders.with_plan("Which?", second, asked, Handed(passages=passages[:count]))
        assert found.plan["steps"][0]["labels"] == [passage.label for passage in found.handed]
        assert found.plan["steps"][0]["labels"] == labels
        many = "2 passages" if count == 2 else "1 passage"
        said = (
            f"Step 1, a search: burns\nThe search found {many}, and the steps before it left no "
            "room to hand them over. That says nothing about what cards there are.\n\n"
        )
        assert (said in asked.contents[1]) is (not labels)


def test_a_plans_first_call_waits_for_a_database_that_takes_queries(second):
    class Busy(Handed):
        def before_a_question(self):
            raise fence.StillAtWork("busy")

    asked = Asked(THREE)
    with pytest.raises(fence.StillAtWork):
        contenders.with_plan("Which?", second, asked, Busy())
    assert asked.requests == []


@pytest.mark.parametrize("contender", ["A", "B", "C", "D", "E"])
def test_an_answer_cut_short_is_kept_as_no_form_with_why_it_stopped(second, contender):
    plan = planned(("search", "burns"))
    replies = {"C": [HASTE], "D": [wrote(use=False)], "E": [plan]}.get(contender, [])
    asked = Asked(*replies, claude.Reply("{", "max_tokens", 1, 1))
    found = contenders.CONTENDERS[contender]("Which?", second, asked, Handed())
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
def test_no_query_runs_where_no_fence_stands(cards):
    with pytest.raises(RuntimeError, match="no fence stands"):
        cards.rows("SELECT 1")


@pytest.mark.db
def test_a_query_runs_inside_the_fence_it_is_given(cards, database_url, one_query_is_limited):
    connection = cards._connection
    connection.commit()
    connection.autocommit = True
    with fence.standing(connection, database_url, cards._graph) as stands:
        fenced = contenders.Cards(connection, None, cards._graph, stands=stands)
        assert fenced.rows("SELECT count(*) FROM cards").rows == [["8"]]
        with pytest.raises(fence.Refused):
            fenced.rows("DELETE FROM cards")


@pytest.mark.db
def test_the_rows_are_kept_as_their_values_and_the_cards_they_lead_to(cards, ids):
    raider, elder = ids["Cinderpot Raider"], ids["Mossback Elder"]
    rows = [
        ["Cinderpot Raider", raider, "1", "a" * 101, "Goblin"],
        ["mossback elder", elder, "2", "short", "Mossback Elder"],
        ["Cinderpot Raider", raider, None, None, None],
    ]
    assert cards.traced(fence.Result(["name", "card_id", "n", "text", "type"], rows)) == {
        "rows": 3,
        "cards": [raider, elder],
        "columns": [
            {
                "name": "name",
                "different": 2,
                "values": ["Cinderpot Raider", "mossback elder"],
                "cards": sorted([raider, elder]),
            },
            {
                "name": "card_id",
                "different": 2,
                "values": [raider, elder],
                "cards": sorted([raider, elder]),
            },
            {"name": "n", "different": 2, "values": ["1", "2"]},
            # One of them is too long to keep, so both are kept as the SHA-256 of their words.
            {
                "name": "text",
                "different": 2,
                "sha256": [
                    hashlib.sha256(b"a" * 101).hexdigest(),
                    "f9b0078b5df596d2ea19010c001bbd009e651de2c57e8fb7e355f31eb9d3f739",
                ],
            },
            {"name": "type", "different": 2, "values": ["Goblin", "Mossback Elder"]},
        ],
        "reads": [],
    }
    assert cards.traced(None) is None
    nothing = {"rows": 0, "cards": [], "columns": [], "reads": []}
    assert cards.traced(fence.Result([], [])) == nothing


@pytest.mark.db
def test_the_cards_of_the_rows_are_kept_in_the_rows_order_however_many_there_are(cards, ids):
    """Where a card stood says whether a list that stopped had reached it."""
    raider, elder = ids["Cinderpot Raider"], ids["Mossback Elder"]

    def in_order(columns, rows):
        return cards.traced(fence.Result(columns, rows))["cards"]

    assert in_order(["name"], [["Mossback Elder"], ["Cinderpot Raider"]]) == [elder, raider]
    assert in_order(["card_id"], [[raider], [elder], [raider]]) == [raider, elder]
    # Two columns that name cards are read row by row, and a missing name names none.
    pairs = [[None, "Cinderpot Raider"], ["Mossback Elder", "Cinderpot Raider"]]
    assert in_order(["one", "other"], pairs) == [raider, elder]
    # A column that holds anything else beside cards names none, and then nobody knows.
    assert in_order(["what"], [["Mossback Elder"], ["Goblin"]]) is None
    assert in_order(["count"], [["2"]]) is None
    assert in_order(["name"], [[None]]) is None
    assert in_order(["name"], []) == []
    # A long column's own values aren't kept, and its cards still are.
    many = [[elder, str(n)] for n in range(contenders.VALUES_KEPT + 1)]
    assert in_order(["card_id", "n"], many) == [elder]


@pytest.mark.db
def test_a_column_of_more_values_than_are_kept_is_kept_as_their_number(cards):
    def column(how_many, longest=1):
        rows = [[f"{n:0{longest}}"] for n in range(how_many)]
        return cards.traced(fence.Result(["n"], rows))["columns"][0]

    assert column(100)["different"] == len(column(100)["values"]) == 100
    assert column(101) == {"name": "n", "different": 101}
    assert "values" in column(1, longest=100) and "values" not in column(1, longest=101)
    # Values that are missing say nothing, and no card.
    empty = cards.traced(fence.Result(["n"], [[None]]))["columns"]
    assert empty == [{"name": "n", "different": 0, "values": []}]


@pytest.mark.db
def test_the_texts_of_two_cards_are_looked_for_inside_an_answer(cards, ids):
    raider, elder = ids["Cinderpot Raider"], ids["Mossback Elder"]

    def holds(texts_of=(raider, elder), **said):
        answered = contenders.Answered(ANSWER | said, "end_turn", [])
        return contenders.answer_line("q1", 1, answered, cards, texts_of).get("holds")

    both = "Mossback Elder:  {T}: Add\n{G}. Cinderpot Raider: Haste"
    assert holds(answer="text", items=[], text=both) == sorted([raider, elder])
    assert holds(answer="list", items=["{T}: Add {G}.", "Goblin"], text="") == [elder]
    # Letter for letter, and only the cards asked about.
    assert holds(answer="text", items=[], text="{T}: add {G}.") == []
    assert holds((raider,), answer="text", items=[], text=both) == [raider]
    # A card with no text of its own is held by no answer.
    bare = cards._connection.execute(
        sql.SQL("SELECT card_id::text FROM {}.cards WHERE coalesce(rules_text, '') = ''").format(
            sql.Identifier(cards._graph)
        )
    ).fetchone()[0]
    assert holds((bare,), answer="text", items=[], text=both) == []
    # Every other question asks for no such thing, and nothing is written down.
    assert holds(()) is None


@pytest.mark.db
def test_a_text_is_traced_to_its_cards_only_when_one_row_came_back(cards, ids):
    row = ["Mossback Elder", "{T}: Add {G}."]
    one = cards.traced(fence.Result(["name", "rules_text"], [row]))
    assert one["reads"] == [ids["Mossback Elder"]]
    assert cards.traced(fence.Result(["name", "rules_text"], [row, row]))["reads"] == []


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
    wrote_one = contenders.Answered(
        form, "end_turn", [], query={"written": ["SELECT 1"], "refused": []}, result=FOUND
    )
    assert contenders.answer_line("q1", 1, wrote_one, cards)["query"] == {
        "written": ["SELECT 1"],
        "refused": [],
        "found": cards.traced(FOUND),
    }
    plan = {
        "steps": [
            {"route": "query", "query": {"written": ["SELECT 1"], "refused": []}},
            {"route": "search", "labels": ["S1"]},
            {"route": "query", "query": {"written": [], "refused": ["why"]}},
        ],
        "refused": [],
    }
    with_steps = contenders.Answered(
        form, "end_turn", passages, plan=plan, results=(FOUND, None, None)
    )
    line = contenders.answer_line("q1", 1, with_steps, cards)
    assert line["plan"] == {
        "steps": [
            {
                "route": "query",
                "query": {"written": ["SELECT 1"], "refused": [], "found": cards.traced(FOUND)},
            },
            {"route": "search", "labels": ["S1"]},
            {"route": "query", "query": {"written": [], "refused": ["why"], "found": None}},
        ],
        "refused": [],
    }
    assert "query" not in line and "filters" not in line
    assert "found" not in plan["steps"][0]["query"]  # what was handed in is left as it was
    cut = contenders.answer_line("q1", 1, contenders.Answered(None, "max_tokens", []), cards)
    assert cut == {
        "line": "answer",
        "question": "q1",
        "repeat": 1,
        "form": None,
        "stop_reason": "max_tokens",
        "handed": [],
    }
