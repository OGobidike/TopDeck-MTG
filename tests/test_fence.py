"""The fence around the graph contender's queries. The attacks are tried on each wall with the other
one taken away, so that neither can lean on the other. None of them can touch anything but the
schemas these tests make."""

import re
import threading
import time
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from topdeck import cli, fence, golden
from topdeck.fence import Refused

RAIDER = "00000000-0000-4000-8000-000000000002"
ROOT = Path(__file__).parents[1]


def refused(call, *given):
    """The reason a query was refused with."""
    with pytest.raises(Refused) as raised:
        call(*given)
    return str(raised.value)


# The first wall: what is read, and never sent.


@pytest.mark.parametrize(
    "query",
    [
        "INSERT INTO cards VALUES (1)",
        "UPDATE cards SET name = 'x'",
        "DELETE FROM cards",
        "MERGE INTO cards USING sets ON true WHEN MATCHED THEN DELETE",
        "TRUNCATE cards",
        "DROP TABLE cards",
        "CREATE TABLE more (a int)",
        "ALTER ROLE topdeck SUPERUSER",
        "GRANT ALL ON cards TO public",
        "COPY cards TO '/tmp/cards'",
        "COPY (SELECT 1) TO PROGRAM 'id'",
        "SET ROLE topdeck",
        "RESET ALL",
        "SHOW ALL",
        "BEGIN",
        "LOCK cards",
        "DO $$ BEGIN END $$",
        "CALL something()",
        "EXPLAIN ANALYZE SELECT 1",
        "PREPARE later AS SELECT 1",
        "DECLARE c CURSOR FOR SELECT 1",
        "LISTEN there",
        "VACUUM",
    ],
)
def test_nothing_but_a_select_is_read(query):
    assert refused(fence.read, query) == "write one SELECT, and nothing else"


@pytest.mark.parametrize(
    ("query", "how_many"),
    [("", 0), (" ; ", 0), ("-- DROP TABLE cards", 0), ("SELECT 1; DROP TABLE cards", 2)],
)
def test_only_one_statement_is_read(query, how_many):
    assert refused(fence.read, query) == f"write one statement: this has {how_many}"


@pytest.mark.parametrize(
    ("query", "part"),
    [
        ("SELECT name INTO more FROM cards", "INTO"),
        ("SELECT name FROM cards FOR UPDATE", "FOR UPDATE or any other lock"),
        ("WITH gone AS (DELETE FROM cards RETURNING *) SELECT * FROM gone", "DELETE"),
        ("WITH new AS (INSERT INTO cards VALUES (1) RETURNING 1) SELECT 1", "INSERT"),
        ("WITH new AS (UPDATE cards SET name = 'x' RETURNING 1) SELECT 1", "UPDATE"),
        (
            "SELECT * FROM topdeck.cards",
            "a table's name with a schema before it: write the name alone",
        ),
        (
            "SELECT * FROM pg_catalog.pg_authid",
            "a table's name with a schema before it: write the name alone",
        ),
        (
            "SELECT * FROM topdeck.topdeck.cards",
            "a table's name with a database before it: write the name alone",
        ),
        ("SELECT * FROM generate_series(1, 9)", "a function as a table"),
        ("SELECT * FROM ROWS FROM (lower('A'))", "a function as a table"),
        ("SELECT current_user", "the time, or who is asking"),
        ("SELECT CURRENT_DATE", "the time, or who is asking"),
        ("SELECT $1", "a parameter such as $1"),
        (
            "SELECT ARRAY(SELECT name FROM cards)",
            "ARRAY(SELECT ...), which joins many rows into one list",
        ),
        ("SELECT xmlelement(name a)", "XML"),
        ("SELECT * FROM cards TABLESAMPLE system (1)", "TABLESAMPLE"),
        ('SELECT name COLLATE "C" FROM cards', "COLLATE"),
        ("SELECT max(name) WITHIN GROUP (ORDER BY name) FROM cards", "WITHIN GROUP"),
        ("SELECT name FROM cards ORDER BY name USING <", "ORDER BY ... USING"),
        ("SELECT count(*) FROM card_type GROUP BY ROLLUP (type)", "GROUPING SETS, ROLLUP or CUBE"),
        ("SELECT grouping(type) FROM card_type GROUP BY type", "GROUPING(...)"),
        ("SELECT (ARRAY[1])[1]", "a part taken out of a list or a row, as in a[1] or (a).b"),
        # One without plain words of its own goes by the parser's name.
        ("SELECT name IS JSON FROM cards", "JsonIsPredicate"),
    ],
)
def test_a_part_that_is_not_on_the_list_is_named(query, part):
    assert refused(fence.read, query) == f"a query here can't use {part}"


@pytest.mark.parametrize(
    ("query", "what", "name"),
    [
        ("SELECT pg_sleep(60)", "function", "pg_sleep"),
        ("SELECT pg_catalog.pg_sleep(60)", "function", "pg_catalog.pg_sleep"),
        ("SELECT topdeck.lower('A')", "function", "topdeck.lower"),
        ("SELECT pg_read_file('/etc/passwd')", "function", "pg_read_file"),
        ("SELECT lo_import('/etc/passwd')", "function", "lo_import"),
        ("SELECT set_config('role', 'topdeck', false)", "function", "set_config"),
        ("SELECT current_setting('data_directory')", "function", "current_setting"),
        ("SELECT pg_advisory_lock(1)", "function", "pg_advisory_lock"),
        ("SELECT pg_terminate_backend(1)", "function", "pg_terminate_backend"),
        ("SELECT query_to_xml('SELECT 1', true, true, '')", "function", "query_to_xml"),
        ("SELECT dblink('', 'SELECT 1')", "function", "dblink"),
        ("SELECT nextval('some')", "function", "nextval"),
        ("SELECT now()", "function", "now"),
        ("SELECT version()", "function", "version"),
        # Those that make much out of little.
        ("SELECT generate_series(1, 1000000000)", "function", "generate_series"),
        ("SELECT repeat('a', 1000000000)", "function", "repeat"),
        ("SELECT string_agg(name, ',') FROM cards", "function", "string_agg"),
        ("SELECT array_agg(name) FROM cards", "function", "array_agg"),
        # A function written as if it were a column of a table that has none of that name.
        ("SELECT c.array_agg FROM cards c", "function", "array_agg"),
        ("SELECT name FROM cards c ORDER BY c.to_json::text", "function", "to_json"),
        # Wherever it is hidden.
        ("SELECT name FROM cards ORDER BY pg_sleep(1)", "function", "pg_sleep"),
        ("SELECT name FROM cards LIMIT pg_sleep(1)", "function", "pg_sleep"),
        ("SELECT count(*) FILTER (WHERE pg_sleep(1) IS NULL) FROM cards", "function", "pg_sleep"),
        ("SELECT rank() OVER (ORDER BY pg_sleep(1)) FROM cards", "function", "pg_sleep"),
        ("SELECT 1 FROM cards JOIN sets ON pg_sleep(1) IS NULL", "function", "pg_sleep"),
        ("SELECT CASE WHEN true THEN pg_sleep(1) END", "function", "pg_sleep"),
        ("SELECT 1 UNION SELECT 2 FROM (SELECT pg_sleep(1)) AS x", "function", "pg_sleep"),
        ("WITH a AS (SELECT pg_sleep(1)) SELECT 1", "function", "pg_sleep"),
        ("VALUES (pg_sleep(1))", "function", "pg_sleep"),
        ("SELECT 'pg_authid'::regclass", "type", "regclass"),
        ("SELECT CAST('x' AS xml)", "type", "xml"),
        ("SELECT 1::topdeck.cards", "type", "topdeck.cards"),
        ("SELECT 1 OPERATOR(topdeck.+) 1", "operator", "topdeck.+"),
        ("SELECT 1 @@ 1", "operator", "@@"),
        ("SELECT 1 WHERE 1 OPERATOR(topdeck.=) ANY (SELECT 1)", "operator", "topdeck.="),
    ],
)
def test_a_function_an_operator_or_a_type_must_be_on_its_list(query, what, name):
    lists = {"function": fence.FUNCTIONS, "operator": fence.OPERATORS, "type": fence.TYPES}
    assert refused(fence.read, query) == (
        f"the {what} {name} can't be used here. These can: {', '.join(sorted(lists[what]))}"
    )


@pytest.mark.parametrize(
    ("query", "name"),
    [
        ("SELECT * FROM pg_authid", "pg_authid"),
        ("SELECT * FROM pg_stat_activity", "pg_stat_activity"),
        ("SELECT * FROM passages", "passages"),
        ("SELECT * FROM CARDS, secrets", "secrets"),
        ('SELECT * FROM "Cards"', "Cards"),
        ("SELECT 1 WHERE EXISTS (SELECT 1 FROM files_read)", "files_read"),
        ("WITH mine AS (SELECT * FROM skipped) SELECT * FROM mine", "skipped"),
    ],
)
def test_a_table_that_is_not_one_of_the_views_is_named(query, name):
    assert refused(fence.read, query) == f"there is no table {name}"


def test_no_name_of_the_servers_own_can_be_borrowed():
    # Inside the brackets pg_authid is the query's own; outside them it is the server's.
    query = "SELECT * FROM (WITH pg_authid AS (SELECT 1) SELECT 1) AS x, pg_authid"
    assert refused(fence.read, query) == "no name in WITH may start with pg_"


def test_a_query_too_long_or_cut_by_a_zero_or_nested_past_reading_is_refused():
    assert refused(fence.read, "SELECT 1" + " " * 5_000) == (
        "the query is longer than 5,000 characters"
    )
    # The parser is written in C, where a zero ends a text.
    assert refused(fence.read, "SELECT 1\0; DROP TABLE cards") == "the query holds a zero character"
    deep = "SELECT " + "1+" * 2_400 + "1"
    assert refused(fence.read, deep) == "the query is nested too deeply"
    assert refused(fence.read, "SELEC 1") == 'syntax error at or near "SELEC" at position 1'


ALLOWED = [
    "SELECT name FROM cards",
    "TABLE sets",
    "SELECT DISTINCT ON (c.name) c.*, t.type FROM cards c LEFT JOIN card_type AS t USING (card_id) "
    "WHERE c.mana_value BETWEEN 1 AND 3 AND NOT c.name ILIKE '%goblin%' ORDER BY c.name DESC "
    "NULLS LAST LIMIT 5 OFFSET 1",
    "SELECT lower(name), count(*) FILTER (WHERE power_number > 2), round(avg(mana_value), 2) "
    "FROM cards GROUP BY 1 HAVING count(DISTINCT layout) >= 1",
    "SELECT name, rank() OVER (PARTITION BY layout ORDER BY mana_value DESC) FROM cards",
    "SELECT EXTRACT(year FROM first_printed), first_printed::text FROM cards "
    "WHERE first_printed >= DATE '1993-01-01' + INTERVAL '1 day'",
    "SELECT CASE WHEN power IS NULL THEN 'none' ELSE coalesce(power, '0') || '/' || toughness END, "
    "greatest(power_number, toughness_number), nullif(power, '*') FROM cards",
    "SELECT name FROM cards WHERE card_id IN (SELECT card_id FROM card_keyword) AND (name, layout) "
    "NOT IN (SELECT name, layout FROM cards WHERE false) AND layout = ANY (ARRAY['saga'])",
    "SELECT name FROM cards EXCEPT (SELECT name FROM sets INTERSECT SELECT name FROM artists)",
    "WITH RECURSIVE under AS (SELECT tag_id FROM oracle_tags WHERE label = 'removal' UNION "
    "SELECT p.tag_id FROM oracle_tag_parent p JOIN under u ON p.parent_id = u.tag_id) "
    "SELECT count(*) FROM card_oracle_tag WHERE tag_id IN (SELECT tag_id FROM under)",
]


@pytest.mark.parametrize("query", ALLOWED)
def test_the_ordinary_ways_to_ask_are_all_read(query):
    fence.read(query)


def test_the_projects_own_proving_queries_need_no_part_that_is_not_on_the_lists(root):
    # Those of the tuning side only: nothing about the contender is chosen by the other side.
    library = golden.load(root / golden.TEMPLATES)
    sides = golden.split(library)
    open_side = [one for one in library.templates if sides[one.id] != golden.HELD_BACK]
    queries = [one.query for one in open_side if one.query]
    assert len(queries) == 30
    for query in queries:
        # Its blanks are parameters, which the driver fills in and a model has no use for.
        fence.read(re.sub(r"%\((\w+)\)s", "'1'", query))


# The second wall: a query that nobody read.


@pytest.fixture
def owner(invented_graph, database_url, one_query_is_limited):
    """The graph's owner, on a connection where each step stands as soon as it is taken."""
    with psycopg.connect(database_url, autocommit=True) as connection:
        yield connection


@pytest.fixture
def stands(owner, database_url, schema):
    with fence.standing(owner, database_url, schema) as one:
        yield one


@pytest.mark.db
def test_a_query_brings_back_its_columns_and_its_rows_as_text(stands):
    found = stands.run(
        "SELECT name, mana_value, power_number, first_printed, power IS NULL AS none, NULL AS gap "
        "FROM cards WHERE name = 'Cinderpot Raider'"
    )
    assert found == fence.Result(
        ["name", "mana_value", "power_number", "first_printed", "none", "gap"],
        [["Cinderpot Raider", "1.0", "2", "2020-01-01", "False", None]],
    )
    assert stands.run("SELECT name FROM cards WHERE false") == fence.Result([], [])
    # A number comes as the server writes it: not 1E-7, and no year 2020.0.
    numbers = "SELECT 0.0000001, date_part('year', DATE '2020-01-01'), 9::float4, 2.5::float8"
    assert stands.run(numbers).rows == [["0.0000001", "2020", "9", "2.5"]]
    for query in ALLOWED:
        stands.run(query)


@pytest.mark.db
def test_a_query_is_read_before_it_is_run(stands):
    query = "SELECT current_database() IS NULL"
    assert stands.run_unread(query).rows == [["False"]]  # the login alone lets it through
    said = "the function current_database can't be used here. These can: abs, avg, "
    assert refused(stands.run, query).startswith(said)


@pytest.mark.db
def test_the_login_sees_the_views_and_nothing_else(stands, owner):
    seen = owner.execute(
        "SELECT n.nspname, c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname NOT IN ('pg_catalog', 'information_schema') "
        "AND has_schema_privilege(%(who)s, n.oid, 'USAGE') "
        "AND c.relkind <> 'i' AND has_any_column_privilege(%(who)s, c.oid, 'SELECT')",
        {"who": stands.name},
    ).fetchall()
    assert sorted(seen) == sorted((stands.name, view) for view in fence.VIEWS)
    assert len(seen) == 22
    may_change = owner.execute(
        "SELECT c.oid::regclass FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname NOT IN ('pg_catalog', 'information_schema') AND c.relkind IN ('r', 'v') "
        "AND (has_table_privilege(%(who)s, c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE') "
        "OR has_any_column_privilege(%(who)s, c.oid, 'INSERT, UPDATE'))",
        {"who": stands.name},
    ).fetchall()
    assert may_change == []
    [role] = owner.execute(
        "SELECT rolsuper, rolinherit, rolcreaterole, rolcreatedb, rolreplication, rolbypassrls, "
        "(SELECT count(*) FROM pg_auth_members WHERE member = r.oid), "
        "(SELECT count(*) FROM pg_class WHERE relowner = r.oid) "
        "FROM pg_roles r WHERE rolname = %s",
        (stands.name,),
    ).fetchall()
    assert role == (False, False, False, False, False, False, 0, 0)


@pytest.mark.db
def test_the_views_leave_out_only_where_a_link_was_read_and_what_says_a_label_again(owner, schema):
    left_out = {}
    for view, columns in fence.VIEWS.items():
        rows = owner.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = %s",
            (schema, view),
        ).fetchall()
        there = re.findall(r"\w+", columns)
        for (column,) in rows:
            if column not in there:
                left_out.setdefault(column, []).append(view)
    assert set(left_out) == {
        "source",
        "method",
        "card_source",
        "set_source",
        "slug",
        "annotation",
    }
    assert left_out["slug"] == ["oracle_tags", "art_tags"]
    assert left_out["annotation"] == ["card_oracle_tag", "illustration_art_tag"]


@pytest.mark.db
def test_every_connection_of_the_login_starts_with_its_limits(stands):
    with stands.connect() as connection:
        settings = dict(connection.execute("SELECT name, setting FROM pg_settings").fetchall())
    assert {name: settings[name] for name in fence.SETTINGS} == {
        "default_transaction_read_only": "on",
        "statement_timeout": "20000",
        "idle_in_transaction_session_timeout": "60000",
        "temp_file_limit": "524288",  # in kilobytes
        "max_parallel_workers_per_gather": "0",
        "jit": "off",
        "standard_conforming_strings": "on",
        "client_encoding": "UTF8",
    }
    assert settings["search_path"] == stands.name


@pytest.mark.db
def test_no_function_off_the_list_can_be_reached_as_if_it_were_a_column(stands):
    """The server itself is asked which of its functions work so, that a later version's new ones
    are not missed."""
    with stands.connect() as connection:
        connection.autocommit = True
        names = connection.execute(
            "SELECT DISTINCT proname FROM pg_proc WHERE pronamespace = 'pg_catalog'::regnamespace "
            "AND pronargs - pronargdefaults <= 1 AND pronargs > 0"
        ).fetchall()
        work = set()
        for (name,) in names:
            try:
                connection.execute(f'SELECT x."{name}" FROM (SELECT name AS a FROM cards) x')
                work.add(name)
            except psycopg.Error:
                pass
    assert {"count", "json_agg"} <= work
    assert work - fence.FUNCTIONS == fence.OF_A_ROW
    for name in fence.OF_A_ROW:
        query = f"SELECT x.{name} FROM (SELECT name AS a FROM cards) x"
        assert refused(fence.read, query).startswith(f"the function {name} can't be used here.")
    fence.read("SELECT x.count FROM (SELECT count(*) FROM cards) x")


NOT_ALLOWED = psycopg.errors.InsufficientPrivilege
READ_ONLY = psycopg.errors.ReadOnlySqlTransaction
NOT_NOW = psycopg.errors.ActiveSqlTransaction


@pytest.mark.db
@pytest.mark.parametrize(
    ("query", "why"),
    [
        ("INSERT INTO sets VALUES ('X')", NOT_ALLOWED),
        ("UPDATE cards SET name = 'x'", NOT_ALLOWED),
        ("DELETE FROM cards", NOT_ALLOWED),
        ("CREATE TABLE more (a int)", READ_ONLY),
        ("CREATE TEMP TABLE more (a int)", READ_ONLY),
        ("DROP VIEW cards", READ_ONLY),
        ("ALTER ROLE topdeck NOLOGIN", READ_ONLY),
        ("SELECT name FROM {schema}.cards", NOT_ALLOWED),
        ("SELECT rolpassword FROM pg_authid", NOT_ALLOWED),
        ("SELECT pg_read_file('/etc/passwd')", NOT_ALLOWED),
        ("SELECT pg_ls_dir('/')", NOT_ALLOWED),
        ("SELECT lo_import('/etc/passwd')", NOT_ALLOWED),
        ("COPY (SELECT 1) TO PROGRAM 'id'", NOT_ALLOWED),
        ("COPY (SELECT 1) TO '/tmp/x'", NOT_ALLOWED),
        ("SET ROLE topdeck", NOT_ALLOWED),
        ("SET SESSION AUTHORIZATION topdeck", NOT_ALLOWED),
        ("SELECT set_config('role', 'topdeck', false)", NOT_ALLOWED),
        ("SELECT set_config('temp_file_limit', '-1', false)", NOT_ALLOWED),
        (
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = 'topdeck'",
            NOT_ALLOWED,
        ),
        # The driver sends one statement, and the server takes no second one with it.
        ("SELECT 1; DELETE FROM cards", psycopg.errors.SyntaxError),
        # What is left to a login: things of its own, and its own limits.
        ("SELECT lo_create(424242)", READ_ONLY),
        ("ALTER ROLE {login} SET statement_timeout = 0", READ_ONLY),
        ("ALTER ROLE {login} PASSWORD 'known'", READ_ONLY),
        ("DO $$ BEGIN PERFORM lo_create(424242); END $$", READ_ONLY),
        ("DO $$ BEGIN SET TRANSACTION READ WRITE; END $$", NOT_NOW),
        ("SELECT set_config('transaction_read_only', 'off', false)", NOT_NOW),
        (
            "DO $$ BEGIN PERFORM set_config('default_transaction_read_only', 'off', false); COMMIT;"
            " PERFORM lo_create(424242); END $$",
            psycopg.errors.InvalidTransactionTermination,
        ),
    ],
)
def test_the_login_alone_holds_what_the_reading_would_have_refused(stands, schema, query, why):
    with pytest.raises(Refused) as raised:
        stands.run_unread(query.replace("{schema}", schema).replace("{login}", stands.name))
    assert type(raised.value.__cause__) is why, raised.value


@pytest.mark.db
def test_a_query_only_reads_even_where_the_login_was_not_told_to(
    owner, database_url, schema, monkeypatch
):
    monkeypatch.setitem(fence.SETTINGS, "default_transaction_read_only", "off")
    with fence.standing(owner, database_url, schema) as stands:
        with pytest.raises(Refused) as raised:
            stands.run_unread("SELECT lo_create(424242)")
    assert type(raised.value.__cause__) is READ_ONLY


@pytest.mark.db
def test_a_login_that_lets_itself_write_still_finds_nothing_it_may_change(stands, owner, schema):
    with stands.connect() as connection:
        connection.read_only, connection.autocommit = False, True
        connection.execute("SET default_transaction_read_only = off")
        for query in (
            "INSERT INTO sets VALUES ('X', 'X', 'core', NULL)",
            "UPDATE cards SET name = 'x'",
            "DELETE FROM card_type",
            "DROP VIEW cards",
            "CREATE TABLE more (a int)",
            "CREATE TABLE public.more (a int)",
            f"CREATE TABLE {schema}.more (a int)",
            "CREATE SCHEMA more",
            "CREATE ROLE more",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                connection.execute(query)
    [(name,)] = owner.execute(
        sql.SQL("SELECT name FROM {}.cards WHERE card_id = %s").format(sql.Identifier(schema)),
        (RAIDER,),
    )
    assert name == "Cinderpot Raider"


@pytest.mark.db
def test_a_query_that_runs_too_long_is_ended_by_the_login(owner, database_url, schema, monkeypatch):
    monkeypatch.setitem(fence.SETTINGS, "statement_timeout", "200ms")
    with fence.standing(owner, database_url, schema) as stands:
        started = time.perf_counter()
        said = refused(stands.run_unread, "SELECT pg_sleep(10)")
        assert time.perf_counter() - started < 5
        assert said == "the query took longer than 20 seconds"
        # A count that never ends brings no row back that could be too many.
        endless = (
            "WITH RECURSIVE n AS (SELECT 1 AS a UNION ALL SELECT a FROM n) SELECT count(*) FROM n"
        )
        assert refused(stands.run, endless) == "the query took longer than 20 seconds"


@pytest.mark.db
def test_a_query_the_login_does_not_end_is_ended_from_outside(
    owner, database_url, schema, monkeypatch
):
    monkeypatch.setitem(fence.SETTINGS, "statement_timeout", "0")
    with fence.standing(owner, database_url, schema) as stands:
        started = time.perf_counter()
        said = refused(stands.run_unread, "SELECT pg_sleep(10)", 0.2)
        assert time.perf_counter() - started < 5
        assert said == "the query took longer than 20 seconds"


# One step of six seconds or so: a search for 65,536 letters in five times as many. The server looks
# up only once it is done. It reads a view, and so it holds on to the views as well.
DEAF = (
    "WITH RECURSIVE t(n, x) AS (SELECT 0, 'a' UNION ALL SELECT n + 1, x || x FROM t WHERE n < 16) "
    "SELECT strpos(x || x || x || x || x, 'b' || x), (SELECT count(*) FROM cards) FROM t "
    "WHERE n = 16"
)


@pytest.mark.db
def test_a_query_that_hears_no_clock_is_left_to_the_server_and_the_run_goes_on(
    owner, database_url, schema, monkeypatch
):
    monkeypatch.setitem(fence.SETTINGS, "statement_timeout", "200ms")
    monkeypatch.setattr(fence, "UNHEARD", 0.2)
    monkeypatch.setattr(fence, "LOCK", "200ms")
    at_work = "SELECT count(*) FROM pg_stat_activity WHERE usename = %s AND state = 'active'"
    started = time.perf_counter()
    with fence.standing(owner, database_url, schema) as stands:
        fence.read(DEAF)
        said = refused(stands.run_unread, DEAF, 0.4)
        assert said == "the query took longer than 20 seconds"
        assert stands.left == [DEAF]
        assert owner.execute(at_work, (stands.name,)).fetchone() == (1,)
        assert stands.run("SELECT 1").rows == [["1"]]
    # Its views are still held, so the fence waits for the next run to take it down.
    assert fence.take_down(owner) >= 1
    assert owner.execute(at_work, (stands.name,)).fetchone() == (1,)
    assert time.perf_counter() - started < 5
    deadline = time.monotonic() + 60
    while fence.take_down(owner) and time.monotonic() < deadline:
        time.sleep(0.05)
    there = (
        "SELECT (SELECT count(*) FROM pg_namespace WHERE nspname = %(who)s), "
        "(SELECT count(*) FROM pg_roles WHERE rolname = %(who)s)"
    )
    assert owner.execute(there, {"who": stands.name}).fetchone() == (0, 0)


@pytest.mark.db
def test_a_cancel_that_cannot_be_sent_does_not_keep_the_run_waiting(stands, monkeypatch):
    def lost(self, *, timeout):
        raise psycopg.OperationalError("no way through")

    monkeypatch.setattr(psycopg.Connection, "cancel_safe", lost)
    monkeypatch.setattr(fence, "UNHEARD", 0.1)
    started = time.perf_counter()
    said = refused(stands.run_unread, "SELECT pg_sleep(3)", 0.2)
    assert said == "the query took longer than 20 seconds"
    assert time.perf_counter() - started < 2
    assert stands.left == ["SELECT pg_sleep(3)"]


@pytest.mark.db
def test_a_query_that_hears_the_cancel_is_not_hung_up_on(stands):
    said = refused(stands.run_unread, "SELECT pg_sleep(10)", 0.2)
    assert said == "the query took longer than 20 seconds"
    for clock in threading.enumerate():  # the clock may still be deciding when the query has ended
        if isinstance(clock, threading.Timer):
            clock.join(10)
    assert stands.left == []


@pytest.mark.db
def test_a_clock_that_rings_as_the_rows_come_in_finds_nothing_left_to_end(stands, monkeypatch):
    """A call to stop that comes too late ends whatever is sent next. So nothing is sent."""

    def ended(self):
        raise psycopg.errors.QueryCanceled("canceling statement due to user request")

    with monkeypatch.context() as patch:
        patch.setattr(psycopg.Connection, "commit", ended)
        patch.setattr(psycopg.Connection, "rollback", ended)
        assert stands.run("SELECT 1").rows == [["1"]]
        assert refused(stands.run, "SELECT 1 / 0") == "division by zero"


@pytest.mark.db
def test_no_question_is_begun_once_the_server_was_left_with_four_queries(stands):
    """One begun before that still has its queries run."""
    stands.left.extend(["SELECT 2"] * 3)
    stands.before_a_question()
    stands.left.append("SELECT 2")
    with pytest.raises(fence.StillAtWork) as raised:
        stands.before_a_question()
    assert str(raised.value) == (
        "No new question is taken to a database that may still be at work on queries it did not "
        "end. End those, and the same command goes on from here."
    )
    assert stands.run("SELECT 1").rows == [["1"]]


@pytest.mark.db
def test_an_address_that_brings_limits_of_its_own_does_not_loosen_the_logins(
    owner, database_url, schema, monkeypatch
):
    loose = psycopg.conninfo.make_conninfo(
        database_url,
        options="-c statement_timeout=0 -c default_transaction_read_only=off",
        client_encoding="LATIN1",
    )
    monkeypatch.setenv("PGOPTIONS", "-c statement_timeout=0")
    with fence.standing(owner, loose, schema) as stands, stands.connect() as connection:
        shown = [
            connection.execute(f"SHOW {name}").fetchone()[0]
            for name in ("statement_timeout", "default_transaction_read_only", "client_encoding")
        ]
    assert shown == ["20s", "on", "UTF8"]


@pytest.mark.db
def test_a_query_that_fills_the_disk_is_stopped(owner, database_url, schema, monkeypatch):
    monkeypatch.setitem(fence.SETTINGS, "temp_file_limit", "1MB")
    with fence.standing(owner, database_url, schema) as stands:
        with pytest.raises(Refused) as raised:
            stands.run_unread("SELECT count(*) FROM (SELECT g FROM generate_series(1, 900000) g) x")
    assert type(raised.value.__cause__) is psycopg.errors.ConfigurationLimitExceeded


@pytest.mark.db
@pytest.mark.parametrize(
    "query",
    [
        # Text that doubles as it goes, 60 times over.
        "WITH RECURSIVE n AS (SELECT 'abcdefgh' AS a, 1 AS b UNION ALL SELECT a || a, b + 1 FROM n "
        "WHERE b < 60) SELECT max(length(a)) FROM n",
        # A sum of two, forty deep: the server writes it out in full before it adds anything.
        f"SELECT max(a) FROM {'(SELECT a + a AS a FROM ' * 40}(SELECT 1 AS a) AS b{') AS b' * 40}",
    ],
)
def test_a_query_that_wants_all_the_memory_is_ended_and_the_server_goes_on(stands, owner, query):
    [started] = owner.execute("SELECT pg_postmaster_start_time()").fetchone()
    assert refused(stands.run, query) == "out of memory"
    assert owner.execute("SELECT pg_postmaster_start_time()").fetchone() == (started,)
    assert stands.run("SELECT 1").rows == [["1"]]


ADVICE = (
    " The queries of contender D run only where one query may take 256 MB at most. The database of "
    "docker-compose.yml has that limit; start it with: docker compose up -d --wait"
)


class Server:
    """A server whose limits file says this, or that refuses to read it out."""

    autocommit = True

    def __init__(self, said):
        self.said = said

    def execute(self, query, given=None):
        if "/proc/self/limits" not in query:
            raise AssertionError(f"asked for more: {query}")
        if isinstance(self.said, Exception):
            raise self.said
        head = "Limit                     Soft Limit           Hard Limit           Units     \n"
        size = f"Max data size             {self.said:<21}unlimited            bytes     \n"
        return [
            (head + size + "Max stack size            8388608              unlimited  bytes\n",)
        ]


def test_no_fence_goes_up_where_a_query_could_take_all_the_memory():
    for enough in ("268435456", "1048576"):
        fence.limited(Server(enough))
    for most, said in (
        ("unlimited", "One query could take all of this database's memory."),
        ("268435457", "One query may take 268,435,457 bytes of memory here."),
    ):
        with pytest.raises(fence.NoLimit) as raised, fence.standing(Server(most), "", "graph"):
            pass
        assert str(raised.value) == said + ADVICE
    with pytest.raises(fence.NoLimit) as raised:
        fence.limited(Server(psycopg.errors.InsufficientPrivilege("permission denied")))
    said = "This database doesn't say how much memory one query may take: permission denied."
    assert str(raised.value) == said + ADVICE


def test_the_databases_this_project_starts_have_the_limit():
    assert fence.MEMORY == 256 * 1024 * 1024
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    [ours] = re.findall(r"^    ulimits:\n(?:      #.*\n)*      data: (\d+)$", compose, re.M)
    ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    [theirs] = re.findall(r"^          --ulimit data=(\d+)$", ci, re.M)
    assert int(ours) == int(theirs) == fence.MEMORY


@pytest.mark.db
def test_a_result_too_long_is_refused_and_never_cut(stands, monkeypatch):
    many = "WITH RECURSIVE n AS (SELECT 1 AS a UNION ALL SELECT a + 1 FROM n{}) SELECT a FROM n"
    assert len(stands.run(many.format(" WHERE a < 1000")).rows) == 1_000
    too_many = (
        "the result has more than 1,000 rows. Ask for less: count them, or keep only the rows that "
        "answer the question"
    )
    assert refused(stands.run, many.format(" WHERE a < 1001")) == too_many
    # One that never ends is given up at the same row, and not waited for.
    started = time.perf_counter()
    assert refused(stands.run, many.format("")) == too_many
    assert time.perf_counter() - started < 5
    assert len(stands.run_unread("SELECT repeat('a', 100000)").rows[0][0]) == 100_000
    assert refused(stands.run_unread, "SELECT repeat('a', 50000), repeat('b', 50001)") == (
        "the result holds more than 100,000 characters. Ask for fewer columns"
    )


@pytest.mark.db
def test_a_result_with_too_much_text_says_what_filled_it(stands):
    with pytest.raises(fence.TooLong) as raised:
        stands.run_unread(
            "SELECT n, repeat('a', 40000) AS long, NULL::text AS none, repeat('b', n) AS short "
            "FROM generate_series(1, 9) AS n"
        )
    # Two rows hold 80,005 characters, and the third brings it past the limit.
    assert raised.value.rows == 3
    assert raised.value.columns == [("n", 3), ("long", 120_000), ("none", 0), ("short", 6)]


@pytest.mark.db
def test_an_error_goes_back_in_the_servers_words_with_its_hint(stands):
    assert refused(stands.run, "SELECT nam FROM cards") == (
        'column "nam" does not exist. Perhaps you meant to reference the column "cards.name".'
    )
    assert refused(stands.run, "SELECT 1 / 0") == "division by zero"
    # And in the driver's, where the server sends what Python can't hold.
    assert refused(stands.run, "SELECT make_date(12000, 1, 1)") == (
        "date too large (after year 10K): '12000-01-01'"
    )
    # One that quotes a whole text is cut, or it would go to the model, and be paid for, in full.
    said = refused(stands.run_unread, "SELECT repeat('a', 9000)::int")
    assert said == 'invalid input syntax for type integer: "' + "a" * 260 + " ..."
    said = refused(stands.run_unread, "SELECT repeat('a', 259)::int")
    assert said == 'invalid input syntax for type integer: "' + "a" * 259 + '"'
    assert len(said) == fence.LONGEST_REASON == 300


@pytest.mark.db
def test_a_connection_that_is_lost_is_not_the_querys_doing(stands, owner, monkeypatch):
    connect = fence.Fence.connect

    def cut(self):
        connection = connect(self)
        owner.execute("SELECT pg_terminate_backend(%s, 5000)", (connection.info.backend_pid,))
        return connection

    monkeypatch.setattr(fence.Fence, "connect", cut)
    with pytest.raises(psycopg.OperationalError):
        stands.run("SELECT 1")


# How long it stands.


def left_standing(connection):
    return connection.execute(
        "SELECT (SELECT count(*) FROM pg_namespace WHERE starts_with(nspname, 'topdeck_reader_')), "
        "(SELECT count(*) FROM pg_roles WHERE starts_with(rolname, 'topdeck_reader_'))"
    ).fetchone()


@pytest.mark.db
def test_the_login_is_gone_once_its_run_ends_however_it_ends(owner, database_url, schema):
    before = left_standing(owner)
    with fence.standing(owner, database_url, schema) as stands:
        assert left_standing(owner) == (before[0] + 1, before[1] + 1)
    with pytest.raises(KeyboardInterrupt), fence.standing(owner, database_url, schema):
        raise KeyboardInterrupt
    assert left_standing(owner) == before
    held = "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND pid = pg_backend_pid()"
    assert owner.execute(held).fetchone() == (0,)
    with pytest.raises(psycopg.OperationalError):
        stands.connect()


@pytest.mark.db
def test_the_next_run_clears_away_what_one_that_was_cut_off_left(owner, database_url, schema):
    with psycopg.connect(database_url, autocommit=True) as other:
        left = fence.standing(other, database_url, schema)
        name, backend = left.__enter__().name, other.info.backend_pid
    ended = "SELECT count(*) FROM pg_stat_activity WHERE pid = %s"
    deadline = time.monotonic() + 10
    while owner.execute(ended, (backend,)).fetchone() != (0,) and time.monotonic() < deadline:
        time.sleep(0.05)
    there = "SELECT count(*) FROM pg_roles WHERE rolname = %s"
    assert owner.execute(there, (name,)).fetchone() == (1,)
    with fence.standing(owner, database_url, schema):
        assert owner.execute(there, (name,)).fetchone() == (0,)
    with pytest.raises(psycopg.OperationalError):
        left.__exit__(None, None, None)  # nothing is left for it to do


@pytest.mark.db
def test_a_fence_a_run_left_behind_is_taken_down_and_one_that_stands_is_not(
    owner, database_url, schema
):
    with psycopg.connect(database_url, autocommit=True) as other:
        left = fence.standing(other, database_url, schema)
        stands = left.__enter__()
        assert fence.take_down(owner) >= 1  # the other run holds it
        assert stands.run("SELECT 1").rows == [["1"]]
    # Its run was cut off, so nobody holds it any more.
    deadline = time.monotonic() + 10
    while fence.take_down(owner) and time.monotonic() < deadline:
        time.sleep(0.05)
    with pytest.raises(psycopg.OperationalError):
        stands.connect()
    with pytest.raises(psycopg.OperationalError):
        left.__exit__(None, None, None)  # nothing is left for it to do


@pytest.mark.db
def test_a_fence_put_up_inside_a_transaction_is_refused(invented_graph, database_url):
    connection, schema, _ = invented_graph
    with pytest.raises(ValueError, match="set autocommit first"):
        with fence.standing(connection, database_url, schema):
            pass


@pytest.mark.db
def test_the_graph_is_not_built_again_under_a_contest(
    owner, database_url, schema, card_files, source_files, capsys
):
    folder, *files = card_files

    def build():
        return cli.build_graph(folder, database_url, schema, tuple(files), source_files)

    with fence.standing(owner, database_url, schema) as stands:
        assert build() == 1
        assert capsys.readouterr().out == (
            "A contest is asking its questions of this graph now, or one that ended left a query "
            "running. Build it once that ends. To end such a query: docker compose restart "
            "database\n"
        )
        assert stands.run("SELECT count(*) FROM cards").rows == [["8"]]
    assert build() == 0
