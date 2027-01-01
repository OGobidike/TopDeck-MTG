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
from topdeck.contenders import MATCHES, ROWS, VALUES_KEPT, names_in, plain, words_hash
from topdeck.contest import GROUPS, Question

SEED = "topdeck-contest-2026-12-25"
DRAWS = 10_000
# The comparisons the blueprint names that version 1's contenders can settle. No other gap is a
# verdict. D with E only describes the older questions: version 2's verdict is on its sealed ones.
NAMED = (("B", "C", None), ("C", "D", None), ("C", "D", "multi_step"), ("D", "E", None))
# What a list or a text can hold and still name nothing.
NOTHING = {"", "none", "nothing", "no card", "no cards", "no matching cards", "0 cards"}
NOTHING |= {plain("N/A"), "na"}
# How a source is cited, whatever stands around it but the apostrophe of "I'm". The rows and the
# matches of a step of contender E's plan have the step's number in their label.
LABEL = re.compile(r"(?<![A-Z]['\u2019])\b(?:S[0-9]+|[MQ][0-9]*)\b")
LISTED = ("cards", "values", "artists", "sets", "pairs")
# The keys a query's rows can be held against. The others are settled by the wording or by hand.
QUERIED = ("cards", "values", "artists", "sets", "count", "none", "card_text")
MEASURES = ("precision", "recall", "f1")
WAYS = ("ran first time", "ran on the second try", "never ran", "none written")
BY_HAND = "answered, and waits for its source to be checked by hand"
UNCITED = "cites no text that settles it"
SAID_CANT = "said it can't be answered"
SAID_NONE = "said there is none"
ANSWERED_NONE = "answered where there is none"
ANSWERED_ANYWAY = "answered what has no answer to check"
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


def _yes_or_no(form: dict) -> str | None:
    """The yes or the no an answer opens with, whatever it goes on to say."""
    opens = re.match(r"(yes|no)\b", plain((said_values(form) or [""])[0]))
    return opens and opens[1]


def _pairs(key: dict, form: dict) -> dict:
    """Two cards that go together, or a card and its keyword. What an item holds of the true
    names is what it says, in whatever order and with whatever words between them, so one item can
    name a card once and several of its keywords. An item with no such pair in it is a wrong one.
    Nothing else in an item is read, so a false name beside a true pair goes unseen."""
    firsts, seconds = ({plain(name): name for name in side} for side in key["sides"])
    alike = key["sides"][0] == key["sides"][1]
    named = set()
    for item in "\n".join(said_values(form)).split("\n"):
        if not (words := plain(item)):
            continue
        first, second = (
            {
                name
                for said, name in side.items()
                if re.search(rf"(?<!\w){re.escape(said)}(?!\w)", words)
            }
            for side in (firsts, seconds)
        )
        if alike:
            held = {tuple(sorted(first))} if len(first) == 2 else set()
        else:
            held = {(one, other) for one in first for other in second}
        named |= held or {(words,)}
    true = {tuple(sorted(pair)) if alike else tuple(pair) for pair in key["pairs"]}
    return _against(named, true)


def labels(form: dict) -> list[str]:
    """Every label an answer cites. What holds no label is a source nobody was handed, and an
    empty text names no source at all."""
    return [
        label
        for source in form["sources"]
        if source.strip()
        for label in LABEL.findall(source.upper()) or [source]
    ]


def _cites(part: dict, line: dict) -> bool:
    """Whether an answer cites a text that settles this part of a ruling question: one of its
    rulings, on whichever card it stands, or the rules text of one of its cards. The rows of a
    query are one source, so citing them cites every text in them, and no text of another query."""
    cited = set(labels(line["form"]))
    rulings = {ruling["sha256"] for ruling in part["rulings"]}
    texts = {text["card_id"]: text["sha256"] for text in part["texts"]}
    for passage in line["handed"]:
        if passage["label"] in cited and (
            passage.get("sha256") in rulings
            or (passage["kind"] == "card" and passage["card"] in texts)
        ):
            return True
    held = {
        digest
        for label, found in _rows_handed(line).items()
        if label in cited
        for column in found["columns"]
        for digest in column.get("sha256") or map(words_hash, column.get("values", []))
    }
    return not held.isdisjoint(rulings | set(texts.values()))


def _steps(line: dict) -> list[dict]:
    """The steps of contender E's plan, as they were carried out. The others have none."""
    return (line.get("plan") or {}).get("steps", [])


def _rows_handed(line: dict) -> dict[str, dict]:
    """What is kept of the rows an answer was handed, by their label."""
    asked = [(ROWS, line.get("query"))]
    asked += [(step["label"], step["query"]) for step in _steps(line) if "query" in step]
    return {label: query["found"] for label, query in asked if query and query["found"]}


def _labels_handed(line: dict) -> set[str]:
    """Every label an answer was handed."""
    asked = [(MATCHES, line.get("filters"))]
    asked += [(step["label"], step["filters"]) for step in _steps(line) if "filters" in step]
    matches = {label for label, wanted in asked if wanted and wanted["set"]}
    return {passage["label"] for passage in line["handed"]} | matches | _rows_handed(line).keys()


def _ruling(question: Question, line: dict) -> dict:
    """The answer must be right, and each part of the key cited. Where the key is no yes, no or
    number, the citations are the answer."""
    key = question.key
    found = {"why": None}
    if key["answer"]["kind"] != "cited":
        found = _judged(replace(question, key=key["answer"]), line)
    parts = [_cites(part, line) for part in key["parts"]]
    measures = {"parts": len(parts), "parts_cited": sum(parts)}
    if key["answer"]["kind"] != "cited":
        measures["answer_right"] = int(found["why"] is None)
    return {"why": found["why"] or (None if all(parts) else UNCITED)} | measures


def _judged(question: Question, line: dict) -> dict:
    """An answer set against its question's true answer: why it is wrong, or None when it is
    right, and what else can be measured of it."""
    form, key = line["form"], question.key
    if form is None:
        stopped = line["stop_reason"]
        return {"why": NO_FORM.get(stopped, f"{NOT_WHOLE} ({stopped})")}
    said = said_kind(form)
    if key is None:
        return {"why": None if said == "out_of_scope" else ANSWERED_ANYWAY}
    if key["kind"] == "by hand":
        return {"why": None if said == "out_of_scope" else BY_HAND}
    if said == "out_of_scope":
        return {"why": SAID_CANT}
    if key["kind"] == "ruling":
        return _ruling(question, line)
    if key["kind"] == "none":
        nothing = said == "none" or said_number(form) == 0
        return {"why": None if nothing else ANSWERED_NONE}
    if said == "none":
        return {"why": SAID_NONE}
    if key["kind"] == "count":
        number = said_number(form)
        if number is None:
            return {"why": "gave no number"}
        off = number - key["count"]
        return {"why": f"off by {off:+,}" if off else None, "off": off}
    if key["kind"] == "card_text":
        right = key["card"]["id"] in line["reads"]
        return {"why": None if right else "not the card's text, letter for letter"}
    if key["kind"] == "card_texts":
        missing = {card["id"] for card in key["cards"]} - set(line["holds"])
        return {"why": "not the text of both cards, letter for letter" if missing else None}
    if key["kind"] == "yes_or_no":
        opens = _yes_or_no(form)
        wrong = f"said {opens}" if opens else "gave no yes or no"
        return {"why": None if opens == key["answer"] else wrong}
    if key["kind"] == "pairs":
        return _pairs(key, form)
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
    """How far the model got with its query. One that ran and was then refused, for its size or its
    time, brought nothing back, so it counts among those that never ran."""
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
            "sure_and_wrong": sure and why not in (None, BY_HAND),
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
        if form is not None and (cited := labels(form)):
            seen = _labels_handed(line)
            row["cited"] = len(cited)
            row["cited_unseen"] = sum(label not in seen for label in cited)
        if "query" in line:
            row["query"] = _asked(line)
            if kind in QUERIED:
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
    answered = [row["answer_right"] for row in rows if "answer_right" in row]
    if answered:
        found["yes_no_or_number"] = len(answered)
        found["yes_no_or_number_right"] = sum(answered)
    by_hand = sum(row.get("why") == BY_HAND for row in rows)
    if by_hand:
        found["to_check_by_hand"] = by_hand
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


def grid(questions: list[Question], rows: list[dict], groups: tuple[str, ...] = GROUPS) -> dict:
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
            group: cell([row for row in originals if row["group"] == group]) for group in groups
        },
        "wording": {
            "originals": share([by_id[q.rewords] for q in again]),
            "paraphrases": share([by_id[q.id] for q in again]),
        },
        "said_it_cant_be_answered": sum(row.get("why") == SAID_CANT for row in rows),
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


def by_reach(
    questions: list[Question], rows: dict[str, list[dict]], left_out: set[str]
) -> dict[str, dict]:
    """The template questions in two parts: those about something contender C's filters leave out,
    and the rest. It describes where a gap comes from, and settles nothing."""
    asked = [question for question in questions if question.template and not question.rewords]
    found = {}
    for name, inside in (("left_out", True), ("the_rest", False)):
        part = [question for question in asked if (question.template in left_out) is inside]
        ids = {question.id for question in part}
        found[name] = {
            "right": {
                letter: share([row for row in kept if row["id"] in ids])
                for letter, kept in rows.items()
            },
            "C against D": compare(part, rows["C"], rows["D"]) if {"C", "D"} <= set(rows) else {},
        }
    return found


def reworded(questions: list[Question], rows: list[dict]) -> dict:
    """How much more often one contender is right on the paraphrases than on their originals."""
    right = {row["id"]: row for row in rows}
    pairs = [question for question in questions if question.rewords]
    alike = [replace(question, id=question.rewords, rewords=None) for question in pairs]
    first = [right[question.rewords] for question in pairs]
    second = [right[question.id] | {"id": question.rewords} for question in pairs]
    return compare(alike, first, second)


def wobble(questions: list[Question], lines: list[dict], repeats: tuple[int, ...]) -> dict:
    """How far one contender's answers move by themselves: the same questions, asked several times
    with nothing changed. Each answer is judged alone, whatever became of its twin."""
    alone = [replace(question, twin=None) for question in questions]
    asked = [[row["right"] for row in score(alone, lines, repeat)] for repeat in repeats]
    if any(len(right) != len(questions) for right in asked):
        raise ValueError("a question was not asked every time")
    moved = sum(len(set(times)) > 1 for times in zip(*asked, strict=True))
    return {"questions": len(questions), "right": [sum(right) for right in asked], "moved": moved}


def _said(group: str) -> str:
    return group.replace("_", " ")


def result(questions: list[Question], files: dict[str, runs.RunFile]) -> dict:
    """The whole record of a run: the grid, the comparisons and every question's row."""
    rows = {letter: score(questions, file.lines) for letter, file in files.items()}
    return {
        "questions": len(questions),
        "contenders": {
            letter: {"replies": files[letter].path.name, "settings": files[letter].settings}
            | grid(questions, rows[letter])
            for letter in rows
        },
        "comparisons": comparisons(questions, rows),
        "answers": rows,
    }


def comparisons(questions: list[Question], rows: dict[str, list[dict]]) -> dict:
    """The named comparisons these rows can settle, on the template questions only."""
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
        f"{first} against {second}{where}": gap
        for (first, second, where), gap in compared.items()
        if gap
    }
