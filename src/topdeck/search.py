"""Contender B's search: the card text and the official rulings, found by meaning and by keywords.

Every card that counts is one passage: its name, mana cost, type line, rules text and power and
toughness, face by face where it has more than one. Every official ruling, one that Wizards
wrote, is one passage of its own, opened with its card's name. A ruling kept apart is found on
its own words, and no card's passage grows past what the model reads (BGE reads 512 tokens).

The search is The Disease Division's (github.com/OGobidike/disease-division, src/disease_division/
search.py at f928442), copied with its settings unchanged. Those settings are Morning Manna's,
fixed before any search there ran, and never tuned on TopDeck's questions either: BGE's question
prefix, exact cosine search, keyword search that matches any word, and reciprocal rank fusion
with the standard constant of 60 over the first 50 of each list. One bug in the copied keyword
query is fixed here, and by_keyword says which. Passages are then rolled up to cards, a card
ranking where its best passage ranks, and the first five cards are the answer's material: the
blueprint's "top-five search".

The passages live in their own schema, beside the graph and never inside it, so building the
graph again never touches them. A build is safe to repeat: the passages are loaded into a fresh
schema and swapped in only when the whole load has succeeded, all in one transaction. The ruling
text stays in the database, as it does in the graph; it never enters the repo.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from collections.abc import Callable, Iterable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass

import psycopg
from pgvector.psycopg import register_vector
from psycopg import sql

from topdeck import graph
from topdeck.embed import DIMENSIONS, Embedder, ctrl_c_held_back

SCHEMA = "search"
METHODS = ("meaning", "keyword", "hybrid")
POOL = 50  # how many of each list go into the fusion
RRF_K = 60  # reciprocal rank fusion's standard constant
TOP = 5  # how many cards the search hands on
KINDS = ("card", "ruling")
BATCH = 256  # passages embedded and written at a time

LAYOUT = f"""
CREATE TABLE passages (
    passage_id text PRIMARY KEY,       -- card:<card id> or ruling:<ruling id, six digits>
    card_id    uuid NOT NULL,          -- the card the passage is, or rules on
    kind       text NOT NULL CHECK (kind IN ('card', 'ruling')),
    text       text NOT NULL,
    embedding  vector({DIMENSIONS}) NOT NULL,
    -- Keyword search reads the same words the model reads.
    words      tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED
);
CREATE INDEX passages_words ON passages USING gin (words);
-- What the passages were built from, so a search is refused once their texts or the model change.
CREATE TABLE built (
    what  text PRIMARY KEY,
    value text NOT NULL
);
"""
# Dropped in this order. A search reads `built` first and `passages` after, so a build that takes
# them in the same order waits for a search to end, and the two never wait for each other.
TABLES = ("built", "passages")
# What tells this search's own schema from any other with the same name. The vectors aren't in it:
# they go when pgvector is dropped, and what is left is still this search's, and no use.
OWN_COLUMNS = {
    ("built", "what"),
    ("built", "value"),
    ("passages", "passage_id"),
    ("passages", "words"),
}
VECTORS = ("passages", "embedding")
LOCK_WAIT = "3s"  # how long to wait for whoever is in the way before saying so
# PostgreSQL's two ways of saying that someone is in the way. When each side holds what the
# other wants, it stops one of them at once or after a second, which is sooner than LOCK_WAIT.
IN_THE_WAY = (psycopg.errors.LockNotAvailable, psycopg.errors.DeadlockDetected)


@dataclass(frozen=True)
class Passage:
    passage_id: str
    card_id: str
    kind: str
    text: str


def type_line(supertypes: Iterable[str], types: Iterable[str], subtypes: Iterable[str]) -> str:
    """A type line rebuilt from the graph's links. The graph keeps each link, not the order
    Scryfall prints them in, so each part is in alphabetical order."""
    line = " ".join([*sorted(supertypes), *sorted(types)])
    parts = sorted(subtypes)
    return f"{line} — {' '.join(parts)}" if parts else line


def card_text(
    name: str,
    mana_cost: str,
    line: str,
    rules_text: str,
    power: str | None,
    toughness: str | None,
) -> str:
    """What a player reads on a card, or on one face of it, less the flavour text and the art.
    A planeswalker's loyalty and a battle's defense are missing: the graph doesn't hold them."""
    stats = f"{power}/{toughness}" if power is not None and toughness is not None else ""
    return "\n".join(part for part in (name, mana_cost, line, rules_text, stats) if part)


def ruling_text(name: str, text: str) -> str:
    return f"{name}\n{text}"


def _read_texts(
    connection: psycopg.Connection, graph_schema: str, table: str, link: str, key: tuple[str, ...]
) -> list[tuple[str, str]]:
    """(card id, text) for every row of `cards`, or of `faces` in the order they sit on the
    card, each with its own type line, power and toughness."""
    schema = sql.Identifier(graph._checked(graph_schema))
    keys = sql.SQL(", ").join(map(sql.Identifier, key))
    joins = sql.SQL(" ").join(
        sql.SQL(
            "LEFT JOIN (SELECT {keys}, array_agg({part}) AS {part} FROM {schema}.{links} "
            "GROUP BY {keys}) AS {links} USING ({keys})"
        ).format(
            keys=keys,
            part=sql.Identifier(part),
            schema=schema,
            links=sql.Identifier(f"{link}_{part}"),
        )
        for part in ("supertype", "type", "subtype")
    )
    rows = connection.execute(
        sql.SQL(
            "SELECT card_id::text, name, mana_cost, rules_text, power, toughness, "
            "coalesce(supertype, '{{}}'), coalesce(type, '{{}}'), coalesce(subtype, '{{}}') "
            "FROM {schema}.{table} {joins} ORDER BY {keys}"
        ).format(schema=schema, table=sql.Identifier(table), joins=joins, keys=keys)
    ).fetchall()
    return [
        (card_id, card_text(name, cost, type_line(sup, typ, sub), rules, power, toughness))
        for card_id, name, cost, rules, power, toughness, sup, typ, sub in rows
    ]


@contextmanager
def briefly(connection: psycopg.Connection, what: str) -> Iterator[None]:
    """Never wait in silence for whoever is changing `what`: give up after LOCK_WAIT, and say so.
    The limit lasts to the end of this transaction."""
    try:
        with connection.cursor() as cursor:
            _wait_briefly(cursor)
        yield
    except IN_THE_WAY as error:
        raise ValueError(
            f"something is changing the {what} now, such as a build of it; let it end first"
        ) from error


def hold(
    connection: psycopg.Connection,
    schema: str = SCHEMA,
    tables: tuple[str, ...] = TABLES,
    what: str = "search",
) -> None:
    """Keep these tables as they are, for reading, to the end of this transaction. They are taken
    together, in the order a build drops them, so that build and this reading never wait for each
    other. What something is changing now is waited for briefly and then said so."""
    name = graph._checked(schema)
    named = sql.SQL(", ").join(sql.Identifier(name, table) for table in tables)
    with briefly(connection, what):
        connection.execute(sql.SQL("LOCK TABLE {} IN ACCESS SHARE MODE").format(named))


def read_passages(
    connection: psycopg.Connection, graph_schema: str = graph.SCHEMA
) -> list[Passage]:
    """Every passage, read from the graph, in passage-id order. A graph that something is
    changing, such as a build of it, is waited for briefly and then said so."""
    schema = sql.Identifier(graph._checked(graph_schema))
    hold(connection, graph_schema, graph.TABLES, "graph")
    # A card with more than one face is each face in full, so no face borrows another's power,
    # toughness or type line.
    faces: dict[str, list[str]] = {}
    for card_id, text in _read_texts(
        connection, graph_schema, "faces", "face", ("card_id", "position")
    ):
        faces.setdefault(card_id, []).append(text)
    passages = [
        Passage(f"card:{card_id}", card_id, "card", "\n//\n".join(faces.get(card_id, [text])))
        for card_id, text in _read_texts(connection, graph_schema, "cards", "card", ("card_id",))
    ]
    if not passages:
        raise ValueError("the graph holds no cards, so there is nothing to search")
    # Wizards' own rulings only: the few Scryfall wrote are notes, not official rulings.
    rulings = connection.execute(
        sql.SQL(
            "SELECT rulings.ruling_id, rulings.card_id::text, cards.name, rulings.text "
            "FROM {schema}.rulings AS rulings JOIN {schema}.cards AS cards USING (card_id) "
            "WHERE rulings.author = 'wotc'"
        ).format(schema=schema)
    ).fetchall()
    passages += [
        Passage(f"ruling:{ruling_id:06d}", card_id, "ruling", ruling_text(name, text))
        for ruling_id, card_id, name, text in rulings
    ]
    return sorted(passages, key=lambda passage: passage.passage_id)


def fingerprint(passages: Iterable[Passage]) -> str:
    """One SHA-256 over every passage's id, card, kind and text, in order. It names what was
    embedded without holding any ruling's words."""
    digest = hashlib.sha256()
    for passage in passages:
        row = [passage.passage_id, passage.card_id, passage.kind, passage.text]
        digest.update(json.dumps(row, ensure_ascii=False).encode("utf-8") + b"\n")
    return digest.hexdigest()


def _pgvectors_schema(connection: psycopg.Connection) -> str | None:
    found = connection.execute(
        "SELECT extnamespace::regnamespace::text FROM pg_extension WHERE extname = 'vector'"
    ).fetchone()
    return found[0] if found else None


def prepare(connection: psycopg.Connection) -> None:
    """Make sure pgvector is there, in the public schema, and teach this connection its type,
    so vectors come back as pgvector's vectors and not as text.

    The schema is named, never left to the search path. The search path starts with a schema
    named after the user when there is one, and the graph's schema and its user are both
    called topdeck: pgvector would land inside the graph, and the graph's next build, which
    drops its old schema with RESTRICT, would refuse."""
    schema = _pgvectors_schema(connection)
    if schema is None:
        try:
            with connection.cursor() as cursor:
                _wait_briefly(cursor)
                cursor.execute("CREATE EXTENSION vector WITH SCHEMA public")
            schema = "public"
        except IN_THE_WAY as error:
            raise ValueError(
                "switching pgvector on waits for something else that is changing this database "
                "now; let it end first"
            ) from error
        except (psycopg.errors.UniqueViolation, psycopg.errors.DuplicateObject):
            connection.rollback()
            schema = _pgvectors_schema(connection)
            if schema is None:  # something else has its name, such as a type of the user's own
                raise
            # Otherwise another command switched it on at the same moment.
    if schema != "public":
        raise ValueError(
            f"pgvector is installed in the schema {schema}, and the search needs it in "
            "public. Move it with: ALTER EXTENSION vector SET SCHEMA public"
        )
    connection.commit()
    register_vector(connection)


def stride_sample(passages: list[Passage], size: int) -> list[Passage]:
    """`size` passages spread evenly through the id order, so cards and rulings come in the
    same proportion as in the whole."""
    if size < 1:
        raise ValueError(f"a sample holds at least one passage, not {size}")
    if size >= len(passages):
        return list(passages)
    step = len(passages) / size
    return [passages[int(i * step)] for i in range(size)]


def _batches(passages: list[Passage], size: int) -> Iterator[list[Passage]]:
    for start in range(0, len(passages), size):
        yield passages[start : start + size]


def _load(
    cursor: psycopg.Cursor,
    passages: list[Passage],
    embedder: Embedder,
    progress: Callable[[int, int, float], None] | None,
) -> None:
    copy = "COPY passages (passage_id, card_id, kind, text, embedding) FROM STDIN (FORMAT BINARY)"
    done, read, whole = 0, 0, sum(len(passage.text) for passage in passages)
    # The model pads the texts it reads together to the longest of them, so texts of one length
    # go together. That changes no vector, only the time. The longest go first, so the work
    # only gets quicker as it goes.
    passages = sorted(passages, key=lambda passage: (-len(passage.text), passage.passage_id))
    with cursor.copy(copy) as stream:
        stream.set_types(["text", "uuid", "text", "text", "vector"])
        for batch in _batches(passages, BATCH):
            vectors = embedder.passages(passage.text for passage in batch)
            if len(vectors) != len(batch):
                raise ValueError(f"the model gave {len(vectors)} vectors for {len(batch)} passages")
            for passage, vector in zip(batch, vectors, strict=True):
                card = uuid.UUID(passage.card_id)
                stream.write_row((passage.passage_id, card, passage.kind, passage.text, vector))
            done += len(batch)
            read += sum(len(passage.text) for passage in batch)
            if progress:
                # The share of the text, not of the passages: the longest go first, so a count
                # of passages would make the start look far slower than the rest.
                progress(done, len(passages), read / whole)


def _wait_briefly(cursor: psycopg.Cursor) -> None:
    """To the end of this transaction, give up on a lock after LOCK_WAIT, so that whoever is in
    the way is never waited for in silence."""
    cursor.execute(sql.SQL("SET LOCAL lock_timeout = {}").format(sql.Literal(LOCK_WAIT)))


def _create(cursor: psycopg.Cursor, schema: sql.Identifier, what: str) -> None:
    """Make a scratch schema. One already there by that name is never dropped: a build that dies
    leaves nothing behind, as all of it is one transaction, so it must be someone else's. `what`
    names the work that makes one of the same name, for when another is at it."""
    try:
        cursor.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
    except IN_THE_WAY as error:
        raise ValueError(f"another {what} is running; let it end first") from error
    # pgvector's type and operators live in public, so the fresh schema comes first, then it.
    cursor.execute(sql.SQL("SET LOCAL search_path TO {}, public").format(schema))
    cursor.execute(LAYOUT)


def _drop(cursor: psycopg.Cursor, schema: sql.Identifier) -> None:
    """Drop the old passages' tables, then their schema, both with RESTRICT: a view, a table or
    a foreign key added to them stops the build instead of being destroyed in silence. A column,
    an index or a right added to these two tables themselves goes with them: they are the
    build's own, made anew each time."""
    tables = sql.SQL(", ").join(sql.SQL("{}.{}").format(schema, sql.Identifier(t)) for t in TABLES)
    try:
        cursor.execute(sql.SQL("DROP TABLE IF EXISTS {} RESTRICT").format(tables))
        cursor.execute(sql.SQL("DROP SCHEMA IF EXISTS {} RESTRICT").format(schema))
    except psycopg.errors.DependentObjectsStillExist as error:
        what = "; ".join((error.diag.message_detail or str(error)).splitlines())
        raise ValueError(f"something else is built on the old search: {what}") from error


def check_way(connection: psycopg.Connection, schema: str = SCHEMA) -> None:
    """Refuse a build that couldn't be swapped in, before its minutes of embedding and not after
    them: one whose schema is someone else's, or whose old search something else is built on."""
    name = graph._checked(schema)
    there = connection.execute("SELECT 1 FROM pg_namespace WHERE nspname = %s", (name,)).fetchone()
    if there is None:
        return
    try:
        # The drop itself is tried, and undone, so the answer is PostgreSQL's own.
        with connection.transaction(force_rollback=True), connection.cursor() as cursor:
            _wait_briefly(cursor)
            if not OWN_COLUMNS <= _columns(connection, schema):
                raise ValueError(
                    f"this database already has a schema named {name}, and it isn't TopDeck's "
                    "search. Rename that schema, or set TOPDECK_DATABASE_URL to another database"
                )
            _drop(cursor, sql.Identifier(name))
    except IN_THE_WAY as error:
        raise ValueError("something is using the old search now; let it end first") from error


def _users(cursor: psycopg.Cursor, schema: str) -> list[int]:
    """The PostgreSQL processes that hold the old search's tables now. This one never does: it
    is asked only after its own try has been undone. PostgreSQL lists the whole server's, and a
    copy of a database numbers its tables alike, so the database is asked for too."""
    rows = cursor.execute(
        "SELECT DISTINCT pid FROM pg_locks WHERE granted "
        "AND database = (SELECT oid FROM pg_database WHERE datname = current_database()) "
        "AND relation IN (SELECT oid FROM pg_class WHERE relnamespace = to_regnamespace(%s)) "
        "ORDER BY pid",
        (schema,),
    )
    return [pid for (pid,) in rows]


def _swap(
    cursor: psycopg.Cursor,
    fresh: sql.Identifier,
    schema: str,
    waiting: Callable[[list[int]], None] | None,
) -> None:
    """Put the fresh schema in the old one's place. By now every passage is embedded, so this
    waits for as long as someone uses the old search. It asks for LOCK_WAIT at a time, and lets
    go in between: whoever waits for a table makes every later search wait behind it."""
    live = sql.Identifier(schema)
    said: list[int] | None = None
    while True:
        try:
            with cursor.connection.transaction():
                _drop(cursor, live)
                cursor.execute(sql.SQL("ALTER SCHEMA {} RENAME TO {}").format(fresh, live))
            return
        except IN_THE_WAY:
            # Said once, and again when others are in the way, as those it named may have ended.
            users = _users(cursor, schema)
            if waiting and (said is None or (users and users != said)):
                waiting(users)
                said = users


def build(
    connection: psycopg.Connection,
    embedder: Embedder,
    model_file: str,
    graph_schema: str = graph.SCHEMA,
    schema: str = SCHEMA,
    progress: Callable[[int, int, float], None] | None = None,
    waiting: Callable[[list[int]], None] | None = None,
    too_late: Callable[[], None] | None = None,
    ended: Callable[[dict[str, int | str] | graph.AnswerLost], None] | None = None,
) -> dict[str, int | str]:
    """Embed every passage into a fresh schema and swap it in. `model_file` is the SHA-256 of
    the model's file, recorded so a search can tell which model built the vectors. `progress`
    hears the passages done, all of them, and the share of the text read. `waiting` hears, at
    the end, which PostgreSQL processes the swap waits for, and again when they change.
    `too_late` is called when Ctrl+C comes after the new search was sent to its place. `ended`
    hears how that went, what is returned or AnswerLost, before a Ctrl+C can cut the news short."""
    check_way(connection, schema)
    passages = read_passages(connection, graph_schema)
    connection.commit()  # the graph has been read, so its next build needn't wait for this one
    fresh = sql.Identifier(graph._checked(schema) + "_build")
    built = {
        "model": embedder.model,
        "model_file": model_file,
        **{f"{kind}s": str(sum(p.kind == kind for p in passages)) for kind in KINDS},
        "texts": fingerprint(passages),
    }
    news = {**{f"{kind}s": int(built[f"{kind}s"]) for kind in KINDS}, "texts": built["texts"]}
    asked = False
    with ExitStack() as held:
        try:
            with connection.transaction(), connection.cursor() as cursor:
                _wait_briefly(cursor)
                _create(cursor, fresh, "build of the search")
                _load(cursor, passages, embedder, progress)
                with cursor.copy("COPY built (what, value) FROM STDIN") as stream:
                    for row in built.items():
                        stream.write_row(row)
                _swap(cursor, fresh, schema, waiting)
                # Only the commit is left, which takes a moment. One that is sent can't be taken
                # back, so a Ctrl+C now comes too late, and must not make a build that is done
                # look undone.
                held.enter_context(ctrl_c_held_back(too_late))
                asked = True
        except psycopg.Error as error:
            lost = graph.answer_lost(error) if asked else None
            if not lost:
                raise
            if ended:
                ended(lost)
            raise lost from error
        if ended:
            ended(news)
    return news


def time_sample(
    connection: psycopg.Connection,
    embedder: Embedder,
    size: int,
    graph_schema: str = graph.SCHEMA,
    schema: str = SCHEMA,
) -> dict[str, float | int]:
    """Embed and store `size` passages in a scratch schema, time it and measure the space it
    takes, then throw the scratch schema away. Nothing else is written. The whole build's time
    and size are these scaled by the passage count: an estimate, said as one. The size comes out
    high, as the word index packs closer the more it holds."""
    passages = read_passages(connection, graph_schema)
    connection.commit()
    sample = stride_sample(passages, size)
    scratch = sql.Identifier(graph._checked(schema) + "_sample")
    embedder.passages(["warming up"])  # the model's first load is not part of the time
    with connection.transaction(), connection.cursor() as cursor:
        _wait_briefly(cursor)
        _create(cursor, scratch, "timed sample")
        started = time.perf_counter()
        _load(cursor, sample, embedder, None)
        seconds = time.perf_counter() - started
        size_bytes = cursor.execute(
            "SELECT pg_total_relation_size(%s::regclass)", (f"{schema}_sample.passages",)
        ).fetchone()[0]
        cursor.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(scratch))
    scale = len(passages) / len(sample)
    return {
        "sample": len(sample),
        "passages": len(passages),
        "seconds": seconds,
        "bytes": size_bytes,
        "scaled_seconds": seconds * scale,
        "scaled_bytes": size_bytes * scale,
    }


NOT_BUILT = "The search isn't built yet. Build it with: topdeck search build"
CHANGED = (
    "The cards' text or the rulings in the graph have changed since the search was built. "
    "Build it again with: topdeck search build"
)


def _columns(connection: psycopg.Connection, schema: str) -> set[tuple[str, str]]:
    return set(
        connection.execute(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = %s",
            (graph._checked(schema),),
        ).fetchall()
    )


def recorded(connection: psycopg.Connection, schema: str = SCHEMA) -> dict[str, str] | None:
    """What the built search was made from, or None when this schema holds no search of ours
    that can be used."""
    if not OWN_COLUMNS | {VECTORS} <= _columns(connection, schema):
        return None
    rows = connection.execute(
        sql.SQL("SELECT what, value FROM {}.built").format(sql.Identifier(schema))
    ).fetchall()
    return dict(rows)


def not_ready(
    connection: psycopg.Connection,
    embedder: Embedder,
    model_file: str,
    graph_schema: str = graph.SCHEMA,
    schema: str = SCHEMA,
) -> str | None:
    """Why the search can't be used yet, or None when it can: the graph and the passages must
    be there, built from today's graph, by this model."""
    waiting = graph.not_ready(connection, graph_schema)
    if waiting:
        return waiting
    with briefly(connection, "search"):
        made = recorded(connection, schema)
    if made is None:
        return NOT_BUILT
    if made.get("texts") != fingerprint(read_passages(connection, graph_schema)):
        return CHANGED
    if made.get("model") != embedder.model or made.get("model_file") != model_file:
        return (
            "The search was built with another model than the one here. "
            "Build it again with: topdeck search build"
        )
    return None


def by_meaning(
    connection: psycopg.Connection, vector, limit: int = POOL, schema: str = SCHEMA
) -> list[str]:
    """Nearest passages by cosine distance. Exact: every vector is read and none is skipped,
    so the contest has no approximate misses."""
    rows = connection.execute(
        sql.SQL(
            "SELECT passage_id FROM {}.passages ORDER BY embedding <=> %s, passage_id LIMIT %s"
        ).format(sql.Identifier(schema)),
        (vector, limit),
    )
    return [row[0] for row in rows]


def by_keyword(
    connection: psycopg.Connection, question: str, limit: int = POOL, schema: str = SCHEMA
) -> list[str]:
    """Postgres full-text search, matching any of the question's words, best match first.

    plainto_tsquery has already cut the words to their stems, so its text is only cast back to
    a query. The copied search read it with to_tsquery, which cuts the stems a second time:
    "sacrifice" became "sacrif", the stem of "sacrificed", so a passage that says only
    "sacrifice" was missed."""
    rows = connection.execute(
        sql.SQL(
            """
            WITH q AS (
                SELECT replace(
                    plainto_tsquery('english', %(question)s)::text, '&', '|')::tsquery AS query
            )
            SELECT p.passage_id FROM {}.passages AS p, q
            WHERE p.words @@ q.query
            ORDER BY ts_rank_cd(p.words, q.query) DESC, p.passage_id
            LIMIT %(limit)s
            """
        ).format(sql.Identifier(schema)),
        {"question": question, "limit": limit},
    )
    return [row[0] for row in rows]


def fuse(*rankings: list[str], k: int = RRF_K) -> list[str]:
    """Reciprocal rank fusion: each list gives 1 / (k + rank) to every passage it holds."""
    scores: dict[str, float] = {}
    best: dict[str, int] = {}
    for ranking in rankings:
        for rank, passage_id in enumerate(ranking, start=1):
            scores[passage_id] = scores.get(passage_id, 0.0) + 1.0 / (k + rank)
            best[passage_id] = min(best.get(passage_id, rank), rank)
    return sorted(scores, key=lambda p: (-scores[p], best[p], p))


def search(
    connection: psycopg.Connection,
    embedder: Embedder,
    question: str,
    method: str = "hybrid",
    schema: str = SCHEMA,
) -> list[str]:
    """Rank passages for a question, best first."""
    if method == "meaning":
        return by_meaning(connection, embedder.question(question), schema=schema)
    if method == "keyword":
        return by_keyword(connection, question, schema=schema)
    if method == "hybrid":
        return fuse(
            by_meaning(connection, embedder.question(question), schema=schema),
            by_keyword(connection, question, schema=schema),
        )
    raise ValueError(f"method must be one of {METHODS}, not {method!r}")


@dataclass(frozen=True)
class Found:
    """A card the search found, and the passages that found it, best first."""

    card_id: str
    passages: tuple[str, ...]


def to_cards(
    connection: psycopg.Connection, ranked: list[str], top: int = TOP, schema: str = SCHEMA
) -> list[Found]:
    """Roll ranked passages up to cards: a card ranks where its best passage ranks. At most
    `top` cards; fewer when the passages hold fewer cards."""
    if not ranked:
        return []
    owners = dict(
        connection.execute(
            sql.SQL(
                "SELECT passage_id, card_id::text FROM {}.passages WHERE passage_id = ANY(%s)"
            ).format(sql.Identifier(schema)),
            (ranked,),
        ).fetchall()
    )
    order: list[str] = []
    hits: dict[str, list[str]] = {}
    for passage_id in ranked:
        card = owners[passage_id]
        if card not in hits:
            order.append(card)
            hits[card] = []
        hits[card].append(passage_id)
    return [Found(card, tuple(hits[card])) for card in order[:top]]


def find(
    connection: psycopg.Connection,
    embedder: Embedder,
    question: str,
    method: str = "hybrid",
    top: int = TOP,
    schema: str = SCHEMA,
) -> list[Found]:
    """Contender B's search: the top cards for a question, with the passages that found them."""
    return to_cards(connection, search(connection, embedder, question, method, schema), top, schema)
