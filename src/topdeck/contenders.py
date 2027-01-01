"""The contenders: who answers, and what each one is handed.

- A, closed book: the model and the question, and nothing else.
- B, search: the five cards the search finds closest, with their text and the official rulings
  that were found with them.
- C, search with filters: B's five cards, and every card that matches filters the model sets for
  the question. It may set them again once, when they can't be used as written.
- D, graph: the rows of a query the model writes over the graph, run inside the fence of
  fence.py. It may write it again once, when it was refused or failed.

All of them answer in one form, which code reads. The form asks for names and not for ids, since
the model alone has never seen an id, and the terms are the same for all; the graph then turns
each name into the one card that bears it. A name no card bears was invented, and is counted.

What a contender is told is in questions/prompts.toml, and in prompts-v2.toml for version 2. One
fingerprint covers the settings of the search that finds its cards, and every request it would send
about a made-up question, whole, with the model and its settings, its words, its forms and its
layouts.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import tomllib
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import psycopg
from psycopg import sql

from topdeck import claude, embed, fence, filters, graph, search
from topdeck.snapshot import SNAPSHOT_DATE

PROMPTS = Path("questions/prompts.toml")
# Version 1's tables are scored under the words it was asked in, so those stand as they are, and
# version 2 has a file of its own.
VERSIONS = {1: PROMPTS, 2: Path("questions/prompts-v2.toml")}
WORDS = Path("questions/templates/0-words.toml")
LETTERS = ("A", "B", "C", "D")
MATCHES_NAMED = 1_000  # past this many matches the rest are counted and not named
METHOD = "hybrid"
VALUES_KEPT = 100  # a column with more values than this is kept as their number
SHORT = 100  # and so is one with a value longer than this

ANSWER_FORM = {
    "type": "object",
    "properties": {
        "answer": {
            "type": "string",
            "enum": ["list", "number", "text", "none", "out_of_scope"],
        },
        "items": {"type": "array", "items": {"type": "string"}},
        "number": {"type": "integer"},
        "text": {"type": "string"},
        "sources": {"type": "array", "items": {"type": "string"}},
        "sure": {"type": "string", "enum": ["sure", "unsure"]},
    },
    "required": ["answer", "items", "number", "text", "sources", "sure"],
    "additionalProperties": False,
}


def _comparison() -> dict:
    return {
        "type": "object",
        "properties": {
            "op": {"type": "string", "enum": ["any", *filters.OPERATORS]},
            "value": {"type": "integer"},
        },
        "required": ["op", "value"],
        "additionalProperties": False,
    }


NAMES = {"type": "array", "items": {"type": "string"}}
COLOURS = {"type": "array", "items": {"type": "string", "enum": list(graph.COLOURS.values())}}
FILTER_FORM = {
    "type": "object",
    "properties": {
        "use": {"type": "boolean"},
        "colours": COLOURS,
        "colour_identity": COLOURS,
        "types": NAMES,
        "supertypes": NAMES,
        "subtypes": NAMES,
        "keywords": NAMES,
        **{name: _comparison() for name in filters.NUMBERS},
        "formats": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "format": {"type": "string"},
                    "status": {"type": "string", "enum": list(filters.STATUSES)},
                },
                "required": ["format", "status"],
                "additionalProperties": False,
            },
        },
        "one_face": {"type": "boolean"},
    },
    "required": [
        "use",
        *filters.LINKS,
        *filters.NUMBERS,
        "formats",
        "one_face",
    ],
    "additionalProperties": False,
}
QUERY_FORM = {
    "type": "object",
    "properties": {"use": {"type": "boolean"}, "query": {"type": "string"}},
    "required": ["use", "query"],
    "additionalProperties": False,
}


# What the contenders are told.


@dataclass(frozen=True)
class Prompts:
    role: str
    answering: str
    given: str
    contenders: dict[str, str]
    filters: str
    filters_again: str
    query: str
    query_again: str
    tables: str
    meanings: str
    revisions: tuple[dict, ...]
    query_too_long: str | None = None  # version 1 has none, and D read the fence's own words
    path: Path = PROMPTS

    def answer(self, letter: str) -> str:
        """The instructions a contender answers under."""
        parts = [self.role, self.contenders[letter]]
        if letter != "A":
            parts.append(self.given)
        return "\n\n".join([*parts, self.answering.strip(), self.meanings])

    def set_filters(self) -> str:
        """The instructions contender C sets its filters under."""
        return "\n\n".join([self.role, self.filters.strip(), self.meanings])

    def write_query(self) -> str:
        """The instructions contender D writes its query under."""
        said = self.query.strip().format(
            rows=f"{fence.ROWS:,}", letters=f"{fence.LETTERS:,}", seconds=fence.SECONDS
        )
        return "\n\n".join([self.role, said, self.tables.strip(), self.meanings])

    def refusal(self, error: fence.Refused) -> str:
        """Why a query of D's can't be used, as D is told. Of a result with too much text it hears
        which columns held the most, and how many rows that took."""
        if self.query_too_long is None or not isinstance(error, fence.TooLong):
            return str(error)
        most = sorted(error.columns, key=lambda column: column[1], reverse=True)[:2]
        return self.query_too_long.format(
            letters=f"{fence.LETTERS:,}",
            rows=f"{error.rows:,} row{'s' if error.rows != 1 else ''}",
            columns=" and ".join(f"{held:,} in {name}" for name, held in most if held),
        )


def meanings(
    words: Path = WORDS,
    instead: dict | None = None,
    also: dict | None = None,
    path: Path = PROMPTS,
) -> str:
    """The meanings the questions share, as every contender reads them: the same sentences the
    proving queries are held to, with a blank such as {colour} written as the word itself. Some
    have others `instead`, since a contender reads them beside every question, and `also` adds
    what single templates say of their own words."""
    data = tomllib.loads(words.read_text(encoding="utf-8"))["meanings"]
    instead, also = instead or {}, also or {}
    if unknown := instead.keys() - data.keys() or also.keys() & data.keys():
        raise ValueError(f"{path} has a meaning in the wrong place: {sorted(unknown)}")
    lines = []
    for text in [*(data | instead).values(), *also.values()]:
        text = text.replace("{snapshot}", SNAPSHOT_DATE)
        lines.append("- " + re.sub(r"\{([a-z_]+)\}", lambda m: m[1].replace("_", " "), text))
    return "What the words of the questions mean:\n" + "\n".join(lines)


def read_prompts(path: Path = PROMPTS, words: Path = WORDS) -> Prompts:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return Prompts(
        role=data["role"],
        answering=data["answering"],
        given=data["given"],
        contenders=data["contenders"],
        filters=data["filters"]["text"],
        filters_again=data["filters"]["again"],
        query=data["query"]["text"],
        query_again=data["query"]["again"],
        tables=data["query"]["tables"],
        meanings=meanings(words, **data["meanings"], path=path),
        revisions=tuple(data["revision"]),
        query_too_long=data["query"].get("too_long"),
        path=path,
    )


# A made-up question, and made-up cards to go with it: what a contender would send about these
# shows its words, forms, settings and layouts, whichever file or constant they come from. It can't
# show which of the real cards and rulings are handed over, in which order and with which numbers,
# which of a card's stored values fill a line, how the search joins the faces of one card, nor the
# reasons filters.py and fence.py refuse with, but for the one that version 2 words for itself.
MADE_UP = "Which made-up cards fit?"
TOO_LONG = "a query with too much text in its result"


class _MadeUp:
    """Stands in for the graph and the search while a contender's requests are written out."""

    def closest(self, question: str) -> list[Passage]:
        line = search.type_line(["Legendary"], ["Creature"], ["Elf"])
        card = search.card_text("A card", "{1}", line, "It does nothing.", "1", "1")
        ruling = search.ruling_text("A card", "It still does nothing.")
        return [Passage("S1", "card", "0", card), Passage("S2", "ruling", "0", ruling)]

    def matches(self, wanted: filters.Filters) -> tuple[int, list[str]]:
        if wanted.keywords:
            raise filters.FilterRefused("a made-up reason")
        matched, elf = int(wanted.mana_value.value), (["Legendary"], ["Creature"], ["Elf"])
        lines = [
            _match_line("A card", Decimal(1), "1", "1", ["U", "W"], *elf),
            _match_line("Another card", Decimal(0), None, None, [], [], ["Artifact"], []),
        ]
        return matched, lines[:matched]

    def before_a_question(self) -> None:
        pass

    def rows(self, query: str) -> fence.Result:
        if not query:
            raise fence.Refused("a made-up reason")
        if query == TOO_LONG:
            held = [("name", 1_000), ("rules_text", 60_000), ("ruling", 40_000)]
            raise fence.TooLong(2_000, held)
        return fence.Result(["name", "power"], [["A card", None], ["B", "1"]][: int(query)])


def _set(**fields) -> str:
    """A filled filter form, as the model would send it."""
    empty = {name: [] for name in (*filters.LINKS, "formats")}
    empty |= {name: {"op": "any", "value": 0} for name in filters.NUMBERS}
    return json.dumps({"use": True, **empty, "one_face": False, **fields})


def _query(query: str = "", use: bool = True) -> str:
    return json.dumps({"use": use, "query": query})


# What a stand-in for the model sends back, one reply a call, to walk C down each of its paths:
# no filters, filters of each shape (names, a number, a format and one_face) with more matches than
# are named, no match, filters refused twice, and no whole form followed by filters that work.
# D's paths: no query, some rows, no row, a query refused twice, and no whole form followed by one.
# Where its instructions word the refusal of too much text themselves, one more path shows that.
_ONE = {"mana_value": {"op": "=", "value": 1}}
_REFUSED = {"keywords": ["No such keyword"]}
_PATHS = {
    "A": [["{}"]],
    "B": [["{}"]],
    "C": [
        [_set(use=False), "{}"],
        [
            _set(
                colours=[graph.COLOURS["W"], graph.COLOURS["U"]],
                mana_value={"op": "<=", "value": 2000},
                formats=[{"format": "modern", "status": "legal"}],
                one_face=True,
            ),
            "{}",
        ],
        [_set(mana_value={"op": "=", "value": 0}), "{}"],
        [_set(**_REFUSED), _set(**_REFUSED), "{}"],
        ["cut short", _set(**_ONE), "{}"],
    ],
    "D": [
        [_query(use=False), "{}"],
        [_query("2"), "{}"],
        [_query("0"), "{}"],
        [_query(""), _query(""), "{}"],
        ["cut short", _query("1"), "{}"],
    ],
}


def written_out(letter: str, prompts: Prompts) -> list[dict]:
    """Every request a contender would send about the made-up question, down each of its paths."""
    sent: list[dict] = []
    paths = _PATHS[letter]
    if letter == "D" and prompts.query_too_long is not None:
        paths = [*paths, [_query(TOO_LONG), _query("1"), "{}"]]
    for path in paths:
        replies = iter(path)

        def ask(request: dict, replies=replies) -> claude.Reply:
            sent.append(request)
            return claude.Reply(next(replies), "end_turn", 0, 0)

        CONTENDERS[letter](MADE_UP, prompts, ask, _MadeUp())
    return sent


def shape(letter: str, prompts: Prompts) -> dict:
    """What the fingerprint covers: a contender's requests, and its search's or fence's settings."""
    made: dict = {"requests": written_out(letter, prompts)}
    if letter in ("B", "C"):
        made["search"] = {
            "model": embed.MODEL,
            "question_prefix": embed.QUESTION_PREFIX,
            "method": METHOD,
            "top": search.TOP,
            "pool": search.POOL,
            "rrf_k": search.RRF_K,
        }
        made["no_passages"] = _passages([])
    if letter == "C":
        made["matches_named"] = MATCHES_NAMED
    if letter == "D":
        made["fence"] = fence.shape()
    return made


def fingerprint(letter: str, prompts: Prompts) -> str:
    text = json.dumps(shape(letter, prompts), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


class NotLogged(Exception):
    """Something that shapes the replies changed, and the change isn't in the log."""


def revision(letter: str, prompts: Prompts) -> int:
    """The number of the revision that last changed this contender, once its fingerprint in the
    log is seen to be today's. A revision that changes only the others leaves its replies be."""
    today, last = fingerprint(letter, prompts), prompts.revisions[-1]
    if last["fingerprints"].get(letter) != today:
        raise NotLogged(
            f"What contender {letter} is told, or how it is asked, has changed since revision "
            f"{last['number']} was logged. Add a revision to {prompts.path}, with its reason and "
            f"this fingerprint: {today}"
        )
    return standing(letter, prompts)


def standing(letter: str, prompts: Prompts) -> int:
    """The number of the wording that the log ends on. A log that went back to an earlier wording
    ends on that one's number, so what was answered under it isn't asked again."""
    last = prompts.revisions[-1]["fingerprints"].get(letter)
    return next(number for number, words in revisions(letter, prompts).items() if words == last)


def revisions(letter: str, prompts: Prompts) -> dict[int, str]:
    """Every revision that gave this contender new words, with its fingerprint. Its replies under
    each lie in a file of that number."""
    found = {}
    for entry in prompts.revisions:
        words = entry["fingerprints"].get(letter)
        if words is not None and words not in found.values():
            found[entry["number"]] = words
    return found


# What they are handed.

PASSAGE = "[{label}] {what}\n{text}"
WHAT = {"card": "a card, as it reads today", "ruling": "an official ruling on a card"}
MATCHES = "M"  # the label of the list of matches
ROWS = "Q"  # the label of the rows a query brought back
MATCH = "{name}; {colours}; {line}; mana value {mana_value}; {stats}"
COLOURLESS = "colourless"
NO_PASSAGES = "The search found no card."
MESSAGES = {
    "A": "{question}",
    "B": "The five closest cards:\n\n{passages}\n\nThe question: {question}",
    "C": (
        "The five closest cards:\n\n{passages}\n\nThe filters: {filters}\n\n{matches}\n\n"
        "The question: {question}"
    ),
    "D": "The query: {query}\n\n{rows}\n\nThe question: {question}",
}


@dataclass(frozen=True)
class Passage:
    """A passage as it is handed over: its label, and what the scoring needs to know of it."""

    label: str
    kind: str
    card_id: str
    text: str

    def written(self) -> str:
        return PASSAGE.format(label=self.label, what=WHAT[self.kind], text=self.text)

    def record(self) -> dict:
        """What is kept of it: whose it is, and for a ruling the fingerprint of its words, which
        is how the keys of the ruling questions name it. The words themselves are not kept."""
        kept = {"label": self.label, "kind": self.kind, "card": self.card_id}
        if self.kind == "ruling":
            words = self.text.split("\n", 1)[1]  # a ruling's passage starts with its card's name
            kept["sha256"] = words_hash(words)
        return kept


def words_hash(words: str) -> str:
    """The SHA-256 of a text, as results/chosen.json names the rulings and the rules texts."""
    return hashlib.sha256(words.encode()).hexdigest()


class Cards:
    """The graph and the search, as the contenders use them. One question at a time may read
    them, because the questions are asked several at once over one connection."""

    def __init__(
        self,
        connection: psycopg.Connection,
        embedder: embed.Embedder,
        graph_schema: str = graph.SCHEMA,
        schema: str = search.SCHEMA,
        stands: fence.Fence | None = None,
    ) -> None:
        self._connection, self._embedder, self._fence = connection, embedder, stands
        self._graph, self._search = graph._checked(graph_schema), graph._checked(schema)
        self._lock = threading.Lock()
        self._ids: dict[str, str] | None = None
        self._closest: dict[str, list[Passage]] = {}

    def closest(self, question: str) -> list[Passage]:
        """The search's five cards. Each comes with its own text, whichever of its passages was
        found, and then with its rulings that were found, best first. A question is searched for
        once, and every contender that searches is handed the same."""
        with self._lock:
            if question in self._closest:
                return self._closest[question]
            found = search.find(
                self._connection, self._embedder, question, METHOD, schema=self._search
            )
            cards = [card.card_id for card in found]
            texts = self._connection.execute(
                sql.SQL(
                    "SELECT passage_id, card_id::text, kind, text FROM {}.passages "
                    "WHERE card_id = ANY(%s::uuid[]) ORDER BY passage_id"
                ).format(sql.Identifier(self._search)),
                (cards,),
            ).fetchall()
            rulings = {row[0]: row for row in texts if row[2] == "ruling"}
            chosen = []
            for card in found:
                chosen += [row for row in texts if row[1] == card.card_id and row[2] == "card"]
                chosen += [rulings[passage] for passage in card.passages if passage in rulings]
            self._closest[question] = [
                Passage(f"S{number}", kind, card_id, text)
                for number, (_, card_id, kind, text) in enumerate(chosen, start=1)
            ]
            return self._closest[question]

    def matches(self, wanted: filters.Filters) -> tuple[int, list[str]]:
        """How many cards match, and a line for each of them, up to the most that are named."""
        with self._lock:
            ids = [card_id for card_id, _ in filters.match(self._connection, wanted, self._graph)]
            rows = self._connection.execute(
                MATCH_FIELDS.format(schema=sql.Identifier(self._graph)), (ids[:MATCHES_NAMED],)
            ).fetchall()
        return len(ids), [_match_line(*row) for row in rows]

    def before_a_question(self) -> None:
        """fence.StillAtWork if the database can't take the queries of another question."""
        self._standing().before_a_question()

    def rows(self, query: str) -> fence.Result:
        """The rows a query of the model's brings back, or fence.Refused. Each query has a
        connection of its own, as the fence's login, so none waits for another."""
        return self._standing().run(query)

    def _standing(self) -> fence.Fence:
        if self._fence is None:
            raise RuntimeError("no fence stands, so no query of the model's may run")
        return self._fence

    def _named(self) -> dict[str, str]:
        """Every name a card goes by, as it is compared, with its id: its full name and, for a
        card with two, each of them. No two cards share a full name. One of two names is left to
        the card that has it as its full name, or else as its front face's, and a second name that
        several cards have leads to none of them."""
        if self._ids is None:
            rows = self._connection.execute(
                sql.SQL("SELECT name, card_id::text FROM {}.cards ORDER BY name").format(
                    sql.Identifier(self._graph)
                )
            ).fetchall()
            self._ids = {plain(name): card_id for name, card_id in rows}
            both = [(*name.split(" // ", 1), card_id) for name, card_id in rows if " // " in name]
            for front, _, card_id in both:
                self._ids.setdefault(plain(front), card_id)
            seconds: dict[str, set[str]] = {}
            for _, second, card_id in both:
                seconds.setdefault(plain(second), set()).add(card_id)
            for second, bearers in seconds.items():
                if len(bearers) == 1:
                    self._ids.setdefault(second, *bearers)
        return self._ids

    def ids(self, names: list[str]) -> list[str | None]:
        """The card each name belongs to, or None where no card bears it."""
        with self._lock:
            known = self._named()
        return [known.get(plain(name)) for name in names]

    def reads(self, text: str) -> list[str]:
        """The cards whose rules text is this, letter for letter. Only the spaces and the line
        breaks between the words may differ."""
        words = " ".join(text.split())
        if not words:
            return []
        with self._lock:
            rows = self._connection.execute(
                sql.SQL(
                    "SELECT card_id::text FROM {}.cards "
                    "WHERE btrim(regexp_replace(rules_text, '\\s+', ' ', 'g')) = %s "
                    "ORDER BY card_id"
                ).format(sql.Identifier(self._graph)),
                (words,),
            ).fetchall()
        return [card_id for (card_id,) in rows]

    def held_in(self, text: str, card_ids: list[str]) -> list[str]:
        """Which of these cards have their whole rules text in this one, letter for letter."""
        with self._lock:
            rows = self._connection.execute(
                sql.SQL(
                    "SELECT card_id::text, rules_text FROM {}.cards WHERE card_id = ANY(%s)"
                ).format(sql.Identifier(self._graph)),
                (card_ids,),
            ).fetchall()
        said = " ".join(text.split())
        return sorted(
            card_id for card_id, words in rows if words and " ".join(words.split()) in said
        )

    def traced(self, result: fence.Result | None) -> dict | None:
        """What is kept of the rows a query brought back, so that the query itself can be scored:
        how many there were, and for each column its values and the cards they lead to, by name
        or by id. A long value, such as a ruling, is not kept. In its place stands the SHA-256 of
        its words, which is how the keys of the ruling questions name a text. However many cards the
        rows name, each is kept once, in the rows' order, or None when no column names cards."""
        if result is None:
            return None
        with self._lock:
            known = self._named()
        ids = set(known.values())
        columns, naming = [], []
        for place, name in enumerate(result.columns):
            values = list(
                dict.fromkeys(row[place] for row in result.rows if row[place] is not None)
            )
            column: dict = {"name": name, "different": len(values)}
            if values and all(value in ids or plain(value) in known for value in values):
                naming.append(place)
            if len(values) <= VALUES_KEPT and all(len(value) <= SHORT for value in values):
                column["values"] = values
                cards = [value if value in ids else known.get(plain(value)) for value in values]
                if values and all(cards):
                    column["cards"] = sorted(set(cards))
            elif any(len(value) > SHORT for value in values):
                column["sha256"] = [words_hash(value) for value in values]
            columns.append(column)
        one = result.rows[0] if len(result.rows) == 1 else []
        named = [row[place] for row in result.rows for place in naming if row[place] is not None]
        in_order = [value if value in ids else known[plain(value)] for value in named]
        return {
            "rows": len(result.rows),
            "cards": list(dict.fromkeys(in_order)) if naming or not result.rows else None,
            "columns": columns,
            "reads": sorted({card for value in one if value for card in self.reads(value)}),
        }


# Letters that Unicode does not take apart into a plain one and an accent, and the marks that are
# typed in more than one way.
TYPED = str.maketrans(
    {"æ": "ae", "œ": "oe", "ø": "o", "ł": "l", "đ": "d", "ð": "d", "þ": "th", "ı": "i"}
    | {"\ua789": ":", "\u2044": "/", "\u00d7": "x"}
    | dict.fromkeys("\u2018\u2019\u02bc\u0060\u00b4", "'")
    | dict.fromkeys("\u201c\u201d", '"')
    | dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2212", "-")
)
# The marks a name is the same without. Between two digits all but the comma are part of the number.
STOPS = re.compile(r',|(?<![0-9])[.!?"]|[.!?"](?![0-9])')


def plain(name: str) -> str:
    """A name as it is compared: without regard to case, to accents, to the spaces around it, to
    a comma, a quotation mark or a mark that ends a sentence put in or left out, to how an
    apostrophe or a dash is typed, or to how the line between two names is drawn."""
    apart = unicodedata.normalize("NFKD", name.casefold().translate(TYPED))
    letters = "".join(letter for letter in apart if not unicodedata.combining(letter))
    letters = STOPS.sub("", letters)
    return " ".join(re.sub(r"\s*/+\s*", " // ", letters).split())


MATCH_FIELDS = sql.SQL("""
SELECT cards.name, cards.mana_value, cards.power, cards.toughness,
       ARRAY(SELECT colour FROM {schema}.card_colour AS link WHERE link.card_id = cards.card_id),
       ARRAY(SELECT supertype FROM {schema}.card_supertype AS link
             WHERE link.card_id = cards.card_id),
       ARRAY(SELECT type FROM {schema}.card_type AS link WHERE link.card_id = cards.card_id),
       ARRAY(SELECT subtype FROM {schema}.card_subtype AS link WHERE link.card_id = cards.card_id)
FROM {schema}.cards AS cards WHERE cards.card_id = ANY(%s::uuid[])
ORDER BY cards.name, cards.card_id
""")


def _match_line(name, mana_value, power, toughness, colours, supertypes, types, subtypes) -> str:
    """One matching card: the fields the filters read, less its keywords and its formats."""
    line = MATCH.format(
        name=name,
        colours=" and ".join(graph.COLOURS[code] for code in graph.COLOURS if code in colours)
        or COLOURLESS,
        line=search.type_line(supertypes, types, subtypes),
        mana_value=f"{mana_value.normalize():f}",
        stats=f"{power}/{toughness}" if power is not None else "",
    )
    return line.removesuffix("; ")


# How each contender answers.


@dataclass(frozen=True)
class Answered:
    """What one contender made of one question."""

    form: dict | None  # the filled form, or None when no whole form came back
    stop_reason: str
    handed: list[Passage]
    filters: dict | None = None  # what C set, how many matched, and why any were refused
    query: dict | None = None  # what D wrote, and why any of it was refused
    result: fence.Result | None = None  # the rows D was handed


Ask = Callable[[dict], claude.Reply]


def _answer(letter: str, prompts: Prompts, ask: Ask, **fields) -> tuple[dict | None, str]:
    """The filled form, and why the reply stopped."""
    content = MESSAGES[letter].format_map(fields)
    reply = ask(claude.request(prompts.answer(letter), content, ANSWER_FORM))
    return reply.filled(ANSWER_FORM), reply.stop_reason


def _passages(handed: list[Passage]) -> str:
    return "\n\n".join(passage.written() for passage in handed) or NO_PASSAGES


def closed_book(question: str, prompts: Prompts, ask: Ask, cards: Cards) -> Answered:
    return Answered(*_answer("A", prompts, ask, question=question), [])


def with_search(question: str, prompts: Prompts, ask: Ask, cards: Cards) -> Answered:
    handed = cards.closest(question)
    said = _answer("B", prompts, ask, question=question, passages=_passages(handed))
    return Answered(*said, handed)


def read_filters(form: dict) -> filters.Filters | None:
    """The filled filter form as filters, or None when it says none would help."""
    if not form["use"]:
        return None
    bounds = {
        name: filters.Bound(form[name]["op"], form[name]["value"])
        for name in filters.NUMBERS
        if form[name]["op"] != "any"
    }
    return filters.Filters(
        **{name: tuple(form[name]) for name in filters.LINKS},
        **bounds,
        formats=tuple((entry["format"], entry["status"]) for entry in form["formats"]),
        one_face=form["one_face"],
    )


def _set_filters(question: str, prompts: Prompts, ask: Ask, cards: Cards) -> dict:
    """The filters the model sets, and what they matched. Filters that can't be used are sent
    back once with the reason. If the second try fails too, there are no matches to hand over."""
    system, content, refused = prompts.set_filters(), f"The question: {question}", []
    for _ in range(2):
        form = ask(claude.request(system, content, FILTER_FORM)).filled(FILTER_FORM)
        if form is None:
            refused.append("the form did not come back whole")
        else:
            try:
                wanted = read_filters(form)
                if wanted is None:
                    return {"set": None, "refused": refused, "matched": None, "lines": []}
                matched, lines = cards.matches(wanted)
                return {"set": form, "refused": refused, "matched": matched, "lines": lines}
            except filters.FilterRefused as error:
                refused.append(str(error))
        said = [f"You set: {json.dumps(form, ensure_ascii=False)}"] if form else []
        again = prompts.filters_again.format(why=refused[-1])
        content = "\n\n".join([f"The question: {question}", *said, again])
    return {"set": None, "refused": refused, "matched": None, "lines": []}


def say_filters(form: dict | None) -> str:
    """The filters as contender C reads them back, without the fields left empty."""
    if form is None:
        return "none were set"
    said = []
    for name, value in form.items():
        if name in filters.NUMBERS:
            if value["op"] != "any":
                said.append(f"{name} {value['op']} {value['value']}")
        elif name == "formats":
            said += [f"{entry['status']} in {entry['format']}" for entry in value]
        elif name in filters.LINKS and value:
            said.append(f"{name}: {', '.join(value)}")
        elif name == "one_face" and value:
            said.append(name)
    return "; ".join(said)


def _say_matches(found: dict) -> str:
    if found["set"] is None:
        why = "You asked for no filters" if not found["refused"] else "No filters could be used"
        return f"{why}, so no matches were looked up. That says nothing about what cards there are."
    matched, lines = found["matched"], found["lines"]
    if not matched:
        return f"[{MATCHES}] Cards that match them: 0."
    first = f" The first {len(lines):,} by name:" if len(lines) < matched else ""
    return f"[{MATCHES}] Cards that match them: {matched:,}.{first}\n" + "\n".join(lines)


def with_filters(question: str, prompts: Prompts, ask: Ask, cards: Cards) -> Answered:
    found = _set_filters(question, prompts, ask, cards)
    handed = cards.closest(question)
    said = _answer(
        "C",
        prompts,
        ask,
        question=question,
        passages=_passages(handed),
        filters=say_filters(found["set"]),
        matches=_say_matches(found),
    )
    kept = {
        "set": found["set"],
        "refused": found["refused"],
        "matched": found["matched"],
        "named": len(found["lines"]),
    }
    return Answered(*said, handed, kept)


def _write_query(question: str, prompts: Prompts, ask: Ask, cards: Cards) -> dict:
    """The query the model writes, and its rows. One that is refused or fails is sent back once
    with the reason. If the second try fails too, there are no rows to hand over."""
    cards.before_a_question()
    system, content = prompts.write_query(), f"The question: {question}"
    written: list[str] = []
    refused: list[str] = []
    for _ in range(2):
        form = ask(claude.request(system, content, QUERY_FORM)).filled(QUERY_FORM)
        if form is None:
            refused.append("the form did not come back whole")
        elif not form["use"]:
            break
        else:
            written.append(form["query"])
            try:
                rows = cards.rows(form["query"])
                return {"written": written, "refused": refused, "rows": rows}
            except fence.Refused as error:
                refused.append(prompts.refusal(error))
        said = [f"You wrote: {form['query']}"] if form else []
        again = prompts.query_again.format(why=refused[-1])
        content = "\n\n".join([f"The question: {question}", *said, again])
    return {"written": written, "refused": refused, "rows": None}


def _say_rows(found: dict) -> str:
    result = found["rows"]
    if result is None:
        why = "You wrote no query" if not found["refused"] else "No query could be run"
        return f"{why}, so no rows came back. That says nothing about what cards there are."
    said = f"[{ROWS}] Rows that came back: {len(result.rows):,}."
    if not result.rows:
        return said
    rows = [
        "- " + " | ".join("NULL" if value is None else value for value in row)
        for row in result.rows
    ]
    return "\n".join([said, " | ".join(result.columns), *rows])


def with_query(question: str, prompts: Prompts, ask: Ask, cards: Cards) -> Answered:
    found = _write_query(question, prompts, ask, cards)
    result = found["rows"]
    said = _answer(
        "D",
        prompts,
        ask,
        question=question,
        query=found["written"][-1] if result is not None else "none was run",
        rows=_say_rows(found),
    )
    kept = {"written": found["written"], "refused": found["refused"]}
    return Answered(*said, [], query=kept, result=result)


CONTENDERS = {"A": closed_book, "B": with_search, "C": with_filters, "D": with_query}


def names_in(form: dict) -> list[str]:
    """What a form names, whichever field holds it."""
    return [form["text"]] if form["answer"] == "text" else form["items"]


def answer_line(
    question: str,
    repeat: int,
    answered: Answered,
    cards: Cards,
    texts_of: tuple[str, ...] = (),
) -> dict:
    """What is kept of an answer: the form as it came back, the card each of its names leads to,
    the cards whose rules text it quoted, and what the contender was handed. Everything the
    scoring needs from the graph is looked up here, so the scoring itself needs no database. One
    question asks for the texts of two cards, and those are looked for inside the answer."""
    form = answered.form
    line = {
        "line": "answer",
        "question": question,
        "repeat": repeat,
        "form": form,
        "stop_reason": answered.stop_reason,
        "handed": [passage.record() for passage in answered.handed],
    }
    if form is not None:
        said = names_in(form)
        line["cards"] = cards.ids(said)
        line["reads"] = cards.reads(said[0]) if len(said) == 1 else []
        if texts_of:
            line["holds"] = cards.held_in("\n".join(said), list(texts_of))
    if answered.filters is not None:
        line["filters"] = answered.filters
    if answered.query is not None:
        line["query"] = answered.query | {"found": cards.traced(answered.result)}
    return line
