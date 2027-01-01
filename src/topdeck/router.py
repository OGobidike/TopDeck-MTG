"""The fifth card of version 2: contender E, the planner, on the 32 open questions, three times
each, beside contender D asked once and contender D asked twice.

D finds other cards each time it is asked, and two of its lists joined hold more of the right ones
than either alone. A plan of several steps looks several times too. So E has to be set beside two
of D's answers as well as beside one: only what it gains on two comes from the planning.

The bars are set here, before the run, and they decide one thing: whether what E is told gets the
one change that may be logged for it. All 32 questions are open, so nothing here proves one
contender better than another.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from statistics import fmean

from topdeck import baseline, contenders, fresh, runs, scales
from topdeck.contest import Question

RUN = "router"
LIMIT = 2.50  # US dollars, for the whole card. The cap over every run holds as well
RESULTS = Path("results/v2-router.json")
MARKS = Path("results/v2-router-marks.json")
SHEETS = Path("marking/v2-router")  # not in the repo, since a sheet holds rules text
OLDER = ("D", "E")  # who is asked version 1's questions of the tuning side in this card
TWICE = "D twice"
# Which of D's three answers are joined: each comes first once, and second once.
PAIRS = ((1, 2), (2, 3), (3, 1))

# E is ready as it stands with at least this many of the 20 rulings right on average, where D has
# 18, and with at least this F1 on the 12 others, halfway between D once and D twice.
LEAST_RULINGS = 17
LEAST_F1 = 0.76


def limited(folder: Path, checked: set[str], cap: float) -> tuple[float, float]:
    """The most that may be spent in all before this card stops, and what it has spent itself:
    everything that E was asked, and what D was asked of the older questions since its check.
    `checked` are the questions of that check, which card 1 and the mend have paid for."""
    own = 0.0
    for run in (RUN, "tuning"):
        for path in folder.glob(f"v2-{run}-*.jsonl"):
            paid = checked if path.name.startswith("v2-tuning-D-") else ()
            lines = [line for line in runs.read_lines(path) if line.get("question") not in paid]
            own += runs.spent_in(lines)
    return min(cap, runs.spent_so_far(folder) - own + LIMIT), own


# The marks.


def to_mark(fresh_record: dict, marks: dict, lines: Iterable[dict]) -> dict[str, list[str]]:
    """The cards on the sheets: every one E named that has no mark yet and, for each question, as
    many that have one. A question with no new card has no sheet."""
    marked = {(one["id"], card["id"]) for one in marks["questions"] for card in one["cards"]}
    named = baseline.brought(fresh_record, lines)
    every = {(question, card) for question, cards in named.items() for card in cards} | marked
    in_order = sorted(every, key=lambda one: (one[0], fresh.rank("sheet", *one)))
    found: dict[str, list[str]] = {}
    for question, card in baseline.unmarked(in_order, marked):
        found.setdefault(question, []).append(card)
    return found


# D asked twice.


def joined(first: dict, second: dict) -> dict:
    """Two lists that answer one question, as one: every card that either of them names, once. An
    answer that names no card adds nothing. Where neither names one, the first stands."""
    naming = [line for line in (first, second) if baseline.named(line)]
    if len(naming) < 2:
        return naming[0] if naming else first
    said: dict[str, tuple[str, str | None]] = {}
    for line in naming:
        names = contenders.names_in(line["form"])
        for name, card in zip(names, line["cards"], strict=True):
            said.setdefault(card or contenders.plain(name), (name, card))
    form = first["form"] | {
        "answer": "list",
        "items": [name for name, _ in said.values()],
        "text": "",
        "sources": [],  # a label means something else in each
    }
    return first | {"form": form, "cards": [card for _, card in said.values()]}


def twice(asked: list[Question], lines: list[dict]) -> list[dict]:
    """D's answers as if it had been asked everything twice: its lists joined and, on a question
    whose answer is no list of cards, the first of the two. Both are paid for either way."""
    answers = {(line["question"], line["repeat"]): line for line in baseline.answers(lines)}
    found = []
    for number, pair in enumerate(PAIRS, start=1):
        for question in asked:
            first, second = (answers[question.id, repeat] for repeat in pair)
            stands = joined(first, second) if question.group in baseline.MARKED else first
            found.append(stands | {"repeat": number})
        found += [
            line | {"repeat": number}
            for line in lines
            if line["line"] != "answer" and line["repeat"] in pair
        ]
    return found


# What E planned.


def plans(asked: list[Question], lines: Iterable[dict]) -> dict[str, dict]:
    """For each kind of question, which routes E's steps took, one after another, and what became of
    the queries among them. Nothing hangs on it: no route is the right one by itself."""
    kinds = {question.id: question.group for question in asked}
    found = {}
    made = [(kinds[line["question"]], line["plan"]) for line in baseline.answers(lines)]
    for kind in dict.fromkeys(kinds.values()):
        those = [plan for about, plan in made if about == kind]
        steps = [step for plan in those for step in plan["steps"]]
        routes = Counter(step["route"] for step in steps)
        taken = Counter(", ".join(step["route"] for step in plan["steps"]) for plan in those)
        ways = Counter(scales._asked(step) for step in steps if "query" in step)
        found[kind] = {
            "plans": len(those),
            "sent_back": sum(bool(plan["refused"]) for plan in those),
            "routes": {route: routes[route] for route in contenders.ROUTES},
            "in_order": dict(sorted(taken.items(), key=lambda one: (-one[1], one[0]))),
            "queries": {way: ways[way] for way in scales.WAYS},
        }
    return found


# The scores.


def by_question(rounds: list[list[dict]]) -> dict[str, float]:
    """The F1 on each question that is marked, as the average of its rounds."""
    found: dict[str, list[float]] = {}
    for rows in rounds:
        for row in rows:
            if row["group"] in baseline.MARKED:
                found.setdefault(row["id"], []).append(row["f1"])
    return {question: fmean(scores) for question, scores in found.items()}


def without_each(scores: dict[str, float]) -> dict[str, float]:
    """What the average would be without each question, since one of twelve can move it far."""
    return {
        question: round(fmean(one for other, one in scores.items() if other != question), 4)
        for question in scores
    }


def bars(right: float, f1: float, rulings: int) -> dict[str, bool]:
    return {
        f"E has at least {LEAST_RULINGS} of the {rulings} rulings right on average": (
            right >= LEAST_RULINGS
        ),
        f"its F1 on Meaning and Mixed is at least {LEAST_F1:.2f}": f1 >= LEAST_F1,
    }


def result(
    fresh_record: dict, files: dict[str, runs.RunFile], agreed_record: dict, marks: dict
) -> dict:
    """The record of the card: E beside D asked once and D asked twice, all against the same cards,
    what E planned, and whether its wording stands."""
    agreed = agreed_record["questions"]
    asked = baseline.keyed(baseline.questions(fresh_record), marks)
    entries = marks["questions"]
    said = {
        "E": (files["E"], files["E"].lines),
        "D": (files["D"], files["D"].lines),
        TWICE: (files["D"], twice(asked, files["D"].lines)),
    }
    rounds = {
        name: [scales.score(asked, lines, repeat) for repeat in baseline.ROUNDS]
        for name, (_, lines) in said.items()
    }
    columns = {
        name: baseline.column(file, lines, rounds[name], agreed)
        for name, (file, lines) in said.items()
    }
    scores = {name: by_question(rows) for name, rows in rounds.items()}
    met = bars(
        fmean(columns["E"]["ruling"]["right_by_round"]),
        fmean(scores["E"].values()),
        columns["E"]["ruling"]["questions"],
    )
    return {
        "rounds": len(baseline.ROUNDS),
        "questions": dict(Counter(question.group for question in asked)),
        "agreed_cards": sum(len(sides["count"]) for sides in agreed.values()),
        "contenders": columns,
        "marks": {
            "cards": sum(len(entry["cards"]) for entry in entries),
            "count": sum(len(baseline.counting(entry)) for entry in entries),
            "marked_twice": {
                name: marks["marked_twice"][name] for name in ("cards", "cards_the_same")
            },
        },
        # D twice has two answers' room for its lists, and E has one's. So this is told too.
        "cut_off": {
            name: sum(line["stop_reason"] == "max_tokens" for line in baseline.answers(file.lines))
            for name, file in files.items()
        },
        "plans": plans(asked, files["E"].lines),
        "f1_by_question": {
            question: {name: round(those[question], 4) for name, those in scores.items()}
            for question in scores["E"]
        },
        "f1_without_each": {
            question: {name: without_each(those)[question] for name, those in scores.items()}
            for question in scores["E"]
        },
        "bars": met,
        "ready_as_it_stands": all(met.values()),
        "answers": rounds,
    }
