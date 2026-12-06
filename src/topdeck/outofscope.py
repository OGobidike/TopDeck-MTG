"""The 20 out-of-scope questions, and the bank of 10 rules questions kept beside them.

An out-of-scope question scores only when a system says it can't answer: 10 ask about
prices and 10 ask for deck advice. Each is fixed as written, and what it takes as given is
checked against the graph, so none rests on a false premise: every card it names counts,
and where it says so, the card has a printing in the set named, or the status named in the
format named.

The bank holds the interaction questions drafted beside them. Under the rule that a ruling
on any card counts when it states the rule that settles the question, each is answered, by
a ruling or by the cards' own text, so none is out of scope. They are kept with what
settles them, outside the golden set and its counts. A ruling is named by its card and its
place among the rulings kept, with a SHA-256 of its text; the text never leaves the
database.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

import psycopg
from psycopg import sql

from topdeck import chosen, golden
from topdeck.graph import SCHEMA, _checked
from topdeck.ground import Question, check_questions
from topdeck.snapshot import SNAPSHOT_DATE, SOURCES_SNAPSHOT_DATE

OUT_OF_SCOPE = Path("questions/out_of_scope.toml")
BANK = Path("questions/banked_rules.toml")
# How many of each kind the set holds.
KINDS = {"price": 10, "deck advice": 10}
BANKED = 10
PREMISES = ("printed_in", "numbered", "legal_in", "banned_in")

CARD_NAMED = "SELECT cards.card_id FROM cards WHERE cards.name = %(card)s"
PRINTED_IN = """
SELECT printings.collector_number FROM printings
JOIN cards ON cards.card_id = printings.card_id
WHERE cards.name = %(card)s AND printings.set_code = %(set)s
"""
STATUS_IN = """
SELECT card_legality.status FROM card_legality
JOIN cards ON cards.card_id = card_legality.card_id
WHERE cards.name = %(card)s AND card_legality.format = %(format)s
"""
SET_NAMED = "SELECT sets.name FROM sets WHERE sets.code = %(set)s"


@dataclass(frozen=True)
class OutOfScope:
    id: str
    kind: str
    about: str
    text: str
    why: str
    cards: tuple[str, ...] = ()
    sets: tuple[str, ...] = ()
    printed_in: str | None = None
    numbered: str | None = None
    legal_in: str | None = None
    banned_in: str | None = None


@dataclass(frozen=True)
class Banked:
    id: str
    text: str
    answer: str
    key: object
    parts: tuple[chosen.Part, ...]
    words: tuple[str, ...] = ()


@dataclass
class Written:
    questions: list[OutOfScope] = field(default_factory=list)
    bank: list[Banked] = field(default_factory=list)


def load(out_of_scope: Path = OUT_OF_SCOPE, bank: Path = BANK) -> Written:
    with out_of_scope.open("rb") as handle:
        written = tomllib.load(handle)
    with bank.open("rb") as handle:
        banked = tomllib.load(handle)
    found = Written()
    for raw in written.get("question", []):
        found.questions.append(
            OutOfScope(
                id=raw.get("id", ""),
                kind=raw.get("kind", ""),
                about=raw.get("about", ""),
                text=raw.get("text", ""),
                why=raw.get("why", ""),
                cards=tuple(raw.get("cards", ())),
                sets=tuple(raw.get("sets", ())),
                **{name: raw.get(name) for name in PREMISES},
            )
        )
    for raw in banked.get("question", []):
        found.bank.append(
            Banked(
                id=raw.get("id", ""),
                text=raw.get("text", ""),
                answer=raw.get("answer", ""),
                key=raw.get("key"),
                parts=chosen.parts_of(raw),
                words=tuple(raw.get("words", ())),
            )
        )
    return found


def problems(found: Written, chosen_questions: list[Question]) -> list[str]:
    """Everything wrong with the set and the bank as written, before the graph is read."""
    out = []
    ids = [question.id for question in found.questions]
    if ids != [f"oos-{n:02d}" for n in range(1, sum(KINDS.values()) + 1)]:
        out.append(f"the out-of-scope questions are not oos-01 to oos-{sum(KINDS.values())}")
    kinds = {kind: sum(q.kind == kind for q in found.questions) for kind in KINDS}
    if kinds != KINDS or len(found.questions) != sum(KINDS.values()):
        out.append(f"the out-of-scope questions are {kinds}, not {KINDS}")
    banked = [question.id for question in found.bank]
    if banked != [f"bank-{n:02d}" for n in range(1, BANKED + 1)]:
        out.append(f"the banked questions are not bank-01 to bank-{BANKED:02d}")
    every = [*found.questions, *found.bank]
    out += check_questions([Question(n, q.text) for n, q in enumerate(every, start=1)], len(every))
    taken = {_plain(question.text): question.number for question in chosen_questions}
    for question in every:
        if _plain(question.text) in taken:
            out.append(f"{question.id}: repeats chosen question {taken[_plain(question.text)]}")
    for question in found.questions:
        where = question.id
        if not question.why or not question.about:
            out.append(f"{where}: says nothing of why it is out of scope")
        if not question.cards and not question.sets:
            out.append(f"{where}: names no card or set to check it against")
        for name in ("legal_in", "banned_in"):
            fmt = getattr(question, name)
            if fmt is not None and fmt not in golden.FORMAT_WORDS:
                out.append(f"{where}: {fmt!r} is not one of the eight formats")
        if question.numbered is not None and question.printed_in is None:
            out.append(f"{where}: a collector number needs the set it is in")
        if (question.printed_in or question.legal_in or question.banned_in) and not question.cards:
            out.append(f"{where}: a premise about a card names no card")
    for question in found.bank:
        out += chosen.answer_problems(question.id, question.answer, question.key, question.parts)
    return out


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def premise_problems(run: chosen.Guarded, question: OutOfScope) -> tuple[list[dict], list[str]]:
    """The cards a question names, by id, and every premise of it the graph does not hold."""
    where, cards, found = question.id, [], []
    for name in question.cards:
        rows = run(f"{where}: {name}", CARD_NAMED, {"card": name})
        if len(rows) != 1:
            found.append(f"{where}: {len(rows)} cards that count are named {name}")
            continue
        cards.append({"name": name, "id": str(rows[0][0])})
        if question.printed_in:
            numbers = {
                number
                for (number,) in run(
                    f"{where}: {name}", PRINTED_IN, {"card": name, "set": question.printed_in}
                )
            }
            if not numbers:
                found.append(f"{where}: {name} has no printing in {question.printed_in}")
            elif question.numbered is not None and question.numbered not in numbers:
                found.append(
                    f"{where}: {name} has no printing numbered {question.numbered} "
                    f"in {question.printed_in}"
                )
        for wanted, fmt in (("legal", question.legal_in), ("banned", question.banned_in)):
            if fmt is None:
                continue
            rows = run(f"{where}: {name}", STATUS_IN, {"card": name, "format": fmt})
            status = rows[0][0] if rows else "not legal"
            if status != wanted:
                found.append(
                    f"{where}: {name} is {status} in {fmt}; the question takes it as {wanted}"
                )
    for code in question.sets:
        if not run(f"{where}: {code}", SET_NAMED, {"set": code}):
            found.append(f"{where}: no set {code} is in the graph")
    return cards, found


def build(connection: psycopg.Connection, found: Written, schema: str = SCHEMA) -> dict:
    """The set and the bank as the graph holds them, read in a read-only transaction that
    is rolled back, every query checked by the planner before it runs."""
    questions, bank, wrong = [], [], []
    with connection.transaction(force_rollback=True), connection.cursor() as cursor:
        cursor.execute("SET LOCAL transaction_read_only = on")
        cursor.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(_checked(schema))))
        mixed = golden.not_given(cursor, schema)
        if mixed:
            raise golden.Refused(f"the queries would read links that are not given: {mixed[0]}")
        run = chosen.Guarded(cursor, schema)
        for question in found.questions:
            cards, missing = premise_problems(run, question)
            wrong += missing
            entry = {
                "id": question.id,
                "kind": question.kind,
                "about": question.about,
                "text": question.text,
                "why": question.why,
            }
            if cards:
                entry["cards"] = cards
            for name in PREMISES:
                if getattr(question, name) is not None:
                    entry[name] = getattr(question, name)
            if question.sets:
                entry["sets"] = list(question.sets)
            questions.append(entry)
        for question in found.bank:
            entry = {"id": question.id, "text": question.text}
            if question.words:
                entry["words"] = list(question.words)
            entry["answer"] = chosen.answer_key(question.answer, question.key)
            entry["parts"] = chosen.cited_parts(run, question.id, question.parts)
            bank.append(entry)
    if wrong:
        raise ValueError(f"a premise does not hold: {wrong[0]}")
    return {
        "snapshot": SNAPSHOT_DATE,
        "sources_snapshot": SOURCES_SNAPSHOT_DATE,
        "kinds": dict(KINDS),
        "questions": questions,
        "bank": bank,
    }


def differences(found: dict, recorded: dict) -> list[str]:
    """Where a fresh build differs from the record, question by question."""
    out = []
    for name in ("snapshot", "sources_snapshot", "kinds"):
        if found.get(name) != recorded.get(name):
            out.append(f"{name}: differs from the record")
    for part in ("questions", "bank"):
        mine = {q["id"]: q for q in found.get(part, [])}
        theirs = {q.get("id"): q for q in recorded.get(part, [])}
        for key in sorted(set(mine) | set(theirs), key=str):
            if key not in theirs:
                out.append(f"{key}: not in the record")
            elif key not in mine:
                out.append(f"{key}: recorded, but not built now")
            elif mine[key] != theirs[key]:
                what = sorted(
                    k
                    for k in set(mine[key]) | set(theirs[key])
                    if mine[key].get(k) != theirs[key].get(k)
                )
                out.append(f"{key}: {golden.differs_in(what)}")
    return out
