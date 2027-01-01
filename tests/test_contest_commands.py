"""The two contest commands, end to end: a stand-in answers in the model's place, on the invented
cards, so nothing here costs money or needs a key."""

import json
import re
import signal
import sys
import threading
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
from conftest import as_first_told, database_required

from topdeck import (
    baseline,
    claude,
    cli,
    contenders,
    contest,
    embed,
    fence,
    filters,
    final,
    golden,
    mend,
    paraphrases,
    report,
    router,
    runs,
    search,
)
from topdeck.cli import (
    ask_contenders,
    build_search,
    main,
    mark_baseline,
    mark_retry,
    mark_router,
    open_the_seals,
    score_baseline,
    score_contest,
    score_final,
    score_mend,
    score_retry,
    score_router,
)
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
    plan = ("query", "filters")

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
        elif "steps" in asked_for:
            form = {"steps": [{"route": route, "looks_for": "haste"} for route in self.plan]}
        elif "How many" in content:
            form |= {"answer": "number", "items": [], "number": 2}
        elif "any good" in content:
            form |= {"answer": "out_of_scope", "items": []}
        return claude.Reply(json.dumps(form), "end_turn", 1_000, 200)


class CitesItsRows(StandIn):
    """Names the rows of its query as its source, when it has any."""

    label = "Q"

    def send(self, request):
        reply = super().send(request)
        if "[Q]" not in request["messages"][0]["content"]:
            return reply
        return replace(
            reply, text=reply.text.replace('"sources": []', f'"sources": ["{self.label}"]')
        )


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
    monkeypatch,
    capsys,
):
    """The ask command on the invented cards, with their search built."""
    _, schema, _ = invented_graph
    assert build_search(None, database_url, schema, search_schema, fake_model) == 0
    capsys.readouterr()
    folder, checked = tmp_path / "runs", tmp_path / "checked.json"
    planned = tmp_path / "v2-router.json"
    # Behind the record of a check that is only made up here no reply stands, so it has no question.
    monkeypatch.setattr(cli, "_mend_side", lambda: ([], None))

    def says_checked():
        """The record of a check of version 2's instructions, as they stand."""
        second = contenders.read_prompts(contenders.VERSIONS[2])
        one = {"revision": contenders.revision("D", second)}
        one["fingerprint"] = contenders.fingerprint("D", second)
        checked.write_text(json.dumps({"tries": [one]}), encoding="utf-8")

    def asks(model=None, letters=("A", "B", "C", "D"), first=None, yes=True, **others):
        settings = {
            "url": database_url,
            "graph_schema": schema,
            "schema": search_schema,
            "make": fake_model,
            "folder": folder,
            "workers": 1,
            "wait": lambda seconds: None,
            "checked": checked,
            "scored": tmp_path / "v2.json",
            "retried": tmp_path / "v2-again.json",
            "planned": planned,
            "older": tmp_path / "v2-older.json",
        }
        code = ask_contenders(letters, first, yes, model=model, **settings | others)
        return code, capsys.readouterr().out.strip().splitlines()

    def says_planned(ready=True, number=3):
        """The record of E's scores on the open questions, as far as the rules read it."""
        record = {"revisions": {"E": number, "D": 2}, "ready_as_it_stands": ready}
        planned.write_text(json.dumps(record), encoding="utf-8")

    asks.folder, asks.checked, asks.says_checked = folder, checked, says_checked
    asks.planned, asks.says_planned = planned, says_planned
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
        "Spent so far: $0.0000. The cap is $10.00, over every run together.",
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
        "  A: $0.00020 an answer, $0.00 in all; the model's own time is N s for a typical "
        "answer and N s for a slow one\n"
        "  B: $0.00020 an answer, $0.00 in all; the model's own time is N s for a typical "
        "answer and N s for a slow one\n"
        "  C: $0.00040 an answer, $0.00 in all; the model's own time is N s for a typical "
        "answer and N s for a slow one\n"
        "  D: $0.00040 an answer, $0.00 in all; the model's own time is N s for a typical "
        "answer and N s for a slow one\n"
        "     its queries: 3 worked the first time, 0 on the second try and 0 on neither, and "
        "none was written for 1; 3 of 3 brought the true rows back\n"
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
    assert lines[1] == ("Spent so far: $0.0002. The cap is $10.00, over every run together.")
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
        f"is kept, and {spent} is spent in all. The same command asks more only if the limit "
        "has room for it.",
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
    # Asked twice more, they are answered, and those blocked before are none of these.
    code, lines = asking(StandIn(), letters=("A", "C"), which="again")
    assert code == 0 and not any("content filter" in line for line in lines)


@pytest.mark.db
@pytest.mark.parametrize("split", ["held_back", "chosen"])
@pytest.mark.parametrize("version", [1, 2])
def test_a_held_back_question_among_the_others_stops_the_run_before_it_starts(
    asking, monkeypatch, split, version
):
    held = replace(SMALL[0], id="filter-02-1", split=split)
    monkeypatch.setattr(cli, "_tuning_side", lambda: ([*SMALL, held], None))
    asking.says_checked()
    model = StandIn()
    code, lines = asking(model, version=version)
    assert (code, lines[-1]) == (
        1,
        "The run stopped, and what was written down until then is kept: Only the tuning side may "
        "be asked before the final run, and one question here is not on it: filter-02-1.",
    )
    assert model.sent == []


@pytest.mark.db
def test_a_run_whose_every_answer_is_blocked_stops_and_can_go_on(asking):
    stopped = (
        "The API's content filter stopped 8 answers in a row, which is no longer about any one of "
        "them. They count as wrong, and are kept, as is every reply that was under way. Wait a "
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
        f"Queries that did not end when told to: {queries}. The database may still be at "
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
        "Spent so far: $0.0000. The cap is $10.00, over every run together.",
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
        (["ask"], (("A", "B", "C", "D"), None, False, "tuning", 1)),
        (["ask", "--first", "20", "--yes"], (("A", "B", "C", "D"), 20, True, "tuning", 1)),
        (
            ["ask", "--only", "C", "--only", "A", "--only", "C"],
            (("A", "C"), None, False, "tuning", 1),
        ),
        (["ask", "--again"], (("A", "B", "C", "D"), None, False, "again", 1)),
        (["ask", "--final", "--yes"], (("A", "B", "C", "D"), None, True, "final", 1)),
        (["ask", "--version", "2"], (("D", "E"), None, False, "tuning", 2)),
        (["ask", "--version", "2", "--only", "E"], (("E",), None, False, "tuning", 2)),
        (["ask", "--version", "2", "--router"], (("E",), None, False, "router", 2)),
        (
            ["ask", "--router", "--version", "2", "--first", "20", "--only", "E", "--yes"],
            (("E",), 20, True, "router", 2),
        ),
        (["ask", "--version", "2", "--mend", "--yes"], (("D",), None, True, "mend", 2)),
        (["ask", "--mend", "--version", "2", "--only", "D"], (("D",), None, False, "mend", 2)),
        (
            ["ask", "--version", "2", "--baseline", "--first", "5", "--yes"],
            (("A", "B", "C", "D"), 5, True, "baseline", 2),
        ),
    ],
)
def test_what_is_typed_reaches_the_run(monkeypatch, typed, passed_on):
    seen = []
    monkeypatch.setattr(
        cli,
        "ask_contenders",
        lambda *given, which, version: seen.append((*given, which, version)) or 7,
    )
    assert main(["contest", *typed]) == 7
    assert seen == [passed_on]


def test_what_is_typed_reaches_the_scoring(monkeypatch):
    seen = []
    monkeypatch.setattr(
        cli, "score_contest", lambda *given, version: seen.append((*given, version)) or 7
    )
    monkeypatch.setattr(cli, "score_mend", lambda *given: seen.append((*given, "mend")) or 7)
    monkeypatch.setattr(cli, "score_baseline", lambda *given: seen.append((*given, "base")) or 7)
    monkeypatch.setattr(cli, "score_retry", lambda *given: seen.append((*given, "retry")) or 7)
    monkeypatch.setattr(cli, "score_router", lambda *given: seen.append((*given, "plans")) or 7)
    for typed in (
        [],
        ["--version", "2"],
        ["--version", "2", "--mend"],
        ["--version", "2", "--baseline"],
        ["--version", "2", "--retry"],
        ["--version", "2", "--router"],
    ):
        assert main(["contest", "score", *typed]) == 7
        assert main(["contest", "score", *typed, "--write"]) == 7
    assert [(str(results), write, what) for results, write, what in seen] == [
        ("results/contest.json", False, 1),
        ("results/contest.json", True, 1),
        ("results/v2-contest.json", False, 2),
        ("results/v2-contest.json", True, 2),
        ("results/v2-mend.json", False, "mend"),
        ("results/v2-mend.json", True, "mend"),
        ("results/v2-baseline.json", False, "base"),
        ("results/v2-baseline.json", True, "base"),
        ("results/v2-retry.json", False, "retry"),
        ("results/v2-retry.json", True, "retry"),
        ("results/v2-router.json", False, "plans"),
        ("results/v2-router.json", True, "plans"),
    ]


def test_what_is_typed_reaches_the_marks(monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(cli, "mark_baseline", lambda *given: seen.append(given) or 7)
    monkeypatch.setattr(cli, "mark_retry", lambda *given: seen.append((*given, "retry")) or 7)
    monkeypatch.setattr(cli, "mark_router", lambda *given: seen.append((*given, "plans")) or 7)
    for typed in ([], ["--sheets"], ["--write"]):
        assert main(["contest", "marks", *typed]) == 7
        assert main(["contest", "marks", "--retry", *typed]) == 7
        assert main(["contest", "marks", "--router", *typed]) == 7
    given = [(False, False), (True, False), (False, True)]
    assert seen[::3] == given and seen[1::3] == [(*one, "retry") for one in given]
    assert seen[2::3] == [(*one, "plans") for one in given]
    with pytest.raises(SystemExit):
        main(["contest", "marks", "--retry", "--router"])
    assert "not allowed with argument --retry" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main(["contest", "marks", "--sheets", "--write"])
    assert "not allowed with argument --sheets" in capsys.readouterr().err


def test_what_is_typed_reaches_the_opening_and_the_final_scoring(monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "open_the_seals", lambda yes: seen.append(yes) or 7)
    monkeypatch.setattr(cli, "score_final", lambda *given: seen.append(given) or 7)
    for typed in (
        ["open"],
        ["open", "--yes"],
        ["score", "--final"],
        ["score", "--final", "--write"],
    ):
        assert main(["contest", *typed]) == 7
    results = Path("results/final.json")
    assert seen == [False, True, (results, False), (results, True)]


@pytest.mark.parametrize(
    "typed", [["--first", "0"], ["--first", "-1"], ["--only", "F"], ["--again", "--final"]]
)
def test_a_run_of_nothing_or_of_nobody_is_refused(typed, capsys):
    with pytest.raises(SystemExit) as raised:
        main(["contest", "ask", *typed])
    assert raised.value.code == 2


def test_the_default_run_is_every_contender_of_version_1():
    assert contenders.LETTERS == ("A", "B", "C", "D")
    assert tuple(contenders.CONTENDERS) == (*contenders.LETTERS, "E")
    assert contest.SAMPLE == 20


# The final run. Its questions are sealed until everything the tuning side can say is written down.

RAIDER_KEY = {"kind": "cards", "cards": [{"id": RAIDER, "name": "Cinderpot Raider"}]}


def held_back(name, kind, text, answer):
    return {
        "id": name,
        "template": name[:-2],
        "type": kind,
        "split": "held_back",
        "text": text,
        "filling": {},
        "answer": answer,
    }


HELD = [
    held_back("count-02-1", "count", "How many hastes?", {"kind": "count", "count": 1}),
    held_back("filter-02-1", "filter", "Which has it?", RAIDER_KEY),
]
REWORDED = [{"question_id": "filter-02-1", "split": "held_back", "paraphrase": "Has it, which?"}]
MINE = [
    {"number": 2, "text": "Is it any good?", "method": "cite or decline"},
    {"number": 5, "text": "Which of mine?", "method": "proved", "answer": RAIDER_KEY},
    {"number": 11, "text": "Tell me of it.", "method": "cite or decline"},
    {"number": 13, "text": "Which are best?", "method": "labelled"},
    {"number": 17, "text": "Which has none?", "method": "pooled"},
    {
        "number": 58,
        "text": "May it attack?",
        "method": "ruling",
        "answer": {"kind": "values", "values": ["yes"]},
        "parts": [{"says": "", "rulings": [], "texts": []}],
    },
]


@pytest.fixture
def sealing(asking, monkeypatch, tmp_path, capsys):
    """The records and the sealed files of a small held-back side, and the command that opens it."""

    def write(name, record):
        path = tmp_path / name
        path.write_text(json.dumps(record), encoding="utf-8")
        return path

    records = {
        "GOLDEN_RESULTS": {"held_back_sha256": golden.digest(HELD)},
        "PARAPHRASE_RESULTS": {"held_back_sha256": golden.digest(REWORDED)},
        "CHOSEN_RESULTS": {"questions": MINE},
        "POOL_MARKS_RESULTS": {"questions": [{"number": 17, "key": {"kind": "none"}}]},
    }
    for name, record in records.items():
        monkeypatch.setattr(cli, name, write(f"{name}.json", record))
    monkeypatch.setattr(paraphrases, "check", lambda *given: [])
    for module in (contest, final):  # one question fewer than there are is asked again
        monkeypatch.setattr(module, "AGAIN", 3)

    def opens(yes=False):
        code = open_the_seals(
            yes, opens.opened, opens.results, asking.folder, opens.questions, opens.paraphrases
        )
        return code, capsys.readouterr().out.strip()

    opens.opened, opens.results = tmp_path / "opened.json", tmp_path / "contest.json"
    opens.questions = write("sealed-questions.json", {"questions": HELD})
    opens.paraphrases = write("sealed-paraphrases.json", {"paraphrases": REWORDED})
    return opens


@pytest.fixture
def tuned(asking, sealing, capsys):
    """Everything the tuning side can say is asked, scored and written down."""
    assert asking(StandIn())[0] == asking(StandIn(), which="again")[0] == 0
    assert score_contest(sealing.results, True, asking.folder) == 0
    capsys.readouterr()


@pytest.mark.db
def test_the_seals_stay_shut_until_the_tuning_side_is_asked_and_written_down(
    asking, sealing, capsys
):
    def final_run():
        return asking(StandIn(), which="final", opened_file=sealing.opened)

    still = "The held-back questions are still sealed. Open them with: topdeck contest open"
    assert final_run() == (1, [still])
    assert sealing(yes=True) == (
        1,
        "Nothing was opened. A has 4 of the 4 questions still to answer, so there is nothing to "
        "score yet. Ask them with: topdeck contest ask --yes",
    )
    assert asking(StandIn())[0] == 0
    assert sealing(yes=True) == (
        1,
        "Nothing was opened. A has 6 of the 6 questions still to answer, so there is nothing to "
        "score yet. Ask them with: topdeck contest ask --again --yes",
    )

    # The same questions twice more are priced by their first answers before a yes.
    assert asking(which="again", yes=False) == (
        0,
        [
            "3 questions twice more for A, B, C and D, answered by claude-haiku-5-5: 24 answers "
            f"to get, and 0 already kept in {asking.folder}/.",
            "Spent so far: $0.0048. The cap is $10.00, over every run together.",
            *(f"{letter}: no answers yet; about $0.00 for all 3 twice more." for letter in "ABCD"),
            "All 3 questions twice more, for A, B, C and D: about $0.01.",
            "Nothing was asked. This spends money, so say yes to it with: --yes",
        ],
    )
    model = StandIn()
    code, lines = asking(model, which="again")
    assert code == 0 and len(model.sent) == 36
    assert lines[-6:] == [
        "A: 6 answers for $0.0012, $0.00020 each; about $0.00 for all 3 twice more.",
        "B: 6 answers for $0.0012, $0.00020 each; about $0.00 for all 3 twice more.",
        "C: 6 answers for $0.0024, $0.00040 each; about $0.00 for all 3 twice more.",
        "D: 6 answers for $0.0024, $0.00040 each; about $0.00 for all 3 twice more.",
        "All 3 questions twice more, for A, B, C and D: about $0.01.",
        "All 3 questions are answered twice more by A, B, C and D, and every reply is kept.",
    ]

    unwritten = (
        1,
        f"Nothing was opened. The tuning side's scores are not the ones in {sealing.results}. "
        "Record them first with: topdeck contest score --write",
    )
    assert sealing(yes=True) == unwritten
    assert score_contest(sealing.results, True, asking.folder) == 0
    capsys.readouterr()
    record = json.loads(sealing.results.read_text(encoding="utf-8"))
    sealing.results.write_text(json.dumps(record | {"questions": 5}), encoding="utf-8")
    assert sealing(yes=True) == unwritten
    sealing.results.write_text(json.dumps(record), encoding="utf-8")

    held = (
        "The seals hold: 2 questions and 1 paraphrases, each the ones whose SHA-256 is on record."
    )
    assert sealing() == (
        0,
        f"{held}\nNothing was opened. They can be opened only once, and no prompt may change "
        "after it. Open them with: topdeck contest open --yes",
    )
    assert not sealing.opened.exists() and final_run() == (1, [still])
    assert sealing(yes=True) == (
        0,
        f"{held}\nThey are open now, in {sealing.opened}. Ask them with: "
        "topdeck contest ask --final",
    )
    assert json.loads(sealing.opened.read_text(encoding="utf-8")) == {
        "revisions": {"A": 1, "B": 1, "C": 1, "D": 2},
        "fingerprints": {
            letter: contenders.fingerprint(letter, contenders.read_prompts()) for letter in "ABCD"
        },
        "questions": HELD,
        "paraphrases": REWORDED,
    }
    before = sealing.opened.read_bytes()
    assert sealing(yes=True) == (
        0,
        f"The held-back questions are open already, in {sealing.opened}.",
    )
    assert sealing.opened.read_bytes() == before


@pytest.mark.db
def test_the_seals_are_opened_no_second_time_where_the_final_run_was_asked(
    asking, sealing, tuned, tmp_path, capsys
):
    kept = asking.folder / "final-D-r1.jsonl"
    kept.write_text("", encoding="utf-8")
    gone = (
        f"{kept} holds answers to the held-back questions, so they were opened before. Bring "
        f"{sealing.opened} back, from Git if it was committed."
    )
    nowhere = tmp_path / "nowhere"
    for yes in (False, True):
        assert sealing(yes=yes) == (1, f"Nothing was opened. {gone}")
        assert score_final(nowhere, yes, asking.folder, sealing.opened, nowhere, nowhere) == 1
        assert capsys.readouterr().out == f"{gone}\n"
    assert asking(StandIn(), which="final", opened_file=sealing.opened) == (1, [gone])
    assert not nowhere.exists()
    assert not sealing.opened.exists()
    kept.unlink()
    assert sealing(yes=True)[0] == 0 and sealing.opened.exists()


@pytest.mark.db
def test_a_sealed_file_that_is_missing_or_not_the_one_sealed_opens_nothing(tuned, sealing):
    whole = sealing.questions.read_text(encoding="utf-8")
    sealing.questions.write_text(whole.replace("Which has it?", "Which has it"), encoding="utf-8")
    assert sealing(yes=True) == (
        1,
        "The held-back questions at hand are not the ones that were sealed: their SHA-256 differs "
        "from the record's. Nothing was opened.",
    )
    sealing.questions.unlink()
    assert sealing(yes=True) == (
        1,
        f"Nothing was opened. {sealing.questions} can't be read. It is written again from the "
        "card files by: topdeck golden --write",
    )
    sealing.questions.write_text(whole, encoding="utf-8")
    sealing.paraphrases.unlink()
    assert sealing(yes=True) == (
        1,
        f"Nothing was opened. {sealing.paraphrases} can't be read. It is kept beside the repo, "
        "and Git ignores it.",
    )
    assert not sealing.opened.exists()


@pytest.mark.db
def test_the_final_run_asks_what_was_opened_and_ends_in_the_table(
    asking, sealing, tuned, monkeypatch, tmp_path, capsys
):
    assert sealing(yes=True)[0] == 0
    model = StandIn()
    code, lines = asking(model, which="final", opened_file=sealing.opened)
    assert code == 0
    assert lines[0] == (
        "8 questions for A, B, C and D, answered by claude-haiku-5-5: 32 answers to get, and 0 "
        f"already kept in {asking.folder}/."
    )
    assert lines[1].startswith("Spent so far: $0.0120. ")  # the runs before are in it
    assert lines[-1] == ("All 8 questions are answered by A, B, C and D, and every reply is kept.")
    assert sorted(path.name for path in asking.folder.glob("final-*.jsonl")) == [
        "final-A-r1.jsonl",
        "final-B-r1.jsonl",
        "final-C-r1.jsonl",
        "final-D-r2.jsonl",
    ]
    assert not any("Which are best?" in content for content in model.sent)

    results, page = tmp_path / "final.json", tmp_path / "FAILURES.md"
    readme = tmp_path / "README.md"
    empty = f"# Mine\n\n{report.START}\n\n{report.SEALED}\n\n{report.END}\n\nThe rest.\n"
    readme.write_text(empty, encoding="utf-8")
    where = (asking.folder, sealing.opened, page, readme)
    # As if the count asked about something the filters leave out, and the filter question didn't.
    read = []
    monkeypatch.setattr(filters, "left_out", lambda library: read.append(library) or {"count-02"})
    assert score_final(results, True, *where) == 0
    assert read == [golden.load()]
    printed = capsys.readouterr().out.strip().splitlines()
    assert printed[-1] == f"Recorded in {results}."
    said = re.sub(r"[\d.]+ s", "N s", "\n".join(printed[:-2]))
    assert said == (
        "Questions answered whole and right, on the held-back side:\n"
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
        "  A: $0.00020 an answer, $0.00 in all; the model's own time is N s for a typical "
        "answer and N s for a slow one\n"
        "  B: $0.00020 an answer, $0.00 in all; the model's own time is N s for a typical "
        "answer and N s for a slow one\n"
        "  C: $0.00040 an answer, $0.00 in all; the model's own time is N s for a typical "
        "answer and N s for a slow one\n"
        "  D: $0.00040 an answer, $0.00 in all; the model's own time is N s for a typical "
        "answer and N s for a slow one\n"
        "     its queries: 3 worked the first time, 0 on the second try and 0 on neither, and "
        "none was written for 1; 3 of 3 brought the true rows back\n"
        "\n"
        "  C less B: +0 points on the same 2 questions (95% interval +0 to +0)\n"
        "  D less C: +0 points on the same 2 questions (95% interval +0 to +0)\n"
        "  paraphrases less originals on D: +0 points on the same 1 questions (95% interval +0 to "
        "+0)\n"
        "\n"
        "My own 5 questions, by the way they are scored:\n"
        "\n"
        "                             A           B           C           D\n"
        "  proved                1 of 1      1 of 1      1 of 1      1 of 1\n"
        "  pooled                0 of 1      0 of 1      0 of 1      0 of 1\n"
        "  ruling                0 of 1      0 of 1      0 of 1      0 of 1\n"
        # The one it declined scores, and the one it answered waits for me.
        "  cite or decline       1 of 2      1 of 2      1 of 2      1 of 2\n"
        "  out of scope          0 of 0      0 of 0      0 of 0      0 of 0\n"
        "  to check                   1           1           1           1\n"
        "\n"
        "  A: asked 3 questions three times, it got 2, 2, 2 right, and 0 of them were right one "
        "time and wrong another\n"
        "  B: asked 3 questions three times, it got 2, 2, 2 right, and 0 of them were right one "
        "time and wrong another\n"
        "  C: asked 3 questions three times, it got 2, 2, 2 right, and 0 of them were right one "
        "time and wrong another\n"
        "  D: asked 3 questions three times, it got 2, 2, 2 right, and 0 of them were right one "
        "time and wrong another"
    )
    record = json.loads(results.read_text(encoding="utf-8"))
    assert (record["side"], record["revisions"]) == (
        "held_back",
        {"A": 1, "B": 1, "C": 1, "D": 2},
    )
    assert record["questions"] == {
        "held_back": 3,
        "chosen": 5,
        "out_of_scope_from_the_tuning_run": 1,
    }
    counted = {name: part["right"]["D"] for name, part in record["by_reach"].items()}
    assert {name: (one["right"], one["questions"]) for name, one in counted.items()} == {
        "left_out": (0, 1),
        "the_rest": (1, 1),
    }
    assert score_final(results, False, *where) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == f"Every score matches {results}."

    # The page of wrong answers takes the tuning run's out-of-scope answer in, as the table does.
    wrong = page.read_text(encoding="utf-8")
    assert re.findall(r"^## .*", wrong, re.M) == [
        "## A, the model alone: 3 of 9",
        "## B, search: 3 of 9",
        "## C, search with filters: 3 of 9",
        "## D, the graph: 3 of 9",
    ]
    said = f"{page} doesn't say what the replies say. Write it with: topdeck contest score --final"
    for other in (wrong + "\n", None):
        page.write_text(other, encoding="utf-8") if other else page.unlink()
        assert score_final(results, False, *where) == 1
        assert capsys.readouterr().out.strip().splitlines()[-1] == f"{said} --write"
    assert score_final(results, True, *where) == 0
    assert page.read_text(encoding="utf-8") == wrong
    capsys.readouterr()

    # The README's part is written from the same record, and nothing around it moves.
    whole = readme.read_text(encoding="utf-8")
    assert whole == empty.replace(report.SEALED, report.render(record))
    assert "| Filter | 1 of 1 | 1 of 1 | 1 of 1 | 1 of 1 |" in whole
    readme.write_text(whole.replace("| Filter | 1 of 1", "| Filter | 0 of 1"), encoding="utf-8")
    assert score_final(results, False, *where) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        f"{readme} doesn't say what the replies say. Write it with: topdeck contest score --final "
        "--write"
    )
    readme.write_text("# Mine\n", encoding="utf-8")
    page.unlink()
    assert score_final(results, True, *where) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "README.md has lost the marks the final table stands between"
    )
    assert not page.exists()
    readme.write_text(whole, encoding="utf-8")

    # A prompt written since then may have been written for the questions it opened.
    monkeypatch.setattr(cli, "_revisions", lambda prompts: {"A": 1, "B": 1, "C": 1, "D": 3})
    changed = (
        "The sealed questions were opened for other prompts than these. A prompt changed since "
        "then may have been written for them, so it can't be scored on them."
    )
    assert asking(StandIn(), which="final", opened_file=sealing.opened) == (1, [changed])
    assert score_final(results, False, *where) == 1
    assert capsys.readouterr().out.strip() == changed


@pytest.mark.db
def test_the_final_table_waits_for_every_answer_it_stands_on(asking, sealing, tuned, capsys):
    assert sealing(yes=True)[0] == 0

    def table():
        nowhere = sealing.results.with_name("f")
        assert score_final(nowhere, True, asking.folder, sealing.opened, nowhere) == 1
        assert not sealing.results.with_name("f").exists()
        return capsys.readouterr().out.strip()

    assert table() == (
        "A has 8 of the 8 questions still to answer, so there is nothing to score yet. Ask them "
        "with: topdeck contest ask --final --yes"
    )
    assert asking(StandIn(), which="final", opened_file=sealing.opened)[0] == 0
    # An answer of the tuning run is lost, first from the times asked again, and then the first.
    kept = asking.folder / "tuning-B-r1.jsonl"
    lines = runs.read_lines(kept)
    for repeat, how in ((3, "--again --yes"), (1, "--yes")):
        left = [
            line
            for line in lines
            if (line["line"], line["question"], line["repeat"]) != ("answer", "oos-1", repeat)
        ]
        assert len(left) == len(lines) - 1
        kept.write_text("".join(json.dumps(line) + "\n" for line in left), encoding="utf-8")
        of = 6 if repeat == 3 else 4
        assert table() == (
            f"B has 1 of the {of} questions still to answer, so there is nothing to score yet. "
            f"Ask them with: topdeck contest ask {how}"
        )


# Version 2: other instructions, files of their own, one cap, and the check that D is mended.

RULED = replace(HASTE, id="chosen-001", text="May it attack?", group="ruling", split="chosen")
RULED = replace(RULED, key={"kind": "ruling", "answer": {"kind": "yes_or_no", "answer": "yes"}})
RULED = replace(RULED, key=RULED.key | {"parts": [{"rulings": [], "texts": []}]}, template=None)


@pytest.fixture
def first_told(root, monkeypatch, tmp_path):
    """Version 2's instructions as its first run had them. A call puts today's in their place, and
    one with `again` puts the first ones back."""
    today = root / contenders.VERSIONS[2]
    first = tmp_path / "first" / "prompts-v2.toml"
    first.parent.mkdir()
    first.write_text(as_first_told(today.read_text(encoding="utf-8")), encoding="utf-8")
    monkeypatch.setitem(contenders.VERSIONS, 2, first)
    return lambda again=False: monkeypatch.setitem(
        contenders.VERSIONS, 2, first if again else today
    )


@pytest.fixture
def mending(asking, first_told, monkeypatch, capsys):
    """The check that D is mended, on one ruling question and the four small ones, with version
    1's answers to all five kept."""
    monkeypatch.setattr(cli, "_mend_side", lambda: (mend.questions(SMALL, [RULED]), None))
    monkeypatch.setattr(mend, "LEAST_WITH_ROWS", 1)
    monkeypatch.setattr(cli, "_final_side", lambda *given: ([replace(RULED, split="held")], None))
    assert asking(CitesItsRows(), letters=("D",))[0] == 0
    assert asking(CitesItsRows(), letters=("D",), which="final")[0] == 0

    def scores(results, write=False):
        code = score_mend(results, write, asking.folder)
        return code, capsys.readouterr().out.strip().splitlines()

    return scores


def names_in(folder):
    return sorted(path.name for path in folder.glob("*.jsonl"))


@pytest.mark.db
def test_version_2_asks_with_its_own_words_into_its_own_files_under_the_same_cap(asking):
    assert asking(StandIn())[0] == 0
    asking.says_checked()
    first = {path: path.read_bytes() for path in asking.folder.glob("*.jsonl")}
    model = StandIn()
    code, lines = asking(model, version=2)
    assert code == 0 and len(model.sent) == 24
    assert lines[1] == "Spent so far: $0.0048. The cap is $10.00, over every run together."
    assert {path: path.read_bytes() for path in first} == first
    assert names_in(asking.folder) == [
        "tuning-A-r1.jsonl",
        "tuning-B-r1.jsonl",
        "tuning-C-r1.jsonl",
        "tuning-D-r2.jsonl",
        "v2-tuning-A-r1.jsonl",
        "v2-tuning-B-r1.jsonl",
        "v2-tuning-C-r1.jsonl",
        "v2-tuning-D-r2.jsonl",
    ]
    second = contenders.read_prompts(contenders.VERSIONS[2])
    for letter, number in {"A": 1, "B": 1, "C": 1, "D": 2}.items():
        kept = runs.read_lines(asking.folder / f"v2-tuning-{letter}-r{number}.jsonl")
        assert {line["settings"] for line in kept} == {contenders.fingerprint(letter, second)}
    # What both versions cost together is what the cap stops: $0.0096 is spent by now.
    code, lines = asking(StandIn(), which="again", version=2, cap=0.0097)
    assert code == 1
    assert lines[-1] == (
        "Stopped: the next question could take the total past $0.01. Every reply that came back "
        "is kept, and $0.0096 is spent in all. The same command asks more only if the limit "
        "has room for it."
    )


@pytest.mark.db
def test_version_2_is_scored_into_a_record_that_says_so(asking, tmp_path, capsys):
    results = tmp_path / "v2.json"
    asking.says_checked()
    asking.says_planned()
    assert asking(StandIn())[0] == 0
    assert score_contest(results, False, asking.folder, version=2) == 1
    assert capsys.readouterr().out.strip() == (
        "D has 4 of the 4 questions still to answer, so there is nothing to score yet. Ask them "
        "with: topdeck contest ask --version 2 --yes"
    )
    assert asking(StandIn(), letters=router.OLDER, version=2)[0] == 0
    assert score_contest(results, False, asking.folder, version=2) == 1
    assert (
        capsys.readouterr()
        .out.strip()
        .endswith("Record it with: topdeck contest score --version 2 --write")
    )
    assert score_contest(results, True, asking.folder, version=2) == 0
    said = capsys.readouterr().out
    assert score_contest(results, False, asking.folder, version=2) == 0
    record = json.loads(results.read_text(encoding="utf-8"))
    assert (record["version"], record["revisions"]) == (2, {"D": 2, "E": 3})
    # What E planned is counted on these questions too, for each kind of them.
    assert "The routes E's steps took, and its plans step by step:" in said
    assert sum(plans["plans"] for plans in record["plans"].values()) == 4
    for kind, plans in record["plans"].items():
        routes = ", ".join(f"{route} {count}" for route, count in plans["routes"].items())
        assert f"  {kind}, {plans['plans']} plans: {routes}" in said.splitlines()
    # Both are asked version 1's questions in this version, and the one gap it can settle is theirs.
    assert list(record["contenders"]) == ["D", "E"]
    assert list(record["comparisons"]) == ["D against E", "originals against paraphrases on D"]
    capsys.readouterr()
    assert score_contest(results, True, asking.folder) == 0
    assert not {"version", "plans"} & set(json.loads(results.read_text(encoding="utf-8")))
    assert "routes" not in capsys.readouterr().out


@pytest.mark.db
def test_the_check_asks_d_alone_once_and_says_whether_it_is_mended(asking, mending, tmp_path):
    results, folder = tmp_path / "mend.json", asking.folder
    assert mending(results) == (
        1,
        [
            "D has 5 of the 5 questions still to answer, so there is nothing to score yet. Ask "
            "them with: topdeck contest ask --version 2 --mend --yes"
        ],
    )
    first = {path: path.read_bytes() for path in folder.glob("*.jsonl")}
    # The check is a handful of questions: it has no limit of its own, and nothing to price it by.
    code, lines = asking(letters=("D",), which="mend", version=2, yes=False)
    assert code == 0 and lines[2:] == [
        "Nothing was asked. This spends money, so say yes to it with: --yes"
    ]
    model = CitesItsRows()
    code, lines = asking(model, letters=("D",), which="mend", version=2)
    assert code == 0 and len(model.sent) == 10
    assert lines[0] == (
        "5 questions for D, answered by claude-haiku-5-5: 5 answers to get, and 0 already kept in "
        f"{folder}/."
    )
    assert "The question: May it attack?" in model.sent[0]
    assert {path: path.read_bytes() for path in first} == first
    assert names_in(folder) == ["final-D-r2.jsonl", "tuning-D-r2.jsonl", "v2-tuning-D-r1.jsonl"]
    # The same command again pays for nothing, and the run of the whole side keeps these answers.
    assert asking(letters=("D",), which="mend", version=2)[1][-1] == (
        "Every one of these is answered already, so nothing was asked."
    )
    asking.says_checked()
    assert asking(letters=("D",), version=2, yes=False)[1][-1] == (
        "Every one of these is answered already, so nothing was asked."
    )

    code, lines = mending(results, write=True)
    assert code == 0
    assert lines == [
        "Contender D on the same questions, in version 1 and under version 2's instructions:",
        "",
        "  My 1 ruling questions                    version 1  revision 1",
        "    gave a whole answer                            1           1",
        "    wrote a query                                  1           1",
        "    had rows from it                               1           1",
        "    cited a source                                 1           1",
        "    cited one it was not given                     0           0",
        "    right                                          0           0",
        "  The 4 tuning questions                   version 1  revision 1",
        "    gave a whole answer                            4           4",
        "    wrote a query                                  3           3",
        "    had rows from it                               3           3",
        "    brought the true rows                          3           3",
        "    cited a source                                 3           3",
        "    cited one it was not given                     0           0",
        "    right                                          3           3",
        "",
        "Revision 1:",
        "  met     D cites nothing it was not given, and cites a source in at least 1 of the 1 "
        "ruling questions and 1 of the 4 tuning questions",
        "  met     D has rows from a query of its own for at least 1 of the 1 ruling questions",
        "  met     D gets at most 1 fewer of the 4 tuning questions right than in version 1",
        "",
        "Both faults are mended under revision 1: every bar set before the run is met.",
        "",
        f"Recorded in {results}.",
    ]
    assert mending(results)[1][-1] == f"Every score matches {results}."
    record = json.loads(results.read_text(encoding="utf-8"))
    second = contenders.read_prompts(contenders.VERSIONS[2])
    (one,) = record["tries"]
    assert (record["version"], one["revision"]) == (2, 1)
    assert one["fingerprint"] == contenders.fingerprint("D", second)
    assert (one["mended"], one["after"]["rulings"]["cost"]) == (True, 0.0004)


@pytest.mark.db
def test_the_rest_of_version_2_waits_until_the_check_is_on_record(asking, mending):
    waits = (
        "Nothing was asked. Version 2's instructions are checked on a few questions before the "
        f"rest are paid for, and {asking.checked} holds no check of today's. Ask them with: "
        "topdeck contest ask --version 2 --mend --yes. Then record it with: topdeck contest score "
        "--version 2 --mend --write"
    )
    model = StandIn()
    for which in ("tuning", "again"):
        assert asking(model, version=2, which=which) == (1, [waits])
    assert asking(StandIn(), letters=("D",), which="mend", version=2)[0] == 0
    assert asking(model, version=2) == (1, [waits])  # asked, and not yet scored
    assert mending(asking.checked, write=True)[0] == 0
    # It cited nothing, so it is not mended. What a miss means for the rest is mine to decide.
    assert json.loads(asking.checked.read_text())["tries"][0]["mended"] is False
    assert model.sent == []
    assert asking(model, version=2)[0] == 0
    assert model.sent


@pytest.mark.db
def test_the_check_too_asks_no_held_back_question(asking, monkeypatch):
    held = replace(SMALL[0], id="filter-02-1", split="held_back")
    monkeypatch.setattr(cli, "_mend_side", lambda: ([RULED, held], None))
    model = StandIn()
    code, lines = asking(model, letters=("D",), which="mend", version=2)
    assert (code, model.sent) == (1, [])
    assert lines[-1].endswith("one question here is not on it: filter-02-1.")


@pytest.mark.db
def test_a_missed_bar_is_said_and_recorded(asking, mending, tmp_path):
    class CitesWhatItLacks(CitesItsRows):
        label = "S1"

    assert asking(CitesWhatItLacks(), letters=("D",), which="mend", version=2)[0] == 0
    results = tmp_path / "mend.json"
    code, lines = mending(results, write=True)
    assert code == 0  # it is a finding, and no failure of the command
    assert any(line.startswith("  MISSED  D cites nothing it was not given") for line in lines)
    assert lines[-3] == "Not mended under revision 1: a bar set before the run is missed."
    record = json.loads(results.read_text(encoding="utf-8"))
    (one,) = record["tries"]
    assert one["mended"] is False
    assert one["after"]["tuning"]["cite_what_was_not_given"] == 3


@pytest.mark.db
def test_with_version_1s_answers_gone_there_is_nothing_to_set_the_new_ones_beside(
    asking, mending, tmp_path
):
    (asking.folder / "final-D-r2.jsonl").rename(tmp_path / "elsewhere.jsonl")
    assert mending(tmp_path / "mend.json") == (
        1,
        [
            "D's version 1 answers to 1 of the 5 questions aren't in "
            f"{asking.folder}/, so there is nothing to set the new ones beside. Bring its files "
            "back from Git."
        ],
    )


def reworded(folder, monkeypatch):
    """Version 2's file with one passage changed, and nothing logged yet. Logging it is the call."""
    words = contenders.VERSIONS[2].read_text(encoding="utf-8")
    assert words.count("even when you think you know the answer") == 1
    words = words.replace("even when you think you know the answer", "always")
    again = folder / "prompts-v2.toml"
    again.write_text(words, encoding="utf-8")
    monkeypatch.setitem(contenders.VERSIONS, 2, again)

    def log():
        second = contenders.read_prompts(again)
        prints = {name: contenders.fingerprint(name, second) for name in "ABCD"}
        logged = "".join(f'{name} = "{value}"\n' for name, value in prints.items())
        entry = 'number = 2\ndate = "2026-12-28"\nwhy = "Again."\n[revision.fingerprints]'
        again.write_text(f"{words}\n[[revision]]\n{entry}\n{logged}", encoding="utf-8")
        return prints["D"]

    return log


@pytest.mark.db
def test_a_wording_that_was_only_part_asked_has_no_check_of_its_own(
    asking, mending, monkeypatch, tmp_path
):
    asks = {"letters": ("D",), "which": "mend", "version": 2}
    assert asking(CitesItsRows(), first=2, **asks)[0] == 0
    log = reworded(tmp_path, monkeypatch)
    log()
    results = tmp_path / "mend.json"
    code, lines = mending(results)
    assert code == 1 and lines[0].startswith("D has 5 of the 5 questions still to answer")
    assert asking(CitesItsRows(), **asks)[0] == 0
    assert mending(results, write=True)[0] == 0
    tries = json.loads(results.read_text(encoding="utf-8"))["tries"]
    assert [one["revision"] for one in tries] == [2]


@pytest.mark.db
def test_another_wording_is_asked_afresh_and_the_first_ones_replies_stay(
    asking, mending, monkeypatch, tmp_path
):
    """What follows a missed bar: one more logged revision, and one more try."""
    assert asking(StandIn(), letters=("D",), which="mend", version=2)[0] == 0
    first = (asking.folder / "v2-tuning-D-r1.jsonl").read_bytes()
    settings = contenders.fingerprint("D", contenders.read_prompts(contenders.VERSIONS[2]))
    log = reworded(tmp_path, monkeypatch)
    code, lines = asking(letters=("D",), which="mend", version=2)
    assert code == 1 and lines[-1].startswith("What contender D is told, or how it is asked, has")
    fingerprint = log()

    model = CitesItsRows()
    assert asking(model, letters=("D",), which="mend", version=2)[0] == 0
    assert len(model.sent) == 10
    assert (asking.folder / "v2-tuning-D-r1.jsonl").read_bytes() == first
    assert "v2-tuning-D-r2.jsonl" in names_in(asking.folder)
    results = tmp_path / "mend.json"
    code, lines = mending(results, write=True)
    assert code == 0
    assert "  My 1 ruling questions                    version 1  revision 1  revision 2" in lines
    assert ["Revision 1:" in lines, "Revision 2:" in lines] == [True, True]
    assert (
        "Both faults are mended under revision 2: every bar set before the run is met." in lines
    )  # by the last
    record = json.loads(results.read_text(encoding="utf-8"))
    tried = [(one["revision"], one["fingerprint"]) for one in record["tries"]]
    assert [one["mended"] for one in record["tries"]] == [False, True]
    assert tried == [(1, settings), (2, fingerprint)]


@pytest.mark.db
def test_a_check_can_be_made_again_until_the_next_wording_is_asked(
    asking, mending, first_told, tmp_path
):
    results = tmp_path / "mend.json"
    asks = {"letters": ("D",), "which": "mend", "version": 2}
    first_told()
    # With neither wording asked there is nothing to check.
    code, lines = mending(results)
    assert code == 1 and lines[0].startswith("D has 5 of the 5 questions still to answer")
    first_told(again=True)
    assert asking(CitesItsRows(), **asks)[0] == 0
    assert mending(results, write=True)[0] == 0
    kept = results.read_bytes()

    first_told()
    how = "topdeck contest ask --version 2 --mend --yes"
    code, lines = mending(results)
    assert code == 0 and lines[-1] == f"Every score matches {results}."
    assert lines[-3] == f"Revision 2 hasn't been asked yet. Ask it with: {how}"
    assert mending(results, write=True)[0] == 0 and results.read_bytes() == kept
    # Once it has begun, what is missing comes first.
    assert asking(CitesItsRows(), first=2, **asks)[0] == 0
    assert mending(results) == (
        1,
        [
            "D has 3 of the 5 questions still to answer, so there is nothing to score yet. Ask "
            f"them with: {how}"
        ],
    )
    assert asking(CitesItsRows(), **asks)[0] == 0
    code, lines = mending(results, write=True)
    assert code == 0 and not any("hasn't been asked" in line for line in lines)
    tries = json.loads(results.read_text(encoding="utf-8"))["tries"]
    assert [one["revision"] for one in tries] == [1, 2]


@pytest.mark.db
def test_a_second_wording_that_misses_a_bar_is_asked_no_more(
    asking, mending, first_told, monkeypatch, tmp_path
):
    asks = {"letters": ("D",), "which": "mend", "version": 2}
    assert asking(CitesItsRows(), **asks)[0] == 0  # the first one meets them all
    first_told()
    assert asking(StandIn(), **asks)[0] == 0  # and the second cites nothing
    assert mending(asking.checked, write=True)[0] == 0
    tries = json.loads(asking.checked.read_text(encoding="utf-8"))["tries"]
    assert [one["mended"] for one in tries] == [True, False]
    how_it_ends = "Not mended under revision 2: a bar set before the run is missed."
    assert how_it_ends in mending(asking.checked)[1]
    model = StandIn()
    for which in ("baseline", "tuning", "again"):
        assert asking(model, which=which, version=2) == (
            1,
            [
                "Nothing was asked. Revision 2 of D's instructions misses a bar in "
                f"{asking.checked} that an earlier one met, so it doesn't take that one's place."
            ],
        )
    assert model.sent == []
    # With the first wording back in the log, the check of that one is what counts.
    logged(tmp_path, monkeypatch, as_first_told)
    code, lines = mending(asking.checked)
    assert code == 0 and how_it_ends not in lines
    assert "Both faults are mended under revision 1: every bar set before the run is met." in lines
    assert asking(model, which="tuning", version=2, yes=False)[0] == 0


@pytest.mark.db
def test_a_check_on_record_is_neither_dropped_nor_paid_for_twice(
    asking, mending, first_told, monkeypatch
):
    asks = {"letters": ("D",), "which": "mend", "version": 2}
    assert asking(CitesItsRows(), **asks)[0] == 0
    assert mending(asking.checked, write=True)[0] == 0
    kept = asking.checked.read_bytes()
    path = asking.folder / "v2-tuning-D-r1.jsonl"
    path.rename(path.with_suffix(".aside"))
    gone = (
        f"The scores in {asking.checked} stand on {path}, which doesn't hold all of its answers "
        "any more. Bring it back from Git, so that none is paid for twice."
    )
    # The other questions go to the same file, so they wait for it too.
    model = CitesItsRows()
    for which in ("mend", "tuning", "again"):
        assert asking(model, **asks | {"which": which}) == (1, [f"Nothing was asked. {gone}"])
    assert model.sent == []
    # Scoring asks for no file back for other words, or for a revision the log doesn't hold.
    nothing_yet = mending(asking.folder / "no-such.json")
    record = json.loads(kept)
    for change in ({"fingerprint": "0" * 16}, {"revision": 9}):
        tries = [one | change for one in record["tries"]]
        asking.checked.write_text(json.dumps(record | {"tries": tries}), encoding="utf-8")
        assert mending(asking.checked) == nothing_yet and nothing_yet[0] == 1
    # Version 1's answers are no part of that record, whatever number their file has.
    tries = [record["tries"][0] | {"revision": number} for number in (1, 2, 3)]
    asking.checked.write_text(json.dumps(record | {"tries": tries}), encoding="utf-8")
    assert asking(model, letters=("D",))[0] == 0 and model.sent == []
    asking.checked.write_bytes(kept)
    # Without the check's questions nobody can tell what the record stands on.
    with monkeypatch.context() as patch:
        patch.setattr(cli, "_mend_side", lambda: (None, "They aren't here."))
        assert asking(model, **asks | {"which": "tuning"}) == (1, ["They aren't here."])
        assert model.sent == []
    # Under the next wording as well, the check of the one before it has to stay.
    first_told()
    assert asking(StandIn(), **asks)[0] == 0
    for write in (False, True):
        assert mending(asking.checked, write=write) == (1, [f"Nothing was scored. {gone}"])
    assert asking.checked.read_bytes() == kept


def test_the_check_is_33_questions_from_the_records(root, monkeypatch):
    monkeypatch.chdir(root)
    questions, problem = cli._mend_side()
    assert problem is None and len(questions) == 33
    monkeypatch.setattr(cli, "CHOSEN_RESULTS", Path("results/no-such.json"))
    assert cli._mend_side() == (
        None,
        "The questions in results/no-such.json aren't here. Run this from the repo's own folder.",
    )


@pytest.mark.parametrize(
    ("typed", "why"),
    [
        (["ask", "--mend"], "--mend is version 2's, so it needs --version 2"),
        (["score", "--mend"], "--mend is version 2's, so it needs --version 2"),
        (["ask", "--baseline"], "--baseline is version 2's, so it needs --version 2"),
        (["score", "--baseline"], "--baseline is version 2's, so it needs --version 2"),
        (["score", "--retry"], "--retry is version 2's, so it needs --version 2"),
        (["ask", "--final", "--version", "2"], "--final is version 1's: version 2 has none yet"),
        (["score", "--final", "--version", "2"], "--final is version 1's: version 2 has none yet"),
        (["ask", "--mend", "--version", "2", "--only", "C"], "--mend asks contender D alone"),
        (["ask", "--version", "3"], "argument --version: invalid choice: 3 (choose from 1, 2)"),
        (["score", "--final", "--mend"], "argument --mend: not allowed with argument --final"),
        (["ask", "--again", "--mend"], "argument --mend: not allowed with argument --again"),
        (
            ["score", "--mend", "--baseline"],
            "argument --baseline: not allowed with argument --mend",
        ),
        (
            ["score", "--baseline", "--retry"],
            "argument --retry: not allowed with argument --baseline",
        ),
        (["open", "--version", "2"], "unrecognized arguments: --version 2"),
        (["ask", "--router"], "--router is version 2's, so it needs --version 2"),
        (["score", "--router"], "--router is version 2's, so it needs --version 2"),
        (["ask", "--router", "--version", "2", "--only", "D"], "--router asks contender E alone"),
        (["ask", "--only", "E"], "contender E is version 2's, so it needs --version 2"),
        (["ask", "--final", "--only", "E"], "contender E is version 2's, so it needs --version 2"),
        (
            ["ask", "--version", "2", "--baseline", "--only", "E"],
            "contender E is asked the 32 open questions with --router",
        ),
        (
            ["ask", "--version", "2", "--again", "--only", "D"],
            "version 2 asks the older questions once, so it has no --again",
        ),
        (
            ["ask", "--version", "2", "--only", "D", "--only", "A"],
            "version 2 asks the older questions of D and E alone, as the blueprint says",
        ),
    ],
)
def test_what_a_version_does_not_have_is_refused_in_words(typed, why, monkeypatch, capsys):
    commands = ("ask_contenders", "score_contest", "score_final", "score_mend", "score_baseline")
    for name in (*commands, "score_retry"):
        monkeypatch.setattr(cli, name, lambda *given, **others: pytest.fail("it ran"))
    with pytest.raises(SystemExit) as raised:
        main(["contest", *typed])
    assert raised.value.code == 2
    # Some Python releases put a refused number in quotes and others don't, even within 3.12.
    said = re.sub(r"'(\d)'", r"\1", capsys.readouterr().err.strip())
    assert said.endswith(f"error: {why}")


# Version 2's baseline: the open questions three times each, the marks, and the scores.

OPEN = [
    {
        "id": "meaning-01",
        "kind": "meaning",
        "split": "tuning",
        "text": "Which cards may attack at once?",
        "rule": "Right: cards that may attack the turn they come. Wrong: the rest.",
    },
    {
        "id": "mixed-01",
        "kind": "mixed",
        "split": "tuning",
        "text": "Which green cards may attack at once?",
        "rule": "Right: cards that may attack the turn they come. Wrong: the rest.",
        "shared": [],
        "query": "SELECT card_id FROM card_colour WHERE colour = 'G'",
    },
    {
        "id": "ruling-01",
        "kind": "ruling",
        "split": "tuning",
        # Every contender's answer to this one is right, and none can name a ruling for it.
        "text": "Which of the raider and the elder may attack at once?",
        "answer": {"kind": "values", "values": ["Cinderpot Raider"]},
        "parts": [{"rulings": [], "texts": []}],
    },
]
ELDER = "00000000-0000-4000-8000-000000000001"


@pytest.fixture
def baselining(asking, first_told, invented_graph, database_url, monkeypatch, tmp_path, capsys):
    """The baseline on three open questions, and the commands that mark and score it."""
    counts = {"id": RAIDER, "name": "Cinderpot Raider"}, {"id": ELDER, "name": "Mossback Elder"}
    both = {"count": [counts[0]], "miss": [counts[1]]}
    files = {
        "fresh.json": {"tuning": OPEN},
        "agreed.json": {"questions": {"meaning-01": both, "mixed-01": both}},
    }
    for name, record in files.items():
        (tmp_path / name).write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setattr(cli, "FRESH_RESULTS", tmp_path / "fresh.json")
    monkeypatch.setattr(baseline, "AGREED", tmp_path / "agreed.json")
    asking.says_checked()

    class Baseline:
        sheets, marks, results = tmp_path / "sheets", tmp_path / "marks.json", tmp_path / "v2.json"
        sheets_again, marks_again = tmp_path / "sheets-again", tmp_path / "marks-again.json"
        results_again = tmp_path / "v2-again.json"

        @staticmethod
        def asks(model=None, **others):
            return asking(model, which="baseline", version=2, **others)

        def marks_with(self, write_sheets=False, write=False, **others):
            settings = {
                "url": database_url,
                "schema": invented_graph[1],
                "folder": asking.folder,
                "sheets": self.sheets,
                "results": self.marks,
            }
            code = mark_baseline(write_sheets, write, **settings | others)
            return code, capsys.readouterr().out.strip().splitlines()

        def marks_with_again(self, write_sheets=False, write=False):
            code = mark_retry(
                write_sheets,
                write,
                url=database_url,
                schema=invented_graph[1],
                folder=asking.folder,
                sheets=self.sheets_again,
                results=self.marks_again,
            )
            return code, capsys.readouterr().out.strip().splitlines()

        def scores_again(self, write=False):
            code = score_retry(
                self.results_again, write, asking.folder, self.marks, self.marks_again
            )
            return code, capsys.readouterr().out.strip().splitlines()

        def scores(self, write=False):
            code = score_baseline(self.results, write, asking.folder, self.marks)
            return code, capsys.readouterr().out.strip().splitlines()

        def cards_on(self, name, again=False):
            """The names of the cards on a sheet, in its order."""
            path = (self.sheets_again if again else self.sheets) / f"{name}.json"
            sheet = json.loads(path.read_text(encoding="utf-8"))
            return [row["card"].split("\n")[0].split(" {")[0] for row in sheet["rows"]]

        def mark(self, name, marks, again=False):
            path = (self.sheets_again if again else self.sheets) / f"{name}.json"
            sheet = json.loads(path.read_text(encoding="utf-8"))
            for row, mark in zip(sheet["rows"], marks, strict=True):
                row["mark"] = mark
            path.write_text(json.dumps(sheet), encoding="utf-8")

    return Baseline()


@pytest.mark.db
def test_the_baseline_is_priced_by_its_first_few_and_then_asked_three_times(asking, baselining):
    assert baselining.asks(yes=False) == (
        0,
        [
            "3 questions three times for A, B, C and D, answered by claude-haiku-5-5: 36 answers "
            f"to get, and 0 already kept in {asking.folder}/.",
            "Spent so far: $0.0000. The cap is $10.00, over every run together.",
            "This run has a limit of its own as well, $1.00, and has spent $0.0000 of it.",
            *(f"{letter}: no answers yet." for letter in "ABCD"),
            "Nothing was asked. This spends money, so say yes to it with: --yes",
        ],
    )
    model = StandIn()
    code, lines = baselining.asks(model, first=3)
    assert code == 0 and len(model.sent) == 18
    assert lines[0].startswith("3 questions for A, B, C and D, answered by claude-haiku-5-5: 12 ")
    # One round is asked, and the price is said for all three.
    assert lines[-6:-1] == [
        "A: 3 answers for $0.0006, $0.00020 each; about $0.00 for all 3 three times.",
        "B: 3 answers for $0.0006, $0.00020 each; about $0.00 for all 3 three times.",
        "C: 3 answers for $0.0012, $0.00040 each; about $0.00 for all 3 three times.",
        "D: 3 answers for $0.0012, $0.00040 each; about $0.00 for all 3 three times.",
        "All 3 questions three times, for A, B, C and D: about $0.01.",
    ]
    model = StandIn()
    code, lines = baselining.asks(model)
    assert code == 0 and len(model.sent) == 36
    assert lines[2] == (
        "This run has a limit of its own as well, $1.00, and has spent $0.0036 of it."
    )
    assert lines[-1] == (
        "All 3 questions are answered three times by A, B, C and D, and every reply is kept."
    )
    assert names_in(asking.folder) == [f"v2-baseline-{letter}-r1.jsonl" for letter in "ABCD"]
    # A second time there is nothing to ask, so nothing is paid for twice.
    model = StandIn()
    code, lines = baselining.asks(model)
    assert (code, model.sent) == (0, [])
    assert lines[-2:] == [
        "All 3 questions three times, for A, B, C and D: about $0.01.",
        "Every one of these is answered already, so nothing was asked.",
    ]


@pytest.mark.db
def test_the_baseline_stops_at_its_own_limit_or_at_the_cap(asking, baselining, monkeypatch):
    monkeypatch.setattr(baseline, "LIMIT", 0.0)  # which is this run's, and no other's
    assert asking(StandIn())[0] == 0  # $0.0048 that isn't this run's
    code, lines = baselining.asks(model := StandIn())
    assert (code, model.sent) == (1, []) and "past its own limit, $0.00." in lines[-1]
    monkeypatch.setattr(baseline, "LIMIT", 0.006)
    code, lines = baselining.asks(StandIn())
    assert code == 1
    spent = runs.spent_so_far(asking.folder)
    assert 0.0048 < spent <= 0.0048 + 0.006
    assert lines[-1] == (
        "Stopped: the next question could take this run past its own limit, $0.01. Every reply "
        f"that came back is kept, and ${spent:.4f} is spent in all. The same command asks more "
        "only if the limit has room for it."
    )
    monkeypatch.setattr(baseline, "LIMIT", 1.0)
    code, lines = baselining.asks(StandIn(), cap=spent + 0.0001)
    assert code == 1
    assert lines[-1].startswith("Stopped: the next question could take the total past $0.01. ")


@pytest.mark.db
def test_the_baseline_waits_until_d_is_mended(asking, baselining):
    asking.checked.unlink()
    model = StandIn()
    code, lines = baselining.asks(model)
    assert (code, model.sent) == (1, []) and "--mend" in lines[-1]


@pytest.mark.db
def test_the_cards_are_marked_on_sheets_and_the_scores_come_from_the_marks(baselining, asking):
    sheets_first = "Write the sheets with: topdeck contest marks --sheets"
    how = "Ask them with: topdeck contest ask --version 2 --baseline --yes"
    missing = f"A has 9 of the 9 questions still to answer, so there is nothing to score yet. {how}"
    assert baselining.marks_with(True) == baselining.scores() == (1, [missing])
    assert baselining.asks(StandIn(), first=3)[0] == 0
    missing = f"A has 6 of the 9 questions still to answer, so there is nothing to score yet. {how}"
    assert baselining.marks_with(True) == baselining.scores() == (1, [missing])
    assert baselining.asks(StandIn())[0] == 0
    assert baselining.scores() == (1, [f"The cards aren't marked yet. {sheets_first}"])
    assert baselining.marks_with() == (1, [f"The cards aren't marked yet. {sheets_first}"])
    path = baselining.sheets / "meaning-01.json"
    assert baselining.marks_with(write=True) == (
        1,
        [f"Nothing was recorded. {path} isn't here. {sheets_first}"],
    )

    # The one card that all four named for each question is on each sheet once.
    written = f"3 sheets are in {baselining.sheets}/: 2 cards on 2, and 2 queries on one."
    then = (
        f"Mark every row y or n. Whoever marks the cards sees neither the answers, nor "
        f"{baseline.AGREED}, nor queries.json, which shows what D looked for. Then record the "
        "marks with: topdeck contest marks --write"
    )
    assert baselining.marks_with(True) == (0, [written, then])
    assert baselining.marks_with(True) == (0, [written, then])
    kept = path.read_text(encoding="utf-8")
    sheet = json.loads(kept)
    assert kept == json.dumps(sheet, indent=2, ensure_ascii=False) + "\n"
    assert sheet["rule"] == OPEN[0]["rule"] and len(sheet["rows"]) == 1
    assert sheet["rows"][0]["card"].startswith("Cinderpot Raider")
    assert "Haste" in sheet["rows"][0]["card"] and sheet["rows"][0]["mark"] == ""
    queries = baselining.sheets / "queries.json"
    asked = json.loads(queries.read_text(encoding="utf-8"))
    assert [row["query"] for row in asked["rows"]] == [StandIn.query] * 2

    # A sheet that holds marks, or that can't be read, is left as it is. Any other is written.
    def left(*names):
        return (
            f"Left as they were, since they may hold marks: {', '.join(names)}. To start one "
            "again, move it aside first."
        )

    path.write_text(kept[:-3], encoding="utf-8")
    assert baselining.marks_with(True) == (0, [written, left("meaning-01.json"), then])
    assert path.read_text(encoding="utf-8") == kept[:-3]
    path.write_text(kept, encoding="utf-8")
    baselining.mark("meaning-01", "y")
    baselining.mark("queries", "ny")
    now = path.read_bytes(), queries.read_bytes()
    (baselining.sheets / "mixed-01.json").unlink()
    both_left = left("meaning-01.json", "queries.json")
    assert baselining.marks_with(True) == (0, [written, both_left, then])
    assert (path.read_bytes(), queries.read_bytes()) == now
    # A mark that is missing is told.
    assert baselining.marks_with(write=True) == (
        1,
        ["Nothing was recorded. mixed-01: row 1 is marked '', not y or n."],
    )
    assert not baselining.marks.exists()
    baselining.mark("mixed-01", "y")
    assert baselining.marks_with(write=True) == (
        0,
        [f"The marks on 2 cards and 2 queries are in {baselining.marks}."],
    )
    kept = baselining.marks.read_text(encoding="utf-8")
    marks = json.loads(kept)
    assert kept == json.dumps(marks, indent=2, ensure_ascii=False) + "\n"
    assert (marks["version"], marks["snapshot"]) == (2, cli.SNAPSHOT_DATE)
    on_sheet = {row["question"]: mark for row, mark in zip(asked["rows"], "ny", strict=True)}
    texts = {one["id"]: one["text"] for one in OPEN}
    assert len(on_sheet) == 2 == len(marks["queries"])
    for one in marks["queries"]:
        assert one["mark"] == on_sheet[texts[one["question"]]]
        assert one["query"] == contenders.words_hash(StandIn.query)
    assert [entry["cards"] for entry in marks["questions"]] == [
        [{"id": RAIDER, "name": "Cinderpot Raider", "mark": "y"}],
        # It is red, so the graph says it lacks the fact.
        [{"id": RAIDER, "name": "Cinderpot Raider", "mark": "y", "fact": False}],
    ]
    stand = f"The marks on 2 cards and 2 queries in {baselining.marks} fit the answers and"
    assert baselining.marks_with() == (0, [f"{stand} the graph."])

    code, lines = baselining.scores()
    assert code == 1 and lines[-1].endswith(
        "Record it with: topdeck contest score --version 2 --baseline --write"
    )
    assert baselining.scores(write=True)[0] == 0
    code, lines = baselining.scores()
    assert code == 0
    assert lines[:-1] == [
        "The 3 open questions, asked three times each:",
        "",
        "                                               A           B           C           D",
        "  rulings right, of 1                    0, 0, 0     0, 0, 0     0, 0, 0     0, 0, 0",
        "  right with or without a source         1, 1, 1     1, 1, 1     1, 1, 1     1, 1, 1",
        "  meaning, precision                      1.0000      1.0000      1.0000      1.0000",
        "  meaning, recall                         1.0000      1.0000      1.0000      1.0000",
        "  meaning, f1                             1.0000      1.0000      1.0000      1.0000",
        "  mixed, precision                        0.0000      0.0000      0.0000      0.0000",
        "  mixed, recall                           0.0000      0.0000      0.0000      0.0000",
        "  mixed, f1                               0.0000      0.0000      0.0000      0.0000",
        "  both, precision                         0.5000      0.5000      0.5000      0.5000",
        "  both, recall                            0.5000      0.5000      0.5000      0.5000",
        "  both, f1                                0.5000      0.5000      0.5000      0.5000",
        "  agreed cards named, of 2               2, 2, 2     2, 2, 2     2, 2, 2     2, 2, 2",
        "  names no card bears                          0           0           0           0",
        "  cost                                   $0.0018     $0.0018     $0.0036     $0.0036",
        "",
        "The marks: 1 of 2 cards count. Of the 2 cards that came back and that both helpers had "
        "marked alike, 2 were marked as they did.",
        "",
        "Why D missed a card that counts, or named one that doesn't, over the three rounds:",
        "",
        "       0  its query looked for other words",
        "       0  its query brought the card, and it passed it over",
        "       0  it named a card from its rows that the rule doesn't count",
        "       3  it named a card without the fact",
        "       0  its query chose by something else than the rules text",
        "       0  it named a card that wasn't in its rows",
        "       0  a name no card bears",
        "       0  a list cut short",
        "       0  it had no rows with cards in them",
        "       0  it gave no list of cards",
        "",
        "The two bars for links pulled out of rules text, both set before the run:",
        "  holds     D scores under 0.75 on the 12 Meaning and Mixed questions, or names fewer "
        "than 36 of the 48 agreed cards",
        "  does not  at least half of the cards D missed or got wrong come from how it read the "
        "rules text",
        "",
        "They don't both hold, so the results don't call for links.",
        "",
    ]
    record = json.loads(baselining.results.read_text(encoding="utf-8"))
    assert record["version"] == 2 and record["revisions"] == dict.fromkeys("ABCD", 1)


@pytest.fixture
def marked(baselining):
    """The baseline asked, marked and recorded."""
    assert baselining.asks(StandIn())[0] == baselining.marks_with(True)[0] == 0
    for name, marks in (("meaning-01", "y"), ("mixed-01", "y"), ("queries", "yy")):
        baselining.mark(name, marks)
    assert baselining.marks_with(write=True)[0] == 0
    return baselining


@pytest.mark.db
def test_a_sheet_holds_the_cards_that_any_contender_named(asking, baselining):
    """Here only A named the Elder, and only in its second round."""
    assert baselining.asks(StandIn())[0] == 0
    [path] = asking.folder.glob("v2-baseline-A-*.jsonl")
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    second = [line for line in baseline.answers(lines) if line["repeat"] == 2]
    [one] = [line for line in second if line["question"] == "meaning-01"]
    one["form"]["items"], one["cards"] = ["Mossback Elder"], [ELDER]
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    code, lines = baselining.marks_with(True)
    assert code == 0 and "/: 3 cards on 2, and 2 queries on one." in lines[0]
    sheet = json.loads((baselining.sheets / "meaning-01.json").read_text(encoding="utf-8"))
    names = {row["card"].splitlines()[0] for row in sheet["rows"]}
    assert len(names) == 2 and any("Mossback Elder" in name for name in names)


@pytest.mark.db
def test_marks_that_do_not_fit_are_told_and_nothing_is_scored(marked):
    marks = json.loads(marked.marks.read_text(encoding="utf-8"))
    assert [one["mark"] for one in marks["queries"]] == ["y", "y"]

    def spoilt(change):
        again = json.loads(json.dumps(marks))
        change(again["questions"])
        marked.marks.write_text(json.dumps(again), encoding="utf-8")

    spoilt(lambda entries: entries[0]["cards"].clear())
    why = "meaning-01: the cards with marks are not the ones the answers name"
    last = f"The marks in {marked.marks} don't fit the answers or the graph."
    assert marked.marks_with() == (1, [f"- {why}", last])
    nothing = f"Nothing was scored. {marked.marks} doesn't fit the answers: {why}."
    assert marked.scores() == (1, [nothing])
    # A fact is the graph's to say, not the record's.
    spoilt(lambda entries: entries[1]["cards"][0].update(fact=True))
    why = "mixed-01: the graph says something else of its cards"
    assert marked.marks_with() == (1, [f"- {why}", last])
    # And the cards that both helpers marked alike must be of the same questions.
    marked.marks.write_text(json.dumps(marks), encoding="utf-8")
    assert marked.marks_with()[0] == 0
    agreed = json.loads(baseline.AGREED.read_text(encoding="utf-8"))
    del agreed["questions"]["mixed-01"]
    baseline.AGREED.write_text(json.dumps(agreed), encoding="utf-8")
    assert marked.marks_with() == (1, [f"- {baseline.OTHER_QUESTIONS}", last])


@pytest.mark.db
def test_a_sheet_that_was_changed_or_can_not_be_read_is_not_recorded(marked):
    before = marked.marks.read_bytes()
    path = marked.sheets / "meaning-01.json"
    kept = path.read_text(encoding="utf-8")
    path.write_text(kept.replace("Haste", "Reach"), encoding="utf-8")
    code, lines = marked.marks_with(write=True)
    assert code == 1 and lines == [
        "Nothing was recorded. meaning-01: this isn't the sheet as it would be written now, so its "
        "marks may be on other words. Move it aside, write it again and mark it again."
    ]
    # Moved aside, it is written again alone, and the marks on the others stay.
    path.rename(path.with_suffix(".aside"))
    code, lines = marked.marks_with(True)
    assert code == 0 and "hold marks: mixed-01.json, queries.json. To start one" in lines[1]
    assert json.loads(path.read_text(encoding="utf-8"))["rows"][0]["mark"] == ""
    path.write_text(kept[:-5], encoding="utf-8")
    code, lines = marked.marks_with(write=True)
    assert code == 1
    assert lines[0].startswith(f"Nothing was recorded. The record at {path} is not valid JSON")
    # Such a file may hold marks as well, so it isn't written over either.
    code, lines = marked.marks_with(True)
    assert code == 0 and "marks: meaning-01.json, mixed-01.json, queries.json. " in lines[1]
    assert path.read_text(encoding="utf-8") == kept[:-5]
    assert marked.marks.read_bytes() == before


@pytest.mark.db
def test_the_page_says_so_when_both_bars_hold(marked, monkeypatch):
    """Here it is the wrong fact that D's misses come from. Were that a matter of reading, both
    bars would hold."""
    assert marked.scores()[1][-3].startswith("They don't both hold")
    monkeypatch.setattr(baseline, "READING", (*baseline.READING, baseline.WRONG_FACT))
    code, lines = marked.scores(write=True)
    assert code == 0 and lines[-3] == "Both hold, so the results call for links."
    assert json.loads(marked.results.read_text(encoding="utf-8"))["links_are_called_for"] is True


@pytest.mark.db
def test_answers_that_can_not_be_read_are_told_before_any_sheet_or_score(marked, asking):
    [path] = asking.folder.glob("v2-baseline-B-*.jsonl")
    path.write_text("{\n" + path.read_text(encoding="utf-8"), encoding="utf-8")
    for code, lines in (marked.marks_with(True), marked.marks_with(), marked.scores()):
        assert code == 1 and len(lines) == 1 and path.name in lines[0], lines


@pytest.mark.db
def test_the_marks_need_the_graph_and_say_so(marked):
    told = "The graph isn't built yet. Build it with: topdeck graph build"
    assert marked.marks_with(schema="no_such_schema") == (1, [told])


@pytest.mark.db
@pytest.mark.parametrize("which", ["fresh", "agreed", "marks"])
def test_a_record_that_is_missing_or_broken_is_told_and_nothing_goes_on(marked, which):
    path = {"fresh": cli.FRESH_RESULTS, "agreed": baseline.AGREED, "marks": marked.marks}[which]
    path.write_text("{", encoding="utf-8")
    steps = [marked.marks_with, marked.scores]
    if which == "fresh":
        steps += [lambda: marked.marks_with(True), lambda: marked.asks(StandIn())]
    said = [step() for step in steps]
    assert {code for code, _ in said} == {1}
    for _, lines in said:
        assert len(lines) == 1 and f"{path} is not valid JSON" in lines[0], lines
    path.unlink()
    said = [step() for step in steps]
    assert {code for code, _ in said} == {1}
    gone = (
        "The cards aren't marked yet. "
        if which == "marks"
        else f"The questions in {path} aren't here. Run this from the repo's own folder."
    )
    for _, lines in said:
        assert len(lines) == 1 and lines[0].startswith(gone), lines


# The retry: contender D alone once more, under its second wording.


class LooksAgain(StandIn):
    """It names the Elder as well for one question, and the Elder alone for the other."""

    query = "SELECT name, rules_text FROM cards"

    def send(self, request):
        reply = super().send(request)
        for question, names in (
            ("Which cards may", '"Cinderpot Raider", "Mossback Elder"'),
            ("Which green cards may", '"Mossback Elder"'),
        ):
            if question in request["messages"][0]["content"]:
                reply = replace(reply, text=reply.text.replace('"Cinderpot Raider"', names))
        return reply


@pytest.fixture
def retried(marked, asking, first_told):
    """The first run scored, and then D asked again under today's words."""
    assert marked.scores(write=True)[0] == 0
    marked.kept = {
        path: path.read_bytes()
        for path in (*asking.folder.glob("*.jsonl"), marked.marks, marked.results)
    }
    first_told()
    asking.says_checked()
    marked.model = LooksAgain()
    marked.asked = marked.asks(marked.model)
    return marked


@pytest.mark.db
def test_the_retry_asks_d_alone_and_the_first_result_stands_as_it_was(retried, asking):
    code, lines = retried.asked
    assert code == 0 and len(retried.model.sent) == 18
    assert lines[0] == (
        "3 questions three times for A, B, C and D, answered by claude-haiku-5-5: 9 answers to "
        f"get, and 27 already kept in {asking.folder}/."
    )
    assert names_in(asking.folder) == [
        "v2-baseline-A-r1.jsonl",
        "v2-baseline-B-r1.jsonl",
        "v2-baseline-C-r1.jsonl",
        "v2-baseline-D-r1.jsonl",
        "v2-baseline-D-r2.jsonl",
    ]
    code, lines = retried.scores()
    assert code == 0 and lines[-1] == f"Every score matches {retried.results}."
    assert retried.marks_with()[0] == 0
    assert {path: path.read_bytes() for path in retried.kept} == retried.kept


@pytest.mark.db
def test_the_retry_is_marked_on_sheets_of_its_own_and_scored_beside_the_first(
    retried, asking, monkeypatch, tmp_path
):
    sheets_first = "Write the sheets with: topdeck contest marks --retry --sheets"
    gone = f"{retried.marks_again} isn't here. {sheets_first}"
    assert retried.scores_again() == (1, [gone])
    assert retried.marks_with_again() == (1, [f"The cards aren't marked yet. {sheets_first}"])
    path = retried.sheets_again / "meaning-01.json"
    assert retried.marks_with_again(write=True) == (
        1,
        [f"Nothing was recorded. {path} isn't here. {sheets_first}"],
    )
    # For each question the Elder is new, and the Raider, marked before, stands beside it. So does
    # D's first query beside its second.
    code, lines = retried.marks_with_again(True)
    assert code == 0
    assert lines[0] == (
        f"3 sheets are in {retried.sheets_again}/: 4 cards on 2, and 4 queries on one."
    )
    assert lines[1] == (
        "Mark every row y or n. Whoever marks the cards sees neither the answers, nor "
        f"{baseline.AGREED}, nor queries.json, which shows what D looked for, nor "
        f"{baseline.MARKS}, nor the sheets it came from, which show which cards are new. Then "
        "record the marks with: topdeck contest marks --retry --write"
    )
    order = {}
    for name in ("meaning-01", "mixed-01"):
        sheet = json.loads((retried.sheets_again / f"{name}.json").read_text(encoding="utf-8"))
        order[name] = [row["card"].split("\n")[0].split(" {")[0] for row in sheet["rows"]]
        assert sorted(order[name]) == ["Cinderpot Raider", "Mossback Elder"]
        assert set(sheet) == {"question", "rule", "how", "rows"}
        assert all(set(row) == {"row", "card", "mark"} for row in sheet["rows"])
    # The Raider's second mark on the green cards is another than its first.
    said = {
        "meaning-01": {"Cinderpot Raider": "y", "Mossback Elder": "n"},
        "mixed-01": {"Cinderpot Raider": "n", "Mossback Elder": "y"},
    }
    for name, marks in said.items():
        retried.mark(name, [marks[card] for card in order[name]], again=True)
    retried.mark("queries", "yyyy", again=True)
    assert retried.marks_with_again(write=True) == (
        0,
        [f"The marks on 4 cards and 4 queries are in {retried.marks_again}."],
    )
    assert retried.marks_with_again() == (
        0,
        [
            f"The marks on 4 cards and 4 queries in {retried.marks_again} fit the answers and the "
            "graph."
        ],
    )

    monkeypatch.setattr(baseline, "LEAST_RULINGS", 0)
    monkeypatch.setattr(baseline, "LEAST_ALIKE", 50)
    code, lines = retried.scores_again()
    assert code == 1 and lines[-1].endswith(
        "Record it with: topdeck contest score --version 2 --retry --write"
    )
    assert retried.scores_again(write=True)[0] == 0
    code, lines = retried.scores_again()
    assert code == 0 and lines[-1] == f"Every score matches {retried.results_again}."
    # Of the two that count now, the Raider for the one and the Elder for the other, everyone named
    # the first. D named both the second time, and one that doesn't count.
    assert lines[:-1] == [
        "The 3 open questions, asked three times each, and D three times more under its new "
        "wording:",
        "",
        "                                               A           B           C           D     "
        "D again",
        "  rulings right, of 1                    0, 0, 0     0, 0, 0     0, 0, 0     0, 0, 0     "
        "0, 0, 0",
        "  right with or without a source         1, 1, 1     1, 1, 1     1, 1, 1     1, 1, 1     "
        "1, 1, 1",
        "  meaning, precision                      1.0000      1.0000      1.0000      1.0000      "
        "0.5000",
        "  meaning, recall                         1.0000      1.0000      1.0000      1.0000      "
        "1.0000",
        "  meaning, f1                             1.0000      1.0000      1.0000      1.0000      "
        "0.6667",
        "  mixed, precision                        0.0000      0.0000      0.0000      0.0000      "
        "1.0000",
        "  mixed, recall                           0.0000      0.0000      0.0000      0.0000      "
        "1.0000",
        "  mixed, f1                               0.0000      0.0000      0.0000      0.0000      "
        "1.0000",
        "  both, precision                         0.5000      0.5000      0.5000      0.5000      "
        "0.7500",
        "  both, recall                            0.5000      0.5000      0.5000      0.5000      "
        "1.0000",
        "  both, f1                                0.5000      0.5000      0.5000      0.5000      "
        "0.8333",
        "  agreed cards named, of 2               2, 2, 2     2, 2, 2     2, 2, 2     2, 2, 2     "
        "1, 1, 1",
        "  names no card bears                          0           0           0           0     "
        "      0",
        "  cost                                   $0.0018     $0.0018     $0.0036     $0.0036     "
        "$0.0036",
        "",
        "The marks: 2 of 4 cards count. Of the 2 cards that were marked a second time, 1 got the "
        "same mark, and of the 2 queries 2 did.",
        "",
        "Why D missed a card that counts, or named one that doesn't, before and after:",
        "",
        "       0       0  its query looked for other words",
        "       0       0  its query brought the card, and it passed it over",
        "       0       3  it named a card from its rows that the rule doesn't count",
        "       3       0  it named a card without the fact",
        "       3       0  its query chose by something else than the rules text",
        "       0       0  it named a card that wasn't in its rows",
        "       0       0  a name no card bears",
        "       0       0  a list cut short",
        "       0       0  it had no rows with cards in them",
        "       0       0  it gave no list of cards",
        "",
        "The two bars for links pulled out of rules text, on D's second answers:",
        "  holds     D scores under 0.75 on the 12 Meaning and Mixed questions, or names fewer "
        "than 36 of the 48 agreed cards",
        "  holds     at least half of the cards D missed or got wrong come from how it read the "
        "rules text",
        "",
        "The new wording is kept if all of these hold:",
        "  holds     D has at least 0 of the 1 rulings right on average",
        "  holds     its F1 on Meaning and Mixed is no lower than before",
        "  holds     at least 50% of the cards marked twice got the same mark",
        "",
        "They do, so it is kept, and its answers decide.",
        "The results call for links.",
        "",
    ]
    record = json.loads(retried.results_again.read_text(encoding="utf-8"))
    assert record["version"] == 2
    assert record["revisions"] == {"A": 1, "B": 1, "C": 1, "D": 1, "D again": 2}

    # Were the two lots of marks too far apart, the first result would stand, and that one calls
    # for nothing. Then nothing more is asked under the new wording.
    monkeypatch.setattr(baseline, "LEAST_ALIKE", 51)
    code, lines = retried.scores_again(write=True)
    assert code == 0
    assert "  does not  at least 51% of the cards marked twice got the same mark" in lines
    assert lines[-4:-2] == [
        "They don't, so the old wording and the first result stand.",
        "The results do not call for links.",
    ]
    model = StandIn()
    for which in ("baseline", "tuning", "again"):
        assert asking(model, which=which, version=2) == (
            1,
            [
                f"Nothing was asked. By {retried.results_again}, revision 2 of D's instructions "
                "isn't kept. Put the wording before it back in "
                f"{contenders.VERSIONS[2]}, and log that. Its answers are kept, and stand."
            ],
        )
    assert model.sent == []
    # The others may still be asked, and D as well once its old words are back in the log.
    assert asking(model, letters=("A",), which="baseline", version=2)[0] == 0
    logged(tmp_path, monkeypatch, as_first_told)
    second = contenders.read_prompts(contenders.VERSIONS[2])
    assert [one["number"] for one in second.revisions] == [1, 2, 3, 4]
    assert contenders.revision("D", second) == 1
    asking.says_checked()
    code, lines = retried.asks(model)
    assert code == 0 and model.sent == []
    assert lines[-1] == "Every one of these is answered already, so nothing was asked."
    assert retried.scores_again()[0] == 0  # the retry is still revision 2's


# Contender E on the open questions.


class Plans(StandIn):
    """It carries a plan out, and names a third card for the one question."""

    def send(self, request):
        reply = super().send(request)
        for question, names in (
            ("Which cards may", '"Cinderpot Raider", "Kindle // Quench"'),
            ("Which green cards may", '"Mossback Elder"'),
        ):
            if question in request["messages"][0]["content"]:
                reply = replace(reply, text=reply.text.replace('"Cinderpot Raider"', names))
        return reply


@pytest.fixture
def planning(retried, asking, database_url, invented_graph, monkeypatch, tmp_path, capsys):
    """Both lots of marks that are given before E is asked, and the commands of its run."""
    assert retried.marks_with_again(True)[0] == 0
    for name, marks in (
        ("meaning-01", {"Cinderpot Raider": "y", "Mossback Elder": "n"}),
        ("mixed-01", {"Cinderpot Raider": "y", "Mossback Elder": "y"}),
    ):
        retried.mark(name, [marks[card] for card in retried.cards_on(name, again=True)], again=True)
    retried.mark("queries", "yyyy", again=True)
    assert retried.marks_with_again(write=True)[0] == 0
    monkeypatch.setattr(baseline, "MARKS", retried.marks)
    monkeypatch.setattr(baseline, "RETRY_MARKS", retried.marks_again)

    class Planning:
        sheets, marks = tmp_path / "sheets-router", tmp_path / "marks-router.json"
        results = asking.planned

        @staticmethod
        def asks(model=None, which="router", **others):
            return asking(model, letters=("E",), which=which, version=2, **others)

        def marks_with(self, write_sheets=False, write=False):
            settings = {"url": database_url, "schema": invented_graph[1]}
            places = {"folder": asking.folder, "sheets": self.sheets, "results": self.marks}
            code = mark_router(write_sheets, write, **settings | places)
            return code, capsys.readouterr().out.strip().splitlines()

        def mark_all(self):
            """A yes for every card on the sheets."""
            assert self.marks_with(True)[0] == 0
            for path in self.sheets.iterdir():
                sheet = json.loads(path.read_text(encoding="utf-8"))
                sheet["rows"] = [row | {"mark": "y"} for row in sheet["rows"]]
                path.write_text(json.dumps(sheet), encoding="utf-8")
            assert self.marks_with(write=True)[0] == 0

        def scores(self, write=False):
            code = score_router(self.results, write, asking.folder, self.marks)
            return code, capsys.readouterr().out.strip().splitlines()

    return Planning()


@pytest.mark.db
def test_e_is_priced_by_its_first_few_and_then_asked_the_open_questions_three_times(
    asking, planning
):
    limit = "This card has a limit of its own as well, $2.50, and has spent ${} of it."
    before = {path: path.read_bytes() for path in asking.folder.glob("*.jsonl")}
    assert planning.asks(yes=False) == (
        0,
        [
            "3 questions three times for E, answered by claude-haiku-5-5: 9 answers to get, and 0 "
            f"already kept in {asking.folder}/.",
            "Spent so far: $0.0144. The cap is $10.00, over every run together.",
            limit.format("0.0000"),
            "E: no answers yet.",
            "Nothing was asked. This spends money, so say yes to it with: --yes",
        ],
    )
    code, lines = planning.asks(model := Plans(), first=3)
    # Four calls for each: the plan, a query, the filters and the answer.
    assert code == 0 and len(model.sent) == 12
    assert lines[0].startswith("3 questions for E, answered by claude-haiku-5-5: 3 answers to get")
    assert lines[-3:] == [
        "E: 3 answers for $0.0024, $0.00080 each; about $0.01 for all 3 three times.",
        "All 3 questions three times, for E: about $0.01.",
        "All 3 questions are answered by E, and every reply is kept.",
    ]
    code, lines = planning.asks(model := Plans())
    assert code == 0 and len(model.sent) == 24
    assert lines[2] == limit.format("0.0024")
    assert lines[-1] == "All 3 questions are answered three times by E, and every reply is kept."
    # A second time there is nothing to ask, so nothing is paid for twice.
    code, lines = planning.asks(model := Plans())
    assert (code, model.sent) == (0, [])
    assert lines[2] == limit.format("0.0072")
    assert lines[-1] == "Every one of these is answered already, so nothing was asked."
    assert set(names_in(asking.folder)) - {path.name for path in before} == {"v2-router-E-r3.jsonl"}
    assert {path: path.read_bytes() for path in before} == before


@pytest.mark.db
def test_e_is_marked_on_sheets_of_its_own_and_scored_beside_d_once_and_twice(
    planning, asking, monkeypatch
):
    missing = (
        "E has 9 of the 9 questions still to answer, so there is nothing to score yet. Ask them "
        "with: topdeck contest ask --version 2 --router --yes"
    )
    assert planning.marks_with(True) == planning.scores() == (1, [missing])
    assert planning.asks(Plans())[0] == 0
    sheets_first = "Write the sheets with: topdeck contest marks --router --sheets"
    assert planning.scores() == (1, [f"{planning.marks} isn't here. {sheets_first}"])
    assert planning.marks_with() == (1, [f"The cards aren't marked yet. {sheets_first}"])
    path = planning.sheets / "meaning-01.json"
    assert planning.marks_with(write=True) == (
        1,
        [f"Nothing was recorded. {path} isn't here. {sheets_first}"],
    )
    # Kindle is new for the first question, and one of the two that were marked stands beside it.
    # Nothing is new for the second, and no query is marked.
    assert planning.marks_with(True) == (
        0,
        [
            f"1 sheets are in {planning.sheets}/: 2 cards.",
            f"Mark every row y or n. Whoever marks the cards sees neither the answers, nor "
            f"{baseline.AGREED}, nor {baseline.MARKS}, nor {baseline.RETRY_MARKS}, nor the sheets "
            "they came from, which show which cards are new. Then record the marks with: topdeck "
            "contest marks --router --write",
        ],
    )
    assert [one.name for one in planning.sheets.iterdir()] == ["meaning-01.json"]
    sheet = json.loads(path.read_text(encoding="utf-8"))
    assert set(sheet) == {"question", "rule", "how", "rows"}
    assert sorted(row["card"].split("\n")[0] for row in sheet["rows"]) == [
        "Kindle",
        "Mossback Elder",
    ]
    for row in sheet["rows"]:
        row["mark"] = "y" if row["card"].startswith("Kindle") else "n"
    path.write_text(json.dumps(sheet), encoding="utf-8")
    assert planning.marks_with(write=True) == (
        0,
        [f"The marks on 2 cards are in {planning.marks}."],
    )
    assert planning.marks_with() == (
        0,
        [f"The marks on 2 cards in {planning.marks} fit the answers and the graph."],
    )

    monkeypatch.setattr(router, "LEAST_RULINGS", 0)
    code, lines = planning.scores()
    assert code == 1 and lines[-1].endswith(
        "Record it with: topdeck contest score --version 2 --router --write"
    )
    assert planning.scores(write=True)[0] == 0
    code, lines = planning.scores()
    assert code == 0 and lines[-1] == f"Every score matches {planning.results}."
    # Two cards count for the first question now, and D never named the second of them.
    assert lines[:-1] == [
        "The 3 open questions, asked three times each, of E, of D, and of D as if each had been "
        "asked twice:",
        "",
        "                                               E           D     D twice",
        "  rulings right, of 1                    0, 0, 0     0, 0, 0     0, 0, 0",
        "  right with or without a source         1, 1, 1     1, 1, 1     1, 1, 1",
        "  meaning, precision                      1.0000      0.5000      0.5000",
        "  meaning, recall                         1.0000      0.5000      0.5000",
        "  meaning, f1                             1.0000      0.5000      0.5000",
        "  mixed, precision                        1.0000      1.0000      1.0000",
        "  mixed, recall                           1.0000      1.0000      1.0000",
        "  mixed, f1                               1.0000      1.0000      1.0000",
        "  both, precision                         1.0000      0.7500      0.7500",
        "  both, recall                            1.0000      0.7500      0.7500",
        "  both, f1                                1.0000      0.7500      0.7500",
        "  agreed cards named, of 2               1, 1, 1     1, 1, 1     1, 1, 1",
        "  names no card bears                          0           0           0",
        "  cost                                   $0.0072     $0.0036     $0.0072",
        "",
        "The marks: 3 of 5 cards count. Of the 1 cards that were marked before, 1 got the same "
        "mark.",
        "Answers that ran out of room before they were whole: 0 of E's, 0 of D's.",
        "",
        "The routes E's steps took, and its plans step by step:",
        "",
        *(
            one
            for kind in ("meaning", "mixed", "ruling")
            for one in (
                f"  {kind}, 3 plans: query 3, search 0, filters 3",
                "       3  query, filters",
            )
        ),
        "",
        "The F1 on Meaning and Mixed, with each question left out in turn:",
        "",
        "  E        from 1.0000 without meaning-01 to 1.0000 without meaning-01",
        "  D        from 0.5000 without mixed-01 to 1.0000 without meaning-01",
        "  D twice  from 0.5000 without mixed-01 to 1.0000 without meaning-01",
        "",
        "The two bars for E's wording, both set before the run:",
        "  holds     E has at least 0 of the 1 rulings right on average",
        "  holds     its F1 on Meaning and Mixed is at least 0.76",
        "",
        "Both hold, so E is ready as it stands.",
        "",
    ]
    record = json.loads(planning.results.read_text(encoding="utf-8"))
    assert (record["version"], record["revisions"]) == (2, {"E": 3, "D": 2})
    assert record["ready_as_it_stands"] is True
    monkeypatch.setattr(router, "LEAST_F1", 1.01)
    code, lines = planning.scores()
    assert code == 1
    assert "  does not  its F1 on Meaning and Mixed is at least 1.01" in lines
    assert "They don't both hold, so E's wording gets its one change." in lines


def test_es_scores_need_the_record_of_the_open_questions(monkeypatch, tmp_path, capsys):
    gone = tmp_path / "fresh.json"
    monkeypatch.setattr(cli, "FRESH_RESULTS", gone)
    for asks in (
        lambda: score_router(tmp_path / "scores.json", False, tmp_path),
        lambda: mark_router(False, False, folder=tmp_path),
    ):
        assert asks() == 1
        assert str(gone) in capsys.readouterr().out


@pytest.mark.db
def test_marks_that_do_not_fit_es_answers_score_nothing(planning, monkeypatch):
    assert planning.asks(Plans())[0] == 0
    planning.mark_all()
    marks = json.loads(planning.marks.read_text(encoding="utf-8"))
    marks["questions"][0]["cards"].pop()
    planning.marks.write_text(json.dumps(marks), encoding="utf-8")
    assert planning.scores(write=True) == (
        1,
        [
            f"Nothing was scored. {planning.marks} doesn't fit the answers: meaning-01: the cards "
            "with marks are not the ones the answers name."
        ],
    )
    assert not planning.results.exists()
    # Without the marks that were given before, nothing says which cards are new.
    gone = planning.sheets / "gone.json"
    monkeypatch.setattr(baseline, "RETRY_MARKS", gone)
    for code, lines in (planning.marks_with(), planning.scores()):
        assert code == 1 and len(lines) == 1 and str(gone) in lines[0]


@pytest.mark.db
def test_answers_of_es_that_can_not_be_read_are_told_before_any_sheet_or_score(planning, asking):
    assert planning.asks(Plans())[0] == 0
    [path] = asking.folder.glob("v2-router-E-*.jsonl")
    path.write_text("{\n" + path.read_text(encoding="utf-8"), encoding="utf-8")
    for code, lines in (planning.marks_with(True), planning.marks_with(), planning.scores()):
        assert code == 1 and len(lines) == 1 and path.name in lines[0], lines


def test_a_plan_that_never_became_one_is_counted_in_words(capsys):
    routes = {"query": 2, "search": 1, "filters": 0}
    made = {"query, search": 1, "query": 1, "": 1}
    cli._say_plans({"mixed": {"plans": 3, "routes": routes, "in_order": made}})
    assert capsys.readouterr().out.splitlines()[-4:] == [
        "  mixed, 3 plans: query 2, search 1, filters 0",
        "       1  query, search",
        "       1  query",
        "       1  no plan that could be used",
    ]


@pytest.mark.db
def test_the_fifth_card_stops_at_its_own_limit_or_at_the_cap(asking, planning, monkeypatch):
    before = runs.spent_so_far(asking.folder)
    monkeypatch.setattr(router, "LIMIT", 0.0)
    code, lines = planning.asks(model := Plans())
    assert (code, model.sent) == (1, [])
    assert "Stopped: the next question could take this card past its own limit, $0.00." in lines[-1]
    monkeypatch.setattr(router, "LIMIT", 0.009)
    code, lines = planning.asks(Plans())
    assert code == 1
    spent = runs.spent_so_far(asking.folder)
    assert before < spent <= before + 0.009
    assert lines[-1] == (
        "Stopped: the next question could take this card past its own limit, $0.01. Every reply "
        f"that came back is kept, and ${spent:.4f} is spent in all. The same command asks more "
        "only if the limit has room for it."
    )
    # What the older questions cost comes out of the same limit.
    asking.says_planned()
    monkeypatch.setattr(router, "LIMIT", spent - before)
    for letters in (("E",), ("D",), ("D", "E")):
        code, lines = asking(model := Plans(), letters=letters, version=2)
        assert (code, model.sent) == (1, []) and "past its own limit" in lines[-1]
    asking.planned.unlink()
    monkeypatch.setattr(router, "LIMIT", 2.5)
    code, lines = planning.asks(Plans(), cap=spent + 0.0001)
    assert code == 1
    assert lines[-1].startswith("Stopped: the next question could take the total past $0.0")


@pytest.mark.db
def test_e_is_asked_the_older_questions_only_once_its_wording_is_settled(
    asking, monkeypatch, tmp_path
):
    asking.says_checked()
    waits = (
        "Nothing was asked. E is asked these once its wording is settled, and "
        f"{asking.planned} holds no scores of revision {{}}. Ask it the open questions with: "
        "topdeck contest ask --version 2 --router --yes. Then record them with: topdeck contest "
        "score --version 2 --router --write"
    )
    model = Plans()
    for which in ("tuning", "again"):
        assert asking(model, router.OLDER, which=which, version=2) == (1, [waits.format(3)])
    # E being ready says nothing for D, whose own refusal stands.
    asking.says_planned()
    again = tmp_path / "v2-again.json"
    undone = {"the_new_wording_is_kept": False, "revisions": {"D": 1, "D again": 2}}
    again.write_text(json.dumps(undone), encoding="utf-8")
    code, [line] = asking(model, router.OLDER, version=2)
    assert code == 1 and "revision 2 of D's instructions isn't kept" in line
    again.unlink()
    asking.says_planned(ready=False)
    assert asking(model, ("E",), version=2) == (
        1,
        [
            f"Nothing was asked. Revision 3 of E's instructions misses a bar in {asking.planned}, "
            "so they get their one change before it is asked the rest."
        ],
    )
    assert model.sent == []
    # D has no wording left to settle, so it may be asked alone.
    assert asking(StandIn(), ("D",), version=2)[0] == 0
    logged(tmp_path, monkeypatch, told_otherwise)
    assert asking(model, ("E",), version=2) == (1, [waits.format(4)])
    assert model.sent == []
    # The second wording is the last, whatever it scored.
    asking.says_planned(ready=False, number=4)
    assert asking(model, router.OLDER, version=2)[0] == 0
    assert names_in(asking.folder) == ["v2-tuning-D-r2.jsonl", "v2-tuning-E-r4.jsonl"]


def told_otherwise(words):
    """Version 2's file with one of E's sentences changed, and nobody else's."""
    changed = words.replace("You are given what the steps of a plan brought back", "Here is it all")
    assert changed != words
    return changed


@pytest.mark.db
def test_es_wording_is_changed_once_and_only_after_a_bar_is_missed(
    asking, planning, monkeypatch, tmp_path
):
    asking.says_planned(ready=True)
    assert planning.asks(Plans())[0] == 1  # since the record's replies aren't there
    as_logged = contenders.VERSIONS[2]
    logged(
        tmp_path,
        monkeypatch,
        lambda words: words.replace("You are given what the steps of a plan", "Here is what it"),
    )
    model = Plans()
    assert planning.asks(model) == (
        1,
        [
            f"Nothing was asked. By {asking.planned}, E is ready as revision 3 words it, so that "
            f"wording stands. Put it back in {contenders.VERSIONS[2]}, and log that."
        ],
    )
    # Without a record of the first wording's scores, nobody can say that it missed a bar.
    unscored = (
        "Nothing was asked. What E is told is changed only after a bar is missed, and "
        f"{asking.planned} holds no scores of revision 3. Put that wording back in "
        f"{contenders.VERSIONS[2]}, and take revision 4 out of its log."
    )
    asking.planned.unlink()
    assert planning.asks(model) == (1, [unscored])
    asking.says_planned(ready=False, number=2)
    assert planning.asks(model) == (1, [unscored])
    assert model.sent == []
    # A change that came too early, taken out as it says, leaves the one change still to come.
    monkeypatch.setitem(contenders.VERSIONS, 2, as_logged)
    asking.says_planned(ready=False)
    (tmp_path / "second").mkdir()
    logged(tmp_path / "second", monkeypatch, told_otherwise)
    assert planning.asks(Plans())[0] == 0
    assert "v2-router-E-r4.jsonl" in names_in(asking.folder)
    # A second miss changes nothing more.
    planning.mark_all()
    monkeypatch.setattr(router, "LEAST_F1", 1.01)
    assert (
        "They don't both hold, but E's wording has had its one change, so it stays."
        in planning.scores()[1]
    )
    (tmp_path / "third").mkdir()
    logged(
        tmp_path / "third",
        monkeypatch,
        lambda words: words.replace("Here is it all", "This is all of it"),
    )
    assert planning.asks(model) == (
        1,
        [
            "Nothing was asked. What E is told may be changed once, and revision 5 is a second "
            "change."
        ],
    )
    assert model.sent == []


@pytest.mark.db
def test_after_a_missed_bar_e_is_asked_again_and_its_first_answers_stay(
    asking, planning, monkeypatch, tmp_path
):
    assert planning.asks(Plans())[0] == 0
    planning.mark_all()
    monkeypatch.setattr(router, "LEAST_F1", 1.01)
    code, lines = planning.scores(write=True)
    assert code == 0 and "They don't both hold, so E's wording gets its one change." in lines
    [first] = asking.folder.glob("v2-router-*.jsonl")
    kept = first.read_bytes()
    logged(tmp_path, monkeypatch, told_otherwise)
    code, lines = planning.asks(model := Plans())
    assert code == 0 and len(model.sent) == 36
    assert lines[-1] == "All 3 questions are answered three times by E, and every reply is kept."
    assert first.read_bytes() == kept
    assert {path.name for path in asking.folder.glob("v2-router-*.jsonl")} == {
        first.name,
        "v2-router-E-r4.jsonl",
    }
    # Once the new wording is scored and ready, a run finds everything kept and refuses nothing.
    planning.mark_all()
    monkeypatch.setattr(router, "LEAST_F1", 0.0)
    monkeypatch.setattr(router, "LEAST_RULINGS", 0)
    code, lines = planning.scores(write=True)
    assert code == 0 and "Both hold, so E is ready as it stands." in lines
    assert planning.asks(model := Plans())[0] == 0 and model.sent == []


@pytest.mark.db
def test_replies_that_es_scores_stand_on_are_not_paid_for_again(asking, planning):
    assert planning.asks(Plans())[0] == 0
    asking.says_planned()
    [path] = asking.folder.glob("v2-router-*.jsonl")
    kept = path.read_text(encoding="utf-8").splitlines(keepends=True)
    path.write_text("".join(kept[:-1]), encoding="utf-8")
    code, lines = planning.asks(model := Plans())
    assert (code, model.sent) == (1, [])
    assert str(path) in lines[-1] and str(asking.planned) in lines[-1]
    # The same goes for the older questions, once they are scored.
    path.write_text("".join(kept), encoding="utf-8")
    assert asking(Plans(), router.OLDER, version=2)[0] == 0
    older = asking.planned.with_name("v2-older.json")
    older.write_text(json.dumps({"revisions": {"D": 2, "E": 3}}), encoding="utf-8")
    assert asking(model, router.OLDER, version=2)[0] == 0 and model.sent == []
    [path] = asking.folder.glob("v2-tuning-E-*.jsonl")
    path.write_text("", encoding="utf-8")
    code, lines = asking(model, router.OLDER, version=2)
    assert (code, model.sent) == (1, [])
    assert str(path) in lines[-1] and str(older) in lines[-1]


def logged(folder, monkeypatch, change):
    """Version 2's file with its words changed, and one more revision that logs them."""
    now = contenders.VERSIONS[2].read_text(encoding="utf-8")
    words, _, log = now.partition("\n[[revision]]\nnumber = 1\n")
    changed = change(now).partition("\n[[revision]]\nnumber = 1\n")[0]
    again = folder / "logged" / "prompts-v2.toml"
    again.parent.mkdir()
    again.write_text(f"{changed}\n[[revision]]\nnumber = 1\n{log}", encoding="utf-8")
    second = contenders.read_prompts(again)
    prints = {name: contenders.fingerprint(name, second) for name in second.letters}
    with again.open("a", encoding="utf-8") as file:
        file.write(f"\n[[revision]]\nnumber = {second.revisions[-1]['number'] + 1}\n")
        file.write('date = "2027-01-01"\nwhy = "Again."\n')
        file.write("[revision.fingerprints]\n")
        file.writelines(f'{name} = "{value}"\n' for name, value in prints.items())
    monkeypatch.setitem(contenders.VERSIONS, 2, again)
    assert words != changed


@pytest.mark.db
def test_the_open_questions_are_asked_under_no_third_wording(
    retried, asking, monkeypatch, tmp_path
):
    logged(
        tmp_path,
        monkeypatch,
        lambda words: words.replace("even when you think you know the answer", "always"),
    )
    asking.says_checked()
    model = StandIn()
    assert retried.asks(model) == (
        1,
        [
            "Nothing was asked. The open questions are asked under two wordings of D's at most, "
            "and revision 4 is a third."
        ],
    )
    assert model.sent == []
    assert asking(model, which="tuning", version=2, yes=False)[0] == 0  # the others may be asked
    # The retry stays the one that was asked second.
    code, lines = retried.marks_with_again(True)
    assert code == 0 and lines[0].startswith("3 sheets are in ")


@pytest.mark.db
@pytest.mark.parametrize(
    ("letter", "revision", "record"), [("A", 1, "results"), ("D", 2, "results_again")]
)
def test_answers_that_a_record_stands_on_are_not_paid_for_twice(
    retried, asking, letter, revision, record
):
    record = getattr(retried, record)
    if record == retried.results_again:
        again = {"the_new_wording_is_kept": True, "revisions": {"D": 1, "D again": 2}}
        record.write_text(json.dumps(again), encoding="utf-8")
    path = asking.folder / f"v2-baseline-{letter}-r{revision}.jsonl"
    path.rename(path.with_suffix(".aside"))
    model = StandIn()
    for yes in (False, True):
        assert retried.asks(model, yes=yes) == (
            1,
            [
                f"Nothing was asked. The scores in {record} stand on {path}, which doesn't hold "
                "all of its answers any more. Bring it back from Git, so that none is paid for "
                "twice."
            ],
        )
    assert model.sent == []
    others = tuple(name for name in "ABCD" if name != letter)
    assert retried.asks(model, letters=others)[0] == 0 and model.sent == []


@pytest.mark.db
def test_the_retrys_marks_must_fit_what_it_named(retried):
    assert retried.marks_with_again(True)[0] == 0
    for name in ("meaning-01", "mixed-01"):
        retried.mark(name, "yy", again=True)
    retried.mark("queries", "yyyy", again=True)
    assert retried.marks_with_again(write=True)[0] == 0
    marks = json.loads(retried.marks_again.read_text(encoding="utf-8"))
    marks["questions"][0]["cards"].reverse()
    retried.marks_again.write_text(json.dumps(marks), encoding="utf-8")
    why = "meaning-01: the cards with marks are not the ones the answers name"
    last = f"The marks in {retried.marks_again} don't fit the answers or the graph."
    assert retried.marks_with_again() == (1, [f"- {why}", last])
    nothing = "Nothing was scored. {} doesn't fit the answers: {}."
    assert retried.scores_again() == (1, [nothing.format(retried.marks_again, why)])
    # The first run's marks are looked at too, and first.
    marks = json.loads(retried.marks.read_text(encoding="utf-8"))
    marks["questions"][0]["cards"].clear()
    retried.marks.write_text(json.dumps(marks), encoding="utf-8")
    assert retried.scores_again() == (1, [nothing.format(retried.marks, why)])


@pytest.mark.db
def test_without_a_second_wording_or_its_answers_there_is_no_retry(marked, asking, first_told):
    for step in (marked.scores_again, marked.marks_with_again):
        assert step() == (
            1,
            ["D's instructions have one revision, so there is no retry to look at."],
        )
    first_told()
    for step in (marked.scores_again, marked.marks_with_again):
        assert step() == (
            1,
            [
                "D again has 9 of the 9 questions still to answer, so there is nothing to score "
                "yet. Ask them with: topdeck contest ask --version 2 --baseline --yes"
            ],
        )
    # Nothing is asked under the first wording any more, so its answers have to come back.
    path = asking.folder / "v2-baseline-D-r1.jsonl"
    path.rename(path.with_suffix(".aside"))
    for step in (marked.scores, marked.marks_with, marked.scores_again):
        assert step() == (
            1,
            [
                f"{path} doesn't hold every answer of revision 1, and nothing is asked under that "
                "one any more. Bring it back from Git."
            ],
        )
