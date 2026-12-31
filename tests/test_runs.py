"""The runs: a reply is paid for once, kept the moment it comes, and never past the cap."""

import itertools
import json
import resource
import signal
import threading
import time

import pytest

from topdeck import claude, runs

A_REQUEST = {"max_tokens": 1000, "x": "é"}
MOST = 0.0005031  # what it can cost: 31 bytes in and 1,000 tokens out


def said(text="{}", tokens_in=1_000, tokens_out=100):
    return claude.Reply(text, "end_turn", tokens_in, tokens_out)  # $0.00015 as it stands


class Scripted:
    """A model that gives back, or raises, what it is handed, one a call."""

    def __init__(self, *outcomes):
        self.outcomes, self.sent = list(outcomes), []

    def send(self, request):
        self.sent.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


@pytest.fixture
def path(tmp_path):
    return tmp_path / "runs" / "one.jsonl"


def asker(path, model, purse=None, waited=None, question="q1", repeat=1, clock=None):
    waited = [] if waited is None else waited
    ticks = iter(range(100, 10_000, 3))  # three seconds go by between two looks at the clock
    return runs.Asker(
        model,
        runs.RunFile(path, "s1"),
        purse or runs.Purse(0.0, 1.0),
        question,
        repeat,
        waited.append,
        clock or (lambda: next(ticks)),
    )


# A request's mark.


def test_the_same_request_has_the_same_mark_and_another_has_another():
    assert runs.mark({"a": 1, "b": "é"}) == runs.mark({"b": "é", "a": 1})
    assert runs.mark({"a": 1}) != runs.mark({"a": 2})
    assert len(runs.mark({})) == 16


# The purse.


def test_a_call_that_fits_the_cap_exactly_is_made_and_one_cent_more_is_not():
    purse = runs.Purse(3.0, 5.0)
    purse.set_aside(1.5)
    with pytest.raises(runs.CapReached):
        purse.set_aside(0.51)
    purse.set_aside(0.5)
    purse.settle(1.5, 0.25)
    assert purse.spent == 3.25
    with pytest.raises(runs.CapReached):  # 3.25 spent and 0.5 still aside leave 1.25
        purse.set_aside(1.26)
    purse.set_aside(1.25)


def test_once_ctrl_c_is_noted_nothing_more_is_let_out():
    purse = runs.Purse(0.0, 1.0)
    purse.pressed = True
    with pytest.raises(runs.Stopped):
        purse.set_aside(0.01)


def test_a_question_that_hears_of_the_press_first_ends_the_run_as_the_press_would():
    purse = runs.Purse(0.0, 1.0)

    def hears():
        time.sleep(0.05)  # the run is waiting for this one by now
        purse.pressed = True
        raise runs.Stopped

    with pytest.raises(KeyboardInterrupt):
        runs.ask_all([("q1", hears)], purse, workers=1)


def test_a_closed_purse_lets_nothing_out():
    purse = runs.Purse(0.0)
    purse.closed.set()
    with pytest.raises(runs.Stopped):
        purse.set_aside(0.01)
    # And a run begun with one says that it stopped, and not that all went well.
    with pytest.raises(runs.Stopped):
        runs.ask_all([("q1", lambda: purse.set_aside(0.01))], purse, workers=1)


def test_the_cap_is_five_dollars():
    assert runs.CAP == 10.00 and runs.Purse(0.0).cap == 10.00


# One call.


def test_a_reply_is_written_down_whole_and_never_paid_for_twice(path):
    model, purse = Scripted(said('{"a": 1}')), runs.Purse(1.0, 5.0)
    first = asker(path, model, purse)
    assert first(A_REQUEST) == said('{"a": 1}') == first(A_REQUEST)
    assert purse.spent == pytest.approx(1.00015)
    assert [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] == [
        {
            "line": "call",
            "question": "q1",
            "repeat": 1,
            "request": runs.mark(A_REQUEST),
            "text": '{"a": 1}',
            "stop_reason": "end_turn",
            "tokens_in": 1000,
            "tokens_out": 100,
            "cost": pytest.approx(0.00015),
            "seconds": 3,
            "settings": "s1",
        }
    ]
    # Another day, from the file alone.
    assert asker(path, Scripted())(A_REQUEST) == said('{"a": 1}')


def test_another_request_question_or_repeat_is_asked_for_itself(path):
    model = Scripted(said("1"), said("2"), said("3"), said("4"))
    assert asker(path, model)(A_REQUEST).text == "1"
    assert asker(path, model)(A_REQUEST | {"x": "e"}).text == "2"
    assert asker(path, model, question="q2")(A_REQUEST).text == "3"
    assert asker(path, model, repeat=2)(A_REQUEST).text == "4"
    # And each is found again as itself.
    kept = runs.RunFile(path, "s1").kept
    assert kept("q1", 1, A_REQUEST).text == "1"
    assert kept("q1", 1, A_REQUEST | {"x": "e"}).text == "2"
    assert kept("q2", 1, A_REQUEST).text == "3"
    assert kept("q1", 2, A_REQUEST).text == "4"
    assert kept("q2", 2, A_REQUEST) is None


def test_a_line_the_disk_has_no_room_for_leaves_no_half_of_itself(path):
    """The limit on a file's size makes the system itself write a part and then refuse, as a
    full disk does."""
    file = runs.RunFile(path, "s1")
    file.add({"line": "call", "question": "q1", "repeat": 1, "request": "r"})
    whole = path.read_bytes()
    before = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (len(whole) + 10, before[1]))
    try:
        with pytest.raises(OSError):
            file.add({"line": "call", "question": "q2", "repeat": 1, "request": "r"})
        assert path.read_bytes() == whole and len(file.lines) == 1
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, before)
    file.add({"line": "call", "question": "q3", "repeat": 1, "request": "r"})
    assert [line["question"] for line in runs.read_lines(path)] == ["q1", "q3"]


def test_a_request_turned_away_waits_longer_each_time_and_costs_nothing(path):
    refused = [claude.Refused("busy"), claude.Refused("busy", 7.0), claude.Refused("busy", 900.0)]
    waited, purse = [], runs.Purse(0.0, 1.0)
    model = Scripted(*refused, claude.Refused("busy"), said())
    assert asker(path, model, purse, waited)(A_REQUEST) == said()
    assert waited == [2.0, 7.0, 60.0, 16.0]
    assert purse.spent == pytest.approx(0.00015)


def test_after_six_refusals_the_question_is_left_and_nothing_was_spent(path):
    waited, purse = [], runs.Purse(0.0, 1.0)
    model = Scripted(*[claude.Refused("the API answered 429")] * 6)
    with pytest.raises(runs.GaveUp, match="^the API answered 429$"):
        asker(path, model, purse, waited)(A_REQUEST)
    assert waited == [2.0, 4.0, 8.0, 16.0, 32.0]
    assert purse.spent == 0.0 and not path.exists()


def test_a_lost_call_counts_as_the_most_it_could_have_cost(path):
    waited, purse = [], runs.Purse(0.0, 1.0)
    model = Scripted(claude.Lost("no answer came back"), said())
    assert asker(path, model, purse, waited)(A_REQUEST) == said()
    assert waited == [2.0]
    lost, call = runs.read_lines(path)
    assert lost == {
        "line": "lost",
        "question": "q1",
        "repeat": 1,
        "request": runs.mark(A_REQUEST),
        "why": "no answer came back",
        "cost": pytest.approx(MOST),
        "settings": "s1",
    }
    assert call["line"] == "call"
    assert purse.spent == pytest.approx(MOST + 0.00015) == runs.spent_in([lost, call])


def test_after_two_losses_the_question_is_left_for_another_run(path):
    purse = runs.Purse(0.0, 1.0)
    with pytest.raises(runs.GaveUp, match="^gone$"):
        asker(path, Scripted(claude.Lost("gone"), claude.Lost("gone")), purse)(A_REQUEST)
    assert purse.spent == pytest.approx(2 * MOST) == runs.spent_so_far(path.parent)


def test_a_call_that_can_never_work_costs_nothing_and_passes_on_its_reason(path):
    purse = runs.Purse(0.0, 1.0)
    with pytest.raises(claude.CannotAsk, match="no key"):
        asker(path, Scripted(claude.CannotAsk("no key")), purse)(A_REQUEST)
    assert purse.spent == 0.0
    purse.set_aside(1.0)  # all of it is there again


def test_an_answer_the_content_filter_stops_is_kept_and_never_asked_for_again(path):
    waited, purse = [], runs.Purse(0.0, 1.0)
    model = Scripted(claude.Blocked("the API answered 400: blocked"))
    one = asker(path, model, purse, waited)
    assert one(A_REQUEST) == claude.Reply("", "blocked", 0, 0) == one(A_REQUEST)
    assert model.sent == [A_REQUEST] and waited == []
    # What it cost isn't known, so it counts as the most it could have.
    assert purse.spent == pytest.approx(MOST) == runs.spent_so_far(path.parent)
    purse.set_aside(1.0 - MOST)  # and the rest is there again
    assert runs.read_lines(path) == [
        {
            "line": "call",
            "question": "q1",
            "repeat": 1,
            "request": runs.mark(A_REQUEST),
            "text": "",
            "stop_reason": "blocked",
            "tokens_in": 0,
            "tokens_out": 0,
            "cost": pytest.approx(MOST),
            "seconds": 3,
            "settings": "s1",
        }
    ]
    # Another day, from the file alone.
    assert asker(path, Scripted())(A_REQUEST) == claude.Reply("", "blocked", 0, 0)


@pytest.mark.parametrize("error", [AttributeError("usage"), KeyboardInterrupt()])
def test_a_call_that_ended_in_a_way_nobody_foresaw_counts_as_the_most_it_could_have_cost(
    path, error
):
    purse = runs.Purse(0.0, 1.0)
    with pytest.raises(type(error)):
        asker(path, Scripted(error), purse)(A_REQUEST)
    assert purse.spent == pytest.approx(MOST) == runs.spent_so_far(path.parent)
    assert runs.read_lines(path)[0]["why"] == f"stopped by {type(error).__name__}"


def test_a_call_the_cap_has_no_room_for_is_never_sent(path):
    model, purse = Scripted(said()), runs.Purse(0.0, MOST - 0.0000001)
    with pytest.raises(runs.CapReached):
        asker(path, model, purse)(A_REQUEST)
    assert model.sent == []


def test_a_run_that_is_stopping_ends_its_waits(path):
    purse = runs.Purse(0.0, 1.0)

    class Stopping(Scripted):
        def send(self, request):
            purse.closed.set()  # Ctrl+C, while the request is out
            return super().send(request)

    model = Stopping(claude.Refused("busy", 60.0), said())
    file = runs.RunFile(path, "s1")
    with pytest.raises(runs.Stopped):  # at once, and not after a minute
        runs.Asker(model, file, purse, "q1", 1)(A_REQUEST)
    assert len(model.sent) == 1


# The file.


def test_a_reply_may_hold_every_character_python_calls_a_line_break(path):
    odd = "one\u2028two\u2029three\x85four\x0bfive\x1csix\nseven\r\neight"
    assert asker(path, Scripted(said(odd)))(A_REQUEST).text == odd
    assert asker(path, Scripted())(A_REQUEST).text == odd


def test_a_line_cut_short_is_named_and_what_to_do_about_it(path):
    asker(path, Scripted(said()))(A_REQUEST)
    whole = path.read_text(encoding="utf-8")
    message = (
        f"Line 2 of {path} was cut short, as when a computer stops in the middle of writing it. "
        "Delete that line and run this again: its call is made once more."
    )
    # A line without its end is cut short too, or the next one would be written onto it.
    for cut in (whole[:40], whole.removesuffix("\n")):
        path.write_text(whole + cut, encoding="utf-8")
        with pytest.raises(runs.CantRun) as raised:
            runs.RunFile(path, "s1")
        assert str(raised.value) == message
    path.write_text(whole, encoding="utf-8")
    assert len(runs.RunFile(path, "s1").lines) == 1


@pytest.mark.parametrize("line", ["[]", "{}", '{"line": "note"}', "3"])
def test_a_line_of_another_kind_is_refused(path, line):
    path.parent.mkdir()
    path.write_text(line + "\n")
    with pytest.raises(runs.CantRun) as raised:
        runs.read_lines(path)
    assert str(raised.value) == f"{path} has a line 1 that is no call, no loss and no answer."


def test_an_empty_file_holds_nothing(path):
    path.parent.mkdir()
    path.write_text("")
    assert runs.read_lines(path) == []


def test_replies_made_under_other_settings_are_never_mixed_in(path):
    asker(path, Scripted(said()))(A_REQUEST)
    with pytest.raises(runs.CantRun) as raised:
        runs.RunFile(path, "s2")
    assert str(raised.value) == (
        f"{path} holds replies made under other prompts or settings. "
        "A changed prompt is a new revision, and a new revision has its own file."
    )


def test_an_answer_is_known_the_moment_it_is_added_and_on_another_day(path):
    file = runs.RunFile(path, "s1")
    answer = {"line": "answer", "question": "q1", "repeat": 1, "form": None}
    file.add(answer)
    kept = {**answer, "settings": "s1"}
    assert file.answers == {("q1", 1): kept} == runs.RunFile(path, "s1").answers


def test_everything_any_file_of_the_folder_spent_counts(tmp_path):
    assert runs.spent_so_far(tmp_path) == 0
    asker(tmp_path / "a.jsonl", Scripted(said()))(A_REQUEST)
    asker(tmp_path / "b.jsonl", Scripted(claude.Lost("gone"), said()))(A_REQUEST)
    assert runs.spent_so_far(tmp_path) == pytest.approx(2 * 0.00015 + MOST)


def test_a_folder_is_held_by_one_run_at_a_time(tmp_path):
    folder = tmp_path / "runs"
    with runs.only_run(folder):
        with pytest.raises(runs.CantRun) as raised:
            with runs.only_run(folder):
                pass
        assert str(raised.value) == ("Another run is going on in this folder. Wait for it to end.")
    with runs.only_run(folder):
        pass
    assert list(folder.iterdir()) == []


# Many calls.


def test_four_at_a_time_never_pass_the_cap_even_when_every_call_costs_its_most(path):
    cap = 10.5 * MOST
    purse, file = runs.Purse(0.0, cap), runs.RunFile(path, "s1")
    model_lock, sent = threading.Lock(), []

    class Dear:
        def send(self, request):
            with model_lock:
                sent.append(request)
            return claude.Reply("{}", "end_turn", 31, 1000)

    jobs = [
        (f"q{n}", lambda n=n: runs.Asker(Dear(), file, purse, f"q{n}", 1)(A_REQUEST))
        for n in range(40)
    ]
    with pytest.raises(runs.CapReached):
        runs.ask_all(jobs, purse, workers=4)
    assert 7 <= len(sent) <= 10  # the last few may each have been waiting on the others' room
    assert purse.spent == pytest.approx(len(sent) * MOST) == runs.spent_so_far(path.parent)
    assert purse.spent <= cap


def test_one_question_left_does_not_stop_the_others():
    told = []

    def left():
        raise runs.GaveUp("the API answered 529")

    failed = runs.ask_all(
        [("A on q1", left), ("A on q2", lambda: None)],
        runs.Purse(0.0),
        workers=1,
        told=lambda done, all_: told.append((done, all_)),
    )
    assert failed == {"A on q1": "the API answered 529"}
    assert len(told) == 2 and told[-1] == (1, 2)  # one answered, of two


@pytest.mark.parametrize(
    "error", [claude.CannotAsk("no key"), KeyboardInterrupt(), OSError("full")]
)
def test_what_stops_the_run_closes_the_purse_and_keeps_what_was_under_way(path, error):
    purse, file = runs.Purse(0.0, 1.0), runs.RunFile(path, "s1")
    sent, closed = threading.Event(), purse.closed
    stopping = []

    class Slow:
        def send(self, request):
            sent.set()
            assert closed.wait(10)  # its answer comes only once the run is stopping
            return said()

    def stops():
        assert sent.wait(10)
        raise error

    def asks():
        runs.Asker(Slow(), file, purse, "q1", 1)(A_REQUEST)

    def waits():
        closed.wait(10)
        time.sleep(0.01)
        ran.append(1)

    ran = []
    jobs = [("asks", asks), ("stops", stops), *[(f"n{n}", waits) for n in range(200)]]
    with pytest.raises(type(error)):
        runs.ask_all(jobs, purse, workers=2, stopping=lambda: stopping.append(closed.is_set()))
    assert stopping == [True]
    assert len(ran) < 100  # one or two had begun, and the rest were taken off the list
    assert [line["line"] for line in runs.read_lines(path)] == ["call"]
    assert purse.spent == pytest.approx(0.00015)


def test_a_line_is_on_the_disk_before_anything_else_happens(path, monkeypatch):
    synced = []
    sync = runs.os.fsync
    monkeypatch.setattr(
        runs.os, "fsync", lambda held: synced.append(path.read_bytes()) or sync(held)
    )
    file = runs.RunFile(path, "s1")
    file.add({"line": "call", "question": "q1", "repeat": 1, "request": "r"})
    assert synced == [path.read_bytes()] and synced[0].endswith(b"\n")


def test_a_line_cut_in_the_middle_of_a_letter_is_a_line_cut_short(path):
    file = runs.RunFile(path, "s1")
    file.add({"line": "call", "question": "q1", "repeat": 1, "request": "r"})
    path.write_bytes(path.read_bytes() + '{"line": "call", "text": "Jötun'.encode()[:-4])
    assert path.read_bytes()[-1] == 0xC3  # the first half of the ö
    with pytest.raises(runs.CantRun, match=r"^Line 2 of .* was cut short"):
        runs.read_lines(path)


def no_reply():
    raise runs.GaveUp("the API answered 529")


def test_a_run_whose_questions_get_no_reply_one_after_another_stops():
    purse, ran = runs.Purse(0.0, 1.0), []
    fine = ("fine", lambda: ran.append("fine"))
    lost = ("lost", no_reply)
    # Four in a row are borne, and one reply starts the count again.
    jobs = [*[lost] * 4, fine, *[lost] * 4, fine]
    assert set(runs.ask_all(jobs, purse, workers=1)) == {"lost"} and len(ran) == 2
    with pytest.raises(runs.CantRun) as raised:
        runs.ask_all([fine, *[lost] * 50], purse, workers=1)
    assert str(raised.value) == (
        "5 questions in a row got no reply; for the last, the API answered 529. Every reply that "
        "came back is kept, and the same command goes on from here when the API can be reached."
    )
    assert purse.closed.is_set()


def test_a_run_whose_answers_are_blocked_one_after_another_stops():
    def job(stopped):
        return "one", lambda: stopped

    purse, told = runs.Purse(0.0, 1.0), []
    blocked, whole = job("blocked"), job("end_turn")
    # Seven in a row are borne, and an answer that stopped otherwise starts the count again. One
    # that got no reply at all says nothing of the filter, so it leaves the count as it is.
    for other in (whole, job("refusal")):
        assert runs.ask_all([*[blocked] * 7, other, *[blocked] * 7], purse, workers=1) == {}
    jobs = [whole, *[blocked] * 7, ("lost", no_reply), *[blocked] * 50]
    with pytest.raises(runs.CantRun) as raised:
        runs.ask_all(jobs, purse, workers=1, told=lambda done, _: told.append(done))
    assert str(raised.value) == (
        "The API's content filter stopped 8 answers in a row, which is no longer about any one of "
        "them. They count as wrong, and are kept, as is every reply that was under way. Wait a "
        "while before you go on with the same command: it asks only what is left."
    )
    assert told == [1, 2, 3, 4, 5, 6, 7, 8, 8]
    assert purse.closed.is_set()  # and a closed purse lets nothing more out


def test_a_second_ctrl_c_does_not_lose_the_replies_being_waited_for(path):
    purse, file = runs.Purse(0.0, 1.0), runs.RunFile(path, "s1")
    main, sent = threading.main_thread().ident, threading.Event()
    # A job started in the background by a script is deaf to it, so the hearing is set here.
    heard = signal.signal(signal.SIGINT, signal.default_int_handler)
    before = signal.getsignal(signal.SIGINT)

    class Slow:
        def send(self, request):
            sent.set()
            assert purse.closed.wait(10)
            for _ in range(3):
                signal.pthread_kill(main, signal.SIGINT)
                time.sleep(0.02)
            return said()

    def presses():
        assert sent.wait(10)
        signal.pthread_kill(main, signal.SIGINT)
        assert purse.closed.wait(10)

    jobs = [
        ("asks", lambda: runs.Asker(Slow(), file, purse, "q1", 1)(A_REQUEST)),
        ("presses", presses),
    ]
    try:
        with pytest.raises(KeyboardInterrupt):
            runs.ask_all(jobs, purse, workers=2)
        assert [line["line"] for line in runs.read_lines(path)] == ["call"]
        assert signal.getsignal(signal.SIGINT) is before
    finally:
        signal.signal(signal.SIGINT, heard)


def test_a_reply_that_cannot_be_written_stops_the_next_question_at_once(path, monkeypatch):
    """The run is looking elsewhere when the disk fills up, and one more question waits its turn."""
    purse, file = runs.Purse(0.0, 1.0), runs.RunFile(path, "s1")
    model, tried = Scripted(said(), said(), said()), threading.Event()
    write = runs.append

    def full(at, data):
        if len(model.sent) == 2:
            raise OSError(28, "No space left on device")
        write(at, data)

    monkeypatch.setattr(runs, "append", full)

    def asks(number):
        def ask():
            try:
                runs.Asker(model, file, purse, f"q{number}", 1)(A_REQUEST)
            finally:
                if number == 3:
                    tried.set()

        return ask

    with pytest.raises(OSError, match="No space left"):
        jobs = [(f"q{number}", asks(number)) for number in (1, 2, 3)]
        runs.ask_all(jobs, purse, workers=1, told=lambda *_: tried.wait(10))
    assert tried.is_set() and len(model.sent) == 2
    assert [line["question"] for line in runs.read_lines(path)] == ["q1"]


def test_what_ended_a_run_is_told_though_another_question_heard_of_it_first(path):
    purse, file = runs.Purse(0.0, 1.0), runs.RunFile(path, "s1")
    heard = threading.Event()

    def fails():
        purse.closed.set()
        assert heard.wait(10)
        time.sleep(0.05)
        raise OSError("the disk is full")

    def hears():
        assert purse.closed.wait(10)
        try:
            runs.Asker(Scripted(), file, purse, "q2", 1)(A_REQUEST)
        finally:
            heard.set()

    with pytest.raises(OSError, match="the disk is full"):
        runs.ask_all([("fails", fails), ("hears", hears)], purse, workers=2)


def test_ctrl_c_pressed_many_times_at_once_is_only_noted_and_asks_no_more(path):
    """Two presses can land closer together than any code can get ready for the second."""
    purse, file = runs.Purse(0.0, 1.0), runs.RunFile(path, "s1")
    main, turn, sent = threading.main_thread().ident, itertools.count(1), []

    class Pressing:
        def send(self, request):
            number = next(turn)
            sent.append(number)
            if number == 5:
                for _ in range(200):
                    signal.pthread_kill(main, signal.SIGINT)
            give_up = time.monotonic() + 10
            while number >= 5 and not purse.pressed and time.monotonic() < give_up:
                time.sleep(0.001)  # the press is noted by the main thread, at its next turn
            return said()

    def asks(number):
        return lambda: runs.Asker(Pressing(), file, purse, f"q{number}", 1)(A_REQUEST)

    heard = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        with pytest.raises(KeyboardInterrupt):
            runs.ask_all([(f"q{n}", asks(n)) for n in range(60)], purse, workers=4)
        assert signal.getsignal(signal.SIGINT) is signal.default_int_handler
    finally:
        signal.signal(signal.SIGINT, heard)
    assert purse.closed.is_set()
    # The three others may have been on their way out when it was pressed.
    assert 5 <= len(sent) <= 8 and len(runs.read_lines(path)) == len(sent)


def test_ctrl_c_is_heard_while_the_only_question_is_still_out():
    """No other question ends, so the run has to look up from its wait by itself."""
    purse, main = runs.Purse(0.0, 1.0), threading.main_thread().ident

    def presses():
        time.sleep(0.2)  # by now the main thread is waiting for this question to end
        signal.pthread_kill(main, signal.SIGINT)
        assert purse.closed.wait(5), "Ctrl+C was never heard"

    heard = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        with pytest.raises(KeyboardInterrupt):
            runs.ask_all([("only", presses)], purse, workers=1)
    finally:
        signal.signal(signal.SIGINT, heard)


def test_ctrl_c_is_heard_whenever_other_signals_have_landed(monkeypatch):
    """So many that some land just as a look at Ctrl+C ends: the looks must go on after them."""
    monkeypatch.setattr(runs, "LOOK", 0.001)
    purse, main = runs.Purse(0.0, 1.0), threading.main_thread().ident

    def presses():
        for _ in range(3000):
            signal.pthread_kill(main, signal.SIGUSR1)
            time.sleep(0.00002)
        signal.pthread_kill(main, signal.SIGINT)
        assert purse.closed.wait(30), "Ctrl+C was never heard"

    heard = signal.signal(signal.SIGINT, signal.default_int_handler)
    other = signal.signal(signal.SIGUSR1, lambda *_: None)
    try:
        with pytest.raises(KeyboardInterrupt):
            runs.ask_all([("only", presses)], purse, workers=1)
    finally:
        signal.signal(signal.SIGINT, heard)
        signal.signal(signal.SIGUSR1, other)


def test_a_run_that_was_told_to_be_deaf_to_ctrl_c_stays_so():
    heard = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        press = threading.main_thread().ident, signal.SIGINT
        jobs = [("presses", lambda: signal.pthread_kill(*press)), ("fine", lambda: None)]
        purse = runs.Purse(0.0, 1.0)
        assert runs.ask_all(jobs, purse, workers=1) == {} and not purse.pressed
    except KeyboardInterrupt:
        pytest.fail("Ctrl+C was heard")
    finally:
        signal.signal(signal.SIGINT, heard)


def test_ctrl_c_while_the_questions_are_being_queued_asks_no_more_of_them(path):
    """The first question is out when Ctrl+C lands, and nine more wait behind it."""
    purse, file = runs.Purse(0.0, 1.0), runs.RunFile(path, "s1")

    class Slow:
        def send(self, request):
            assert purse.closed.wait(10)
            return said()

    class CutShort(list):
        def __iter__(self):
            yield from super().__iter__()
            raise KeyboardInterrupt

    def asks(number):
        return lambda: runs.Asker(Slow(), file, purse, f"q{number}", 1)(A_REQUEST)

    with pytest.raises(KeyboardInterrupt):
        runs.ask_all(CutShort((f"q{n}", asks(n)) for n in range(10)), purse, workers=1)
    assert [(line["question"], line["line"]) for line in runs.read_lines(path)] == [("q0", "call")]
