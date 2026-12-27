"""The runs: every question asked once, every reply kept, and a cap no call can pass.

Each contender's replies to a set of questions go to one file in results/runs/, a line of JSON at
a time, written the moment they arrive. A run that stops, for any reason, starts again where it
stopped: a call whose reply is in the file is never made twice, so nothing is paid for twice.

There are three kinds of line. A `call` is one request and its reply, with its tokens and its
cost. A `lost` is a request that went out and never came back; it may have been charged, so it is
counted at the most it could have cost. An `answer` is what the contender made of its calls: the
filled form, the cards its names lead to, and what it was handed. The scoring reads only the
answers, so anyone can score them again with no key, no database and no money.

An answer the API's content filter stops is a reply too, with nothing in it, and isn't asked for
again. Its tokens aren't known, so they stand as 0, and it is counted at the most it could have
cost. A long row of them is no longer about any one answer, so it stops the run.

The cap is on everything ever spent by every file in the folder, not on one run. Before a call is
made, the most it can cost is set aside, and if that doesn't fit under the cap, the call isn't
made. So the total can't pass the cap, not even by the last call. One thing escapes the count: a
call already sent when the computer stops, when the run is killed outright, or when the disk is
too full for its reply. That is one call for each question asked at that moment, which is WORKERS
of them at the most.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import signal
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager, suppress
from pathlib import Path
from queue import Empty, Queue

from topdeck import claude

FOLDER = Path("results/runs")
CAP = 5.00  # US dollars, over every run in the folder
WORKERS = 4  # questions asked at the same time
TRIES = 6  # how often a question is sent again when the API turns it away
LOSSES = 2  # how often one call may be lost before the question is left for another run
LONGEST_WAIT = 60.0  # seconds
IN_A_ROW = 5  # this many questions one after another with no reply, and the run stops
LOOK = 0.2  # seconds between two looks at whether Ctrl+C was pressed
BLOCKED = "blocked"  # why a reply stopped, when the API's content filter stopped it
# This many answers stopped so one after another, more than any one question can make, and the run
# stops.
BLOCKED_IN_A_ROW = 8


class CapReached(Exception):
    """The next call could take the total past the cap, so it was not made."""


class Stopped(Exception):
    """The run is stopping, so no further call is made."""


class CantRun(Exception):
    """The runs can't start or go on as things stand. The message says why."""


class GaveUp(Exception):
    """One question got no reply this time. The others go on, and a later run asks it again."""


def mark(request: dict) -> str:
    """A short fingerprint of a request, so a kept reply is only used for the same request."""
    text = json.dumps(request, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def read_lines(path: Path) -> list[dict]:
    """Every line of one run's file, or CantRun when one of them isn't whole."""
    lines = []
    # Split at the line feeds alone: a reply may hold characters Python also calls line breaks.
    # What follows the last one is nothing, unless a line was cut short before its own.
    *texts, rest = path.read_bytes().split(b"\n")
    for number, text in enumerate([*texts, rest] if rest else texts, start=1):
        try:
            line = json.loads(text.decode() if number <= len(texts) else "")
        except ValueError as error:
            raise CantRun(
                f"Line {number} of {path} was cut short, as when a computer stops in the middle of "
                "writing it. Delete that line and run this again: its call is made once more."
            ) from error
        if not isinstance(line, dict) or line.get("line") not in ("call", "lost", "answer"):
            raise CantRun(f"{path} has a line {number} that is no call, no loss and no answer.")
        lines.append(line)
    return lines


def append(path: Path, line: bytes) -> None:
    """Put one line at the end of a file, and on the disk, before anything else happens. With no
    room for all of it, what was written of it is taken back: the next line must start clean."""
    held = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        before = os.fstat(held).st_size
        try:
            while line:
                line = line[os.write(held, line) :]
            os.fsync(held)
        except OSError:
            os.ftruncate(held, before)
            raise
    finally:
        os.close(held)


def spent_in(lines: Iterable[dict]) -> float:
    return sum(line.get("cost", 0.0) for line in lines)


@contextmanager
def only_run(folder: Path = FOLDER) -> Iterator[None]:
    """Hold the folder for one run at a time: two at once would each count only its own calls."""
    folder.mkdir(parents=True, exist_ok=True)
    held = os.open(folder, os.O_RDONLY)
    try:
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise CantRun("Another run is going on in this folder. Wait for it to end.") from error
        yield
    finally:
        os.close(held)


class Purse:
    """What is left to spend. Every call sets aside the most it can cost, then gives back what
    it didn't use."""

    def __init__(self, spent: float, cap: float = CAP) -> None:
        self.cap = cap
        self._spent = spent
        self._aside = 0.0
        self._lock = threading.Lock()
        self.closed = threading.Event()  # set once a run is stopping, and it ends every wait
        self.pressed = False  # whether Ctrl+C was pressed

    @property
    def spent(self) -> float:
        return self._spent

    def set_aside(self, most: float) -> None:
        with self._lock:
            if self.pressed or self.closed.is_set():
                raise Stopped
            if self._spent + self._aside + most > self.cap:
                raise CapReached
            self._aside += most

    def settle(self, most: float, cost: float) -> None:
        """Give back what was set aside, less what the call cost."""
        with self._lock:
            self._aside -= most
            self._spent += cost


class RunFile:
    """One contender's file for one set of questions: what is in it, and a way to add a line."""

    def __init__(self, path: Path, settings: str) -> None:
        self.path = path
        self.settings = settings  # this contender's fingerprint
        self._lock = threading.Lock()
        self.lines = read_lines(path) if path.exists() else []
        for line in self.lines:
            if line.get("settings") != settings:
                raise CantRun(
                    f"{path} holds replies made under other prompts or settings. "
                    "A changed prompt is a new revision, and a new revision has its own file."
                )
        self.answers: dict[tuple[str, int], dict] = {}
        self._calls: dict[tuple[str, int, str], dict] = {}
        for line in self.lines:
            self._note(line)

    def _note(self, line: dict) -> None:
        about = line["question"], line["repeat"]
        if line["line"] == "answer":
            self.answers[about] = line
        elif line["line"] == "call":
            self._calls[*about, line["request"]] = line

    def kept(self, question: str, repeat: int, request: dict) -> claude.Reply | None:
        line = self._calls.get((question, repeat, mark(request)))
        if line is None:
            return None
        return claude.Reply(
            line["text"],
            line["stop_reason"],
            line["tokens_in"],
            line["tokens_out"],
        )

    def add(self, line: dict) -> None:
        line = {**line, "settings": self.settings}
        text = json.dumps(line, ensure_ascii=False) + "\n"
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            append(self.path, text.encode())
            self.lines.append(line)
            self._note(line)


class Asker:
    """How a contender asks the model about one question. Each call is first looked for in the
    file, then paid for from the purse, and its reply is written down before it is used."""

    def __init__(
        self,
        model: claude.Model,
        file: RunFile,
        purse: Purse,
        question: str,
        repeat: int,
        wait: Callable[[float], object] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.model, self.file, self.purse = model, file, purse
        self.question, self.repeat = question, repeat
        self._wait, self._clock = wait or purse.closed.wait, clock

    def __call__(self, request: dict) -> claude.Reply:
        kept = self.file.kept(self.question, self.repeat, request)
        if kept is not None:
            return kept
        about = {"question": self.question, "repeat": self.repeat, "request": mark(request)}
        most = claude.most_it_can_cost(request)
        refusals = losses = 0
        while True:
            self.purse.set_aside(most)
            charged = most  # until it is known to be less
            started = self._clock()
            try:
                try:
                    reply = self.model.send(request)
                    charged = reply.cost
                except claude.Blocked:
                    reply = claude.Reply("", BLOCKED, 0, 0)
            except claude.Refused as error:
                charged = 0.0
                refusals += 1
                if refusals == TRIES:
                    raise GaveUp(str(error)) from error
                pause = error.wait if error.wait is not None else 2.0**refusals
            except claude.Lost as error:
                self.file.add({"line": "lost", **about, "why": str(error), "cost": most})
                losses += 1
                if losses == LOSSES:
                    raise GaveUp(str(error)) from error
                pause = 2.0**losses
            except claude.CannotAsk:
                charged = 0.0
                raise
            except BaseException as error:  # nobody knows what it was, so it may have been charged
                why = f"stopped by {type(error).__name__}"
                self.file.add({"line": "lost", **about, "why": why, "cost": most})
                raise
            else:
                seconds = round(self._clock() - started, 2)
                self.file.add(
                    {
                        "line": "call",
                        **about,
                        "text": reply.text,
                        "stop_reason": reply.stop_reason,
                        "tokens_in": reply.tokens_in,
                        "tokens_out": reply.tokens_out,
                        "cost": charged,
                        "seconds": seconds,
                    }
                )
                return reply
            finally:
                self.purse.settle(most, charged)
            self._wait(min(pause, LONGEST_WAIT))


def spent_so_far(folder: Path = FOLDER) -> float:
    """Everything every file in the folder says was, or may have been, spent."""
    return sum(spent_in(read_lines(path)) for path in sorted(folder.glob("*.jsonl")))


def ask_all(
    jobs: list[tuple[str, Callable[[], str | None]]],
    purse: Purse,
    workers: int = WORKERS,
    told: Callable[[int, int], None] | None = None,
    stopping: Callable[[], None] | None = None,
) -> dict[str, str]:
    """Run every job, a few at a time, and give back why each one that failed did. A job says why
    its answer stopped. The first sign that no call can go through, a cap reached, a key refused,
    one question after another with no reply or with a blocked one, or Ctrl+C, closes the purse:
    no new call is made, and the few already sent are waited for, so what they cost is kept."""
    failed: dict[str, str] = {}
    done = in_a_row = blocked = 0
    unasked = None
    with noted(purse), ThreadPoolExecutor(max_workers=workers) as pool:
        try:
            names = {pool.submit(_run, job, purse): name for name, job in jobs}
            ended: Queue[Future] = Queue()  # in the order they ended in, once all are queued
            for one in names:
                one.add_done_callback(ended.put)
            for _ in names:
                one = _next(ended, purse)
                try:
                    stopped = one.result()
                    done, in_a_row = done + 1, 0
                    blocked = blocked + 1 if stopped == BLOCKED else 0
                    if blocked == BLOCKED_IN_A_ROW:
                        raise CantRun(
                            f"The API's content filter stopped {BLOCKED_IN_A_ROW} answers in a "
                            "row, which is no longer about any one of them. They count as wrong, "
                            "and are kept, as is every answer that was under way. Wait a while "
                            "before you go on with the same command: it asks only what is left."
                        )
                except Stopped as error:
                    unasked = error
                    continue  # another question closed the purse, and what it met is still to come
                except GaveUp as error:
                    failed[names[one]] = str(error)
                    in_a_row += 1
                    if in_a_row == IN_A_ROW:
                        raise CantRun(
                            f"{IN_A_ROW} questions in a row got no reply; for the last, {error}. "
                            "Every reply that came back is kept, and the same command goes on "
                            "from here when the API can be reached."
                        ) from error
                if told:
                    told(done, len(jobs))
            if unasked:
                raise unasked  # and nothing came: Ctrl+C closed the purse, or it never was open
        except BaseException as error:
            purse.closed.set()
            if stopping:
                stopping()
            pool.shutdown(wait=True, cancel_futures=True)
            if purse.pressed and isinstance(error, Stopped):
                raise KeyboardInterrupt from error  # a question heard of the press before the loop
            raise
    return failed


def _run(job: Callable[[], str | None], purse: Purse) -> str | None:
    """Run one job. What ends the run closes the purse at once, before the thread it happened in
    can take the next question and pay for a reply that may not be kept."""
    try:
        return job()
    except (GaveUp, Stopped):
        raise
    except BaseException:
        purse.closed.set()
        raise


def _next(ended: Queue[Future], purse: Purse) -> Future:
    """The next question to end, or KeyboardInterrupt once Ctrl+C was pressed. The queue can't be
    a SimpleQueue: Python 3.12's forgets its time limit when a signal lands just as it ends."""
    while not purse.pressed:
        with suppress(Empty):
            return ended.get(timeout=LOOK)
    raise KeyboardInterrupt


@contextmanager
def noted(purse: Purse) -> Iterator[None]:
    """Ctrl+C is only noted in here, however often it is pressed, and the run stops by itself at
    the next look. Raised where it lands, it could land inside the locks the questions share, or
    leave replies unkept that are paid for."""
    before = signal.getsignal(signal.SIGINT)
    if before == signal.SIG_IGN:
        yield  # a run that was told to be deaf to it stays so
        return

    def note(*_: object) -> None:
        purse.pressed = True

    signal.signal(signal.SIGINT, note)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, before)
