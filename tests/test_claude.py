"""The model's client: what it sends, what a call costs, and what each failure means. No test
here holds a key or reaches the network."""

import json
import os
import sys
from types import SimpleNamespace

import pytest
from conftest import repo_texts, written_texts

from topdeck import claude

FORM = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": ["one", "two"]},
        "items": {"type": "array", "items": {"type": "string"}},
        "number": {"type": "integer"},
        "use": {"type": "boolean"},
    },
    "required": ["kind", "items", "number", "use"],
    "additionalProperties": False,
}
FILLED = {"kind": "one", "items": ["a"], "number": 3, "use": True}
A_KEY = "sk-ant-made-up_1"  # no key looks like this one


# What a call costs.


@pytest.mark.parametrize(
    ("tokens_in", "tokens_out", "dollars"),
    [
        (1_000, 0, 0.0001),
        (0, 1_000, 0.0005),
        (100_000, 2_000, 0.011),
        (100_001, 2_000, 0.0550005),  # one token more, and both prices are the long prompt's
    ],
)
def test_a_call_costs_the_list_price(tokens_in, tokens_out, dollars):
    assert claude.cost(tokens_in, tokens_out) == pytest.approx(dollars, abs=1e-12)
    assert claude.Reply("", "end_turn", tokens_in, tokens_out).cost == pytest.approx(dollars)


def test_the_most_a_call_can_cost_counts_every_byte_as_a_token_and_every_token_it_may_write():
    # {"max_tokens": 1000, "x": "é"} is 30 characters, and é is two bytes: 31.
    assert claude.most_it_can_cost({"max_tokens": 1000, "x": "é"}) == pytest.approx(
        (31 * 0.10 + 1000 * 0.50) / 1_000_000
    )


# What is sent.


def test_a_request_holds_the_model_its_settings_and_the_form_and_nothing_else():
    assert claude.request("Be plain.", "How many?", FORM) == {
        "model": "claude-haiku-5-5",
        "max_tokens": 8192,
        "system": "Be plain.",
        "output_config": {
            "effort": "medium",
            "format": {"type": "json_schema", "schema": FORM},
        },
        "messages": [{"role": "user", "content": "How many?"}],
    }


# Reading a reply.


def reply(text, stop_reason="end_turn"):
    return claude.Reply(text, stop_reason, 1, 1)


def test_a_whole_form_is_read():
    assert reply(json.dumps(FILLED)).filled(FORM) == FILLED


@pytest.mark.parametrize("stopped", ["max_tokens", "refusal", "schema_enforcement_failed", ""])
def test_a_reply_that_stopped_early_fills_no_form_even_when_its_text_would(stopped):
    assert reply(json.dumps(FILLED), stopped).filled(FORM) is None


@pytest.mark.parametrize(
    "changed",
    [
        {"kind": "three"},
        {"kind": 1},
        {"items": "a"},
        {"items": ["a", 2]},
        {"number": "3"},
        {"number": 3.5},
        {"number": True},
        {"use": 1},
        {"more": 1},
    ],
)
def test_a_reply_that_is_not_the_form_fills_none(changed):
    assert reply(json.dumps(FILLED | changed)).filled(FORM) is None


@pytest.mark.parametrize("text", ["", "one", "[]", "null", '{"kind": "one"}', '{"kind": '])
def test_text_that_is_not_the_form_fills_none(text):
    assert reply(text).filled(FORM) is None


def test_half_a_character_and_a_zero_one_never_reach_a_file_or_the_database():
    text = (
        r'{"kind": "one", "items": ["x\ud800y", "x\u0000y", "x\\u0000y"], "number": 3, "use": true}'
    )
    assert reply(text).filled(FORM)["items"] == ["x?y", "xy", r"x\u0000y"]


def message(content, stop_reason="end_turn", **usage):
    counted = {
        "input_tokens": 10,
        "output_tokens": 20,
        "cache_creation_input_tokens": None,
        "cache_read_input_tokens": None,
    }
    return SimpleNamespace(
        content=content, stop_reason=stop_reason, usage=SimpleNamespace(**counted | usage)
    )


def test_a_message_is_read_by_the_type_of_its_blocks_and_every_token_counts():
    blocks = [
        SimpleNamespace(type="thinking", thinking="{}"),
        SimpleNamespace(type="a_kind_yet_to_come", text="{}"),
        SimpleNamespace(type="text", text='{"a"'),
        SimpleNamespace(type="text", text=": 1}"),
    ]
    read = claude.read_message(
        message(blocks, cache_creation_input_tokens=300, cache_read_input_tokens=4000)
    )
    assert read == claude.Reply('{"a": 1}', "end_turn", 4310, 20)


# The key.


@pytest.fixture
def env_file(tmp_path, monkeypatch):
    monkeypatch.delenv(claude.KEY, raising=False)
    return tmp_path / ".env"


@pytest.mark.parametrize(
    "line",
    [
        f"ANTHROPIC_API_KEY={A_KEY}",
        f"export ANTHROPIC_API_KEY={A_KEY}",
        f'  ANTHROPIC_API_KEY = "{A_KEY}"  ',
        f"ANTHROPIC_API_KEY='{A_KEY}'\r",
        f"\ufeffANTHROPIC_API_KEY={A_KEY}",
    ],
)
def test_the_key_is_read_from_its_own_line_of_the_env_file(env_file, line):
    env_file.write_text(f"{line}\nOTHER_API_KEY=not-this-one\n", encoding="utf-8")
    assert claude.key(env_file) == A_KEY


def test_the_terminals_own_setting_comes_before_the_file(env_file, monkeypatch):
    env_file.write_text("ANTHROPIC_API_KEY=from-the-file\n")
    monkeypatch.setenv(claude.KEY, f" {A_KEY} ")
    assert claude.key(env_file) == A_KEY
    monkeypatch.setenv(claude.KEY, "  ")
    assert claude.key(env_file) == "from-the-file"


def test_no_test_can_find_a_real_key(root, monkeypatch):
    """Without being told of a file, the key is looked for in the .env of the folder the command
    is run from, and here that is a file no one has."""
    assert claude.KEY not in os.environ
    monkeypatch.chdir(root)
    assert not claude.ENV_FILE.exists() and claude.ENV_FILE.resolve() != root / ".env"
    with pytest.raises(claude.CannotAsk):
        claude.key()
    claude.ENV_FILE.parent.mkdir()
    claude.ENV_FILE.write_text(f"ANTHROPIC_API_KEY={A_KEY}\n")
    assert claude.key() == A_KEY


@pytest.mark.parametrize(
    "text", [None, "", "OTHER=1\n", "ANTHROPIC_API_KEY=\n", "#ANTHROPIC_API_KEY=x\n"]
)
def test_with_no_key_it_says_where_to_put_one(env_file, text):
    if text is not None:
        env_file.write_text(text)
    with pytest.raises(claude.CannotAsk) as raised:
        claude.key(env_file)
    assert str(raised.value) == (
        "There is no key for the Claude API here. Put one line, ANTHROPIC_API_KEY=your-key, in a "
        "file called .env in this folder. Git ignores that file, so the key stays on this machine."
    )


@pytest.mark.parametrize("odd", ["sk-ant secret", "sk-ant-secret…", "sk-ant-secret;", "sk\tsecret"])
def test_a_key_copied_wrongly_is_refused_and_never_repeated(env_file, odd):
    env_file.write_text(f"ANTHROPIC_API_KEY={odd}\n", encoding="utf-8")
    with pytest.raises(claude.CannotAsk) as raised:
        claude.key(env_file)
    assert str(raised.value) == (
        "What ANTHROPIC_API_KEY holds has a character no key has. Copy the key again."
    )


def test_git_ignores_the_file_that_holds_the_key(root):
    assert ".env" in (root / ".gitignore").read_text(encoding="utf-8").splitlines()


# What each failure means. The package is not installed where the tests always run, so its
# errors are stood in for here, and the last tests hold the real ones to the same shape.


class APIError(Exception):
    def __init__(self, message=""):
        super().__init__(message)
        self.message = message


class APIConnectionError(APIError):
    pass


class APITimeoutError(APIConnectionError):
    pass


class APIStatusError(APIError):
    def __init__(self, status, headers=None, message=""):
        super().__init__(message)
        self.status_code = status
        self.response = SimpleNamespace(headers=headers or {})


class Client:
    """A stand-in for the package's client, which answers or raises what it is given."""

    def __init__(self, outcome):
        self.outcome, self.sent = outcome, []
        self.messages = self

    def create(self, **request):
        self.sent.append(request)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


@pytest.fixture
def package(monkeypatch):
    """The stand-in for the package: its errors, and a client that remembers its settings."""
    made = []

    def client(**settings):
        made.append(settings)
        return Client(message([]))

    stand_in = SimpleNamespace(
        APIError=APIError,
        APIConnectionError=APIConnectionError,
        APIStatusError=APIStatusError,
        Anthropic=client,
        made=made,
    )
    monkeypatch.setitem(sys.modules, "anthropic", stand_in)
    return stand_in


def failure(outcome):
    with pytest.raises((claude.Refused, claude.Lost, claude.CannotAsk)) as raised:
        claude.Claude(Client(outcome)).send({"model": "m"})
    return raised.value


def test_a_request_is_sent_as_it_is(package):
    client = Client(message([SimpleNamespace(type="text", text="hi")]))
    assert claude.Claude(client).send({"model": "m", "system": "s"}).text == "hi"
    assert client.sent == [{"model": "m", "system": "s"}]


@pytest.mark.parametrize(
    ("status", "headers", "wait"),
    [(429, {"retry-after": "7"}, 7.0), (529, {}, None), (429, {"retry-after": "soon"}, None)],
)
def test_a_request_turned_away_can_be_sent_again(package, status, headers, wait):
    why = failure(APIStatusError(status, headers))
    assert type(why) is claude.Refused
    assert (str(why), why.wait) == (f"the API answered {status}", wait)


@pytest.mark.parametrize("status", [408, 409, 500, 503, 504])
def test_a_request_that_failed_there_may_have_been_charged(package, status):
    why = failure(APIStatusError(status))
    assert type(why) is claude.Lost and str(why) == f"the API answered {status}"


def test_a_request_that_never_left_was_not_charged(package):
    class ConnectError(Exception):
        pass

    error = APIConnectionError("down")
    error.__cause__ = ConnectError("[Errno 111] Connection refused")
    why = failure(error)
    assert type(why) is claude.Unreached and isinstance(why, claude.Refused)
    assert str(why) == "no connection was made ([Errno 111] Connection refused)"
    assert why.wait is None


@pytest.mark.parametrize("error", [APIConnectionError("down"), APITimeoutError("slow")])
def test_an_answer_that_never_came_may_have_been_charged(package, error):
    why = failure(error)
    assert type(why) is claude.Lost
    assert str(why) == f"no answer came back ({type(error).__name__})"


def test_an_answer_that_cannot_be_read_may_have_been_charged(package):
    why = failure(APIError("odd"))
    assert type(why) is claude.Lost and str(why) == "the answer couldn't be read (APIError)"


@pytest.mark.parametrize(
    ("status", "message", "said"),
    [
        (401, "invalid x-api-key", "the API answered 401: the key is not one it knows."),
        (400, "Your credit is too low.", "the API answered 400: Your credit is too low."),
        (400, "an unknown content block", "the API answered 400: an unknown content block"),
        (
            400,
            "The content filter setting is not valid for this model.",
            "the API answered 400: The content filter setting is not valid for this model.",
        ),
        (
            403,
            "Output blocked by content filter.",
            "the API answered 403: Output blocked by content filter.",
        ),
        (404, "model: x", "the API answered 404: model: x"),
    ],
)
def test_a_request_that_can_never_work_stops_the_run(package, status, message, said):
    why = failure(APIStatusError(status, message=message))
    assert type(why) is claude.CannotAsk and str(why) == said


@pytest.mark.parametrize("status", [400, 500])
def test_an_answer_the_content_filter_stops_is_no_reason_to_stop_the_run(package, status):
    said = "Output blocked by Content Filtering policy"
    with pytest.raises(claude.Blocked) as raised:
        claude.Claude(Client(APIStatusError(status, message=said))).send({"model": "m"})
    assert str(raised.value) == f"the API answered {status}: {said}"


def test_the_client_is_told_its_key_its_address_and_never_to_ask_again(package, monkeypatch):
    monkeypatch.setenv(claude.KEY, A_KEY)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://elsewhere.invalid")
    model = claude.Claude().connect()
    model.connect()  # a second time makes no second client
    assert package.made == [
        {
            "api_key": A_KEY,
            "base_url": "https://api.anthropic.com",
            "max_retries": 0,
            "timeout": 180.0,
            "open_telemetry": False,
        }
    ]


def test_without_the_package_it_says_how_to_install_it(monkeypatch):
    monkeypatch.setitem(sys.modules, "anthropic", None)
    monkeypatch.setenv(claude.KEY, A_KEY)
    with pytest.raises(claude.CannotAsk) as raised:
        claude.Claude().connect()
    assert str(raised.value) == (
        "Asking the model needs the anthropic package. Install every extra with: "
        "uv sync --locked --all-extras"
    )


def test_a_package_that_lacks_a_part_of_its_own_is_not_called_missing(tmp_path, monkeypatch):
    (tmp_path / "anthropic.py").write_text("import a_part_nobody_has\n")
    monkeypatch.delitem(sys.modules, "anthropic", raising=False)
    monkeypatch.syspath_prepend(tmp_path)
    monkeypatch.setenv(claude.KEY, A_KEY)
    with pytest.raises(ModuleNotFoundError, match="a_part_nobody_has"):
        claude.Claude().connect()


# The real package, where it is installed. Nothing leaves this machine: the client is handed a
# transport that answers from here.


def real_client(monkeypatch, answer):
    anthropic = pytest.importorskip("anthropic", reason="the model extra isn't installed")
    import httpx2

    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "a-token-left-in-the-terminal")
    monkeypatch.setenv(claude.KEY, A_KEY)
    make = anthropic.Anthropic
    monkeypatch.setattr(
        anthropic,
        "Anthropic",
        lambda **settings: make(
            **settings, http_client=httpx2.Client(transport=httpx2.MockTransport(answer))
        ),
    )
    return claude.Claude(), httpx2


def test_the_real_package_sends_the_request_whole_to_the_one_address(monkeypatch):
    asked = []

    def answer(request):
        asked.append(request)
        content = [
            {"type": "thinking", "thinking": "", "signature": "s"},
            {"type": "text", "text": json.dumps(FILLED)},
        ]
        return httpx2.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": "claude-haiku-5-5",
                "content": content,
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 30, "output_tokens": 40},
            },
        )

    model, httpx2 = real_client(monkeypatch, answer)
    sent = claude.request("Be plain.", "How many?", FORM)
    found = model.send(sent)
    assert found.filled(FORM) == FILLED and (found.tokens_in, found.tokens_out) == (30, 40)
    assert str(asked[0].url) == "https://api.anthropic.com/v1/messages"
    assert json.loads(asked[0].content) == sent
    headers = " ".join(asked[0].headers.values())
    assert A_KEY in headers and "a-token-left-in-the-terminal" not in headers


@pytest.mark.parametrize(
    ("status", "why", "kind"),
    [
        (400, "why", claude.CannotAsk),
        (400, "Output blocked by content filtering policy", claude.Blocked),
        (401, "why", claude.CannotAsk),
        (408, "why", claude.Lost),
        (429, "why", claude.Refused),
        (500, "why", claude.Lost),
        (500, "Output blocked by content filtering policy", claude.Blocked),
        (529, "why", claude.Refused),
    ],
)
def test_the_real_packages_errors_are_the_ones_expected_and_nothing_is_sent_twice(
    monkeypatch, status, why, kind
):
    asked = []

    def answer(request):
        asked.append(request)
        error = {"type": "error", "error": {"type": "an_error", "message": why}}
        return httpx2.Response(status, json=error, headers={"retry-after": "3"})

    model, httpx2 = real_client(monkeypatch, answer)
    with pytest.raises(kind) as raised:
        model.send(claude.request("s", "q", FORM))
    assert str(raised.value).startswith(f"the API answered {status}")
    assert len(asked) == 1
    if kind is claude.Refused:
        assert raised.value.wait == 3.0


@pytest.mark.parametrize(
    ("name", "kind", "said"),
    [
        ("ReadTimeout", claude.Lost, "no answer came back (APITimeoutError)"),
        ("ConnectError", claude.Unreached, "no connection was made (why)"),
        ("ConnectTimeout", claude.Unreached, "no connection was made (why)"),
        ("PoolTimeout", claude.Unreached, "no connection was made (why)"),
    ],
)
def test_the_real_package_tells_a_lost_answer_from_a_request_never_sent(
    monkeypatch, name, kind, said
):
    def answer(request):
        raise getattr(httpx2, name)("why", request=request)

    model, httpx2 = real_client(monkeypatch, answer)
    with pytest.raises((claude.Lost, claude.Refused)) as raised:
        model.send(claude.request("s", "q", FORM))
    assert (type(raised.value), str(raised.value)) == (kind, said)


def test_no_test_that_reads_the_repo_reads_the_file_with_the_key(tmp_path):
    for name in (".env", "README.md"):
        (tmp_path / name).write_text("words")
    assert [path.name for path, _ in repo_texts(tmp_path)] == ["README.md"]


def test_the_scans_for_wizards_text_pass_over_the_kept_replies_and_nothing_else(tmp_path):
    """The scans for the key and for the sealed words read the kept replies too."""
    (tmp_path / "results/runs").mkdir(parents=True)
    for name in ("results/contest.json", "results/runs/tuning-A-r1.jsonl", "runs.md"):
        (tmp_path / name).write_text("words")
    named = ["contest.json", "tuning-A-r1.jsonl", "runs.md"]
    assert [path.name for path, _ in repo_texts(tmp_path)] == named
    assert [path.name for path, _ in written_texts(tmp_path)] == ["contest.json", "runs.md"]
