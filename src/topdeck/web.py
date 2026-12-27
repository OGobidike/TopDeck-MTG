"""A small page to ask a question of your own, on this machine only.

It asks the contenders as the contest does: the same prompts, the same fence, every reply kept
before it is used, and a cap on the spending. Its replies and its cap are its own, so a question
asked here never counts in a score.

What is typed here can't be trusted, and neither can what a card or the model says, so all of it
is written into the page as text and never as code. And a page on one's own machine can be reached
by every other page open in the same browser, which could then spend the money. So it answers only
to its own address, and only a form that holds the word it wrote into it is asked.
"""

from __future__ import annotations

import secrets
import socket
import sys
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

import psycopg

from topdeck import claude, contenders, contest, embed, fence, runs, scales
from topdeck.snapshot import SNAPSHOT_DATE

HOST = "127.0.0.1"
PORT = 8018
FOLDER = Path("data/asked")  # Git ignores it
CAP = 1.00
LONGEST = 500  # characters in a question
BIGGEST = 10_000  # bytes in a form: a question of the longest kind, each letter written out
PATIENCE = 10  # seconds a browser may keep silent for
ROWS_SHOWN = 50
ALL = "all"
WHO = {
    "D": ("The graph", "writes a query of its own, and answers from its rows"),
    "C": ("Search with filters", "the closest cards, and every card that matches"),
    "B": ("Search", "the five closest cards"),
    "A": ("Closed book", "the model alone"),
}


@dataclass(frozen=True)
class Said:
    """What one contender made of a question, or why nothing came of it."""

    letter: str
    answered: contenders.Answered | None = None
    cards: tuple[str | None, ...] = ()  # the card each of its items leads to
    cost: float = 0.0
    seconds: float = 0.0
    before: bool = False  # answered from the replies kept earlier, for nothing
    problem: str | None = None


class Desk:
    """Who takes a question to the contenders, one question at a time."""

    def __init__(
        self,
        prompts: contenders.Prompts,
        model: claude.Model,
        cards: contenders.Cards,
        purse: runs.Purse,
        folder: Path = FOLDER,
        **waiting,
    ) -> None:
        self.prompts, self.model, self.cards, self.purse = prompts, model, cards, purse
        self.files = contest.open_files(contenders.LETTERS, prompts, folder, "page")
        self.busy = threading.Lock()
        self._waiting = waiting

    def ask(self, question: str, letters: tuple[str, ...]) -> list[Said] | None:
        """What each of these contenders says, or None while another question is under way."""
        if not self.busy.acquire(blocking=False):
            return None
        try:
            with ThreadPoolExecutor(max_workers=len(letters)) as pool:
                return list(pool.map(lambda letter: self._ask(question, letter), letters))
        finally:
            self.busy.release()

    def _ask(self, question: str, letter: str) -> Said:
        file, name = self.files[letter], contenders.words_hash(question)
        kept = len(file.lines)
        asker = runs.Asker(self.model, file, self.purse, name, 1, **self._waiting)
        try:
            answered = contenders.CONTENDERS[letter](question, self.prompts, asker, self.cards)
            lines = file.lines[kept:]
            if (name, 1) not in file.answers:
                line = contenders.answer_line(name, 1, answered, self.cards)
                file.add(line | {"asked": question})
            named = contenders.names_in(answered.form) if answered.form else []
            return Said(
                letter,
                answered,
                tuple(self.cards.ids(named)),
                runs.spent_in(lines),
                sum(line.get("seconds", 0.0) for line in lines),
                before=not lines,
            )
        except runs.CapReached:
            why = (
                f"This page may spend ${self.purse.cap:.2f} in all, and one more call could take "
                "it past that, so nothing more was asked."
            )
        except runs.Stopped:
            why = "The page is closing, so nothing more is asked."
        except runs.GaveUp as error:
            why = f"No answer came. {error}"
        except claude.CannotAsk as error:
            why = str(error)
        except fence.StillAtWork:
            why = (
                "The database may still be at work on queries that did not end when told to, so "
                "no new one is sent to it. Close the page, and it says what to do."
            )
        except psycopg.Error as error:
            why = (
                f"The database didn't answer: {str(error).strip().splitlines()[0]}. If it goes on, "
                "close the page and open it again."
            )
        except (OSError, embed.ModelNotReady) as error:
            why = f"This went wrong on the way: {error}"
        return Said(letter, problem=why)


def cleaned(question: str) -> str:
    """The question on one line, without the characters no screen shows: it is put into a message
    whose parts are told apart by their lines."""
    return " ".join("".join(c if c.isprintable() else " " for c in question).split())


# The page. Everything that comes from outside goes through `escape`.


def _items(said: Said) -> str:
    form = said.answered.form
    if form["answer"] == "list":
        lines = [
            f"<li>{escape(item)}"
            + ("" if card else ' <span class="soft">not a card\'s name</span>')
            + "</li>"
            for item, card in zip(form["items"], said.cards, strict=True)
        ]
        count = f"<p>{len(lines):,} in all.</p>" if len(lines) > 1 else ""
        return f"{count}<ul>{''.join(lines)}</ul>" if lines else "<p>An empty list.</p>"
    if form["answer"] == "number":
        return f'<p class="big">{form["number"]:,}</p>'
    if form["answer"] == "text":
        return f'<p class="text">{escape(form["text"])}</p>'
    if form["answer"] == "none":
        return '<p class="big">None.</p><p>It says nothing fits.</p>'
    return "<p>It says the card data can't answer this.</p>"


def _sources(said: Said) -> str:
    """The sources the answer names, and whether it ever saw them."""
    answered = said.answered
    seen = {passage.label for passage in answered.handed}
    if answered.filters and answered.filters["set"] is not None:
        seen.add(contenders.MATCHES)
    if answered.result is not None:
        seen.add(contenders.ROWS)
    named = [
        escape(label) + ("" if label in seen else " (never handed to it)")
        for label in dict.fromkeys(scales.labels(answered.form))
    ]
    return f"<p>Sources it names: {', '.join(named)}</p>" if named else "<p>It names no source.</p>"


def _folded(title: str, inside: str, opened: bool = False) -> str:
    return f"<details{' open' if opened else ''}><summary>{title}</summary>{inside}</details>"


def _query(answered: contenders.Answered) -> str:
    query, result = answered.query, answered.result
    if not query["written"]:
        return "<p>It wrote no query.</p>"
    parts = [f"<pre>{escape(query['written'][-1])}</pre>"]
    parts += [f"<p>Sent back once: {escape(why)}</p>" for why in query["refused"][:1]]
    if result is None:
        parts.append("<p>No query could be run.</p>")
    elif not result.rows:
        parts.append("<p>No row came back.</p>")
    else:
        head = "".join(f'<th scope="col">{escape(name)}</th>' for name in result.columns)
        rows = "".join(
            "<tr>"
            + "".join(f"<td>{'NULL' if v is None else escape(v)}</td>" for v in row)
            + "</tr>"
            for row in result.rows[:ROWS_SHOWN]
        )
        more = len(result.rows) - ROWS_SHOWN
        parts.append(
            f"<p>Rows that came back: {len(result.rows):,}"
            + (f". The first {ROWS_SHOWN}:" if more > 0 else "")
            + f'</p><div class="wide" tabindex="0"><table><thead><tr>{head}</tr></thead>'
            f"<tbody>{rows}</tbody></table></div>"
        )
    return _folded("The query it wrote", "".join(parts), opened=True)


def _handed(answered: contenders.Answered) -> str:
    parts = []
    if answered.filters is not None:
        found = answered.filters
        matched = "" if found["matched"] is None else f" Cards that match: {found['matched']:,}."
        said = contenders.say_filters(found["set"])
        parts.append(f"<p>The filters it set: {escape(said)}.{matched}</p>")
    if answered.handed:
        cited = set(scales.labels(answered.form)) if answered.form else set()
        texts = "".join(
            f"<li><b>{passage.label}</b>{' (cited)' if passage.label in cited else ''}"
            f'<p class="text">{escape(passage.text)}</p></li>'
            for passage in answered.handed
        )
        inside = f'<ul class="plain">{texts}</ul>'
        parts.append(_folded(f"The {len(answered.handed)} texts it was handed", inside))
    if answered.query is not None:
        parts.append(_query(answered))
    return "".join(parts)


def _card(said: Said) -> str:
    name, how = WHO[said.letter]
    top = f'<h3>{name}</h3><p class="soft">{how}</p>'
    if said.problem:
        return f'<section>{top}<p role="alert">{escape(said.problem)}</p></section>'
    answered, form = said.answered, said.answered.form
    if form is None:
        why = scales.NO_FORM.get(answered.stop_reason, answered.stop_reason)
        body = f"<p>No whole answer came back ({escape(why)}).</p>"
    else:
        body = (
            f'<div class="answer">{_items(said)}</div>'
            f"<p>It calls itself <b>{escape(form['sure'])}</b>.</p>{_sources(said)}"
        )
    paid = (
        "Asked before, so it cost nothing this time."
        if said.before
        else f"${said.cost:.5f}, and {said.seconds:.1f} s of the model's own time"
    )
    return f'<section>{top}{body}{_handed(answered)}<p class="soft">{paid}</p></section>'


STYLE = """
:root{color-scheme:light dark;--surface:light-dark(#fff,#0d1117);--ink:light-dark(#0b0b0b,#f0efec);
--ink2:light-dark(#52514e,#c3c2b7);--line:light-dark(#d5d4cc,#363c46);
--tint:light-dark(#f6f8fa,#161b22);--blue:light-dark(#1f63b5,#6cabf5);--on:light-dark(#fff,#0d1117)}
@media (prefers-color-scheme:light){:root:has(#flip:checked){color-scheme:dark}}
@media (prefers-color-scheme:dark){:root:has(#flip:checked){color-scheme:light}}
*{box-sizing:border-box}
body{margin:0;background:var(--surface);color:var(--ink);font:1rem/1.55 system-ui,sans-serif}
main,footer{max-width:70rem;margin:auto;padding:1.2rem 1.25rem}
h1{font-size:1.7rem;line-height:1.2;margin:0}h2{font-size:1.3rem;line-height:1.35;margin:0;
overflow-wrap:anywhere}h3{font-size:1.1rem;margin:0}p{margin:.5rem 0}
.soft,footer{color:var(--ink2);font-size:.9rem}
textarea{width:100%;font:inherit;color:inherit;background:var(--surface);padding:.7rem;
border:1px solid var(--ink2);border-radius:.5rem;resize:vertical}
fieldset{border:0;padding:0;margin:.8rem 0;display:grid;gap:.5rem;
grid-template-columns:repeat(auto-fit,minmax(9.5rem,1fr))}
legend,.name{font-weight:600}legend{padding:0;margin-bottom:.4rem}
@media (max-width:40rem){label.who:last-of-type{grid-column:1/-1}}
label.who{display:flex;gap:.5rem;align-items:start;padding:.5rem .6rem;border:1px solid var(--line);
border-radius:.5rem;cursor:pointer}label.who:has(:checked){border-color:var(--blue);
background:var(--tint)}label.who small{display:block;color:var(--ink2)}
.row{display:flex;flex-wrap:wrap;gap:1rem;align-items:center;justify-content:space-between}
button{font:inherit;font-weight:600;padding:.6rem 1.4rem;border:0;border-radius:.5rem;
background:var(--blue);color:var(--on);cursor:pointer}button[aria-disabled]{opacity:.6}
:focus-visible{outline:3px solid var(--blue);outline-offset:2px}
#answers{padding-top:1.2rem}.answers{display:grid;gap:1rem;margin-top:.8rem;align-items:start;
grid-template-columns:repeat(auto-fit,minmax(min(100%,26rem),1fr))}
section{border:1px solid var(--line);border-radius:.75rem;padding:1rem 1.2rem;min-width:0}
.answer{background:var(--tint);border-radius:.5rem;padding:.6rem 1rem;margin:.8rem 0;
max-height:28rem;overflow:auto;overflow-wrap:anywhere}
.big{font-size:1.6rem;font-weight:600}.text{white-space:pre-wrap;overflow-wrap:anywhere}
ul{margin:.4rem 0;padding-left:1.3rem}ul.plain{list-style:none;padding:0}
details{border-top:1px solid var(--line);padding:.5rem 0}summary{cursor:pointer;font-weight:600}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--tint);padding:.7rem;
border-radius:.5rem;font-size:.85rem}
.wide{overflow:auto;max-height:22rem}table{border-collapse:collapse;font-size:.88rem}
th,td{text-align:left;vertical-align:top;padding:.35rem .7rem;border-bottom:1px solid var(--line);
min-width:7rem}td{white-space:pre-line}
[role=alert]{border-left:4px solid var(--blue);padding-left:.8rem}
"""

SCRIPT = """
const form=document.querySelector('form'),button=form.querySelector('button');
form.addEventListener('submit',e=>{if(button.ariaDisabled){e.preventDefault();return}
button.ariaDisabled='true';button.textContent='Asking…'});
addEventListener('pageshow',()=>{button.removeAttribute('aria-disabled');button.textContent='Ask'});
"""

NOTICE = (
    "TopDeck is unofficial Fan Content permitted under the Fan Content Policy. Not "
    "approved/endorsed by Wizards. Portions of the materials used are property of Wizards of the "
    "Coast. ©Wizards of the Coast LLC."
)


def page(
    word: str,
    nonce: str,
    spent: float,
    cap: float,
    question: str = "",
    who: str = "D",
    flipped: bool = False,
    problem: str | None = None,
    answers: list[Said] | None = None,
) -> str:
    """The whole page: the question, who is to answer it, and what they said."""
    choices = "".join(
        f'<label class="who"><input type="radio" name="who" value="{value}"'
        f'{" checked" if value == who else ""}><span><span class="name">{name}</span>'
        f"<small>{how}</small></span></label>"
        for value, (name, how) in {**WHO, ALL: ("All four", "side by side")}.items()
    )
    below = f'<p role="alert">{escape(problem)}</p>' if problem else ""
    if answers:
        said = "".join(_card(one) for one in answers)
        below = f'<h2>{escape(question)}</h2><div class="answers">{said}</div>'
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>TopDeck: ask a question</title><style nonce="{nonce}">{STYLE}</style></head><body><main>
<h1>Ask about Magic cards</h1>
<p>Claude answers, and it can be wrong. What it was handed, and any query it wrote, stand under each
answer, so you can check it. The cards are as they stood on {SNAPSHOT_DATE}.</p>
<form method="post" action="/#answers">
<input type="hidden" name="word" value="{word}">
<label class="name" for="question">Your question</label>
<textarea id="question" name="question" rows="2" maxlength="{LONGEST}" required
placeholder="Which red creatures with haste cost one mana?">{escape(question)}</textarea>
<fieldset><legend>Who answers</legend>{choices}</fieldset>
<div class="row"><button>Ask</button>
<span class="soft">Spent on this page: ${spent:.4f} of ${cap:.2f}</span>
<label class="soft"><input type="checkbox" id="flip" name="flip"{" checked" if flipped else ""}>
Swap light and dark</label></div></form>
<div id="answers">{below}</div></main>
<footer>{NOTICE}</footer><script nonce="{nonce}">{SCRIPT}</script></body></html>
"""


class Page(ThreadingHTTPServer):
    """The server. When it closes, it waits for the question under way, so a reply that is paid
    for is kept. It doesn't wait for a visitor who is still sending: nothing more is heard."""

    daemon_threads = False
    timeout = runs.LOOK  # how long it waits for a visit before it looks whether to stop

    def __init__(self, desk: Desk, port: int = PORT) -> None:
        self._visits: set[socket.socket] = set()  # first, for a taken port closes it at once
        super().__init__((HOST, port), Visit)
        self.desk = desk
        self.word = secrets.token_urlsafe(24)
        self.hosts = {f"{name}:{self.server_port}" for name in (HOST, "localhost")}

    def process_request(self, request: socket.socket, client_address: tuple) -> None:
        self._visits.add(request)
        super().process_request(request, client_address)

    def shutdown_request(self, request: socket.socket) -> None:
        self._visits.discard(request)
        super().shutdown_request(request)

    def server_close(self) -> None:
        for request in tuple(self._visits):
            with suppress(OSError):  # it left by itself
                request.shutdown(socket.SHUT_RD)
        super().server_close()

    def handle_error(self, request: socket.socket, client_address: tuple) -> None:
        """A browser that leaves before its answer is no fault here. Any other error is shown."""
        if not isinstance(sys.exception(), ConnectionError):
            super().handle_error(request, client_address)


class Visit(BaseHTTPRequestHandler):
    server: Page
    server_version, sys_version = "TopDeck", ""
    timeout = PATIENCE

    def log_message(self, *_: object) -> None:
        """Nothing: what is asked here is nobody else's."""

    def _here(self) -> bool:
        """Whether the visit is for this page, by this page's own address. A page elsewhere can
        give its own name this machine's address, but not this page's name."""
        if self.headers.get("Host") not in self.server.hosts:
            self.send_error(421, "This page has another address")
        elif self.path != "/":
            self.send_error(404, "There is one page here, and its address is /")
        else:
            return True
        return False

    def _show(self, status: int = 200, **shown) -> None:
        purse, nonce = self.server.desk.purse, secrets.token_urlsafe(16)
        body = page(self.server.word, nonce, purse.spent, purse.cap, **shown).encode()
        self.send_response(status)
        for name, value in {
            "Content-Type": "text/html; charset=utf-8",
            "Content-Length": str(len(body)),
            "Content-Security-Policy": (
                f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; "
                "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
            ),
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
        }.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self._here():
            self._show()

    def _form(self) -> dict[str, str] | None:
        """The filled form, or None when what came isn't this page's form."""
        said = self.headers.get("Content-Length", "")
        try:
            length = int(said)
            if not 0 <= length <= BIGGEST:
                return None
            sent = self.rfile.read(length).decode("ascii")
            if len(sent) < length:
                return None  # the rest never came, and half a question is another question
            fields = parse_qs(sent, keep_blank_values=True, errors="strict", max_num_fields=4)
        except ValueError:
            return None
        return {name: values[0] for name, values in fields.items()}

    def do_POST(self) -> None:
        if not self._here():
            return
        form = self._form()
        if form is None:
            self._show(400, problem="That was not this page's form, so nothing was asked.")
            return
        question, who = cleaned(form.get("question", "")), form.get("who", "")
        shown = {"question": question[:LONGEST], "flipped": "flip" in form}
        if who not in (*WHO, ALL):
            self._show(400, problem="Choose who answers.", **shown)
            return
        shown["who"] = who
        if not secrets.compare_digest(form.get("word", "").encode(), self.server.word.encode()):
            why = "The page was started again since you opened it. Nothing was asked: ask again."
            self._show(403, problem=why, **shown)
        elif not question or len(question) > LONGEST:
            why = f"A question has 1 to {LONGEST} characters. Nothing was asked."
            self._show(400, problem=why, **shown)
        else:
            answers = self.server.desk.ask(question, tuple(WHO) if who == ALL else (who,))
            if answers is None:
                why = "Another question is being answered. Ask again when it is done."
                self._show(503, problem=why, **shown)
            else:
                self._show(answers=answers, **shown)


def serve(server: Page, purse: runs.Purse, opened: Callable[[], None]) -> None:
    """Keep the page open until Ctrl+C. Then nothing new is asked, and what is under way is
    waited for."""
    with runs.noted(purse):
        try:
            opened()
            while not purse.pressed:
                server.handle_request()
        finally:
            purse.closed.set()
            server.server_close()
