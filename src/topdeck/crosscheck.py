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

The same goes for my 108 chosen questions: each proved key has a check of its own here,
and each ruling a key names is found again in the rulings file, by its place among the
rulings kept, its card and a SHA-256 of its text, as is each card's rules text a key cites.
`topdeck chosen --cross-check` compares them with the graph's. `topdeck out-of-scope
--cross-check` checks the out-of-scope questions' premises and the bank's citations the
same way.
"""

from __future__ import annotations

import hashlib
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
    collector_number: str = ""


@dataclass
class Facts:
    """Everything the predicates read, worked out once from the files."""

    cards: dict[str, Card]
    printings: list[Printed]
    # How many rulings Wizards wrote for each card, an exact repeat counted once.
    official_rulings: Counter[str] = field(default_factory=Counter)
    # Each ruling kept, by its place among them in the file's order, as the graph numbers
    # them: its card, who wrote it and a SHA-256 of its text. And how many of Wizards'
    # rulings hold each text, by its SHA-256.
    ruling_places: dict[int, tuple[str, str, str]] = field(default_factory=dict)
    official_texts: Counter[str] = field(default_factory=Counter)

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
        self.by_name: dict[str, list[str]] = {}
        for card_id, card in self.cards.items():
            self.by_name.setdefault(card.name, []).append(card_id)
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
                collector_number=entry.get("collector_number", ""),
            )
        )
    kept, _, _ = sort_cards(read_entries(folder / oracle_file.filename), real)
    cards = {card.oracle_id: card for card in kept}
    rulings: Counter[str] = Counter()
    places: dict[int, tuple[str, str, str]] = {}
    texts: Counter[str] = Counter()
    seen = set()
    for ruling in read_entries(folder / rulings_file.filename):
        key = (ruling["oracle_id"], ruling["source"], ruling["published_at"], ruling["comment"])
        if ruling["oracle_id"] not in cards or key in seen:
            continue
        seen.add(key)
        digest = sha256(ruling["comment"])
        places[len(places) + 1] = (ruling["oracle_id"], ruling["source"], digest)
        if ruling["source"] == WIZARDS:
            rulings[ruling["oracle_id"]] += 1
            texts[digest] += 1
    return Facts(cards, [p for p in printed if p.card_id in cards], rulings, places, texts)


def sha256(text: str) -> str:
    """A SHA-256 of a text's UTF-8 bytes: how a ruling or a card's rules text is named
    without its words."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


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


# ------------------------------------------------------------------ my 108 chosen questions
#
# Each proved question has a check here, written apart from its query, and each ruling a
# key names is found again in the rulings file by its place, its card and the SHA-256 of
# its text. The words of each question are in questions/chosen_scoring.toml.

ChosenCheck = Callable[[Facts], dict]
EIGHT_FORMATS = tuple(FORMAT_NAMES)


def the(facts: Facts, name: str) -> str:
    """The id of the one card that counts with this name."""
    (card_id,) = facts.by_name[name]
    return card_id


def yes_no(answer: bool) -> dict:
    return {"kind": "values", "values": ["yes" if answer else "no"]}


def printings_of(facts: Facts, name: str) -> list[Printed]:
    return facts.by_card.get(the(facts, name), [])


def creatures(facts: Facts) -> Iterable[Card]:
    return (card for card in facts.cards.values() if is_(card, "Creature"))


def has_keywords(card: Card, *names: str) -> bool:
    return keywords_its_own(card) and set(names) <= set(card.keywords)


def only_colour(card: Card, colour: str) -> bool:
    return card.colours == {colour}


def legal_in(card: Card, format_name: str) -> bool:
    return status(card, format_name) == "legal"


def by_artist(facts: Facts, artist: str) -> list[Printed]:
    return facts.by_artist.get(artist, [])


def chosen_15(facts):
    return cards_answer(
        facts,
        (
            p.card_id
            for p in facts.by_set.get("war", [])
            if p.collector_number.endswith("★") and is_(facts.cards[p.card_id], "Planeswalker")
        ),
    )


def chosen_16(facts):
    for printed in facts.by_card.values():
        artists = [p.artist for p in printed]
        if len(artists) >= 2 and None not in artists and len(set(artists)) == len(artists):
            return yes_no(True)
    return yes_no(False)


def chosen_32(facts):
    names = [
        card.name
        for card in facts.cards.values()
        if legendary(card) and "Homunculus" in card.type_line.subtypes
    ]
    return yes_no(
        any("Fblthp" in name for name in names) and all("Fblthp" in name for name in names)
    )


def partner_kind(card: Card) -> str | None:
    """The kind a partner card pairs within: "" for Partner alone, the named kind for
    Partner with a kind such as Friends forever, and None for any other card, Partner
    with a named card included. Reminder text is set aside."""
    for line in card.rules_text.split("\n"):
        ability = line.split(" (")[0]
        if ability == "Partner":
            return ""
        if ability.startswith("Partner—"):
            return ability.removeprefix("Partner—").strip()
    return None


def chosen_34(facts):
    partners = [
        (card, partner_kind(card))
        for card in facts.cards.values()
        if has_keywords(card, "Partner")
        and legal_in(card, "commander")
        and partner_kind(card) is not None
    ]
    return values_answer(
        f"{one.name} and {two.name}"
        for one, kind in partners
        for two, other in partners
        if kind == other
        and one.name < two.name
        and one.colour_identity | two.colour_identity == set("WUBR")
    )


def chosen_35(facts):
    one, two = (facts.cards[the(facts, name)] for name in ("Damnation", "Wrath of God"))

    def kinds(card: Card) -> list:
        line = card.type_line
        return [sorted(line.types), sorted(line.supertypes), sorted(line.subtypes)]

    found = []
    if one.rules_text != two.rules_text:
        found.append("rules text")
    if re.sub("[WUBRG]", "C", one.mana_cost) != re.sub("[WUBRG]", "C", two.mana_cost):
        found.append("mana cost")
    if kinds(one) != kinds(two):
        found.append("types")
    for name in EIGHT_FORMATS:
        if (status(one, name) or "not_legal") != (status(two, name) or "not_legal"):
            found.append(f"status in {name.capitalize()}")
    return yes_no(bool(found))


def chosen_47(facts):
    kicker = [
        p
        for card in facts.cards.values()
        if has_keywords(card, "Kicker")
        for p in facts.by_card.get(card.oracle_id, [])
    ]
    first = min(p.released_at for p in kicker)
    return sets_answer(facts, (p.set_code for p in kicker if p.released_at == first))


def flyers_by_colour(facts):
    counts = Counter(
        colour
        for card in creatures(facts)
        if has_keywords(card, "Flying")
        for colour in card.colours
    )
    return {COLOUR_NAMES[colour]: n for colour, n in counts.items()}


def chosen_63(facts):
    held: dict[str, set[str]] = {}
    creature_types: set[str] = set()
    for card in facts.cards.values():
        for line in (card.type_line, *(face.type_line for face in card.faces)):
            for subtype in line.subtypes:
                held.setdefault(subtype, set()).add(card.oracle_id)
                if {"Creature", "Kindred"} & set(line.types):
                    creature_types.add(subtype)
    return values_answer(
        subtype for subtype, ids in held.items() if len(ids) == 1 and subtype in creature_types
    )


def chosen_68(facts):
    mythic = [
        p for p in facts.printings if p.rarity == "mythic" and p.set_type in EXPANSION_OR_CORE
    ]
    first = min(p.released_at for p in mythic)
    return sets_answer(facts, (p.set_code for p in mythic if p.released_at == first))


def chosen_72(facts):
    def two_kinds(card: Card) -> bool:
        lands = {n for n, face in enumerate(card.faces) if "Land" in face.type_line.types}
        beasts = {n for n, face in enumerate(card.faces) if "Creature" in face.type_line.types}
        return any(land != beast for land in lands for beast in beasts)

    return cards_answer(facts, each(facts, two_kinds))


def chosen_82(facts):
    alpha = {p.artist for p in facts.by_set.get("lea", []) if p.artist}
    recent = {p.artist for p in facts.printings if p.artist and p.released_at >= "2024-11-21"}
    return artists_answer(alpha & recent)


def chosen_92(facts):
    painted: dict[str, set[str]] = {}
    for p in facts.printings:
        if p.artist and legal_in(facts.cards[p.card_id], "commander"):
            painted.setdefault(p.artist, set()).add(p.card_id)
    enough = []
    for artist, ids in painted.items():
        cards = [facts.cards[card_id] for card_id in ids]
        for leader in cards:
            if not (legendary(leader) and creature(leader)):
                continue
            others = sum(
                1
                for card in cards
                if card is not leader and card.colour_identity <= leader.colour_identity
            )
            if others >= 99:
                enough.append(artist)
                break
    return artists_answer(enough)


def chosen_108(facts):
    def leads(card: Card) -> bool:
        return (legendary(card) and creature(card)) or (
            "can be your commander" in card.rules_text.lower()
        )

    def from_2016(card: Card) -> bool:
        return "c16" in facts.first_sets.get(card.oracle_id, set())

    return cards_answer(
        facts,
        each(
            facts,
            lambda c: (
                legal_in(c, "commander")
                and len(c.colour_identity) == 4
                and leads(c)
                and not from_2016(c)
            ),
        ),
    )


def both_subtypes(facts, one, two):
    return cards_answer(
        facts,
        each(facts, lambda c: creature(c) and {one, two} <= set(c.type_line.subtypes)),
    )


def fraction(text: str | None) -> bool:
    return text is not None and ("." in text or "½" in text)


CHOSEN_PREDICATES: dict[int, ChosenCheck] = {
    5: lambda facts: cards_answer(
        facts, each(facts, lambda c: has_keywords(c, "Flash", "Cascade"))
    ),
    8: lambda facts: yes_no(all(p.rarity == "rare" for p in printings_of(facts, "Black Lotus"))),
    10: lambda facts: count_answer(
        len({p.card_id for p in facts.by_set.get("lea", []) if p.artist == "Mark Tedin"})
    ),
    12: lambda facts: count_answer(
        len(
            {
                p.card_id
                for p in by_artist(facts, "John Avon")
                if not is_(facts.cards[p.card_id], "Land")
            }
        )
    ),
    15: chosen_15,
    16: chosen_16,
    19: lambda facts: artists_answer(
        p.artist
        for p in printings_of(facts, "Serra Angel")
        if p.released_at == facts.first[the(facts, "Serra Angel")]
    ),
    20: lambda facts: cards_answer(
        facts,
        top(
            (c.oracle_id, whole(c.toughness))
            for c in creatures(facts)
            if whole(c.toughness) is not None
        ),
    ),
    22: lambda facts: cards_answer(
        facts,
        each(
            facts,
            lambda c: legendary(c) and creature(c) and len(c.colours) == 5 and c.mana_value <= 5,
        ),
    ),
    24: lambda facts: cards_answer(facts, each(facts, lambda c: status(c, "pauper") == "banned")),
    28: lambda facts: artists_answer(
        p.artist for p in printings_of(facts, "Thoughtseize") if p.set_code == "lrw"
    ),
    29: lambda facts: both_subtypes(facts, "Dinosaur", "Vampire"),
    30: lambda facts: both_subtypes(facts, "Dinosaur", "Pirate"),
    32: chosen_32,
    34: chosen_34,
    35: chosen_35,
    39: lambda facts: count_answer(
        len(
            {
                p.card_id
                for p in facts.by_set.get("ltr", [])
                if legendary(facts.cards[p.card_id]) and creature(facts.cards[p.card_id])
            }
        )
    ),
    41: lambda facts: cards_answer(
        facts,
        each(
            facts,
            lambda c: (
                legendary(c)
                and creature(c, "Squirrel")
                and legal_in(c, "commander")
                and c.name not in ("Toski, Bearer of Secrets", "Chatterfang, Squirrel General")
            ),
        ),
    ),
    42: lambda facts: cards_answer(
        facts,
        top(
            (c.oracle_id, whole(c.power) + whole(c.toughness))
            for c in creatures(facts)
            if whole(c.power) is not None and whole(c.toughness) is not None
        ),
    ),
    43: lambda facts: yes_no(legal_in(facts.cards[the(facts, "Counterspell")], "modern")),
    45: lambda facts: cards_answer(
        facts,
        (
            p.card_id
            for p in by_artist(facts, "Rebecca Guay")
            if "B" in facts.cards[p.card_id].colours
        ),
    ),
    47: chosen_47,
    48: lambda facts: {
        **cards_answer(
            facts,
            (
                the(facts, name)
                for name in ("Lightning Bolt", "Chain Lightning")
                if not facts.cards[the(facts, name)].faces
            ),
        ),
        "kind": "card_text",
    },
    54: lambda facts: cards_answer(
        facts,
        each(facts, lambda c: creature(c) and has_keywords(c, "Flying", "Trample", "Deathtouch")),
    ),
    56: lambda facts: values_answer(top(flyers_by_colour(facts).items(), highest=False)),
    57: lambda facts: values_answer(top(flyers_by_colour(facts).items())),
    59: lambda facts: cards_answer(
        facts,
        each(facts, lambda c: "you win the game" in c.rules_text.lower() and c.mana_value <= 4),
    ),
    62: lambda facts: cards_answer(
        facts,
        each(
            facts,
            lambda c: (
                fraction(c.power)
                or fraction(c.toughness)
                or any(fraction(f.power) or fraction(f.toughness) for f in c.faces)
            ),
        ),
    ),
    63: chosen_63,
    66: lambda facts: values_answer(
        f"{name}: {keyword}"
        for name in ("Akroma, Angel of Wrath", "Akroma, Angel of Fury")
        for card in [facts.cards[the(facts, name)]]
        if keywords_its_own(card)
        for keyword in card.keywords
    ),
    68: chosen_68,
    69: lambda facts: cards_answer(
        facts,
        each(
            facts,
            lambda c: (
                creature(c)
                and only_colour(c, "B")
                and c.mana_value == 3
                and has_keywords(c, "Flying", "Lifelink")
            ),
        ),
    ),
    72: chosen_72,
    82: chosen_82,
    92: chosen_92,
    100: lambda facts: cards_answer(
        facts,
        each(
            facts,
            lambda c: (
                "Aura" in c.type_line.subtypes
                and re.search(r"(^|\n)Enchant [^\n]*card in a graveyard", c.rules_text, re.I)
            ),
        ),
    ),
    108: chosen_108,
}


def ruling_found(facts: Facts, ruling: dict) -> str | None:
    """Why a ruling a key names is not what the rulings file holds at its place, or None."""
    held = facts.ruling_places.get(ruling["place"])
    if held is None:
        return f"no ruling sits at place {ruling['place']}"
    card_id, source, digest = held
    if card_id != ruling["card_id"] or source != WIZARDS:
        return f"the ruling at place {ruling['place']} is not Wizards' own on {ruling['card']}"
    if digest != ruling["sha256"]:
        return f"the ruling at place {ruling['place']} says something else now"
    if facts.official_texts[digest] != ruling["same_text"]:
        return f"the ruling at place {ruling['place']} sits on another number of cards"
    return None


def text_found(facts: Facts, text: dict) -> str | None:
    """Why a card's rules text a key names is not what the card file holds, or None."""
    card = facts.cards.get(text["card_id"])
    if card is None or card.name != text["card"]:
        return f"{text['card']} is not a card that counts under that id"
    if sha256(card.rules_text) != text["sha256"]:
        return f"the rules text of {text['card']} says something else now"
    return None


def citations_found(facts: Facts, where: str, parts: list[dict], outcome: Outcome) -> None:
    for part in parts:
        for ruling in part["rulings"]:
            outcome.checked += 1
            wrong = ruling_found(facts, ruling)
            if wrong:
                outcome.differences.append(f"{where}: {wrong}")
        for text in part["texts"]:
            outcome.checked += 1
            wrong = text_found(facts, text)
            if wrong:
                outcome.differences.append(f"{where}: {wrong}")


def cross_check_chosen(facts: Facts, record: dict) -> tuple[Outcome, Outcome]:
    """Work out every proved key of the 108 again from the files, and find every ruling
    and rules text a ruling key names. Two outcomes: the proved keys, then the citations."""
    keys, cited = Outcome(), Outcome()
    for question in record["questions"]:
        where = f"question {question['number']}"
        if question["method"] == "proved":
            check = CHOSEN_PREDICATES.get(question["number"])
            if check is None:
                continue
            keys.checked += 1
            found = check(facts)
            if found != question["answer"]:
                keys.differences.append(f"{where}: the card files give {short(found)}")
        elif question["method"] == "ruling":
            citations_found(facts, where, question["parts"], cited)
    return keys, cited


def premises_found(facts: Facts, question: dict) -> list[str]:
    """Every premise of an out-of-scope question the card files don't hold."""
    where, found = question["id"], []
    for card in question.get("cards", []):
        if facts.by_name.get(card["name"]) != [card["id"]]:
            found.append(f"{where}: {card['name']} is not one card that counts under that id")
            continue
        printed = facts.by_card.get(card["id"], [])
        held = facts.cards[card["id"]]
        if "printed_in" in question:
            numbers = {p.collector_number for p in printed if p.set_code == question["printed_in"]}
            if not numbers or question.get("numbered", next(iter(numbers))) not in numbers:
                found.append(f"{where}: {card['name']} has no such printing")
        for wanted, name in (("legal", "legal_in"), ("banned", "banned_in")):
            if name in question and status(held, question[name]) != wanted:
                found.append(f"{where}: {card['name']} is not {wanted} in {question[name]}")
    for code in question.get("sets", []):
        if code not in facts.by_set:
            found.append(f"{where}: no real printing is in {code}")
    return found


def cross_check_out_of_scope(facts: Facts, record: dict) -> Outcome:
    """Check every premise of the out-of-scope questions, and find every ruling and rules
    text the bank names, from the files."""
    outcome = Outcome()
    for question in record["questions"]:
        outcome.checked += 1
        outcome.differences += premises_found(facts, question)
    for question in record["bank"]:
        citations_found(facts, question["id"], question["parts"], outcome)
    return outcome


# ------------------------------------------------------------------ the Comprehensive Rules
# Question 96's pool, decided again by the same rules written a second time, apart from
# topdeck.comprules: with string methods where it uses patterns, and with its words
# written here again. This catches a slip in the code of either; a rule written wrong
# would be written wrong in both.

RULE_TIERS = ("right by the rules", "mine to mark", "wrong by the rules")
REASON_ORDER = ("holds", "glued", "named in", "glossary", "in a headword")


def folded(text: str) -> str:
    """Lower case, with each curly apostrophe made straight."""
    return "".join("'" if ch in "‘’" else ch for ch in text).lower()


def joins(ch: str) -> bool:
    """A character that runs a word on: a letter, a digit, an underscore or a hyphen."""
    return ch.isalnum() or ch in "_-"


def stands_alone(phrase: str, text: str) -> bool:
    """The phrase is somewhere in the text with nothing that runs a word on either side."""
    start = text.find(phrase)
    while start >= 0:
        end = start + len(phrase)
        if (start == 0 or not joins(text[start - 1])) and (
            end == len(text) or not joins(text[end])
        ):
            return True
        start = text.find(phrase, start + 1)
    return False


def glued_on(title: str, name: str) -> bool:
    """The title, of 4 letters or more, starts or ends one of the name's words, with more
    of that word joined on at the other side."""
    if sum(ch.isalpha() for ch in title) < 4:
        return False
    start = name.find(title)
    while start >= 0:
        end = start + len(title)
        before = start > 0 and joins(name[start - 1])
        after = end < len(name) and joins(name[end])
        if before != after:
            return True
        start = name.find(title, start + 1)
    return False


def glossary_terms(first_line: str) -> list[str]:
    """The terms one Glossary entry's first line names: split at ", ", unquoted, and
    without "(Obsolete)"."""
    line = folded(first_line.strip())
    if line.endswith(" (obsolete)"):
        line = line[: -len(" (obsolete)")]
    out = []
    for part in line.split(", "):
        term = part.strip().strip("\"'“”").strip()
        if term:
            out.append(term)
    return out


def rule_number(head: str) -> str | None:
    """701.45 from "701.45." and 702.49d from "702.49d", for rules 701 and 702 only."""
    if head[:4] not in ("701.", "702."):
        return None
    rest = head[4:].removesuffix(".")
    digits = len(rest) - len(rest.lstrip("0123456789"))
    if not digits or not all("a" <= ch <= "z" for ch in rest[digits:]):
        return None
    return head[:4] + rest


def read_rules_again(path: Path) -> tuple[list[tuple[str, str]], list[tuple[str, str]], set[str]]:
    """The rules' titles and their numbers, the numbered lines of rules 701 and 702, and
    the Glossary's terms, read from the file again by the second writing of the rules."""
    text = path.read_bytes().decode("utf-8").removeprefix("\ufeff").replace("\r\n", "\n")
    lines = text.split("\n")
    seen = 0
    for at, line in enumerate(lines):
        seen += line == "Glossary"
        if seen == 2:
            break
    else:
        raise ValueError(f"{path.name} has no second Glossary line")
    body, glossary = lines[:at], lines[at + 1 :]
    if "Credits" not in glossary:
        raise ValueError(f"{path.name} has no Credits line after its Glossary")
    glossary = glossary[: glossary.index("Credits")]
    titles, numbered = [], []
    for line in body:
        head, _, rest = line.partition(" ")
        number = rule_number(head)
        if number is None:
            continue
        numbered.append((number, rest))
        if head.endswith(".") and number[4:].isdigit() and int(number[4:]) > 1:
            titles.append((folded(rest.strip()), number))
    (listing,) = [line for line in body if line.startswith("207.2c ")]
    words = listing.partition("ability words are ")[2].strip().removesuffix(".")
    listed = words.replace(", and ", ", ").split(", ")
    titles += [(folded(word.strip()), "207.2c") for word in listed]
    headwords, first = set(), None
    for line in [*glossary, ""]:
        if not line.strip():
            if first is not None:
                headwords.update(glossary_terms(first))
            first = None
        elif first is None:
            first = line
    return titles, numbered, headwords


def rule_tiers_again(path: Path, names: list[str]) -> list[dict]:
    """Each name's tier, rule number or reasons, by the same rules written a second time."""
    titles, numbered, headwords = read_rules_again(path)
    first_number = {}
    for title, number in titles:
        first_number.setdefault(title, number)
    lines = [(number, folded(text)) for number, text in numbered]
    in_order = sorted(headwords)
    out = []
    for name in names:
        key = folded(name)
        if key in first_number:
            out.append({"name": name, "tier": RULE_TIERS[0], "rule": first_number[key]})
            continue
        reasons = []
        for title, number in titles:
            if stands_alone(title, key):
                reasons.append({"why": "holds", "title": title, "rule": number})
            if glued_on(title, key):
                reasons.append({"why": "glued", "title": title, "rule": number})
        for number, line in lines:
            if stands_alone(key, line):
                reasons.append({"why": "named in", "rule": number})
                break
        if key in headwords:
            reasons.append({"why": "glossary"})
        for headword in in_order:
            if headword != key and stands_alone(key, headword):
                reasons.append({"why": "in a headword", "headword": headword})
                break
        reasons.sort(key=lambda r: (REASON_ORDER.index(r["why"]), r.get("title", "")))
        if reasons:
            out.append({"name": name, "tier": RULE_TIERS[1], "reasons": reasons})
        else:
            out.append({"name": name, "tier": RULE_TIERS[2]})
    return out


def cross_check_rules(path: Path, found: dict) -> Outcome:
    """Decide every name of question 96's pool again by the same rules written a second
    time, and name each one whose tier, rule number or reasons differ from the first
    writing's. A slip in the code of either shows; a rule written wrong in both does not."""
    outcome = Outcome()
    first = {entry["name"]: entry for entry in found["names"]}
    for entry in rule_tiers_again(path, list(first)):
        outcome.checked += 1
        before = first[entry["name"]]
        if entry["tier"] != before["tier"]:
            outcome.differences.append(
                f"{entry['name']}: {entry['tier']} as written the second time, "
                f"{before['tier']} as written first"
            )
        elif entry != before:
            outcome.differences.append(
                f"{entry['name']}: {entry['tier']} both ways, but for other reasons"
            )
    return outcome
