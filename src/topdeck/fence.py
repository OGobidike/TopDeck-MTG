"""The fence around contender D: what a model writes is a query from a stranger.

Two walls stand between it and the data, and neither leans on the other:

1. **The reading.** PostgreSQL's own parser takes the query apart, and every part of it must be
   on a list: one SELECT, over the views below, with functions, operators and types that only
   read and work things out. What isn't on the list is refused, so a trick nobody thought of is
   refused with the rest.
2. **The login.** The query runs as a login that may read those views and none of the tables behind
   them, in a transaction that only reads, with a time limit and a limit on the disk it may fill.
   Python holds a second clock, which nothing inside the database can reach. What the server lets
   any login do, such as end another query of its own, is left to the reading.

A server looks up from its work only between steps, and a query can ask for one step that takes
days: a search for a long text in a longer one. Neither clock is heard then. So the second one
hangs up as well: the run goes on without the query, and the server is left to finish it alone.
Once it has been left with a few of those, no new question is begun.

A short query can also ask for more memory than the machine has, and no setting of a login says
how much one may take. That limit is the server's, given to it where it starts, and no fence goes
up on a server without it.

The login lives only as long as it is needed. Every run makes one of its own, with a password
nobody is told, and takes it down at the end. Where a query is still at work then, the next run or
build that starts after it does.

The questions and their true answers are in files, and no database holds them.
"""

from __future__ import annotations

import os
import secrets
import socket
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager, suppress
from dataclasses import dataclass

import pgparse
import psycopg
from psycopg import sql

PREFIX = "topdeck_reader_"
SECONDS = 20  # the longest one query may run
GRACE = 5  # how much later Python's own clock ends it
UNHEARD = 2  # how long the server has to hear that clock before Python hangs up
LEFT = 4  # how many queries the server may be left with before no new question is begun
LOCK = "5s"  # how long taking a fence down waits for a query that still holds on to it
ROWS = 1_000  # a result longer than this is refused, never cut
LETTERS = 100_000  # and so is one with more text than this
LONGEST_QUERY = 5_000
LONGEST_REASON = 300  # an error can quote a whole text, and the model and the record need the start
DISK = "512MB"  # what one query may fill while it sorts
# The most memory of its own one query may take, in bytes: docker-compose.yml starts the server so.
MEMORY = 256 * 1024 * 1024

ADVICE = (
    "The queries of contender D run only where one query may take 256 MB at most. The database of "
    "docker-compose.yml has that limit; start it with: docker compose up -d --wait"
)

# The settings the login starts every connection with. The last two are how the parser reads a
# query, so that the server can't read the same words another way.
SETTINGS = {
    "default_transaction_read_only": "on",
    "statement_timeout": f"{SECONDS}s",
    "idle_in_transaction_session_timeout": "1min",
    "temp_file_limit": DISK,
    "max_parallel_workers_per_gather": "0",
    "jit": "off",  # a compiler that finds no memory left ends the connection, and not the query
    "standard_conforming_strings": "on",
    "client_encoding": "UTF8",
}

_TOUGHNESS = "CASE WHEN toughness ~ '^-?[0-9]+$' THEN toughness::integer END AS toughness_number"

# Every view the login sees: the graph's tables under their own names, less the columns that say
# where a link was read, and less a tag's slug and the notes beside it, which say its label again
# or why it was given. Each is the table's columns, as SQL.
VIEWS = {
    "cards": "card_id, name, layout, mana_cost, mana_value, rules_text, power, power_number, "
    f"toughness, {_TOUGHNESS}, first_printed",
    "card_colour": "card_id, colour",
    "card_colour_identity": "card_id, colour",
    "card_type": "card_id, type",
    "card_supertype": "card_id, supertype",
    "card_subtype": "card_id, subtype",
    "card_keyword": "card_id, keyword",
    "card_legality": "card_id, format, status",
    "faces": "card_id, position, name, mana_cost, rules_text, power, toughness",
    "sets": "code, name, set_type, earliest_printing",
    "printings": "printing_id, card_id, set_code, collector_number, rarity, released_at",
    "artists": "artist_id, name",
    "printing_artist": "printing_id, artist_id",
    "rulings": "ruling_id, card_id, author, published_at, text",
    "oracle_tags": "tag_id, label, description",
    "card_oracle_tag": "card_id, tag_id, weight",
    "oracle_tag_parent": "tag_id, parent_id",
    "illustrations": "illustration_id",
    "printing_illustration": "printing_id, position, illustration_id",
    "art_tags": "tag_id, label, description",
    "illustration_art_tag": "illustration_id, tag_id, weight",
    "art_tag_parent": "tag_id, parent_id",
}

# Functions that read or work something out of what they are given. Left out on purpose: whatever
# waits, sets, locks, reads a file or the server's own state, and whatever makes much out of
# little (generate_series, repeat, string_agg, array_agg).
FUNCTIONS = frozenset(
    "count sum avg min max bool_and bool_or every row_number rank dense_rank first_value "
    "last_value lag lead lower upper initcap length char_length btrim ltrim rtrim replace "
    "split_part substring substr left right position strpos starts_with concat concat_ws "
    "regexp_count regexp_like regexp_substr abs round floor ceil ceiling trunc mod div extract "
    "date_part date_trunc make_date to_char to_date".split()
)
# PostgreSQL reads x.count as count(x) where the table x has no column of that name. These are the
# functions that work so and aren't on the list above, so that they aren't reached that way.
OF_A_ROW = frozenset(
    "any_value array_agg hash_record json_agg json_agg_strict json_build_array jsonb_agg "
    "jsonb_agg_strict jsonb_build_array num_nonnulls num_nulls pg_column_compression "
    "pg_column_size pg_column_toast_chunk_id pg_typeof quote_literal quote_nullable record_out "
    "record_send row_to_json to_json to_jsonb".split()
)
# The comparisons that are written as words go by those words here, as the parser names them.
OPERATORS = frozenset(
    "+ - * / % ^ = <> < > <= >= || ~ ~* !~ !~* ~~ ~~* !~~ !~~*".split()
    + ["BETWEEN", "NOT BETWEEN", "BETWEEN SYMMETRIC", "NOT BETWEEN SYMMETRIC"]
)
TYPES = frozenset(
    "text varchar bpchar int2 int4 int8 numeric float4 float8 bool date uuid interval".split()
)

# The parts a query may have, by the parser's names for them, each with the fields it may use. A
# field whose value is a part without its name says which it is.
PARTS: dict[str, dict[str, str | None]] = {
    "SelectStmt": {
        **dict.fromkeys(
            "distinctClause targetList fromClause whereClause groupClause groupDistinct "
            "havingClause windowClause valuesLists sortClause limitCount limitOffset limitOption "
            "op all".split()
        ),
        "withClause": "WithClause",
        "larg": "SelectStmt",
        "rarg": "SelectStmt",
    },
    "WithClause": dict.fromkeys(["ctes", "recursive"]),
    "CommonTableExpr": dict.fromkeys(["ctename", "aliascolnames", "ctematerialized", "ctequery"]),
    "ResTarget": dict.fromkeys(["name", "val"]),
    "RangeVar": {"relname": None, "inh": None, "relpersistence": None, "alias": "Alias"},
    "RangeSubselect": {"lateral": None, "subquery": None, "alias": "Alias"},
    "JoinExpr": {
        **dict.fromkeys(["jointype", "isNatural", "larg", "rarg", "usingClause", "quals"]),
        "alias": "Alias",
        "join_using_alias": "Alias",
    },
    "Alias": dict.fromkeys(["aliasname", "colnames"]),
    "ColumnRef": {"fields": None},
    "A_Star": {},
    "A_Expr": dict.fromkeys(["kind", "name", "lexpr", "rexpr"]),
    "BoolExpr": dict.fromkeys(["boolop", "args"]),
    "NullTest": dict.fromkeys(["arg", "nulltesttype", "argisrow"]),
    "BooleanTest": dict.fromkeys(["arg", "booltesttype"]),
    "SubLink": dict.fromkeys(["subLinkType", "testexpr", "operName", "subselect"]),
    "CaseExpr": dict.fromkeys(["arg", "args", "defresult"]),
    "CaseWhen": dict.fromkeys(["expr", "result"]),
    "CoalesceExpr": dict.fromkeys(["args"]),
    "MinMaxExpr": dict.fromkeys(["op", "args"]),
    "FuncCall": {
        **dict.fromkeys(
            "funcname args agg_order agg_filter agg_star agg_distinct funcformat".split()
        ),
        "over": "WindowDef",
    },
    "WindowDef": dict.fromkeys(
        "name refname partitionClause orderClause frameOptions startOffset endOffset".split()
    ),
    "SortBy": dict.fromkeys(["node", "sortby_dir", "sortby_nulls"]),
    "TypeCast": {"arg": None, "typeName": "TypeName"},
    "TypeName": dict.fromkeys(["names", "typmods", "typemod", "arrayBounds"]),
    "RowExpr": dict.fromkeys(["args", "row_format"]),
    "A_ArrayExpr": {"elements": None},
    "List": {"items": None},
    "String": {"sval": None},
    "Integer": {"ival": None},
}
# What a part that isn't above is called when a query is refused for it, where the parser's own
# name would tell the model nothing.
PLAIN = {
    "schemaname": "a table's name with a schema before it: write the name alone",
    "catalogname": "a table's name with a database before it: write the name alone",
    "ARRAY_SUBLINK": "ARRAY(SELECT ...), which joins many rows into one list",
    "intoClause": "INTO",
    "lockingClause": "FOR UPDATE or any other lock",
    "SQLValueFunction": "the time, or who is asking",
    "ParamRef": "a parameter such as $1",
    "RangeFunction": "a function as a table",
    "RangeTableSample": "TABLESAMPLE",
    "InsertStmt": "INSERT",
    "UpdateStmt": "UPDATE",
    "DeleteStmt": "DELETE",
    "MergeStmt": "MERGE",
    "agg_within_group": "WITHIN GROUP",
    "CollateClause": "COLLATE",
    "useOp": "ORDER BY ... USING",
    "GroupingSet": "GROUPING SETS, ROLLUP or CUBE",
    "GroupingFunc": "GROUPING(...)",
    "A_Indirection": "a part taken out of a list or a row, as in a[1] or (a).b",
    "XmlExpr": "XML",
}
# Where the parser says a part stood in the text.
PLACES = frozenset(["location", "list_start", "list_end", "rexpr_list_start", "rexpr_list_end"])


class Refused(ValueError):
    """The query was not run, or its result was not taken. The message says why, in words the
    model can use to write another."""


class TooLong(Refused):
    """A result with too much text in it. `rows` is how many rows had come when it was given up,
    and `columns` how many characters each of its columns held by then."""

    def __init__(self, rows: int, columns: list[tuple[str, int]]) -> None:
        super().__init__(
            f"the result holds more than {LETTERS:,} characters. Ask for fewer columns"
        )
        self.rows, self.columns = rows, columns


class NoLimit(RuntimeError):
    """The server sets no limit on the memory one query may take."""


class StillAtWork(RuntimeError):
    """The server was left with as many queries it didn't end as it may be."""


@dataclass(frozen=True)
class Result:
    columns: list[str]  # none of them when no row came back
    rows: list[list[str | None]]  # as text, since a model reads them


# The first wall.


def read(query: str) -> None:
    """Refuse any query but one SELECT made only of the parts on the lists."""
    if len(query) > LONGEST_QUERY:
        raise Refused(f"the query is longer than {LONGEST_QUERY:,} characters")
    if "\0" in query:  # the parser would stop reading here, and the rest would never be looked at
        raise Refused("the query holds a zero character")
    try:
        statements = pgparse.parse(query)
        if len(statements) != 1:
            raise Refused(f"write one statement: this has {len(statements)}")
        [(kind, statement)] = statements[0]["stmt"].items()
        if kind != "SelectStmt":
            raise Refused("write one SELECT, and nothing else")
        named: set[str] = set()
        read_from: set[str] = set()
        _part(kind, statement, named, read_from)
    except pgparse.PGQueryError as error:
        raise Refused(str(error)) from error
    except RecursionError as error:
        raise Refused("the query is nested too deeply") from error
    for name in sorted(read_from - named - VIEWS.keys()):
        raise Refused(f"there is no table {name}")


def _part(kind: str, part: dict, named: set[str], read_from: set[str]) -> None:
    if kind == "A_Const":  # a number, a text, true, false or NULL, and nothing inside it
        return
    fields = PARTS.get(kind)
    if fields is None:
        raise Refused(f"a query here can't use {PLAIN.get(kind, kind)}")
    for field, value in part.items():
        if field in PLACES:
            continue
        if field not in fields:
            raise Refused(f"a query here can't use {PLAIN.get(field, field)}")
        inner = fields[field]
        if inner is not None:
            _part(inner, value, named, read_from)
        else:
            _value(value, named, read_from)
    if kind == "RangeVar":
        read_from.add(part["relname"])
    elif kind == "CommonTableExpr":
        # The server's own tables are named so, and are seen where such a name isn't.
        if part["ctename"].startswith("pg_"):
            raise Refused("no name in WITH may start with pg_")
        named.add(part["ctename"])
    elif kind == "FuncCall":
        _known("function", part["funcname"], FUNCTIONS)
    elif kind == "ColumnRef" and len(part["fields"]) > 1:
        last = part["fields"][-1].get("String", {}).get("sval")
        if last in OF_A_ROW:
            _known("function", part["fields"][-1:], FUNCTIONS)
    elif kind == "TypeName":
        _known("type", part["names"], TYPES)
    elif kind == "A_Expr":
        _known("operator", part["name"], OPERATORS)
    elif kind == "SubLink":
        if part["subLinkType"] == "ARRAY_SUBLINK":
            raise Refused(f"a query here can't use {PLAIN['ARRAY_SUBLINK']}")
        _known("operator", part.get("operName", [{"String": {"sval": "="}}]), OPERATORS)


def _value(value: object, named: set[str], read_from: set[str]) -> None:
    """A plain value, a list, or a part under its own name."""
    if isinstance(value, list):
        for item in value:
            _value(item, named, read_from)
    elif isinstance(value, dict):
        for kind, part in value.items():
            _part(kind, part, named, read_from)


def _known(what: str, names: list[dict], known: frozenset[str]) -> None:
    """A function or a type on the list, named alone or as the server's own, as the parser itself
    writes some of them."""
    *before, name = [name["String"]["sval"] for name in names]
    if before not in ([], ["pg_catalog"]) or name not in known:
        full, these = ".".join([*before, name]), ", ".join(sorted(known))
        raise Refused(f"the {what} {full} can't be used here. These can: {these}")


def shape() -> dict:
    """Everything here that shapes what a query may ask, and what comes back from it."""
    return {
        "views": VIEWS,
        "parts": PARTS,
        "plain": PLAIN,
        "functions": sorted(FUNCTIONS),
        "of_a_row": sorted(OF_A_ROW),
        "operators": sorted(OPERATORS),
        "types": sorted(TYPES),
        "settings": SETTINGS,
        "limits": {
            "seconds": SECONDS,
            "grace": GRACE,
            "unheard": UNHEARD,
            "memory": MEMORY,
            "rows": ROWS,
            "letters": LETTERS,
            "longest_query": LONGEST_QUERY,
            "longest_reason": LONGEST_REASON,
        },
    }


# The second wall.


class Fence:
    """The views and the one login that sees them."""

    def __init__(self, url: str, name: str, password: str) -> None:
        self.name = name
        self.left: list[str] = []  # the queries the server was left to finish alone
        # What an address or the shell asks for by itself would win over the login's own limits.
        self._address = psycopg.conninfo.make_conninfo(
            url, user=name, password=password, options="", client_encoding="UTF8"
        )

    def connect(self) -> psycopg.Connection:
        """A connection as the login, which opens each transaction as one that only reads. Every
        query has a connection of its own, so that nothing a query leaves behind is there for the
        next."""
        connection = psycopg.connect(self._address, connect_timeout=5)
        connection.read_only = True
        return connection

    def before_a_question(self) -> None:
        """StillAtWork once the server is left with too many queries. This is asked before a
        question's first query and never before its second: a run stopped halfway through every
        question would send the next one the same queries again, and that one would stop there
        too."""
        if len(self.left) >= LEFT:
            raise StillAtWork(
                "No new question is taken to a database that may still be at work on queries it "
                "did not end. End those, and the same command goes on from here."
            )

    def run(self, query: str) -> Result:
        """The query's whole result, or Refused with the reason."""
        read(query)
        return self.run_unread(query)

    def run_unread(self, query: str, seconds: float = SECONDS + GRACE) -> Result:
        """The second wall alone. Only the tests call this for a query that wasn't read."""
        # Closed and never committed: a clock that rings just as the rows are in finds nothing more
        # on its way that it could end.
        with closing(self.connect()) as connection:
            over, ending, late = threading.Event(), threading.Lock(), threading.Event()

            def end() -> None:
                late.set()
                with suppress(psycopg.Error):
                    connection.cancel_safe(timeout=UNHEARD)
                over.wait(UNHEARD)
                with ending:
                    if not over.is_set():
                        self.left.append(query)
                        _hang_up(connection)

            clock = threading.Timer(seconds, end)
            clock.daemon = True
            clock.start()
            try:
                return _take(connection, query)
            except psycopg.Error as error:
                if late.is_set() or isinstance(error, psycopg.errors.QueryCanceled):
                    raise Refused(f"the query took longer than {SECONDS} seconds") from error
                # No room, or a limit reached, is the query's doing. A lost connection is not.
                lost = connection.closed or error.sqlstate is None
                if isinstance(error, psycopg.OperationalError) and lost:
                    raise
                raise Refused(_said(error)) from error
            finally:
                clock.cancel()
                with ending:
                    over.set()


def _hang_up(connection: psycopg.Connection) -> None:
    """Cut the connection at this end, while the query's own thread waits on it."""
    with suppress(psycopg.Error, OSError):
        with socket.socket(fileno=os.dup(connection.fileno())) as line:
            line.shutdown(socket.SHUT_RDWR)


def _take(connection: psycopg.Connection, query: str) -> Result:
    """The rows, one at a time, so that a result too long is given up as soon as it is. The
    driver sends the query alone, as one statement: the server itself refuses a second."""
    rows: list[list[str | None]] = []
    held: list[int] = []  # the characters in each column so far
    with connection.cursor() as cursor:
        # A number as the server writes it: 1994 and not 1994.0, 0.0000001 and not 1E-7.
        for number in ("numeric", "float4", "float8"):
            cursor.adapters.register_loader(number, psycopg.types.string.TextLoader)
        taken = cursor.stream(query)
        try:
            for row in taken:
                rows.append([None if value is None else str(value) for value in row])
                here = [len(value or "") for value in rows[-1]]
                held = [sum(both) for both in zip(held, here, strict=True)] if held else here
                if len(rows) > ROWS:
                    raise Refused(
                        f"the result has more than {ROWS:,} rows. Ask for less: count them, or "
                        "keep only the rows that answer the question"
                    )
                if sum(held) > LETTERS:
                    names = [column.name for column in cursor.description]
                    raise TooLong(len(rows), list(zip(names, held, strict=True)))
        finally:
            taken.close()
        return Result([column.name for column in cursor.description or []], rows)


def limited(connection: psycopg.Connection) -> None:
    """Raise NoLimit unless the server ends a query that takes more than MEMORY. The server reads
    its limits out itself: Linux keeps them in a file, and only a superuser may read it this way."""
    try:
        [(limits,)] = connection.execute("SELECT pg_read_file('/proc/self/limits')")
    except psycopg.Error as error:
        said = f"This database doesn't say how much memory one query may take: {_said(error)}."
        raise NoLimit(f"{said} {ADVICE}") from error
    [line] = [line for line in limits.splitlines() if line.startswith("Max data size")]
    most = line.split()[3]
    if most == "unlimited":
        raise NoLimit(f"One query could take all of this database's memory. {ADVICE}")
    if int(most) > MEMORY:
        raise NoLimit(f"One query may take {int(most):,} bytes of memory here. {ADVICE}")


def _said(error: psycopg.Error) -> str:
    said = error.diag.message_primary or str(error)
    if len(said) > LONGEST_REASON:
        said = f"{said[:LONGEST_REASON]} ..."
    return f"{said}. {error.diag.message_hint}" if error.diag.message_hint else said


@contextmanager
def standing(connection: psycopg.Connection, url: str, graph: str) -> Iterator[Fence]:
    """Put the fence up, and take it down at the end, whatever happens in between. The connection
    is the graph's owner's, and may not be in the middle of anything."""
    if not connection.autocommit:
        raise ValueError("the login can't be used before it is committed: set autocommit first")
    limited(connection)
    take_down(connection)
    name, password = PREFIX + secrets.token_hex(4), secrets.token_urlsafe(24)
    login, views = sql.Identifier(name), sql.Identifier(name)
    # Held for as long as this fence stands, so that no other run takes it for a leftover.
    connection.execute("SELECT pg_advisory_lock(hashtext(%s))", (name,))
    try:
        with connection.transaction():
            connection.execute(
                sql.SQL("CREATE ROLE {} LOGIN NOINHERIT PASSWORD {}").format(login, password)
            )
            for setting, value in {**SETTINGS, "search_path": name}.items():
                connection.execute(
                    sql.SQL("ALTER ROLE {} SET {} = {}").format(
                        login, sql.Identifier(setting), value
                    )
                )
            connection.execute(sql.SQL("CREATE SCHEMA {}").format(views))
            for view, columns in VIEWS.items():
                connection.execute(
                    sql.SQL("CREATE VIEW {}.{} AS SELECT {} FROM {}.{}").format(
                        views,
                        sql.Identifier(view),
                        sql.SQL(columns),
                        sql.Identifier(graph),
                        sql.Identifier(view),
                    )
                )
            connection.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(views, login))
            connection.execute(
                sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}").format(views, login)
            )
        yield Fence(url, name, password)
    finally:
        _drop(connection, name)
        connection.execute("SELECT pg_advisory_unlock(hashtext(%s))", (name,))


def take_down(connection: psycopg.Connection) -> int:
    """Take down every fence a run left standing, and none that another run or a query that can't
    be called back still holds. Returns how many of those there are."""
    standing = 0
    left = connection.execute(
        "SELECT nspname FROM pg_namespace WHERE starts_with(nspname, %s)", (PREFIX,)
    ).fetchall()
    for (name,) in left:
        [free] = connection.execute("SELECT pg_try_advisory_lock(hashtext(%s))", (name,)).fetchone()
        if not free:
            standing += 1
            continue
        try:
            standing += not _drop(connection, name)
        finally:
            connection.execute("SELECT pg_advisory_unlock(hashtext(%s))", (name,))
    return standing


def _drop(connection: psycopg.Connection, name: str) -> bool:
    """Take one fence down, unless a query the server never stopped still reads its views. Then
    it is left for the next run to take down. Its password went with the run that made it."""
    login = sql.Identifier(name)
    try:
        with connection.transaction():
            connection.execute(sql.SQL("SET LOCAL lock_timeout = {}").format(LOCK))
            connection.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(login))
            if connection.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,)).fetchone():
                connection.execute(sql.SQL("DROP ROLE {}").format(login))
    except psycopg.errors.LockNotAvailable:
        return False
    return True
