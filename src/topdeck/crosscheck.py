"""The golden answers worked out a second way: straight from the pinned card files, in
plain Python, with no database and no SQL.

Each template but the None ones has a predicate here, 60 in all, written apart from its
proving query. It reads the cards through topdeck.census, which holds the rule for what
counts as a card, and topdeck.cards, which reads a card's types, faces and keywords. The
real printings come from the Default Cards file and the rulings from the Rulings file,
each read here on its own. Nothing in this module opens the database.

A None question is checked with its Filter twin's predicate: its true answer is "none"
only if no card meets the changed conditions.

`topdeck golden --cross-check` builds the questions from the graph as usual, then works
out every true answer again here, held-back ones included, and compares the two.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from topdeck.cards import Card
from topdeck.census import is_a_real_printing, oracle_id_of, sort_cards
from topdeck.snapshot import DEFAULT_CARDS, ORACLE_CARDS, RULINGS, BulkFile, read_entries

# The names a question and an answer use. Written here again, not borrowed from the
# engine, so a slip there can't hide in both.
COLOUR_NAMES = {"W": "white", "U": "blue", "B": "black", "R": "red", "G": "green"}
FORMAT_NAMES = {
    "standard": "Standard",
    "pioneer": "Pioneer",
    "modern": "Modern",
    "legacy": "Legacy",
    "vintage": "Vintage",
    "pauper": "Pauper",
    "commander": "Commander",
    "premodern": "Premodern",
}
EXPANSION_OR_CORE = frozenset({"expansion", "core"})
WIZARDS = "wotc"
_WHOLE = re.compile(r"-?\d+")


@dataclass(frozen=True)
class Printed:
    """One real printing of a card that counts, as the Default Cards file gives it."""

    printing_id: str
    card_id: str
    set_code: str
    set_name: str
    set_type: str
    released_at: str
    rarity: str
    artist: str | None


@dataclass
class Facts:
    """Everything the predicates read, worked out once from the files."""

    cards: dict[str, Card]
    printings: list[Printed]
    # How many rulings Wizards wrote for each card, an exact repeat counted once.
    official_rulings: Counter[str] = field(default_factory=Counter)

    def __post_init__(self) -> None:
        self.by_card: dict[str, list[Printed]] = {}
        self.by_set: dict[str, list[Printed]] = {}
        self.by_artist: dict[str, list[Printed]] = {}
        for printed in self.printings:
            self.by_card.setdefault(printed.card_id, []).append(printed)
            self.by_set.setdefault(printed.set_code, []).append(printed)
            if printed.artist:
                self.by_artist.setdefault(printed.artist, []).append(printed)
        # A card's first-printed date is that of its earliest real printing, and it was
        # first printed in every set holding a real printing of that date.
        self.first: dict[str, str] = {
            card_id: min(p.released_at for p in printed)
            for card_id, printed in self.by_card.items()
        }
        self.first_sets: dict[str, set[str]] = {
            card_id: {p.set_code for p in printed if p.released_at == self.first[card_id]}
            for card_id, printed in self.by_card.items()
        }
        self.set_name = {p.set_code: p.set_name for p in self.printings}
        self.set_type = {p.set_code: p.set_type for p in self.printings}
        # The graph numbers its artists 1, 2, 3 ... in the order of their names, and a
        # filling names an artist by that number.
        self.artist_name = {
            number: name for number, name in enumerate(sorted(self.by_artist), start=1)
        }


def read_facts(
    folder: Path,
    oracle_file: BulkFile = ORACLE_CARDS,
    printings_file: BulkFile = DEFAULT_CARDS,
    rulings_file: BulkFile = RULINGS,
) -> Facts:
    """Read the pinned files: the cards that count, their real printings, and how many
    rulings Wizards wrote for each."""
    real: set[str] = set()
    printed: list[Printed] = []
    for entry in read_entries(folder / printings_file.filename):
        if not is_a_real_printing(entry):
            continue
        card_id = oracle_id_of(entry)
        real.add(card_id)
        printed.append(
            Printed(
                printing_id=entry["id"],
                card_id=card_id,
                set_code=entry["set"],
                set_name=entry["set_name"],
                set_type=entry["set_type"],
                released_at=entry["released_at"],
                rarity=entry.get("rarity", ""),
                artist=entry.get("artist") or None,
            )
        )
    kept, _, _ = sort_cards(read_entries(folder / oracle_file.filename), real)
    cards = {card.oracle_id: card for card in kept}
    rulings: Counter[str] = Counter()
    seen = set()
    for ruling in read_entries(folder / rulings_file.filename):
        key = (ruling["oracle_id"], ruling["source"], ruling["published_at"], ruling["comment"])
        if ruling["oracle_id"] not in cards or key in seen:
            continue
        seen.add(key)
        if ruling["source"] == WIZARDS:
            rulings[ruling["oracle_id"]] += 1
    return Facts(cards, [p for p in printed if p.card_id in cards], rulings)


# ------------------------------------------------------------------ what a card is


def whole(text: str | None) -> int | None:
    """A power or toughness as a whole number, or None when it is not one, such as *."""
    return int(text) if text is not None and _WHOLE.fullmatch(text) else None


def keywords_its_own(card: Card) -> bool:
    """A card with one face, or a split card: its keywords can't come from another face."""
    return card.layout == "split" or not card.faces


def is_(card: Card, card_type: str) -> bool:
    return card_type in card.type_line.types


def creature(card: Card, subtype: str | None = None, colour: str | None = None) -> bool:
    return (
        is_(card, "Creature")
        and (subtype is None or subtype in card.type_line.subtypes)
        and (colour is None or colour in card.colours)
    )


def legendary(card: Card) -> bool:
    return "Legendary" in card.type_line.supertypes


def status(card: Card, format_name: str) -> str | None:
    return card.legalities.get(format_name)


def mana_value_words(value: float) -> str:
    """A mana value as the record writes it: 3, not 3.0; 0.5 stays 0.5."""
    return format(Decimal(repr(value)).normalize(), "f")


# ------------------------------------------------------------------ answers in the record's shape

NONE = {"kind": "none"}


def cards_answer(facts: Facts, ids: Iterable[str]) -> dict:
    found = sorted({(facts.cards[i].name, i) for i in ids})
    if not found:
        return NONE
    return {"kind": "cards", "cards": [{"id": i, "name": name} for name, i in found]}


def artists_answer(names: Iterable[str | None]) -> dict:
    found = sorted({name for name in names if name})
    return {"kind": "artists", "artists": found} if found else NONE


def sets_answer(facts: Facts, codes: Iterable[str]) -> dict:
    found = sorted({(facts.set_name[code], code) for code in codes})
    if not found:
        return NONE
    return {"kind": "sets", "sets": [{"code": code, "name": name} for name, code in found]}


def values_answer(values: Iterable[str]) -> dict:
    found = sorted(set(values))
    return {"kind": "values", "values": found} if found else NONE


def count_answer(n: int) -> dict:
    return {"kind": "count", "count": n}


def top(scored: Iterable[tuple[object, float | str]], highest: bool = True) -> list:
    """The items with the best score; every one of them when several tie."""
    scored = list(scored)
    if not scored:
        return []
    best = (max if highest else min)(score for _, score in scored)
    return [item for item, score in scored if score == best]


# ------------------------------------------------------------------ one predicate per template

Filling = dict[str, object]
Predicate = Callable[[Facts, Filling], dict]


def each(facts: Facts, test: Callable[[Card], bool]) -> list[str]:
    return [card_id for card_id, card in facts.cards.items() if test(card)]


def artist_of(facts: Facts, filling: Filling) -> str:
    return facts.artist_name[int(filling["artist"])]


def _lookup(facts: Facts, f: Filling) -> Card:
    return facts.cards[str(f["card"])]


def lookup_01(facts, f):
    card = _lookup(facts, f)
    if card.faces or not card.rules_text:
        return NONE
    return {"kind": "card_text", "card": {"id": card.oracle_id, "name": card.name}}


def lookup_02(facts, f):
    card = _lookup(facts, f)
    return values_answer([] if card.faces or not card.mana_cost else [card.mana_cost])


def lookup_04(facts, f):
    card = _lookup(facts, f)
    if card.power is None or card.toughness is None:
        return NONE
    return values_answer([f"{card.power}/{card.toughness}"])


def lookup_09(facts, f):
    card = _lookup(facts, f)
    return values_answer(card.keywords if keywords_its_own(card) else [])


def lookup_12(facts, f):
    card_id = str(f["card"])
    first = facts.first[card_id]
    return artists_answer(p.artist for p in facts.by_card[card_id] if p.released_at == first)


def filter_01(facts, f, legend=False):
    return each(
        facts,
        lambda c: (
            creature(c, colour=f["colour"])
            and (legendary(c) or not legend)
            and f["keyword"] in c.keywords
            and keywords_its_own(c)
            and c.mana_value == f["mana_value"]
        ),
    )


def filter_09(facts, f):
    return each(
        facts,
        lambda c: (
            creature(c, colour=f["colour"])
            and f["keyword"] in c.keywords
            and keywords_its_own(c)
            and whole(c.power) is not None
            and whole(c.power) >= f["power"]
        ),
    )


def filter_02(facts, f):
    return each(
        facts,
        lambda c: (
            creature(c, f["creature_subtype"], f["colour"]) and c.mana_value <= f["mana_value"]
        ),
    )


def filter_04(facts, f):
    return each(
        facts,
        lambda c: (
            f["colour"] in c.colours
            and is_(c, f["card_type"])
            and status(c, f["format"]) == "banned"
        ),
    )


def filter_05(facts, f):
    return each(
        facts,
        lambda c: (
            f["colour"] in c.colours
            and is_(c, "Instant")
            and c.mana_value == f["mana_value"]
            and status(c, f["format"]) == "legal"
        ),
    )


def filter_06(facts, f):
    return each(
        facts,
        lambda c: (
            creature(c, f["creature_subtype"])
            and whole(c.power) is not None
            and whole(c.power) >= f["power"]
        ),
    )


def filter_07(facts, f):
    return each(
        facts,
        lambda c: (
            f["colour"] in c.colours
            and is_(c, f["card_type"])
            and f["set"] in facts.first_sets[c.oracle_id]
        ),
    )


def filter_08(facts, f):
    return each(
        facts,
        lambda c: (
            f["colour"] in c.colours
            and is_(c, f["card_type"])
            and facts.first[c.oracle_id][:4] == str(f["year"])
            and c.mana_value == f["mana_value"]
        ),
    )


def filter_10(facts, f):
    return each(
        facts,
        lambda c: (
            is_(c, "Artifact")
            and f["keyword"] in c.keywords
            and keywords_its_own(c)
            and status(c, f["format"]) == "legal"
            and c.mana_value == f["mana_value"]
        ),
    )


def filter_11(facts, f):
    artist = artist_of(facts, f)
    return [p.card_id for p in facts.by_set.get(str(f["set"]), []) if p.artist == artist]


def filter_12(facts, f):
    return each(
        facts,
        lambda c: (
            creature(c, f["creature_subtype"], f["colour"])
            and f["keyword"] in c.keywords
            and keywords_its_own(c)
        ),
    )


FILTERS: dict[str, Callable[[Facts, Filling], list[str]]] = {
    "filter-01": filter_01,
    "filter-02": filter_02,
    "filter-03": lambda facts, f: filter_01(facts, f, legend=True),
    "filter-04": filter_04,
    "filter-05": filter_05,
    "filter-06": filter_06,
    "filter-07": filter_07,
    "filter-08": filter_08,
    "filter-09": filter_09,
    "filter-10": filter_10,
    "filter-11": filter_11,
    "filter-12": filter_12,
}


def counted(test: Callable[[Card, Filling], bool]) -> Predicate:
    return lambda facts, f: count_answer(sum(test(card, f) for card in facts.cards.values()))


def counted_with_facts(test: Callable[[Facts, Card, Filling], bool]) -> Predicate:
    return lambda facts, f: count_answer(sum(test(facts, card, f) for card in facts.cards.values()))


def best_cards(
    candidates: Callable[[Facts, Filling], Iterable[tuple[str, float | str]]],
    highest: bool = True,
) -> Predicate:
    return lambda facts, f: cards_answer(facts, top(candidates(facts, f), highest))


def best_of_04(facts, f):
    for card_id, sets in facts.first_sets.items():
        if f["set"] in sets:
            yield card_id, len(facts.by_card[card_id])


def best_of_07(facts, f):
    printed: dict[str, set[str]] = {}
    for card_id in each(facts, lambda c: creature(c, f["creature_subtype"], f["colour"])):
        for p in facts.by_card[card_id]:
            if p.artist:
                printed.setdefault(p.artist, set()).add(p.printing_id)
    return artists_answer(top((artist, len(ids)) for artist, ids in printed.items()))


def best_of_08(facts, f):
    held: dict[str, set[str]] = {}
    for card_id in each(facts, lambda c: creature(c, f["creature_subtype"])):
        for p in facts.by_card[card_id]:
            if p.set_type in EXPANSION_OR_CORE:
                held.setdefault(p.set_code, set()).add(card_id)
    return sets_answer(facts, top((code, len(ids)) for code, ids in held.items()))


def multi_step_01(facts, f):
    def artists(subtype):
        return {
            p.artist
            for card_id in each(facts, lambda c: legendary(c) and creature(c, subtype))
            for p in facts.by_card[card_id]
            if p.artist
        }

    return artists_answer(artists(f["legendary_subtype"]) & artists(f["other_subtype"]))


def multi_step_04(facts, f):
    named = facts.first_sets[str(f["card"])]
    return cards_answer(
        facts,
        each(
            facts,
            lambda c: creature(c, colour=f["colour"]) and facts.first_sets[c.oracle_id] & named,
        ),
    )


def multi_step_07(facts, f):
    codes = set()
    for card_id in filter_12(facts, f):
        codes |= {s for s in facts.first_sets[card_id] if facts.set_type[s] in EXPANSION_OR_CORE}
    return sets_answer(facts, codes)


def multi_step_11(facts, f):
    of_the_card = {p.artist for p in facts.by_card[str(f["card"])] if p.artist}
    also = {
        p.artist
        for card_id in each(facts, lambda c: creature(c, f["creature_subtype"]))
        for p in facts.by_card[card_id]
        if p.artist in of_the_card
    }
    return artists_answer(also)


def multi_step_12(facts, f):
    formats = set()
    for card_id in each(
        facts,
        lambda c: (
            f["colour"] in c.colours
            and is_(c, f["card_type"])
            and facts.first[c.oracle_id][:4] == str(f["year"])
        ),
    ):
        card = facts.cards[card_id]
        formats |= {
            FORMAT_NAMES[n]
            for n, s in card.legalities.items()
            if n in FORMAT_NAMES and s == "banned"
        }
    return values_answer(formats)


PREDICATES: dict[str, Predicate] = {
    # Lookup: one card's own facts.
    "lookup-01": lookup_01,
    "lookup-02": lookup_02,
    "lookup-03": lambda facts, f: values_answer([mana_value_words(_lookup(facts, f).mana_value)]),
    "lookup-04": lookup_04,
    "lookup-05": lambda facts, f: values_answer(COLOUR_NAMES[c] for c in _lookup(facts, f).colours),
    "lookup-06": lambda facts, f: values_answer(
        COLOUR_NAMES[c] for c in _lookup(facts, f).colour_identity
    ),
    "lookup-07": lambda facts, f: values_answer(_lookup(facts, f).type_line.types),
    "lookup-08": lambda facts, f: values_answer(_lookup(facts, f).type_line.subtypes),
    "lookup-09": lookup_09,
    "lookup-10": lambda facts, f: values_answer(
        FORMAT_NAMES[n]
        for n, s in _lookup(facts, f).legalities.items()
        if n in FORMAT_NAMES and s == "banned"
    ),
    "lookup-11": lambda facts, f: values_answer([facts.first[str(f["card"])]]),
    "lookup-12": lookup_12,
    # Filter: every card that meets the conditions.
    **{
        template_id: (lambda find: lambda facts, f: cards_answer(facts, find(facts, f)))(find)
        for template_id, find in FILTERS.items()
    },
    # Count: one number.
    "count-01": counted(
        lambda c, f: (
            creature(c, f["creature_subtype"], f["colour"]) and c.mana_value <= f["mana_value"]
        )
    ),
    "count-02": counted(
        lambda c, f: (
            f["keyword"] in c.keywords and keywords_its_own(c) and status(c, f["format"]) == "legal"
        )
    ),
    "count-03": lambda facts, f: count_answer(
        sum(
            is_(c, f["card_type"]) and facts.first[c.oracle_id][:4] == str(f["year"])
            for c in facts.cards.values()
        )
    ),
    "count-04": lambda facts, f: count_answer(len(facts.by_artist.get(artist_of(facts, f), []))),
    "count-05": counted(
        lambda c, f: f["colour"] in c.colours and status(c, f["format"]) == "banned"
    ),
    "count-06": lambda facts, f: count_answer(
        sum(p.rarity == f["rarity"] for p in facts.by_set.get(str(f["set"]), []))
    ),
    "count-07": counted(
        lambda c, f: (
            creature(c, f["creature_subtype"])
            and f["keyword"] in c.keywords
            and keywords_its_own(c)
        )
    ),
    "count-08": counted(
        lambda c, f: legendary(c) and is_(c, f["card_type"]) and f["colour"] in c.colours
    ),
    "count-09": lambda facts, f: count_answer(
        sum(
            is_(c, f["card_type"])
            and c.mana_value == f["mana_value"]
            and facts.official_rulings[c.oracle_id] > 0
            for c in facts.cards.values()
        )
    ),
    "count-10": counted_with_facts(
        lambda facts, c, f: f["colour"] in c.colours and f["set"] in facts.first_sets[c.oracle_id]
    ),
    "count-11": counted(
        lambda c, f: (
            creature(c, colour=f["colour"])
            and whole(c.power) is not None
            and whole(c.power) >= f["power"]
            and c.mana_value <= f["mana_value"]
        )
    ),
    "count-12": lambda facts, f: count_answer(
        len(
            {
                p.card_id
                for p in facts.by_set.get(str(f["set"]), [])
                if f["colour"] in facts.cards[p.card_id].colours
            }
        )
    ),
    # Best of: the top of a ranking, every one of them when several tie.
    "best_of-01": best_cards(
        lambda facts, f: (
            (c.oracle_id, whole(c.power))
            for c in facts.cards.values()
            if creature(c, colour=f["colour"])
            and f["keyword"] in c.keywords
            and keywords_its_own(c)
            and c.mana_value <= f["mana_value"]
            and whole(c.power) is not None
        )
    ),
    "best_of-02": best_cards(
        lambda facts, f: (
            (c.oracle_id, whole(c.toughness))
            for c in facts.cards.values()
            if creature(c, f["creature_subtype"]) and whole(c.toughness) is not None
        )
    ),
    "best_of-03": best_cards(
        lambda facts, f: (
            (c.oracle_id, c.mana_value)
            for c in facts.cards.values()
            if f["colour"] in c.colours
            and is_(c, f["card_type"])
            and status(c, f["format"]) == "legal"
        )
    ),
    "best_of-04": best_cards(best_of_04),
    "best_of-05": best_cards(
        lambda facts, f: (
            (c.oracle_id, facts.official_rulings[c.oracle_id])
            for c in facts.cards.values()
            if f["colour"] in c.colours
            and is_(c, f["card_type"])
            and facts.official_rulings[c.oracle_id] > 0
        )
    ),
    "best_of-06": best_cards(
        lambda facts, f: (
            (c.oracle_id, facts.first[c.oracle_id])
            for c in facts.cards.values()
            if creature(c, f["creature_subtype"], f["colour"])
        ),
        highest=False,
    ),
    "best_of-07": best_of_07,
    "best_of-08": best_of_08,
    "best_of-09": best_cards(
        lambda facts, f: (
            (c.oracle_id, whole(c.power))
            for c in facts.cards.values()
            if creature(c)
            and f["keyword"] in c.keywords
            and keywords_its_own(c)
            and c.mana_value == f["mana_value"]
            and whole(c.power) is not None
        )
    ),
    "best_of-10": best_cards(
        lambda facts, f: (
            (c.oracle_id, len(facts.by_card[c.oracle_id]))
            for c in facts.cards.values()
            if legendary(c) and creature(c, colour=f["colour"])
        )
    ),
    "best_of-11": best_cards(
        lambda facts, f: (
            (c.oracle_id, c.mana_value)
            for c in facts.cards.values()
            if f["colour"] in c.colours
            and is_(c, f["card_type"])
            and status(c, f["format"]) == "banned"
        ),
        highest=False,
    ),
    "best_of-12": best_cards(
        lambda facts, f: (
            (c.oracle_id, facts.first[c.oracle_id])
            for c in facts.cards.values()
            if creature(c, f["creature_subtype"])
        )
    ),
    # Multi-step: from one kind of thing to another.
    "multi_step-01": multi_step_01,
    "multi_step-02": lambda facts, f: sets_answer(
        facts, (p.set_code for p in facts.by_card[str(f["card"])])
    ),
    "multi_step-03": lambda facts, f: artists_answer(
        p.artist for p in facts.by_card[str(f["card"])]
    ),
    "multi_step-04": multi_step_04,
    "multi_step-05": lambda facts, f: cards_answer(
        facts,
        (
            p.card_id
            for p in facts.by_artist.get(artist_of(facts, f), [])
            if creature(facts.cards[p.card_id], f["creature_subtype"])
        ),
    ),
    "multi_step-06": lambda facts, f: count_answer(
        len(
            {
                p.artist
                for card_id in each(
                    facts, lambda c: creature(c, f["creature_subtype"], f["colour"])
                )
                for p in facts.by_card[card_id]
                if p.artist
            }
        )
    ),
    "multi_step-07": multi_step_07,
    "multi_step-08": lambda facts, f: artists_answer(
        p.artist
        for p in facts.by_set.get(str(f["set"]), [])
        if creature(facts.cards[p.card_id], f["creature_subtype"], f["colour"])
    ),
    "multi_step-09": lambda facts, f: values_answer(
        str(int(p.released_at[:4])) for p in facts.by_card[str(f["card"])]
    ),
    "multi_step-10": lambda facts, f: count_answer(
        len({p.set_code for p in facts.by_artist.get(artist_of(facts, f), [])})
    ),
    "multi_step-11": multi_step_11,
    "multi_step-12": multi_step_12,
}


# ------------------------------------------------------------------ the check


@dataclass
class Outcome:
    checked: int = 0
    templates: set[str] = field(default_factory=set)
    differences: list[str] = field(default_factory=list)


def answer_for(facts: Facts, templates: dict[str, dict], question: dict) -> dict | None:
    """The true answer worked out from the files, or None when no predicate covers the
    question's template. `templates` maps each template id to its summary in the record,
    which names a None template's twin."""
    template = templates[question["template"]]
    proving = template.get("twin") if template["type"] == "none" else template["id"]
    predicate = PREDICATES.get(proving)
    if predicate is None:
        return None
    return predicate(facts, question["filling"])


def cross_check(facts: Facts, record: dict) -> Outcome:
    """Work out every question's true answer from the files and compare it with the
    build's. The record must hold every question whole: a build before it is sealed."""
    templates = {t["id"]: t for t in record["templates"]}
    outcome = Outcome()
    for question in record["questions"]:
        found = answer_for(facts, templates, question)
        if found is None:
            continue
        outcome.checked += 1
        outcome.templates.add(question["template"])
        filling = question["filling"]
        # A held-back answer is never shown, not even where it differs.
        held_back = question.get("split") == "held_back"
        if "artist" in filling and artist_of(facts, filling) not in question["text"]:
            outcome.differences.append(f"{question['id']}: its artist number names another")
        elif found != question["answer"]:
            outcome.differences.append(
                f"{question['id']}: held back, and the card files give another answer"
                if held_back
                else f"{question['id']}: the card files give {short(found)}"
            )
    return outcome


def short(answer: dict) -> str:
    """An answer in a few words, for a difference line."""
    kind = answer["kind"]
    if kind == "none":
        return "no answer"
    if kind == "count":
        return f"a count of {answer['count']}"
    if kind == "card_text":
        return answer["card"]["name"]
    items = answer[kind]
    shown = [
        item.get("name", item.get("code")) if isinstance(item, dict) else item for item in items
    ]
    more = f" and {len(shown) - 3} more" if len(shown) > 3 else ""
    return ", ".join(map(str, shown[:3])) + more
