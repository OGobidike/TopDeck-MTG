"""Version 2's 148 new questions: how they are drawn, what each must keep to, and the seal on
the 116 held back.

60 are settled by an official ruling. The rulings are drawn at random, so nobody picks what is
tested. The draw hangs on a key that is sealed too: with the seed alone, anyone could draw again
and learn which rulings the held-back questions rest on. 40 ask what cards mean or do, half of
them with a fact beside it, and each carries a written definition of what counts. 48 come from
12 new templates of version 1's six types.

Two Claude helpers, apart from whoever writes the prompts, make them. The first writes. The
second gets each question without its answer and works it out alone. This module compares the
two, drops what they disagree on, splits tuning from held back and seals the held-back side:
the record keeps only their ids and kinds, with one SHA-256 over all of them, the templates
behind them and the draw's key. No rules text and no ruling is kept anywhere here, only hashes.
"""

from __future__ import annotations

import hashlib
import re
import tempfile
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

import psycopg
from psycopg import sql

from topdeck import chosen, golden
from topdeck.golden import HELD_BACK, TUNING
from topdeck.graph import SCHEMA, _checked
from topdeck.snapshot import SNAPSHOT_DATE, SOURCES_SNAPSHOT_DATE

FRESH = Path("results/fresh.json")
SEALED = Path("sealed/fresh-held-back.json")
SEED = "topdeck-fresh-2026-12-28"
# The draw's key is 32 random characters, made outside this repo and sealed with the questions.
KEY_LENGTH = 32

# How many questions of each kind are for tuning, and how many are held back.
SIZES = {"ruling": (20, 40), "meaning": (6, 14), "mixed": (6, 14)}
KINDS = tuple(SIZES)
# Version 1's six types have two new templates each, and every question of theirs is held back.
TEMPLATES_PER_TYPE = 2

# A question may share this many words in a row with a ruling that settles it, and no more:
# otherwise a keyword search finds the ruling by its own words.
SHARED_MAX = 5
# At most this many of the 60 are answered with a number. The rest are half yes and half no.
NUMBERS_MAX = 12
# Two helpers mark this many cards by a question's definition, apart, and must agree on so many.
# In the last test half of them count by the writer's own marks, only just, and half just miss.
MARKED, AGREED = 8, 7
COUNT = MARKED // 2
# The facts a Mixed question may lean on. Each is given to two of the 20, by the seed.
FACTS = (
    "colour",
    "colour identity",
    "card type",
    "creature type",
    "mana value",
    "power or toughness",
    "format legality",
    "rarity",
    "year first printed",
    "set",
)

# Why a drawn ruling made no question, and why a written question was left out.
SKIPS = (
    "states no rule to ask about",
    "no yes, no or number settles it",
    "the card's own words already settle it",
    "too close to another question",
    "needs another ruling beside it",
    "another source says otherwise",
)
DROPS = (
    "the second answer differs",
    "the second helper could not tell",
    "the two rest on different rulings",
    "not needed",
)

AFTER_A_DOUBT = ("skipped", "reworded", "kept")
MADE_KEEPS = {
    "rulings": (
        "drawn_from",
        "looked_at",
        "skipped",
        "doubted",
        "written",
        "same_ruling",
        "dropped",
    ),
    "definitions": ("cards_marked", "that_count", "must_agree", "marked_alike", "written_again"),
    "second_way": None,
    "opened": ("stayed", "left"),
    "reworded": None,
}

RULING_KEEPS = ("id", "kind", "split", "text", "how", "answer", "parts")
NAMED_KEEPS = {
    "meaning": ("id", "kind", "split", "text", "answer_form", "rule"),
    "mixed": (
        "id",
        "kind",
        "split",
        "text",
        "answer_form",
        "rule",
        "facts",
        "shared",
        "query",
        "meet",
    ),
}
LISTED = ("id", "kind")
RECORD_KEEPS = (
    "snapshot",
    "sources_snapshot",
    "seed",
    "made",
    "held_back_sha256",
    "tuning",
    "held_back",
)


def rank(*parts: str) -> str:
    """Where something falls in an order nobody chose."""
    return hashlib.sha256("|".join((SEED, *parts)).encode("utf-8")).hexdigest()


def text_sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


# ------------------------------------------------------------------ the draw

OFFICIAL = """
SELECT rulings.ruling_id, cards.card_id::text, cards.name, rulings.text
FROM rulings
JOIN cards ON cards.card_id = rulings.card_id
WHERE rulings.method = 'given'
"""


def draw(
    rulings: Iterable[tuple[int, str, str, str]], key: str, used: Iterable[str] = ()
) -> list[dict]:
    """Every different official ruling, once, in the order the seed and the draw's key give. A
    text that sits on several cards is drawn on one of them, the same way. `used` holds the
    hashes of texts that settle a question already asked, and those are left out.

    The key also says which way a yes or no question from each ruling must come out, so the
    writer doesn't choose that either."""
    if len(key) < KEY_LENGTH:
        raise ValueError(f"the draw's key needs {KEY_LENGTH} characters or more")
    used = set(used)
    seats: dict[str, tuple[str, int, str]] = {}
    for place, card_id, card, text in rulings:
        said = text_sha(text)
        seat = (rank("card", key, said, card_id), place, card)
        if said not in used and (said not in seats or seat < seats[said]):
            seats[said] = seat
    return [
        {
            "place": seats[said][1],
            "card": seats[said][2],
            "sha256": said,
            "wanted": chosen.YES_NO[int(rank("answer", key, said), 16) % 2],
        }
        for said in sorted(seats, key=lambda said: rank("ruling", key, said))
    ]


def facts_in_order() -> list[str]:
    """The fact each of the 20 Mixed questions leans on, two for each fact."""
    size = sum(SIZES["mixed"])
    twice = [(fact, n) for fact in FACTS for n in range(size // len(FACTS))]
    return [fact for fact, n in sorted(twice, key=lambda one: rank("fact", one[0], str(one[1])))]


# ------------------------------------------------------------------ what each question keeps to


def words_in(text: str) -> list[str]:
    return re.findall(r"[a-z0-9+/'-]+", text.lower().replace("\u2019", "'"))


def without_names(words: list[str], names: Iterable[str]) -> list[str]:
    """The words with every card name taken out, so the words on both sides of a name count
    as one run. A name also goes by each of its faces and by what stands before its comma."""
    known = set()
    for name in names:
        for face in (name, *name.split(" // ")):
            known |= {tuple(words_in(face)), tuple(words_in(face.split(",")[0]))}
    longest_first = sorted((name for name in known if name), key=len, reverse=True)
    left, at = [], 0
    while at < len(words):
        for name in longest_first:
            if tuple(words[at : at + len(name)]) == name:
                at += len(name)
                break
        else:
            left.append(words[at])
            at += 1
    return left


def shared_run(question: str, ruling: str, names: Iterable[str] = ()) -> int:
    """The most words in a row that a question shares with a ruling, card names aside."""
    names = tuple(names)
    ours = without_names(words_in(question), names)
    theirs = without_names(words_in(ruling), names)
    longest, before = 0, [0] * (len(theirs) + 1)
    for word in ours:
        now = [0] * (len(theirs) + 1)
        for at, other in enumerate(theirs, start=1):
            if word == other:
                now[at] = before[at - 1] + 1
                longest = max(longest, now[at])
        before = now
    return longest


def places_of(question: dict) -> list[int]:
    return [ruling["place"] for part in question["parts"] for ruling in part["rulings"]]


def answer_of(question: dict) -> str | int:
    """A ruling question's answer, as the helpers give it: yes, no or a number."""
    answer = question["answer"]
    return answer["count"] if answer["kind"] == "count" else answer["values"][0]


def ruling_problems(question: dict) -> list[str]:
    """What is wrong with one ruling question, as the record keeps it."""
    where = question.get("id", "?")
    if tuple(question) != RULING_KEEPS:
        return [f"{where}: holds {list(question)}, not {list(RULING_KEEPS)}"]
    found = []
    answer = question["answer"]
    if answer not in [chosen.answer_key("yes_no", key) for key in chosen.YES_NO] and not (
        set(answer) == {"kind", "count"}
        and answer["kind"] == "count"
        and type(answer["count"]) is int
        and answer["count"] >= 0
    ):
        found.append(f"{where}: its answer is not a yes, a no or a whole number")
    if len(question["parts"]) != 1:
        found.append(f"{where}: must rest on one ruling, or on others that say the same alone")
    for part in question["parts"]:
        if not part["says"].strip() or not part["rulings"] or part["texts"]:
            found.append(f"{where}: each part says what it settles and names official rulings only")
    places = places_of(question)
    if len(set(places)) != len(places):
        found.append(f"{where}: names a ruling twice")
    return found


def named_problems(question: dict) -> list[str]:
    """What is wrong with one Meaning or Mixed question, as the record keeps it."""
    where, kind = question.get("id", "?"), question.get("kind")
    if tuple(question) != NAMED_KEEPS[kind]:
        return [f"{where}: holds {list(question)}, not {list(NAMED_KEEPS[kind])}"]
    found = []
    if question["answer_form"] != "cards":
        found.append(f"{where}: asks for something other than cards")
    right, _, wrong = question["rule"].partition(" Wrong: ")
    if not right.startswith("Right: ") or min(len(right.split()), len(wrong.split())) < 5:
        found.append(f"{where}: its definition doesn't say what counts as right and what as wrong")
    if kind == "mixed":
        if question["facts"] not in FACTS:
            found.append(f"{where}: leans on a fact that is not on the list")
        found += [
            f"{where}: its query breaks a rule for the proving queries"
            for _ in golden.query_problems(where, question["query"], tuple(question["shared"]))[:1]
        ]
        if question["meet"] < 1:
            found.append(f"{where}: no card meets its fact")
    return found


def problems(questions: list[dict]) -> list[str]:
    """Everything wrong with a set of these questions, whichever side they sit on."""
    found = []
    texts, places = Counter(), Counter()
    for question in questions:
        where = question.get("id", "?")
        if question.get("kind") not in KINDS or question.get("split") not in (TUNING, HELD_BACK):
            found.append(f"{where}: its kind or its side is not one there is")
            continue
        wrong = (ruling_problems if question["kind"] == "ruling" else named_problems)(question)
        found += wrong
        if wrong:
            continue
        if not question["text"].endswith("?"):
            found.append(f"{where}: is not a question")
        texts[plain(question["text"])] += 1
        if question["kind"] == "ruling":
            places.update(set(places_of(question)))
    if any(n > 1 for n in texts.values()):
        found.append("two questions have the same words")
    if any(n > 1 for n in places.values()):
        found.append("one ruling settles two questions")
    return found


# ------------------------------------------------------------------ the second helper


def compare(question: dict, second: dict, refused: Iterable[int] = ()) -> str | None:
    """Why a written ruling question is left out, or None when the second helper, who never
    saw its answer, reached the same one from the same ruling.

    A ruling only the second helper named is put to the first. It joins the key, or it is
    `refused` because it doesn't settle the question. One that is neither is an error, since
    nobody has looked at it."""
    if second["answer"] is None:
        return "the second helper could not tell"
    ours = answer_of(question)
    if (type(second["answer"]), second["answer"]) != (type(ours), ours):
        return "the second answer differs"
    key, named = set(places_of(question)), set(second["rulings"])
    if named - key - set(refused):
        raise ValueError("a ruling the second helper named was not looked at")
    return None if named & key else "the two rest on different rulings"


def agreed(first: list[bool], second: list[bool]) -> bool:
    """Whether two helpers, marking the same cards apart, read a definition the same way."""
    if len(first) != MARKED or len(second) != MARKED:
        raise ValueError(f"a definition is tested on {MARKED} cards")
    return sum(a == b for a, b in zip(first, second, strict=True)) >= AGREED


# ------------------------------------------------------------------ which are used, and the sides


class TooFew(ValueError):
    """Not enough questions passed to fill the set."""


def choose(passed: list[dict]) -> list[dict]:
    """The 60 ruling questions that are used, from those that passed, taken in the draw's order:
    up to 12 numbers, an even count of them, then as many yes as no."""
    size = sum(SIZES["ruling"])
    numbers = [q for q in passed if type(answer_of(q)) is int][:NUMBERS_MAX]
    numbers = numbers[: len(numbers) - len(numbers) % 2]
    each = (size - len(numbers)) // 2
    used = [id(q) for q in numbers]
    for wanted in chosen.YES_NO:
        some = [q for q in passed if answer_of(q) == wanted][:each]
        if len(some) < each:
            raise TooFew(f"only {len(some)} questions answered {wanted} passed, of {each}")
        used += [id(q) for q in some]
    return [q for q in passed if id(q) in used]


def first_for_tuning(
    questions: list[dict], members: Iterable[int], room: int, opened: Iterable[int]
) -> list[int]:
    """Which of these go to tuning: those that have been open already, then by the seed. What
    somebody has read can't be held back any more."""
    members, opened = list(members), set(opened)
    if len(opened & set(members)) > room:
        raise ValueError("a question that has been open would be held back")
    by_seed = sorted(
        members, key=lambda at: (at not in opened, rank("side", plain(questions[at]["text"])))
    )
    return by_seed[:room]


def ruling_sides(questions: list[dict], opened: Iterable[int] = ()) -> list[str]:
    """Tuning or held back for each of the 60, by the seed, with as many yes as no on each
    side and the numbers shared out in proportion. `opened` holds the seats of those that have
    been open already."""
    tuning = SIZES["ruling"][0]
    groups: dict[object, list[int]] = {"yes": [], "no": [], "number": []}
    for at, question in enumerate(questions):
        answer = answer_of(question)
        groups["number" if type(answer) is int else answer].append(at)
    each = round(len(groups["yes"]) * tuning / len(questions))
    room = {"yes": each, "no": each, "number": tuning - 2 * each}
    tuned = [
        at
        for name, members in groups.items()
        for at in first_for_tuning(questions, members, room[name], opened)
    ]
    return [TUNING if at in tuned else HELD_BACK for at in range(len(questions))]


def named_sides(questions: list[dict], opened: Iterable[int] = ()) -> list[str]:
    """The same for the questions of one other kind."""
    everyone = range(len(questions))
    tuned = first_for_tuning(questions, everyone, SIZES[questions[0]["kind"]][0], opened)
    return [TUNING if at in tuned else HELD_BACK for at in everyone]


def numbered(questions: list[dict], sides: list[str]) -> list[dict]:
    """The questions of one kind with their ids and sides. The ids follow the seed, so one
    says nothing of when its question was drawn or written."""
    order = sorted(
        zip(questions, sides, strict=True), key=lambda one: rank("id", plain(one[0]["text"]))
    )
    return [
        {**question, "id": f"{question['kind']}-{n:02d}", "split": side}
        for n, (question, side) in enumerate(order, start=1)
    ]


# ------------------------------------------------------------------ the seal


SEALED_PARTS = ("questions", "templates", "second_way", "draw_key")


def sealed_body(sealed: dict) -> dict:
    """What the one SHA-256 covers: every held-back question whole, the new templates as
    written, the second way of working out their answers, and the key of the draw."""
    return {name: sealed.get(name) for name in SEALED_PARTS}


def seal(
    questions: list[dict], templates: str, second_way: str, draw_key: str, made: dict
) -> tuple[dict, dict]:
    """The record for the repo, and the held-back side in full for a file Git ignores."""
    ordered = sorted(questions, key=lambda q: ((*KINDS, *golden.TYPES).index(q["kind"]), q["id"]))
    held = [q for q in ordered if q["split"] == HELD_BACK]
    sealed = dict(zip(SEALED_PARTS, (held, templates, second_way, draw_key), strict=True))
    overall = golden.digest(sealed_body(sealed))
    record = {
        "snapshot": SNAPSHOT_DATE,
        "sources_snapshot": SOURCES_SNAPSHOT_DATE,
        "seed": SEED,
        "made": made,
        "held_back_sha256": overall,
        "tuning": [q for q in ordered if q["split"] == TUNING],
        "held_back": [{name: q[name] for name in LISTED} for q in held],
    }
    return record, {"held_back_sha256": overall, **sealed}


def expected_counts() -> dict[str, dict[str, int]]:
    """How many of each kind sit on each side."""
    counts = {kind: {TUNING: t, HELD_BACK: h} for kind, (t, h) in SIZES.items()}
    each = TEMPLATES_PER_TYPE * golden.FILLINGS
    return counts | {kind: {TUNING: 0, HELD_BACK: each} for kind in golden.TYPES}


def expected_ids() -> set[str]:
    """The questions of a kind run on from 01, and the new templates from version 1's last."""
    first = golden.TEMPLATES_PER_TYPE + 1
    return {f"{kind}-{n:02d}" for kind in KINDS for n in range(1, sum(SIZES[kind]) + 1)} | {
        f"{kind}-{template}-{filling}"
        for kind in golden.TYPES
        for template in range(first, first + TEMPLATES_PER_TYPE)
        for filling in range(1, golden.FILLINGS + 1)
    }


def balance_problems(questions: list[dict]) -> list[str]:
    """Whether the ruling questions of each side hold as many yes as no, and few of them all
    are answered with a number."""
    answers = [(q["split"], answer_of(q)) for q in questions if q["kind"] == "ruling"]
    found = [
        f"the {side} ruling questions are not half yes and half no"
        for side in (TUNING, HELD_BACK)
        if answers.count((side, "yes")) != answers.count((side, "no"))
    ]
    if sum(type(answer) is int for _, answer in answers) > NUMBERS_MAX:
        found.append(f"more than {NUMBERS_MAX} ruling questions are answered with a number")
    return found


def facts_problems(questions: list[dict]) -> list[str]:
    """Whether the Mixed questions of both sides lean on the facts they were given."""
    facts = [q["facts"] for q in questions if q["kind"] == "mixed"]
    if sorted(facts) == sorted(facts_in_order()):
        return []
    return ["the Mixed questions don't lean on the facts the seed gave them"]


def check(record: dict, sealed: dict | None = None) -> list[str]:
    """Where the record, and the sealed side when it is at hand, fail, without the graph. A
    line about a held-back question names its id and never its words."""
    if set(record) != set(RECORD_KEEPS):
        return ["the record lacks a part, or holds something else beside them"]
    found = []
    for name, value in (
        ("snapshot", SNAPSHOT_DATE),
        ("sources_snapshot", SOURCES_SNAPSHOT_DATE),
        ("seed", SEED),
    ):
        if record.get(name) != value:
            found.append(f"{name}: {record.get(name)!r} recorded, {value!r} now")
    tuning, listed = record.get("tuning", []), record.get("held_back", [])
    if any(tuple(one) != LISTED for one in listed):
        return [*found, "the record keeps more of a held-back question than its id and kind"]
    if any(question.get("split") != TUNING for question in tuning):
        return [*found, "a held-back question stands in the record in full"]
    for kind, sides in expected_counts().items():
        here = {
            TUNING: sum(q.get("kind") == kind for q in tuning),
            HELD_BACK: sum(q["kind"] == kind for q in listed),
        }
        if here != sides:
            found.append(f"{kind}: {here} in the record, not {sides}")
    ids = [q.get("id") for q in (*tuning, *listed)]
    if len(set(ids)) != len(ids):
        found.append("two questions share an id")
    elif set(ids) - expected_ids():
        found.append("a question has an id that is none of the set's")
    if not re.fullmatch("[0-9a-f]{64}", str(record.get("held_back_sha256"))):
        found.append("the record holds no hash of the held-back questions")
    found += problems(tuning) or balance_problems(tuning)
    found += made_problems(record.get("made", {}))
    if sealed is None:
        return found
    if golden.digest(sealed_body(sealed)) != record.get("held_back_sha256"):
        return [*found, "the sealed questions do not match the record's hash"]
    if sealed.get("held_back_sha256") != record.get("held_back_sha256"):
        found.append("the sealed file names another hash than the record")
    held = sealed["questions"]
    if [{name: q[name] for name in LISTED} for q in held] != listed:
        found.append("the sealed questions are not the ones the record lists")
    both = [*tuning, *(q for q in held if q["kind"] in KINDS)]
    wrong = problems(both) or balance_problems(both) + facts_problems(both)
    return found + [line for line in wrong if line not in found]


def all_counts(part, *inside: str) -> bool:
    """Whether a part holds whole numbers, none below 0, save under the names in `inside`.

    Under those names stands a part of its own, and the same holds for it.
    """
    return isinstance(part, dict) and all(
        all_counts(value) if name in inside else type(value) is int and value >= 0
        for name, value in part.items()
    )


def made_problems(made: dict) -> list[str]:
    """Whether the account of how the questions were made is whole and adds up."""
    parts = {part: names for part, names in MADE_KEEPS.items() if names}
    if (
        not isinstance(made, dict)
        or set(made) != set(MADE_KEEPS)
        or any(
            not isinstance(made[part], dict) or set(made[part]) != set(names)
            for part, names in parts.items()
        )
    ):
        return ["the account of the making lacks a part, or holds something else beside them"]
    if not (
        all_counts({part: made[part] for part in made if part not in parts})
        and all_counts(made["rulings"], "skipped", "doubted", "dropped")
        and all_counts(made["definitions"])
        and all_counts(made["opened"])
    ):
        return ["the account of the making holds something that is not a count"]
    ours = made["rulings"]
    skipped, dropped = ours["skipped"], ours["dropped"]
    found = []
    if set(skipped) - set(SKIPS) or set(dropped) - set(DROPS):
        found.append("a ruling was skipped or dropped for a reason that is not on the list")
    if ours["looked_at"] != sum(skipped.values()) + ours["written"]:
        found.append("the rulings looked at are not those skipped and those written")
    if ours["written"] != sum(dropped.values()) + sum(SIZES["ruling"]):
        found.append("the ruling questions written are not those dropped and those used")
    doubted = ours["doubted"]
    if (
        set(doubted) != set(AFTER_A_DOUBT)
        or doubted["skipped"] > sum(skipped.values())
        or doubted["reworded"] + doubted["kept"] > ours["written"]
    ):
        found.append("what became of the doubted questions doesn't add up")
    apart = sum(n for why, n in dropped.items() if why != "not needed")
    if ours["same_ruling"] > ours["written"] - apart:
        found.append("more questions rest on the same ruling for both helpers than passed")
    tuned = sum(tuning for tuning, _ in SIZES.values())
    if made["opened"]["stayed"] > tuned:
        found.append("more questions were open already than are for tuning")
    tested = made["definitions"]
    asked = sum(SIZES["meaning"]) + sum(SIZES["mixed"])
    if (
        ours["looked_at"] > ours["drawn_from"]
        or tested["written_again"] > asked
        or made["reworded"] > tuned
    ):
        found.append("more was looked at or worded anew than there was")
    if [tested[name] for name in ("cards_marked", "that_count", "must_agree")] != [
        MARKED,
        COUNT,
        AGREED,
    ]:
        found.append("the definitions were not tested on as many cards as the rules say")
    if not AGREED * asked <= tested["marked_alike"] <= MARKED * asked:
        found.append("the two helpers marked too few cards alike, or more than there were")
    if made["second_way"] != TEMPLATES_PER_TYPE * golden.FILLINGS * len(golden.TYPES):
        found.append("not every template question was worked out a second way")
    return found


# ------------------------------------------------------------------ against the graph


def library_of(templates: str, folder: Path = golden.TEMPLATES) -> golden.Library:
    """The new templates, with the meanings version 1's share. They may not add a shared
    meaning, since every contender is told those."""
    with tempfile.TemporaryDirectory() as place:
        Path(place, "sealed.toml").write_text(templates, encoding="utf-8")
        new = golden.load(Path(place))
    if new.meanings:
        raise ValueError("a new template adds a shared meaning")
    old = golden.load(folder)
    if {t.id for t in old.templates} & {t.id for t in new.templates}:
        raise ValueError("a new template takes the id of an old one")
    return golden.Library(new.templates, old.meanings)


def template_questions(
    connection: psycopg.Connection, templates: str, schema: str = SCHEMA
) -> list[dict]:
    """The questions the new templates make, each with its answer from the graph, all of them
    held back."""
    library = library_of(templates)
    sides = {template.id: HELD_BACK for template in library.templates}
    built = golden.build(connection, library, schema, sides, TEMPLATES_PER_TYPE)
    words = {t["id"]: t["words"] for t in built["templates"]}
    return [
        {**question, "kind": question["type"], "words": words[question["template"]]}
        for question in built["questions"]
    ]


def read_only(connection: psycopg.Connection, cursor: psycopg.Cursor, schema: str):
    """Every query below runs through the planner's guard, in a read-only transaction."""
    cursor.execute("SET LOCAL transaction_read_only = on")
    cursor.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(_checked(schema))))
    return chosen.Guarded(cursor, schema)


def graph_problems(
    connection: psycopg.Connection, questions: list[dict], schema: str = SCHEMA
) -> list[str]:
    """Where the graph no longer says what a question rests on: a ruling that moved, words a
    question shares with it, or a fact another number of cards meet."""
    found = []
    with connection.transaction(force_rollback=True), connection.cursor() as cursor:
        run = read_only(connection, cursor, schema)
        for question in questions:
            where = question["id"]
            if question["kind"] == "mixed":
                try:
                    meet = len(set(run(where, question["query"], shared=question["shared"])))
                except (golden.Refused, psycopg.Error):
                    found.append(f"{where}: the graph refuses its query")
                    continue
                if meet != question["meet"]:
                    found.append(f"{where}: another number of cards meet its fact")
            for part in question.get("parts", ()):
                for cite in part["rulings"]:
                    try:
                        now = chosen.cite_ruling(run, where, cite["card"], cite["place"])
                    except (KeyError, ValueError):
                        found.append(f"{where}: a ruling it rests on is no longer there")
                        continue
                    if now != cite:
                        found.append(f"{where}: a ruling it rests on says something else")
                    said = cursor.execute(
                        "SELECT text FROM rulings WHERE ruling_id = %s", (cite["place"],)
                    ).fetchone()[0]
                    for words in (question["text"], part["says"]):
                        if shared_run(words, said, (cite["card"],)) > SHARED_MAX:
                            found.append(f"{where}: repeats a ruling's own words")
    return found


def draw_again(
    connection: psycopg.Connection, key: str, used: Iterable[str], schema: str = SCHEMA
) -> list[dict]:
    """The draw, with its key."""
    with connection.transaction(force_rollback=True), connection.cursor() as cursor:
        cursor.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(_checked(schema))))
        return draw(cursor.execute(OFFICIAL).fetchall(), key, used)


def draw_problems(drawn: list[dict], questions: list[dict], account: dict) -> list[str]:
    """Where the ruling questions of both sides are not the draw's: one from a ruling the
    account says nobody came to, or one that comes out another way than the draw asked for."""
    found = []
    if len(drawn) != account["drawn_from"]:
        found.append("the draw holds another number of rulings than the record says")
    seats = {one["place"]: one["wanted"] for one in drawn[: account["looked_at"]]}
    for question in (q for q in questions if q["kind"] == "ruling"):
        answer = answer_of(question)
        wanted = [seats[place] for place in places_of(question) if place in seats]
        if not wanted:
            found.append(f"{question['id']}: rests on no ruling that the draw came to")
        elif type(answer) is str and answer not in wanted:
            found.append(f"{question['id']}: comes out another way than the draw asked for")
    return found


# ------------------------------------------------------------------ making the record


WRITTEN = (
    "rulings.json",
    "skips.json",
    "second.json",
    "refused.json",
    "doubted.json",
    "opened.json",
    "named.json",
    "second_way.json",
    "reworded.json",
    "templates.toml",
    "second_way.py",
    "draw_key.txt",
)


def as_kept(connection: psycopg.Connection, written: list[dict], schema: str) -> list[dict]:
    """The written ruling questions in the shape the record keeps, each ruling found in the
    graph and named by its place and a SHA-256. Which of them are held back is not settled
    yet, so a line about one that fails names neither its ruling nor its card."""
    out = []
    with connection.transaction(force_rollback=True), connection.cursor() as cursor:
        run = read_only(connection, cursor, schema)
        for one in written:
            where = "a written question"
            answer = one["answer"]
            form = "count" if type(answer) is int else "yes_no"
            parts = tuple(
                chosen.Part(part["says"], tuple((card, at) for card, at in part["rulings"]))
                for part in one["parts"]
            )
            out.append(
                {
                    "id": where,
                    "kind": "ruling",
                    "split": HELD_BACK,
                    "text": one["text"],
                    "how": one["how"],
                    "answer": chosen.answer_key(form, answer),
                    "parts": cited(run, where, parts),
                }
            )
    return out


def cited(run, where: str, parts: tuple) -> list[dict]:
    try:
        return chosen.cited_parts(run, where, parts)
    except (KeyError, ValueError):
        raise ValueError(f"{where} names a ruling that is not on the card it says") from None


def after_doubts(
    doubted: dict[str, str], written: dict[int, dict], skipped: dict[int, str]
) -> dict[str, int]:
    """What became of the questions that came into doubt after they were written. `doubted` holds
    each one's place and the words it had when it was doubted."""
    became = Counter()
    for place, words in doubted.items():
        if int(place) in skipped:
            became["skipped"] += 1
        elif int(place) in written:
            same = written[int(place)]["text"].strip() == words.strip()
            became["kept" if same else "reworded"] += 1
        else:
            raise ValueError("a doubted question was neither written nor skipped")
    return {what: became[what] for what in AFTER_A_DOUBT}


def rulings_made(
    connection: psycopg.Connection, files: dict, used: Iterable[str], schema: str
) -> tuple[list[dict], dict]:
    """The 60 ruling questions with their sides, and the account of how they were made: how far
    the draw went, what was skipped and dropped, and why."""
    drawn = draw_again(connection, files["draw_key.txt"].strip(), used, schema)
    written = {one["place"]: one for one in files["rulings.json"]}
    skipped = {int(place): why for place, why in files["skips.json"].items()}
    looked_at = drawn[: len(written) + len(skipped)]
    if {one["place"] for one in looked_at} != set(written) | set(skipped):
        raise ValueError("the rulings written and skipped are not the first ones drawn")
    for one in looked_at:
        question = written.get(one["place"])
        if question is None:
            continue
        if type(question["answer"]) is not int and question["answer"] != one["wanted"]:
            raise ValueError("a question comes out another way than the draw asked for")
        if one["place"] not in [at for part in question["parts"] for _, at in part["rulings"]]:
            raise ValueError("a question doesn't rest on the ruling it was drawn from")
    in_order = [written[one["place"]] for one in looked_at if one["place"] in written]
    kept = as_kept(connection, in_order, schema)
    passed, dropped, same = [], Counter(), 0
    for one, question in zip(in_order, kept, strict=True):
        place = str(one["place"])
        second = files["second.json"][place]
        why = compare(question, second, files["refused.json"].get(place, ()))
        if why is None:
            passed.append(question)
            same += one["place"] in second["rulings"]
        else:
            dropped[why] += 1
    chosen_ones = choose(passed)
    dropped["not needed"] = len(passed) - len(chosen_ones)
    account = {
        "drawn_from": len(drawn),
        "looked_at": len(looked_at),
        "skipped": {why: n for why in SKIPS if (n := Counter(skipped.values())[why])},
        "doubted": after_doubts(files["doubted.json"], written, skipped),
        "written": len(written),
        "same_ruling": same,
        "dropped": {why: dropped[why] for why in DROPS if dropped[why]},
    }
    if set(skipped.values()) - set(SKIPS):
        raise ValueError("a ruling was skipped for a reason that is not on the list")
    opened = set(files["opened.json"]["rulings"])
    seats = [at for at, question in enumerate(chosen_ones) if opened & set(places_of(question))]
    return numbered(chosen_ones, ruling_sides(chosen_ones, seats)), account


def named_made(
    connection: psycopg.Connection, files: dict, meanings: dict[str, str], schema: str
) -> tuple[list[dict], dict]:
    """The 40 Meaning and Mixed questions with their sides, each with a definition that two
    helpers read the same way, how many cards the two marked alike, and how many definitions
    had to be written again."""
    questions, again, alike = [], 0, 0
    opened = {f"question {at} of the 40" for at in files["opened.json"]["named"]}
    with connection.transaction(force_rollback=True), connection.cursor() as cursor:
        run = read_only(connection, cursor, schema)
        for at, one in enumerate(files["named.json"], start=1):
            where = f"question {at} of the 40"
            if not agreed(one["first"], one["second"]):
                raise ValueError(f"{where}: the two helpers read its definition differently")
            if sum(one["first"]) != COUNT:
                raise ValueError(f"{where}: its last test was not on {COUNT} cards that count")
            again += bool(one["rewritten"])
            alike += sum(a == b for a, b in zip(one["first"], one["second"], strict=True))
            question = {
                "id": where,
                "kind": one["kind"],
                "split": HELD_BACK,
                "text": one["text"],
                "answer_form": "cards",
                "rule": one["rule"],
            }
            if one["kind"] == "mixed":
                if set(one["shared"]) - set(meanings):
                    raise ValueError(f"{where}: shares a meaning that is not written")
                question |= {"facts": one["facts"], "shared": one["shared"], "query": one["query"]}
                question["meet"] = len(set(run(where, one["query"], shared=one["shared"])))
            questions.append(question)
    if wrong := facts_problems(questions):
        raise ValueError(wrong[0])
    out = []
    for kind in ("meaning", "mixed"):
        ours = [q for q in questions if q["kind"] == kind]
        if len(ours) != sum(SIZES[kind]):
            raise TooFew(f"{len(ours)} {kind} questions, not {sum(SIZES[kind])}")
        seats = [at for at, question in enumerate(ours) if question["id"] in opened]
        out += numbered(ours, named_sides(ours, seats))
    tested = {"cards_marked": MARKED, "that_count": COUNT, "must_agree": AGREED}
    return out, tested | {"marked_alike": alike, "written_again": again}


def still_open(opened: dict[str, list[int]], questions: list[dict]) -> dict[str, int]:
    """How many of the questions that somebody read before the set was final are still in it,
    all of them for tuning, and how many were taken out."""
    seats = opened["named"]
    if len(set(seats)) != len(seats) or set(seats) - set(
        range(1, sum(SIZES["meaning"]) + sum(SIZES["mixed"]) + 1)
    ):
        raise ValueError("a seat named as open is none of the 40, or is named twice")
    places = {at for q in questions if q["kind"] == "ruling" for at in places_of(q)}
    stayed = len(seats) + sum(place in places for place in opened["rulings"])
    return {"stayed": stayed, "left": len(seats) + len(opened["rulings"]) - stayed}


def reword(questions: list[dict], texts: dict[str, str]) -> None:
    """Give tuning questions new words, by their ids, once the sides are drawn: a question's
    side hangs on its words, so before the draw a new wording could move it across."""
    tuning = {question["id"]: question for question in questions if question["split"] == TUNING}
    if set(texts) - set(tuning):
        raise ValueError("only a tuning question may be reworded")
    for name, text in texts.items():
        tuning[name]["text"] = text


def make(
    connection: psycopg.Connection,
    files: dict,
    used: Iterable[str],
    asked: Iterable[str],
    schema: str = SCHEMA,
) -> tuple[dict, dict]:
    """The record and the sealed side, from what the two helpers wrote. `used` holds the hashes
    of rulings that settle a question already asked, and `asked` those questions' words."""
    meanings = golden.load().meanings
    rulings, drawn = rulings_made(connection, files, used, schema)
    named, definitions = named_made(connection, files, meanings, schema)
    templated = template_questions(connection, files["templates.toml"], schema)
    second = files["second_way.json"]
    differ = [q["id"] for q in templated if second.get(q["id"]) != q["answer"]]
    if differ:
        raise ValueError(f"{differ[0]}: its answer worked out a second way is another one")
    questions = [*rulings, *named, *templated]
    reword(questions, files["reworded.json"])
    before = {plain(text) for text in asked}
    if any(plain(question["text"]) in before for question in questions):
        raise ValueError("a new question was asked before")
    made = {
        "rulings": drawn,
        "definitions": definitions,
        "second_way": len(templated),
        "opened": still_open(files["opened.json"], [*rulings, *named]),
        "reworded": len(files["reworded.json"]),
    }
    record, sealed = seal(
        questions,
        files["templates.toml"],
        files["second_way.py"],
        files["draw_key.txt"].strip(),
        made,
    )
    wrong = check(record, sealed) + graph_problems(connection, [*rulings, *named], schema)
    if wrong:
        raise ValueError(wrong[0])
    return record, sealed
