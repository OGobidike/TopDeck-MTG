"""Contender B's search: its passages, its build, the checks before a search, and the search."""

import hashlib
import itertools
import json
import os
import signal
import sys
import threading
import time
import types
import uuid
from contextlib import contextmanager
from pathlib import Path

import psycopg
import pytest
from conftest import FakeEmbedder, Panicked, database_required, without_database
from pgvector import Vector
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from topdeck import cli, embed, graph, search
from topdeck.cli import build_search, check_search, main, search_model

try:
    import numpy as np
except ModuleNotFoundError:
    if database_required():
        pytest.fail(
            "The search tests need numpy, and it is required here: uv sync --locked --all-extras",
            pytrace=False,
        )
    pytest.skip(
        "the search tests need numpy, from the figures or search extra", allow_module_level=True
    )


def card_id(connection, schema, name):
    return connection.execute(
        sql.SQL("SELECT card_id::text FROM {}.cards WHERE name = %s").format(
            sql.Identifier(schema)
        ),
        (name,),
    ).fetchone()[0]


# The settings, copied from The Disease Division and never tuned here.


def test_the_settings_are_the_disease_divisions():
    assert embed.MODEL == "BAAI/bge-small-en-v1.5"
    assert embed.MODEL_FILE == "model_optimized.onnx"
    assert embed.DIMENSIONS == 384
    assert embed.QUESTION_PREFIX == "Represent this sentence for searching relevant passages: "
    assert (search.POOL, search.RRF_K, search.TOP) == (50, 60, 5)
    assert search.METHODS == ("meaning", "keyword", "hybrid")


def test_what_a_search_that_is_not_ready_says_to_do():
    assert search.NOT_BUILT == ("The search isn't built yet. Build it with: topdeck search build")
    assert search.CHANGED == (
        "The cards' text or the rulings in the graph have changed since the search was built. "
        "Build it again with: topdeck search build"
    )


# Passages.


def test_a_type_line_puts_each_part_in_alphabetical_order():
    assert search.type_line(["Snow", "Legendary"], ["Creature"], ["Wizard", "Elf"]) == (
        "Legendary Snow Creature — Elf Wizard"
    )
    assert search.type_line([], ["Sorcery", "Instant"], []) == "Instant Sorcery"


def test_a_cards_passage_leaves_out_what_it_lacks():
    assert search.card_text("Bolt", "{R}", "Instant", "Deal 3.", None, None) == (
        "Bolt\n{R}\nInstant\nDeal 3."
    )
    assert search.card_text("Wall", "{1}", "Creature — Wall", "", "0", "4") == (
        "Wall\n{1}\nCreature — Wall\n0/4"
    )


@pytest.mark.db
def test_the_passages_are_every_card_and_every_official_ruling(invented_graph):
    connection, schema, _ = invented_graph
    passages = search.read_passages(connection, schema)
    kinds = [passage.kind for passage in passages]
    assert kinds.count("card") == 8
    # Wizards wrote three of the four rulings; Scryfall's note is left out.
    assert sorted(p.passage_id for p in passages if p.kind == "ruling") == [
        "ruling:000001",
        "ruling:000002",
        "ruling:000004",
    ]
    assert [p.passage_id for p in passages] == sorted(p.passage_id for p in passages)
    by_id = {passage.passage_id: passage for passage in passages}
    raider = card_id(connection, schema, "Cinderpot Raider")
    assert (
        by_id[f"card:{raider}"].text
        == "Cinderpot Raider\n{R}\nCreature — Goblin Warrior\nHaste\n2/1"
    )
    lady = card_id(connection, schema, "Lady of the Frozen Vault")
    assert by_id[f"card:{lady}"].text.startswith(
        "Lady of the Frozen Vault\n{1}{G}{U}\nLegendary Snow Creature — Elf Wizard\n"
    )
    assert by_id[f"card:{lady}"].text.endswith("\n*/3")
    # Each face keeps its own type line, power and toughness, in the order they sit on the card.
    assert by_id[
        f"card:{card_id(connection, schema, 'Village Lamplighter // Lamplit Horror')}"
    ].text == (
        "Village Lamplighter\n{1}{W}\nCreature — Human Scout\n"
        "At the beginning of your upkeep, transform Village Lamplighter.\n1/2\n"
        "//\nLamplit Horror\nCreature — Horror\nMenace\n4/3"
    )
    assert by_id[f"card:{card_id(connection, schema, 'Kindle // Quench')}"].text == (
        "Kindle\n{R}\nInstant\nKindle deals 2 damage to any target.\n"
        "//\nQuench\n{1}{U}\nSorcery\nDraw two cards."
    )
    elder = card_id(connection, schema, "Mossback Elder")
    assert by_id["ruling:000001"] == search.Passage(
        "ruling:000001",
        elder,
        "ruling",
        "Mossback Elder\nAn invented ruling, written for the tests.",
    )


@pytest.mark.db
def test_the_faces_come_in_the_order_they_sit_on_the_card(invented_graph):
    connection, schema, _ = invented_graph
    before = search.read_passages(connection, schema)
    # Written again back to front, so the order they are stored in can't pass for it.
    for position in (1, 0):
        connection.execute(
            sql.SQL("UPDATE {} SET name = name WHERE position = %s").format(
                sql.Identifier(schema, "faces")
            ),
            (position,),
        )
    assert search.read_passages(connection, schema) == before
    connection.rollback()


# For a connection that would wait for this very test: it fails after five seconds, and not after
# the longer time every other connection has.
SOON = "-c statement_timeout=5s"


@pytest.mark.db
def test_no_test_waits_for_ever_on_the_database(database_url):
    with psycopg.connect(database_url) as connection:
        for limit in ("statement_timeout", "idle_in_transaction_session_timeout"):
            assert connection.execute(f"SHOW {limit}").fetchone() == ("20s",)


def wait_until_blocked(url, pid):
    """Whether the PostgreSQL process `pid` came to wait for another within five seconds."""
    with psycopg.connect(url, autocommit=True) as watcher:
        for _ in range(500):
            query = "SELECT cardinality(pg_blocking_pids(%s)) > 0"
            if watcher.execute(query, (pid,)).fetchone()[0]:
                return True
            time.sleep(0.01)
    return False


@pytest.mark.db
def test_reading_the_graph_and_building_it_again_never_wait_for_each_other(
    invented_graph, database_url
):
    # A build of the graph drops its tables in the order of graph.TABLES. A reading that took
    # them in another order could hold one the build wants while it waits for one the build has.
    connection, schema, _ = invented_graph
    connection.commit()
    middle = graph.TABLES.index("cards") + 1
    read = []

    def take(other, tables):
        names = sql.SQL(", ").join(sql.Identifier(schema, table) for table in tables)
        other.execute(sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE").format(names))

    with psycopg.connect(database_url) as other:
        other.execute("SET LOCAL lock_timeout = '3s'")
        take(other, graph.TABLES[:middle])
        reader = threading.Thread(
            target=lambda: read.extend(search.read_passages(connection, schema))
        )
        reader.start()
        try:
            assert wait_until_blocked(database_url, connection.info.backend_pid)
            take(other, graph.TABLES[middle:])
        finally:
            other.rollback()
            reader.join(10)
    assert len(read) == 11


@pytest.mark.db
def test_a_graph_that_is_being_changed_is_never_waited_for_in_silence(
    invented_graph, search_schema, database_url, monkeypatch
):
    connection, schema, _ = invented_graph
    search.prepare(connection)
    # A reading that would wait for ever fails too, but with PostgreSQL's own words for it.
    connection.execute("SET statement_timeout = '5s'")
    connection.commit()
    monkeypatch.setattr(search, "LOCK_WAIT", "50ms")
    model = Watching()
    with psycopg.connect(database_url) as other:
        other.execute(
            sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE").format(
                sql.Identifier(schema, "rulings")
            )
        )
        for attempt in (
            lambda: search.build(connection, model, "f" * 64, schema, search_schema),
            lambda: search.time_sample(connection, model, 4, schema, search_schema),
        ):
            with pytest.raises(ValueError) as refused:
                attempt()
            assert str(refused.value) == (
                "something is changing the graph now, such as a build of it; let it end first"
            )
            connection.rollback()
    assert model.texts == []


@pytest.mark.db
def test_passages_are_read_only_from_a_plain_schema_name(invented_graph):
    connection, _, _ = invented_graph
    with pytest.raises(ValueError, match="not a plain schema name"):
        search.read_passages(connection, "cards; DROP TABLE cards")


@pytest.mark.db
def test_a_graph_with_no_cards_is_refused_not_built_as_an_empty_search(
    invented_graph, search_schema
):
    connection, schema, _ = invented_graph
    search.prepare(connection)
    tables = connection.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = %s", (schema,)
    ).fetchall()
    connection.execute(
        sql.SQL("TRUNCATE {}").format(
            sql.SQL(", ").join(sql.Identifier(schema, table) for (table,) in tables)
        )
    )
    connection.commit()
    for attempt in (
        lambda: search.build(connection, FakeEmbedder(), "f" * 64, schema, search_schema),
        lambda: search.time_sample(connection, FakeEmbedder(), 4, schema, search_schema),
    ):
        with pytest.raises(ValueError, match="holds no cards"):
            attempt()
    connection.rollback()
    assert search_schema not in schemas(connection)


def test_the_fingerprint_changes_with_any_part_of_any_passage():
    one = search.Passage("card:a", "a", "card", "Bolt")
    other = search.Passage("card:b", "a", "card", "Bolt")
    changed = [
        [one],
        [other],
        [search.Passage("card:a", "b", "card", "Bolt")],
        [search.Passage("card:a", "a", "ruling", "Bolt")],
        [search.Passage("card:a", "a", "card", "Bolt.")],
        [one, other],
        [other, one],
    ]
    assert len({search.fingerprint(passages) for passages in changed}) == len(changed)
    assert search.fingerprint([one]) == search.fingerprint(iter([one]))


def test_a_sample_is_spread_through_the_passages():
    passages = [search.Passage(f"card:{i:02d}", "a", "card", str(i)) for i in range(10)]
    assert [p.text for p in search.stride_sample(passages, 5)] == ["0", "2", "4", "6", "8"]
    assert search.stride_sample(passages, 50) == passages
    for size in (0, -3):
        with pytest.raises(ValueError) as refused:
            search.stride_sample(passages, size)
        assert str(refused.value) == f"a sample holds at least one passage, not {size}"


# pgvector's place.


@pytest.fixture
def spare_database(database_url):
    """A throwaway database, for what needs a database with nothing in it yet."""
    name = f"test_{uuid.uuid4().hex[:16]}"
    with psycopg.connect(database_url, autocommit=True) as connection:
        try:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        except psycopg.errors.InsufficientPrivilege:
            without_database("Making a throwaway database needs the CREATEDB right.")
    yield make_conninfo(**{**conninfo_to_dict(database_url), "dbname": name})
    with psycopg.connect(database_url, autocommit=True) as connection:
        connection.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
        )


def extension_schema(connection):
    found = connection.execute(
        "SELECT extnamespace::regnamespace::text FROM pg_extension WHERE extname = 'vector'"
    ).fetchone()
    return found[0] if found else None


@pytest.mark.db
def test_pgvector_goes_to_public_even_when_a_schema_is_named_after_the_user(spare_database):
    # The graph's schema and its user are both called topdeck on the project's database, and
    # the search path starts with the user's own schema when there is one.
    with psycopg.connect(spare_database) as connection:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(connection.info.user)))
        connection.commit()
        search.prepare(connection)
        assert extension_schema(connection) == "public"
        search.prepare(connection)  # a second time changes nothing
        assert extension_schema(connection) == "public"
        vector = np.arange(3, dtype=np.float32)
        back = connection.execute("SELECT %s::vector", (vector,)).fetchone()[0]
        # Taught the type, the driver hands back a vector, never its text.
        assert isinstance(back, Vector) and np.array_equal(back.to_numpy(), vector)


@pytest.mark.db
@pytest.mark.parametrize("seen", [False, True])
def test_two_commands_may_switch_pgvector_on_at_the_same_moment(spare_database, monkeypatch, seen):
    look = search._pgvectors_schema
    looks = []

    def looked(connection):
        # The other command's work, still open or just done, isn't there at the first look.
        looks.append(None if not looks else look(connection))
        return looks[-1]

    monkeypatch.setattr(search, "_pgvectors_schema", looked)
    with psycopg.connect(spare_database) as first, psycopg.connect(spare_database) as second:
        first.execute("CREATE EXTENSION vector WITH SCHEMA public")
        ends = threading.Timer(0 if seen else 0.3, first.commit)
        ends.start()
        if seen:
            ends.join()
        try:
            search.prepare(second)
        finally:
            ends.join()
        assert looks == [None, "public"]
        assert isinstance(second.execute("SELECT '[1]'::vector").fetchone()[0], Vector)


@pytest.mark.db
def test_switching_pgvector_on_never_waits_in_silence(spare_database, monkeypatch):
    monkeypatch.setattr(search, "LOCK_WAIT", "50ms")
    with psycopg.connect(spare_database) as first, psycopg.connect(spare_database) as second:
        first.execute("CREATE EXTENSION vector WITH SCHEMA public")  # and it isn't done yet
        ends = threading.Timer(10, first.rollback)  # so a wait without a limit still ends
        ends.start()
        try:
            with pytest.raises(ValueError) as refused:
                search.prepare(second)
        finally:
            ends.cancel()
        assert str(refused.value) == (
            "switching pgvector on waits for something else that is changing this database now; "
            "let it end first"
        )


@pytest.mark.db
def test_a_type_of_ones_own_called_vector_is_never_taken_for_pgvector(spare_database):
    with psycopg.connect(spare_database) as connection:
        connection.execute("CREATE TYPE public.vector AS (x float8, y float8)")
        connection.commit()
        with pytest.raises(psycopg.errors.DuplicateObject, match='type "vector" already exists'):
            search.prepare(connection)


@pytest.mark.db
def test_pgvector_elsewhere_is_refused_with_the_way_to_move_it(spare_database):
    with psycopg.connect(spare_database, autocommit=True) as connection:
        connection.execute("CREATE SCHEMA elsewhere")
        connection.execute("CREATE EXTENSION vector WITH SCHEMA elsewhere")
        with pytest.raises(ValueError, match="in the schema elsewhere") as refused:
            search.prepare(connection)
        assert "ALTER EXTENSION vector SET SCHEMA public" in str(refused.value)


# The build.


@pytest.fixture
def built(invented_graph, search_schema):
    """The invented graph with its search built by the stand-in model."""
    connection, schema, _ = invented_graph
    search.prepare(connection)
    made = search.build(connection, FakeEmbedder(), "f" * 64, schema, search_schema)
    connection.commit()
    return connection, schema, search_schema, made


def schemas(connection):
    return {row[0] for row in connection.execute("SELECT nspname FROM pg_namespace")}


@pytest.mark.db
def test_a_build_stores_every_passage_with_its_vector(built):
    connection, schema, search_schema, made = built
    passages = search.read_passages(connection, schema)
    assert made == {"cards": 8, "rulings": 3, "texts": search.fingerprint(passages)}
    assert search.recorded(connection, search_schema) == {
        "model": "fake-words-384",
        "model_file": "f" * 64,
        "cards": "8",
        "rulings": "3",
        "texts": search.fingerprint(passages),
    }
    stored = dict(
        connection.execute(
            sql.SQL("SELECT passage_id, embedding FROM {}.passages").format(
                sql.Identifier(search_schema)
            )
        ).fetchall()
    )
    assert set(stored) == {passage.passage_id for passage in passages}
    expected = FakeEmbedder().passages(passage.text for passage in passages)
    for passage, vector in zip(passages, expected, strict=True):
        # A real round trip: the vector comes back as a vector, not as text, and unchanged.
        assert isinstance(stored[passage.passage_id], Vector)
        assert np.allclose(stored[passage.passage_id].to_numpy(), vector)


@pytest.mark.db
def test_building_twice_leaves_one_copy(built):
    connection, schema, search_schema, _ = built
    search.build(connection, FakeEmbedder(), "f" * 64, schema, search_schema)
    connection.commit()
    count = connection.execute(
        sql.SQL("SELECT count(*) FROM {}.passages").format(sql.Identifier(search_schema))
    ).fetchone()[0]
    assert count == 11
    assert search_schema + "_build" not in schemas(connection)


@pytest.mark.db
def test_a_build_leaves_the_connection_as_it_found_it(built):
    connection, schema, search_schema, _ = built

    def settings():
        return [
            connection.execute(f"SHOW {name}").fetchone()[0]
            for name in ("search_path", "lock_timeout")
        ]

    before = settings()
    search.build(connection, FakeEmbedder(), "f" * 64, schema, search_schema)
    search.time_sample(connection, FakeEmbedder(), 4, schema, search_schema)
    connection.commit()
    assert settings() == before


@pytest.mark.db
def test_every_vector_is_read_as_no_index_shortens_the_search_by_meaning(built):
    connection, _, search_schema, _ = built
    indexes = connection.execute(
        "SELECT indexname FROM pg_indexes WHERE schemaname = %s", (search_schema,)
    ).fetchall()
    assert {name for (name,) in indexes} == {"built_pkey", "passages_pkey", "passages_words"}


class Watching(FakeEmbedder):
    """The stand-in, remembering every text it was given, and calling `then` each time."""

    def __init__(self, then=lambda: None, file=None):
        super().__init__(file)
        self.texts = []
        self.then = then

    def passages(self, texts):
        texts = list(texts)
        self.texts += texts
        self.then()
        return super().passages(texts)


@pytest.mark.db
def test_the_model_reads_the_longest_passages_first(invented_graph, search_schema):
    connection, schema, _ = invented_graph
    search.prepare(connection)
    model = Watching()
    search.build(connection, model, "f" * 64, schema, search_schema)
    lengths = [len(text) for text in model.texts]
    assert len(lengths) == 11 and len(set(lengths)) > 5
    assert lengths == sorted(lengths, reverse=True)
    # Passages reach the model as they are: the question's prefix is for questions alone.
    texts = {passage.text for passage in search.read_passages(connection, schema)}
    assert set(model.texts) == texts


@pytest.mark.db
def test_the_sample_is_taken_from_all_through_the_passages(invented_graph, search_schema):
    connection, schema, _ = invented_graph
    search.prepare(connection)
    passages = search.read_passages(connection, schema)
    assert [passage.kind for passage in passages] == ["card"] * 8 + ["ruling"] * 3
    model = Watching()
    search.time_sample(connection, model, 4, schema, search_schema)
    assert model.texts[0] == "warming up"
    assert sorted(model.texts[1:]) == sorted(passages[at].text for at in (0, 2, 5, 8))


@pytest.mark.db
def test_the_graph_is_free_while_the_passages_are_embedded(
    invented_graph, search_schema, database_url
):
    # A build takes many minutes. A graph build must be able to swap its schema meanwhile.
    connection, schema, _ = invented_graph
    search.prepare(connection)
    taken = []

    def take_the_graph():
        with psycopg.connect(database_url) as other:
            other.execute(
                sql.SQL("LOCK TABLE {}.cards IN ACCESS EXCLUSIVE MODE NOWAIT").format(
                    sql.Identifier(schema)
                )
            )
            taken.append(True)
            other.rollback()

    search.build(connection, Watching(take_the_graph), "f" * 64, schema, search_schema)
    search.time_sample(connection, Watching(take_the_graph), 4, schema, search_schema)
    assert len(taken) == 3  # the build's one batch, the warm-up and the sample's


@pytest.mark.db
def test_a_build_says_how_far_it_is_by_the_text_it_has_read(
    invented_graph, search_schema, monkeypatch
):
    connection, schema, _ = invented_graph
    search.prepare(connection)
    monkeypatch.setattr(search, "BATCH", 4)
    said = []
    search.build(
        connection,
        FakeEmbedder(),
        "f" * 64,
        schema,
        search_schema,
        progress=lambda *so_far: said.append(so_far),
    )
    lengths = sorted((len(p.text) for p in search.read_passages(connection, schema)), reverse=True)
    whole = sum(lengths)
    assert said == [(done, 11, sum(lengths[:done]) / whole) for done in (4, 8, 11)]
    # The longest go first, so the share of the text runs ahead of the share of the passages.
    assert said[0][2] > 4 / 11 and said[-1][2] == 1


@pytest.mark.db
@pytest.mark.parametrize("scratch", ["_build", "_sample"])
def test_a_schema_that_has_the_scratch_schemas_name_is_never_dropped(
    invented_graph, search_schema, scratch
):
    # A build is one transaction, so one that dies leaves nothing: this must be someone else's.
    connection, schema, _ = invented_graph
    search.prepare(connection)
    notes = sql.Identifier(search_schema + scratch, "my_notes")
    connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(search_schema + scratch)))
    connection.execute(sql.SQL("CREATE TABLE {} (note text)").format(notes))
    connection.commit()
    model = Watching()
    with pytest.raises(psycopg.errors.DuplicateSchema):
        if scratch == "_build":
            search.build(connection, model, "f" * 64, schema, search_schema)
        else:
            search.time_sample(connection, model, 4, schema, search_schema)
    connection.rollback()
    assert connection.execute(sql.SQL("SELECT count(*) FROM {}").format(notes)).fetchone() == (0,)
    assert set(model.texts) <= {"warming up"}


@pytest.mark.db
@pytest.mark.parametrize("lacking", ["what", "value", "passage_id", "words"])
def test_a_schema_that_is_not_the_searchs_is_refused_before_any_embedding(
    invented_graph, search_schema, lacking
):
    # Someone's own schema may hold tables of the same names, so their columns are looked at too,
    # and one that is missing is enough.
    connection, schema, _ = invented_graph
    search.prepare(connection)
    connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(search_schema)))
    for table, columns in {"built": ("what", "value"), "passages": ("passage_id", "words")}.items():
        connection.execute(
            sql.SQL("CREATE TABLE {} ({} text, {} text)").format(
                sql.Identifier(search_schema, table),
                *(sql.Identifier("note" if name == lacking else name) for name in columns),
            )
        )
    connection.commit()
    model = Watching()
    with pytest.raises(ValueError) as refused:
        search.build(connection, model, "f" * 64, schema, search_schema)
    connection.rollback()
    assert str(refused.value) == (
        f"this database already has a schema named {search_schema}, and it isn't TopDeck's "
        "search. Rename that schema, or set TOPDECK_DATABASE_URL to another database"
    )
    assert model.texts == []
    for table in ("built", "passages"):
        theirs = sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(search_schema, table))
        assert connection.execute(theirs).fetchone() == (0,)


class ShortModel(FakeEmbedder):
    """A model that loses a vector: the build must stop, not store a passage without one."""

    model = "short"

    def passages(self, texts):
        return super().passages(texts)[:-1]


@pytest.mark.db
def test_a_failed_build_leaves_the_old_search_standing(built):
    connection, schema, search_schema, _ = built
    with pytest.raises(ValueError, match="gave 10 vectors for 11 passages"):
        search.build(connection, ShortModel(), "0" * 64, schema, search_schema)
    connection.rollback()
    assert search.recorded(connection, search_schema)["model"] == "fake-words-384"
    assert search_schema + "_build" not in schemas(connection)


@pytest.mark.db
def test_a_build_never_destroys_what_depends_on_the_old_search(built):
    connection, schema, search_schema, _ = built
    connection.execute(
        sql.SQL("CREATE VIEW {}.peek AS SELECT passage_id FROM {}.passages").format(
            sql.Identifier(schema), sql.Identifier(search_schema)
        )
    )
    connection.commit()
    # Found out before the embedding, and the message names what stands in the way.
    model = Watching()
    with pytest.raises(ValueError, match=r"built on the old search: view .*peek depends on table"):
        search.build(connection, model, "f" * 64, schema, search_schema)
    connection.rollback()
    assert model.texts == []
    assert search.recorded(connection, search_schema) is not None


@pytest.mark.db
def test_what_is_built_on_the_old_search_during_a_build_is_kept_too(built, database_url):
    connection, schema, search_schema, _ = built

    def take_a_peek():
        with psycopg.connect(database_url) as other:
            other.execute(
                sql.SQL("CREATE VIEW {}.peek AS SELECT passage_id FROM {}.passages").format(
                    sql.Identifier(schema), sql.Identifier(search_schema)
                )
            )

    with pytest.raises(ValueError, match=r"built on the old search: view .*peek depends on"):
        search.build(connection, Watching(take_a_peek), "f" * 64, schema, search_schema)
    connection.rollback()
    peek = sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(schema, "peek"))
    assert connection.execute(peek).fetchone() == (11,)


@pytest.mark.db
def test_a_build_never_destroys_a_table_added_beside_the_old_search(built):
    connection, schema, search_schema, _ = built
    notes = sql.Identifier(search_schema, "my_notes")
    connection.execute(sql.SQL("CREATE TABLE {} (note text)").format(notes))
    connection.commit()
    model = Watching()
    with pytest.raises(ValueError, match=r"built on the old search: table .*my_notes depends on"):
        search.build(connection, model, "f" * 64, schema, search_schema)
    connection.rollback()
    assert model.texts == []
    assert connection.execute(sql.SQL("SELECT count(*) FROM {}").format(notes)).fetchone() == (0,)
    assert search.recorded(connection, search_schema) is not None


@pytest.mark.db
@pytest.mark.parametrize("mode", ["ACCESS SHARE", "ACCESS EXCLUSIVE"])
def test_a_build_does_not_wait_without_end_for_whoever_is_using_the_old_search(
    built, database_url, monkeypatch, mode
):
    # A search holds the one lock, and another build at its swap holds the other.
    connection, schema, search_schema, _ = built
    # A build that would wait for ever fails too, but with PostgreSQL's own words for it.
    connection.execute("SET statement_timeout = '5s'")
    connection.commit()
    monkeypatch.setattr(search, "LOCK_WAIT", "50ms")
    model = Watching()
    with psycopg.connect(database_url) as other:
        other.execute(
            sql.SQL("LOCK TABLE {} IN {} MODE").format(
                sql.Identifier(search_schema, "built"), sql.SQL(mode)
            )
        )
        with pytest.raises(ValueError, match="something is using the old search now"):
            search.build(connection, model, "f" * 64, schema, search_schema)
        connection.rollback()
    assert model.texts == []


def test_a_build_waits_three_seconds_before_it_says_so():
    assert search.LOCK_WAIT == "3s"


@pytest.mark.db
def test_a_build_that_meets_a_deadlock_at_its_start_says_what_is_in_its_way(
    built, database_url, monkeypatch
):
    # Someone has read the passages, and asks for what they were built from once the build's own
    # try holds that and waits for the passages: neither could ever go on.
    connection, schema, search_schema, _ = built
    monkeypatch.setattr(search, "LOCK_WAIT", "30s")  # so only the deadlock can end its wait
    builder, model, found = connection.info.backend_pid, Watching(), []
    with psycopg.connect(database_url, options=SOON) as other:
        search.by_keyword(other, "haste", schema=search_schema)

        def ask():
            blocked = wait_until_blocked(database_url, builder)
            found.append((blocked, search.recorded(other, search_schema)["model_file"]))

        asking = threading.Thread(target=ask)
        asking.start()
        with pytest.raises(ValueError, match="something is using the old search now"):
            search.build(connection, model, "0" * 64, schema, search_schema)
        connection.rollback()
        asking.join(10)
    assert found == [(True, "f" * 64)] and model.texts == []


@pytest.mark.db
def test_a_build_that_meets_a_deadlock_at_its_end_lets_go_and_tries_again(
    built, database_url, monkeypatch
):
    # Someone reads the passages, and then asks what they were built from: the other way round
    # from a search. The build's minutes of work must not be lost to that.
    connection, schema, search_schema, _ = built
    monkeypatch.setattr(search, "LOCK_WAIT", "30s")  # so only the deadlock can end its wait
    builder = connection.info.backend_pid
    reading, found, heard = threading.Event(), [], []

    def look():
        # Each side looks for a deadlock once, a second after it began to wait. The build began
        # first, so it is the one that finds it and is stopped.
        with psycopg.connect(database_url) as other:
            search.by_keyword(other, "haste", schema=search_schema)
            reading.set()
            blocked = wait_until_blocked(database_url, builder)
            found.append((blocked, search.recorded(other, search_schema)["model_file"]))

    looking = threading.Thread(target=look)

    def start_looking():
        looking.start()
        assert reading.wait(10)

    made = search.build(
        connection,
        Watching(start_looking),
        "0" * 64,
        schema,
        search_schema,
        waiting=heard.append,
    )
    connection.commit()
    looking.join(10)
    assert made["cards"] == 8 and len(heard) == 1
    assert found == [(True, "f" * 64)]  # whoever was reading finished with the old search
    assert search.recorded(connection, search_schema)["model_file"] == "0" * 64


@pytest.mark.db
def test_a_second_build_stops_while_the_first_is_running(
    invented_graph, search_schema, database_url, monkeypatch
):
    connection, schema, _ = invented_graph
    search.prepare(connection)
    monkeypatch.setattr(search, "LOCK_WAIT", "50ms")
    second = Watching()
    refused = []

    def build_again():
        with psycopg.connect(database_url, options=SOON) as other:
            search.prepare(other)
            with pytest.raises(ValueError, match="another build of the search is running"):
                search.build(other, second, "f" * 64, schema, search_schema)
            refused.append(True)

    made = search.build(connection, Watching(build_again), "f" * 64, schema, search_schema)
    assert refused == [True] and second.texts == []
    assert made["cards"] == 8  # and the first carries on to its end


@pytest.mark.db
def test_a_second_timed_sample_stops_while_the_first_is_running(
    invented_graph, search_schema, database_url, monkeypatch
):
    connection, schema, _ = invented_graph
    search.prepare(connection)
    monkeypatch.setattr(search, "LOCK_WAIT", "50ms")
    refused = []

    class First(FakeEmbedder):
        def passages(self, texts):
            texts = list(texts)
            if texts != ["warming up"]:
                with psycopg.connect(database_url, options=SOON) as other:
                    search.prepare(other)
                    with pytest.raises(ValueError, match="another timed sample is running"):
                        search.time_sample(other, FakeEmbedder(), 4, schema, search_schema)
                refused.append(True)
            return super().passages(texts)

    assert search.time_sample(connection, First(), 4, schema, search_schema)["sample"] == 4
    assert refused == [True]


@pytest.mark.db
def test_a_build_and_a_search_never_wait_for_each_other(built, database_url):
    # A search reads `built`, then `passages`. A build that took them the other way round would
    # hold the one while the search holds the other, until PostgreSQL stops one of the two after
    # a second. The build would only try again, so this search gives up sooner than that.
    connection, schema, search_schema, _ = built
    builder = connection.info.backend_pid
    reading, found = threading.Event(), []

    def look():
        with psycopg.connect(database_url) as other:
            search.recorded(other, search_schema)
            reading.set()
            waiting = wait_until_blocked(database_url, builder)
            time.sleep(0.2)
            other.execute("SET LOCAL lock_timeout = '500ms'")
            found.append((waiting, search.by_keyword(other, "haste", schema=search_schema)))

    searching = threading.Thread(target=look)

    def start_looking():
        searching.start()
        assert reading.wait(10)

    made = search.build(connection, Watching(start_looking), "f" * 64, schema, search_schema)
    connection.commit()
    searching.join(10)
    assert made["cards"] == 8
    raider = card_id(connection, schema, "Cinderpot Raider")
    assert found == [(True, [f"card:{raider}"])]


@pytest.mark.db
def test_a_build_that_waits_at_its_end_says_so_once_and_lets_others_search(
    built, database_url, monkeypatch
):
    connection, schema, search_schema, _ = built
    connection.commit()
    monkeypatch.setattr(search, "LOCK_WAIT", "50ms")
    other = psycopg.connect(database_url)
    late = threading.Timer(5, other.close)  # so a build that never says a word still ends
    heard, found = [], []

    def start_searching():
        search.recorded(other, search_schema)  # its transaction stays open
        late.start()

    def waiting(users):
        heard.append(users)
        # The build has let go of its place, so a new search finds the old one free.
        with psycopg.connect(database_url) as third:
            third.execute("SET LOCAL lock_timeout = '1s'")
            found.append(search.recorded(third, search_schema)["model"])
        threading.Timer(0.4, other.close).start()  # several tries of the build later

    pid = other.info.backend_pid
    try:
        made = search.build(
            connection,
            Watching(start_searching),
            "0" * 64,
            schema,
            search_schema,
            waiting=waiting,
        )
    finally:
        late.cancel()
        other.close()
    assert heard == [[pid]] and found == ["fake-words-384"]
    assert made["cards"] == 8
    assert search.recorded(connection, search_schema)["model_file"] == "0" * 64


@pytest.mark.db
def test_a_build_names_whoever_is_in_its_way_now(built, database_url, monkeypatch):
    connection, schema, search_schema, _ = built
    connection.commit()
    monkeypatch.setattr(search, "LOCK_WAIT", "50ms")
    first, second = psycopg.connect(database_url), psycopg.connect(database_url)
    heard = []

    def both_end():
        first.close()
        second.close()

    def waiting(users):
        heard.append(users)
        if len(heard) == 1:  # the one it named ends, and another has begun
            search.recorded(second, search_schema)
            first.close()
        else:
            second.close()

    pids = [first.info.backend_pid, second.info.backend_pid]
    model = Watching(lambda: search.recorded(first, search_schema))
    late = threading.Timer(5, both_end)  # so a build that doesn't name them both still ends
    late.start()
    try:
        search.build(connection, model, "0" * 64, schema, search_schema, waiting=waiting)
    finally:
        late.cancel()
        both_end()
    assert heard == [[pid] for pid in pids]
    assert search.recorded(connection, search_schema)["model_file"] == "0" * 64


@pytest.mark.db
@pytest.mark.parametrize(
    ("there", "named"),
    [
        ([[7], [7], [], [7], [7, 8], [8]], [[7], [7, 8], [8]]),
        # Nobody can be named, but the build waits all the same.
        ([[], []], [[]]),
    ],
)
def test_a_wait_is_said_once_for_each_change_of_who_is_in_the_way(
    built, database_url, monkeypatch, there, named
):
    connection, schema, search_schema, _ = built
    connection.commit()
    other = psycopg.connect(database_url)
    left = list(there)

    def users(cursor, schema):
        if len(left) == 1:
            other.close()  # the next try finds the way free
        return left.pop(0)

    monkeypatch.setattr(search, "LOCK_WAIT", "50ms")
    monkeypatch.setattr(search, "_users", users)
    heard = []
    model = Watching(lambda: search.recorded(other, search_schema))
    try:
        search.build(connection, model, "0" * 64, schema, search_schema, waiting=heard.append)
    finally:
        other.close()
    assert heard == named and not left


@pytest.mark.db
def test_a_search_that_is_being_changed_is_never_waited_for_in_silence(
    built, database_url, monkeypatch
):
    connection, _, search_schema, _ = built
    connection.execute("SET statement_timeout = '5s'")
    connection.commit()
    monkeypatch.setattr(search, "LOCK_WAIT", "50ms")
    with psycopg.connect(database_url) as other:
        other.execute(
            sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE").format(
                sql.Identifier(search_schema, "passages")
            )
        )
        with pytest.raises(ValueError) as refused:
            search.hold(connection, search_schema)
        assert str(refused.value) == (
            "something is changing the search now, such as a build of it; let it end first"
        )


@pytest.mark.db
@pytest.mark.parametrize("table", search.TABLES)
def test_a_check_says_so_when_the_search_is_being_changed(
    built, database_url, fake_model, tuning_files, monkeypatch, capsys, table
):
    _, schema, search_schema, _ = built
    golden_file, written = tuning_files
    assert build_search(None, database_url, schema, search_schema, fake_model) == 0
    monkeypatch.setattr(search, "LOCK_WAIT", "50ms")
    connect = graph.connect

    def connect_for_five_seconds(url):
        connection = connect(url)
        connection.execute("SET statement_timeout = '5s'")
        connection.commit()
        return connection

    monkeypatch.setattr(graph, "connect", connect_for_five_seconds)
    with psycopg.connect(database_url) as other:
        other.execute(
            sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE").format(
                sql.Identifier(search_schema, table)
            )
        )
        code = check_search(
            golden_file.with_name("search.json"),
            True,
            url=database_url,
            graph_schema=schema,
            schema=search_schema,
            make=fake_model,
            golden=golden_file,
            written_path=written,
        )
    assert code == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "The free numbers could not be worked out: something is changing the search now, "
        "such as a build of it; let it end first"
    )


@pytest.mark.db
def test_a_wait_never_names_a_process_that_uses_another_database(database_url, spare_database):
    # PostgreSQL lists the whole server's, and a copy of a database numbers its tables as the
    # first one does. So does every database for the tables PostgreSQL itself keeps.
    with (
        psycopg.connect(database_url) as here,
        psycopg.connect(spare_database) as elsewhere,
        psycopg.connect(database_url) as asking,
    ):
        for reader in (here, elsewhere):
            reader.execute("SELECT count(*) FROM pg_catalog.pg_enum")
        named = search._users(asking.cursor(), "pg_catalog")
        assert here.info.backend_pid in named
        assert elsewhere.info.backend_pid not in named


@pytest.mark.db
def test_a_wait_never_names_a_process_that_only_waits_in_line(built, database_url):
    connection, _, search_schema, _ = built
    connection.commit()
    table = sql.Identifier(search_schema, "built")
    with (
        psycopg.connect(database_url) as reader,
        psycopg.connect(database_url, options=SOON) as next_in_line,
    ):
        search.recorded(reader, search_schema)
        asking = threading.Thread(
            target=lambda: next_in_line.execute(
                sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE").format(table)
            )
        )
        asking.start()
        waits = wait_until_blocked(database_url, next_in_line.info.backend_pid)
        named = search._users(connection.cursor(), search_schema)
        reader.rollback()
        asking.join(10)
        next_in_line.rollback()
        assert waits and named == [reader.info.backend_pid]


@pytest.mark.db
def test_a_search_that_lost_its_vectors_is_built_again(built):
    # As one does when pgvector is dropped with everything that needs it.
    connection, schema, search_schema, _ = built
    connection.execute(
        sql.SQL("ALTER TABLE {} DROP COLUMN embedding").format(
            sql.Identifier(search_schema, "passages")
        )
    )
    connection.commit()
    model = FakeEmbedder()
    assert search.not_ready(connection, model, "f" * 64, schema, search_schema) == search.NOT_BUILT
    search.build(connection, model, "f" * 64, schema, search_schema)
    assert search.not_ready(connection, model, "f" * 64, schema, search_schema) is None


@pytest.mark.db
def test_the_samples_time_is_the_embedding_and_not_the_models_first_load(
    invented_graph, search_schema, monkeypatch
):
    connection, schema, _ = invented_graph
    search.prepare(connection)
    clock = [100.0]
    monkeypatch.setattr(search.time, "perf_counter", lambda: clock[0])

    class Slow(FakeEmbedder):
        def passages(self, texts):
            texts = list(texts)
            clock[0] += 1000 if texts == ["warming up"] else 2 * len(texts)
            return super().passages(texts)

    timed = search.time_sample(connection, Slow(), 4, schema, search_schema)
    assert (timed["seconds"], timed["scaled_seconds"]) == (8, 22)  # 4 passages, then all 11


@pytest.mark.db
def test_a_timed_sample_keeps_nothing(invented_graph, search_schema):
    connection, schema, _ = invented_graph
    search.prepare(connection)
    timed = search.time_sample(connection, FakeEmbedder(), 4, schema, search_schema)
    connection.commit()
    assert (timed["sample"], timed["passages"]) == (4, 11)
    assert timed["scaled_bytes"] == timed["bytes"] * 11 / 4
    assert not {search_schema, search_schema + "_sample"} & schemas(connection)


@pytest.mark.db
def test_a_samples_size_counts_its_indexes_and_all_its_text(built):
    # What the whole takes: the rows, the text kept beside them, and both indexes.
    connection, schema, search_schema, _ = built
    # PostgreSQL keeps a long text beside the rows, unless it packs small enough to stay.
    connection.execute(
        sql.SQL(
            "UPDATE {} SET text = text || (SELECT string_agg(md5(n::text), ' ') "
            "FROM generate_series(1, 120) AS n)"
        ).format(sql.Identifier(schema, "rulings"))
    )
    search.build(connection, FakeEmbedder(), "f" * 64, schema, search_schema)
    timed = search.time_sample(connection, FakeEmbedder(), 11, schema, search_schema)
    rows, beside, indexes = connection.execute(
        "SELECT pg_relation_size(oid), pg_relation_size(reltoastrelid), pg_indexes_size(oid) "
        "FROM pg_class WHERE oid = %s::regclass",
        (f"{search_schema}.passages",),
    ).fetchone()
    assert min(rows, beside, indexes) > 0
    assert timed["bytes"] >= rows + beside + indexes


# The checks before a search.


@pytest.mark.db
def test_a_search_is_refused_until_it_is_built(invented_graph, search_schema):
    connection, schema, _ = invented_graph
    search.prepare(connection)
    assert search.recorded(connection, search_schema) is None
    model = FakeEmbedder()
    assert search.not_ready(connection, model, "f" * 64, schema, search_schema) == search.NOT_BUILT
    # One of its two tables is not a search.
    connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(search_schema)))
    connection.execute(
        sql.SQL("CREATE TABLE {} (what text, value text)").format(
            sql.Identifier(search_schema, "built")
        )
    )
    assert search.not_ready(connection, model, "f" * 64, schema, search_schema) == search.NOT_BUILT
    missing = "test_no_graph_here"
    assert search.not_ready(connection, model, "f" * 64, missing, search_schema) == graph.NOT_BUILT


@pytest.mark.db
def test_a_search_is_refused_on_a_changed_graph_or_another_model(built):
    connection, schema, search_schema, _ = built
    model = FakeEmbedder()
    assert search.not_ready(connection, model, "f" * 64, schema, search_schema) is None
    another = (
        "The search was built with another model than the one here. "
        "Build it again with: topdeck search build"
    )
    for other, file in ((model, "0" * 64), (ShortModel(), "f" * 64)):
        assert search.not_ready(connection, other, file, schema, search_schema) == another
    connection.execute(
        sql.SQL("UPDATE {}.rulings SET text = text || ' Changed.' WHERE ruling_id = 4").format(
            sql.Identifier(schema)
        )
    )
    assert search.not_ready(connection, model, "f" * 64, schema, search_schema) == search.CHANGED
    connection.rollback()
    # A change to Scryfall's note changes nothing the search holds.
    connection.execute(
        sql.SQL("UPDATE {}.rulings SET text = text || ' Changed.' WHERE ruling_id = 3").format(
            sql.Identifier(schema)
        )
    )
    assert search.not_ready(connection, model, "f" * 64, schema, search_schema) is None
    connection.rollback()


# The search.


def test_fusion_adds_each_lists_reciprocal_ranks():
    # a: 1/61 + 1/62; c: 1/63 + 1/61; b: 1/62.
    assert search.fuse(["a", "b", "c"], ["c", "a"]) == ["a", "c", "b"]
    # A tie goes to the better single rank, then to the id, so the order never wobbles. With
    # k at nought, b's two second places (1/2 + 1/2) tie the two first places.
    assert search.fuse(["y"], ["x"]) == ["x", "y"]
    assert search.fuse(["a", "b"], ["c", "b"], k=0) == ["a", "c", "b"]
    assert search.fuse(["p", "q"], ["r", "s"], k=60) == ["p", "r", "q", "s"]
    # First and third, and third and first: both have a first place, so the id settles it.
    assert search.fuse(["p", "m", "q"], ["q", "n", "p"]) == ["p", "q", "m", "n"]
    # With 60, fifth in both lists (2/65) beats first in one (1/61). A small k would turn it round.
    assert search.fuse(["a", "b", "c", "d", "x"], ["e", "f", "g", "h", "x"])[:2] == ["x", "a"]
    assert search.fuse() == []


@pytest.mark.db
def test_keyword_search_finds_the_words_and_nothing_else(built):
    connection, schema, search_schema, _ = built
    raider = card_id(connection, schema, "Cinderpot Raider")
    assert search.by_keyword(connection, "haste", schema=search_schema) == [f"card:{raider}"]
    assert search.by_keyword(connection, "zzzz", schema=search_schema) == []
    # Any one of the words is enough, and a question of nothing but small words finds nothing.
    assert search.by_keyword(connection, "zzzz haste", schema=search_schema) == [f"card:{raider}"]
    assert search.by_keyword(connection, "what is the", schema=search_schema) == []


def add_words(connection, search_schema, passage, words):
    connection.execute(
        sql.SQL("UPDATE {}.passages SET text = text || %s WHERE passage_id = %s").format(
            sql.Identifier(search_schema)
        ),
        (f" {words}", passage),
    )


@pytest.mark.db
@pytest.mark.parametrize(
    "word", ["sacrifice", "choose", "regenerate", "proliferate", "artificer", "curse", "horse"]
)
def test_a_word_is_cut_to_its_stem_once(built, word):
    # Cut twice, "sacrifice" asked for "sacrif", the stem of "sacrificed", and missed every
    # passage that says only "sacrifice". The words are the game's own.
    connection, _, search_schema, _ = built
    add_words(connection, search_schema, "ruling:000004", word)
    found = search.by_keyword(connection, f"Which cards say {word}?", schema=search_schema)
    assert "ruling:000004" in found
    connection.rollback()


@pytest.mark.db
def test_keyword_search_puts_the_best_match_first_and_stops_at_its_limit(built):
    connection, _, search_schema, _ = built
    for passage, times in (("ruling:000001", 1), ("ruling:000002", 3), ("ruling:000004", 2)):
        add_words(connection, search_schema, passage, "zeppelin " * times)
    ranked = ["ruling:000002", "ruling:000004", "ruling:000001"]
    assert search.by_keyword(connection, "zeppelin", schema=search_schema) == ranked
    assert search.by_keyword(connection, "zeppelin", limit=2, schema=search_schema) == ranked[:2]
    connection.rollback()


@pytest.mark.db
def test_keyword_search_ranks_by_every_match_as_the_copied_search_does(built):
    # ts_rank_cd counts each match, so one word three times beats two words once each. Its
    # neighbour, ts_rank, would put them the other way round.
    connection, _, search_schema, _ = built
    add_words(connection, search_schema, "ruling:000001", "zeppelin balloon")
    add_words(connection, search_schema, "ruling:000002", "zeppelin zeppelin zeppelin")
    found = search.by_keyword(connection, "zeppelin balloon", schema=search_schema)
    assert found == ["ruling:000002", "ruling:000001"]
    connection.rollback()


@pytest.mark.db
def test_each_list_is_cut_at_fifty_before_the_two_are_joined(built):
    connection, _, search_schema, _ = built
    connection.execute(
        sql.SQL(
            "INSERT INTO {0} (passage_id, card_id, kind, text, embedding) "
            "SELECT 'ruling:9' || lpad(n::text, 5, '0'), card_id, kind, 'zeppelin', embedding "
            "FROM {0}, generate_series(1, 60) AS n WHERE passage_id = 'ruling:000004'"
        ).format(sql.Identifier(search_schema, "passages"))
    )
    model, question = FakeEmbedder(), "zeppelin ruling"
    meaning = search.by_meaning(connection, model.question(question), 50, search_schema)
    keyword = search.by_keyword(connection, question, 50, search_schema)
    assert len(meaning) == len(keyword) == 50
    each = {
        method: search.search(connection, model, question, method, search_schema)
        for method in search.METHODS
    }
    assert each == {
        "meaning": meaning,
        "keyword": keyword,
        "hybrid": search.fuse(meaning, keyword, k=60),
    }
    connection.rollback()


@pytest.mark.db
def test_passages_that_tie_come_in_the_order_of_their_ids(built):
    connection, _, search_schema, _ = built
    passages = sql.Identifier(search_schema, "passages")
    ids = [
        row[0] for row in connection.execute(sql.SQL("SELECT passage_id FROM {}").format(passages))
    ]
    # Written again in the opposite order, so the order they are stored in can't pass for it.
    for passage in sorted(ids, reverse=True):
        connection.execute(
            sql.SQL(
                "UPDATE {} SET text = 'the same words', embedding = %s WHERE passage_id = %s"
            ).format(passages),
            (FakeEmbedder().question("the same words"), passage),
        )
    vector = FakeEmbedder().question("words")
    assert search.by_meaning(connection, vector, schema=search_schema) == sorted(ids)
    assert search.by_keyword(connection, "words", schema=search_schema) == sorted(ids)
    connection.rollback()


@pytest.mark.db
def test_meaning_search_ranks_every_passage_closest_first(built):
    connection, schema, search_schema, _ = built
    raider = card_id(connection, schema, "Cinderpot Raider")
    found = search.search(connection, FakeEmbedder(), "zzzz Cinderpot", "meaning", search_schema)
    assert len(found) == 11 and found[0] == f"card:{raider}"
    assert (
        search.by_meaning(
            connection, FakeEmbedder().question("Cinderpot"), limit=3, schema=search_schema
        )[0]
        == f"card:{raider}"
    )


@pytest.mark.db
@pytest.mark.parametrize("length", [10, 0.1])
def test_meaning_is_the_angle_between_two_vectors_whatever_their_length(built, length):
    connection, schema, search_schema, _ = built
    asked = FakeEmbedder().question("cinderpot")
    # The raider points the same way as the question, and the elder 45 degrees away from it. A
    # measure that counted length would put the elder first when the raider's vector is very
    # long, or when it is very short.
    vectors = {
        "Cinderpot Raider": asked * length,
        "Mossback Elder": asked + FakeEmbedder().question("elsewhere"),
    }
    for name, vector in vectors.items():
        connection.execute(
            sql.SQL("UPDATE {} SET embedding = %s WHERE passage_id = %s").format(
                sql.Identifier(search_schema, "passages")
            ),
            (vector, f"card:{card_id(connection, schema, name)}"),
        )
    found = search.by_meaning(connection, asked, schema=search_schema)
    assert found[:2] == [f"card:{card_id(connection, schema, name)}" for name in vectors]
    connection.rollback()


@pytest.mark.db
@pytest.mark.parametrize(("method", "asked"), [("meaning", 1), ("keyword", 0), ("hybrid", 1)])
def test_a_question_is_embedded_as_a_question(built, method, asked):
    # Only a question carries BGE's prefix, so one read as a passage would lose it unseen.
    connection, _, search_schema, _ = built
    questions = []

    class Asked(FakeEmbedder):
        def question(self, text):
            questions.append(text)
            return super().question(text)

        def passages(self, texts):
            raise AssertionError("a question was embedded as a passage")

    search.search(connection, Asked(), "which card has haste?", method, search_schema)
    assert questions == ["which card has haste?"] * asked


@pytest.mark.db
def test_hybrid_search_fuses_both_lists(built):
    connection, _, search_schema, _ = built
    model = FakeEmbedder()
    question = "an invented ruling for the haste raider"
    meaning = search.by_meaning(connection, model.question(question), schema=search_schema)
    keyword = search.by_keyword(connection, question, schema=search_schema)
    assert search.search(connection, model, question, "hybrid", search_schema) == search.fuse(
        meaning, keyword
    )


@pytest.mark.db
def test_an_unknown_method_is_refused(built):
    connection, _, search_schema, _ = built
    with pytest.raises(ValueError) as refused:
        search.search(connection, FakeEmbedder(), "haste", "grep", search_schema)
    assert str(refused.value) == (
        "method must be one of ('meaning', 'keyword', 'hybrid'), not 'grep'"
    )


@pytest.mark.db
def test_passages_roll_up_to_cards_at_their_best_passages_rank(built):
    connection, schema, search_schema, _ = built
    elder = card_id(connection, schema, "Mossback Elder")
    lamplighter = card_id(connection, schema, "Village Lamplighter // Lamplit Horror")
    raider = card_id(connection, schema, "Cinderpot Raider")
    ranked = ["ruling:000002", f"card:{raider}", "ruling:000001", "ruling:000004"]
    assert search.to_cards(connection, ranked, schema=search_schema) == [
        search.Found(elder, ("ruling:000002", "ruling:000001")),
        search.Found(raider, (f"card:{raider}",)),
        search.Found(lamplighter, ("ruling:000004",)),
    ]
    assert [f.card_id for f in search.to_cards(connection, ranked, 2, search_schema)] == [
        elder,
        raider,
    ]
    assert search.to_cards(connection, [], schema=search_schema) == []


@pytest.mark.db
def test_find_hands_on_at_most_five_cards(built):
    connection, _, search_schema, _ = built
    found = search.find(connection, FakeEmbedder(), "creature", "meaning", schema=search_schema)
    assert len(found) == search.TOP
    assert len({f.card_id for f in found}) == search.TOP


@pytest.mark.db
def test_find_fuses_both_lists_unless_told_otherwise(built):
    connection, _, search_schema, _ = built
    question = "an invented ruling for the haste raider"
    each = {
        method: search.find(connection, FakeEmbedder(), question, method, schema=search_schema)
        for method in search.METHODS
    }
    assert each["hybrid"] not in (each["meaning"], each["keyword"])
    found = search.find(connection, FakeEmbedder(), question, schema=search_schema)
    assert found == each["hybrid"]


# The model: never downloaded unasked.


STAND_INS = {
    name: f"a stand-in for {name}".encode() for name in (*embed.OTHER_FILES, embed.MODEL_FILE)
}


class Recorder:
    """A stand-in for FastEmbed's TextEmbedding: it remembers how it was asked, and acts as a
    cache that holds nothing. A download puts a few bytes in `folder` for each of the model's
    files, but for those in `spoilt`: other bytes, or None for a file that isn't there."""

    asked: list[dict] = []
    folder: Path
    spoilt: dict[str, bytes | None] = {}
    breaks: Exception | None = None
    no_folder: OSError | None = None

    def __init__(self, model, **options):
        Recorder.asked.append({"model": model, **options})
        if Recorder.no_folder:
            raise Recorder.no_folder
        if options.get("local_files_only"):
            raise ValueError(f"Could not load model {model} from any source.")
        self.loaded = 0
        self.model = types.SimpleNamespace(
            _model_dir=str(Recorder.folder), load_onnx_model=self.load
        )
        Recorder.folder.mkdir(parents=True, exist_ok=True)
        for name, content in {**STAND_INS, **Recorder.spoilt}.items():
            if content is not None:
                (Recorder.folder / name).write_bytes(content)
        self.read = []

    def load(self):
        if Recorder.breaks:
            raise Recorder.breaks
        self.loaded += 1

    def embed(self, texts, **options):
        self.read.append((texts, options))
        return iter([[0.0] * embed.DIMENSIONS for _ in texts])


class Logger:
    """loguru's switch for one library's lines, remembering every turn of it."""

    def __init__(self):
        self.turns = []

    def disable(self, name):
        self.turns.append(("off", name))

    def enable(self, name):
        self.turns.append(("on", name))


@pytest.fixture
def fake_fastembed(monkeypatch, tmp_path):
    Recorder.asked = []
    monkeypatch.setattr(
        Recorder, "folder", tmp_path / "cache" / "models--a--model" / "snapshots" / "abc", False
    )
    pins = {name: hashlib.sha256(content).hexdigest() for name, content in STAND_INS.items()}
    monkeypatch.setattr(embed, "MODEL_SHA256", pins.pop(embed.MODEL_FILE))
    monkeypatch.setattr(embed, "OTHER_FILES", pins)
    logger = Logger()
    monkeypatch.setitem(sys.modules, "fastembed", types.SimpleNamespace(TextEmbedding=Recorder))
    monkeypatch.setitem(sys.modules, "loguru", types.SimpleNamespace(logger=logger))
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", str(tmp_path / "cache"))
    return logger


def test_the_model_is_kept_in_the_cache_both_projects_share(monkeypatch, tmp_path):
    monkeypatch.delenv("FASTEMBED_CACHE_PATH", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert embed.cache_dir() == str(tmp_path / ".cache" / "fastembed")
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", "/elsewhere")
    assert embed.cache_dir() == "/elsewhere"
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", "")  # set to nothing isn't the folder it is run from
    assert embed.cache_dir() == str(tmp_path / ".cache" / "fastembed")


def test_the_models_fingerprint_is_over_the_whole_file(tmp_path):
    # Read a piece at a time, a million bytes and more each: the last piece counts as well.
    whole = b"a" * (3 << 20) + b"the end"
    model = tmp_path / "model.onnx"
    model.write_bytes(whole)
    assert embed.fingerprint(model) == hashlib.sha256(whole).hexdigest()


def test_the_model_is_read_from_the_cache_only(fake_fastembed, tmp_path):
    with pytest.raises(embed.ModelNotCached) as refused:
        embed.FastEmbedder().file()
    assert str(refused.value) == (
        f"The embedding model isn't in {tmp_path / 'cache'}. "
        "See its size and download it with: topdeck search model --yes"
    )
    assert Recorder.asked == [
        {
            "model": embed.MODEL,
            "cache_dir": str(tmp_path / "cache"),
            "local_files_only": True,
            "lazy_load": True,
        }
    ]
    # A cache-only miss would log two errors first; the message above says what to do. The
    # lines come back on at once, so a download that fails after it can say why.
    assert fake_fastembed.turns == [("off", "fastembed"), ("on", "fastembed")]


def test_the_download_is_asked_for_only_when_agreed(fake_fastembed):
    model = embed.FastEmbedder(download=True)
    assert model.file().name == embed.MODEL_FILE
    assert Recorder.asked[-1]["local_files_only"] is False
    assert ("off", "fastembed") not in fake_fastembed.turns
    assert model._load().loaded == 1  # once, however often it is used


def test_the_pinned_model_is_the_one_the_free_numbers_were_made_with(root):
    record = json.loads((root / "results/search.json").read_text(encoding="utf-8"))
    assert record["model_file_sha256"] == embed.MODEL_SHA256
    # What cuts a text into tokens changes its vector as surely as the weights do.
    assert record["other_files_sha256"] == embed.OTHER_FILES
    assert set(embed.OTHER_FILES) == {
        "config.json",
        "special_tokens_map.json",
        "tokenizer.json",
        "tokenizer_config.json",
    }


@pytest.mark.parametrize(
    ("kept", "own"),
    [
        ("cache/models--a--model/snapshots/abc", "cache/models--a--model"),
        ("cache/bge-small-en-v1.5", "cache/bge-small-en-v1.5"),
    ],
)
@pytest.mark.parametrize("name", STAND_INS)
@pytest.mark.parametrize("content", [b"another version", None])
def test_a_model_that_is_not_the_pinned_one_is_refused_and_its_own_folder_named(
    fake_fastembed, monkeypatch, tmp_path, kept, own, name, content
):
    # Never the cache itself, or the folder around it: other projects keep their models there.
    monkeypatch.setattr(Recorder, "folder", tmp_path / kept)
    monkeypatch.setattr(Recorder, "spoilt", {name: content})
    monkeypatch.setattr(Recorder, "breaks", AssertionError("it was loaded"))
    said = f"its {name} is missing"
    if content is not None:
        found, pinned = (hashlib.sha256(b).hexdigest() for b in (content, STAND_INS[name]))
        said = f"its {name} has the SHA-256 {found}, not the pinned {pinned}"
    model = embed.FastEmbedder(download=True)
    for _ in range(2):  # and it stays refused when it is asked for again
        with pytest.raises(embed.ModelRefused) as refused:
            model.passages(["a card"])
        assert str(refused.value).startswith(
            f"The embedding model in {tmp_path / own} can't be used: {said}. Delete that folder"
        )
        changed = "the model has changed on Hugging Face" in str(refused.value)
        assert changed is (content is not None)


def test_a_file_of_the_model_that_cannot_be_read_is_refused_by_name(
    fake_fastembed, monkeypatch, tmp_path
):
    monkeypatch.setattr(Recorder, "spoilt", {"tokenizer.json": None})
    (Recorder.folder / "tokenizer.json").mkdir(parents=True)
    with pytest.raises(embed.ModelRefused, match=r"its tokenizer\.json can't be read \(Is a dir"):
        embed.FastEmbedder(download=True).file()


def test_a_whole_model_that_will_not_load_is_not_blamed_on_its_files(fake_fastembed, monkeypatch):
    monkeypatch.setattr(Recorder, "breaks", RuntimeError("no memory left\nat line 3"))
    with pytest.raises(embed.ModelNotReady) as refused:
        embed.FastEmbedder(download=True).file()
    assert str(refused.value) == (
        f"The embedding model in {Recorder.folder} is whole, but it can't be loaded: no memory left"
    )


OWN = "models--Qdrant--bge-small-en-v1.5-onnx-Q"


@pytest.mark.parametrize("command", [["search", "model"], ["search", "model", "--yes"]])
@pytest.mark.parametrize(
    ("error", "said"),
    [
        (FileExistsError(17, "File exists", "cache"), "File exists (cache)"),
        (OSError("no room for it\nat line 3"), "no room for it"),
    ],
)
def test_a_cache_folder_that_cannot_be_used_is_named(
    fake_fastembed, monkeypatch, capsys, tmp_path, command, error, said
):
    monkeypatch.setattr(Recorder, "no_folder", error)
    assert main(command) == 1
    assert capsys.readouterr().out.strip() == (
        f"The folder for the embedding model, {tmp_path / 'cache'}, can't be used: "
        f"{said}. FASTEMBED_CACHE_PATH can name another."
    )


@pytest.mark.parametrize("command", [["search", "model"], ["search", "model", "--yes"]])
@pytest.mark.parametrize("closed", ["files_metadata.json", "refs/main"])
def test_a_copy_this_user_may_not_open_is_named_and_never_to_be_deleted(
    fake_fastembed, monkeypatch, capsys, tmp_path, command, closed
):
    # FastEmbed only says that it can't load the model. Another user's copy may well be whole.
    copy = tmp_path / "cache" / OWN
    (copy / "refs").mkdir(parents=True)
    for name in ("files_metadata.json", "refs/main"):
        (copy / name).write_text("{}", encoding="utf-8")
    shut, look = copy / closed, Path.open

    def opened(path, *args, **kwargs):
        if path == shut:
            raise PermissionError(13, "Permission denied", str(path))
        return look(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", opened)
    assert main(command) == 1
    assert capsys.readouterr().out.strip() == (
        f"The folder for the embedding model, {tmp_path / 'cache'}, can't be used: "
        f"Permission denied ({shut}). FASTEMBED_CACHE_PATH can name another."
    )


@pytest.mark.parametrize("command", [["search", "model"], ["search", "model", "--yes"]])
@pytest.mark.parametrize("closed", ["cache", f"cache/{OWN}/snapshots", f"cache/{OWN}/refs"])
def test_a_folder_this_user_may_not_open_is_never_said_to_be_empty(
    fake_fastembed, monkeypatch, capsys, tmp_path, command, closed
):
    # The list beside `snapshots` is what a download that ended well leaves.
    listed = tmp_path / "cache" / OWN / "files_metadata.json"
    (listed.parent / "snapshots").mkdir(parents=True)
    (listed.parent / "refs").mkdir()
    listed.write_text("{}", encoding="utf-8")

    def shut(look):
        def looked(path):
            if Path(path) == tmp_path / closed:
                raise PermissionError(13, "Permission denied", str(path))
            return look(path)

        return looked

    for look in ("listdir", "scandir"):
        monkeypatch.setattr(os, look, shut(getattr(os, look)))
    assert main(command) == 1
    assert capsys.readouterr().out.strip() == (
        f"The folder for the embedding model, {tmp_path / 'cache'}, can't be used: "
        f"Permission denied ({tmp_path / closed}). FASTEMBED_CACHE_PATH can name another."
    )


def test_a_file_this_user_may_not_read_is_named_and_never_to_be_deleted(
    fake_fastembed, monkeypatch, tmp_path
):
    def fingerprint(path):
        raise PermissionError(13, "Permission denied", str(path))

    monkeypatch.setattr(embed, "fingerprint", fingerprint)
    with pytest.raises(embed.ModelNotReady) as refused:
        embed.FastEmbedder(download=True).file()
    shut = Recorder.folder / next(iter(embed.OTHER_FILES))
    assert str(refused.value) == (
        f"The folder for the embedding model, {tmp_path / 'cache'}, can't be used: "
        f"Permission denied ({shut}). FASTEMBED_CACHE_PATH can name another."
    )


@pytest.mark.parametrize(
    ("left", "damaged"),
    [
        (f"{OWN}/snapshots/abc/{embed.MODEL_FILE}", True),
        (f"{OWN.lower()}/snapshots/abc/{embed.MODEL_FILE}", True),
        (f"{OWN}/files_metadata.json", True),
        # A download that was cut off, which carries on when it is asked for again.
        (f"{OWN}/blobs/51f1bd.incomplete", False),
        (f"{OWN}/snapshots/abc/tokenizer.json", False),
        # Another project's model, whose weights have the same name.
        (f"models--Qdrant--bge-base-en-v1.5-onnx-Q/snapshots/abc/{embed.MODEL_FILE}", False),
    ],
)
def test_a_damaged_copy_is_never_said_to_be_missing(
    fake_fastembed, capsys, tmp_path, left, damaged
):
    file = tmp_path / "cache" / left
    file.parent.mkdir(parents=True)
    file.write_bytes(b"cut sh")
    assert main(["search", "model"]) == int(damaged)
    printed = capsys.readouterr().out
    folder = tmp_path / "cache" / left.split("/")[0]
    refusal = (
        f"The embedding model in {folder} can't be used: a file of it is missing or damaged. "
        "Delete that folder, then run topdeck search model --yes to download it again."
    )
    assert (printed.strip() == refusal) is damaged
    assert ("Run it again with --yes to fetch it." in printed) is not damaged


@pytest.mark.parametrize("finished", [False, True])
def test_a_link_that_leads_nowhere_is_a_file_that_is_missing(
    fake_fastembed, capsys, tmp_path, finished
):
    # The cache keeps the files as blobs and links each version to them, and a blob can be deleted
    # on its own. That is no folder this user may not open.
    folder = tmp_path / "cache" / OWN
    weights = folder / "snapshots" / "abc" / embed.MODEL_FILE
    weights.parent.mkdir(parents=True)
    weights.symlink_to(folder / "blobs" / "51f1bd")
    if finished:
        (folder / "files_metadata.json").write_bytes(b"{}")
    assert main(["search", "model"]) == int(finished)
    printed = capsys.readouterr().out
    assert ("a file of it is missing or damaged. Delete that folder" in printed) is finished
    assert ("Run it again with --yes to fetch it." in printed) is not finished


def test_a_cache_that_is_itself_called_snapshots_is_never_the_folder_to_delete(
    fake_fastembed, monkeypatch, capsys, tmp_path
):
    # The model's own folder holds one called snapshots too, and the way back to it must not
    # lead out of the cache.
    cache = tmp_path / "snapshots"
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", str(cache))
    (cache / OWN).mkdir(parents=True)
    (cache / OWN / "files_metadata.json").write_bytes(b"{}")
    assert main(["search", "model"]) == 1
    assert f"The embedding model in {cache / OWN} can't be used" in capsys.readouterr().out


@pytest.mark.parametrize("error", [ValueError, OSError])
def test_a_download_that_fails_says_why_and_never_that_the_model_is_missing(
    fake_fastembed, monkeypatch, error
):
    def no_source(model, **options):
        raise error(f"Could not load model {model} from any source.")

    monkeypatch.setattr(sys.modules["fastembed"], "TextEmbedding", no_source)
    with pytest.raises(error, match="from any source"):
        embed.FastEmbedder(download=True).file()


def test_only_a_question_carries_the_prefix(fake_fastembed):
    model = embed.FastEmbedder(download=True)
    vectors = [
        *model.passages(text for text in ("a card", "a ruling")),
        model.question("which card?"),
    ]
    assert [vector.dtype for vector in vectors] == [np.float32] * 3
    assert model._load().read == [
        (["a card", "a ruling"], {"batch_size": 16}),
        (
            ["Represent this sentence for searching relevant passages: which card?"],
            {"batch_size": 16},
        ),
    ]


@pytest.mark.parametrize("ask", [lambda model: model.passages(["a"]), lambda m: m.question("a")])
def test_a_model_that_stops_while_it_reads_says_why(fake_fastembed, monkeypatch, ask):
    def embed_none(self, texts, **options):
        yield from ()
        raise RuntimeError("Failed to allocate memory\nat line 3")

    monkeypatch.setattr(Recorder, "embed", embed_none)
    with pytest.raises(embed.ModelNotReady) as stopped:
        ask(embed.FastEmbedder(download=True))
    assert str(stopped.value) == (
        "The embedding model stopped while it was reading: Failed to allocate memory"
    )


def test_without_the_search_extra_the_model_says_how_to_get_it(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "fastembed", None)
    with pytest.raises(embed.SearchNotInstalled, match="uv sync --locked --all-extras"):
        embed.FastEmbedder().file()
    for command in (["search", "model"], ["search", "model", "--yes"]):
        assert main(command) == 1
        assert capsys.readouterr().out.strip() == (
            "The search needs FastEmbed, from the search extra. "
            "Install every extra with: uv sync --locked --all-extras"
        )


@pytest.mark.parametrize(
    ("start", "why"),
    [
        (
            "raise ImportError('libgomp.so.1: cannot open it\\nmore')",
            "libgomp.so.1: cannot open it",
        ),
        ("import a_part_that_is_not_here", "No module named 'a_part_that_is_not_here'"),
    ],
)
def test_an_installed_fastembed_that_will_not_start_says_why(
    monkeypatch, capsys, tmp_path, start, why
):
    (tmp_path / "fastembed.py").write_text(start, encoding="utf-8")
    monkeypatch.syspath_prepend(tmp_path)
    monkeypatch.delitem(sys.modules, "fastembed", raising=False)
    assert main(["search", "model"]) == 1
    assert capsys.readouterr().out.strip() == (
        f"FastEmbed is installed, but it can't be loaded: {why}"
    )


@pytest.fixture
def ctrl_c():
    """Presses Ctrl+C, heard as in a terminal: a suite that a script starts in the background is
    deaf to it."""
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    yield lambda: signal.raise_signal(signal.SIGINT)
    signal.signal(signal.SIGINT, before)


def test_ctrl_c_while_fastembed_is_imported_never_calls_it_broken(
    ctrl_c, monkeypatch, capsys, tmp_path
):
    # A compiled part of it that is stopped halfway raises an ImportError of its own.
    (tmp_path / "fastembed.py").write_text(
        "import signal\n"
        "try:\n"
        "    signal.raise_signal(signal.SIGINT)\n"
        "except KeyboardInterrupt:\n"
        "    raise ImportError('initialization failed')\n"
        "TextEmbedding = None\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(tmp_path)
    monkeypatch.setitem(sys.modules, "fastembed", None)  # so what this test imports goes with it
    del sys.modules["fastembed"]
    monkeypatch.setitem(sys.modules, "loguru", types.SimpleNamespace(logger=Logger()))
    assert stopped(main, ["search", "model"]) == cli.INTERRUPTED
    assert capsys.readouterr().out.strip() == "Stopped. Nothing was downloaded."


def test_ctrl_c_is_heard_again_once_the_block_it_waits_for_has_ended(ctrl_c):
    for _ in range(2):
        with embed.ctrl_c_held_back() as pressed:
            assert pressed == []
            ctrl_c()
            assert pressed == [True]
        with pytest.raises(KeyboardInterrupt):
            ctrl_c()
    with pytest.raises(ZeroDivisionError), embed.ctrl_c_held_back():
        raise ZeroDivisionError
    with pytest.raises(KeyboardInterrupt):
        ctrl_c()


def test_a_press_that_is_held_back_is_answered_at_once(ctrl_c):
    # The block may never end: the database may have stopped answering.
    said = []
    with embed.ctrl_c_held_back(lambda: said.append("too late")) as pressed:
        assert said == []
        ctrl_c()
        assert said == ["too late"]
        ctrl_c()
        assert said == ["too late"]
    assert said == ["too late"] and pressed == [True, True]


def test_a_command_that_ignores_ctrl_c_goes_on_ignoring_it(ctrl_c):
    # As one that a script starts in the background does.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    with embed.ctrl_c_held_back() as pressed:
        ctrl_c()
    ctrl_c()
    assert pressed == []


def test_off_the_main_thread_nothing_is_held_back(ctrl_c):
    # Python lets no other thread say what Ctrl+C does. The fixture makes Ctrl+C heard here, so it
    # is the thread that decides, and not a suite that is deaf to it.
    held = []

    def hold():
        with embed.ctrl_c_held_back() as pressed:
            held.append(pressed)

    thread = threading.Thread(target=hold)
    thread.start()
    thread.join()
    assert held == [[]]


def test_the_command_line_loads_without_numpy():
    import subprocess

    code = (
        "import sys; sys.modules['numpy'] = None; "
        "from topdeck.cli import main; "
        "import contextlib, io; out = io.StringIO()\n"
        "with contextlib.redirect_stdout(out):\n"
        "    try: main(['--help'])\n"
        "    except SystemExit as stop: assert stop.code == 0\n"
        "assert 'search' in out.getvalue()"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_what_the_driver_logs_is_not_printed_over_what_a_command_says(tmp_path):
    import subprocess

    code = (
        "import logging; from topdeck.cli import main; main(['ground']); "
        "logging.getLogger('psycopg').warning('error ignored in rollback')"
    )
    ran = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True)
    assert ran.returncode == 0 and "Traceback" not in ran.stderr
    assert ran.stderr == ""


def test_a_real_cache_miss_reaches_no_network(monkeypatch, tmp_path):
    pytest.importorskip("fastembed", reason="runs where the search extra is installed")
    reached = []

    def record(*args, **kwargs):
        reached.append(args)
        raise OSError("a cache-only load tried the network")

    monkeypatch.setattr("socket.socket.connect", record)
    monkeypatch.setattr("socket.getaddrinfo", record)
    # A machine set to work offline would pass this whatever the code asked for. FastEmbed reads
    # the setting itself, and Hugging Face's library read it when it was loaded.
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.setattr("huggingface_hub.constants.HF_HUB_OFFLINE", False)
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", str(tmp_path))
    with pytest.raises(embed.ModelNotCached):
        embed.FastEmbedder().file()
    assert reached == []


# The commands.


@pytest.mark.parametrize(
    ("typed", "command", "given"),
    [
        (["model"], "search_model", (False,)),
        (["model", "--yes"], "search_model", (True,)),
        (["build"], "build_search", (None,)),
        (["build", "--sample"], "build_search", (1000,)),
        (["build", "--sample", "40"], "build_search", (40,)),
        (["check"], "check_search", (Path("results/search.json"), False)),
        (["check", "--write"], "check_search", (Path("results/search.json"), True)),
    ],
)
def test_each_command_does_what_was_typed_and_no_more(monkeypatch, typed, command, given):
    called = []
    for name in ("search_model", "build_search", "check_search"):
        monkeypatch.setattr(cli, name, lambda *args, name=name: called.append((name, args)) or 7)
    assert main(["search", *typed]) == 7
    assert called == [(command, given)]


class NotCached:
    """A make() for a machine without the model: a download is recorded, never made."""

    def __init__(self, fake_model, fails=None):
        self.downloads = 0
        self.fake_model = fake_model
        self.fails = fails

    def __call__(self, download=False):
        if not download:
            raise embed.ModelNotCached("not cached")
        self.downloads += 1
        if self.fails:
            raise self.fails
        return self.fake_model(download=True)


def test_the_model_command_says_the_size_and_downloads_nothing_without_a_yes(fake_model, capsys):
    make = NotCached(fake_model)
    assert search_model(False, make) == 0
    assert capsys.readouterr().out.strip().splitlines() == [
        f"The embedding model, {embed.MODEL}, is not in {embed.cache_dir()}.",
        "It is about 67 MB, from Hugging Face, and stays in that folder for every project that "
        "uses it.",
        "",
        "Nothing was downloaded. Run it again with --yes to fetch it.",
    ]
    assert make.downloads == 0


def test_the_model_command_downloads_with_a_yes_and_shows_the_fingerprint(fake_model, capsys):
    make = NotCached(fake_model)
    assert search_model(True, make) == 0
    printed = capsys.readouterr().out
    assert make.downloads == 1
    digest = hashlib.sha256(fake_model.model_file.read_bytes()).hexdigest()
    assert printed.strip().splitlines()[-2:] == [
        f"  SHA-256 {digest}, as pinned",
        f"The embedding model, {embed.MODEL}, is downloaded.",
    ]


@pytest.mark.parametrize("error", [OSError, ValueError, RuntimeError])
def test_the_model_command_explains_a_failed_download(fake_model, capsys, error):
    # Hugging Face's download client raises a RuntimeError when its site can't be reached.
    assert search_model(True, NotCached(fake_model, fails=error("the site said no"))) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "The model was not downloaded: the site said no"
    )


def stopped(command, *args, **kwargs):
    """A command stopped with Ctrl+C. An interrupt that came out of it would stop the whole test
    run, and say nothing of which command let it out."""
    try:
        return command(*args, **kwargs)
    except KeyboardInterrupt:
        return "Ctrl+C came out as a traceback"


def test_a_download_stopped_by_hand_says_so(fake_model, capsys):
    make = NotCached(fake_model, fails=KeyboardInterrupt())
    assert stopped(search_model, True, make) == cli.INTERRUPTED == 130
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "Stopped. The model was not downloaded."
    )


@pytest.mark.db
def test_the_check_command_says_postgresqls_own_reason_in_one_line(
    built, database_url, fake_model, tuning_files, tmp_path, capsys
):
    _, schema, search_schema, _ = built
    golden_file, written = tuning_files
    assert build_search(None, database_url, schema, search_schema, fake_model) == 0

    class Short(FakeEmbedder):
        def question(self, text):
            return super().question(text)[:3]

    results = tmp_path / "search.json"
    code = check_search(
        results,
        True,
        url=database_url,
        graph_schema=schema,
        schema=search_schema,
        make=lambda download=False: Short(fake_model.model_file),
        golden=golden_file,
        written_path=written,
    )
    assert code == 1 and not results.exists()
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "The free numbers could not be worked out: different vector dimensions 384 and 3"
    )


def loading_is_stopped(download=False):
    raise KeyboardInterrupt


def test_a_look_at_the_model_stopped_by_hand_says_so(capsys):
    assert stopped(search_model, True, loading_is_stopped) == cli.INTERRUPTED
    assert capsys.readouterr().out.strip() == "Stopped. Nothing was downloaded."


def test_the_model_command_on_a_cached_model_downloads_nothing(fake_model, capsys):
    assert search_model(True, fake_model) == 0
    assert fake_model.calls == [False]
    path = fake_model.model_file
    assert capsys.readouterr().out.splitlines() == [
        f"  {cli.megabytes(path.stat().st_size)}  {path}",
        f"  SHA-256 {hashlib.sha256(path.read_bytes()).hexdigest()}, as pinned",
        f"The embedding model, {embed.MODEL}, is already here, so nothing was downloaded.",
    ]


@pytest.mark.parametrize(
    ("cached", "verdict"),
    [(True, "is already here, so nothing was downloaded"), (False, "is downloaded")],
)
def test_ctrl_c_as_the_model_is_shown_comes_too_late(
    ctrl_c, fake_model, monkeypatch, capsys, cached, verdict
):
    hashed = embed.fingerprint

    def pressed(path):
        ctrl_c()
        return hashed(path)

    monkeypatch.setattr(embed, "fingerprint", pressed)
    make = fake_model if cached else NotCached(fake_model)
    assert stopped(search_model, True, make) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        f"The embedding model, {embed.MODEL}, {verdict}."
    )


@pytest.mark.parametrize("agreed", [False, True])
def test_the_model_command_says_why_a_model_is_refused(fake_model, capsys, agreed):
    def refused(download=False):
        raise embed.ModelRefused("it can't be used")

    assert search_model(agreed, refused) == 1
    assert capsys.readouterr().out.strip() == "it can't be used"
    make = NotCached(fake_model, fails=embed.ModelRefused("it can't be used"))
    assert search_model(agreed, make) == int(agreed)
    last = capsys.readouterr().out.strip().splitlines()[-1]
    assert (last == "it can't be used") is agreed


@pytest.mark.parametrize("given", ["0", "-5", "ten"])
def test_a_sample_of_nought_is_refused_never_read_as_the_whole_build(given, capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["search", "build", "--sample", given])
    assert stopped.value.code == 2
    said = f"argument --sample: N is a whole number above nought, not '{given}'"
    assert capsys.readouterr().err.strip().splitlines()[-1].endswith(said)


def test_the_help_says_how_big_a_sample_is(capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["search", "build", "--help"])
    assert stopped.value.code == 0
    assert "time N passages (default 1000) and" in " ".join(capsys.readouterr().out.split())


@pytest.mark.db
def test_the_build_command_waits_for_the_graph(database_url, search_schema, fake_model, capsys):
    code = build_search(None, database_url, "test_no_graph_here", search_schema, fake_model)
    assert code == 1
    assert capsys.readouterr().out.strip() == graph.NOT_BUILT
    assert fake_model.calls == []


@pytest.mark.db
def test_the_build_command_without_the_model_changes_nothing(
    invented_graph, database_url, search_schema, fake_model, capsys
):
    connection, schema, _ = invented_graph
    code = build_search(None, database_url, schema, search_schema, NotCached(fake_model))
    assert code == 1
    assert capsys.readouterr().out.strip() == "not cached"
    assert search_schema not in schemas(connection)


@pytest.mark.db
def test_the_build_command_times_a_sample_and_keeps_nothing(
    invented_graph, database_url, search_schema, fake_model, capsys
):
    connection, schema, _ = invented_graph
    assert build_search(4, database_url, schema, search_schema, fake_model) == 0
    printed = capsys.readouterr().out
    lines = printed.strip().splitlines()
    assert lines[0] == "Timing a sample, which is thrown away once it is measured."
    assert "Timed on 4 of the 11 passages" in printed
    assert lines[-1] == "The sample is timed, and none of its passages were kept."
    assert not {search_schema, search_schema + "_sample"} & schemas(connection)


@pytest.mark.db
def test_the_sample_says_the_minutes_and_the_most_room(
    invented_graph, database_url, search_schema, fake_model, capsys, monkeypatch
):
    _, schema, _ = invented_graph
    timed = {
        "sample": 1000,
        "passages": 109_625,
        "seconds": 10.7,
        "bytes": 2_700_000,
        "scaled_seconds": 1173.0,
        "scaled_bytes": 296_000_000.0,
    }
    monkeypatch.setattr(search, "time_sample", lambda *args: timed)
    assert build_search(1000, database_url, schema, search_schema, fake_model) == 0
    assert capsys.readouterr().out.splitlines()[1:4] == [
        "Timed on 1,000 of the 109,625 passages, spread evenly through them:",
        "  embedding and storing them took 10.7 s, and they take 2.7 MB in the database.",
        "Scaled to all 109,625: about 20 minutes, and no more than about 296 MB, as the word "
        "index packs closer the more it holds.",
    ]


@pytest.mark.db
@pytest.mark.parametrize(
    ("sample", "said"),
    [(None, "gave 10 vectors for 11 passages"), (4, "gave 3 vectors for 4 passages")],
)
def test_the_build_command_says_why_a_build_failed(
    built, database_url, fake_model, capsys, sample, said
):
    connection, schema, search_schema, made = built
    code = build_search(
        sample,
        database_url,
        schema,
        search_schema,
        lambda download=False: ShortModel(fake_model.model_file),
    )
    assert code == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "The search was not built, and any search already there is unchanged: the model " + said
    )
    assert search.recorded(connection, search_schema)["texts"] == made["texts"]


class Stopping(FakeEmbedder):
    """A model that stops while it reads, as one does when the memory runs out."""

    def passages(self, texts):
        raise embed.ModelNotReady("the model stopped")

    def question(self, text):
        raise embed.ModelNotReady("the model stopped")


@pytest.mark.db
@pytest.mark.parametrize("sample", [None, 4])
def test_the_build_command_says_when_the_model_stops_while_it_reads(
    built, database_url, fake_model, capsys, sample
):
    connection, schema, search_schema, made = built

    def make(download=False):
        return Stopping(fake_model.model_file)

    assert build_search(sample, database_url, schema, search_schema, make) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "The search was not built, and any search already there is unchanged: the model stopped"
    )
    assert search.recorded(connection, search_schema)["texts"] == made["texts"]


@pytest.mark.db
def test_the_build_command_builds_the_search(
    invented_graph, database_url, search_schema, fake_model, capsys
):
    connection, schema, _ = invented_graph
    assert build_search(None, database_url, schema, search_schema, fake_model) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[0] == (
        f"Embedding 11 passages with {embed.MODEL}, the longest first; the old search, if any, "
        "stays until the new one is whole."
    )
    assert lines[1].startswith("  100% of the text, 11 of the 11 passages, ")
    assert lines[-1] == (
        f"The search is built: 8 card passages and 3 ruling passages, embedded by {embed.MODEL}."
    )
    digest = hashlib.sha256(fake_model.model_file.read_bytes()).hexdigest()
    assert search.recorded(connection, search_schema)["model_file"] == digest


@pytest.mark.db
def test_the_build_command_says_when_it_waits_for_the_old_search(
    built, database_url, fake_model, capsys, monkeypatch
):
    connection, schema, search_schema, _ = built
    connection.commit()
    monkeypatch.setattr(search, "LOCK_WAIT", "50ms")
    other = psycopg.connect(database_url)
    pid = other.info.backend_pid
    late = threading.Timer(5, other.close)  # so a build that never says a word still ends
    say = cli._say_waiting

    def start_searching():
        search.recorded(other, search_schema)
        late.start()

    def say_and_let_go(users):
        say(users)
        other.close()

    monkeypatch.setattr(cli, "_say_waiting", say_and_let_go)

    def make(download=False):
        return Watching(start_searching, fake_model.model_file)

    try:
        assert build_search(None, database_url, schema, search_schema, make) == 0
    finally:
        late.cancel()
        other.close()
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[-2] == (
        f"  Every passage is embedded, and the old search is still in use (PostgreSQL process "
        f"{pid}). The new one takes its place as soon as that ends."
    )
    assert lines[-1].startswith("The search is built: 8 card passages")
    say([])  # whoever it was has gone since
    assert "still in use. The new one" in capsys.readouterr().out


@pytest.mark.db
@pytest.mark.parametrize(("sample", "scratch"), [(None, "_build"), (4, "_sample")])
def test_the_build_command_says_postgresqls_own_reason_in_one_line(
    invented_graph, database_url, search_schema, fake_model, capsys, sample, scratch
):
    connection, schema, _ = invented_graph
    theirs = search_schema + scratch
    connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(theirs)))
    connection.commit()
    assert build_search(sample, database_url, schema, search_schema, fake_model) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "The search was not built, and any search already there is unchanged: "
        f'schema "{theirs}" already exists'
    )


def test_a_build_speaks_every_so_often_and_at_its_end(monkeypatch, capsys):
    clock = [100.0]
    monkeypatch.setattr(cli.time, "perf_counter", lambda: clock[0])
    say = cli._build_progress()
    for seconds, done, share in ((1, 256, 0.01), (20, 512, 0.1), (39, 768, 0.2), (41, 900, 0.25)):
        clock[0] = 100.0 + seconds
        say(done, 109_625, share)
    clock[0] = 146.0  # five seconds after the last line, and still said
    say(109_625, 109_625, 1.0)
    assert capsys.readouterr().out.splitlines() == [
        "   10% of the text, 512 of the 109,625 passages, 20 s",
        "   25% of the text, 900 of the 109,625 passages, 41 s",
        "  100% of the text, 109,625 of the 109,625 passages, 46 s",
    ]


@pytest.mark.db
@pytest.mark.parametrize("sample", [None, 4])
def test_a_build_stopped_by_hand_says_so_and_changes_nothing(
    built, database_url, fake_model, capsys, sample
):
    connection, schema, search_schema, made = built

    def stop():
        raise KeyboardInterrupt

    def make(download=False):
        return Watching(stop, fake_model.model_file)

    assert stopped(build_search, sample, database_url, schema, search_schema, make) == 130
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "Stopped. The search was not built, and any search already there is unchanged."
    )
    assert search.recorded(connection, search_schema)["texts"] == made["texts"]
    left = {search_schema + "_build", search_schema + "_sample"}
    assert not left & schemas(connection)


@pytest.fixture
def tuning_files(invented_graph, tmp_path):
    """A golden record of two tuning questions and one held back, and filters for them."""
    connection, schema, _ = invented_graph
    raider = card_id(connection, schema, "Cinderpot Raider")
    golden = {
        "questions": [
            {
                "id": "lookup-01-q1",
                "template": "lookup-01",
                "type": "lookup",
                "split": "tuning",
                "text": "What does Cinderpot Raider do?",
                "filling": {"card": raider},
                "answer": {"kind": "card_text", "card": {"id": raider}},
            },
            {
                "id": "count-01-q1",
                "template": "count-01",
                "type": "count",
                "split": "tuning",
                "text": "How many cards have haste?",
                "filling": {"keyword": "Haste"},
                "answer": {"kind": "count", "count": 1},
            },
            # A held-back question carries no text, filling or answer to search with.
            {"id": "count-02-q1", "template": "count-02", "type": "count", "split": "held_back"},
        ]
    }
    golden_file = tmp_path / "golden.json"
    golden_file.write_text(json.dumps(golden), encoding="utf-8")
    written = tmp_path / "filters.toml"
    written.write_text(
        '[[filter]]\ntemplate = "count-01"\nkeywords = ["{keyword}"]\n\n'
        '[[cannot]]\ntemplate = "lookup-01"\nreason = "found by search"\n',
        encoding="utf-8",
    )
    return golden_file, written


@pytest.mark.db
def test_the_check_command_records_then_matches_its_record(
    invented_graph,
    database_url,
    search_schema,
    fake_model,
    tuning_files,
    tmp_path,
    monkeypatch,
    capsys,
):
    connection, schema, _ = invented_graph
    golden_file, written = tuning_files
    results = tmp_path / "search.json"
    check = {
        "url": database_url,
        "graph_schema": schema,
        "schema": search_schema,
        "make": fake_model,
        "golden": golden_file,
        "written_path": written,
    }
    # With no record there is nothing to check, and that is said before any search.
    assert check_search(results, False, **check) == 1
    assert capsys.readouterr().out.strip() == (
        f"There is no record at {results} to check against. "
        "Record it with: topdeck search check --write"
    )
    assert check_search(results, True, **check) == 1
    assert capsys.readouterr().out.strip() == search.NOT_BUILT
    assert build_search(None, database_url, schema, search_schema, fake_model) == 0
    capsys.readouterr()

    clock = itertools.count(100, 7)  # seven seconds go by between two looks at it
    with monkeypatch.context() as patched:
        patched.setattr(cli.time, "perf_counter", lambda: next(clock))
        assert check_search(results, True, **check) == 0
    printed = capsys.readouterr().out
    lines = printed.strip().splitlines()
    assert lines[:3] == [
        "Searching for 2 tuning questions, three ways each.",
        "  1 of 2, 7 s",
        "  2 of 2, 14 s",
    ]
    assert lines[-1] == f"Recorded in {results}."
    record = json.loads(results.read_text(encoding="utf-8"))
    assert record["model"] == embed.MODEL
    digest = hashlib.sha256(fake_model.model_file.read_bytes()).hexdigest()
    assert record["model_file_sha256"] == digest
    assert record["dimensions"] == 384
    assert record["question_prefix"] == (
        "Represent this sentence for searching relevant passages: "
    )
    assert record["methods"] == ["meaning", "keyword", "hybrid"]
    texts = search.fingerprint(search.read_passages(connection, schema))
    assert record["passages"]["texts_sha256"] == texts
    assert record["other_files_sha256"]["tokenizer.json"].startswith("d241a60d5e8f04cc")
    assert (record["snapshot"], record["sources_snapshot"]) == ("2026-11-21", "2026-11-22")
    assert (record["pool"], record["rrf_k"], record["top"]) == (50, 60, 5)
    assert record["passages"]["cards"] == 8 and record["passages"]["rulings"] == 3
    assert record["tuning_questions"] == 2
    assert [row["id"] for row in record["search"]["questions"]] == ["lookup-01-q1", "count-01-q1"]
    assert record["search"]["questions"][0]["keyword"] == {"named_at": 1, "key_found": 0}
    assert record["filters"]["by_type"]["count"] == {
        "questions": 1,
        "written": 1,
        "reached": 1,
        "fewest_matches": 1,
        "most_matches": 1,
    }
    assert "its top five cards, on the 2 tuning questions:" in printed
    assert (
        "the five hold the whole answer to 1 of the 1 questions with a card to look for; "
        "the named card found in 1 of 1, and in 1 of the 1 whose answer is in its text" in printed
    )
    assert record["filters"]["templates"] == {
        "written": {"count-01": {"keywords": ["{keyword}"]}},
        "not_written": {"lookup-01": "found by search"},
    }

    assert check_search(results, False, **check) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == f"Every number matches {results}."

    whole = results.read_text(encoding="utf-8")
    for spoil, differs in (
        (lambda record: record.update(pool=49), "pool"),
        (lambda record: record.pop("rrf_k"), "rrf_k"),
        (lambda record: record.update(extra=1), "extra"),
        (lambda record: record["search"]["questions"][0]["hybrid"].update(named_at=2), "search"),
        (lambda record: record["filters"]["by_type"]["count"].update(reached=0), "filters"),
    ):
        record = json.loads(whole)
        spoil(record)
        results.write_text(json.dumps(record), encoding="utf-8")
        assert check_search(results, False, **check) == 1
        assert capsys.readouterr().out.strip().splitlines()[-2:] == [
            f"These differ from {results}: {differs}.",
            "The free numbers do not match the record.",
        ]

    # A graph that has changed since the search was built is refused, before any search.
    results.write_text(whole, encoding="utf-8")
    connection.execute(
        sql.SQL("UPDATE {} SET text = text || ' Changed.'").format(
            sql.Identifier(schema, "rulings")
        )
    )
    connection.commit()
    assert check_search(results, False, **check) == 1
    assert capsys.readouterr().out.strip() == search.CHANGED


@pytest.mark.db
@pytest.mark.parametrize(
    ("filters_written", "said"),
    [
        ("[[filter", "The written filters can't be read: "),
        (
            '[[cannot]]\ntemplate = "lookup-01"\nreason = "found by search"\n',
            "The free numbers could not be worked out: "
            "questions/filters.toml has no entry for count-01",
        ),
    ],
)
def test_the_check_command_says_why_it_could_not_count(
    invented_graph,
    database_url,
    search_schema,
    fake_model,
    tuning_files,
    tmp_path,
    capsys,
    filters_written,
    said,
):
    _, schema, _ = invented_graph
    golden, written = tuning_files
    assert build_search(None, database_url, schema, search_schema, fake_model) == 0
    capsys.readouterr()
    written.write_text(filters_written, encoding="utf-8")
    results = tmp_path / "search.json"
    code = check_search(
        results,
        True,
        url=database_url,
        graph_schema=schema,
        schema=search_schema,
        make=fake_model,
        golden=golden,
        written_path=written,
    )
    assert code == 1 and not results.exists()
    assert capsys.readouterr().out.strip().startswith(said)


@pytest.fixture
def check(invented_graph, database_url, search_schema, fake_model, tuning_files, capsys):
    """What `search check` is asked with, once the search is built."""
    connection, schema, _ = invented_graph
    connection.commit()  # so this test's own connection holds none of the graph
    assert build_search(None, database_url, schema, search_schema, fake_model) == 0
    capsys.readouterr()
    golden, written = tuning_files
    return {
        "url": database_url,
        "graph_schema": schema,
        "schema": search_schema,
        "make": fake_model,
        "golden": golden,
        "written_path": written,
    }


@pytest.mark.db
def test_a_check_holds_the_search_and_not_the_graph_while_it_searches(
    check, database_url, fake_model, tmp_path
):
    # A build of the graph needn't wait for the searches, and one of the search can't end amid them.
    free = []

    class Asking(FakeEmbedder):
        def question(self, text):
            tables = [(check["graph_schema"], "cards"), (check["graph_schema"], "faces")]
            tables += [(check["schema"], table) for table in search.TABLES]
            for table in tables:
                with psycopg.connect(database_url) as other:
                    lock = sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE NOWAIT")
                    try:
                        other.execute(lock.format(sql.Identifier(*table)))
                    except psycopg.errors.LockNotAvailable:
                        other.rollback()
                    else:
                        free.append(table[1])
            return super().question(text)

    check["make"] = lambda download=False: Asking(fake_model.model_file)
    assert check_search(tmp_path / "search.json", True, **check) == 0
    assert set(free) == {"cards", "faces"}


@pytest.mark.db
def test_a_check_stops_when_the_search_is_built_again_before_it_searches(
    check, database_url, monkeypatch, capsys, tmp_path
):
    reach = cli.freenumbers.filter_reach

    def built_meanwhile(*asked):
        with psycopg.connect(database_url) as other:
            built_table = sql.Identifier(check["schema"], "built")
            other.execute(
                sql.SQL("UPDATE {} SET value = 'other' WHERE what = 'texts'").format(built_table)
            )
        return reach(*asked)

    monkeypatch.setattr(cli.freenumbers, "filter_reach", built_meanwhile)
    results = tmp_path / "search.json"
    assert check_search(results, True, **check) == 1 and not results.exists()
    assert capsys.readouterr().out.strip() == (
        "The free numbers could not be worked out: the search was built again meanwhile; "
        "run this once more"
    )


@pytest.mark.db
def test_the_check_command_says_when_the_model_stops_while_it_reads(
    check, fake_model, capsys, tmp_path
):
    check["make"] = lambda download=False: Stopping(fake_model.model_file)
    results = tmp_path / "search.json"
    assert check_search(results, True, **check) == 1 and not results.exists()
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "The free numbers could not be worked out: the model stopped"
    )


def test_the_numbers_are_said_as_they_were_counted(capsys):
    def cell(*numbers):
        return dict(
            zip(
                (
                    "questions",
                    "looked_for",
                    "whole_answer",
                    "named",
                    "named_found",
                    "answer_in_text",
                    "answer_in_text_found",
                    "with_key_cards",
                    "key_cards",
                    "key_found",
                    "key_ceiling",
                    "every_key_found",
                ),
                numbers,
                strict=True,
            )
        )

    cli._say_search(
        {
            "tuning_questions": 90,
            "search": {
                "by_method": {
                    "hybrid": {
                        "filter": cell(40, 30, 1, 20, 2, 10, 3, 8, 50, 4, 45, 5),
                        "lookup": cell(50, 41, 12, 23, 14, 15, 16, 17, 58, 19, 60, 21),
                    }
                }
            },
            "filters": {
                "by_type": {
                    "best_of": {
                        "questions": 24,
                        "written": 8,
                        "reached": 7,
                        "fewest_matches": 2,
                        "most_matches": 1687,
                    },
                    "count": {"questions": 23, "written": 6, "reached": 5},
                    "lookup": {"questions": 22, "written": 0, "reached": 0},
                },
                "templates": {"written": {"a": {}, "b": {}}, "not_written": {"c": "why"}},
            },
        }
    )
    assert capsys.readouterr().out.splitlines() == [
        "Contender B's search, its top five cards, on the 90 tuning questions:",
        "  hybrid   the five hold the whole answer to 13 of the 71 questions with a card to look "
        "for; the named card found in 16 of 43, and in 19 of the 25 whose answer is in its text; "
        "23 of the 108 cards the answers list found (at most 105 fit), every one in 26 of 25 "
        "questions",
        "",
        "The ceiling of contender C's filters: written for 2 of the 3 tuning templates.",
        "  best of    7 of 8 with the answer among the 2 to 1,687 cards that come back (of 24 "
        "questions)",
        "  count      5 of 6 exactly right (of 23 questions)",
    ]


@pytest.mark.db
@pytest.mark.parametrize("late", [(psycopg.Transaction, "before"), (psycopg.Connection, "after")])
def test_ctrl_c_too_late_to_stop_a_build_never_says_it_was_not_built(
    ctrl_c, invented_graph, database_url, search_schema, fake_model, monkeypatch, capsys, late
):
    # The new search is in place once its commit is sent: Ctrl+C comes just before that, and then
    # as the finished build lets go of the database.
    _, schema, _ = invented_graph
    ending, when = late
    leave = ending.__exit__
    pressed, embedded = [], []

    def make(download=False):
        return Watching(lambda: embedded.append(True), fake_model.model_file)

    def press(whole, *failure):
        assert not any(failure)
        if not embedded or (when == "before" and whole.savepoint_name):
            return leave(whole, *failure)
        pressed.append(when)
        if when == "before":
            ctrl_c()
            ctrl_c()  # and again: it is said once
        left = leave(whole, *failure)
        if when == "after":
            ctrl_c()
        return left

    monkeypatch.setattr(ending, "__exit__", press)
    code = stopped(build_search, None, database_url, schema, search_schema, make)
    monkeypatch.undo()
    assert pressed == [when]
    assert code == 0
    printed = capsys.readouterr().out
    assert printed.strip().splitlines()[-1].startswith("The search is built: ")
    assert printed.count(TOO_LATE) == (when == "before")
    with graph.connect(database_url) as connection:
        assert search.recorded(connection, search_schema) is not None


@pytest.mark.db
@pytest.mark.parametrize("lost", [False, True])
def test_ctrl_c_the_moment_it_is_heard_again_hides_no_news_of_the_build(
    ctrl_c, invented_graph, database_url, search_schema, fake_model, monkeypatch, capsys, lost
):
    _, schema, _ = invented_graph
    pressed = []

    @contextmanager
    def lets_go(say):
        try:
            with embed.ctrl_c_held_back(say) as heard:
                yield heard
        finally:
            pressed.append(True)
            ctrl_c()

    monkeypatch.setattr(search, "ctrl_c_held_back", lets_go)
    leave = psycopg.Transaction.__exit__
    embedded = []

    def make(download=False):
        return Watching(lambda: embedded.append(True), fake_model.model_file)

    def lose(whole, *failure):
        left = leave(whole, *failure)
        if lost and embedded and not whole.savepoint_name:
            raise psycopg.OperationalError("the server went")
        return left

    monkeypatch.setattr(psycopg.Transaction, "__exit__", lose)
    code = stopped(build_search, None, database_url, schema, search_schema, make)
    assert pressed == [True]
    assert code == int(lost)
    last = capsys.readouterr().out.strip().splitlines()[-1]
    assert last == MAY_HAVE if lost else last.startswith("The search is built: ")


UNCHANGED = "The search was not built, and any search already there is unchanged: "
MAY_HAVE = (
    "Every passage is embedded, but the database went before it said whether the new "
    "search took the old one's place, so it may have: the server went. To see which "
    "search is there, run: topdeck search check"
)
TOO_LATE = (
    "\n  Too late to stop: the new search is taking the old one's place. If nothing more is said, "
    "the database has stopped answering: close this window, and to see which search is there, run: "
    "topdeck search check\n"
)


@pytest.mark.db
@pytest.mark.parametrize(
    ("when", "error", "last"),
    [
        ("the commit", psycopg.OperationalError("the server went\nand more"), MAY_HAVE),
        # Something between this machine and the server may be what says that the server went.
        ("the commit", psycopg.errors.ProtocolViolation("the server went"), MAY_HAVE),
        ("the commit", psycopg.errors.ConnectionFailure("the server went"), MAY_HAVE),
        ("the commit", psycopg.DatabaseError("the server went"), MAY_HAVE),
        ("the commit", Panicked("the server went"), MAY_HAVE),
        ("the commit", psycopg.errors.DiskFull("no room left"), UNCHANGED + "no room left"),
        ("the commit", psycopg.errors.AdminShutdown("shutting down"), UNCHANGED + "shutting down"),
        ("embedding", psycopg.OperationalError("the server went"), UNCHANGED + "the server went"),
        ("the swap", psycopg.OperationalError("the server went"), UNCHANGED + "the server went"),
    ],
)
def test_a_commit_whose_answer_never_came_is_never_said_to_have_failed(
    invented_graph, database_url, search_schema, monkeypatch, fake_model, capsys, when, error, last
):
    _, schema, _ = invented_graph
    leave = psycopg.Transaction.__exit__
    embedded, raised = [], []

    def fails(*_):
        raised.append(when)
        raise error

    def make(download=False):
        then = fails if when == "embedding" else lambda: embedded.append(True)
        return Watching(then, fake_model.model_file)

    def lose(whole, *failure):
        left = leave(whole, *failure)
        if embedded and not whole.savepoint_name:
            fails()
        return left

    if when == "the swap":
        monkeypatch.setattr(search, "_swap", fails)
    else:
        monkeypatch.setattr(psycopg.Transaction, "__exit__", lose)
    code = build_search(None, database_url, schema, search_schema, make)
    monkeypatch.undo()
    assert raised == [when]
    assert code == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == last


@pytest.mark.db
@pytest.mark.parametrize("when", ["embedding", "waiting"])
def test_ctrl_c_is_heard_for_as_long_as_a_build_can_be_stopped(ctrl_c, built, database_url, when):
    connection, schema, search_schema, _ = built
    old = sql.SQL("SELECT {}::regclass::oid::int").format(f"{search_schema}.passages")
    before = connection.execute(old).fetchone()
    connection.commit()
    pressed = []

    def press(*_):
        pressed.append(when)
        reader.rollback()  # so a build that is deaf to Ctrl+C ends, and this test fails
        ctrl_c()

    with psycopg.connect(database_url) as reader:
        # Someone starts to read the old search once the build is under way.
        model = Watching(
            press if when == "embedding" else lambda: search.recorded(reader, search_schema)
        )
        with pytest.raises(KeyboardInterrupt):
            search.build(connection, model, "f" * 64, schema, search_schema, waiting=press)
    assert pressed == [when]
    assert connection.execute(old).fetchone() == before
    assert search_schema + "_build" not in schemas(connection)


@pytest.mark.db
def test_a_check_stopped_by_hand_says_so_and_records_nothing(
    invented_graph, database_url, search_schema, fake_model, tuning_files, tmp_path, capsys
):
    _, schema, _ = invented_graph
    golden_file, written = tuning_files
    assert build_search(None, database_url, schema, search_schema, fake_model) == 0

    class Stopped(FakeEmbedder):
        def question(self, text):
            raise KeyboardInterrupt

    results = tmp_path / "search.json"
    code = stopped(
        check_search,
        results,
        True,
        url=database_url,
        graph_schema=schema,
        schema=search_schema,
        make=lambda download=False: Stopped(fake_model.model_file),
        golden=golden_file,
        written_path=written,
    )
    assert code == 130 and not results.exists()
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "Stopped. Nothing was recorded, and nothing was checked."
    )


@pytest.mark.db
def test_a_check_stopped_while_the_model_loads_says_so(tuning_files, tmp_path, capsys):
    golden_file, written = tuning_files
    code = stopped(
        check_search,
        tmp_path / "search.json",
        True,
        make=loading_is_stopped,
        golden=golden_file,
        written_path=written,
    )
    assert code == cli.INTERRUPTED
    assert capsys.readouterr().out.strip() == (
        "Stopped. Nothing was recorded, and nothing was checked."
    )


@pytest.mark.db
def test_the_check_command_asks_for_the_model_before_the_database(
    fake_model, tuning_files, tmp_path, capsys
):
    golden_file, written = tuning_files
    code = check_search(
        tmp_path / "search.json",
        True,
        url="postgresql://topdeck:topdeck@127.0.0.1:1/topdeck",
        make=NotCached(fake_model),
        golden=golden_file,
        written_path=written,
    )
    assert code == 1
    assert capsys.readouterr().out.strip() == "not cached"


def test_a_build_stopped_while_it_reaches_for_the_database_says_so(monkeypatch, fake_model, capsys):
    def connecting_is_stopped(url):
        raise KeyboardInterrupt

    monkeypatch.setattr(graph, "connect", connecting_is_stopped)
    assert stopped(build_search, None, make=fake_model) == cli.INTERRUPTED
    assert capsys.readouterr().out.strip() == (
        "Stopped. The search was not built, and any search already there is unchanged."
    )


@pytest.mark.db
@pytest.mark.parametrize("wrong", ["no golden", "a damaged golden", "no filters"])
def test_the_check_command_says_which_file_it_cannot_use(fake_model, tuning_files, capsys, wrong):
    golden_file, written = tuning_files
    if wrong == "a damaged golden":
        golden_file.write_text("[]", encoding="utf-8")
    else:
        (written if wrong == "no filters" else golden_file).unlink()
    results = golden_file.with_name("search.json")
    code = check_search(results, True, make=fake_model, golden=golden_file, written_path=written)
    assert code == 1 and not results.exists() and fake_model.calls == []
    assert (
        capsys.readouterr().out.strip()
        == {
            "no golden": f"The golden questions, {golden_file}, aren't here. "
            "Run this from the repo's own folder.",
            "a damaged golden": f"The record at {golden_file} is not the shape this command "
            "writes.",
            "no filters": "The written filters can't be read: [Errno 2] No such file or directory: "
            f"'{written}'",
        }[wrong]
    )


@pytest.mark.db
def test_the_search_commands_say_when_the_database_cannot_be_reached(
    fake_model, tuning_files, tmp_path, capsys
):
    golden_file, written = tuning_files
    results = tmp_path / "search.json"
    nowhere = "postgresql://topdeck:topdeck@127.0.0.1:1/topdeck"
    with pytest.raises(graph.DatabaseUnreachable) as unreachable:
        graph.connect(nowhere)
    code = check_search(
        results, True, url=nowhere, make=fake_model, golden=golden_file, written_path=written
    )
    assert code == 1 and not results.exists()
    assert capsys.readouterr().out.strip() == str(unreachable.value)
    assert build_search(None, nowhere, make=fake_model) == 1
    assert capsys.readouterr().out.strip() == str(unreachable.value)
