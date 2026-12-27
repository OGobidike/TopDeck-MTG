"""Contender C's filters: the given fields on the card itself, every match returned.

The form holds the given fields stored on the card itself: its colours and colour identity, its
types, supertypes, subtypes and keywords, its mana value, power and toughness, its status in a
format, and whether it has one face. Its name, mana cost and rules text are left to the search,
which reads them as words. Nothing walks from the card to another kind of thing (its printings,
sets, artists or rulings), and nothing sorts. The blueprint expects contender C to fail at exactly
those, so the form leaves them out on purpose: C stands one step below the graph, and the graph
gets no credit for what plain filters already do. The form also asks only for what a card has,
never for what it lacks, so it can't ask for a colourless card.

Every value travels to the database as a parameter, never as text of the query, and every name
is checked against the graph before the query runs. A name the graph doesn't hold is refused
with a plain message, rather than quietly matching nothing, because "no match" is an answer the
questions score.

The filters are read with the meanings the questions are asked under (questions/templates/
0-words.toml): a card is its front face, a split card is both halves, a power or toughness must
be a whole number, and `one_face` keeps only cards whose keywords can't come from another face.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass, fields, replace
from pathlib import Path

import pgparse
import psycopg
from psycopg import sql

from topdeck import golden, graph

FILTERS = Path("questions/filters.toml")
OPERATORS = ("=", "<=", ">=")
STATUSES = ("legal", "restricted", "banned")
LARGEST = 1_000_000_000  # well past any number on a card, and small enough for the database

# Each list field, the link table it reads, the link's column, and the graph table of names.
LINKS = {
    "colours": ("card_colour", "colour", "colours", "code"),
    "colour_identity": ("card_colour_identity", "colour", "colours", "code"),
    "types": ("card_type", "type", "types", "name"),
    "supertypes": ("card_supertype", "supertype", "supertypes", "name"),
    "subtypes": ("card_subtype", "subtype", "subtypes", "name"),
    "keywords": ("card_keyword", "keyword", "keywords", "name"),
}
# Each number field, and where the graph keeps it. A toughness is stored as it is printed, so
# only a whole number is read as one, by the rule the graph uses for power (cards.power_number).
NUMBERS = {
    "mana_value": sql.SQL("cards.mana_value"),
    "power": sql.SQL("cards.power_number"),
    "toughness": sql.SQL(
        "(CASE WHEN cards.toughness ~ '^-?[0-9]+$' THEN cards.toughness::integer END)"
    ),
}

# What the form leaves out, as the graph names it: the tables of the other kinds of thing, and the
# one column of a card that tells of a printing.
OTHER_THINGS = frozenset(
    {
        "printings",
        "sets",
        "artists",
        "rulings",
        "illustrations",
        "printing_artist",
        "printing_illustration",
        "first_printed",
    }
)


class FilterRefused(ValueError):
    """The filters can't be run as given. The message says why in plain words."""


@dataclass(frozen=True)
class Bound:
    """A number to compare with: `op` is "=", "<=" or ">="."""

    op: str
    value: float

    def __post_init__(self) -> None:
        if self.op not in OPERATORS:
            raise FilterRefused(f"a comparison is one of {', '.join(OPERATORS)}, not {self.op!r}")
        if isinstance(self.value, bool) or not isinstance(self.value, int | float):
            raise FilterRefused(f"a comparison needs a number, not {self.value!r}")
        # Written this way round, it refuses "not a number" too, which is neither above nor below.
        if not -LARGEST <= self.value <= LARGEST:
            raise FilterRefused(f"a comparison needs a number between -{LARGEST:,} and {LARGEST:,}")


@dataclass(frozen=True)
class Filters:
    """Every field narrows the match. A list field asks for all of its names at once."""

    colours: tuple[str, ...] = ()  # W, U, B, R, G, or white, blue, black, red, green
    # The same names. The colours the rules of Commander (903.4) give a card, as Scryfall works
    # them out: those of every mana symbol in its cost and its rules text, reminder text (in
    # brackets) aside, and sometimes more. So a red card can have black in it, and a Forest,
    # which has no colour, has green.
    colour_identity: tuple[str, ...] = ()
    types: tuple[str, ...] = ()
    supertypes: tuple[str, ...] = ()
    subtypes: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    mana_value: Bound | None = None
    power: Bound | None = None  # whole-number powers only; a power such as * never matches
    toughness: Bound | None = None  # whole-number toughnesses only, in the same way
    formats: tuple[tuple[str, str], ...] = ()  # (format, status): ("modern", "banned")
    one_face: bool = False  # only cards with one face, and split cards

    def is_empty(self) -> bool:
        return not any(getattr(self, field.name) for field in fields(self))


def _names(connection: psycopg.Connection, schema: str, table: str, column: str) -> dict[str, str]:
    """The graph's names for one kind of thing, keyed by their lower-case form."""
    rows = connection.execute(
        sql.SQL("SELECT {} FROM {}.{}").format(
            sql.Identifier(column), sql.Identifier(schema), sql.Identifier(table)
        )
    ).fetchall()
    return {name.lower(): name for (name,) in rows}


def checked(
    connection: psycopg.Connection, filters: Filters, schema: str = graph.SCHEMA
) -> Filters:
    """The same filters with every name written as the graph writes it, or FilterRefused.
    Names are matched without regard to case, so "haste" is the keyword Haste."""
    if filters.is_empty():
        raise FilterRefused("set at least one filter; with none, every card would match")
    if not isinstance(filters.one_face, bool):
        raise FilterRefused(f"one_face is true or false, not {filters.one_face!r}")
    for field in (*LINKS, "formats"):
        if not isinstance(getattr(filters, field), tuple | list):
            raise FilterRefused(f"{field} is a list, not {getattr(filters, field)!r}")
    for field in NUMBERS:
        if not isinstance(getattr(filters, field), Bound | None):
            raise FilterRefused(f"{field} is a comparison, not {getattr(filters, field)!r}")
    schema = graph._checked(schema)
    fixed = {}
    for field, (_, _, table, column) in LINKS.items():
        known = _names(connection, schema, table, column)
        if table == "colours":
            for code, name in graph.COLOURS.items():
                known[name] = code
        wanted = []
        for name in getattr(filters, field):
            if not isinstance(name, str) or name.lower() not in known:
                raise FilterRefused(f"the graph has no {table[:-1]} named {name!r}")
            wanted.append(known[name.lower()])
        fixed[field] = tuple(wanted)
    formats = _names(connection, schema, "formats", "name")
    wanted_formats = []
    for pair in filters.formats:
        if not isinstance(pair, tuple | list) or len(pair) != 2:
            raise FilterRefused(f"a format filter is a format and a status, not {pair!r}")
        name, status = pair
        if not isinstance(name, str) or name.lower() not in formats:
            raise FilterRefused(f"the graph has no format named {name!r}")
        if not isinstance(status, str) or status.lower() not in STATUSES:
            raise FilterRefused(f"a status is one of {', '.join(STATUSES)}, not {status!r}")
        wanted_formats.append((formats[name.lower()], status.lower()))
    return replace(filters, **fixed, formats=tuple(wanted_formats))


def query(filters: Filters, schema: str = graph.SCHEMA) -> tuple[sql.Composed, list]:
    """The query for already-checked filters, and its parameters. Its text holds only fixed
    pieces and identifiers; every value is a parameter."""
    schema_id = sql.Identifier(graph._checked(schema))
    conditions: list[sql.Composable] = []
    values: list = []
    for field, (table, column, _, _) in LINKS.items():
        for name in getattr(filters, field):
            conditions.append(
                sql.SQL(
                    "EXISTS (SELECT 1 FROM {schema}.{table} AS link "
                    "WHERE link.card_id = cards.card_id AND link.{column} = %s)"
                ).format(
                    schema=schema_id, table=sql.Identifier(table), column=sql.Identifier(column)
                )
            )
            values.append(name)
    for field, number in NUMBERS.items():
        bound = getattr(filters, field)
        if bound is not None:
            # The operator comes from the fixed list above, never from the caller's text.
            op = sql.SQL(OPERATORS[OPERATORS.index(bound.op)])
            conditions.append(sql.SQL("{} {} %s").format(number, op))
            values.append(bound.value)
    for name, status in filters.formats:
        conditions.append(
            sql.SQL(
                "EXISTS (SELECT 1 FROM {}.card_legality AS legality "
                "WHERE legality.card_id = cards.card_id "
                "AND legality.format = %s AND legality.status = %s)"
            ).format(schema_id)
        )
        values += [name, status]
    if filters.one_face:
        conditions.append(
            sql.SQL(
                "(cards.layout = 'split' OR NOT EXISTS "
                "(SELECT 1 FROM {}.faces AS faces WHERE faces.card_id = cards.card_id))"
            ).format(schema_id)
        )
    statement = sql.SQL(
        "SELECT cards.card_id::text, cards.name FROM {}.cards AS cards WHERE {} "
        "ORDER BY cards.name, cards.card_id"
    ).format(schema_id, sql.SQL(" AND ").join(conditions))
    return statement, values


def match(
    connection: psycopg.Connection, filters: Filters, schema: str = graph.SCHEMA
) -> list[tuple[str, str]]:
    """Every card that matches, as (card id, name), in name order."""
    statement, values = query(checked(connection, filters, schema), schema)
    return [tuple(row) for row in connection.execute(statement, values).fetchall()]


BLANK = re.compile(r"%\(\w+\)s")  # a blank of a template's query, as the driver fills it


def left_out(library: golden.Library) -> set[str]:
    """The templates that ask about a printing, a set, an artist or a ruling, which the form
    leaves out. PostgreSQL's own parser reads it off the query that finds each true answer, so
    nobody sorts them by hand. A None template asks what its twin asks."""
    by_id = library.by_id()
    found = set()
    for template in library.templates:
        asks = by_id[template.twin] if template.twin else template
        if OTHER_THINGS & set(_named(pgparse.parse(BLANK.sub("$1", asks.query)))):
            found.add(template.id)
    return found


def _named(part: object) -> Iterator[str]:
    """Every name in a parsed query, and none of the words in its strings."""
    if isinstance(part, list):
        for one in part:
            yield from _named(one)
    elif isinstance(part, dict):
        for kind, inner in part.items():
            if kind == "RangeVar":
                yield inner["relname"]
            elif kind == "String":  # any other name; the text of a constant is no such part
                yield inner["sval"]
            yield from _named(inner)


# The filters written by hand for the tuning templates, to measure the filters' ceiling.


@dataclass(frozen=True)
class Written:
    """One template's filters, with {slots} still to fill, or the reason it has none."""

    template: str
    fields: dict
    reason: str | None = None


def read_written(path: Path = FILTERS) -> dict[str, Written]:
    """questions/filters.toml, by template id."""
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    entries: dict[str, Written] = {}
    for kind in ("filter", "cannot"):
        for entry in data.get(kind, []):
            entry = dict(entry)
            template = entry.pop("template")
            if template in entries:
                raise ValueError(f"{path} names {template} twice")
            reason = entry.pop("reason", None)
            if kind == "cannot" and (not reason or entry):
                raise ValueError(f"{path}: {template} needs a reason and nothing else")
            if kind == "filter" and reason:
                raise ValueError(f"{path}: {template} has filters, so it takes no reason")
            entries[template] = Written(template, entry, reason)
    return entries


def _fill(value, filling: dict):
    """A written value with its slot filled, and every slot in the lists inside it."""
    if isinstance(value, list):
        return tuple(_fill(item, filling) for item in value)
    if isinstance(value, str) and value.startswith("{") and value.endswith("}"):
        slot = value[1:-1]
        if slot not in filling:
            raise ValueError(f"no filling for the slot {slot!r}")
        return filling[slot]
    return value


def filled(written: Written, filling: dict) -> Filters:
    """A template's written filters with this question's filling put in its slots."""
    if written.reason is not None:
        raise ValueError(f"{written.template} has no filters: {written.reason}")
    known = {field.name for field in fields(Filters)}
    unknown = set(written.fields) - known
    if unknown:
        raise ValueError(f"{written.template} names fields the form lacks: {sorted(unknown)}")
    made = {name: _fill(value, filling) for name, value in written.fields.items()}
    for name in NUMBERS:
        # Anything else stays as it was written, for `checked` to refuse.
        if isinstance(made.get(name), tuple) and len(made[name]) == 2:
            made[name] = Bound(*made[name])
    return Filters(**made)
