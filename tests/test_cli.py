import re
import shutil
import socket
import sys
import threading
from contextlib import nullcontext
from types import SimpleNamespace

import psycopg
import pytest
from conftest import address_on_this_machine
from psycopg.conninfo import conninfo_to_dict, make_conninfo

import topdeck
from topdeck import graph
from topdeck.cli import count_cards, draw_figures, fetch_cards, main
from topdeck.ground import CHOSEN, ORIGINALS
from topdeck.snapshot import ALL_FILES


def copy_of_the_ground(root, tmp_path):
    for path in (*ORIGINALS, CHOSEN):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / path, target)
    return tmp_path


def test_ground_passes_on_the_repo_as_it_stands(root, capsys):
    assert main(["ground", "--root", str(root)]) == 0
    printed = capsys.readouterr().out
    assert "The 2024 files: 2 of 2 untouched" in printed
    assert "Chosen questions: 108 of 108" in printed
    assert "The ground holds." in printed


def test_ground_fails_when_a_2024_file_changes(root, tmp_path, capsys):
    copy = copy_of_the_ground(root, tmp_path)
    with (copy / next(iter(ORIGINALS))).open("a") as file:
        file.write("# tidied\n")
    assert main(["ground", "--root", str(copy)]) == 1
    printed = capsys.readouterr().out
    assert "1 of 2 untouched" in printed
    assert "is missing or changed" in printed


def test_ground_fails_on_a_badly_formed_question(root, tmp_path, capsys):
    copy = copy_of_the_ground(root, tmp_path)
    with (copy / CHOSEN).open("a") as file:
        file.write("\n1. List the red Goblins\n")
    assert main(["ground", "--root", str(copy)]) == 1
    assert "question mark" in capsys.readouterr().out


def test_ground_explains_a_missing_questions_page(root, tmp_path, capsys):
    copy = copy_of_the_ground(root, tmp_path)
    (copy / CHOSEN).unlink()
    assert main(["ground", "--root", str(copy)]) == 1
    assert "Could not read the chosen questions" in capsys.readouterr().out


def test_fetch_says_what_it_costs_and_waits_for_a_yes(tmp_path, capsys):
    assert main(["cards", "fetch", "--data", str(tmp_path)]) == 0
    printed = capsys.readouterr().out
    for file in ALL_FILES:
        assert f"{file.packed_bytes / 1e6:.1f} MB  {file.snapshot}  {file.filename}" in printed
    assert "131.9 MB" in printed  # all five, in all
    assert printed.strip().splitlines()[-1] == (
        "Nothing was downloaded. Run it again with --yes to fetch them."
    )
    assert list(tmp_path.iterdir()) == []


def test_fetch_with_a_yes_verifies_files_it_already_holds(card_files, source_files, capsys):
    folder, oracle, printings = card_files

    def never(request):
        raise AssertionError("fetch downloaded a file it already had")

    files = (oracle, printings, *source_files)
    assert fetch_cards(folder, agreed=True, files=files, open_url=never) == 0
    printed = capsys.readouterr().out
    assert printed.count("already here, verified") == 5
    assert printed.strip().splitlines()[-1] == (
        f"Every pinned file is in {folder}/ and matches its fingerprint."
    )


def test_fetch_explains_a_file_it_cannot_get(card_files, tmp_path, capsys):
    _, oracle, _ = card_files

    def gone(request):
        raise OSError("404: Not Found")

    assert fetch_cards(tmp_path / "data", agreed=True, files=(oracle,), open_url=gone) == 1
    printed = capsys.readouterr().out
    assert "Could not fetch" in printed and "may be gone" in printed


def test_count_records_then_matches_its_own_record(card_files, tmp_path, capsys):
    folder, oracle, printings = card_files
    record = tmp_path / "results" / "cards.json"
    assert count_cards(folder, record, write=True, files=(oracle, printings)) == 0
    assert count_cards(folder, record, write=False, files=(oracle, printings)) == 0
    printed = capsys.readouterr().out
    assert "8 count as cards" in printed
    assert "Every number matches" in printed


def test_count_fails_when_the_record_says_otherwise(card_files, tmp_path, capsys):
    folder, oracle, printings = card_files
    record = tmp_path / "cards.json"
    count_cards(folder, record, write=True, files=(oracle, printings))
    record.write_text(record.read_text().replace('"cards": 8', '"cards": 9'))
    assert count_cards(folder, record, write=False, files=(oracle, printings)) == 1
    assert "cards: counted 8, recorded 9" in capsys.readouterr().out


@pytest.mark.parametrize(
    "broken, said",
    [
        ('{"broken', "is not valid JSON"),
        ("[]", "is not the shape this command writes"),
    ],
)
def test_count_ends_on_a_plain_sentence_when_its_record_is_broken(
    card_files, tmp_path, capsys, broken, said
):
    folder, oracle, printings = card_files
    record = tmp_path / "cards.json"
    record.write_text(broken)
    assert count_cards(folder, record, write=False, files=(oracle, printings)) == 1
    last = capsys.readouterr().out.strip().splitlines()[-1]
    assert last.startswith(f"The record at {record} {said}")


def test_fetch_says_when_every_file_is_already_here(card_files, source_files, capsys):
    folder, oracle, printings = card_files
    assert fetch_cards(folder, agreed=False, files=(oracle, printings, *source_files)) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "All five pinned files are already here; nothing to download. Run it again with "
        "--yes to check their fingerprints."
    )


def test_count_asks_for_the_files_when_they_are_missing(tmp_path, capsys):
    assert main(["cards", "count", "--data", str(tmp_path)]) == 1
    assert "topdeck cards fetch --yes" in capsys.readouterr().out


def test_without_matplotlib_the_figures_command_says_how_to_get_it(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "matplotlib", None)
    monkeypatch.delitem(sys.modules, "topdeck.figures", raising=False)
    monkeypatch.delattr(topdeck, "figures", raising=False)
    assert draw_figures() == 1
    assert capsys.readouterr().out.strip() == (
        "Drawing needs matplotlib. Install every extra with: uv sync --locked --all-extras"
    )


def test_golden_refuses_templates_that_break_a_rule_before_filling_any(tmp_path, capsys):
    (tmp_path / "broken.toml").write_text(
        '[[template]]\nid = "filter-x"\ntype = "filter"\ntext = "Which cards?"\n'
        'answer = "cards"\nwords = []\nslots = {}\nquery = "SELECT card_id, name FROM cards"\n'
    )
    from topdeck.cli import build_golden

    assert build_golden(tmp_path / "golden.json", False, folder=tmp_path) == 1
    printed = capsys.readouterr().out
    assert "filter has 1 templates, not 12" in printed
    assert printed.strip().splitlines()[-1] == "No question was filled."


def test_golden_explains_an_unreachable_database_in_one_plain_line(root, tmp_path, capsys):
    from topdeck.cli import build_golden

    code = build_golden(
        tmp_path / "golden.json",
        False,
        url="postgresql://topdeck:topdeck@127.0.0.1:1/topdeck",
        folder=root / "questions/templates",
    )
    assert code == 1
    assert capsys.readouterr().out.strip().startswith("Could not reach the database at 127.0.0.1:1")


def test_the_paraphrases_command_checks_the_repos_own_record(root, monkeypatch, capsys):
    monkeypatch.chdir(root)
    assert main(["paraphrases"]) == 0
    last = capsys.readouterr().out.strip().splitlines()[-1]
    assert last.startswith(
        (
            "All 80 paraphrases match results/paraphrases.json",
            "The 40 tuning paraphrases match results/paraphrases.json whole",
        )
    )


@pytest.mark.parametrize("command", ["chosen", "out-of-scope"])
def test_the_new_commands_explain_an_unreachable_database_in_one_plain_line(
    root, monkeypatch, capsys, command
):
    monkeypatch.chdir(root)
    monkeypatch.setenv("TOPDECK_DATABASE_URL", "postgresql://topdeck:topdeck@127.0.0.1:1/topdeck")
    assert main([command]) == 1
    said = capsys.readouterr().out.strip()
    assert said.startswith("Could not reach the database at 127.0.0.1:1")
    assert len(said.splitlines()) == 1


@pytest.fixture
def server():
    """A server that answers whoever connects with the bytes it is given, and then hangs up."""
    listening = socket.create_server(("127.0.0.1", 0))
    listening.settimeout(10)  # so a test that never connects still ends
    threads = []

    def answers(reply):
        def serve():
            caller, _ = listening.accept()
            with caller:
                caller.recv(4096)
                caller.sendall(reply)

        threads.append(threading.Thread(target=serve))
        threads[-1].start()
        return f"127.0.0.1:{listening.getsockname()[1]}"

    yield answers
    for thread in threads:
        thread.join()
    listening.close()


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        # It asks for the password.
        (b"R\0\0\0\x08\0\0\0\x03", "fe_sendauth: no password supplied"),
        # It refuses, in its own language and over two lines.
        (
            b"E\0\0\0\x25SFATALE\0Mil database\nnon esiste\0\0",
            "FATALE: il database; non esiste",
        ),
        (b"", "server closed the connection unexpectedly"),
    ],
)
def test_a_server_that_answers_is_never_said_to_be_down(server, reply, reason):
    place = server(reply)
    with pytest.raises(graph.DatabaseUnreachable) as refused:
        graph.connect(f"postgresql://someone@{place}/cards?sslmode=disable&gssencmode=disable")
    port = place.partition(":")[2]
    assert str(refused.value) == (
        f"Could not reach the database at {place}: "
        f'connection to server at "127.0.0.1", port {port} failed: {reason}. '
        "If it isn't running, start it with: docker compose up -d --wait"
    )


@pytest.mark.parametrize(
    ("address", "place", "reason"),
    [
        (
            "postgresql://someone:secret@127.0.0.1:1/cards",
            "127.0.0.1:1",
            'connection to server at "127.0.0.1", port 1 failed: Connection refused. If',
        ),
        (
            "postgresql://someone:secret@127.0.0.1:99999/cards",
            "127.0.0.1:99999",
            'invalid port number: "99999"',
        ),
        (
            "postgresql://someone:secret@127.0.0.1:1/cards?sslmode=bogus",
            "127.0.0.1:1",
            'invalid sslmode value: "bogus"',
        ),
        ("postgresql://someone:secret@db..example/cards", "db..example:5432", "label empty or"),
    ],
)
def test_why_the_database_was_not_reached_is_said_in_one_line(address, place, reason):
    with pytest.raises(graph.DatabaseUnreachable) as refused:
        graph.connect(address)
    said = str(refused.value)
    assert said.startswith(f"Could not reach the database at {place}: {reason}")
    assert said.endswith(". If it isn't running, start it with: docker compose up -d --wait")
    assert len(said.splitlines()) == 1 and "secret" not in said


SOCKET = r'connection to server on socket "/.+/\.s\.PGSQL\.1" failed: No such file or directory'
DOWN = 'connection to server at "127.0.0.1", port 1 failed: Connection refused'
NO_SOCKET = (
    'connection to server on socket "/nowhere/.s.PGSQL.5432" failed: No such file or directory'
)


@pytest.mark.parametrize("last", [False, True])
def test_every_place_an_address_leads_to_says_why_it_failed(server, last):
    # The driver's first line is the last place's alone, so a refused password could read as a
    # server that is down. A place that is given twice is said once.
    place = server(b"E\0\0\0\x25SFATALE\0Mil database\nnon esiste\0\0")
    port = place.partition(":")[2]
    places = [place, "127.0.0.1:1", "127.0.0.1:1"]
    led_to = f"{place}, 127.0.0.1:1"
    said = [
        f'{place}: connection to server at "127.0.0.1", port {port} failed: FATALE: il database; '
        "non esiste",
        f"127.0.0.1:1: {DOWN}",
    ]
    if last:
        places.reverse()
        led_to = f"127.0.0.1:1, {place}"
        said.reverse()
    with pytest.raises(graph.DatabaseUnreachable) as refused:
        graph.connect(f"postgresql://someone:secret@{','.join(places)}/cards?sslmode=disable")
    assert str(refused.value) == (
        f"Could not reach the database at {led_to}: {'; '.join(said)}. "
        "If it isn't running, start it with: docker compose up -d --wait"
    )


@pytest.mark.parametrize("last", [False, True])
def test_a_socket_that_failed_says_why_beside_a_server_that_did(last):
    places = [("/nowhere", "5432"), ("127.0.0.1", "1")]
    led_to = "the socket /nowhere/.s.PGSQL.5432, 127.0.0.1:1"
    said = [f"the socket /nowhere/.s.PGSQL.5432: {NO_SOCKET}", f"127.0.0.1:1: {DOWN}"]
    if last:
        places.reverse()
        led_to = "127.0.0.1:1, the socket /nowhere/.s.PGSQL.5432"
        said.reverse()
    hosts, ports = (",".join(part) for part in zip(*places, strict=True))
    with pytest.raises(graph.DatabaseUnreachable) as refused:
        graph.connect(f"postgresql://someone:secret@/cards?host={hosts}&port={ports}")
    assert f"database at {led_to}: {'; '.join(said)}. If it isn't running" in str(refused.value)


@pytest.mark.parametrize("order", [(0, 1, 2, 3), (2, 0, 1, 3), (1, 3), (3, 0)])
def test_every_place_a_service_leads_to_says_why_it_failed(server, monkeypatch, tmp_path, order):
    # PostgreSQL's own library goes through them, and the connection that failed knows only the
    # last. So a server that is down, or an address that can't be read, could lend its reason to a
    # server that is up, or be left out.
    port = server(b"E\0\0\0\x25SFATALE\0Mil database\nnon esiste\0\0").partition(":")[2]
    tried = [
        ("127.0.0.1", "", "1", DOWN),
        ("/nowhere", "", "5432", NO_SOCKET),
        ("db.example", "none", "1", 'could not parse network address "none": .+'),
        (
            "127.0.0.1",
            "",
            port,
            f'connection to server at "127.0.0.1", port {port} failed: FATALE: il database; '
            "non esiste",
        ),
    ]
    hosts, addresses, ports, said = zip(*(tried[one] for one in order), strict=True)
    if order[0] == 3:
        said = said[:1]  # the library goes no further than a server that answers
    (tmp_path / "services").write_text(
        f"[mine]\nhost={','.join(hosts)}\nhostaddr={','.join(addresses)}\n"
        f"port={','.join(ports)}\nsslmode=disable\ngssencmode=disable\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PGSERVICEFILE", str(tmp_path / "services"))
    with pytest.raises(graph.DatabaseUnreachable) as refused:
        graph.connect("service=mine")
    assert re.fullmatch(
        f"Could not reach the database: {'; '.join(said)}\\. "
        "If it isn't running, start it with: docker compose up -d --wait",
        str(refused.value),
    )


@pytest.mark.parametrize(
    ("words", "said"),
    [
        # A name that isn't found, before a server that refused.
        (
            'connection failed: could not translate host name "no.example" to address: Name or '
            'service not known\nconnection to server at "localhost" (127.0.0.1), port 5432 failed: '
            'FATAL:  password authentication failed for user "someone"',
            'could not translate host name "no.example" to address: Name or service not known; '
            'connection to server at "localhost" (127.0.0.1), port 5432 failed: '
            'FATAL: password authentication failed for user "someone"',
        ),
        # One name that stands for two addresses. The library's advice is left out.
        (
            'connection failed: connection to server at "localhost" (::1), port 5432 failed: '
            "Connection refused\n\tIs the server running on that host and accepting TCP/IP "
            'connections?\nconnection to server at "localhost" (127.0.0.1), port 5432 failed: '
            'FATAL:  password authentication failed for user "someone"',
            'connection to server at "localhost" (::1), port 5432 failed: Connection refused; '
            'connection to server at "localhost" (127.0.0.1), port 5432 failed: '
            'FATAL: password authentication failed for user "someone"',
        ),
        # One place, tried with encryption and then without, and refused alike: said once.
        (
            'connection failed: connection to server at "127.0.0.2", port 5432 failed: '
            'FATAL:  password authentication failed for user "someone"\n'
            'connection to server at "127.0.0.2", port 5432 failed: '
            'FATAL:  password authentication failed for user "someone"',
            'connection to server at "127.0.0.2", port 5432 failed: '
            'FATAL: password authentication failed for user "someone"',
        ),
        # The driver lists its tries. One that got no answer has its place from the list alone.
        (
            "connection timeout expired\nMultiple connection attempts failed. All failures were:\n"
            "- host: 'db.example', port: None, hostaddr: '127.0.0.2': connection failed: "
            'connection to server at "127.0.0.2", port 5432 failed: FATAL:  SSL encryption\n'
            'connection to server at "127.0.0.2", port 5432 failed: FATAL:  no encryption\n'
            "- host: 'db.example', port: '5432', hostaddr: '127.0.0.3': connection timeout "
            "expired\n- host: None, port: None, hostaddr: '::1': connection timeout expired",
            'connection to server at "127.0.0.2", port 5432 failed: FATAL: SSL encryption; '
            'connection to server at "127.0.0.2", port 5432 failed: FATAL: no encryption; '
            "db.example:5432 (127.0.0.3): connection timeout expired; "
            "[::1]: connection timeout expired",
        ),
        # Sentences that have a full stop of their own, in the middle and at the end.
        (
            'connection failed: connection to server at "127.0.0.2", port 5432 failed: root '
            'certificate file "/root.crt" does not exist.\nEither provide the file, or change '
            "sslmode to disable server certificate verification.",
            'connection to server at "127.0.0.2", port 5432 failed: root certificate file '
            '"/root.crt" does not exist; Either provide the file, or change sslmode to disable '
            "server certificate verification",
        ),
        # Words that nothing here knows, as from a library that speaks another language. The blank
        # line between them says nothing.
        (
            "connection is bad: la connexion a \u00e9chou\u00e9\n\nLe serveur est-il actif ?",
            "la connexion a \u00e9chou\u00e9; Le serveur est-il actif ?",
        ),
    ],
)
def test_every_line_of_a_failure_is_passed_on_whole(monkeypatch, words, said):
    def fails(*args, **kwargs):
        raise psycopg.OperationalError(words)

    monkeypatch.setattr(psycopg, "connect", fails)
    with pytest.raises(graph.DatabaseUnreachable) as refused:
        graph.connect("postgresql://someone:secret@db.example/cards")
    assert str(refused.value) == (
        f"Could not reach the database at db.example:5432: {said}. "
        "If it isn't running, start it with: docker compose up -d --wait"
    )


def test_a_reason_keeps_the_name_of_its_host_when_there_are_several(monkeypatch):
    # The library's own lines give the IP address alone, which a reader can't match to a name.
    def fails(*args, **kwargs):
        raise psycopg.OperationalError(
            "no answer\nMultiple connection attempts failed. All failures were:\n"
            "- host: 'one.example', port: '5432', hostaddr: '127.0.0.2': connection failed: "
            'connection to server at "127.0.0.2", port 5432 failed: Connection refused\n'
            "\tIs the server running on that host and accepting TCP/IP connections?\n"
            "- host: 'two.example', port: '5432', hostaddr: '127.0.0.3': connection failed: "
            'connection to server at "127.0.0.3", port 5432 failed: FATAL:  no such user\n'
            # With encryption and then without, and refused alike: said once.
            'connection to server at "127.0.0.3", port 5432 failed: FATAL:  no such user'
        )

    monkeypatch.setattr(psycopg, "connect", fails)
    with pytest.raises(graph.DatabaseUnreachable) as refused:
        graph.connect("postgresql://someone:secret@one.example:5432,two.example:5432/cards")
    assert str(refused.value) == (
        "Could not reach the database at one.example:5432, two.example:5432: "
        "one.example:5432 (127.0.0.2): "
        'connection to server at "127.0.0.2", port 5432 failed: Connection refused; '
        "two.example:5432 (127.0.0.3): "
        'connection to server at "127.0.0.3", port 5432 failed: FATAL: no such user. '
        "If it isn't running, start it with: docker compose up -d --wait"
    )


@pytest.mark.parametrize("last", [False, True])
def test_a_reason_keeps_the_name_of_its_host_when_another_is_not_found(monkeypatch, last):
    # The driver passes over a name that isn't found, and says nothing of it.
    def looked_up(host, *args, **kwargs):
        if host == "no.example":
            raise socket.gaierror(-2, "Name or service not known")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 1))]

    monkeypatch.setattr(socket, "getaddrinfo", looked_up)
    names = ["db.example:1", "no.example:1"] if last else ["no.example:1", "db.example:1"]
    with pytest.raises(graph.DatabaseUnreachable) as refused:
        graph.connect(f"postgresql://someone:secret@{','.join(names)}/cards")
    assert str(refused.value) == (
        f"Could not reach the database at {', '.join(names)}: db.example:1 (127.0.0.1): {DOWN}. "
        "If it isn't running, start it with: docker compose up -d --wait"
    )


@pytest.mark.parametrize(
    ("address", "settings", "said"),
    [
        ("postgresql://someone:secret@db.example:1/cards", {}, " 'db.example'"),
        ("dbname=cards port=1", {"PGHOST": "db.example"}, ""),  # the driver calls it None
    ],
)
def test_a_name_that_is_not_found_is_said(monkeypatch, address, settings, said):
    def unknown(*args, **kwargs):
        raise socket.gaierror(-2, "Name or service not known")

    monkeypatch.setattr(socket, "getaddrinfo", unknown)
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(graph.DatabaseUnreachable) as refused:
        graph.connect(address)
    assert str(refused.value) == (
        f"Could not reach the database at db.example:1: failed to resolve host{said}: "
        "[Errno -2] Name or service not known. "
        "If it isn't running, start it with: docker compose up -d --wait"
    )


@pytest.mark.parametrize(
    ("address", "settings", "said"),
    [
        ("postgresql://someone:secret@db.example:1/cards", {}, " at db.example:1"),
        # What the address leaves out, PostgreSQL's own library fills in.
        ("dbname=cards", {"PGHOST": "db.example"}, " at db.example:5432"),
        (
            "dbname=cards",
            {"PGHOST": "db.example", "PGPORT": "6543", "PGHOSTADDR": "127.0.0.2"},
            " at db.example:6543 (127.0.0.2)",
        ),
        ("host=db.example", {"PGHOST": "no.example", "PGPORT": ""}, " at db.example:5432"),
        # A password that isn't UTF-8 is no reason to stop with a traceback.
        ("host=db.example", {"PGPASSWORD": "\udce9"}, " at db.example:5432"),
        # Where it was looked for is not known, so no place is made up.
        ("dbname=cards port=1", {}, ""),
        ("service=mine", {"PGHOST": "no.example"}, ""),
        ("dbname=cards", {"PGSERVICE": "mine", "PGHOST": "no.example"}, ""),
        ("host=db.example service=mine", {}, " at db.example"),
    ],
)
def test_a_failure_without_a_word_is_said_by_its_name(monkeypatch, address, settings, said):
    def nothing_said(*args, **kwargs):
        raise psycopg.errors.ConnectionTimeout()

    monkeypatch.setattr(psycopg, "connect", nothing_said)
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(graph.DatabaseUnreachable) as refused:
        graph.connect(address)
    assert str(refused.value) == (
        f"Could not reach the database{said}: ConnectionTimeout. "
        "If it isn't running, start it with: docker compose up -d --wait"
    )


@pytest.mark.db
def test_a_database_that_is_not_there_is_named_with_its_own_server(database_url, monkeypatch):
    # The server it names is the one it was given, not the one set for every other command.
    monkeypatch.setenv(graph.DATABASE_ENV, "postgresql://someone:secret@elsewhere.example:1/other")
    info = {**conninfo_to_dict(database_url), "dbname": "no_such_database_here"}
    with graph.connect(database_url) as connection:
        server = connection.info
        name = server.host if server.host.startswith("/") else f"{server.host}:{server.port}"
    with pytest.raises(graph.DatabaseUnreachable) as refused:
        graph.connect(make_conninfo(**info))
    said = str(refused.value)  # twice, where localhost stands for two addresses of this machine
    assert name in said and "elsewhere" not in said
    assert 'FATAL: database "no_such_database_here" does not exist' in said


@pytest.mark.parametrize(
    "address",
    [
        "someone:secret@127.0.0.1/topdeck",
        # A password typed as it is ends at its first @ or /, and the rest of it is taken for the
        # host, the port or the database's name.
        "postgresql://someone:sec@ret@127.0.0.1/topdeck",
        "postgres://someone:12/secret@127.0.0.1/topdeck",
        "postgresql://someone:secret",
        "postgresql://someone:secret%@127.0.0.1/topdeck",
        "postgresql://someone:secret%aa@127.0.0.1/topdeck",
        "postgresql://someone:my secret@127.0.0.1/topdeck",
        # An @ after the ? may be the password's too: these are a@b?user=c and a@b/c?user=d.
        "postgresql://someone:a@b?user=c@127.0.0.1/topdeck",
        "postgresql://someone:a@b/c?user=d@127.0.0.1/topdeck",
        # An accented letter from a file that isn't in UTF-8, as Python hands it on.
        "postgresql://someone:secr\udce9t@127.0.0.1/topdeck",
    ],
)
def test_an_address_that_cannot_be_read_is_not_repeated(monkeypatch, address):
    # It may hold a password, and PostgreSQL's own words for it repeat what was typed.
    said = (
        "The database's address can't be read. TOPDECK_DATABASE_URL should look like "
        "postgresql://user:password@host:5432/name, with any other %, /, @ or space in it "
        "written %25, %2F, %40 or %20, and the rest in UTF-8"
    )
    monkeypatch.setenv("PGHOST", "db.example")  # what it leaves out isn't known, so isn't told
    with pytest.raises(graph.DatabaseUnreachable) as refused:
        graph.connect(address)
    assert str(refused.value) == said
    assert graph.where(address) == ""
    # Nor do the tests repeat it, when they look for a database to run on.
    monkeypatch.setenv("TOPDECK_REQUIRE_DB", "1")
    with pytest.raises(pytest.fail.Exception) as refused:
        address_on_this_machine(address)
    assert str(refused.value) == f"{said} A database is required here, so this is a failure."


@pytest.mark.parametrize(
    ("address", "place"),
    [
        ("postgresql://someone:s%25e%2Fc%40ret@db.example:6543/cards", "db.example:6543"),
        (
            "postgresql://someone:secret@one.example:1,two.example:2/cards",
            "one.example:1, two.example:2",
        ),
        ("host=one.example,two.example,one.example port=1", "one.example:1, two.example:1"),
        # Without a port it is the library's own, whatever PGPORT says. The library names it.
        ("postgresql://one.example,two.example:2/cards", "one.example, two.example:2"),
        ("host=one.example hostaddr=127.0.0.1,::1", ""),  # each address needs a host's name
        ("host=one.example,/run/pg port=1,2,3", ""),
        ("host=one.example, port=1,2", "one.example:1"),
        ("postgresql://db.example/cards", "db.example:5432"),
        ("postgresql://db.example/cards?application_name=me%40home", "db.example:5432"),
        ("host=db.example dbname=my@cards port=1", "db.example:1"),
        ("host=db.example password=a://b@c/d@e dbname=cards", "db.example:5432"),
        ("host=db.example hostaddr=127.0.0.2 port=1", "db.example:1 (127.0.0.2)"),
        ("hostaddr=::1 port=1", "[::1]:1"),
        ("hostaddr=127.0.0.1,::1 port=1", "127.0.0.1:1, [::1]:1"),
        ("host=/run/pg dbname=cards", "the socket /run/pg/.s.PGSQL.5432"),
        ("host=/run/pg service=mine", "a socket in /run/pg"),
        ("dbname=cards port=1", ""),
    ],
)
def test_an_address_written_as_postgresql_asks_is_read(address, place):
    assert graph.where(address) == place


@pytest.mark.parametrize(
    ("address", "settings", "said"),
    [
        # With no host at all, or an empty one, it is a file of this machine's, and not localhost.
        ("dbname=cards port=1", {}, ": " + SOCKET),
        ("host='' port=1", {"PGHOST": "no.example"}, ": " + SOCKET),
        ("dbname=cards", {"PGHOST": "127.0.0.1", "PGPORT": "1"}, f" at 127.0.0.1:1: {DOWN}"),
        (
            "host=127.0.0.1 port=1",
            {"PGHOST": "no.example", "PGPORT": "2"},
            f" at 127.0.0.1:1: {DOWN}",
        ),
        # A port set to nothing isn't set. The bad sslmode stops it before anything is dialled.
        (
            "host=127.0.0.1 sslmode=bogus",
            {"PGPORT": ""},
            r" at 127\.0\.0\.1:5432: invalid sslmode .+",
        ),
        (
            "host=no.example port=1",
            {"PGHOSTADDR": "127.0.0.1"},
            r" at no\.example:1 \(127\.0\.0\.1\): connection to server at "
            r'"127\.0\.0\.1", port 1 failed: Connection refused',
        ),
        ("dbname=cards port=1", {"PGHOSTADDR": "127.0.0.1"}, f" at 127.0.0.1:1: {DOWN}"),
        ("hostaddr=::1 port=1", {}, r" at \[::1\]:1: .+"),
        # A service's host and port are in a file of the user's.
        ("service=mine", {}, f": {DOWN}"),
        ("dbname=cards", {"PGSERVICE": "mine"}, f": {DOWN}"),
        ("service=nosuch", {}, r': definition of service "nosuch" not found'),
        ("host=127.0.0.1, port=1,1", {}, f" at 127.0.0.1:1: {DOWN}; {SOCKET}"),
        # One name at two addresses is two places.
        (
            "host=one.example,one.example hostaddr=127.0.0.1,::1 port=1",
            {},
            r" at one\.example:1 \(127\.0\.0\.1\), one\.example:1 \(::1\): "
            rf"one\.example:1 \(127\.0\.0\.1\): {DOWN}; one\.example:1 \(::1\): .+",
        ),
        (
            "dbname=cards",
            {"PGHOST": "db..example", "PGPORT": "6543"},
            r" at db\.\.example:6543: .*label empty or.*",
        ),
        ("host=127.0.0.1 port=1", {"PGPASSWORD": "\udce9"}, f" at 127.0.0.1:1: {DOWN}"),
    ],
)
def test_the_place_that_failed_is_the_one_that_was_dialled(
    monkeypatch, tmp_path, address, settings, said
):
    # What an address leaves out is decided by PostgreSQL's own library, and only it knows how.
    (tmp_path / "services").write_text("[mine]\nhost=127.0.0.1\nport=1\n", encoding="utf-8")
    monkeypatch.setenv("PGSERVICEFILE", str(tmp_path / "services"))
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(graph.DatabaseUnreachable) as refused:
        graph.connect(address)
    ending = r"\. If it isn't running, start it with: docker compose up -d --wait"
    assert re.fullmatch("Could not reach the database" + said + ending, str(refused.value))


@pytest.mark.parametrize("given", [None, ""])
def test_an_address_set_to_nothing_is_not_set(monkeypatch, given):
    if given is None:
        monkeypatch.delenv(graph.DATABASE_ENV, raising=False)
    else:
        monkeypatch.setenv(graph.DATABASE_ENV, given)
    assert graph.database_url() == "postgresql://topdeck:topdeck@localhost:5544/topdeck"
    monkeypatch.setenv(graph.DATABASE_ENV, "postgresql://db.example/cards")
    assert graph.database_url() == "postgresql://db.example/cards"


@pytest.mark.parametrize(
    ("there", "here"),
    [("", True), ("127.0.0.1", True), ("::1", True), ("192.0.2.7", False), ("2001:db8::7", False)],
)
def test_the_database_tests_run_only_where_the_connection_lands_on_this_machine(
    monkeypatch, there, here
):
    # The address names no host, so PGHOST or a service may lead it to another machine.
    monkeypatch.setenv("TOPDECK_REQUIRE_DB", "1")
    landed = SimpleNamespace(info=SimpleNamespace(hostaddr=there))
    monkeypatch.setattr(graph, "connect", lambda url: nullcontext(landed))
    if here:
        address = "host='' dbname=cards options='-c statement_timeout=0'"
        assert conninfo_to_dict(address_on_this_machine(address)) == {
            "host": "",  # left blank is left out
            "dbname": "cards",
            # The last one counts, so nobody's own options can let a test wait for ever.
            "options": "-c statement_timeout=0 "
            "-c statement_timeout=20s -c idle_in_transaction_session_timeout=20s",
        }
        return
    with pytest.raises(pytest.fail.Exception) as refused:
        address_on_this_machine("dbname=cards")
    assert str(refused.value) == (
        f"The database tests only run against this machine, not {there}. "
        "A database is required here, so this is a failure."
    )


def test_the_database_tests_refuse_another_machine_by_name_before_they_call_it(monkeypatch):
    def called(url):
        raise AssertionError("it was called")

    monkeypatch.setenv("TOPDECK_REQUIRE_DB", "1")
    monkeypatch.setattr(graph, "connect", called)
    with pytest.raises(pytest.fail.Exception, match="this machine, not db.example"):
        address_on_this_machine("postgresql://db.example/cards")
