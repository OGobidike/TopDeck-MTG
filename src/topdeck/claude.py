"""The model that answers, and what each answer costs.

One model answers for every contender, at the same settings, so a gap between two contenders is
never a gap between two models. The request holds no sampling setting, because this model takes
none: the steadiest it gets is a fixed effort, and how much it still wobbles is measured by asking
some questions again.

Nothing here retries on its own. The client is told not to, because a retry nobody counts is
money nobody counts, and the run that asks (topdeck.runs) decides what to do with each failure:

- `Refused`: the API turned the request away before any work, so it cost nothing. Ask later.
- `Lost`: the request went out and no answer came back, so it may have been charged.
- `Blocked`: the API's content filter stopped the answer, which may have been charged too.
- `CannotAsk`: asking again changes nothing, such as a key that isn't there. Stop the run.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

MODEL = "claude-haiku-5-5"
EFFORT = "medium"
MAX_TOKENS = 8_192  # thinking counts, so this leaves room for a list of cards after it
TIMEOUT = 180.0  # seconds
# Written out, so no setting left in a terminal can send the key or a question anywhere else.
ADDRESS = "https://api.anthropic.com"
KEY = "ANTHROPIC_API_KEY"
ENV_FILE = Path(".env")
# US dollars per million tokens, in and out. A prompt past LONG_PROMPT tokens costs more, both ways.
LONG_PROMPT = 100_000
PRICES = (0.10, 0.50)
LONG_PRICES = (0.50, 2.50)

# What the client's own library calls a request that never left: no connection was made for it.
NEVER_SENT = ("ConnectError", "ConnectTimeout", "PoolTimeout")
BLOCKED_SAYS = "output blocked by content filter"  # and "ing policy" after it

NO_KEY = (
    f"There is no key for the Claude API here. Put one line, {KEY}=your-key, in a file called "
    f"{ENV_FILE} in this folder. Git ignores that file, so the key stays on this machine."
)
NOT_INSTALLED = (
    "Asking the model needs the anthropic package. Install every extra with: "
    "uv sync --locked --all-extras"
)


class Refused(Exception):
    """Turned away before any work, so nothing was charged. `wait` is how long the API asked
    for, in seconds, when it said."""

    def __init__(self, message: str, wait: float | None = None) -> None:
        super().__init__(message)
        self.wait = wait


class Unreached(Refused):
    """No connection was made, so nothing was sent."""


class Lost(Exception):
    """Sent, and no answer came back: whether it was charged isn't known."""


class Blocked(Exception):
    """The API's content filter stopped the answer. Anthropic says that such stops generally come
    of keeping Claude from giving back a text that exists already, and a card's text is one. So
    this is what the model has to say to that question, and no reason to stop asking the others."""


class CannotAsk(Exception):
    """No request can be answered until something is put right. The message says what."""


def cost(tokens_in: int, tokens_out: int) -> float:
    """US dollars, at the list prices above."""
    price_in, price_out = LONG_PRICES if tokens_in > LONG_PROMPT else PRICES
    return (tokens_in * price_in + tokens_out * price_out) / 1_000_000


def most_it_can_cost(request: dict) -> float:
    """The most one request can cost, worked out before it is sent and without asking anyone.
    A token is at least one byte long, so a request has fewer tokens than bytes, by about four
    to one: the room left over is far more than the API adds of its own around a request."""
    size = len(json.dumps(request, ensure_ascii=False).encode())
    return cost(size, request["max_tokens"])


def request(system: str, content: str, form: dict) -> dict:
    """Everything sent for one call: who the model is and what it was given, answered in a
    fixed form, a JSON schema the API holds the reply to."""
    return {
        "model": MODEL,
        "max_tokens": MAX_TOKENS,
        "system": system,
        "output_config": {
            "effort": EFFORT,
            "format": {"type": "json_schema", "schema": form},
        },
        "messages": [{"role": "user", "content": content}],
    }


@dataclass(frozen=True)
class Reply:
    text: str
    stop_reason: str
    tokens_in: int
    tokens_out: int

    @property
    def cost(self) -> float:
        return cost(self.tokens_in, self.tokens_out)

    def filled(self, form: dict) -> dict | None:
        """The filled form, or None when the reply stopped before it was whole, was declined,
        or isn't the form it was asked for."""
        if self.stop_reason != "end_turn":
            return None
        try:
            found = writable(json.loads(self.text))
        except ValueError:
            return None
        return found if fits(found, form) else None


def writable(value):
    """The same value, less what neither a file nor the database can hold: half a character is
    a question mark, and a zero one is left out. A reply may spell out either."""
    if isinstance(value, str):
        return value.replace("\0", "").encode("utf-8", "replace").decode()
    if isinstance(value, list):
        return [writable(item) for item in value]
    if isinstance(value, dict):
        return {writable(name): writable(item) for name, item in value.items()}
    return value


KINDS = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool}


def fits(value: object, form: dict) -> bool:
    """Whether a value is what the form asks for. The API holds a reply to its form, so this
    only matters on the day it doesn't."""
    if not isinstance(value, KINDS[form["type"]]) or (
        form["type"] == "integer" and isinstance(value, bool)
    ):
        return False
    if form["type"] == "object":
        fields = form["properties"]
        return value.keys() == fields.keys() and all(
            fits(value[name], fields[name]) for name in fields
        )
    if form["type"] == "array":
        return all(fits(item, form["items"]) for item in value)
    return "enum" not in form or value in form["enum"]


class Model(Protocol):
    def send(self, request: dict) -> Reply: ...


def read_message(message) -> Reply:
    """The API's message as a Reply. Thinking blocks come first and are skipped, by their type.
    The parts of a prompt written to or read from a cache count as part of the prompt, at the
    full price: no request here asks for a cache."""
    usage = message.usage
    return Reply(
        text=writable("".join(block.text for block in message.content if block.type == "text")),
        stop_reason=message.stop_reason or "",
        tokens_in=usage.input_tokens
        + (usage.cache_creation_input_tokens or 0)
        + (usage.cache_read_input_tokens or 0),
        tokens_out=usage.output_tokens,
    )


def key(env_file: Path | None = None) -> str:
    """The API key: from the terminal's own settings, or else from the .env file. Nothing else in
    that file is read, and no message ever repeats a word of it."""
    env_file = env_file or ENV_FILE
    found = os.environ.get(KEY, "").strip()
    if not found and env_file.is_file():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.strip().removeprefix("export ").partition("=")
            if name.strip() == KEY:
                found = value.strip().strip("'\"")
    if not found:
        raise CannotAsk(NO_KEY)
    if not re.fullmatch(r"[A-Za-z0-9_-]+", found):
        raise CannotAsk(f"What {KEY} holds has a character no key has. Copy the key again.")
    return found


def _asked_to_wait(error) -> float | None:
    try:
        return float(error.response.headers.get("retry-after"))
    except (AttributeError, TypeError, ValueError):
        return None


class Claude:
    """The real model. The client is made by `connect`, so nothing needs a key or the package
    until a run is about to ask."""

    def __init__(self, client=None) -> None:
        self._client = client

    def connect(self) -> Claude:
        """Make the client, or say in plain words why it can't be made."""
        if self._client is None:
            try:
                import anthropic
            except ModuleNotFoundError as error:
                if error.name != "anthropic":
                    raise
                raise CannotAsk(NOT_INSTALLED) from error
            self._client = anthropic.Anthropic(
                api_key=key(),
                base_url=ADDRESS,
                max_retries=0,
                timeout=TIMEOUT,
                open_telemetry=False,
            )
        return self

    def send(self, request: dict) -> Reply:
        import anthropic

        self.connect()
        try:
            return read_message(self._client.messages.create(**request))
        except anthropic.APIConnectionError as error:  # a time-out is one of these
            if type(error.__cause__).__name__ in NEVER_SENT:
                raise Unreached(f"no connection was made ({error.__cause__})") from error
            raise Lost(f"no answer came back ({type(error).__name__})") from error
        except anthropic.APIStatusError as error:
            said = f"the API answered {error.status_code}"
            if error.status_code in (429, 529):  # too many at once; too busy
                raise Refused(said, _asked_to_wait(error)) from error
            # Of all it answers 400 to, this one is about a single answer, and it stays so should
            # it ever come as a 500. Were its wording to change, it is met like the others below.
            if error.status_code in (400, 500) and BLOCKED_SAYS in error.message.lower():
                raise Blocked(f"{said}: {error.message}") from error
            if error.status_code >= 500 or error.status_code in (408, 409):  # it may have begun
                raise Lost(said) from error
            if error.status_code == 401:
                raise CannotAsk(f"{said}: the key is not one it knows.") from error
            raise CannotAsk(f"{said}: {error.message}") from error
        except anthropic.APIError as error:  # a reply came, and it isn't one the client can read
            raise Lost(f"the answer couldn't be read ({type(error).__name__})") from error
