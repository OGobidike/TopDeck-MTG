"""How each of my 108 chosen questions is scored, question by question, and the keys the
graph gives them.

Each question has one of six methods, written in questions/chosen_scoring.toml:

- proved: a query over the given links proves the true answer, as for the template
  questions, held to the same guards: the written check, the database's own plan of the
  query, and a read-only transaction that is rolled back, after the build has checked that
  every link a query may read says "given".
- pooled: a broad query gathers every card or name that could count, and I mark each one
  later, by a rule written first. The pool is recorded now; the marks come later.
- ruling: an official ruling settles it. The key is the answer and the rulings that give
  it, each named by its card and its place among the rulings kept, with a SHA-256 of its
  text. The text stays in the database and never enters the repo.
- labelled: I label blind what systems return, by a rule written first.
- cite or decline, and out of scope: nothing to key; the method and why.

The questions keep the wording of questions/chosen.md, checked word for word.
"""

from __future__ import annotations

import hashlib
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

import psycopg
from psycopg import sql

from topdeck import golden
from topdeck.graph import SCHEMA, _checked
from topdeck.ground import CHOSEN_TARGET, Question
from topdeck.snapshot import SNAPSHOT_DATE, SOURCES_SNAPSHOT_DATE

SCORING = Path("questions/chosen_scoring.toml")
METHODS = ("proved", "pooled", "ruling", "labelled", "cite or decline", "out of scope")
# The form each method's answer may take. A proved yes_no query gives one row, yes or no,
# and its key is that value; card_text names the cards whose rules text the answer quotes.
# A template's Lookup names one card, under "card"; a card_text key here keeps a list under
# "cards", since question 48 names two, so scoring must read the list.
# A ruling question's answer is yes or no, a number, or, where it is neither, the
# citation alone.
ANSWERS = {
    "proved": ("cards", "artists", "sets", "values", "count", "yes_no", "card_text"),
    "pooled": ("cards", "values"),
    "ruling": ("yes_no", "count", "cited"),
    "labelled": ("cards", "values"),
}
YES_NO = ("yes", "no")
# How a pooled question's key may keep only some of the cards marked right, by key_keeps,
# with the words its rule must say it in.
KEY_KEEPS = {"lowest mana value": "the right cards with the lowest mana value"}
# Meanings a question may share: those with no blank, since the 108 have none to fill.
BLANK = re.compile(r"\{(?!snapshot\})\w+\}")

# An official ruling at its place among the rulings kept: its card, a SHA-256 of its
# text, and how many official rulings hold exactly that text, on any card. The text is
# hashed in the database and never leaves it.
RULING_AT = """
SELECT rulings.card_id, cards.name,
       encode(sha256(convert_to(rulings.text, 'UTF8')), 'hex'),
       (SELECT count(*) FROM rulings AS same
        WHERE same.method = 'given' AND same.text = rulings.text)
FROM rulings
JOIN cards ON cards.card_id = rulings.card_id
WHERE rulings.ruling_id = %(place)s AND rulings.method = 'given'
"""
# A card's rules text, as a SHA-256 only.
TEXT_OF = """
SELECT cards.card_id, cards.name, encode(sha256(convert_to(cards.rules_text, 'UTF8')), 'hex')
FROM cards
WHERE cards.name = %(card)s
"""


@dataclass(frozen=True)
class Part:
    """One thing a ruling question's answer rests on, and what settles it: any one of its
    rulings, or the rules text of any one of its cards."""

    says: str
    rulings: tuple[tuple[str, int], ...] = ()
    texts: tuple[str, ...] = ()


@dataclass(frozen=True)
class Entry:
    number: int
    text: str
    method: str
    how: str
    answer: str = ""
    key: object = None
    twin: int | None = None
    shared: tuple[str, ...] = ()
    words: tuple[str, ...] = ()
    rule: str = ""
    query: str = ""
    pool: str = ""
    parts: tuple[Part, ...] = ()
    key_keeps: str = ""


@dataclass
class Scoring:
    entries: list[Entry] = field(default_factory=list)
    meanings: dict[str, str] = field(default_factory=dict)
    methods: dict[str, dict[str, str]] = field(default_factory=dict)

    def by_number(self) -> dict[int, Entry]:
        return {entry.number: entry for entry in self.entries}


def load(path: Path = SCORING) -> Scoring:
    with path.open("rb") as handle:
        data = tomllib.load(handle)
    scoring = Scoring(
        meanings=dict(data.get("meanings", {})), methods=dict(data.get("methods", {}))
    )
    for raw in data.get("question", []):
        scoring.entries.append(
            Entry(
                number=raw["number"],
                text=raw.get("text", ""),
                method=raw.get("method", ""),
                how=raw.get("how", ""),
                answer=raw.get("answer", ""),
                key=raw.get("key"),
                twin=raw.get("twin"),
                shared=tuple(raw.get("shared", ())),
                words=tuple(raw.get("words", ())),
                rule=raw.get("rule", ""),
                query=raw.get("query", ""),
                pool=raw.get("pool", ""),
                parts=parts_of(raw),
                key_keeps=raw.get("key_keeps", ""),
            )
        )
    return scoring


def parts_of(raw: dict) -> tuple[Part, ...]:
    """The parts of a question that rulings settle, as written in its TOML."""
    return tuple(
        Part(
            says=part.get("says", ""),
            rulings=tuple((ruling["card"], ruling["place"]) for ruling in part.get("rulings", ())),
            texts=tuple(part.get("texts", ())),
        )
        for part in raw.get("part", ())
    )


def meanings_of(scoring: Scoring, library: golden.Library) -> dict[str, str]:
    """Every meaning a question may share: the templates' and the 108's own."""
    return {**library.meanings, **scoring.meanings}


def words_of(entry: Entry, meanings: dict[str, str]) -> list[str]:
    """Everything a question's words mean, written out in full: the date of the card files
    and what counts as a card, the meanings it shares, then its own words."""
    names = (*golden.ALWAYS, *entry.shared)
    return [meanings[name].replace("{snapshot}", SNAPSHOT_DATE) for name in names] + list(
        entry.words
    )


def problems(scoring: Scoring, questions: list[Question], library: golden.Library) -> list[str]:
    """Everything wrong with the scoring as written, before the graph is read."""
    found = []
    for name in scoring.meanings:
        if name in library.meanings:
            found.append(f"the meaning {name!r} is written here and in the templates")
    meanings = meanings_of(scoring, library)
    numbers = [entry.number for entry in scoring.entries]
    if numbers != list(range(1, CHOSEN_TARGET + 1)):
        found.append(f"the questions are not numbered 1 to {CHOSEN_TARGET} in order")
    for name in METHODS:
        if set(scoring.methods.get(name, {})) != {"decides", "scores"}:
            found.append(f"the method {name!r} does not say what decides it and how it scores")
    chosen = {question.number: question.text for question in questions}
    by_number = scoring.by_number()
    for entry in scoring.entries:
        where = f"question {entry.number}"
        if entry.text != chosen.get(entry.number):
            found.append(f"{where}: its words are not those of the chosen page")
        if entry.method not in METHODS:
            found.append(f"{where}: {entry.method!r} is not a method")
            continue
        if not entry.how:
            found.append(f"{where}: says nothing of how it is checked")
        for name in entry.shared:
            if name not in meanings:
                found.append(f"{where}: shares the meaning {name!r}, which is not written")
            elif BLANK.search(meanings[name]):
                found.append(f"{where}: shares the meaning {name!r}, which has a blank to fill")
        found += method_problems(entry, by_number)
    return found


def method_problems(entry: Entry, by_number: dict[int, Entry]) -> list[str]:
    """What a question's method needs, and what it must not carry."""
    where = f"question {entry.number}"
    found = []
    allowed = ANSWERS.get(entry.method)
    if allowed is not None and entry.answer not in allowed:
        found.append(f"{where}: {entry.answer!r} is not an answer a {entry.method} question gives")
    if allowed is None and entry.answer:
        found.append(f"{where}: a {entry.method} question has no answer to key")
    needs = {
        "query": entry.method == "proved",
        "pool": entry.method == "pooled",
        "rule": entry.method in ("pooled", "labelled"),
        "parts": entry.method == "ruling",
    }
    for name, needed in needs.items():
        if bool(getattr(entry, name)) != needed:
            found.append(
                f"{where}: a {entry.method} question {'needs' if needed else 'has no'} {name}"
            )
    if entry.method in ("cite or decline", "out of scope") and (entry.shared or entry.words):
        found.append(f"{where}: a {entry.method} question pins no words")
    for name in ("query", "pool"):
        text = getattr(entry, name)
        if text:
            found += golden.query_problems(where, text, entry.shared)
            if re.search(r"%\(\w+\)s|%[^%]", text.replace("%%", "")):
                found.append(f"{where}: its {name} takes a parameter, and none is given")
    if entry.method == "ruling":
        found += answer_problems(where, entry.answer, entry.key, entry.parts)
    elif entry.key is not None:
        found.append(f"{where}: only a ruling question has a key written by hand")
    found += key_keeps_problems(entry)
    if entry.twin is not None:
        twin = by_number.get(entry.twin)
        if entry.method != "proved" or entry.answer != "cards":
            found.append(f"{where}: only a proved question listing cards can have a twin")
        elif twin is None or twin.method != "proved" or twin.answer != "cards":
            found.append(f"{where}: its twin {entry.twin} is not a proved question listing cards")
        elif twin.twin is not None:
            found.append(f"{where}: its twin {entry.twin} has a twin of its own")
    return found


def key_keeps_problems(entry: Entry) -> list[str]:
    """A pooled question listing cards may keep only some of its right cards in its key,
    and only in a way its rule says in words: the rule and the field must agree."""
    where = f"question {entry.number}"
    found = []
    if entry.key_keeps and (entry.method != "pooled" or entry.answer != "cards"):
        found.append(f"{where}: only a pooled question listing cards keeps part of its key")
    if entry.key_keeps and entry.key_keeps not in KEY_KEEPS:
        found.append(f"{where}: its key keeps {entry.key_keeps!r}, which is not a way I know")
    for keeps, words in KEY_KEEPS.items():
        if entry.method == "pooled" and (words in entry.rule) != (entry.key_keeps == keeps):
            found.append(
                f"{where}: its rule and its key_keeps disagree on whether the key is {words}"
            )
    return found


def answer_problems(where: str, answer: str, key: object, parts: tuple[Part, ...]) -> list[str]:
    """What an answer that rulings settle needs: a key that fits its form, and for each
    part what it settles and at least one ruling or rules text that settles it."""
    found = []
    if answer not in ANSWERS["ruling"]:
        found.append(f"{where}: {answer!r} is not an answer a ruling gives")
    if answer == "yes_no" and key not in YES_NO:
        found.append(f"{where}: a yes or no answer keys yes or no, not {key!r}")
    if answer == "count" and not (isinstance(key, int) and key >= 0):
        found.append(f"{where}: a number answer keys a whole number, not {key!r}")
    if answer == "cited" and key is not None:
        found.append(f"{where}: an answer that is its citation keys nothing more")
    if not parts:
        found.append(f"{where}: names nothing that settles it")
    for number, part in enumerate(parts, start=1):
        if not part.says:
            found.append(f"{where}: part {number} doesn't say what it settles")
        if not part.rulings and not part.texts:
            found.append(f"{where}: part {number} names no ruling and no rules text")
        places = [place for _, place in part.rulings]
        if len(set(places)) != len(places):
            found.append(f"{where}: part {number} names a ruling twice")
    return found


# ------------------------------------------------------------------ the keys, from the graph


def key_of(kind: str, rows: list[tuple]) -> dict:
    """The true answer a proved query's rows give. An empty list is none."""
    if kind == "count":
        if len(rows) != 1 or rows[0][0] is None:
            raise ValueError(f"a count query gave {len(rows)} rows")
        return {"kind": "count", "count": int(rows[0][0])}
    if kind == "yes_no":
        if len(rows) != 1 or rows[0][0] not in YES_NO:
            raise ValueError("a yes or no query gave something else")
        return {"kind": "values", "values": [rows[0][0]]}
    distinct = sorted({tuple(str(part) for part in row) for row in rows})
    if not distinct:
        return {"kind": "none"}
    if kind in ("cards", "card_text"):
        items = sorted(
            ({"id": card_id, "name": name} for card_id, name in distinct),
            key=lambda item: (item["name"], item["id"]),
        )
        return {"kind": kind, "cards": items}
    if kind == "sets":
        items = sorted(
            ({"code": code, "name": name} for code, name in distinct),
            key=lambda item: (item["name"], item["code"]),
        )
        return {"kind": "sets", "sets": items}
    return {"kind": kind, kind: sorted(row[0] for row in distinct)}


def pool_of(kind: str, rows: list[tuple]) -> list:
    """A pool's members: cards by id and name, or plain values."""
    distinct = sorted({tuple(str(part) for part in row) for row in rows})
    if kind == "cards":
        return sorted(
            ({"id": card_id, "name": name} for card_id, name in distinct),
            key=lambda item: (item["name"], item["id"]),
        )
    return sorted(row[0] for row in distinct)


def answer_key(answer: str, key: object) -> dict:
    """An answer that rulings settle, as the record keeps it."""
    if answer == "yes_no":
        return {"kind": "values", "values": [key]}
    if answer == "count":
        return {"kind": "count", "count": key}
    return {"kind": "cited"}


def query_sha256(query: str) -> str:
    return hashlib.sha256(query.encode("utf-8")).hexdigest()


class Guarded:
    """Every query the build runs goes through here: the planner checks each one, for its
    filling, before it runs, as for the templates' proving queries."""

    def __init__(self, cursor: psycopg.Cursor, schema: str):
        self.cursor, self.schema = cursor, schema

    def __call__(self, name, query, filling=None, shared=()) -> list[tuple]:
        return golden.Prover(self.cursor, name, query, self.schema, tuple(shared))(filling or {})


def cite_ruling(run: Guarded, where: str, card: str, place: int) -> dict:
    rows = run(f"{where}: the ruling at {place}", RULING_AT, {"place": place})
    if not rows:
        raise KeyError(f"{where}: no official ruling sits at place {place}")
    ((card_id, name, digest, same),) = rows
    if name != card:
        raise ValueError(f"{where}: the ruling at place {place} is on {name}, not {card}")
    return {
        "card": card,
        "card_id": str(card_id),
        "place": place,
        "sha256": digest,
        "same_text": same,
    }


def cite_text(run: Guarded, where: str, card: str) -> dict:
    rows = run(f"{where}: the rules text of {card}", TEXT_OF, {"card": card})
    if len(rows) != 1:
        raise KeyError(f"{where}: {len(rows)} cards that count are named {card}")
    ((card_id, _, digest),) = rows
    return {"card": card, "card_id": str(card_id), "sha256": digest}


def cited_parts(run: Guarded, where: str, parts: tuple[Part, ...]) -> list[dict]:
    return [
        {
            "says": part.says,
            "rulings": [cite_ruling(run, where, card, place) for card, place in part.rulings],
            "texts": [cite_text(run, where, card) for card in part.texts],
        }
        for part in parts
    ]


def build(
    connection: psycopg.Connection,
    scoring: Scoring,
    meanings: dict[str, str],
    schema: str = SCHEMA,
) -> dict:
    """Every key and pool, from the graph, in a read-only transaction that is rolled back.
    The planner checks every query before it runs, and the build first checks that every
    link a query may read says "given", as for the templates."""
    questions = []
    with connection.transaction(force_rollback=True), connection.cursor() as cursor:
        cursor.execute("SET LOCAL transaction_read_only = on")
        cursor.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(_checked(schema))))
        mixed = golden.not_given(cursor, schema)
        if mixed:
            raise golden.Refused(f"the queries would read links that are not given: {mixed[0]}")
        run = Guarded(cursor, schema)
        for entry in scoring.entries:
            where = f"question {entry.number}"
            out = {
                "number": entry.number,
                "text": entry.text,
                "method": entry.method,
                "how": entry.how,
            }
            if entry.method in ANSWERS:
                out["words"] = words_of(entry, meanings)
            if entry.method == "proved":
                rows = run(where, entry.query, shared=entry.shared)
                out["answer"] = key_of(entry.answer, rows)
                out["query_sha256"] = query_sha256(entry.query)
                if entry.twin is not None:
                    out["twin"] = entry.twin
            elif entry.method == "pooled":
                rows = run(where, entry.pool, shared=entry.shared)
                out["answer_form"] = entry.answer
                out["rule"] = entry.rule
                out["query_sha256"] = query_sha256(entry.pool)
                out["pool"] = pool_of(entry.answer, rows)
                out["pool_size"] = len(out["pool"])
                if entry.key_keeps:
                    out["key_keeps"] = entry.key_keeps
            elif entry.method == "ruling":
                out["answer"] = answer_key(entry.answer, entry.key)
                out["parts"] = cited_parts(run, where, entry.parts)
            elif entry.method == "labelled":
                out["answer_form"] = entry.answer
                out["rule"] = entry.rule
            questions.append(out)
    twins_problems(questions)
    return {
        "snapshot": SNAPSHOT_DATE,
        "sources_snapshot": SOURCES_SNAPSHOT_DATE,
        "methods": {
            name: {
                **scoring.methods[name],
                "questions": [e.number for e in scoring.entries if e.method == name],
            }
            for name in METHODS
        },
        "questions": questions,
    }


def twins_problems(questions: list[dict]) -> None:
    """A question twinned with another must find nothing, and its twin something: "none"
    scores only when the twin is right too, since a broken query also finds nothing."""
    by_number = {question["number"]: question for question in questions}
    for question in questions:
        if "twin" not in question:
            continue
        if question["answer"] != {"kind": "none"}:
            raise ValueError(
                f"question {question['number']} is a None twin, yet its query finds cards"
            )
        if by_number[question["twin"]]["answer"].get("kind") == "none":
            raise ValueError(f"question {question['twin']}, a None twin's twin, finds nothing")


def tally(record: dict) -> dict[str, int]:
    """How many questions each method scores."""
    return {name: len(record["methods"][name]["questions"]) for name in METHODS}


def pool_job(record: dict) -> int:
    """How many cards or names the pools hold, all together."""
    return sum(q["pool_size"] for q in record["questions"] if q["method"] == "pooled")


def citations(record: dict) -> list[dict]:
    """Every ruling a ruling question's key names."""
    return [
        ruling
        for question in record["questions"]
        for part in question.get("parts", ())
        for ruling in part["rulings"]
    ]


def differences(found: dict, recorded: dict) -> list[str]:
    """Where a fresh build differs from the record, question by question."""
    out = []
    for name in ("snapshot", "sources_snapshot", "methods"):
        if found.get(name) != recorded.get(name):
            out.append(f"{name}: differs from the record")
    mine = {q["number"]: q for q in found.get("questions", [])}
    theirs = {q.get("number"): q for q in recorded.get("questions", [])}
    for number in sorted(set(mine) | set(theirs), key=lambda n: (n is None, n)):
        if number not in theirs:
            out.append(f"question {number}: not in the record")
        elif number not in mine:
            out.append(f"question {number}: recorded, but not built now")
        elif mine[number] != theirs[number]:
            what = sorted(
                k
                for k in set(mine[number]) | set(theirs[number])
                if mine[number].get(k) != theirs[number].get(k)
            )
            out.append(f"question {number}: {golden.differs_in(what)}")
    return out
