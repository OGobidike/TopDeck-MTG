"""The page of every answer the final run got wrong, sorted by cause.

The page is never typed by hand: `topdeck contest score --final --write` writes it from the kept
replies, and a test checks that the page in the repo is exactly what this module writes. Code
sorts the answers, each under the first cause that fits it. Of anything a contender said only the
first few words are shown, so no card's text or ruling stands there whole unless it is that short.
"""

from __future__ import annotations

import re
from pathlib import Path

from topdeck import scales
from topdeck.contenders import plain
from topdeck.contest import Question

FAILURES_PAGE = Path("docs/FAILURES.md")
NAMES = {
    "A": "A, the model alone",
    "B": "B, search",
    "C": "C, search with filters",
    "D": "D, the graph",
}
WAITING = "Not counted as wrong or right: answers whose source I check by hand"
SHOWN = 3  # of a list
WORDS = 7  # of anything a contender said

NO_FORM = "No whole answer came back"
WORDING = "Asked in other words, the same question was answered right"
MADE_UP = "It answered what has no answer"
TWIN = "It said none, as it should, and got the question's twin wrong"
NO_QUERY = "None of its queries worked, or it wrote none"
WRONG_QUERY = "Its query brought back the wrong rows"
MISREAD = "Its query was right, and what it said of the rows was not"
FILTERS = "Its filters matched more or fewer cards than the answer holds"
NOT_FOUND = "The search did not bring it every card of the answer"
GAVE_UP = "It said none, or that it can't be answered, where there is an answer"
THE_REST = "It answered wrong, for no cause that code can tell"
CAUSES = (
    *(NO_FORM, WORDING, MADE_UP, TWIN, NO_QUERY, WRONG_QUERY),
    *(MISREAD, FILTERS, NOT_FOUND, GAVE_UP, THE_REST),
)


def cause(question: Question, row: dict, line: dict, reworded: bool) -> str:
    """The first of the causes that fits a wrong answer. `reworded` says whether the same
    contender got the same question right in its other wording."""
    key, why = question.key or {}, row["why"]
    if line["form"] is None:
        return NO_FORM
    if reworded:
        return WORDING
    if why in (scales.ANSWERED_NONE, scales.ANSWERED_ANYWAY):
        return MADE_UP
    if why == scales.TWIN:
        return TWIN
    if key and row.get("query") in ("never ran", "none written"):
        return NO_QUERY
    if "query_right" in row:
        return MISREAD if row["query_right"] else WRONG_QUERY
    filters = line.get("filters") or {}
    if filters.get("set") is not None and key.get("kind") in ("cards", "count"):
        # Only the number of cards that matched is kept, so that is what is compared.
        size = key["count"] if key["kind"] == "count" else len(key["cards"])
        if filters["matched"] != size:
            return FILTERS
    elif line["handed"] and key.get("kind") == "cards":
        handed = {passage["card"] for passage in line["handed"]}
        if not {card["id"] for card in key["cards"]} <= handed:
            return NOT_FOUND
    return GAVE_UP if why in (scales.SAID_NONE, scales.SAID_CANT) else THE_REST


def wrong(questions: list[Question], rows: list[dict], lines: list[dict]) -> dict[str, list]:
    """One contender's wrong answers under their causes, each as (question, row, line)."""
    right = {row["id"] for row in rows if row["right"]}
    pairs = [(question.id, question.rewords) for question in questions if question.rewords]
    beside = dict(pairs) | {original: again for again, original in pairs}
    found = {name: [] for name in CAUSES}
    for question, row, line in _each(questions, rows, lines):
        if not row["right"] and row["why"] != scales.BY_HAND:
            why = cause(question, row, line, beside.get(question.id) in right)
            found[why].append((question, row, line))
    return found


def _each(questions: list[Question], rows: list[dict], lines: list[dict]):
    """Each answer, as (question, row, line)."""
    by_id = {question.id: question for question in questions}
    said = {line["question"]: line for line in lines if line["line"] == "answer"}
    for row in rows:
        yield by_id[row["id"]], row, said[row["id"]]


# The page.


def _cell(text: str) -> str:
    """A text in a table: what would be a mark in it is only a letter."""
    return re.sub(r"([\\`*_{}\[\]<>|#~])", r"\\\1", " ".join(text.split()))


def _cut(text: str) -> str:
    words = text.split()
    return " ".join(words[:WORDS]) + ("…" if len(words) > WORDS else "")


def _some(names: list[str]) -> str:
    more = len(names) - SHOWN
    return ", ".join(names[:SHOWN]) + (f", and {more:,} more" if more > 0 else "")


def true_answer(key: dict | None) -> str:
    """The true answer, short: the start of a list, and whose text it is in a text's place."""
    kind = (key or {}).get("kind")
    if key is None:
        return "It can't be answered"
    if kind in ("cards", "sets"):
        return _some([one["name"] for one in key[kind]])
    if kind == "card_texts":
        return f"The rules text of {' and '.join(card['name'] for card in key['cards'])}"
    if kind == "card_text":
        return f"The rules text of {key['card']['name']}"
    if kind == "count":
        return f"{key['count']:,}"
    if kind == "none":
        return "None"
    if kind == "yes_or_no":
        return key["answer"].capitalize()
    if kind == "pairs":
        return _some([" with ".join(pair) for pair in key["pairs"]])
    if kind == "ruling":
        if key["answer"]["kind"] == "cited":
            return "What the rulings say, cited"
        return f"{true_answer(key['answer'])}, with the ruling cited"
    if kind == "by hand":
        return "It can't be answered, or an answer with a source"
    return _some(key[kind])


def said(line: dict) -> str:
    form = line["form"]
    if form is None:
        return "Nothing whole"
    if form["answer"] == "out_of_scope":
        return "It can't be answered"
    if form["answer"] == "none":
        return "None"
    if form["answer"] == "number":
        return f"{form['number']:,}"
    if form["answer"] == "text":
        return _cut(form["text"]) or "An empty text"
    return _some([_cut(item) for item in form["items"] if plain(item)]) or "An empty list"


def _table(head: tuple[str, ...], rows: list[tuple[str, ...]]) -> list[str]:
    lines = [f"| {' | '.join(head)} |", "|" + " --- |" * len(head)]
    return lines + [f"| {' | '.join(map(_cell, row))} |" for row in rows]


def _folded(title: str, table: list[str]) -> list[str]:
    found = len(table) - 2  # less its head
    return [
        *("<details>", f"<summary>{title}: {found:,}</summary>", ""),
        *(*table, "", "</details>", ""),
    ]


def _wrong(found: list) -> list[str]:
    return _table(
        ("Question", "The true answer", "What it said", "How it was wrong"),
        [
            (
                question.text,
                true_answer(question.key),
                said(line),
                row["why"] + (", and it was sure" if row["sure"] else ""),
            )
            for question, row, line in found
        ],
    )


def _waiting(found: list) -> list[str]:
    return _table(
        ("Question", "What it said", "The sources it names"),
        [
            (question.text, said(line), _some([_cut(one) for one in line["form"]["sources"]]))
            for question, _, line in found
        ],
    )


def render(sides: dict[str, tuple[list[Question], list[dict], list[dict]]]) -> str:
    """The whole page, from each contender's questions, rows and kept lines."""
    found = {letter: wrong(*side) for letter, side in sides.items()}
    waiting = {
        letter: [one for one in _each(*side) if one[1].get("why") == scales.BY_HAND]
        for letter, side in sides.items()
    }
    lines = [
        "# Every answer of the final run that was wrong",
        "",
        "Code sorted these, each under the first cause below that fits it. A cause says where "
        "the answer went wrong, as far as the kept replies show it, and not why the model did "
        "so. Long lists and texts are cut short here; the whole replies are in "
        "[`results/runs/`](../results/runs).",
        "",
        "This page is written by `topdeck contest score --final --write`, and a test checks "
        "that it says what the replies say.",
        "",
        f"| Cause | {' | '.join(found)} |",
        "|" + " --- |" * (len(found) + 1),
    ]
    for name in CAUSES:
        counts = [len(causes[name]) for causes in found.values()]
        if any(counts):
            lines.append(f"| {name} | {' | '.join(f'{count:,}' for count in counts)} |")
    totals = [sum(map(len, causes.values())) for causes in found.values()]
    lines.append(f"| **All** | {' | '.join(f'**{total:,}**' for total in totals)} |")
    lines.append("")
    for (letter, causes), total in zip(found.items(), totals, strict=True):
        lines += [f"## {NAMES[letter]}: {total:,} of {len(sides[letter][1]):,}", ""]
        for name in CAUSES:
            if causes[name]:
                lines += _folded(name, _wrong(causes[name]))
        if waiting[letter]:
            lines += _folded(WAITING, _waiting(waiting[letter]))
    return "\n".join(lines).rstrip() + "\n"
