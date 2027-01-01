"""Rules every test runs under: no key, no internet and no money."""

import gzip
import hashlib
import ipaddress
import json
import os
import re
import socket
import uuid
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
from psycopg import sql

from topdeck import claude, fence, graph, runs
from topdeck.census import load_cards
from topdeck.snapshot import BulkFile, fingerprint

ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures"


class Panicked(psycopg.errors.DiskFull):
    """What the driver raises when a server panics, as a real one did with no room left for its
    log. The code is the same as when a table has no room, and only the severity tells them
    apart."""

    diag = SimpleNamespace(severity_nonlocalized="PANIC")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Fail any test that tries to open a network connection from Python.

    This closes the door every later phase could spend money through: urllib, an HTTP
    client, a model's SDK. The database tests are not stopped by it, because the
    PostgreSQL driver connects through its own C library and never touches Python's
    socket. They are kept local by the `database_url` fixture below, which refuses any
    host that isn't this machine.
    """

    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to reach the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture(autouse=True)
def only_what_the_address_says(request, monkeypatch):
    """PGHOST, PGSERVICE and the like fill in what an address leaves out. The tests with a real
    database may need them to find it, and no other test may hear them."""
    if not request.node.get_closest_marker("db"):
        for name in [name for name in os.environ if name.startswith("PG")]:
            monkeypatch.delenv(name)
        monkeypatch.setenv("PGPASSFILE", "/nowhere")


@pytest.fixture(autouse=True)
def no_real_key(tmp_path, monkeypatch):
    """Whoever runs the tests may have a real key, in the terminal or in the repo's .env file. No
    test may find it: a test that needs a key makes one up."""
    monkeypatch.delenv(claude.KEY, raising=False)
    monkeypatch.setattr(claude, "ENV_FILE", tmp_path / "no-real-key" / ".env")


@pytest.fixture
def root() -> Path:
    return ROOT


def read_fixture(name: str) -> list[dict]:
    lines = (FIXTURES / name).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


@pytest.fixture
def invented() -> dict[str, dict]:
    """The invented Oracle entries, by name."""
    return {entry["name"]: entry for entry in read_fixture("oracle.jsonl")}


@pytest.fixture
def invented_printings() -> list[dict]:
    return read_fixture("printings.jsonl")


def pack(source: Path, target: Path) -> BulkFile:
    """Gzip a fixture the way Scryfall packs its files, and pin the result."""
    with target.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as packed:
        packed.write(source.read_bytes())
    return BulkFile(
        name=target.stem,
        filename=target.name,
        url=f"https://example.invalid/{target.name}",
        packed_bytes=target.stat().st_size,
        sha256=fingerprint(target),
    )


@pytest.fixture
def card_files(tmp_path) -> tuple[Path, BulkFile, BulkFile]:
    """A folder holding the invented cards, packed and pinned like the real files."""
    oracle = pack(FIXTURES / "oracle.jsonl", tmp_path / "oracle.jsonl.gz")
    printings = pack(FIXTURES / "printings.jsonl", tmp_path / "printings.jsonl.gz")
    return tmp_path, oracle, printings


@pytest.fixture
def source_files(card_files) -> tuple[BulkFile, BulkFile, BulkFile]:
    """The invented rulings, Oracle Tags and Art Tags, packed and pinned beside the cards."""
    folder = card_files[0]
    return tuple(
        pack(FIXTURES / f"{name}.jsonl", folder / f"{name}.jsonl.gz")
        for name in ("rulings", "oracle_tags", "art_tags")
    )


LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
# Set in CI, and by anyone who wants a missing database to fail the run, not skip.
REQUIRE_DATABASE = "TOPDECK_REQUIRE_DB"


def database_required() -> bool:
    return bool(os.environ.get("CI") or os.environ.get(REQUIRE_DATABASE))


def without_database(reason: str):
    """Skip a database test, or fail it when a database is required.

    A skipped test still leaves pytest's exit code at 0, so in CI a skip could hide a
    broken database. There, and wherever TOPDECK_REQUIRE_DB is set, it fails instead.
    """
    if database_required():
        pytest.fail(f"{reason} A database is required here, so this is a failure.", False)
    pytest.skip(f"{reason} The database tests did not run.")


# A test that waits for a lock nobody lets go of, or for a transaction nobody ends, fails after
# this long, and the tests after it still run.
NEVER_FOR_EVER = "-c statement_timeout=20s -c idle_in_transaction_session_timeout=20s"


@pytest.fixture(scope="session")
def database_url() -> str:
    """The address of a local PostgreSQL to test against: TOPDECK_DATABASE_URL, or the
    same default the commands use, the database docker-compose.yml starts."""
    return address_on_this_machine(graph.database_url())


def address_on_this_machine(url: str) -> str:
    """The address to test at, with its limits, once a connection there has shown that it leads
    to a database on this machine."""
    given = graph._read_address(url) or {}  # connect says what is wrong with any other
    host = given.get("host") or "localhost"
    if host not in LOCAL_HOSTS and not host.startswith("/"):
        without_database(f"The database tests only run against this machine, not {host}.")
    try:
        with graph.connect(url) as connection:
            there = connection.info.hostaddr  # empty for a socket, which is always this machine's
    except graph.DatabaseUnreachable as error:
        without_database(str(error))
    # What the address leaves out, PGHOST and the like fill in, and may lead anywhere.
    if there and not ipaddress.ip_address(there).is_loopback:
        without_database(f"The database tests only run against this machine, not {there}.")
    given["options"] = f"{given.get('options', '')} {NEVER_FOR_EVER}".strip()
    return psycopg.conninfo.make_conninfo(**given)


@pytest.fixture
def one_query_is_limited(database_url) -> None:
    """No fence goes up on a server where one query could take all of the memory."""
    with psycopg.connect(database_url, autocommit=True) as connection:
        try:
            fence.limited(connection)
        except fence.NoLimit as error:
            without_database(str(error))


@pytest.fixture
def schema(database_url) -> str:
    """A schema of this test's own, dropped when the test ends, with the search's beside it."""
    name = f"test_{uuid.uuid4().hex[:16]}"
    yield name
    search = name + "_search"
    with psycopg.connect(database_url, autocommit=True) as connection:
        for doomed in (name, name + "_build", search, search + "_build", search + "_sample"):
            connection.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(doomed))
            )


@pytest.fixture
def invented_graph(database_url, schema, card_files, source_files):
    """The invented cards, their rulings and tags, loaded as a graph. Yields an open
    connection, the schema and the row counts."""
    folder, oracle, printings_file = card_files
    cards, _ = load_cards(folder, oracle, printings_file)
    printings = graph.read_printings(folder, cards, printings_file)
    sources = graph.read_sources(folder, cards, printings, source_files)
    with psycopg.connect(database_url) as connection:
        counts = graph.build(connection, cards, printings, schema, sources)
        connection.commit()
        yield connection, schema, counts


# Folders that hold nothing of the repo's own: tools, caches, downloads and the files Git
# ignores, such as the sealed halves and the key's own file: a test that read it could print it.
NOT_THE_REPO = frozenset(
    ".git .venv .env sealed data marking .pytest_cache .ruff_cache __pycache__".split()
)


def as_first_told(words: str) -> str:
    """Version 2's instructions with contender D's second revision taken out of them, and with all
    that contender E is told, so that what was asked under the first can be walked through again."""
    for now, then in (
        ("Where it asks how something works and names no card,", "Where it names no card,"),
        (
            "A question that asks which cards do something is answered from the cards' own rules "
            "texts. Bring back the name and the rules text, one row for each card, and leave the "
            "rulings out: joined to a card, they repeat its text once for every ruling.\n\n",
            "",
        ),
        ("\ntoo_long = ", "\n# "),
    ):
        assert words.count(now) == 1, now
        words = words.replace(now, then)
    for start, end in (('\nE = "', "\n[filters]\n"), ("\n[plan]\n", "\n# The shared meanings ")):
        before, found, rest = words.partition(start)
        taken, ended, after = rest.partition(end)
        assert found and ended and "\n[" not in taken
        words = before + ended + after
    words, second, last = words.partition("\n[[revision]]\nnumber = 2\n")
    assert second and last.count("\n[[revision]]\n") == 1 and "\nnumber = 3\n" in last
    return words


def repo_texts(root: Path):
    """Every text file of the repo, as (path, text)."""
    for path in sorted(root.rglob("*")):
        if not path.is_file() or NOT_THE_REPO & set(path.relative_to(root).parts):
            continue
        try:
            yield path, path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue


def written_texts(root: Path):
    """The same without the contenders' kept replies. Those are kept as they came, so an answer
    to "What does this card do?" holds that card's text, and card texts share wording with the
    rules."""
    for path, text in repo_texts(root):
        if root / runs.FOLDER not in path.parents:
            yield path, text


class FakeEmbedder:
    """A stand-in for the embedding model, copied from The Disease Division's tests: each word
    lights one of 384 slots, so shared words mean close vectors. Deterministic, instant, and it
    never downloads anything. `file` is the stand-in for the model's file."""

    model = "fake-words-384"

    def __init__(self, file: Path | None = None) -> None:
        self._file = file

    def _vector(self, text):
        import numpy as np

        vector = np.zeros(384, dtype=np.float32)
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 384] += 1.0
        norm = np.linalg.norm(vector)
        return vector / norm if norm else vector

    def passages(self, texts):
        return [self._vector(text) for text in texts]

    def question(self, text):
        return self._vector(text)

    def file(self) -> Path:
        return self._file


@pytest.fixture
def fake_model(tmp_path):
    """A make() for the commands: it hands back the stand-in, whose model file is a few bytes
    of a throwaway folder, and remembers every call."""
    model_file = tmp_path / "fake-model.onnx"
    model_file.write_bytes(b"a stand-in for the model's file")
    calls = []

    def make(download: bool = False):
        calls.append(download)
        return FakeEmbedder(model_file)

    make.calls = calls
    make.model_file = model_file
    return make


@pytest.fixture
def search_schema(schema) -> str:
    """A schema of this test's own for the search. The `schema` fixture drops it, and its
    scratch schemas, at the end: after the graph's connection has closed, so no open
    transaction holds a lock the drop must wait for."""
    return f"{schema}_search"
