"""The golden questions from templates: each filled from the graph, each with a true answer
that its proving query gives.

A template is a question with blanks, a list of what its words mean, and one SQL query I
write and test by hand. The query reads the cards, their printings and the links read
from official fields, never a community tag, so its rows are the true answer. Before it
fills any, the build checks that every row of those tables says "given", the rulings
aside, where every query must keep to Wizards' own. Meanings many templates share are
written once, in 0-words.toml, and each template names the ones it uses; the record
writes every template's words out in full.

Each template is filled four ways, in a fixed order. When a template has at most
ALL_AT_ONCE fillings, all of them are put in order by a hash of the seed, the template
and the filling. When it has more (one template pairs a card with a creature type), they
are drawn one at a time by a random generator seeded with the seed and the template.
Either way the same graph always gives the same 288 questions.

Not every filling makes a fair question. A list answer must hold 1 to 25 items, since a
longer one is the Count type's job; a count must be at least 1; a Best-of question must
have 1 to 5 tied at the top and rank at least one candidate below them; a blank such as
"costs 3 or less" must cut at least one card; no value of a blank may appear in more
than two of a template's four questions; and, apart from the None templates, the four
questions of a template must have four different answers. A Filter question is kept
only if its None twin can be made from it, so the Filter questions lean to values one
step from empty. The draw walks the fixed order and keeps the first four fillings that
qualify.

A None question is a Filter question with one condition changed so that nothing matches.
Each None template names its Filter twin and the blank it changes, and each of its four
questions is twinned with one of the twin's four, so "none" can be scored only when the
twin is answered right too (a broken query also returns nothing). The emptiness must come
from the combination: for every other blank, some value of it would make the question
non-empty again.

Templates that ask nearly the same thing form a family, and a family sits wholly on one
side of the split: half the templates of each type are for tuning and half are held
back. The held-back questions are sealed: the record keeps only their ids and one hash
over the whole half, and the full questions are written to a git-ignored file. The hash
proves the half unchanged; it does not hide it from anyone who runs the build.

Every query runs in a read-only transaction that is rolled back, and the planner checks
each filling before it runs: every table it scans, every function it calls and every
scan of the rulings or the keywords.

The record holds ids and names, never a card's rules text: whether card text may sit in a
public repo is still an open question in the blueprint.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import random
import re
import tomllib
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import psycopg
from psycopg import sql

from topdeck.graph import COLOURS, SCHEMA, _checked
from topdeck.snapshot import SNAPSHOT_DATE

TEMPLATES = Path("questions/templates")
SEED = "topdeck-golden-2026-11-27"
TYPES = ("lookup", "filter", "count", "best_of", "multi_step", "none")
TEMPLATES_PER_TYPE = 12
FILLINGS = 4
LIST_MAX = 25
# A Best-of question with more than this many tied at the top reads as a list, not as a
# question about the best one.
TIE_MAX = 5
# No value of a blank appears in more than this many of a template's questions.
SAME_VALUE_MAX = 2
TUNING, HELD_BACK = "tuning", "held_back"
# How many fillings the draw may try for one template before it says the template is
# too narrow to fill four ways.
MOST_TRIES = 3000
# Up to this many fillings, every one is put in the fixed order at once; past it, they
# are drawn one at a time.
ALL_AT_ONCE = 200_000

# What a template's answer is, and the columns its query returns:
#   cards      card_id, name             a list of cards
#   artists    name                      a list of artists
#   sets       code, name                a list of sets
#   values     value                     a list of plain values: a cost, a date, a colour
#   count      count                     one number
#   card_text  card_id, name             one card, whose rules text the answer must quote
# A Best-of query adds one last column, the same on every row: how many candidates it
# ranked, so the draw can tell a ranking from a list of one.
KINDS = ("cards", "artists", "sets", "values", "count", "card_text")
LISTS = ("cards", "artists", "sets", "values")

# Meanings added to templates without being named: the date of the card files and what
# counts as a card to every template, and the rule for ties to every Best-of template.
ALWAYS = ("as_of", "counted")
BY_TYPE = {"best_of": ("ties",)}

# Tables a proving query may read: the cards, their given links and their printings. The
# community tables are not among them, and a query that reads the rulings must keep to
# the official ones.
ALLOWED_TABLES = frozenset(
    {
        "cards",
        "faces",
        "colours",
        "types",
        "subtypes",
        "supertypes",
        "keywords",
        "formats",
        "sets",
        "artists",
        "printings",
        "rulings",
        "illustrations",
        "card_colour",
        "card_colour_identity",
        "card_type",
        "card_subtype",
        "card_supertype",
        "card_keyword",
        "card_legality",
        "face_colour",
        "face_type",
        "face_subtype",
        "face_supertype",
        "printing_artist",
        "printing_illustration",
    }
)
COMMUNITY_TABLES = frozenset(
    {
        "art_tags",
        "oracle_tags",
        "card_oracle_tag",
        "illustration_art_tag",
        "art_tag_parent",
        "oracle_tag_parent",
    }
)
OFFICIAL_RULINGS = re.compile(r"rulings\.method\s*=\s*'given'")
# What the planner writes when a scan of the rulings keeps to the official ones.
OFFICIAL_IN_PLAN = re.compile(r"(?:\w+\.)?method = 'given'::text")
# Functions that run a query given to them as text, or reach outside the database. The
# planner names each call, even when the text of its query is built from pieces, and a
# plan that calls one is refused: its rows are out of the planner's sight.
QUERY_FUNCTIONS = re.compile(
    r"\b(?:query|table|schema|database|cursor)_to_xml\w*\b|\bts_(?:stat|rewrite)\b"
    r"|\bdblink\w*\b|\bpg_read_\w+\b|\blo_\w+\b"
)
# Plan nodes that write or lock rows. A proving query only reads.
WRITING_NODES = frozenset({"ModifyTable", "LockRows"})
# Scryfall lists keywords for the whole card, every face included. A query that reads the
# keywords keeps to cards whose keywords can't come from another face: cards with no
# faces, and split cards, whose two halves are both the card.
ONE_FACE_KEYWORDS = (
    "(cards.layout = 'split' OR NOT EXISTS "
    "(SELECT 1 FROM faces WHERE faces.card_id = cards.card_id))"
)
# How the planner writes ONE_FACE_KEYWORDS on a scan of the cards: the layout test, or no
# row in faces, which it looks up in a subplan. PostgreSQL 16 writes "NOT (SubPlan 1)",
# "NOT (hashed SubPlan 1)" or both as alternatives; 17 writes "NOT EXISTS(SubPlan 1)", or
# "NOT (ANY (cards.card_id = (hashed SubPlan 1).col1))", naming the id it looks up.
ONE_FACE_IN_PLAN = re.compile(
    r"\((?P<alias>\w+)\.layout = 'split'::text\) OR \(NOT (?P<test>"
    r"\((?:alternatives: )?(?:hashed )?SubPlan \d+(?: or hashed SubPlan \d+)?\)"
    r"|EXISTS\(SubPlan \d+\)"
    r"|\(ANY \((?P<looked_up>\w+)\.card_id = \((?:hashed )?SubPlan \d+\)\.col1\)\))\)"
)
# The meanings that date a card by its first printing. Each rests on what a printing is.
FIRST_PRINTED = ("first_printed", "first_printed_in_set", "first_printed_in_year")

# The values a blank can take, each with the words the question shows. Each query lists
# its values in a fixed order; the draw orders the fillings itself.
FORMAT_WORDS = {
    "standard": "Standard",
    "pioneer": "Pioneer",
    "modern": "Modern",
    "legacy": "Legacy",
    "vintage": "Vintage",
    "pauper": "Pauper",
    "commander": "Commander",
    "premodern": "Premodern",
}
KEYWORD_ABILITIES = (
    "Flying",
    "Trample",
    "Vigilance",
    "Haste",
    "Flash",
    "Reach",
    "Menace",
    "First strike",
    "Lifelink",
    "Deathtouch",
    "Defender",
    "Ward",
    "Double strike",
    "Indestructible",
    "Hexproof",
)
CARD_TYPES = ("Creature", "Instant", "Sorcery", "Artifact", "Enchantment", "Land", "Planeswalker")
RARITY_WORDS = {"common": "common", "uncommon": "uncommon", "rare": "rare", "mythic": "mythic rare"}
# A format blank takes only formats that list no card the census leaves out with the
# status the question asks about. In the pinned files, cards printed only in joke sets
# are banned in Legacy, Vintage and Pauper, and they and cards printed only in Planechase
# decks are legal in Commander, Legacy, Vintage and Pauper. The words say such cards
# never count, but no answer should turn on that footnote, and a None question least of
# all. A card's own formats, as in "In which formats is this card banned?", are all
# eight: the card counts, so the footnote never comes into it.
BANNED_FORMATS = ("standard", "pioneer", "modern", "commander", "premodern")
LEGAL_FORMATS = ("standard", "pioneer", "modern", "premodern")
# How far past its domain a threshold blank is set, to see whether it cuts any card.
PAST_THE_DOMAIN = {"or less": 10**9, "or more": -(10**9)}

DOMAINS: dict[str, str] = {
    # A colour: W, U, B, R or G.
    "colour": "SELECT code, code FROM colours ORDER BY code",
    # A creature subtype at least 40 creatures have.
    "creature_subtype": """
        SELECT subtype, subtype FROM card_subtype
        JOIN card_type USING (card_id) WHERE card_type.type = 'Creature'
        GROUP BY subtype HAVING count(*) >= 40 ORDER BY subtype COLLATE "C"
    """,
    # A keyword ability from the fixed list above that the graph holds.
    "keyword": (
        'SELECT name, name FROM keywords WHERE name = ANY(%(keywords)s) ORDER BY name COLLATE "C"'
    ),
    # A mana value from 0 to 7.
    "mana_value": "SELECT n, n::text FROM generate_series(0, 7) AS n ORDER BY 1",
    # Any mana value a card that counts can have, from 0 to 16: for None questions only.
    "any_mana_value": "SELECT n, n::text FROM generate_series(0, 16) AS n ORDER BY 1",
    # Any whole-number power from 0 to 20: for None questions only.
    "any_power": "SELECT n, n::text FROM generate_series(0, 20) AS n ORDER BY 1",
    # A whole-number power from 2 to 8: "a power of 0 or more" would hold for every card.
    "power": "SELECT n, n::text FROM generate_series(2, 8) AS n ORDER BY 1",
    # A format the question asks whether a card is banned in, or legal in: one from
    # BANNED_FORMATS or LEGAL_FORMATS above.
    "banned_format": (
        "SELECT name, name FROM formats WHERE name = ANY(%(banned_formats)s) "
        'ORDER BY name COLLATE "C"'
    ),
    "legal_format": (
        "SELECT name, name FROM formats WHERE name = ANY(%(legal_formats)s) "
        'ORDER BY name COLLATE "C"'
    ),
    # A card type from the list above.
    "card_type": (
        'SELECT name, name FROM types WHERE name = ANY(%(card_types)s) ORDER BY name COLLATE "C"'
    ),
    # A rarity a printing can have.
    "rarity": "SELECT r, r FROM unnest(%(rarities)s::text[]) AS r ORDER BY 1",
    # A year a card was first printed in, from 1993 to the year of the card files.
    "year": """
        SELECT y, y::text
        FROM generate_series(1993, extract(year FROM %(snapshot)s::date)::int) AS y
        ORDER BY 1
    """,
    # An ordinary set, expansion or core, with at least 150 real printings in the graph.
    "set": """
        SELECT sets.code, sets.name FROM sets JOIN printings ON printings.set_code = sets.code
        WHERE sets.set_type IN ('expansion', 'core')
        GROUP BY sets.code, sets.name HAVING count(*) >= 150 ORDER BY sets.code COLLATE "C"
    """,
    # An artist credited on at least 100 real printings, never a joint credit such as
    # "A & B", which is a name of its own and not either person.
    "artist": """
        SELECT artists.artist_id, artists.name FROM artists
        JOIN printing_artist USING (artist_id)
        WHERE position(' & ' IN artists.name) = 0
        GROUP BY artists.artist_id, artists.name HAVING count(*) >= 100
        ORDER BY artists.name COLLATE "C"
    """,
    # A card that counts.
    "card": "SELECT card_id, name FROM cards ORDER BY card_id",
    # A card whose colour identity is not just its colours, and is not empty.
    "identity_card": """
        SELECT cards.card_id, cards.name FROM cards
        WHERE EXISTS (SELECT 1 FROM card_colour_identity AS i WHERE i.card_id = cards.card_id)
          AND ARRAY(SELECT i.colour FROM card_colour_identity AS i
                    WHERE i.card_id = cards.card_id ORDER BY i.colour)
              IS DISTINCT FROM
              ARRAY(SELECT c.colour FROM card_colour AS c
                    WHERE c.card_id = cards.card_id ORDER BY c.colour)
        ORDER BY cards.card_id
    """,
    # A legendary creature subtype at least 15 legendary creatures have.
    "legendary_subtype": """
        SELECT card_subtype.subtype, card_subtype.subtype FROM card_subtype
        JOIN card_type ON card_type.card_id = card_subtype.card_id AND card_type.type = 'Creature'
        JOIN card_supertype ON card_supertype.card_id = card_subtype.card_id
         AND card_supertype.supertype = 'Legendary'
        GROUP BY card_subtype.subtype HAVING count(*) >= 15
        ORDER BY card_subtype.subtype COLLATE "C"
    """,
}
DOMAIN_PARAMETERS = {
    "keywords": list(KEYWORD_ABILITIES),
    "banned_formats": list(BANNED_FORMATS),
    "legal_formats": list(LEGAL_FORMATS),
    "card_types": list(CARD_TYPES),
    "rarities": list(RARITY_WORDS),
    "snapshot": SNAPSHOT_DATE,
}


def words_for(domain: str, value, shown: str) -> str:
    """How a value reads in a question. A wider domain named any_X reads like X."""
    domain = domain.removeprefix("any_")
    if domain == "colour":
        return COLOURS[value]
    if domain.endswith("format"):
        return FORMAT_WORDS[value]
    if domain == "keyword":
        return value.lower()
    if domain == "card_type":
        return value.lower()
    if domain == "rarity":
        return RARITY_WORDS[value]
    return shown


@dataclass(frozen=True)
class Template:
    id: str
    type: str
    text: str
    answer: str
    words: tuple[str, ...]
    slots: dict[str, str]
    query: str
    shared: tuple[str, ...] = ()
    family: str | None = None
    twin: str | None = None
    change: str | None = None
    within: str | None = None
    # Blanks such as "costs {mana_value} or less", each with its words: "or less" or
    # "or more". Such a blank must cut at least one card from the answer.
    thresholds: dict[str, str] = field(default_factory=dict)
    note: str = ""
    source: str = ""

    @property
    def blanks(self) -> list[str]:
        return re.findall(r"\{(\w+)\}", self.text)


@dataclass
class Library:
    templates: list[Template] = field(default_factory=list)
    # The meanings templates share, by name, as written: {snapshot} stands for the date
    # of the card files.
    meanings: dict[str, str] = field(default_factory=dict)
    # Meanings written twice, in one file or two.
    repeated: list[str] = field(default_factory=list)

    def by_id(self) -> dict[str, Template]:
        return {template.id: template for template in self.templates}


def load(folder: Path = TEMPLATES) -> Library:
    """Read every template file in the folder, in name order, and the meanings they share."""
    library = Library()
    for path in sorted(folder.glob("*.toml")):
        with path.open("rb") as handle:
            data = tomllib.load(handle)
        for name, meaning in data.get("meanings", {}).items():
            if name in library.meanings:
                library.repeated.append(name)
            library.meanings[name] = meaning
        for entry in data.get("template", []):
            library.templates.append(
                Template(
                    id=entry["id"],
                    type=entry["type"],
                    text=entry.get("text", ""),
                    answer=entry.get("answer", "none" if entry["type"] == "none" else ""),
                    words=tuple(entry.get("words", ())),
                    slots=dict(entry.get("slots", {})),
                    query=entry.get("query", ""),
                    shared=tuple(entry.get("shared", ())),
                    family=entry.get("family"),
                    twin=entry.get("twin"),
                    change=entry.get("change"),
                    within=entry.get("within"),
                    thresholds=dict(entry.get("thresholds", {})),
                    note=entry.get("note", ""),
                    source=path.name,
                )
            )
    return library


def meaning(library: Library, name: str) -> str:
    return library.meanings[name].replace("{snapshot}", SNAPSHOT_DATE)


def words_of(library: Library, template: Template) -> list[str]:
    """Everything a template's words mean, written out in full: the date of the card
    files, the shared meanings it names, its own words, and the rule for ties on a
    Best-of template. A None template has its twin's words, then its own."""
    if template.type == "none":
        twin = library.by_id()[template.twin]
        return [*words_of(library, twin), *template.words]
    names = (*ALWAYS, *template.shared)
    out = [meaning(library, name) for name in names]
    out += list(template.words)
    out += [meaning(library, name) for name in BY_TYPE.get(template.type, ())]
    return out


# What a query holds that is not SQL to read table names from, taken in the order the
# database reads it: a comment, a quoted name, or a string, dollar-quoted, with backslash
# escapes, or plain. Only the strings are emptied. A comment or a quoted name is kept as it
# is, so a quote mark inside one can't start a string that hides what follows.
QUOTED = re.compile(
    r"(?P<kept>--[^\n]*|/\*.*?\*/|\"(?:[^\"]|\"\")*\")"
    r"|\$(?P<tag>\w*)\$.*?\$(?P=tag)\$"
    r"|(?<![\w$])[Ee]'(?:[^'\\]|\\.|'')*'"
    r"|'(?:[^']|'')*'",
    flags=re.DOTALL,
)


def without_strings(query: str) -> str:
    """The query with every string emptied, so words inside one, such as "protection from
    everything" in a pattern, are not read as SQL."""
    return QUOTED.sub(lambda match: match["kept"] or "''", query)


def tables_read(query: str) -> set[str]:
    """The tables a query names after FROM or JOIN, leaving out the names its own WITH
    gives and any word inside a string. Plain enough for queries I write, not a parser for
    any query at all: the planner's own list, from plan_problems, is the check that
    spelling can't fool."""
    text = without_strings(query)
    names = re.findall(r"\b(?:FROM|JOIN)\s+([A-Za-z_][A-Za-z_0-9]*)", text, flags=re.IGNORECASE)
    own = re.findall(
        r"(?:\bWITH|,)\s+([A-Za-z_][A-Za-z_0-9]*)\s+AS\s*\(", text, flags=re.IGNORECASE
    )
    return {name.lower() for name in names} - {name.lower() for name in own}


def plain_sql(text: str) -> str:
    return " ".join(text.split())


def without_comments(query: str) -> str:
    """The query with its comments taken out, each "--" line end and each /* */ block."""
    return re.sub(r"/\*.*?\*/|--[^\n]*", " ", query, flags=re.DOTALL)


CLAUSE_ENDS = re.compile(r"\b(?:GROUP BY|ORDER BY|HAVING|LIMIT|UNION|WINDOW)\b|;")


def where_parts(query: str) -> list[str]:
    """The top-level parts, joined by AND, of every WHERE in the query, comments left out:
    the conditions each row it reads must meet. Plain enough for queries I write."""
    text = plain_sql(without_comments(query))
    parts = []
    for match in re.finditer(r"\bWHERE\b", text):
        depth, quoted, at = 0, False, match.end()
        while at < len(text):
            char = text[at]
            if char == "'":
                quoted = not quoted
            elif not quoted and char == "(":
                depth += 1
            elif not quoted and char == ")":
                depth -= 1
                if depth < 0:
                    break
            elif not quoted and depth == 0 and CLAUSE_ENDS.match(text, at):
                break
            at += 1
        parts += conjuncts(text[match.end() : at])
    return parts


def keeps_to_one_face(query: str) -> bool:
    """Whether a WHERE of the query, comments left out, holds ONE_FACE_KEYWORDS as one of
    its parts, so that no row gets past it by an OR."""
    return _bare(plain_sql(ONE_FACE_KEYWORDS)) in where_parts(query)


def family_of(library: Library) -> dict[str, str]:
    """Each template's family: the name it gives, or its own id. A None template is in
    its Filter twin's family."""
    by_id = library.by_id()
    families = {}
    for template in library.templates:
        if template.type == "none":
            twin = by_id.get(template.twin or "")
            families[template.id] = (twin.family or twin.id) if twin else template.id
        else:
            families[template.id] = template.family or template.id
    return families


def problems(library: Library, per_type: int | None = None) -> list[str]:
    """Everything wrong with the templates as written, before any is filled. Version 1 has
    TEMPLATES_PER_TYPE of each type; another set names its own number."""
    per_type = TEMPLATES_PER_TYPE if per_type is None else per_type
    found = []
    by_id = library.by_id()
    if len(by_id) != len(library.templates):
        found.append("two templates share an id")
    for name in library.repeated:
        found.append(f"the meaning {name!r} is written twice")
    for name in (*ALWAYS, *(n for names in BY_TYPE.values() for n in names)):
        if name not in library.meanings:
            found.append(f"the meaning {name!r} that templates take without naming is missing")
    for kind in TYPES:
        count = sum(template.type == kind for template in library.templates)
        if count != per_type:
            found.append(f"{kind} has {count} templates, not {per_type}")
    twins = {}
    for template in library.templates:
        where = f"{template.id} ({template.source})"
        if template.type not in TYPES:
            found.append(f"{where}: {template.type!r} is not a question type")
            continue
        if not template.words and not template.shared:
            found.append(f"{where}: says nothing about what its words mean")
        for name in template.shared:
            if name not in library.meanings:
                found.append(f"{where}: shares the meaning {name!r}, which is not written")
        if template.type == "none":
            twin = by_id.get(template.twin or "")
            if twin is None or twin.type != "filter":
                found.append(f"{where}: its twin {template.twin!r} is not a Filter template")
                continue
            if template.family is not None:
                found.append(f"{where}: a None template takes its twin's family")
            if template.change not in twin.slots:
                found.append(f"{where}: {template.change!r} is not a blank of {twin.id}")
            if template.within is not None and template.within not in DOMAINS:
                found.append(f"{where}: {template.within!r} is not a domain")
            elif template.within is not None and template.change in twin.slots:
                if template.within != "any_" + twin.slots[template.change]:
                    found.append(
                        f"{where}: {template.within!r} is not the wider range of "
                        f"{twin.slots[template.change]!r}"
                    )
            if template.twin in twins:
                found.append(f"{where}: {template.twin} already has a None twin")
            twins[template.twin] = template.id
            continue
        if template.answer not in KINDS:
            found.append(f"{where}: {template.answer!r} is not an answer kind")
        if set(template.blanks) != set(template.slots):
            found.append(f"{where}: its blanks and its slots differ")
        for slot, domain in template.slots.items():
            if domain not in DOMAINS:
                found.append(f"{where}: {slot} draws from {domain!r}, which is not a domain")
            if f"%({slot})s" not in template.query:
                found.append(f"{where}: its query never uses {slot}")
        said = dict(re.findall(r"\{(\w+)\} (or less|or more)\b", template.text))
        if said != template.thresholds:
            found.append(f"{where}: its thresholds should be {said}, not {template.thresholds}")
        named = set(re.findall(r"%\((\w+)\)s", template.query))
        if not named <= set(template.slots):
            found.append(f"{where}: its query uses {sorted(named - set(template.slots))}")
        found += query_problems(where, template.query, template.shared)
    filters = [template.id for template in library.templates if template.type == "filter"]
    for filter_id in filters:
        if filter_id not in twins:
            found.append(f"{filter_id}: has no None twin")
    return found


def query_problems(where: str, query: str, shared: tuple[str, ...]) -> list[str]:
    """The written check on one proving query, a template's or any other: no community
    table and no table outside the graph, the rulings kept to the official ones, the
    keywords kept to cards whose keywords are their own, and a first printing dated only
    with the words that say what that means."""
    found = []
    read = tables_read(query)
    if read & COMMUNITY_TABLES:
        found.append(f"{where}: reads community tables {sorted(read & COMMUNITY_TABLES)}")
    elif not read <= ALLOWED_TABLES:
        found.append(f"{where}: reads tables outside the graph {sorted(read - ALLOWED_TABLES)}")
    if "rulings" in read and not OFFICIAL_RULINGS.search(query):
        found.append(f"{where}: reads the rulings without keeping to the official ones")
    if "card_keyword" in read:
        if not keeps_to_one_face(query):
            found.append(f"{where}: reads keywords that may come from another face")
        if "keyword_faces" not in shared:
            found.append(f"{where}: reads keywords without sharing 'keyword_faces'")
    dates = re.search(r"\bfirst_printed\b", query)
    if dates and not any(name in shared for name in FIRST_PRINTED):
        found.append(f"{where}: dates a first printing without sharing what that means")
    if (dates or set(FIRST_PRINTED) & set(shared)) and "printing" not in shared:
        found.append(f"{where}: dates a first printing without sharing 'printing'")
    return found


def order(*parts: str) -> str:
    return hashlib.md5("|".join(parts).encode()).hexdigest()


class NoSplit(ValueError):
    """The families can't be split half and half within every type."""


def split(library: Library) -> dict[str, str]:
    """Tuning or held back, for every template. Whole families go to one side, and each
    type has exactly half its templates on each side.

    The families are taken in a fixed order, by a hash of the seed and the family, and
    each tries first the side its own hash names. When a type would have more than half
    its templates on one side, the search steps back and tries the other side."""
    families = family_of(library)
    kind_of = {template.id: template.type for template in library.templates}
    members: dict[str, list[str]] = {}
    for template_id, family in families.items():
        members.setdefault(family, []).append(template_id)
    names = sorted(members, key=lambda name: order(SEED, "family", name))
    size = {kind: sum(k == kind for k in kind_of.values()) for kind in TYPES}
    room = {
        TUNING: {kind: size[kind] // 2 for kind in TYPES},
        HELD_BACK: {kind: size[kind] - size[kind] // 2 for kind in TYPES},
    }
    chosen: dict[str, str] = {}

    def place(at: int) -> bool:
        if at == len(names):
            return True
        name = names[at]
        need: dict[str, int] = {}
        for template_id in members[name]:
            need[kind_of[template_id]] = need.get(kind_of[template_id], 0) + 1
        first = TUNING if int(order(SEED, "side", name), 16) % 2 == 0 else HELD_BACK
        for side in (first, HELD_BACK if first == TUNING else TUNING):
            if all(room[side].get(kind, 0) >= n for kind, n in need.items()):
                for kind, n in need.items():
                    room[side][kind] -= n
                chosen[name] = side
                if place(at + 1):
                    return True
                for kind, n in need.items():
                    room[side][kind] += n
                del chosen[name]
        return False

    if not place(0):
        raise NoSplit("the families can't be split half and half within every type")
    return {template_id: chosen[family] for template_id, family in families.items()}


def domains(cursor: psycopg.Cursor) -> dict[str, list[tuple[object, str]]]:
    """Every domain's values, each with the words a question shows for it."""
    values = {}
    for name, query in DOMAINS.items():
        rows = cursor.execute(query, DOMAIN_PARAMETERS).fetchall()
        values[name] = [(value, words_for(name, value, shown)) for value, shown in rows]
    return values


def key(filling: dict[str, object]) -> str:
    return "|".join(f"{slot}={filling[slot]}" for slot in sorted(filling))


def allowed(template: Template, filling: dict[str, object], values: dict) -> bool:
    """Two blanks from the same domain take different values, in the domain's own order,
    so a pair is asked once and never as a thing paired with itself."""
    last: dict[str, int] = {}
    for slot, value in filling.items():
        domain = template.slots[slot]
        if domain in last:
            place = [candidate for candidate, _ in values[domain]].index(value)
            if not last[domain] < place:
                return False
            last[domain] = place
        elif any(template.slots[other] == domain for other in filling if other != slot):
            last[domain] = [candidate for candidate, _ in values[domain]].index(value)
    return True


def one_at_a_time(template: Template, values: dict) -> bool:
    """Whether a template has more than ALL_AT_ONCE fillings, so the draw takes them one
    at a time rather than putting them all in order."""
    return math.prod(len(values[domain]) for domain in template.slots.values()) > ALL_AT_ONCE


def fillings_in_order(template: Template, values: dict) -> Iterator[dict[str, object]]:
    """The fillings of a template in the draw's fixed order.

    When there are at most ALL_AT_ONCE of them, every one is put in order by a hash of the
    seed, the template and the filling. Past that (a card paired with something else),
    they are drawn one at a time by a random generator seeded with the seed and the
    template, never the same filling twice."""
    slots = list(template.slots)
    pools = [[value for value, _ in values[template.slots[slot]]] for slot in slots]
    total = math.prod(len(pool) for pool in pools)
    if not one_at_a_time(template, values):
        every = [
            filling
            for combination in itertools.product(*pools)
            if allowed(template, filling := dict(zip(slots, combination, strict=True)), values)
        ]
        every.sort(key=lambda filling: order(SEED, template.id, key(filling)))
        yield from every
        return
    generator = random.Random(f"{SEED}|{template.id}")
    seen = set()
    while len(seen) < min(total, MOST_TRIES * 4):
        filling = {slot: generator.choice(pool) for slot, pool in zip(slots, pools, strict=True)}
        label = key(filling)
        if label in seen:
            continue
        seen.add(label)
        if allowed(template, filling, values):
            yield filling


class Refused(ValueError):
    """A proving query reads something it must not, by the planner's own account."""


def _closing(text: str, start: int) -> int:
    """Where the bracket opened at `start` closes, skipping quoted text; -1 if never."""
    depth, quoted = 0, False
    for at in range(start, len(text)):
        if text[at] == "'":
            quoted = not quoted
        elif not quoted and text[at] == "(":
            depth += 1
        elif not quoted and text[at] == ")":
            depth -= 1
            if depth == 0:
                return at
    return -1


def _bare(text: str) -> str:
    text = text.strip()
    while text.startswith("(") and _closing(text, 0) == len(text) - 1:
        text = text[1:-1].strip()
    return text


def conjuncts(condition: str) -> list[str]:
    """The parts of a condition joined by AND at its top level, each without its outer
    brackets: "((a) AND (b OR c))" gives ["a", "b OR c"]."""
    text = _bare(condition)
    parts, depth, quoted, start, at = [], 0, False, 0, 0
    while at < len(text):
        char = text[at]
        if char == "'":
            quoted = not quoted
        elif not quoted and char == "(":
            depth += 1
        elif not quoted and char == ")":
            depth -= 1
        elif not quoted and depth == 0 and text.startswith(" AND ", at):
            parts.append(text[start:at])
            start = at = at + len(" AND ")
            continue
        at += 1
    parts.append(text[start:])
    return [_bare(part) for part in parts]


def plan_nodes(plan: dict) -> Iterator[dict]:
    yield plan
    for child in plan.get("Plans", ()):
        yield from plan_nodes(child)


def plan_problems(
    cursor: psycopg.Cursor,
    query: str,
    filling: dict[str, object],
    schema: str,
    shared: tuple[str, ...] | None = None,
) -> list[str]:
    """What the planner says a query does that it must not, for one filling.

    Every table it scans must be one of the graph's own, in the graph's schema; every
    scan of the rulings must itself keep to the official ones. In a query that scans the
    keywords, every scan of the cards must keep to cards whose keywords are their own:
    its filter must hold, as one of its parts, the layout test or no row in faces, and
    each subplan it names must read faces for that card. When its template is given, it
    must also share the words that say so. It must not write or lock a row, or call a
    function that runs a query given to it as text, such as query_to_xml, whose rows the
    planner never sees. Spelling can't hide a table from the planner: not a comma, a
    quoted name, a comment or a WITH that borrows a table's name, and a comment or an OR
    that is always true can't keep a condition the planner drops. A function the planner
    can't see into and that is not on the QUERY_FUNCTIONS list would still get past, and
    so would keywords read for a card that is never joined to the cards scan."""
    found = []
    (plan,) = cursor.execute("EXPLAIN (VERBOSE, FORMAT JSON) " + query, filling).fetchone()
    called = sorted({match.group(0) for match in QUERY_FUNCTIONS.finditer(json.dumps(plan))})
    if called:
        found.append(f"calls {called[0]}, which runs a query the planner can't see")
    keywords, cards = False, []
    for node in plan_nodes(plan[0]["Plan"]):
        if node.get("Node Type") in WRITING_NODES:
            found.append(f"writes or locks rows ({node['Node Type']})")
            continue
        table = node.get("Relation Name")
        if table is None:
            if node.get("Node Type") == "Function Scan":
                found.append(f"reads a function's rows: {node.get('Function Name')}")
            continue
        if node.get("Schema") != schema:
            found.append(f"reads {node.get('Schema')}.{table}, outside the graph")
        elif table in COMMUNITY_TABLES:
            found.append(f"reads the community table {table}")
        elif table not in ALLOWED_TABLES:
            found.append(f"reads {table}, outside the graph")
        elif table == "rulings":
            conditions = [
                part
                for name in ("Filter", "Index Cond", "Recheck Cond")
                if node.get(name)
                for part in conjuncts(node[name])
            ]
            if not any(OFFICIAL_IN_PLAN.fullmatch(part) for part in conditions):
                found.append("reads the rulings without keeping to the official ones")
        elif table == "card_keyword":
            keywords = True
        elif table == "cards":
            cards.append(node)
    if keywords and (
        not cards
        or not all(one_face_in_plan(node, plan[0]["Plan"]) for node in cards)
        or (shared is not None and "keyword_faces" not in shared)
    ):
        found.append("reads keywords that may come from another face")
    return found


def one_face_in_plan(scan: dict, plan: dict) -> bool:
    """Whether a scan of the cards keeps, by the planner's own account, to cards whose
    keywords are their own: one part of its filter is the layout test or no row in
    faces, and every subplan that part names reads faces, looked up by that card when
    the subplan is not hashed."""
    alias = scan.get("Alias", "cards")
    subplans = {node.get("Subplan Name"): node for node in plan_nodes(plan)}
    for part in conjuncts(scan.get("Filter", "")):
        found = ONE_FACE_IN_PLAN.fullmatch(part)
        if not found or found["alias"] != alias or found["looked_up"] not in (None, alias):
            continue
        names = re.findall(r"(hashed )?(SubPlan \d+)", found["test"])
        if names and all(
            reads_faces(subplans.get(name), alias, bool(hashed)) for hashed, name in names
        ):
            return True
    return False


def reads_faces(subplan: dict | None, alias: str, hashed: bool) -> bool:
    """Whether a subplan reads faces for the card: by a condition that ties faces to the
    card's id, or, when hashed, by listing every face's card id."""
    if subplan is None:
        return False
    tie = {f"faces.card_id = {alias}.card_id", f"{alias}.card_id = faces.card_id"}
    for node in plan_nodes(subplan):
        if node.get("Relation Name") != "faces":
            continue
        if hashed and "faces.card_id" in node.get("Output", ()):
            return True
        conditions = [
            part
            for name in ("Index Cond", "Filter", "Recheck Cond")
            if node.get(name)
            for part in conjuncts(node[name])
        ]
        if tie & set(conditions):
            return True
    return False


class Prover:
    """One template's proving query, run once for each filling. The planner checks each
    filling before it runs, so no row is read that the checks have not seen."""

    def __init__(
        self, cursor: psycopg.Cursor, name: str, query: str, schema: str, shared: tuple[str, ...]
    ):
        self.cursor, self.name, self.query = cursor, name, query
        self.schema, self.shared = schema, shared
        self.rows: dict[str, list[tuple]] = {}

    def __call__(self, filling: dict[str, object]) -> list[tuple]:
        label = key(filling)
        if label not in self.rows:
            found = plan_problems(self.cursor, self.query, filling, self.schema, self.shared)
            if found:
                raise Refused(f"{self.name}: {found[0]}")
            self.rows[label] = run(self.cursor, self.query, filling)
        return self.rows[label]


def not_given(cursor: psycopg.Cursor, schema: str) -> list[str]:
    """The tables a proving query may read that hold a row not read from an official
    field. Every row of every such table must say "given" today. Links pulled out of
    rules text will say otherwise, so they can't slip into a true answer unseen. The
    rulings are the one exception: some are Scryfall's own, and the planner checks that
    every query keeps to the official ones."""
    tables = cursor.execute(
        "SELECT table_name FROM information_schema.columns "
        "WHERE table_schema = %s AND column_name = 'method' ORDER BY table_name",
        (schema,),
    ).fetchall()
    found = []
    for (table,) in tables:
        if table not in ALLOWED_TABLES or table == "rulings":
            continue
        query = sql.SQL("SELECT count(*) FROM {}.{} WHERE method <> 'given'").format(
            sql.Identifier(schema), sql.Identifier(table)
        )
        (others,) = cursor.execute(query).fetchone()
        if others:
            found.append(f"{table} holds links that are not given ({others} of them)")
    return found


def run(cursor: psycopg.Cursor, query: str, filling: dict[str, object]) -> list[tuple]:
    return cursor.execute(query, filling).fetchall()


def ranked(rows: list[tuple]) -> tuple[list[tuple], int]:
    """A Best-of query's rows without their last column, and how many candidates it
    ranked, which that column gives."""
    pools = {row[-1] for row in rows}
    if len(pools) > 1:
        raise ValueError(f"a Best-of query gave two pool sizes: {sorted(pools)}")
    return [row[:-1] for row in rows], int(pools.pop()) if pools else 0


def answer_of(kind: str, rows: list[tuple]) -> dict | None:
    """The answer the rows give, or None when they don't make a fair question."""
    if kind == "count":
        if len(rows) != 1 or rows[0][0] is None or int(rows[0][0]) < 1:
            return None
        return {"kind": "count", "count": int(rows[0][0])}
    if kind == "card_text":
        if len(rows) != 1:
            return None
        return {"kind": "card_text", "card": {"id": str(rows[0][0]), "name": rows[0][1]}}
    distinct = sorted({tuple(str(part) for part in row) for row in rows})
    if not 1 <= len(distinct) <= LIST_MAX:
        return None
    if kind == "cards":
        items = [{"id": card_id, "name": name} for card_id, name in distinct]
        return {
            "kind": "cards",
            "cards": sorted(items, key=lambda item: (item["name"], item["id"])),
        }
    if kind == "sets":
        items = [{"code": code, "name": name} for code, name in distinct]
        return {
            "kind": "sets",
            "sets": sorted(items, key=lambda item: (item["name"], item["code"])),
        }
    if kind == "artists":
        return {"kind": "artists", "artists": sorted(row[0] for row in distinct)}
    return {"kind": "values", "values": sorted(row[0] for row in distinct)}


def best_of_answer(kind: str, rows: list[tuple]) -> dict | None:
    """A Best-of answer, or None when it is not a question about the best: when more
    than TIE_MAX tie for the top, or when no candidate ranks below the top, as in a
    ranking of one card, or of cards that all tie."""
    top, pool = ranked(rows)
    found = answer_of(kind, top)
    if found is None or len(found[kind]) > TIE_MAX or pool <= len(found[kind]):
        return None
    return found


def fair_answer(template: Template, rows: list[tuple]) -> dict | None:
    if template.type == "best_of":
        return best_of_answer(template.answer, rows)
    return answer_of(template.answer, rows)


def essence(template: Template, rows: list[tuple]) -> list[tuple]:
    """The rows as an answer, before any rule for a fair one: a Best-of query's top
    without its last column, each row once, in order."""
    if template.type == "best_of":
        rows, _ = ranked(rows)
    return sorted({tuple(str(part) for part in row) for row in rows})


def cuts(template: Template, prove: Prover, filling: dict[str, object]) -> bool:
    """True when every threshold blank, such as "costs 3 or less", cuts at least one
    card: set past its domain, the blank would give another answer."""
    here = essence(template, prove(filling))
    for slot, words in template.thresholds.items():
        wider = {**filling, slot: PAST_THE_DOMAIN[words]}
        if essence(template, prove(wider)) == here:
            return False
    return True


def crowded(filling: dict[str, object], kept: list[dict]) -> bool:
    """True when a value of this filling already sits in SAME_VALUE_MAX kept fillings."""
    return any(
        sum(question["raw"][slot] == value for question in kept) >= SAME_VALUE_MAX
        for slot, value in filling.items()
    )


def wording(text: str, slots: dict[str, str], filling: dict[str, object], values: dict) -> str:
    """The question as it reads, with each blank in its domain's words."""
    shown = {}
    for slot, value in filling.items():
        domain = values[slots[slot]]
        shown[slot] = next(words for candidate, words in domain if candidate == value)
    text = text.format(**shown)
    return text[0].upper() + text[1:]


class TooNarrow(ValueError):
    """A template can't be filled four ways."""


def plain(value: object) -> object:
    """A filling's value as the record keeps it: ids as text, numbers as numbers."""
    if isinstance(value, int | float | str):
        return value
    return str(value)


def fill(
    cursor: psycopg.Cursor,
    template: Template,
    values: dict,
    schema: str,
    fits: Callable[[dict[str, object]], bool] | None = None,
    prove: Prover | None = None,
) -> list[dict]:
    """The first four fillings of a template, in the fixed order, that make fair questions
    with four different answers, no value of a blank in more than SAME_VALUE_MAX of them
    and every threshold blank cutting a card. A Filter filling must also have a fair None
    twin, which `fits` says, last of all. The planner checks every filling before it
    runs."""
    prove = prove or Prover(cursor, template.id, template.query, schema, template.shared)
    kept: list[dict] = []
    for tries, filling in enumerate(fillings_in_order(template, values), start=1):
        if tries > MOST_TRIES:
            break
        if crowded(filling, kept):
            continue
        found = fair_answer(template, prove(filling))
        if found is None or any(found == question["answer"] for question in kept):
            continue
        if not cuts(template, prove, filling):
            continue
        if fits is not None and not fits(filling):
            continue
        kept.append(
            {
                "filling": {slot: plain(value) for slot, value in filling.items()},
                "text": wording(template.text, template.slots, filling, values),
                "answer": found,
                "raw": filling,
            }
        )
        if len(kept) == FILLINGS:
            return kept
    raise TooNarrow(f"{template.id} gave only {len(kept)} fair fillings of {FILLINGS}")


class Emptiness:
    """Whether a proving query finds nothing for a filling."""

    def __init__(self, prove: Prover):
        self.prove = prove

    def __call__(self, filling: dict[str, object]) -> bool:
        return not self.prove(filling)


def none_filling(
    empty: Callable[[dict[str, object]], bool],
    template: Template,
    twin: Template,
    raw: dict[str, object],
    values: dict,
    taken: set[str] | frozenset[str] = frozenset(),
) -> tuple[dict[str, object], str] | None:
    """The twin's filling with one blank changed so that nothing matches, and the domain
    the new value came from; or None when no value of that blank makes a fair None
    question.

    The new value is the first, in a fixed order, that leaves no answer while every other
    blank could still bring one back: for each other blank, some value of it, with the
    new value held, makes the question non-empty. So the emptiness comes from the
    combination, not from one value no card could have. The values of the twin's own
    domain for that blank are tried first. Only when none of them works are the values
    of a wider domain the None template names (`within`) tried, such as every mana value
    a card can have. A None filling already `taken` by another question is never
    chosen again."""
    ordinary = [value for value, _ in values[twin.slots[template.change]]]
    wider = [value for value, _ in values.get(template.within or "", []) if value not in ordinary]
    others = [slot for slot in twin.slots if slot != template.change]

    def could_match(filling: dict[str, object]) -> bool:
        return all(
            not all(empty({**filling, slot: value}) for value, _ in values[twin.slots[slot]])
            for slot in others
        )

    for pool, domain in ((ordinary, twin.slots[template.change]), (wider, template.within)):
        candidates = sorted(
            (value for value in pool if value != raw[template.change]),
            key=lambda value: order(SEED, template.id, key(raw), str(value)),
        )
        for value in candidates:
            filling = {**raw, template.change: value}
            if key(filling) not in taken and empty(filling) and could_match(filling):
                return filling, domain
    return None


def fill_none(
    cursor: psycopg.Cursor,
    template: Template,
    twin: Template,
    twin_fillings: list[dict],
    values: dict,
    schema: str,
    empty: Emptiness | None = None,
) -> list[dict]:
    """Each of the twin's four questions with one blank changed so that nothing matches,
    as none_filling says, no two the same."""
    kept = []
    taken: set[str] = set()
    empty = empty or Emptiness(Prover(cursor, twin.id, twin.query, schema, twin.shared))
    for twin_question in twin_fillings:
        found = none_filling(empty, template, twin, twin_question["raw"], values, taken)
        if found is None:
            raise TooNarrow(f"{template.id}: no change of {template.change} empties {twin.id}")
        filling, domain = found
        taken.add(key(filling))
        slots = {**twin.slots, template.change: domain}
        kept.append(
            {
                "filling": {slot: plain(value) for slot, value in filling.items()},
                "text": wording(twin.text, slots, filling, values),
                "answer": {"kind": "none"},
                "twin": twin_question["id"],
                "raw": filling,
            }
        )
    return kept


def build(
    connection: psycopg.Connection,
    library: Library,
    schema: str = SCHEMA,
    sides: dict[str, str] | None = None,
    per_type: int | None = None,
) -> dict:
    """Fill every template and record each question with its true answer, in full. The
    record kept in the repo is this one sealed: see seal(). A set that isn't split half
    and half, as version 1's is, names each template's side itself.

    Everything runs in a read-only transaction, or a savepoint, that is rolled back at
    the end, so no query can change the graph."""
    wrong = problems(library, per_type)
    if wrong:
        raise ValueError(f"the templates are not ready: {wrong[0]}")
    sides = split(library) if sides is None else sides
    by_id = library.by_id()
    questions, filled = [], {}
    with connection.transaction(force_rollback=True), connection.cursor() as cursor:
        cursor.execute("SET LOCAL transaction_read_only = on")
        cursor.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(_checked(schema))))
        mixed = not_given(cursor, schema)
        if mixed:
            raise Refused(f"the proving queries would read links that are not given: {mixed[0]}")
        values = domains(cursor)
        drawn = sorted(
            t.id for t in library.templates if t.type != "none" and one_at_a_time(t, values)
        )
        ordered = sorted(
            library.templates, key=lambda t: (TYPES.index(t.type), t.type == "none", t.id)
        )
        nones = {t.twin: t for t in library.templates if t.type == "none"}
        empties = {}
        for template in ordered:
            if template.type == "none":
                twin = by_id[template.twin]
                made = fill_none(
                    cursor, template, twin, filled[twin.id], values, schema, empties[twin.id]
                )
            else:
                prove = Prover(cursor, template.id, template.query, schema, template.shared)
                fits = None
                if template.id in nones:
                    empty = empties[template.id] = Emptiness(prove)
                    fits = twin_maker(nones[template.id], template, empty, values)
                made = fill(cursor, template, values, schema, fits, prove)
            for number, question in enumerate(made, start=1):
                question["id"] = f"{template.id}-{number}"
            filled[template.id] = made
            for question in made:
                entry = {
                    "id": question["id"],
                    "template": template.id,
                    "type": template.type,
                    "split": sides[template.id],
                    "text": question["text"],
                    "filling": question["filling"],
                    "answer": question["answer"],
                }
                if "twin" in question:
                    entry["twin"] = question["twin"]
                questions.append(entry)
    return {
        "snapshot": SNAPSHOT_DATE,
        "seed": SEED,
        "fillings_per_template": FILLINGS,
        "list_max": LIST_MAX,
        "tie_max": TIE_MAX,
        "drawn_one_at_a_time": drawn,
        "templates": summary(library, sides),
        "questions": sorted(
            questions, key=lambda q: (TYPES.index(q["type"]), q["template"], q["id"])
        ),
    }


def twin_maker(
    none: Template, twin: Template, empty: Emptiness, values: dict
) -> Callable[[dict[str, object]], bool]:
    """Whether a Filter filling has a fair None twin that no kept filling's twin has
    taken. Called last, just before a filling is kept, so the twins it takes are those
    fill_none makes again from the kept fillings, in the same order."""
    taken: set[str] = set()

    def fits(filling: dict[str, object]) -> bool:
        found = none_filling(empty, none, twin, filling, values, taken)
        if found is None:
            return False
        taken.add(key(found[0]))
        return True

    return fits


def digest(thing: object) -> str:
    """A SHA-256 over a canonical JSON of the thing: keys sorted, no spaces, UTF-8."""
    text = json.dumps(thing, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


SEALED_KEYS = ("id", "template", "type", "split")


def seal(full: dict) -> tuple[dict, dict]:
    """The record for the repo, and the held-back half in full.

    The record keeps the tuning questions whole. Each held-back question keeps only its
    id, template, type and side, and one SHA-256 covers every held-back question whole,
    in id order: its text, filling, answer and twin. A hash of each question alone could
    be undone by trying every filling of its template; one over the whole half can't.
    The held-back half in full goes to a file Git ignores. The hash proves the half
    unchanged; anyone who runs the build can still read it."""
    held = sorted((q for q in full["questions"] if q["split"] == HELD_BACK), key=lambda q: q["id"])
    overall = digest(held)
    record = {name: value for name, value in full.items() if name != "questions"}
    record["held_back_sha256"] = overall
    record["questions"] = [
        q if q["split"] == TUNING else {name: q[name] for name in SEALED_KEYS}
        for q in full["questions"]
    ]
    sealed = {"snapshot": full["snapshot"], "seed": full["seed"]}
    sealed |= {"held_back_sha256": overall, "questions": held}
    return record, sealed


def summary(library: Library, sides: dict[str, str] | None = None) -> list[dict]:
    """Each template as the record keeps it: its words in full, its family and side of the
    split, a SHA-256 of its query, and for a None template its twin and the blank it
    changes. A None template shows its twin's text and query, since its questions are
    worded the same way and proved by the same query."""
    sides = split(library) if sides is None else sides
    families = family_of(library)
    by_id = library.by_id()
    out = []
    for template in sorted(library.templates, key=lambda t: (TYPES.index(t.type), t.id)):
        proving = by_id[template.twin] if template.type == "none" else template
        entry = {
            "id": template.id,
            "type": template.type,
            "family": families[template.id],
            "split": sides[template.id],
            "text": proving.text,
            "answer": template.answer,
            "words": words_of(library, template),
            "query_sha256": hashlib.sha256(proving.query.encode("utf-8")).hexdigest(),
        }
        if template.thresholds:
            entry["thresholds"] = template.thresholds
        if template.twin:
            entry["twin"] = template.twin
            entry["change"] = template.change
            if template.within:
                entry["within"] = template.within
        out.append(entry)
    return out


def tally(record: dict) -> dict[str, dict[str, int]]:
    """How many questions of each type sit on each side."""
    counts = {kind: {TUNING: 0, HELD_BACK: 0} for kind in TYPES}
    for question in record["questions"]:
        counts[question["type"]][question["split"]] += 1
    return counts


def differences(found: dict, recorded: dict) -> list[str]:
    """Where a fresh build, sealed, differs from the record, question by question. A
    tuning question is compared whole; a held-back one by its id, template and side, and
    the held-back half as a whole by its hash."""
    out = []
    for name in (
        "snapshot",
        "seed",
        "fillings_per_template",
        "list_max",
        "tie_max",
        "drawn_one_at_a_time",
        "held_back_sha256",
    ):
        if found.get(name) != recorded.get(name):
            out.append(f"{name}: {recorded.get(name)!r} recorded, {found.get(name)!r} now")
    if found.get("templates") != recorded.get("templates"):
        out.append("the templates differ from the record")
    mine = {q["id"]: q for q in found.get("questions", [])}
    theirs = {q["id"]: q for q in recorded.get("questions", [])}
    for question_id in sorted(set(mine) | set(theirs)):
        if question_id not in theirs:
            out.append(f"{question_id}: not in the record")
        elif question_id not in mine:
            out.append(f"{question_id}: recorded, but not built now")
        elif mine[question_id] != theirs[question_id]:
            what = sorted(
                k
                for k in set(mine[question_id]) | set(theirs[question_id])
                if mine[question_id].get(k) != theirs[question_id].get(k)
            )
            out.append(f"{question_id}: {differs_in(what)}")
    return out


def differs_in(what: list[str]) -> str:
    """Where one entry of a record differs, in plain words: "differs in its answer", or
    "differs in its answer and parts"."""
    if len(what) < 2:
        return f"differs in its {''.join(what)}"
    return f"differs in its {', '.join(what[:-1])} and {what[-1]}"
