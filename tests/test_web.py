"""The page for questions of one's own, visited over HTTP as a browser would. A stand-in answers
in the model's place, on the invented cards, so nothing here costs money or needs a key."""

import http.client
import json
import os
import re
import signal
import socket
import struct
import threading
import time
from contextlib import contextmanager
from html import unescape
from urllib.parse import urlencode

import psycopg
import pytest
from test_contest_commands import RAIDER, StandIn

from topdeck import claude, cli, contenders, fence, runs, web

ASKED = "Which card has haste?"


@pytest.fixture
def opened(
    invented_graph,
    database_url,
    one_query_is_limited,
    search_schema,
    fake_model,
    root,
    monkeypatch,
    tmp_path,
    capsys,
):
    """The page, open on a free port, and closed at the end as Ctrl+C closes it."""
    monkeypatch.chdir(root)
    _, schema, _ = invented_graph
    assert cli.build_search(None, database_url, schema, search_schema, fake_model) == 0
    capsys.readouterr()
    running, ports = [], set()
    refuse = socket.socket.connect  # what the suite puts in its place

    def only_to_the_page(line, address):
        if address[0] != "127.0.0.1" or address[1] not in ports:
            return refuse(line, address)
        return super(socket.socket, line).connect(address)

    monkeypatch.setattr(socket.socket, "connect", only_to_the_page)

    def opens(model, **others):
        here, ended = threading.Event(), []
        found = {}

        def ready(server):
            found["server"] = server
            ports.add(server.server_port)
            here.set()

        # Only a program's first thread hears signals, so in here the purse is told directly.
        monkeypatch.setattr(runs, "noted", _unnoted)
        settings = opens.settings | {"port": 0, "wait": lambda seconds: None}

        def run():
            ended.append(cli.serve_page(model=model, ready=ready, **settings | others))
            here.set()

        thread = threading.Thread(target=run)
        thread.start()
        assert here.wait(20)
        assert "server" in found, capsys.readouterr().out
        visitor = Visitor(found["server"], thread, ended)
        running.append(visitor)
        return visitor

    opens.folder = tmp_path / "asked"
    opens.settings = {
        "url": database_url,
        "graph_schema": schema,
        "schema": search_schema,
        "make": fake_model,
        "folder": opens.folder,
    }
    yield opens
    for visitor in running:
        visitor.close()


class Slow(StandIn):
    """It answers once it is told to."""

    def __init__(self):
        super().__init__()
        self.started, self.go = threading.Event(), threading.Event()

    def send(self, request):
        self.started.set()
        assert self.go.wait(20)
        return super().send(request)


class _unnoted:
    def __init__(self, purse):
        pass

    def __enter__(self):
        return None

    def __exit__(self, *_):
        return False


class Visitor:
    def __init__(self, server, thread, ended):
        self.server, self.thread, self.ended = server, thread, ended
        self.port = server.server_port

    def send(self, method="GET", path="/", body=None, headers=None):
        line = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            line.request(method, path, body, headers or {})
            answer = line.getresponse()
            return answer, answer.read().decode()
        finally:
            line.close()

    def ask(self, question=ASKED, who="D", headers=None, **fields):
        fields = {"word": self.server.word, "question": question, "who": who} | fields
        kept = {name: value for name, value in fields.items() if value is not None}
        answer, text = self.send("POST", body=urlencode(kept), headers=headers)
        return answer.status, text

    def close(self):
        self.server.desk.purse.pressed = True
        self.thread.join(20)
        assert not self.thread.is_alive()


def seen(text):
    """The page's words as a reader sees them, from the answers on."""
    text = text.split('<div class="answers">')[1].split("<footer>")[0]
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def alert(text):
    return unescape(re.search(r'<p role="alert">(.*?)</p>', text, re.S)[1])


@pytest.mark.db
def test_a_question_is_answered_with_what_it_stands_on_and_kept(opened):
    model = StandIn()
    here = opened(model)
    status, text = here.ask()
    assert status == 200
    assert seen(text) == (
        "The graph writes a query of its own, and answers from its rows Cinderpot Raider It "
        f"calls itself sure . It names no source. The query it wrote {model.query} Rows that came "
        "back: 1 name Cinderpot Raider $0.00040, and 0.0 s of the model's own time"
    )
    assert "Spent on this page: $0.0004 of $1.00" in text
    assert f'required\nplaceholder="Which red creatures with haste cost one mana?">{ASKED}<' in text
    assert '<form method="post" action="/#answers">' in text  # the browser lands on the answer
    assert f'<div id="answers"><h2>{ASKED}</h2>' in text
    [file] = opened.folder.iterdir()
    assert file.name == "page-D-r2.jsonl"
    call, again, answer = runs.read_lines(file)
    assert [call["line"], again["line"], answer["line"]] == ["call", "call", "answer"]
    assert (answer["asked"], answer["cards"]) == (ASKED, [RAIDER])
    assert answer["query"]["written"] == [model.query]

    # The same question again is answered from what was kept, and nothing is kept twice.
    status, text = here.ask(f"  {ASKED}\n")
    assert status == 200 and len(model.sent) == 2
    assert seen(text).endswith("name Cinderpot Raider Asked before, so it cost nothing this time.")
    assert len(runs.read_lines(file)) == 3


@pytest.mark.db
def test_all_four_can_answer_side_by_side(opened):
    model = StandIn()
    status, text = opened(model).ask(who="all")
    assert status == 200 and len(model.sent) == 6
    said = seen(text)
    names = ("The graph", "Search with filters", "Search the five", "Closed book")
    assert sorted(names, key=said.index) == list(names)
    assert said.count("Cinderpot Raider It calls itself sure") == 4
    assert "The filters it set: keywords: Haste. Cards that match: 1." in said
    assert said.count("texts it was handed") == 2
    assert "Spent on this page: $0.0012 of $1.00" in text


@pytest.mark.db
@pytest.mark.parametrize(
    "form, said",
    [
        ({"answer": "list", "items": []}, "An empty list."),
        (
            {"answer": "list", "items": ["Cinderpot Raider", "Flying"], "sure": "unsure"},
            "2 in all. Cinderpot Raider Flying not a card's name It calls itself unsure .",
        ),
        ({"answer": "number", "number": 12345}, "12,345 It calls"),
        ({"answer": "text", "text": "{T}: Add {G}."}, "{T}: Add {G}. It calls"),
        ({"answer": "none"}, "None. It says nothing fits. It calls"),
        ({"answer": "out_of_scope"}, "It says the card data can't answer this. It calls"),
        ({"sources": ["S1", "M"]}, "Sources it names: S1, M (never handed to it)"),
        ({"sources": ["my memory"]}, "Sources it names: my memory (never handed to it)"),
    ],
)
def test_each_kind_of_answer_reads_as_what_it_is(opened, form, said):
    class Answers(StandIn):
        def send(self, request):
            reply = super().send(request)
            whole = json.loads(reply.text) | form
            return claude.Reply(json.dumps(whole), "end_turn", 1_000, 200)

    status, text = opened(Answers()).ask(who="B")
    assert status == 200 and said in seen(text)


@pytest.mark.db
def test_an_answer_cut_short_and_a_query_refused_are_said_so(opened):
    class Cut(StandIn):
        query = "SELECT * FROM pg_authid"

        def send(self, request):
            reply = super().send(request)
            if "query" in request["output_config"]["format"]["schema"]["properties"]:
                return reply
            return claude.Reply(reply.text[:9], "max_tokens", 1_000, 200)

    status, text = opened(Cut()).ask()
    assert status == 200
    assert "No whole answer came back (ran out of room before the answer was whole)." in seen(text)
    assert "SELECT * FROM pg_authid Sent back once: " in seen(text)
    assert "No query could be run. $0.00060, and" in seen(text)


@pytest.mark.db
def test_nothing_that_comes_from_outside_is_ever_code(opened):
    attack = "</textarea><script>alert(1)</script><img src=x onerror='alert(2)'>"

    class Turned(StandIn):
        query = f"SELECT '{attack.replace(chr(39), '')}' AS \"<b>\""

        def send(self, request):
            reply = super().send(request)
            form = json.loads(reply.text)
            if "items" in form:
                form |= {"items": [attack], "sources": [attack]}
            return claude.Reply(json.dumps(form), "end_turn", 1_000, 200)

    here = opened(Turned())
    for who in ("D", "B"):
        status, text = here.ask(attack, who)
        assert status == 200 and "alert(1)" in seen(text)
        assert text.count("<script") == text.count("</script>") == text.count("</textarea>") == 1
        assert "<img" not in text and "<b>&quot;" not in text
        if who == "D":  # the name of a column is the model's own word too
            assert '<th scope="col">&lt;b&gt;</th>' in text


ATTACK = "<img src=x onerror=alert(2)>"


def harmless(text):
    """How often the attack stands in a page, once it is sure that it stands there only as text."""
    assert "<img" not in text
    return text.count("&lt;img src=x onerror=alert(2)&gt;")


def test_every_place_a_text_can_stand_in_writes_it_as_text():
    form = {"answer": "text", "items": [], "text": ATTACK, "sources": [ATTACK], "sure": ATTACK}
    everywhere = contenders.Answered(
        form,
        "end_turn",
        [contenders.Passage("S1", "ruling", "id", ATTACK)],
        filters={"set": {"keywords": [ATTACK]}, "refused": [], "matched": 1, "lines": []},
        query={"written": [ATTACK], "refused": [ATTACK]},
        result=fence.Result([ATTACK], [[ATTACK]]),
    )
    # The answer, its source, how sure it is, the filters, the passage, and four of the query's.
    assert harmless(web._card(web.Said("D", everywhere))) == 9
    listed = everywhere.form | {"answer": "list", "items": [ATTACK], "sources": [], "sure": "sure"}
    only = contenders.Answered(listed, "end_turn", [])
    assert harmless(web._card(web.Said("D", only, (None,)))) == 1
    assert harmless(web._card(web.Said("D", contenders.Answered(None, ATTACK, [])))) == 1
    assert harmless(web._card(web.Said("D", problem=ATTACK))) == 1
    # The question in its box, and the page's own word on it or the heading of the answers.
    assert harmless(web.page("w", "n", 0.0, 1.0, question=ATTACK, problem=ATTACK)) == 2
    said = [web.Said("D", problem="No.")]
    assert harmless(web.page("w", "n", 0.0, 1.0, question=ATTACK, answers=said)) == 2


@pytest.mark.parametrize(
    ("rows", "shown", "said"),
    [(50, 50, "came back: 50<"), (51, 50, "came back: 51. The first 50:<")],
)
def test_a_long_result_is_counted_whole_and_shown_in_part(rows, shown, said):
    result = fence.Result(["n"], [[str(row)] for row in range(rows)])
    asked = {"written": ["SELECT 1"], "refused": []}
    text = web._query(contenders.Answered(None, "end_turn", [], query=asked, result=result))
    assert text.count("<td>") == shown and said in text


@pytest.mark.db
def test_an_answer_the_filter_stopped_is_said_so(opened):
    blocked = claude.Blocked("the API answered 400: Output blocked by content filtering policy")
    status, text = opened(StandIn({"haste": blocked})).ask(who="A")
    why = "No whole answer came back (the API's content filter stopped the answer)."
    assert status == 200 and why in seen(text)


@pytest.mark.db
def test_every_reply_tells_the_browser_to_run_nothing_but_the_page_itself(opened):
    here = opened(StandIn())
    nonces = set()
    for answer, text in (here.send(), here.send(), here.send("POST", body="x")):
        allowed = answer.headers["Content-Security-Policy"]
        nonce = re.search(r"script-src 'nonce-([\w-]+)'", allowed)[1]
        assert allowed == (
            f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; "
            "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
        )
        assert text.count(f'nonce="{nonce}"') == 2
        assert answer.headers["X-Content-Type-Options"] == "nosniff"
        assert answer.headers["Referrer-Policy"] == "no-referrer"
        assert answer.headers["Cache-Control"] == "no-store"
        assert answer.headers["Content-Type"] == "text/html; charset=utf-8"
        nonces.add(nonce)
    assert len(nonces) == 3


@pytest.mark.db
def test_the_page_answers_on_this_machine_and_to_its_own_name_only(opened):
    model = StandIn()
    here = opened(model)
    assert here.server.server_address[0] == "127.0.0.1"
    port = here.port
    for name in (
        "elsewhere.example",
        f"elsewhere.example:{port}",
        "127.0.0.1",
        "",
        f"[::1]:{port}",
    ):
        answer, text = here.send(headers={"Host": name})
        assert answer.status == 421 and here.server.word not in text
        assert here.ask(headers={"Host": name})[0] == 421
    assert here.send("GET", "/favicon.ico")[0].status == 404
    assert here.send("POST", "/elsewhere", "x")[0].status == 404
    assert here.send("PUT")[0].status == 501
    assert model.sent == []
    assert here.send(headers={"Host": f"localhost:{port}"})[0].status == 200


@pytest.mark.db
@pytest.mark.parametrize(
    "fields, status, why",
    [
        (
            {"word": None},
            403,
            "The page was started again since you opened it. Nothing was asked: ask again.",
        ),
        (
            {"word": "guessed"},
            403,
            "The page was started again since you opened it. Nothing was asked: ask again.",
        ),
        ({"word": "é"}, 403, None),
        ({"question": None}, 400, "A question has 1 to 500 characters. Nothing was asked."),
        ({"question": " \n\u200b "}, 400, "A question has 1 to 500 characters. Nothing was asked."),
        ({"question": "a" * 501}, 400, "A question has 1 to 500 characters. Nothing was asked."),
        ({"who": None}, 400, "Choose who answers."),
        ({"who": "E"}, 400, "Choose who answers."),
        ({"question": "a" * 10_000}, 400, "That was not this page's form, so nothing was asked."),
        ({"b": 1, "c": 2}, 400, "That was not this page's form, so nothing was asked."),
    ],
)
def test_a_form_that_is_not_the_pages_own_asks_nothing(opened, fields, status, why):
    model = StandIn()
    found, text = opened(model).ask(**fields)
    assert (found, model.sent) == (status, [])
    if why:
        assert alert(text) == why


@pytest.mark.db
@pytest.mark.parametrize(
    "body, headers",
    [
        (b"question=\xff", {}),
        (b"question=%FF", {}),
        (b"", {"Content-Length": "-1"}),
        (b"", {"Content-Length": "\u0663".encode().decode("latin-1")}),
        (b"", {"Content-Length": "ten"}),
        (b"", {"Content-Length": "9" * 5_000}),  # more digits than Python reads as a number
    ],
)
def test_a_body_that_is_no_form_is_refused_in_plain_words(opened, body, headers):
    model = StandIn()
    answer, text = opened(model).send("POST", body=body, headers=headers)
    assert answer.status == 400 and model.sent == []
    assert alert(text) == "That was not this page's form, so nothing was asked."


@contextmanager
def by_hand(here, *sent):
    """A visit sent byte by byte, as no browser would."""
    with socket.create_connection(("127.0.0.1", here.port), timeout=20) as line:
        for part in sent:
            line.sendall(part)
        yield line


def posted(here, body, length):
    return (
        f"POST / HTTP/1.1\r\nHost: 127.0.0.1:{here.port}\r\nContent-Length: {length}\r\n\r\n{body}"
    ).encode()


@pytest.mark.db
def test_a_form_cut_off_on_its_way_is_not_asked(opened):
    model = StandIn()
    here = opened(model)
    whole = urlencode({"word": here.server.word, "who": "A", "question": ASKED})
    with by_hand(here, posted(here, whole, len(whole) + 1)) as line:
        line.shutdown(socket.SHUT_WR)
        reply = line.makefile().read()
    assert reply.startswith("HTTP/1.0 400") and model.sent == []
    assert alert(reply) == "That was not this page's form, so nothing was asked."


@pytest.mark.db
def test_a_visitor_who_says_nothing_is_let_go(opened, monkeypatch):
    assert web.Visit.timeout == 10
    monkeypatch.setattr(web.Visit, "timeout", 0.1)
    with by_hand(opened(StandIn())) as line:
        assert line.recv(1) == b""  # closed from the other end


@pytest.mark.db
def test_closing_the_page_waits_for_no_one_who_is_still_sending(opened):
    here = opened(StandIn())
    with by_hand(here, posted(here, "question=", 1_000)) as line:
        while not here.server._visits:
            time.sleep(0.01)
        before = time.monotonic()
        here.close()
        assert time.monotonic() - before < 5  # and it would have been heard for 10
        assert b"HTTP/1.0 400" in line.recv(100)
    assert here.ended == [0] and not here.server._visits


def asks_and_leaves(here, model):
    """A browser closed before its answer comes: the line is cut, and not just ended."""
    whole = urlencode({"word": here.server.word, "who": "A", "question": ASKED})
    with by_hand(here, posted(here, whole, len(whole))) as line:
        assert model.started.wait(20)
        line.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))


@pytest.mark.db
def test_an_answer_is_kept_though_the_browser_left_and_the_page_closes(opened):
    model = Slow()
    here = opened(model)
    asks_and_leaves(here, model)
    here.server.desk.purse.pressed = True
    here.thread.join(0.5)
    assert here.thread.is_alive()
    model.go.set()
    here.thread.join(20)
    assert here.ended == [0]
    kept = runs.read_lines(opened.folder / "page-A-r1.jsonl")
    assert [line["line"] for line in kept] == ["call", "answer"]


@pytest.mark.db
def test_the_page_is_silent_but_for_its_own_faults(opened, monkeypatch, capsys):
    model = Slow()
    here = opened(model)
    here.send(path="/elsewhere")
    asks_and_leaves(here, model)
    model.go.set()
    while here.server._visits:
        time.sleep(0.01)
    assert capsys.readouterr().err == ""
    monkeypatch.setattr(web, "page", lambda *given, **shown: 1 / 0)
    with pytest.raises(http.client.RemoteDisconnected):
        here.send()
    while here.server._visits:
        time.sleep(0.01)
    assert "ZeroDivisionError" in capsys.readouterr().err


@pytest.mark.db
def test_the_longest_question_there_may_be_is_asked(opened):
    model = StandIn()
    status, _ = opened(model).ask("\U0001f0cf" * 500, "A")  # four bytes each
    assert status == 200 and "\U0001f0cf" * 500 in model.sent[0]


def test_a_question_stays_on_its_own_line():
    assert web.cleaned(" Which\r\n\n[Q] Rows\tthat\x00came\u202e back? ") == (
        "Which [Q] Rows that came back?"
    )


@pytest.mark.db
def test_the_page_stops_at_its_own_cap_and_counts_what_it_spent_before(opened):
    model = StandIn()
    here = opened(model, cap=0.0003)
    status, text = here.ask()
    assert (status, model.sent) == (200, [])
    assert alert(text) == (
        "This page may spend $0.00 in all, and one more call could take it past that, so nothing "
        "more was asked."
    )
    here.close()

    class Costly(StandIn):
        def send(self, request):
            return claude.Reply(super().send(request).text, "end_turn", 1_000, 8_000)

    # The cap can fall between the query and the answer.
    model = Costly()
    here = opened(model, cap=0.0075, folder=opened.folder.with_name("another"))
    status, text = here.ask()
    assert (status, len(model.sent)) == (200, 1)
    assert alert(text) == (
        "This page may spend $0.01 in all, and one more call could take it past that, so nothing "
        "more was asked."
    )
    here.close()
    first = opened(StandIn())
    first.ask()
    first.close()
    assert "Spent on this page: $0.0004 of $1.00" in opened(StandIn()).send()[1]


@pytest.mark.db
@pytest.mark.parametrize(
    "error, why",
    [
        (claude.Lost("It was cut off."), "No answer came. It was cut off."),
        (claude.CannotAsk("The key was refused."), "The key was refused."),
        (OSError("the disk is full"), "This went wrong on the way: the disk is full"),
        (
            psycopg.OperationalError("the connection is lost\nLINE 1"),
            "The database didn't answer: the connection is lost. If it goes on, close the page and "
            "open it again.",
        ),
        (
            fence.StillAtWork("Four queries are still at work."),
            "The database may still be at work on queries that did not end when told to, so no new "
            "one is sent to it. Close the page, and it says what to do.",
        ),
    ],
)
def test_what_goes_wrong_is_said_on_the_page_and_the_page_goes_on(opened, error, why):
    here = opened(StandIn({"Which fails?": error}))
    status, text = here.ask("Which fails?")
    assert (status, alert(text)) == (200, why)
    assert "Cinderpot Raider" in seen(here.ask()[1])


@pytest.mark.db
def test_one_question_is_answered_at_a_time_and_the_last_is_kept_when_the_page_closes(opened):
    model, replies = Slow(), []
    here = opened(model)
    asking = threading.Thread(target=lambda: replies.append(here.ask(who="A")))
    asking.start()
    assert model.started.wait(20)
    status, text = here.ask("Another?", "A")
    assert status == 503
    assert alert(text) == "Another question is being answered. Ask again when it is done."

    # Closed meanwhile: it waits for the call that is out, and keeps its reply.
    here.server.desk.purse.pressed = True
    here.thread.join(1)
    assert here.thread.is_alive()
    model.go.set()
    here.thread.join(20)
    asking.join(20)
    assert here.ended == [0] and replies[0][0] == 200
    assert [line["line"] for line in runs.read_lines(opened.folder / "page-A-r1.jsonl")] == [
        "call",
        "answer",
    ]


@pytest.mark.db
def test_a_question_half_done_when_the_page_closes_asks_nothing_more(opened):
    class Closing(StandIn):
        """The page is closed while its first call is out."""

        def send(self, request):
            here.server.desk.purse.pressed = True
            return super().send(request)

    model = Closing()
    here = opened(model)
    status, text = here.ask()  # D's query, and then the answer that is no longer asked for
    assert (status, len(model.sent)) == (200, 1)
    assert alert(text) == "The page is closing, so nothing more is asked."
    here.close()
    assert here.ended == [0]
    [call] = runs.read_lines(opened.folder / "page-D-r2.jsonl")
    assert call["line"] == "call"  # paid for, so it is kept


@pytest.mark.db
def test_the_command_says_where_the_page_is_and_takes_its_fence_down(opened, database_url, capsys):
    def logins():
        with psycopg.connect(database_url) as connection:
            rows = connection.execute(
                "SELECT rolname FROM pg_roles WHERE rolname LIKE %s", (fence.PREFIX + "%",)
            )
            return {name for (name,) in rows}

    before = logins()  # of other runs on the same server
    here = opened(StandIn())
    assert len(logins() - before) == 1
    assert capsys.readouterr().out == (
        f"The page is open at http://127.0.0.1:{here.port}/ on this machine, and nowhere else.\n"
        "Every question asked on it spends money. Spent on it so far: $0.0000. Its cap is $1.00, "
        "and the contest's own is apart from it.\n"
        "Ctrl+C closes it.\n"
    )
    here.ask()
    here.close()
    assert here.ended == [0]
    assert capsys.readouterr().out == "\nThe page is closed. $0.0004 is spent on it in all.\n"
    assert logins() <= before


@pytest.mark.db
def test_closing_the_page_says_which_queries_never_ended(opened, capsys):
    here = opened(StandIn())
    here.server.desk.cards._fence.left.append(None)
    capsys.readouterr()
    here.close()
    assert capsys.readouterr().out.startswith(
        "\nQueries of D's that did not end when told to: 1. The database may still be at work on "
        f"them. {cli.END_A_QUERY}\n"
    )


@pytest.mark.db
def test_a_second_page_and_a_taken_port_are_refused_in_plain_words(opened, capsys, tmp_path):
    here = opened(StandIn())

    def never(server):  # a page that did open would wait here for good
        pytest.fail("a second page opened")

    settings = opened.settings | {"model": StandIn(), "ready": never}
    capsys.readouterr()
    assert cli.serve_page(0, **settings) == 1
    assert capsys.readouterr().out == (
        "Another run is going on in this folder. Wait for it to end.\n"
    )
    settings["folder"] = tmp_path / "other"
    assert cli.serve_page(here.port, **settings) == 1
    assert capsys.readouterr().out == (
        f"The page can't open on port {here.port}: [Errno 98] Address already in use. Try another "
        "one with: topdeck serve --port\n"
    )


def test_without_a_key_the_page_does_not_open(root, monkeypatch, capsys):
    monkeypatch.chdir(root)
    assert cli.main(["serve"]) == 1
    assert capsys.readouterr().out.strip() in (claude.NO_KEY, claude.NOT_INSTALLED)


@pytest.mark.parametrize("port", ["0", "80", "65536", "-1", "x", "\u0668\u0668\u0668\u0668"])
def test_a_port_that_cannot_be_opened_is_refused(port, capsys):
    with pytest.raises(SystemExit):
        cli.main(["serve", f"--port={port}"])
    assert "a port is a number from 1024 to 65535" in capsys.readouterr().err


def test_ctrl_c_closes_the_page_without_a_word_from_python():
    """The loop itself, in this first thread, which is the only one that hears signals."""

    class Quiet:
        visits = 0

        def handle_request(self):
            Quiet.visits += 1
            time.sleep(0.01)

        def server_close(self):
            Quiet.closed = True

    purse = runs.Purse(0.0)
    before = signal.getsignal(signal.SIGINT)
    timer = threading.Timer(0.2, lambda: os.kill(os.getpid(), signal.SIGINT))
    signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        web.serve(Quiet(), purse, timer.start)
        assert purse.pressed and purse.closed.is_set() and Quiet.closed and Quiet.visits
    finally:
        timer.join()
        signal.signal(signal.SIGINT, before)
