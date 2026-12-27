"""The scales: each answer set against its true answer, by code.

A question is right only when its whole answer is: every card of a list and no other, the exact
count, the rules text letter for letter. Beside that sit the gentler measures: for a list, how
many of its names were right (precision), how many of the right ones were named (recall), and F1,
which joins the two; for a count, how far off it was.

A "none" is a right answer only when the Filter question it was made from is answered right too,
by the same contender: a contender that finds nothing anywhere would otherwise look clever. A name
no card bears was invented, and is counted. A wrong answer its contender was sure of is counted
too, since that one does the most harm.

Everything here is worked out from the lines of the runs' files and the recorded true answers. It
needs no key, no database and no money, so anyone can score the replies again.
"""

from __future__ import annotations

import random
import re
from collections.abc import Iterable
from dataclasses import replace
from statistics import fmean, median

from topdeck import golden, runs
from topdeck.answers import wilson
from topdeck.contenders import MATCHES, ROWS, VALUES_KEPT, names_in, plain
from topdeck.contest import GROUPS, Question

SEED = "topdeck-contest-2026-12-25"
DRAWS = 10_000
# The comparisons the blueprint names that these contenders can settle. No other gap is a verdict.
NAMED = (("B", "C", None), ("C", "D", None), ("C", "D", "multi_step"))
# What a list or a text can hold and still name nothing.
NOTHING = {"", "none", "nothing", "no card", "no cards", "no matching cards", "0 cards"}
NOTHING |= {plain("N/A"), "na"}
# How a source is cited, whatever stands around it but the apostrophe of "I'm".
LABEL = re.compile(r"(?<![A-Z]['\u2019])\b(?:S[0-9]+|M|Q)\b")
LISTED = ("cards", "values", "artists", "sets")
MEASURES = ("precision", "recall", "f1")
WAYS = ("ran first time", "ran on the second try", "never ran", "none written")
TWIN = "right, but its twin was answered wrong"
# Why no whole form came back, by the reason the reply stopped.
NO_FORM = {
    "max_tokens": "ran out of room before the answer was whole",
    "refusal": "the model's safety check declined the question",
    runs.BLOCKED: "the API's content filter stopped the answer",
}
NOT_WHOLE = "no whole answer came back"


def said_kind(form: dict) -> str:
    """The kind of answer a form gives. A list or a text with nothing in it, or only a word that
    names nothing, says there are none."""
    if form["answer"] in ("list", "text") and {plain(name) for name in names_in(form)} <= NOTHING:
        return "none"
    return form["answer"]


def said_values(form: dict) -> list[str]:
    """What a form names, whichever field holds it, so a year written as a number is still the
    year. A choice of field is the same small slip for every contender, and isn't what is asked."""
    kind = said_kind(form)
    if kind == "number":
        return [str(form["number"])]
    return [name for name in names_in(form) if plain(name)] if kind in ("list", "text") else []


def said_number(form: dict) -> int | None:
    """The count a form gives: its number, or the only item of its list when that is one."""
    if said_kind(form) == "number":
        return form["number"]
    values = said_values(form)
    if len(values) != 1:
        return None
    digits = values[0].strip().removesuffix(".").replace(",", "")
    return int(digits) if digits.isascii() and digits.isdigit() and len(digits) < 10 else None


# Saddle 3, Ward-{2}, Suspend 4-{U}: a number, a cost or both, up to the end of the words.
BESIDE_A_KEYWORD = re.compile(r"(?<=[a-z])(?: ?-? ?[0-9]+)?(?: ?-? ?(?:\{[^{}]+\} ?)+)?$")
FORMATS = {plain(name) for name in golden.FORMAT_WORDS.values()}


def value_said(value: str) -> str:
    """A value as it is compared. A mana cost is the same with spaces between its symbols, and a
    keyword with the number or the cost that follows it on the card. A format has neither."""
    said = plain(value)
    if said.startswith("{"):
        return said.replace(" ", "")
    keyword = BESIDE_A_KEYWORD.sub("", said)
    return said if keyword in FORMATS else keyword


def _against(named: set, true: set) -> dict:
    """How the names given stand against the true ones."""
    hits = len(named & true)
    precision = hits / len(named) if named else 0.0
    recall = hits / len(true)
    f1 = 2 * hits / (len(named) + len(true))
    if named == true:
        why = None
    elif not named:
        why = "gave no list"
    elif not hits:
        why = "every name was wrong"
    elif hits == len(true):
        why = "named every right one, and others"
    elif hits == len(named):
        why = "every name was right, and some were missing"
    else:
        why = "some names were wrong and some were missing"
    return {"why": why, "precision": precision, "recall": recall, "f1": f1}


def _list(key: dict, line: dict) -> dict:
    form, kind = line["form"], key["kind"]
    if kind == "cards":
        true = {card["id"] for card in key["cards"]}
        # A name no card bears stands for itself, so it counts against the list once.
        named = {
            card or plain(name)
            for name, card in zip(names_in(form), line["cards"], strict=True)
            if plain(name)
        }
        return _against(named if said_kind(form) != "number" else set(), true)
    if kind == "sets":
        # A set may be given by its name or by its code.
        codes = {plain(found["code"]): plain(found["name"]) for found in key["sets"]}
        named = {plain(value) for value in said_values(form)}
        return _against({codes.get(value, value) for value in named}, set(codes.values()))
    named = {value_said(value) for value in said_values(form)}
    return _against(named, {value_said(value) for value in key[kind]})


def _judged(question: Question, line: dict) -> dict:
    """An answer set against its question's true answer: why it is wrong, or None when it is
    right, and what else can be measured of it."""
    form, key = line["form"], question.key
    if form is None:
        stopped = line["stop_reason"]
        return {"why": NO_FORM.get(stopped, f"{NOT_WHOLE} ({stopped})")}
    said = said_kind(form)
    if key is None:
        return {"why": None if said == "out_of_scope" else "answered what has no answer to check"}
    if said == "out_of_scope":
        return {"why": "said it can't be answered"}
    if key["kind"] == "none":
        nothing = said == "none" or said_number(form) == 0
        return {"why": None if nothing else "answered where there is none"}
    if said == "none":
        return {"why": "said there is none"}
    if key["kind"] == "count":
        number = said_number(form)
        if number is None:
            return {"why": "gave no number"}
        off = number - key["count"]
        return {"why": f"off by {off:+,}" if off else None, "off": off}
    if key["kind"] == "card_text":
        right = key["card"]["id"] in line["reads"]
        return {"why": None if right else "not the card's text, letter for letter"}
    return _list(key, line)


def query_right(key: dict, found: dict | None) -> bool:
    """Whether the rows a query brought back are the true ones, however they were then worded. A
    list is right when a column holds just its cards or its values, a count when the only row gives
    it or the rows are that many cards, each once, and a rules text when the only row holds it."""
    if found is None:
        return False
    kind, columns = key["kind"], found["columns"]
    if kind == "none":
        only = [value for column in columns for value in column.get("values", [None])]
        return found["rows"] == 0 or (found["rows"] == 1 and set(only) <= {"0"})
    if kind == "count":
        said = [column.get("values", []) for column in columns] if found["rows"] == 1 else []
        listed = [column["different"] for column in columns if "cards" in column or many(column)]
        return [str(key["count"])] in said or key["count"] == found["rows"] in listed
    if kind == "card_text":
        return found["rows"] == 1 and key["card"]["id"] in found["reads"]
    if kind == "cards":
        true = sorted(card["id"] for card in key["cards"])
        return any(column.get("cards") == true for column in columns)
    held = [{plain(value) for value in column.get("values", [])} for column in columns]
    if kind == "sets":
        ways = [{plain(one[part]) for one in key["sets"]} for part in ("code", "name")]
    else:
        ways = [{plain(value) for value in key[kind]}]
    return any(way in held for way in ways)


def many(column: dict) -> bool:
    """Whether a column had more values than are kept, so that only their number is known."""
    return column["different"] > VALUES_KEPT


def _asked(line: dict) -> str:
    """How far the model got with its query."""
    query = line["query"]
    if query["found"] is None:
        return "never ran" if query["refused"] else "none written"
    return "ran on the second try" if query["refused"] else "ran first time"


def _query_right(question: Question, answers: dict[str, dict], keys: dict[str, dict]) -> bool:
    """A query that finds nothing is right only when its twin's query is right too."""
    right = query_right(question.key, answers[question.id]["query"]["found"])
    if question.twin is None or not right:
        return right
    twin = answers.get(question.twin)
    return twin is not None and query_right(keys[question.twin], twin["query"]["found"])


def score(questions: list[Question], lines: Iterable[dict], repeat: int = 1) -> list[dict]:
    """One row for each question one contender has answered, in the questions' order."""
    lines = [line for line in lines if line["repeat"] == repeat]
    answers = {line["question"]: line for line in lines if line["line"] == "answer"}
    spent: dict[str, list[dict]] = {}
    for line in lines:
        if line["line"] != "answer":
            spent.setdefault(line["question"], []).append(line)
    judged = {q.id: _judged(q, answers[q.id]) for q in questions if q.id in answers}
    keys = {question.id: question.key for question in questions}
    rows = []
    for question in questions:
        if question.id not in judged:
            continue
        line, found = answers[question.id], judged[question.id]
        form = line["form"]
        why = found["why"]
        measures = {name: value for name, value in found.items() if name != "why"}
        kind = (question.key or {}).get("kind")
        if kind in LISTED:
            # Whatever else was said in a list's place named none of the right ones.
            measures = dict.fromkeys(MEASURES, 0.0) | measures
        sure = form is not None and form["sure"] == "sure"
        row = {
            "id": question.id,
            "group": question.group,
            "right": why is None,
            "sure": sure,
            "sure_and_wrong": sure and why is not None,
        }
        if why is None and question.twin is not None:
            # An unanswered twin can't vouch for anything.
            twin = judged.get(question.twin)
            if twin is None or twin["why"] is not None:
                row["right"], why = False, TWIN
        if why:
            row["why"] = why
        row |= {name: round(value, 4) for name, value in measures.items()}
        if form is not None and form["answer"] == "list" and kind in ("cards", "none"):
            named = zip(form["items"], line["cards"], strict=True)
            invented = {plain(name) for name, card in named if not card} - NOTHING
            # A nought in a list where there is none is no name.
            row["invented"] = 0 if kind == "none" and found["why"] is None else len(invented)
        if form is not None and form["sources"]:
            labels = {passage["label"] for passage in line["handed"]}
            if line.get("filters") and line["filters"]["set"]:
                labels.add(MATCHES)
            if line.get("query") and line["query"]["found"]:
                labels.add(ROWS)
            # What holds no label is a source nobody was handed.
            cited = [
                label
                for source in form["sources"]
                for label in LABEL.findall(source.upper()) or [source]
            ]
            row["cited"] = len(cited)
            row["cited_unseen"] = sum(label not in labels for label in cited)
        if "query" in line:
            row["query"] = _asked(line)
            if question.key is not None:
                row["query_right"] = _query_right(question, answers, keys)
        calls = spent.get(question.id, [])
        row["cost"] = round(sum(call["cost"] for call in calls), 6)
        row["seconds"] = round(sum(call.get("seconds", 0.0) for call in calls), 2)
        rows.append(row)
    return rows


# The grid.


def share(rows: list[dict]) -> dict:
    """How many of these are right, with the 95% interval of the share."""
    right = sum(row["right"] for row in rows)
    low, high = wilson(right, len(rows))
    return {
        "questions": len(rows),
        "right": right,
        "share": round(right / len(rows), 4) if rows else None,
        "low": round(low, 4),
        "high": round(high, 4),
    }


def cell(rows: list[dict]) -> dict:
    """One type of question, for one contender."""
    found = share(rows)
    lists = [row for row in rows if "f1" in row]
    if lists:
        found["lists"] = len(lists)
        found |= {name: round(fmean(row[name] for row in lists), 4) for name in MEASURES}
    offs = [abs(row["off"]) for row in rows if "off" in row]
    if offs:
        found["numbers_given"] = len(offs)
        found["typically_off_by"] = median(offs)
    found["sure_and_wrong"] = sum(row["sure_and_wrong"] for row in rows)
    found["invented"] = sum(row.get("invented", 0) for row in rows)
    return found


def slow(values: list[float]) -> float:
    """The value that 95 in 100 are at or under."""
    return sorted(values)[max(0, -(-95 * len(values) // 100) - 1)]


def _answered_wrong(row: dict) -> bool:
    """Whether what was said was wrong, and not only that no whole answer came, or that the
    answer to its twin was wrong."""
    why = row.get("why", TWIN)
    return why != TWIN and why not in NO_FORM.values() and not why.startswith(NOT_WHOLE)


def _queries(rows: list[dict]) -> dict:
    """What became of the queries: how many ran, how many brought the true rows back, and how many
    of those were then answered wrong."""
    keyed = [row for row in rows if "query_right" in row]
    return {
        **{way: sum(row["query"] == way for row in rows) for way in WAYS},
        "questions_with_an_answer": len(keyed),
        "right": sum(row["query_right"] for row in keyed),
        "right_but_answered_wrong": sum(
            row["query_right"] and _answered_wrong(row) for row in keyed
        ),
        "wrong_but_answered_right": sum(row["right"] and not row["query_right"] for row in keyed),
    }


def grid(questions: list[Question], rows: list[dict]) -> dict:
    """One contender's column: each type of question, the paraphrases beside their originals, and
    what an answer costs in money and time. The types hold the template questions only."""
    by_id = {row["id"]: row for row in rows}
    originals = [by_id[q.id] for q in questions if not q.rewords]
    again = [q for q in questions if q.rewords]
    cited = [row for row in rows if "cited" in row]
    wrote = [row for row in rows if "query" in row]
    found = {"queries": _queries(wrote)} if wrote else {}
    return found | {
        "types": {
            group: cell([row for row in originals if row["group"] == group]) for group in GROUPS
        },
        "wording": {
            "originals": share([by_id[q.rewords] for q in again]),
            "paraphrases": share([by_id[q.id] for q in again]),
        },
        "said_it_cant_be_answered": sum(
            row.get("why") == "said it can't be answered" for row in rows
        ),
        "citations": {
            "answers_that_cite": len(cited),
            "labels": sum(row["cited"] for row in cited),
            "labels_never_handed_over": sum(row["cited_unseen"] for row in cited),
        },
        "cost": round(sum(row["cost"] for row in rows), 4),
        "cost_per_answer": round(fmean(row["cost"] for row in rows), 6),
        "seconds": {
            "typical": median(row["seconds"] for row in rows),
            "slow": slow([row["seconds"] for row in rows]),
        },
    }


# Setting one contender against another.


def compare(
    questions: list[Question], first: list[dict], second: list[dict], types=GROUPS[:-1]
) -> dict:
    """How much more often the second is right than the first, on the same template questions,
    with a 95% interval. Four fillings of one template rise and fall together, so whole templates
    are drawn again, not questions, and within each type, since the types are balanced by plan.
    A None template's score hangs on its twin's, so the two are drawn as one, among such pairs.
    Where there is no question to compare them on, there is nothing to say."""
    was = {row["id"]: row["right"] for row in first}
    now = {row["id"]: row["right"] for row in second}
    asked = [question for question in questions if not question.rewords and question.group in types]
    counted = len(asked)
    if not counted:
        return {}
    ahead: dict[str, int] = {}
    kinds: dict[str, set[str]] = {}
    for question in asked:
        # A question's id is its template's, a hyphen and its number.
        drawn_as = (question.twin or "").rpartition("-")[0] or question.template
        ahead[drawn_as] = ahead.get(drawn_as, 0) + now[question.id] - was[question.id]
        kinds.setdefault(drawn_as, set()).add(question.group)
    piles: dict[tuple[str, ...], list[int]] = {}
    for drawn_as, gain in ahead.items():
        piles.setdefault(tuple(sorted(kinds[drawn_as])), []).append(gain)
    draw = random.Random(SEED)
    drawn = sorted(
        sum(pile[int(draw.random() * len(pile))] for pile in piles.values() for _ in pile)
        for _ in range(DRAWS)
    )
    low, high = drawn[int(DRAWS * 0.025)], drawn[int(DRAWS * 0.975) - 1]
    return {
        "questions": counted,
        "difference": round(sum(ahead.values()) / counted, 4),
        "low": round(low / counted, 4),
        "high": round(high / counted, 4),
        "clear": low > 0 or high < 0,
    }


def reworded(questions: list[Question], rows: list[dict]) -> dict:
    """How much more often one contender is right on the paraphrases than on their originals."""
    right = {row["id"]: row for row in rows}
    pairs = [question for question in questions if question.rewords]
    alike = [replace(question, id=question.rewords, rewords=None) for question in pairs]
    first = [right[question.rewords] for question in pairs]
    second = [right[question.id] | {"id": question.rewords} for question in pairs]
    return compare(alike, first, second)


def _said(group: str) -> str:
    return group.replace("_", " ")


def result(questions: list[Question], files: dict[str, runs.RunFile]) -> dict:
    """The whole record of a run: the grid, the comparisons and every question's row."""
    rows = {letter: score(questions, file.lines) for letter, file in files.items()}
    compared = {
        (first, second, f" on {_said(group)} questions" if group else ""): compare(
            questions, rows[first], rows[second], (group,) if group else GROUPS[:-1]
        )
        for first, second, group in NAMED
        if first in rows and second in rows
    }
    if "D" in rows:
        compared["originals", "paraphrases", " on D"] = reworded(questions, rows["D"])
    return {
        "questions": len(questions),
        "contenders": {
            letter: {"replies": files[letter].path.name, "settings": files[letter].settings}
            | grid(questions, rows[letter])
            for letter in rows
        },
        "comparisons": {
            f"{first} against {second}{where}": gap
            for (first, second, where), gap in compared.items()
            if gap
        },
        "answers": rows,
    }
