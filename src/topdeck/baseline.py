"""The third card of version 2: contenders A to D on the 32 open questions of the new kinds, three
times each, before anything more is built.

A query or a ruling settles 20 of them, and code scores those. The other 12, on what cards mean or
do, have a written rule of what counts. Every card a contender names for one of them is marked by
that rule, once, by a Claude session that isn't told who named it. From the marks code works out
each answer's precision, recall and F1.

The marks can only be as complete as what the contenders brought. So there is a second look that
doesn't hang on them: the 48 cards that the two helpers who made the questions had both marked as
counting, four to a question, each a close call.

What would call for links pulled out of rules text is set here, before the run, in `bars`. All 32
questions are open, so nothing here proves one contender better than another.

The first run showed a fault in what D is told, so D alone is asked once more, under new wording.
The first result stays on record as it was. The retry has marks and a record of its own: cards that
nobody had named before are marked beside some that were, and D is scored before and after against
the same cards.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import replace
from pathlib import Path
from statistics import fmean

import pgparse
import psycopg

from topdeck import contenders, contest, final, fresh, graph, runs, scales, search
from topdeck.contest import Question

RUN = "baseline"
ROUNDS = (1, 2, 3)
LIMIT = 1.00  # US dollars, for this run alone. The cap over every run holds as well
RESULTS = Path("results/v2-baseline.json")
MARKS = Path("results/v2-baseline-marks.json")
AGREED = Path("results/v2-agreed.json")
SHEETS = Path("marking/v2-baseline")  # not in the repo, since a sheet holds rules text
RETRY = Path("results/v2-retry.json")
RETRY_MARKS = Path("results/v2-retry-marks.json")
RETRY_SHEETS = Path("marking/v2-retry")
AGAIN = "D again"  # contender D under its new wording, beside the four of the first run
MARKED = ("meaning", "mixed")
QUERIES = "queries"  # the sheet for D's queries

# Links are worth building when D scores under this on the 12, or misses a quarter of the 48 ...
UNDER = 0.75
LEAST_AGREED = 36
# ... and when at least this share of what it missed or got wrong lies in reading the rules text.
LEAST_READING = 0.5
# D had 16, 16 and 17 of the 20 on rulings right. New wording that brings the average under this
# isn't kept, whatever it does for the others.
LEAST_RULINGS = 15
# And in how many of 100 the two lots of marks have to agree on a card that is in both.
LEAST_ALIKE = 90

HOW = (
    "Mark every card y if what stands after Right counts it and nothing after Wrong rules it out, "
    "and n if not. Go by the card's own words and this rule alone. Where the question also asks "
    "for a fact, such as a colour or a power, leave that aside: code checks it."
)
HOW_QUERIES = (
    "Each query was written to answer the question beside it, and the rule says which cards count. "
    "A query can choose cards by the words of their rules text, and by other things, such as a "
    "type, a colour, a number, a set, a keyword, an official ruling or a community tag. Look at "
    "those other things alone. Mark the query n if any of them could leave out a card that counts, "
    "and y if none could. Where the question asks for a fact as well, only the cards that have it "
    "count, and the query under proved_by finds every one of those. Leave aside what the query "
    "looks for in the rules text, a LIMIT on the whole of it, and any card it lets through "
    "wrongly. A LIMIT further in, which cuts a list before the last step, is one of the other "
    "things."
)
YES_OR_NO = {"y": True, "n": False}

# Why D missed a card that counts, or named one that doesn't.
OTHER_WORDS = "its query looked for other words"
PASSED_OVER = "its query brought the card, and it passed it over"
MISTAKEN = "it named a card from its rows that the rule doesn't count"
WRONG_FACT = "it named a card without the fact"
NOT_ITS_WORDS = "its query chose by something else than the rules text"
FROM_MEMORY = "it named a card that wasn't in its rows"
WRONG_NAME = "a name no card bears"
CUT_SHORT = "a list cut short"
NO_ROWS = "it had no rows with cards in them"
NO_LIST = "it gave no list of cards"
READING = (OTHER_WORDS, PASSED_OVER, MISTAKEN)
CAUSES = (
    *READING,
    WRONG_FACT,
    NOT_ITS_WORDS,
    FROM_MEMORY,
    WRONG_NAME,
    CUT_SHORT,
    NO_ROWS,
    NO_LIST,
)
WORDS = "rules_text"  # the column that holds what is printed on a card, wherever it stands

OTHER_QUESTIONS = "the questions that are marked are not the ones on record"

# In the place of a true set with nothing in it, so that whatever was named scores nought.
NOTHING_COUNTS = {"id": "no card that was named counts", "name": ""}


def questions(fresh_record: dict) -> list[Question]:
    """The 32, in the order they are asked. Those that are marked have no key before the marks."""
    return contest.in_order(
        [
            Question(one["id"], one["text"], one["kind"], one["split"], _key(one))
            for one in fresh_record["tuning"]
        ]
    )


def _key(one: dict) -> dict | None:
    if one["kind"] in MARKED:
        return None
    return {"kind": "ruling", "answer": final._plain_kind(one["answer"]), "parts": one["parts"]}


def limited(folder: Path, run: str, cap: float) -> tuple[float, float]:
    """The most that may be spent in all before this run stops, and what it has spent itself."""
    own = sum(runs.spent_in(runs.read_lines(path)) for path in folder.glob(f"{run}-*.jsonl"))
    return min(cap, runs.spent_so_far(folder) - own + LIMIT), own


# What was named, and the sheets it is marked on.


def answers(lines: Iterable[dict]) -> list[dict]:
    return [line for line in lines if line["line"] == "answer"]


def named(line: dict) -> set[str]:
    """The cards an answer names, by id. A name that no card bears isn't among them."""
    form = line["form"]
    if form is None or scales.said_kind(form) not in ("list", "text"):
        return set()
    return {card for card in line["cards"] if card}


def brought(fresh_record: dict, lines: Iterable[dict]) -> dict[str, list[str]]:
    """Every card that was named for each question that is marked, whoever named it and however
    often, once each. The order is a hash's, so it says nothing of who named what."""
    found = {one["id"]: set() for one in fresh_record["tuning"] if one["kind"] in MARKED}
    for line in answers(lines):
        if line["question"] in found:
            found[line["question"]] |= named(line)
    return {
        question: sorted(cards, key=lambda card: fresh.rank("sheet", question, card))
        for question, cards in sorted(found.items())
    }


def ran(line: dict) -> str | None:
    """The query whose rows D had before it answered."""
    query = line["query"]
    return query["written"][-1] if query["found"] is not None else None


def its_queries(fresh_record: dict, lines: Iterable[dict]) -> list[tuple[str, str]]:
    """Every query D had rows from on a question that is marked, once each, with its question."""
    marked = {one["id"] for one in fresh_record["tuning"] if one["kind"] in MARKED}
    found = {
        (line["question"], ran(line))
        for line in answers(lines)
        if line["question"] in marked and ran(line) is not None
    }
    return sorted(found, key=lambda one: fresh.rank("sheet", *one))


def unmarked(every: list[tuple[str, str]], before: set[tuple[str, str]]) -> list[tuple[str, str]]:
    """What a second lot of sheets holds, as pairs of a question and a card or a query: all that
    isn't marked yet and, for each question, as many that are, chosen by a hash. So nothing on a
    sheet shows which are new, and the ones marked twice show how steady the marks are."""
    found = []
    for question in dict.fromkeys(question for question, _ in every):
        those = [one for one in every if one[0] == question]
        new = [one for one in those if one not in before]
        old = sorted(before.intersection(those), key=lambda one: fresh.rank("again", *one))
        found += [one for one in those if one in new or one in old[: len(new)]]
    return found


def to_mark(
    fresh_record: dict, files: dict[str, runs.RunFile], again: runs.RunFile
) -> tuple[dict[str, list[str]], list[tuple[str, str]]]:
    """The cards and the queries on the retry's sheets. A question with no new card has none."""
    first = [line for file in files.values() for line in file.lines]
    before, every = brought(fresh_record, first), brought(fresh_record, first + again.lines)
    cards: dict[str, list[str]] = {}
    for question, card in unmarked(_pairs(every), set(_pairs(before))):
        cards.setdefault(question, []).append(card)
    asks = its_queries(fresh_record, files["D"].lines + again.lines)
    queries = set(unmarked(asks, set(its_queries(fresh_record, files["D"].lines))))
    return cards, [one for one in asks if one in queries]


def _pairs(cards: dict[str, list[str]]) -> list[tuple[str, str]]:
    return [(question, card) for question, those in cards.items() for card in those]


def look_up(
    connection: psycopg.Connection,
    fresh_record: dict,
    cards: dict[str, list[str]],
    schema: str = graph.SCHEMA,
) -> tuple[dict[str, str], dict[str, str], dict[str, set[str]]]:
    """What the graph says of the cards on the sheets: each one's name, its own text as the search
    holds it, and for each question that asks for a fact, every card that has it."""
    texts = {
        passage.card_id: passage.text
        for passage in search.read_passages(connection, schema)
        if passage.kind == "card"
    }
    with connection.transaction(force_rollback=True), connection.cursor() as cursor:
        run = fresh.read_only(connection, cursor, schema)
        facts = {
            one["id"]: {str(row[0]) for row in run(one["id"], one["query"], shared=one["shared"])}
            for one in fresh_record["tuning"]
            if one["kind"] == "mixed"
        }
        every = sorted({card for those in cards.values() for card in those})
        names = dict(
            cursor.execute(
                "SELECT card_id::text, name FROM cards WHERE card_id = ANY(%s::uuid[])", (every,)
            ).fetchall()
        )
    return names, texts, facts


def sheets(
    fresh_record: dict,
    cards: dict[str, list[str]],
    queries: list[tuple[str, str]],
    texts: Mapping[str, str],
) -> dict[str, dict]:
    """One sheet for each question that is marked, and one for D's queries, with every mark still
    to give. Nothing on them says which contender a card came from."""
    asked = {one["id"]: one for one in fresh_record["tuning"]}
    found = {
        question: {
            "question": asked[question]["text"],
            "rule": asked[question]["rule"],
            "how": HOW,
            "rows": [
                {"row": row, "card": texts[card], "mark": ""} for row, card in enumerate(those, 1)
            ],
        }
        for question, those in cards.items()
    }
    found[QUERIES] = {
        "how": HOW_QUERIES,
        "rows": [
            {"row": row, "question": asked[question]["text"], "rule": asked[question]["rule"]}
            | ({"proved_by": asked[question]["query"]} if "query" in asked[question] else {})
            | {"query": query, "mark": ""}
            for row, (question, query) in enumerate(queries, 1)
        ],
    }
    return found


def blank(sheet: dict) -> dict:
    """A sheet with its marks taken off."""
    return sheet | {"rows": [row | {"mark": ""} for row in sheet["rows"]]}


def has_marks(sheet: dict | None) -> bool:
    """Whether anything stands where the marks go. A sheet that can't be told is left alone too."""
    try:
        return any(row["mark"] != "" for row in sheet["rows"])
    except (KeyError, TypeError):
        return True


def marks_on(name: str, sheet: dict, now: dict) -> list[bool]:
    """The marks of one sheet, in its rows' order. It must be the very sheet that would be written
    now, but for the marks: a mark made on other words is no mark on these."""
    try:
        same = blank(sheet) == now
    except (KeyError, TypeError, AttributeError):
        same = False
    if not same:
        raise ValueError(
            f"{name}: this isn't the sheet as it would be written now, so its marks may be on "
            "other words. Move it aside, write it again and mark it again"
        )
    given = []
    for row in sheet["rows"]:
        mark = row.get("mark")
        if mark not in tuple(YES_OR_NO):  # a tuple, since a mark could be anything
            raise ValueError(f"{name}: row {row['row']} is marked {mark!r}, not y or n")
        given.append(YES_OR_NO[mark])
    return given


# The marks on record.


def made_under(one: dict) -> str:
    """One SHA-256 over what a question's marks were made by: its words and its rule."""
    return contenders.words_hash(f"{one['text']}\n{one['rule']}")


def recorded(
    fresh_record: dict,
    cards: dict[str, list[str]],
    marks: dict[str, list[bool]],
    names: Mapping[str, str],
    facts: dict[str, set[str]],
) -> list[dict]:
    """Each question's cards with their marks and, where the question asks for a fact, whether the
    graph says they have it."""
    asked = {one["id"]: one for one in fresh_record["tuning"]}
    return [
        {
            "id": question,
            "made_under": made_under(asked[question]),
            "cards": [
                {"id": card, "name": names[card], "mark": "y" if mark else "n"}
                | ({"fact": card in facts[question]} if question in facts else {})
                for card, mark in zip(those, marks[question], strict=True)
            ],
        }
        for question, those in cards.items()
    ]


def counting(entry: dict) -> set[str]:
    """The cards of one question that count: marked so, and with the fact it asks for."""
    return {card["id"] for card in entry["cards"] if card["mark"] == "y" and card.get("fact", True)}


def known(entry: dict, agreed: dict) -> set[str]:
    """Every card known to count for a question: by the marks, or by both helpers where the
    marks have no say, because no contender named it."""
    marked = {card["id"] for card in entry["cards"]}
    return counting(entry) | ({card["id"] for card in agreed["count"]} - marked)


def _parts(part: dict | list) -> Iterable[dict | list]:
    """Every part of a parsed query, however deep it lies."""
    yield part
    for one in part.values() if isinstance(part, dict) else part:
        if isinstance(one, dict | list):
            yield from _parts(one)


def reads_the_words(query: str, back: dict) -> bool:
    """Whether a query looks into the rules text or brings it back, so that D chose with it in
    view. A ruling isn't rules text. What a star stood for is told by the columns that came."""
    asked = [part["ColumnRef"] for part in _parts(pgparse.parse(query)) if "ColumnRef" in part]
    names = {column["fields"][-1].get("String", {}).get("sval") for column in asked}
    return WORDS in names.union(column["name"] for column in back["columns"])


def at_its_limit(query: str, rows: int) -> bool:
    """Whether a query brought back as many rows as a LIMIT of its own let it, so more may have
    been cut off. A limit that isn't a plain number can't be read here, and counts as reached."""
    for part in _parts(pgparse.parse(query)):
        if "limitCount" in part:
            limit = part["limitCount"].get("A_Const", {})
            plain = "ival" in limit and part["limitOption"] == "LIMIT_OPTION_COUNT"
            if limit["ival"].get("ival", 0) == rows if plain else "isnull" not in limit:
                return True
    return False


def problems(
    fresh_record: dict, files: dict[str, runs.RunFile], agreed: dict, marks: dict
) -> list[str]:
    """Where the marks on record aren't the ones these answers need."""
    cards = brought(fresh_record, [line for file in files.values() for line in file.lines])
    if set(agreed["questions"]) != set(cards):
        return [OTHER_QUESTIONS]
    return unfit(fresh_record, cards, its_queries(fresh_record, files["D"].lines), marks)


def unfit(
    fresh_record: dict,
    cards: dict[str, list[str]],
    asks: list[tuple[str, str]],
    marks: dict,
) -> list[str]:
    """Where the marks on record aren't those of these cards and these queries."""
    asked = {one["id"]: one for one in fresh_record["tuning"]}
    on_record = {entry["id"]: entry for entry in marks["questions"]}
    if set(on_record) != set(cards):
        return [OTHER_QUESTIONS]
    found = []
    for question, those in cards.items():
        entry = on_record[question]
        if entry["made_under"] != made_under(asked[question]):
            found.append(f"{question}: its marks were made under another question or rule")
        if [card["id"] for card in entry["cards"]] != those:
            found.append(f"{question}: the cards with marks are not the ones the answers name")
        if any(card["mark"] not in tuple(YES_OR_NO) for card in entry["cards"]):
            found.append(f"{question}: a card has no mark")
    if [(one["question"], one["query"]) for one in marks["queries"]] != [
        (question, contenders.words_hash(query)) for question, query in asks
    ]:
        found.append("the queries with marks are not the ones D had rows from")
    if any(one["mark"] not in tuple(YES_OR_NO) for one in marks["queries"]):
        found.append("a query has no mark")
    return found


# The scores.


def keyed(asked: list[Question], marks: dict) -> list[Question]:
    """The questions with their keys: for those that were marked, the cards that count."""
    keys = {}
    for entry in marks["questions"]:
        those = counting(entry)
        cards = [{"id": c["id"], "name": c["name"]} for c in entry["cards"] if c["id"] in those]
        keys[entry["id"]] = {"kind": "cards", "cards": cards or [NOTHING_COUNTS]}
    return [replace(q, key=keys[q.id]) if q.group in MARKED else q for q in asked]


def causes(line: dict, entry: dict, agreed: dict, by_its_words: bool = True) -> Counter:
    """Why each card that D missed was missed, and why each it named wrongly was named, for one
    answer. `by_its_words` is the mark on its query: that nothing but what it looks for in the
    rules text could have left a card out. Where a cause that is a matter of reading and one that
    isn't both fit a card, it goes under the one that isn't."""
    count, those, form = known(entry, agreed), named(line), line["form"]
    unknown: set[str] = set()  # the names that no card bears, each once
    if form is not None and scales.said_kind(form) in ("list", "text"):
        said = zip(contenders.names_in(form), line["cards"], strict=True)
        unknown = {contenders.plain(name) for name, card in said if not card} - scales.NOTHING
    found = Counter({WRONG_NAME: len(unknown)})
    # Names of which not one is a card's, such as a yes, are no list of cards.
    listed = form is not None and scales.said_kind(form) in ("list", "text", "none")
    if not listed or (unknown and not those):
        found[NO_LIST] = len(count)
        return +found
    query, back = ran(line), line["query"]["found"]
    held = None if query is None else back["cards"]
    if held is None:
        found[NO_ROWS] = len(count - those)
    else:
        for card in count - those:
            found[_why_missed(card, query, back, those, by_its_words)] += 1
        # A name that no card bears may be a card of its rows, misspelt.
        found[PASSED_OVER] -= min(found[PASSED_OVER], len(unknown))
    lacks = {card["id"] for card in entry["cards"] if not card.get("fact", True)}
    for card in those - count:
        if card in lacks:
            found[WRONG_FACT] += 1
        elif card not in (held or ()):
            found[FROM_MEMORY] += 1
        else:
            found[MISTAKEN if reads_the_words(query, back) else NOT_ITS_WORDS] += 1
    return +found


def _why_missed(card: str, query: str, back: dict, those: set[str], by_its_words: bool) -> str:
    held = back["cards"]
    if card in held:
        # Past the last card it named, a list that just stops looks the same as one cut short.
        last = max((place for place, one in enumerate(held) if one in those), default=len(held))
        if held.index(card) > last:
            return CUT_SHORT
        return PASSED_OVER if reads_the_words(query, back) else NOT_ITS_WORDS
    if at_its_limit(query, back["rows"]):
        return CUT_SHORT
    return OTHER_WORDS if by_its_words and reads_the_words(query, back) else NOT_ITS_WORDS


def bars(score: float, agreed: float, why: Mapping[str, int]) -> dict[str, bool]:
    """What would call for links pulled out of rules text, and whether D's answers do. Both must
    hold. Both figures are D's averages over the three rounds, read before the page rounds them,
    and the causes are those of all three together."""
    everything = sum(why.values())
    reading = sum(why.get(cause, 0) for cause in READING)
    return {
        f"D scores under {UNDER:.2f} on the 12 Meaning and Mixed questions, or names fewer than "
        f"{LEAST_AGREED} of the 48 agreed cards": score < UNDER or agreed < LEAST_AGREED,
        "at least half of the cards D missed or got wrong come from how it read the rules text": (
            everything > 0 and reading >= LEAST_READING * everything
        ),
    }


def _over_rounds(rounds: list[list[dict]], groups: tuple[str, ...]) -> dict:
    """The lists of these kinds of question: each round's average, and the average of all three."""
    those = [[row for row in rows if row["group"] in groups] for rows in rounds]
    every = [row for rows in those for row in rows]
    return {
        "questions": len(those[0]),
        "f1_by_round": [round(fmean(row["f1"] for row in rows), 4) for rows in those],
    } | {name: round(fmean(row[name] for row in every), 4) for name in scales.MEASURES}


def column(file: runs.RunFile, lines: list[dict], rounds: list[list[dict]], agreed: dict) -> dict:
    """One contender's scores over the three rounds, from its lines and the rows they scored."""
    rulings = [[row for row in rows if row["group"] == "ruling"] for rows in rounds]
    every = [row for rows in rounds for row in rows]
    lines = [line for line in answers(lines) if line["question"] in agreed]
    came = [
        sum(
            len(named(line) & {card["id"] for card in agreed[line["question"]]["count"]})
            for line in lines
            if line["repeat"] == repeat
        )
        for repeat in ROUNDS
    ]
    return {
        "replies": file.path.name,
        "settings": file.settings,
        "ruling": {
            "questions": len(rulings[0]),
            "right_by_round": [sum(row["right"] for row in rows) for rows in rulings],
            # An answer that never came whole has no such mark, and isn't right.
            "answer_right_by_round": [
                sum(row.get("answer_right", 0) for row in rows) for rows in rulings
            ],
            "moved": sum(
                len({row["right"] for row in times}) > 1 for times in zip(*rulings, strict=True)
            ),
        },
        "meaning": _over_rounds(rounds, ("meaning",)),
        "mixed": _over_rounds(rounds, ("mixed",)),
        "both": _over_rounds(rounds, MARKED),
        "agreed_by_round": came,
        "invented": sum(row.get("invented", 0) for row in every),
        "cost": round(sum(row["cost"] for row in every), 4),
        "cost_per_answer": round(sum(row["cost"] for row in every) / len(every), 6),
    }


def result(
    fresh_record: dict, files: dict[str, runs.RunFile], agreed_record: dict, marks: dict
) -> dict:
    """The whole record of the card: every contender's scores, how the marks stand beside the
    cards the helpers agreed on, why D missed what it missed, and what the bars say."""
    agreed = agreed_record["questions"]
    asked = keyed(questions(fresh_record), marks)
    entries = {entry["id"]: entry for entry in marks["questions"]}
    rounds = {
        letter: [scales.score(asked, file.lines, repeat) for repeat in ROUNDS]
        for letter, file in files.items()
    }
    columns = {
        letter: column(files[letter], files[letter].lines, rounds[letter], agreed)
        for letter in rounds
    }

    # The cards both helpers marked alike, four that count and four that just miss for each
    # question, are the one check there is on whoever gave the marks.
    met = [
        (card["mark"] == "y") == (side == "count")
        for question, sides in agreed.items()
        for side in ("count", "miss")
        for one in sides[side]
        for card in entries[question]["cards"]
        if card["id"] == one["id"]
    ]

    leave_out = {(one["question"], one["query"]) for one in marks["queries"] if one["mark"] == "n"}
    why: Counter = Counter()
    for line in answers(files["D"].lines):
        question = line["question"]
        if question in entries:
            by_its_words = (question, contenders.words_hash(ran(line) or "")) not in leave_out
            why += causes(line, entries[question], agreed[question], by_its_words)
    score = fmean(row["f1"] for rows in rounds["D"] for row in rows if row["group"] in MARKED)
    met_bars = bars(score, fmean(columns["D"]["agreed_by_round"]), why)
    return {
        "rounds": len(ROUNDS),
        "questions": dict(Counter(question.group for question in asked)),
        "agreed_cards": sum(len(sides["count"]) for sides in agreed.values()),
        "contenders": columns,
        "marks": {
            "cards": sum(len(entry["cards"]) for entry in entries.values()),
            "count": sum(len(counting(entry)) for entry in entries.values()),
            "agreed_cards_that_came_back": len(met),
            "marked_as_the_helpers_did": sum(met),
        },
        "why_d_missed": {cause: why[cause] for cause in CAUSES},
        "bars": met_bars,
        "links_are_called_for": all(met_bars.values()),
        "answers": rounds,
    }


# The retry.


def together(first: dict, second: dict) -> dict:
    """Both lots of marks as one, and how often they say the same of what was marked twice. There
    the first mark stands, so no score of the first run can move by a change of mind."""
    twice = Counter()
    later = {entry["id"]: entry["cards"] for entry in second["questions"]}
    questions = []
    for entry in first["questions"]:
        marked = {card["id"]: card for card in entry["cards"]}
        for card in later.get(entry["id"], []):
            if card["id"] in marked:
                twice["cards"] += 1
                twice["cards_the_same"] += card["mark"] == marked[card["id"]]["mark"]
        new = [card for card in later.get(entry["id"], []) if card["id"] not in marked]
        questions.append(entry | {"cards": entry["cards"] + new})
    marked = {(one["question"], one["query"]): one["mark"] for one in first["queries"]}
    queries = list(first["queries"])
    for one in second["queries"]:
        about = one["question"], one["query"]
        if about in marked:
            twice["queries"] += 1
            twice["queries_the_same"] += one["mark"] == marked[about]
        else:
            queries.append(one)
    names = ("cards", "cards_the_same", "queries", "queries_the_same")
    return {
        "questions": questions,
        "queries": queries,
        "marked_twice": {name: twice[name] for name in names},
    }


def keeps(was: dict, now: dict, rulings: int, twice: dict) -> dict[str, bool]:
    """What has to hold for D's new wording to take the old one's place. The first bar for links
    holds where F1 is low, so a wording that made D worse could call for links by itself."""
    right = fmean(now["ruling"]["right_by_round"])
    better = now["both"]["f1"] - was["both"]["f1"]
    alike = 100 * twice["cards_the_same"] - LEAST_ALIKE * twice["cards"]
    return {
        f"D has at least {LEAST_RULINGS} of the {rulings} rulings right on average": right
        >= LEAST_RULINGS,
        "its F1 on Meaning and Mixed is no lower than before": better >= 0,
        f"at least {LEAST_ALIKE}% of the cards marked twice got the same mark": alike >= 0,
    }


def retried(
    fresh_record: dict,
    files: dict[str, runs.RunFile],
    again: runs.RunFile,
    agreed_record: dict,
    first: dict,
    second: dict,
) -> dict:
    """The record of the retry: everyone's first answers and D's second ones, all against the
    cards that either lot of marks says count, and whether the new wording is kept."""
    marks = together(first, second)
    before = result(fresh_record, files, agreed_record, marks)
    after = result(fresh_record, {"D": again}, agreed_record, marks)
    was, now = (one["contenders"]["D"] for one in (before, after))
    kept_if = keeps(was, now, before["questions"]["ruling"], marks["marked_twice"])
    kept = all(kept_if.values())
    # Where it isn't kept, the first result stands, by its own marks alone.
    decides = after if kept else result(fresh_record, files, agreed_record, first)
    return {
        "rounds": before["rounds"],
        "questions": before["questions"],
        "agreed_cards": before["agreed_cards"],
        "contenders": before["contenders"] | {AGAIN: now},
        "marks": before["marks"] | {"marked_twice": marks["marked_twice"]},
        "why_d_missed": {"D": before["why_d_missed"], AGAIN: after["why_d_missed"]},
        "bars": after["bars"],
        "kept_if": kept_if,
        "the_new_wording_is_kept": kept,
        "links_are_called_for": decides["links_are_called_for"],
        "answers": before["answers"] | {AGAIN: after["answers"]["D"]},
    }
