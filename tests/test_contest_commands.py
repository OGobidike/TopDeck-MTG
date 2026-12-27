"""The two contest commands, end to end: a stand-in answers in the model's place, on the invented
cards, so nothing here costs money or needs a key."""

import json
import re
import signal
import sys
import threading
from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace

import psycopg
import pytest
from conftest import database_required

from topdeck import claude, cli, contenders, contest, embed, fence, runs, search
from topdeck.cli import ask_contenders, build_search, main, score_contest
from topdeck.contest import Question

try:
    import numpy  # noqa: F401
except ModuleNotFoundError:
    if database_required():
        pytest.fail(
            "The search tests need numpy, and it is required here: uv sync --locked --all-extras",
            pytrace=False,
        )
    pytest.skip(
        "the search tests need numpy, from the figures or search extra", allow_module_level=True
    )

RAIDER = "00000000-0000-4000-8000-000000000002"
HASTE = Question(
    "filter-01-1",
    "Which card has haste?",
    "filter",
    "tuning",
    {"kind": "cards", "cards": [{"id": RAIDER, "name": "Cinderpot Raider"}]},
    "filter-01",
)
SMALL = [
    HASTE,
    Question(
        "count-01-1",
        "How many cards have haste?",
        "count",
        "tuning",
        {"kind": "count", "count": 1},
        "count-01",
    ),
    Question("oos-1", "Is haste any good?", "out_of_scope", "tuning"),
    replace(HASTE, id="filter-01-1-again", text="What hastes?", rewords="filter-01-1"),
]
NOTHING_SET = {
    "use": False,
    "colours": [],
    "colour_identity": [],
    "types": [],
    "supertypes": [],
    "subtypes": [],
    "keywords": [],
    "formats": [],
    "mana_value": {"op": "any", "value": 0},
    "power": {"op": "any", "value": 0},
    "toughness": {"op": "any", "value": 0},
    "one_face": False,
}


class StandIn:
    """In the model's place: it knows one card with haste, and calls whatever it is unsure of
    a list of that one card. Each call is 1,000 tokens in and 200 out: $0.0002."""

    query = "SELECT name FROM cards JOIN card_keyword USING (card_id) WHERE keyword = 'Haste'"

    def __init__(self, fails=None):
        self.sent, self.fails = [], fails or {}

    def send(self, request):
        content = request["messages"][0]["content"]
        self.sent.append(content)
        for text, error in self.fails.items():
            if text in content:
                raise error
        form = {
            "answer": "list",
            "items": ["Cinderpot Raider"],
            "number": 0,
            "text": "",
            "sources": [],
            "sure": "sure",
        }
        asked_for = request["output_config"]["format"]["schema"]["properties"]
        if "query" in asked_for:
            form = {"use": "any good" not in content, "query": self.query}
        elif "use" in asked_for:
            form = NOTHING_SET | {"use": True, "keywords": ["Haste"]}
        elif "How many" in content:
            form |= {"answer": "number", "items": [], "number": 2}
        elif "any good" in content:
            form |= {"answer": "out_of_scope", "items": []}
        return claude.Reply(json.dumps(form), "end_turn", 1_000, 200)


@pytest.fixture
def small_side(monkeypatch, root):
    """Four questions on the invented cards in place of the 204."""
    monkeypatch.chdir(root)
    monkeypatch.setattr(cli, "_tuning_side", lambda: (SMALL, None))


@pytest.fixture
def asking(
    invented_graph,
    database_url,
    one_query_is_limited,
    search_schema,
    fake_model,
    small_side,
    tmp_path,
    capsys,
):
    """The ask command on the invented cards, with their search built."""
    _, schema, _ = invented_graph
    assert build_search(None, database_url, schema, search_schema, fake_model) == 0
    capsys.readouterr()
    folder = tmp_path / "runs"

    def asks(model=None, letters=("A", "B", "C", "D"), first=None, yes=True, **others):
        settings = {
            "url": database_url,
            "graph_schema": schema,
            "schema": search_schema,
            "make": fake_model,
            "folder": folder,
            "workers": 1,
            "wait": lambda seconds: None,
        }
        code = ask_contenders(letters, first, yes, model=model, **settings | others)
        return code, capsys.readouterr().out.strip().splitlines()

    asks.folder = folder
    return asks


def without_times(lines):
    """The lines with no seconds in them, and no spending on the way: the next answer may have
    been paid for before the last one is counted."""
    return [re.sub(r"\d+ s, \$[\d.]+ spent", "N s, $N spent", line) for line in lines]


@pytest.mark.db
def test_a_run_asks_everything_once_says_what_it_cost_and_is_scored(asking, tmp_path, capsys):
    model = StandIn()
    code, lines = asking(model)
    assert code == 0
    assert without_times(lines) == [
        "4 questions for A, B, C and D, answered by claude-haiku-5-5: 16 answers to get, and 0 "
        f"already kept in {asking.folder}/.",
        "Spent so far: $0.0000. The cap is $5.00, over every run together.",
        *(f"  {done} of 16, N s, $N spent in all" for done in range(1, 17)),
        "",
        "A: 4 answers for $0.0008, $0.00020 each; about $0.00 for all 4.",
        "B: 4 answers for $0.0008, $0.00020 each; about $0.00 for all 4.",
        # C asks twice, once for its filters.
        "C: 4 answers for $0.0016, $0.00040 each; about $0.00 for all 4.",
        # And so does D, once for its query.
        "D: 4 answers for $0.0016, $0.00040 each; about $0.00 for all 4.",
        "All 4 questions, for A, B, C and D: about $0.00.",
        "All 4 questions are answered by A, B, C and D, and every reply is kept.",
    ]
    assert len(model.sent) == 24
    assert "Cards that match them: 1.\nCinderpot Raider; red; " in model.sent[3]
    assert model.sent[5] == (
        f"The query: {model.query}\n\n[Q] Rows that came back: 1.\nname\n- Cinderpot Raider\n\n"
        "The question: Which card has haste?"
    )

    # A second time there is nothing to ask, so not even a key is looked for.
    code, lines = asking()
    assert code == 0
    assert lines[-1] == "Every one of these is answered already, so nothing was asked."

    results = tmp_path / "contest.json"
    assert score_contest(results, False, asking.folder) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        f"There is no record at {results} to check against. "
        "Record it with: topdeck contest score --write"
    )
    assert score_contest(results, True, asking.folder) == 0
    printed = capsys.readouterr().out.strip().splitlines()
    assert printed[-1] == f"Recorded in {results}."
    assert re.sub(r"[\d.]+ s", "N s", "\n".join(printed[:-2])) == (
        "Questions answered whole and right, on the tuning side:\n"
        "\n"
        "                           A           B           C           D\n"
        "  lookup              0 of 0      0 of 0      0 of 0      0 of 0\n"
        "  filter              1 of 1      1 of 1      1 of 1      1 of 1\n"
        "  count               0 of 1      0 of 1      0 of 1      0 of 1\n"
        "  best of             0 of 0      0 of 0      0 of 0      0 of 0\n"
        "  multi step          0 of 0      0 of 0      0 of 0      0 of 0\n"
        "  none                0 of 0      0 of 0      0 of 0      0 of 0\n"
        "  out of scope        1 of 1      1 of 1      1 of 1      1 of 1\n"
        "  originals           1 of 1      1 of 1      1 of 1      1 of 1\n"
        "  paraphrases         1 of 1      1 of 1      1 of 1      1 of 1\n"
        "  sure and wrong           1           1           1           1\n"
        "\n"
        "  A: $0.00020 and N s for a typical answer, N s for a slow one; $0.00 in all\n"
        "  B: $0.00020 and N s for a typical answer, N s for a slow one; $0.00 in all\n"
        "  C: $0.00040 and N s for a typical answer, N s for a slow one; $0.00 in all\n"
        "  D: $0.00040 and N s for a typical answer, N s for a slow one; $0.00 in all\n"
        "     its queries: 3 ran first time, 0 ran on the second try, 0 never ran, 1 none written; "
        "3 of 3 brought the true rows back\n"
        "\n"
        # No question here takes many steps, so there is no word on those.
        "  C less B: +0 points on the same 2 questions (95% interval +0 to +0)\n"
        "  D less C: +0 points on the same 2 questions (95% interval +0 to +0)\n"
        "  paraphrases less originals on D: +0 points on the same 1 questions (95% interval +0 to "
        "+0)"
    )
    record = json.loads(results.read_text(encoding="utf-8"))
    about = ("snapshot", "side", "model", "effort", "max_tokens", "revisions", "questions")
    assert {name: record[name] for name in about} == {
        "snapshot": "2026-11-21",
        "side": "tuning",
        "model": "claude-haiku-5-5",
        "effort": "medium",
        "max_tokens": 8192,
        "revisions": {"A": 1, "B": 1, "C": 1, "D": 2},
        "questions": 4,
    }
    assert score_contest(results, False, asking.folder) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == f"Every score matches {results}."

    results.write_text(json.dumps(record | {"effort": "high", "answers": {}}), encoding="utf-8")
    assert score_contest(results, False, asking.folder) == 1
    assert capsys.readouterr().out.strip().splitlines()[-2:] == [
        f"These differ from {results}: answers, effort.",
        "The scores do not match the record.",
    ]


@pytest.mark.db
def test_the_first_few_are_asked_for_and_the_rest_later(asking):
    code, lines = asking(StandIn(), letters=("A",), first=1)
    assert code == 0 and lines[-2:] == [
        "A: 1 answers for $0.0002, $0.00020 each.",
        "All 1 questions are answered by A, and every reply is kept.",
    ]
    model = StandIn()
    code, lines = asking(model, letters=("A", "B"))
    assert code == 0 and len(model.sent) == 7
    assert lines[0] == (
        "4 questions for A and B, answered by claude-haiku-5-5: 7 answers to get, and 1 already "
        f"kept in {asking.folder}/."
    )
    assert lines[1] == ("Spent so far: $0.0002. The cap is $5.00, over every run together.")
    on_the_way = [line for line in lines if line.endswith("spent in all")]
    assert on_the_way[-1].endswith("$0.0016 spent in all")  # the first run's is in it


@pytest.mark.db
def test_the_cap_stops_a_run_and_what_came_back_is_kept(asking):
    # A reply may cost $0.0041 for its tokens out alone, and its request $0.0005 more, so there is
    # room for the first answer and, once each has cost its $0.0002, not for four.
    model = StandIn()
    code, lines = asking(model, letters=("A",), cap=0.0049)
    assert code == 1
    assert 1 <= len(model.sent) < 4
    spent = f"${0.0002 * len(model.sent):.4f}"
    assert lines[-2:] == [
        "",
        "Stopped: the next question could take the total past $0.00. Every reply that came back "
        f"is kept, and {spent} is spent in all. The same command goes on from here.",
    ]
    again = StandIn()
    assert asking(again, letters=("A",))[0] == 0
    assert len(again.sent) == 4 - len(model.sent)


@pytest.mark.db
def test_a_run_stopped_by_hand_says_so_and_keeps_what_came_back(asking, monkeypatch):
    purses, purse = [], runs.Purse
    monkeypatch.setattr(runs, "Purse", lambda *given: purses.append(purse(*given)) or purses[-1])

    class CutShort(StandIn):
        """Ctrl+C is pressed while the third question is out, and its answer comes once the run
        has begun to stop."""

        def send(self, request):
            if len(self.sent) == 2:
                signal.pthread_kill(threading.main_thread().ident, signal.SIGINT)
                assert purses[0].closed.wait(10), "Ctrl+C was never heard"
            return super().send(request)

    # A test run started in the background is deaf to Ctrl+C until it is told to listen.
    heard = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        code, lines = asking(CutShort(), letters=("A",))
    except KeyboardInterrupt:
        code, lines = "Ctrl+C came out as a traceback", []
    finally:
        signal.signal(signal.SIGINT, heard)
    assert code == cli.INTERRUPTED == 130
    # How many of the answers were counted before Ctrl+C was heard is chance.
    assert lines[-4:] == [
        "",
        "Stopping. The calls already sent are waited for, which can take a few minutes.",
        "",
        "Stopped. Every reply that came back is kept, and $0.0006 is spent in all. The same "
        "command goes on from here.",
    ]
    again = StandIn()
    assert asking(again, letters=("A",))[0] == 0 and len(again.sent) == 1
    kept = [line["line"] for line in runs.read_lines(asking.folder / "tuning-A-r1.jsonl")]
    assert (kept.count("call"), kept.count("answer")) == (4, 4)


@pytest.mark.db
def test_ctrl_c_before_the_first_question_says_only_what_is_true(asking, monkeypatch):
    def cut_short(make):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_ready_embedder", cut_short)
    model = StandIn()
    code, lines = asking(model)
    assert (code, model.sent) == (130, [])
    assert lines[-1] == (
        "Stopped. Whatever came back is kept, and the same command goes on from here."
    )


@pytest.mark.db
def test_an_api_that_cannot_be_reached_costs_nothing_and_stops_the_run(asking):
    down = claude.Unreached("no connection was made (offline)")
    code, lines = asking(StandIn(fails={"": down}))
    assert code == 1
    assert lines[-1] == (
        "5 questions in a row got no reply; for the last, no connection was made (offline). Every "
        "reply that came back is kept, and the same command goes on from here when the API can be "
        "reached."
    )
    assert runs.spent_so_far(asking.folder) == 0.0


@pytest.mark.db
def test_no_transaction_is_left_open_while_the_model_is_waited_for(asking, database_url, schema):
    class Looking(StandIn):
        open = 0

        def send(self, request):
            with psycopg.connect(database_url) as connection:
                [(found,)] = connection.execute(
                    "SELECT count(*) FROM pg_stat_activity "
                    "WHERE state LIKE 'idle in transaction%%' AND query LIKE %s",
                    (f"%{schema}%",),
                )
            self.open += found
            return super().send(request)

    model = Looking()
    assert asking(model)[0] == 0
    assert (len(model.sent), model.open) == (24, 0)


@pytest.mark.db
def test_a_question_the_api_never_answered_is_named(asking):
    code, lines = asking(StandIn(fails={"any good": claude.Lost("no answer came back")}))
    assert code == 1
    assert lines[-5:] == [
        "  no answer from A on oos-1: no answer came back",
        "  no answer from B on oos-1: no answer came back",
        "  no answer from C on oos-1: no answer came back",
        "  no answer from D on oos-1: no answer came back",
        "4 answers are still to get. The same command asks for those again, and for nothing else.",
    ]


@pytest.mark.db
def test_a_question_whose_answers_are_all_blocked_is_answered_like_the_others(asking):
    class Cut(StandIn):
        """One answer runs out of room, which is no doing of the filter's."""

        def send(self, request):
            reply = super().send(request)
            short = "How many" in self.sent[-1]
            return claude.Reply("{", "max_tokens", 1_000, 200) if short else reply

    model = Cut(fails={"any good": claude.Blocked("the API answered 400: blocked")})
    code, lines = asking(model, letters=("A", "C"))
    assert code == 0
    assert lines[-3] == (
        "Answers the API's content filter stopped: 2. Each is kept as a wrong one, and counted at "
        "the most it could have cost."
    )
    assert lines[-1] == "All 4 questions are answered by A and C, and every reply is kept."
    # C is asked for its filters, once more for the same, and for its answer.
    assert sum("any good" in sent for sent in model.sent) == 4
    for letter in "AC":
        lines = runs.read_lines(asking.folder / f"tuning-{letter}-r1.jsonl")
        [answer] = [one for one in lines if one["line"] == "answer" and one["question"] == "oos-1"]
        assert (answer["form"], answer["stop_reason"]) == (None, "blocked")
    assert asking(StandIn(), letters=("A", "C"))[1][-1] == (
        "Every one of these is answered already, so nothing was asked."
    )


@pytest.mark.db
def test_a_run_whose_every_answer_is_blocked_stops_and_can_go_on(asking):
    stopped = (
        "The API's content filter stopped 8 answers in a row, which is no longer about any one of "
        "them. They count as wrong, and are kept, as is every answer that was under way. Wait a "
        "while before you go on with the same command: it asks only what is left."
    )
    code, lines = asking(StandIn(fails={"": claude.Blocked("the API answered 400: blocked")}))
    assert (code, lines[-1]) == (1, stopped)
    assert 8 <= len(kept_answers(asking)) < 16  # others can end before the eighth is heard of
    code, lines = asking(StandIn())
    assert (code, len(kept_answers(asking))) == (0, 16)


def kept_answers(asking):
    lines = [line for path in asking.folder.iterdir() for line in runs.read_lines(path)]
    return [line for line in lines if line["line"] == "answer"]


@pytest.mark.db
def test_a_filter_the_api_blocked_is_not_the_answer(asking):
    """Contender C's two tries at its filters are blocked, and its answer comes all the same."""

    class Halfway(StandIn):
        def send(self, request):
            if "use" in request["output_config"]["format"]["schema"]["properties"]:
                raise claude.Blocked("the API answered 400: blocked")
            return super().send(request)

    code, lines = asking(Halfway(), letters=("C",))
    assert code == 0 and not any("content filter" in line for line in lines)
    kept = runs.read_lines(asking.folder / "tuning-C-r1.jsonl")
    answers = [line for line in kept if line["line"] == "answer"]
    assert len(answers) == 4
    for answer in answers:
        assert answer["form"] is not None and answer["stop_reason"] == "end_turn"
        assert answer["filters"]["set"] is None and len(answer["filters"]["refused"]) == 2


@pytest.mark.db
def test_a_key_the_api_refuses_stops_the_run_with_its_own_words(asking):
    refused = claude.CannotAsk("the API answered 401: the key is not one it knows.")
    code, lines = asking(StandIn(fails={"haste": refused}))
    assert (code, lines[-1]) == (1, "the API answered 401: the key is not one it knows.")


@pytest.mark.db
def test_a_disk_or_a_database_that_fails_is_said_in_one_line(asking):
    for error, said in (
        (OSError(28, "No space left on device"), "[Errno 28] No space left on device"),
        (psycopg.OperationalError("the server went away\nmore"), "the server went away"),
    ):
        code, lines = asking(StandIn(fails={"haste": error}))
        assert (code, lines[-1]) == (
            1,
            f"The run stopped, and what was written down until then is kept: {said}",
        )


@pytest.mark.db
def test_nothing_is_asked_before_the_search_is_built(
    invented_graph, database_url, search_schema, fake_model, small_side, tmp_path, capsys
):
    _, schema, _ = invented_graph
    model = StandIn()
    settings = {"graph_schema": schema, "schema": search_schema, "make": fake_model}
    folder = tmp_path / "runs"
    code = ask_contenders(("A",), None, True, database_url, model=model, folder=folder, **settings)
    assert code == 1 and model.sent == []
    assert capsys.readouterr().out.strip().splitlines()[-1] == search.NOT_BUILT


@pytest.mark.db
def test_the_graph_contender_is_not_asked_where_a_query_could_take_all_the_memory(
    asking, monkeypatch
):
    def unlimited(connection):
        raise fence.NoLimit("One query could take all of it.")

    monkeypatch.setattr(fence, "limited", unlimited)
    model = StandIn()
    code, lines = asking(model)
    assert (code, lines[-1], model.sent) == (1, "One query could take all of it.", [])
    code, _ = asking(model, letters=("A",))  # no query is written for the others
    assert (code, len(model.sent)) == (0, 4)


def left_with(queries):
    return (
        f"Queries of D's that did not end when told to: {queries}. The database may still be at "
        "work on them. To end such a query: docker compose restart database"
    )


@pytest.fixture
def none_ends(monkeypatch):
    """Every query of D's is one the database can't be told to end. Gives back how it was."""
    was = fence.Fence.run_unread

    def left(self, query):
        self.left.append(query)
        raise fence.Refused("the query took longer than 20 seconds")

    monkeypatch.setattr(fence.Fence, "run_unread", left)
    return was


@pytest.mark.db
@pytest.mark.parametrize(
    ("error", "code", "last"),
    [
        (None, 0, "All 1 questions are answered by D, and every reply is kept."),
        (claude.CannotAsk("the API answered 401."), 1, "the API answered 401."),
        (
            psycopg.OperationalError("the server went away"),
            1,
            "The run stopped, and what was written down until then is kept: the server went away",
        ),
        (
            KeyboardInterrupt(),
            130,
            "Stopped. Every reply that came back is kept, and $N is spent in all. The same command "
            "goes on from here.",
        ),
    ],
)
def test_queries_the_database_was_left_with_are_told_of_however_the_run_ends(
    asking, none_ends, error, code, last
):
    # The first question's query is written twice, and then its answer is asked for.
    model = StandIn(fails={"none was run": error} if error else None)
    found, lines = asking(model, letters=("D",), first=1)
    said = re.sub(r"\$[\d.]+ is", "$N is", lines[-1])  # a call cut short counts as its most
    assert (found, said, lines.count(left_with(2))) == (code, last, 1)


@pytest.mark.db
def test_a_run_without_such_a_query_tells_of_none(asking):
    _, lines = asking(StandIn())
    assert not any("did not end" in line for line in lines)


@pytest.mark.db
def test_a_run_stops_once_the_database_was_left_with_four_queries_and_then_goes_on(
    asking, none_ends, monkeypatch
):
    model = StandIn()
    code, lines = asking(model, letters=("D",))
    assert (code, lines.count(left_with(4))) == (1, 1)
    assert lines[-1] == (
        "No new question is taken to a database that may still be at work on queries it did not "
        "end. End those, and the same command goes on from here."
    )
    kept = runs.read_lines(asking.folder / "tuning-D-r2.jsonl")
    assert sum(line["line"] == "answer" for line in kept) == 2
    # A new run, once the database has ended them, asks what is still to be asked.
    monkeypatch.setattr(fence.Fence, "run_unread", none_ends)
    code, lines = asking(model, letters=("D",))
    assert (code, lines[-1]) == (
        0,
        "All 4 questions are answered by D, and every reply is kept.",
    )
    assert "2 answers to get, and 2 already kept" in lines[0]


@pytest.mark.db
def test_four_questions_at_once_whose_queries_never_end_are_all_answered(asking, monkeypatch):
    """Stopped before their second queries, they would keep no answer, and the next run would
    send the same first queries again."""
    together = threading.Barrier(4, timeout=30)

    def left(self, query):
        self.left.append(query)
        together.wait()  # so all four have sent their first before any sends its second
        raise fence.Refused("the query took longer than 20 seconds")

    monkeypatch.setattr(fence.Fence, "run_unread", left)
    four = [replace(HASTE, id=f"filter-01-{number}") for number in range(1, 5)]
    monkeypatch.setattr(cli, "_tuning_side", lambda: (four, None))
    code, lines = asking(StandIn(), letters=("D",), workers=4)
    assert (code, lines.count(left_with(8)), lines[-1]) == (
        0,
        1,
        "All 4 questions are answered by D, and every reply is kept.",
    )


@pytest.mark.db
def test_a_second_run_beside_the_first_asks_nothing(asking):
    model = StandIn()
    with runs.only_run(asking.folder):
        code, lines = asking(model)
    assert (code, model.sent) == (1, [])
    assert lines[-1] == "Another run is going on in this folder. Wait for it to end."


@pytest.mark.db
def test_what_another_run_kept_a_moment_ago_is_not_paid_for_again(asking, monkeypatch):
    """The other run ends after this one has looked at the files, and before it may start."""
    other, model, alone = StandIn(), StandIn(), runs.only_run

    @contextmanager
    def once_the_other_has_ended(folder):
        monkeypatch.setattr(runs, "only_run", alone)
        assert asking(other)[0] == 0
        with alone(folder):
            yield

    monkeypatch.setattr(runs, "only_run", once_the_other_has_ended)
    code, _ = asking(model)
    assert (code, len(other.sent), model.sent) == (0, 24, [])


# What needs no database.


def test_without_a_yes_the_run_is_priced_and_nothing_is_asked(small_side, tmp_path, capsys):
    folder = tmp_path / "runs"
    model = StandIn()
    assert ask_contenders(("A", "B", "C"), 2, False, model=model, folder=folder) == 0
    assert capsys.readouterr().out.strip().splitlines() == [
        "2 questions for A, B and C, answered by claude-haiku-5-5: 6 answers to get, and 0 "
        f"already kept in {folder}/.",
        "Spent so far: $0.0000. The cap is $5.00, over every run together.",
        "Nothing was asked. This spends money, so say yes to it with: --yes",
    ]
    assert model.sent == [] and not folder.exists()


def test_without_a_key_a_run_never_starts(small_side, tmp_path, monkeypatch, capsys):
    # CI has no such package, and would be told of that first.
    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=None))
    assert ask_contenders(("A",), None, True, folder=tmp_path / "runs") == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == claude.NO_KEY


def test_without_the_embedding_model_a_run_never_starts(small_side, tmp_path, capsys):
    def make(download=False):
        raise embed.ModelNotCached("The embedding model isn't here.")

    model = StandIn()
    code = ask_contenders(("A",), None, True, model=model, folder=tmp_path, make=make)
    assert (code, model.sent) == (1, [])
    assert capsys.readouterr().out.strip().splitlines()[-1] == "The embedding model isn't here."


def test_replies_of_other_prompts_stop_a_run_and_a_scoring(small_side, tmp_path, capsys):
    file = runs.RunFile(tmp_path / "tuning-A-r1.jsonl", "other settings")
    file.add({"line": "answer", "question": "count-01-1", "repeat": 1})
    said = (
        f"{file.path} holds replies made under other prompts or settings. "
        "A changed prompt is a new revision, and a new revision has its own file."
    )
    assert ask_contenders(("A",), None, True, model=StandIn(), folder=tmp_path) == 1
    assert capsys.readouterr().out.strip() == said
    assert score_contest(tmp_path / "contest.json", True, tmp_path) == 1
    assert capsys.readouterr().out.strip() == said


def test_nothing_is_scored_before_every_question_is_answered(small_side, tmp_path, capsys):
    assert score_contest(tmp_path / "contest.json", True, tmp_path) == 1
    assert capsys.readouterr().out.strip() == (
        "A has 4 of the 4 questions still to answer, so there is nothing to score yet. "
        "Ask them with: topdeck contest ask --yes"
    )
    assert not (tmp_path / "contest.json").exists()


def test_the_real_questions_are_read_and_a_missing_file_is_named(
    root, tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(root)
    questions, problem = cli._tuning_side()
    assert (len(questions), problem) == (204, None)
    monkeypatch.chdir(tmp_path)
    said = "The questions in results/golden.json aren't here. Run this from the repo's own folder."
    assert ask_contenders(("A",), None, False) == 1
    assert score_contest(tmp_path / "contest.json", False) == 1
    assert capsys.readouterr().out.strip().splitlines() == [said, said]
    (tmp_path / "results").mkdir()
    (tmp_path / "results/golden.json").write_text("[]")
    assert ask_contenders(("A",), None, False) == 1
    assert capsys.readouterr().out.strip() == (
        "The record at results/golden.json is not the shape this command writes."
    )


@pytest.mark.parametrize(
    ("typed", "passed_on"),
    [
        (["ask"], (("A", "B", "C", "D"), None, False)),
        (["ask", "--first", "20", "--yes"], (("A", "B", "C", "D"), 20, True)),
        (["ask", "--only", "C", "--only", "A", "--only", "C"], (("A", "C"), None, False)),
    ],
)
def test_what_is_typed_reaches_the_run(monkeypatch, typed, passed_on):
    seen = []
    monkeypatch.setattr(cli, "ask_contenders", lambda *given: seen.append(given) or 7)
    assert main(["contest", *typed]) == 7
    assert seen == [passed_on]


def test_what_is_typed_reaches_the_scoring(monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "score_contest", lambda *given: seen.append(given) or 7)
    assert main(["contest", "score"]) == main(["contest", "score", "--write"]) == 7
    assert [(str(results), write) for results, write in seen] == [
        ("results/contest.json", False),
        ("results/contest.json", True),
    ]


@pytest.mark.parametrize("typed", [["--first", "0"], ["--first", "-1"], ["--only", "E"]])
def test_a_run_of_nothing_or_of_nobody_is_refused(typed, capsys):
    with pytest.raises(SystemExit) as raised:
        main(["contest", "ask", *typed])
    assert raised.value.code == 2


def test_the_default_run_is_every_contender_there_is():
    assert contenders.LETTERS == tuple(contenders.CONTENDERS) == ("A", "B", "C", "D")
    assert contest.SAMPLE == 20
