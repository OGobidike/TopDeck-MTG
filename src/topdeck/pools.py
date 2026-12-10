"""The pools of my 108 chosen questions, made ready to mark, and my marks read back.

18 of the 108 are pooled: a broad query gathers every card or name that could count, and I
mark each once, by the rule written in questions/chosen_scoring.toml, before any system
runs. The pools are recorded in results/chosen.json. Question 96's pool is decided by the
Comprehensive Rules wherever they can decide it (topdeck.comprules), so I mark only the
names they can't place, recorded in results/pool_rules.json.

`topdeck pools sheet` writes one sheet per pool to mark, a Markdown table with a numbered
row for each card or name and a blank column for my mark: y when it is right by the rule,
n when it is not, ? when I can't tell. A card's row shows its cost, type line and rules
text, from the pinned card files, so I can mark without a browser. Under its question, a
sheet holds its fingerprint line, an HTML comment with a SHA-256 of its question text,
answer form and rule as the record of my 108 holds them, and of the snapshot of the card
files its rows are read from; question 96's also covers the rules file and the tier it
gives each name, though not the reasons its rows show. The sheets hold card text, so they
go in marking/, which Git ignores, and they are built from the pinned files and the
records alone, so a sheet printed again comes out byte for byte the same.

`topdeck pools score` reads the marked sheets back. A sheet's fingerprint line must be
the one a sheet written now would hold, or its marks were made under another question
text, answer form, rule or snapshot of the card files; while it is, the heading reads as
it stands, however it was edited. A sheet with no fingerprint line as it was written must
show its question, answer form and rule exactly as the record holds them, however an
editor wrapped them or wrote their list marks and bold, or I mistyped the words they open
with; any other heading is refused, with one piece of advice, to write the sheet again
and mark it again, since nothing on it shows what its marks were made under. Each
row must still be the card or name drawn under its number, and each mark y, n or ?. With
every row marked, it records in results/pool_marks.json, for each question, the ids or
names marked right, wrong and can't tell, with no card text and no notes, and a
fingerprint of the question text, answer form, rule, query and pool the marks were made
under. Where the pinned rules are here, the score first decides question 96's pool by
them again, and stops if that differs from its record.

`topdeck pools score --check` checks that record against the records as they are now and
against its own marks: every fingerprint must still hold, each question's lists must
cover its sheet exactly, question 96's names by the rules must be those the rules
decided, and each key must be the one its marks give, built again with mana values from
the pinned card files. So marks made under an older rule, or a key edited by hand, can't
pass. The marks themselves it can't check: the sheets are not kept, so a mark moved by
hand from one list to another, with its key rebuilt to match, passes. A test makes the
same check, but where the card files are not here, as in CI, it takes the mana values the
record keeps, so there a mana value edited with its key passes too.

Each pooled question's key is what I marked right, as its rule says: all of it, or, where
the rule keeps only the cards with the lowest mana value, those alone, ties kept.
Question 96's adds the names the rules make right. A row marked ? is left out of scoring
both ways: the key lists it as excluded, so an answer that names it is neither credited
nor penalised. A question whose key could change if a ? were settled has no key yet and
is recorded as unsettled: one with no row marked y but some marked ?, or one keyed by the
lowest mana value with a ? that costs no more than the cheapest y. So a settled key that
keeps the lowest mana value excludes nothing: each ? left costs more than the cheapest y,
can never join the key, and counts as any card outside it does.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from topdeck import comprules
from topdeck.cards import card_from_scryfall
from topdeck.census import ids_with_a_real_printing, oracle_id_of, why_left_out
from topdeck.chosen import Scoring
from topdeck.snapshot import SNAPSHOT_DATE, BulkFile, read_entries

SHEETS = Path("marking")
MARK_HEADING = "My mark"
MARKS = {"y": "right", "n": "wrong", "?": "can't tell"}
HOW_TO_MARK = (
    "In the last column, write y if the row is right by the rule, n if it is not, "
    "or ? if you can't tell."
)
CARD_COLUMNS = ("#", "Card", "Link", "Cost", "Type line", "Rules text", MARK_HEADING)
TOKEN_COLUMNS = ("#", "Token kind", "Cards that name it", MARK_HEADING)
NAME_COLUMNS = ("#", "Name", "Card", "Link", "Rules text", "Why the rules can't place it")
NAME_COLUMNS += (MARK_HEADING,)
TOKEN_QUESTION = 70
# What question 70's pool reads in rules text, as its query in chosen_scoring.toml does.
TOKEN = re.compile(r"([A-Z][a-z]+) tokens?\b")
EXAMPLES = 2
# Every line boundary str.splitlines() honours: each would end a table row.
LINE_BREAK = re.compile("\r\n|[\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]")
# How a rule may narrow the key from all the right cards: chosen.KEY_KEEPS.
LOWEST_MANA_VALUE = "lowest mana value"
# The line under each sheet's title that says what its marks are made under: its question's
# number and a SHA-256 of what sheet_under keeps when the sheet is written. It is an HTML
# comment, so an editor keeps it and the sheet read as Markdown doesn't show it.
FINGERPRINT = (
    "<!-- topdeck pools sheet: question {number}, made under {sha256}; leave this line as it is -->"
)
FINGERPRINT_LINE = re.compile(
    r"<!-- topdeck pools sheet: question (\d+), made under ([0-9a-f]{64}); leave this line "
    r"as it is -->"
)
# What each fingerprint of what the marks were made under fingerprints.
MADE_UNDER = {
    "text_sha256": "question text",
    "answer_form": "answer form",
    "rule_sha256": "rule",
    "query_sha256": "query",
    "pool_sha256": "pool",
    "rules_sha256": "Comprehensive Rules file",
    "tiers_sha256": "decision of the rules",
}
# What a sheet's fingerprint line covers, by name, in the order sheet_under keeps it.
SHEET_UNDER = {
    **{key: MADE_UNDER[key] for key in ("text_sha256", "answer_form", "rule_sha256")},
    "snapshot": "snapshot of the card files",
    **{key: MADE_UNDER[key] for key in ("rules_sha256", "tiers_sha256")},
}


def sheet_name(number: int) -> str:
    return f"pool-{number:03d}.md"


def link(card_id: str) -> str:
    """The card on Scryfall: a search for its one Oracle id leads straight to it."""
    return f"https://scryfall.com/search?q={quote('oracleid:' + card_id)}"


def cell(text: str) -> str:
    """Text made safe for one table cell: a bar would start a new cell, and a line break
    of any kind would end the row, so each is written so it shows and does neither."""
    return LINE_BREAK.sub("<br>", text.replace("|", "\\|"))


# ------------------------------------------------------------------ the card files


def read_cards(folder: Path, oracle_file: BulkFile, printings_file: BulkFile) -> dict[str, dict]:
    """Every card that counts, by its Oracle id: its name, layout and keywords, its mana
    value and rules text as the graph keeps them, and each face's name, cost, type line
    and rules text."""
    real, _ = ids_with_a_real_printing(read_entries(folder / printings_file.filename))
    cards = {}
    for entry in read_entries(folder / oracle_file.filename):
        card_id = oracle_id_of(entry)
        if why_left_out(entry, card_id in real) is not None:
            continue
        raw_faces = entry.get("card_faces") or []
        faces = [
            {
                "name": face["name"],
                "cost": face.get("mana_cost", ""),
                "type": face.get("type_line", entry.get("type_line", "")),
                "text": face.get("oracle_text", ""),
            }
            for face in raw_faces
        ] or [
            {
                "name": entry["name"],
                "cost": entry.get("mana_cost", ""),
                "type": entry.get("type_line", ""),
                "text": entry.get("oracle_text", ""),
            }
        ]
        if "oracle_text" in entry:
            rules_text = entry["oracle_text"]
        else:
            rules_text = "\n//\n".join(face["text"] for face in faces)
        cards[card_id] = {
            "name": entry["name"],
            "mana_value": card_from_scryfall(entry).mana_value,
            "own_keywords": entry["layout"] == "split" or not raw_faces,
            "keywords": tuple(entry.get("keywords", ())),
            "rules_text": rules_text,
            "faces": faces,
        }
    return cards


def cost_cell(card: dict) -> str:
    return cell(" // ".join(face["cost"] or "—" for face in card["faces"]))


def type_cell(card: dict) -> str:
    return cell(" // ".join(face["type"] for face in card["faces"]))


def text_cell(card: dict) -> str:
    """The rules text of every face, each face's text under its name when there are two."""
    if len(card["faces"]) == 1:
        return cell(card["faces"][0]["text"])
    return cell("\n//\n".join(f"**{face['name']}:** {face['text']}" for face in card["faces"]))


# ------------------------------------------------------------------ what each sheet holds


@dataclass(frozen=True)
class Sheet:
    """One pool to mark: its question, its columns, and for each row number the item drawn
    there and the cells that say which item it is."""

    number: int
    columns: tuple[str, ...]
    items: tuple[object, ...]  # {"id", "name"} for a card, the name itself for a value
    shown: tuple[tuple[str, ...], ...]  # each row's cells that name its item

    @property
    def name(self) -> str:
        return sheet_name(self.number)


def plan(chosen_record: dict, rules_record: dict) -> list[Sheet]:
    """The sheets to mark, from the records alone: one for each pool that holds anything,
    and for question 96 one with only the names the rules can't place. Raises ValueError
    when the two records don't agree on question 96's pool."""
    pool_96 = comprules.pool_of(chosen_record)
    if [entry["name"] for entry in rules_record.get("names", [])] != pool_96["pool"] or (
        rules_record.get("pool", {}).get("query_sha256") != pool_96["query_sha256"]
    ):
        raise ValueError(
            f"the record of what the rules decide is not of question {comprules.QUESTION}'s "
            "pool as the record of my 108 keeps it"
        )
    sheets = []
    for question in chosen_record["questions"]:
        if question.get("method") != "pooled" or not question["pool"]:
            continue
        number = question["number"]
        if number == comprules.QUESTION:
            names = tuple(e["name"] for e in rules_record["names"] if e["tier"] == comprules.MINE)
            sheets.append(Sheet(number, NAME_COLUMNS, names, tuple((cell(n),) for n in names)))
        elif question["answer_form"] == "cards":
            items = tuple(question["pool"])
            shown = tuple((cell(card["name"]), link(card["id"])) for card in items)
            sheets.append(Sheet(number, CARD_COLUMNS, items, shown))
        else:
            values = tuple(question["pool"])
            sheets.append(Sheet(number, TOKEN_COLUMNS, values, tuple((cell(v),) for v in values)))
    return sheets


def heading(sheet: Sheet, scoring: Scoring, chosen_record: dict, rules_record: dict) -> str:
    """The lines above a sheet's table: the question, the fingerprint line of what the
    marks are made under, the answer form, the rule exactly as written, how to mark, and
    where the rows come from."""
    entry = scoring.by_number()[sheet.number]
    recorded = {q["number"]: q for q in chosen_record["questions"]}[sheet.number]
    if (entry.text, entry.rule, entry.answer) != (
        recorded["text"],
        recorded["rule"],
        recorded["answer_form"],
    ):
        raise ValueError(
            f"question {sheet.number} reads otherwise in the scoring than in the record of my "
            "108; build the record again with: topdeck chosen --write"
        )
    size = len(recorded["pool"])
    if sheet.number == comprules.QUESTION:
        tiers = rules_record["tiers"]
        where = (
            f"{size:,} names, each on one card. The Comprehensive Rules of "
            f"{rules_record['rules']['effective']} decide "
            f"{tiers[comprules.RIGHT] + tiers[comprules.WRONG]:,} of them: "
            f"{tiers[comprules.RIGHT]} right and {tiers[comprules.WRONG]} wrong. These "
            f"{len(sheet.items)} are the names the rules can't place, each with why. The "
            f"card text is from Scryfall's Oracle Cards of {SNAPSHOT_DATE}."
        )
    elif sheet.columns == TOKEN_COLUMNS:
        where = (
            f'{size:,} words written just before "token" in rules text, each with up to '
            f"{EXAMPLES} cards whose text names such a token, from Scryfall's Oracle Cards of "
            f"{SNAPSHOT_DATE}."
        )
    else:
        where = (
            f"{size:,} {'card' if size == 1 else 'cards'}, each with its cost, type line and "
            f"rules text from Scryfall's Oracle Cards of {SNAPSHOT_DATE}."
        )
    return "\n".join(
        [
            f"# Question {sheet.number}: {entry.text}",
            fingerprint(sheet.number, sheet_under(recorded, chosen_record, rules_record)),
            "",
            f"- **Answer form:** {entry.answer}",
            f"- **The rule:** {entry.rule}",
            f"- **How to mark:** {HOW_TO_MARK}",
            f"- **The pool:** {where}",
            "",
        ]
    )


def token_examples(cards: dict[str, dict]) -> dict[str, list[tuple[str, str, str]]]:
    """For each word written just before "token" in rules text, up to two cards that name
    such a token: (name, link, the line of its text that names it). A card whose line
    creates the token comes before one whose line only names it, and each group is in
    order of name."""
    found: dict[str, list[tuple[bool, str, str, str]]] = {}
    for card_id, card in cards.items():
        lines: dict[str, tuple[bool, str]] = {}
        for line in card["rules_text"].split("\n"):
            for match in TOKEN.finditer(line):
                said = ("create" not in line.lower(), line)
                if match[1] not in lines or said[0] < lines[match[1]][0]:
                    lines[match[1]] = said
        for kind, (named_only, line) in lines.items():
            found.setdefault(kind, []).append((named_only, card["name"], card_id, line))
    return {
        kind: [(name, link(card_id), line) for _, name, card_id, line in sorted(named)[:EXAMPLES]]
        for kind, named in found.items()
    }


def the_card_holding(cards: dict[str, dict], name: str) -> tuple[str, dict]:
    """The one card that counts whose own keywords hold this name."""
    holding = [
        (card_id, card)
        for card_id, card in cards.items()
        if card["own_keywords"] and name in card["keywords"]
    ]
    if len(holding) != 1:
        raise ValueError(f"{name} sits on {len(holding)} cards whose keywords are their own")
    return holding[0]


def rows(sheet: Sheet, cards: dict[str, dict], rules_record: dict) -> list[str]:
    """The table's rows, each with its number, what it shows, and a blank mark."""
    out = []
    reasons = {e["name"]: e.get("reasons", []) for e in rules_record["names"]}
    tokens = token_examples(cards) if sheet.columns == TOKEN_COLUMNS else {}
    for number, (item, shown) in enumerate(zip(sheet.items, sheet.shown, strict=True), start=1):
        if sheet.columns == CARD_COLUMNS:
            card = cards.get(item["id"])
            if card is None or card["name"] != item["name"]:
                raise ValueError(f"{item['name']} is not a card that counts under its id")
            more = (cost_cell(card), type_cell(card), text_cell(card))
        elif sheet.columns == TOKEN_COLUMNS:
            if item not in tokens:
                raise ValueError(f"no card that counts names a {item} token")
            said = (f"[{name}]({url}): {line}" for name, url, line in tokens[item])
            more = (cell("; ".join(said)),)
        else:
            card_id, card = the_card_holding(cards, item)
            why = "; ".join(comprules.said(reason) for reason in reasons[item])
            more = (cell(card["name"]), link(card_id), text_cell(card), cell(why))
        out.append("| " + " | ".join((str(number), *shown, *more)) + " |  |")
    return out


def write(sheet: Sheet, scoring: Scoring, chosen_record, rules_record, cards) -> str:
    """One sheet to mark, whole."""
    lines = [
        heading(sheet, scoring, chosen_record, rules_record),
        "| " + " | ".join(sheet.columns) + " |",
        "| " + " | ".join("---" for _ in sheet.columns) + " |",
        *rows(sheet, cards, rules_record),
    ]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ the marks, read back


def heading_lines(number: int, question: dict) -> dict[str, str]:
    """The lines a sheet opens with that say what the marks are made under, as the record
    of my 108 holds the question now."""
    return {
        "question": f"# Question {number}: {question['text']}",
        "answer form": f"- **Answer form:** {question['answer_form']}",
        "rule": f"- **The rule:** {question['rule']}",
    }


def in_words(text: str) -> str:
    """Text as its words: every run of whitespace one space, and a backslash an editor put
    before a mark taken out."""
    return " ".join(re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", text).split())


# A list mark at the start of an item: -, * or +, or a number and a dot or bracket, as an
# editor may number the heading's lines.
LIST_MARK = re.compile(r"^(?:[-*+]|\d{1,9}[.)])\s+")
# A list mark that opens a line of its own even straight after another line: -, * or +,
# or 1 and a dot or bracket. A line an editor wrapped so that it opens with another number,
# as "0." can, carries on the line before it, as Markdown reads it.
NEW_ITEM = re.compile(r"^(?:[-*+]|1[.)])\s")
# A Markdown title: up to six # and a space. A wrapped line that opens with # and a word
# carries on the line before it, as Markdown reads it.
TITLE = re.compile(r"#{1,6}(?:\s|$)")
# Bold markers, as a pair around text: **words** or __words__. A lone __, as a blank to
# fill in, is a word like any other.
BOLD = (
    re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*"),
    re.compile(r"(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)"),
)
# The words each list item of a sheet's heading opens with, as heading() writes them.
OPENINGS = ("Answer form:", "The rule:", "How to mark:", "The pool:")


def heading_words(item: str) -> str:
    """A heading item as its words alone: the list mark it opens with, and the bold
    markers around its words, taken out, as an editor may write either in more than one
    way."""
    item = LIST_MARK.sub("", item.strip())
    for bold in BOLD:
        item = bold.sub(r"\1", item)
    return in_words(item)


def heading_items(lines: list[str]) -> list[list[str]]:
    """The heading above a sheet's table, item by item, each as the lines it is written
    on, with an empty item where a blank line parts them. An item opens with a Markdown
    title, # and a space, or with -, *, + or 1. at the start of a line, or with the opening
    words of one of the heading's items, whatever list mark it has or lacks; the other lines
    an editor wrapped it onto, indented or not, belong to it. An HTML comment that opens a
    line, as the fingerprint line does, is no part of it, down to the line it closes on,
    so a note written as one is no word of the heading; what follows it on that line is."""
    items: list[list[str]] = []
    comment = False
    for line in lines:
        words = line.strip()
        if not comment and words.startswith("<!--"):
            comment, words = True, words[4:]
        if comment:
            if "-->" not in words:
                continue
            comment = False
            line = words = words.split("-->", 1)[1].strip()
            if not words:
                continue
        if words.startswith("|"):
            break
        if not words:
            if items and items[-1]:
                items.append([])
        elif (
            not items
            or not items[-1]
            or TITLE.match(line)
            or NEW_ITEM.match(line)
            or heading_words(words).startswith(OPENINGS)
        ):
            items.append([words])
        else:
            items[-1].append(words)
    return items


def after_opening(words: str) -> str:
    """An item's words after its opening words, the words up to its first colon, with the
    marker an editor may have put around the opening words, as in *The rule:*, taken
    off."""
    if ":" not in words:
        return ""
    opening, after = words.split(":", 1)
    marker = opening[: len(opening) - len(opening.lstrip("*_"))]
    return after.removeprefix(marker).strip()


def heading_problem(number: int, expected: dict[str, str], items: list[list[str]]) -> str:
    """Why the heading of a sheet with no fingerprint line, or one not as it was written,
    doesn't show its question, answer form and rule as the record holds them now, or ""
    when it does. expected holds each line's words, by what it is.

    Each line is the item that opens with its opening words, or, where none does, the item
    whose words are the record's but for its opening words, as when they were mistyped or
    lost their colon. Its words run on through the items straight after it that open
    neither as a line of the heading does nor as one with mistyped opening words, as when
    an editor wrapped it so that "-" opens a line. They must be the record's, whole. A line
    that is gone, whose words are not the record's, or whose words are the record's and then
    run on, into such an item or into another of the heading's lines that lost its list
    mark, is refused, each named as what it is: with no fingerprint line, nothing on the
    sheet shows what its marks were made under, so the one thing to do is to write the sheet
    again and mark it again. No message leaves it to me to judge whether a line changed."""
    said = [heading_words(" ".join(item)) for item in items]
    rests = {what: after_opening(words) for what, words in expected.items()}
    everything = " ".join(said)

    def opens_as(words: str, what: str) -> bool:
        """Whether words are a heading line's as the record holds it, but for its opening
        words: mistyped, or written without their colon."""
        return after_opening(words) == rests[what] or words == expected[what].replace(":", "", 1)

    def run(n: int) -> list[str]:
        lines = list(items[n])
        for after in range(n + 1, len(items)):
            if (
                not items[after]
                or said[after].startswith(("#", *OPENINGS))
                or any(opens_as(said[after], what) for what in expected)
            ):
                break
            lines += items[after]
        return lines

    def end(what: str, opened: bool, lines: list[str]) -> int | None:
        """How many of the lines hold the line's words as the record holds them."""
        for n in range(1, len(lines) + 1):
            words = heading_words(" ".join(lines[:n]))
            if (words == expected[what]) if opened else opens_as(words, what):
                return n
        return None

    redo = "Move the sheet aside, write it again with topdeck pools sheet, and mark it again"

    def gone(what: str) -> str:
        prefix = expected[what].split(":", 1)[0] + ":"
        return (
            f'no line of its heading opens "{prefix}" or holds question {number}\'s {what} as '
            "the record of my 108 holds it now, and it has no fingerprint line as it was "
            f"written, so nothing on it shows what its marks were made under. {redo}"
        )

    def changed(what: str) -> str:
        return (
            f"the words of its {what} line are not question {number}'s {what} as the record "
            f"of my 108 holds it now, so its marks were made under another. {redo}"
        )

    lines_of: dict[str, tuple[int | None, bool]] = {}
    for what, words in expected.items():
        prefix = words.split(":", 1)[0] + ":"
        found = next((n for n, item in enumerate(said) if item.startswith(prefix)), None)
        opened = found is not None
        if found is None:
            found = next(
                (
                    n
                    for n, item in enumerate(said)
                    if item and not item.startswith(OPENINGS) and end(what, False, run(n))
                ),
                None,
            )
        if found is None and rests[what] not in everything:
            return gone(what)
        lines_of[what] = (found, opened)
    for what, (found, opened) in lines_of.items():
        if found is None:
            return gone(what)
        lines = run(found)
        own = len(items[found])
        stop = end(what, opened, lines)
        if stop is None:
            return changed(what)
        if stop < own:
            rest = heading_words(" ".join(lines[stop:own]))
            other = next((w for w in expected if w != what and opens_as(rest, w)), None)
            if other is None:
                return changed(what)
            return (
                f'its {what} line runs on into the line after it, "{lines[stop][:40]}", which '
                f"holds its {other} line as the record holds it but opens no list item of its "
                "own, and it has no fingerprint line as it was written, so nothing on it shows "
                f"what its marks were made under. {redo}"
            )
        if stop < len(lines):
            return (
                f'its {what} line runs on into the line after it, "{lines[stop][:40]}", a list '
                f"item that opens as no line of the heading does, so its {what} may not be "
                f"question {number}'s {what} as the record of my 108 holds it now, and it has no "
                "fingerprint line as it was written, so nothing on it shows what its marks were "
                f"made under. {redo}"
            )
    return ""


def fingerprint_problem(number: int, under: dict, lines: list[str]) -> str | None:
    """Why the fingerprint lines above a sheet's table don't show it was written under what
    the records hold now, as sheet_under gives it, "" when they do, or None when it has no
    fingerprint line as it was written, so its heading must show that instead."""
    shown = [FINGERPRINT_LINE.fullmatch(line) for line in lines]
    shown = [line for line in shown if line]
    if not shown:
        return None
    redo = "Move the sheet aside, write it again with topdeck pools sheet, and mark it again"
    for line in shown:
        if line[1] != str(number):
            return (
                f"its fingerprint line shows it was written for question {line[1]}, not "
                f"question {number}, so its marks were made under another. {redo}"
            )
        if line[0] != fingerprint(number, under):
            covered = [SHEET_UNDER[key] for key in under]
            said = ", ".join(covered[:-1]) + " or " + covered[-1]
            return (
                f"its fingerprint line shows it was written under another {said} than "
                f"question {number}'s as the records hold them now, so its marks were made "
                f"under another. {redo}"
            )
    return ""


def read(sheet: Sheet, text: str, question: dict, under: dict) -> dict[int, str | None]:
    """My mark on each row of a marked sheet, by row number: right, wrong, can't tell, or
    None while blank. under is what a sheet written now is written under, as sheet_under
    gives it. Raises ValueError when the sheet is not the one written for this pool as the
    records hold it now: its fingerprint line shows another question text, answer form,
    rule or snapshot of the card files, or for question 96 other rules, or, with no
    fingerprint line as it was written, its heading does not show its question, answer form
    and rule exactly as the record holds them; a row moved, edited, missing or given twice;
    or a mark that is not y, n or ?.

    The fingerprint line is the authority: while it is the one a sheet written now would
    hold, the heading reads as it stands, however its lines were edited. Without it, a
    heading an editor wrapped onto more lines, spaced otherwise, or wrote with other list
    marks, bold markers or mistyped opening words, reads the same while its words are the
    record's, and any other is refused."""
    raw = text.removeprefix("\ufeff").splitlines()
    lines = [line.strip() for line in raw]
    above = lines[: next((n for n, line in enumerate(lines) if line.startswith("|")), len(lines))]
    problem = fingerprint_problem(sheet.number, under, above)
    if problem is None:
        expected = {
            what: heading_words(line)
            for what, line in heading_lines(sheet.number, question).items()
        }
        problem = heading_problem(sheet.number, expected, heading_items(raw))
    if problem:
        raise ValueError(problem)
    marks: dict[int, str | None] = {}
    header = None
    for line in lines:
        if not line.startswith("|"):
            continue
        cells = [part.strip() for part in re.split(r"(?<!\\)\|", line[1:].removesuffix("|"))]
        if header is None:
            header = cells
            if tuple(cells) != sheet.columns:
                raise ValueError("its table heading is not the one its sheet is written with")
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        if len(cells) != len(sheet.columns):
            raise ValueError(f"a row has {len(cells)} cells, not {len(sheet.columns)}: {line}")
        number = int(cells[0]) if cells[0].isdigit() else None
        if number is None or not 1 <= number <= len(sheet.items):
            raise ValueError(f"row {cells[0]!r} is not a row of this pool")
        if tuple(cells[1 : 1 + len(sheet.shown[number - 1])]) != sheet.shown[number - 1]:
            raise ValueError(f"row {number} is not the item drawn as row {number}")
        if number in marks:
            raise ValueError(f"row {number} is in the sheet twice")
        mark = cells[-1].lower()
        if mark and mark not in MARKS:
            raise ValueError(f"row {number} is marked {cells[-1]!r}, not y, n or ?")
        marks[number] = MARKS.get(mark)
    if header is None:
        raise ValueError("there is no table in it")
    missing = [n for n in range(1, len(sheet.items) + 1) if n not in marks]
    if missing:
        raise ValueError(f"row {missing[0]} is not in the sheet")
    return marks


def has_marks(text: str) -> bool:
    """Whether a sheet holds any mark: a table row, below the heading, whose last cell is
    not blank."""
    table = [line.strip() for line in text.splitlines() if line.strip().startswith("|")]
    for line in table[1:]:
        cells = [part.strip() for part in re.split(r"(?<!\\)\|", line[1:].removesuffix("|"))]
        if cells[-1] and not set("".join(cells)) <= set("-: "):
            return True
    return False


def left(marks: dict[int, str | None]) -> list[int]:
    """The rows not marked yet."""
    return [number for number, mark in sorted(marks.items()) if mark is None]


def in_order(answer_form: str, items: list) -> list:
    """Cards in order of name and id, or names in order."""
    if answer_form == "cards":
        return sorted(items, key=lambda card: (card["name"], card["id"]))
    return sorted(items)


def number_of(value: float) -> int | float:
    """A mana value as it reads: 3, not 3.0; 0.5 stays 0.5."""
    return int(value) if float(value).is_integer() else value


def mana_value(card: dict, mana_values: dict[str, float]) -> float:
    """A card's mana value, as the card files give it."""
    if card["id"] not in mana_values:
        raise ValueError(f"{card['name']} has no mana value in the card files")
    return mana_values[card["id"]]


def settle(
    answer_form: str,
    right: list,
    unsure: list,
    keeps: str | None,
    mana_values: dict[str, float],
) -> tuple[dict | None, str | None]:
    """A pooled question's key from my marks, as its rule says, or why it is unsettled.

    The key is every item marked right or, where the rule keeps only the lowest mana
    value, the right cards at that value, ties kept. The key is held back, as unsettled,
    when settling a ? could change it: no item is right but some are ?, or a ? costs no
    more than the cheapest right card of a question keyed by the lowest mana value.
    Otherwise every ? of a key that keeps all the right items is left out of scoring both
    ways and listed as excluded. A key that keeps the lowest mana value excludes nothing:
    each ? left costs more, can never join it, whatever it becomes, and counts as any card
    outside the key does."""
    if not right:
        if unsure:
            return None, f"no row is marked y, and {len(unsure)} marked ? could be right"
        return {"kind": "none", "excluded": []}, None
    kept, lowest, excluded = list(right), None, list(unsure)
    if keeps == LOWEST_MANA_VALUE:
        lowest = min(mana_value(card, mana_values) for card in right)
        excluded = [card for card in unsure if mana_value(card, mana_values) <= lowest]
        if excluded:
            costs = "costs" if len(excluded) == 1 else "cost"
            return None, (
                f"{len(excluded)} marked ? {costs} no more than the cheapest marked y, at mana "
                f"value {number_of(lowest)}"
            )
        kept = [card for card in right if mana_value(card, mana_values) == lowest]
    elif keeps is not None:
        raise ValueError(f"the key keeps {keeps!r}, which I don't know how to keep")
    key = {"kind": answer_form, answer_form: in_order(answer_form, kept)}
    if lowest is not None:
        key["lowest_mana_value"] = number_of(lowest)
    key["excluded"] = in_order(answer_form, excluded)
    return key, None


def digest(value: object) -> str:
    """A SHA-256 of a value's canonical JSON."""
    text = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def heading_under(question: dict) -> dict:
    """What a sheet's heading shows, as made_under keeps it: the SHA-256 of the question's
    text, its answer form and the SHA-256 of its rule."""
    return {
        "text_sha256": sha256(question["text"]),
        "answer_form": question["answer_form"],
        "rule_sha256": sha256(question["rule"]),
    }


def rules_under(rules_record: dict) -> dict:
    """What question 96's marks rest on beside its question, as made_under keeps it: the
    SHA-256 of the rules file and a SHA-256 of each name with its tier by the rules, the
    tier alone, not the reasons a sheet shows."""
    return {
        "rules_sha256": rules_record["rules"]["sha256"],
        "tiers_sha256": digest([[e["name"], e["tier"]] for e in rules_record["names"]]),
    }


def sheet_under(question: dict, chosen_record: dict, rules_record: dict) -> dict:
    """What a sheet written now for a question is written under: what its heading shows,
    as heading_under keeps it, the snapshot of the card files its rows are read from, as
    the record of my 108 holds it, and for question 96 the rules file and each name's tier
    by them, as made_under keeps them, though not the reasons its rows show."""
    out = heading_under(question)
    out["snapshot"] = chosen_record["snapshot"]
    if question["number"] == comprules.QUESTION:
        out.update(rules_under(rules_record))
    return out


def fingerprint(number: int, under: dict) -> str:
    """The fingerprint line of a sheet written for a question under what sheet_under
    gives, as one SHA-256."""
    return FINGERPRINT.format(number=number, sha256=digest(under))


def made_under(question: dict, rules_record: dict) -> dict:
    """What a question's marks were made under, as fingerprints: its text, its answer
    form, its rule, its query and its pool, and for question 96 the rules file and what it
    decided."""
    out = heading_under(question)
    if question.get("query_sha256"):
        out["query_sha256"] = question["query_sha256"]
    out["pool_sha256"] = digest(question["pool"])
    if question["number"] == comprules.QUESTION:
        out.update(rules_under(rules_record))
    return out


def question_record(
    question: dict,
    sheet: Sheet | None,
    rules_record: dict,
    marks: dict[int, str],
    mana_values: dict[str, float],
) -> dict:
    """One pooled question in the record of my marks: what I marked right, wrong and can't
    tell, what the marks were made under, the mana values its key rests on where its rule
    keeps the lowest, and its key, or why it is unsettled. Question 96's key joins the
    names the rules make right to those I marked right."""
    number, form = question["number"], question["answer_form"]
    split = {verdict: [] for verdict in MARKS.values()}
    for row, verdict in sorted(marks.items()):
        split[verdict].append(sheet.items[row - 1])
    out = {
        "number": number,
        "answer_form": form,
        "pool_size": len(question["pool"]),
        "marked": len(sheet.items) if sheet else 0,
        "made_under": made_under(question, rules_record),
    }
    keeps = question.get("key_keeps")
    if keeps:
        out["key_keeps"] = keeps
    right = list(split["right"])
    if number == comprules.QUESTION:
        by_rules = {
            tier: [e["name"] for e in rules_record["names"] if e["tier"] == tier]
            for tier in (comprules.RIGHT, comprules.WRONG)
        }
        out["by_the_rules"] = {
            "right": by_rules[comprules.RIGHT],
            "wrong": by_rules[comprules.WRONG],
        }
        right += by_rules[comprules.RIGHT]
    out["right"] = in_order(form, split["right"])
    out["wrong"] = in_order(form, split["wrong"])
    out["cant_tell"] = in_order(form, split["can't tell"])
    if keeps == LOWEST_MANA_VALUE:
        out["mana_values"] = {
            card["id"]: number_of(mana_value(card, mana_values))
            for card in in_order(form, split["right"] + split["can't tell"])
        }
    key, why = settle(form, right, split["can't tell"], keeps, mana_values)
    if key is None:
        out["unsettled"] = why
    else:
        out["key"] = key
    return out


def pooled(chosen_record: dict) -> list[dict]:
    return [q for q in chosen_record["questions"] if q.get("method") == "pooled"]


def record(
    chosen_record: dict,
    rules_record: dict,
    marked: dict[int, dict[int, str]],
    mana_values: dict[str, float],
) -> dict:
    """My marks on every pool, and each pooled question's key, with no card text and no
    notes: per question, the ids or names I marked right, wrong and can't tell, what the
    marks were made under, and the key, or why it is unsettled."""
    sheets = {sheet.number: sheet for sheet in plan(chosen_record, rules_record)}
    questions = [
        question_record(
            question,
            sheets.get(question["number"]),
            rules_record,
            marked.get(question["number"]) or {},
            mana_values,
        )
        for question in pooled(chosen_record)
    ]
    return {
        "snapshot": chosen_record["snapshot"],
        "rules": {key: rules_record["rules"][key] for key in ("file", "effective", "sha256")},
        "marked": sum(q["marked"] for q in questions),
        "questions": questions,
    }


def unsettled(marks_record: dict) -> list[int]:
    """The questions whose key waits on a ? being settled."""
    return [q["number"] for q in marks_record["questions"] if "unsettled" in q]


def stale(marks_record: dict, chosen_record: dict, rules_record: dict) -> list[str]:
    """Where recorded marks were made under another question text, answer form, rule,
    query or pool than the records hold now, or under other rules for question 96,
    question by question."""
    now = {q["number"]: made_under(q, rules_record) for q in pooled(chosen_record)}
    out = []
    recorded = {q.get("number"): q for q in marks_record.get("questions", [])}
    for number in sorted(set(now) | set(recorded), key=lambda n: (n is None, n)):
        if number not in recorded:
            out.append(f"question {number}: pooled now, but has no recorded marks")
        elif number not in now:
            out.append(f"question {number}: has recorded marks, but is not pooled now")
        else:
            was = recorded[number].get("made_under")
            was = was if isinstance(was, dict) else {}
            changed = [
                MADE_UNDER.get(key, key)
                for key in [*MADE_UNDER, *sorted(set(was) - set(MADE_UNDER))]
                if now[number].get(key) != was.get(key)
            ]
            if changed:
                said = " and ".join(filter(None, [", ".join(changed[:-1]), changed[-1]]))
                out.append(f"question {number}: marked under another {said}")
    return out


# How a check names each list of marks, and the other fields of a question it rebuilds.
LISTS = {"right": "right", "wrong": "wrong", "cant_tell": "?"}
FIELDS = {"marked": "count of rows to mark", "key_keeps": "rule for what its key keeps"}


def named(answer_form: str, entry: object) -> str:
    if answer_form == "cards" and isinstance(entry, dict):
        return str(entry.get("name"))
    return str(entry)


def marks_of(question: dict, sheet: Sheet | None, was: dict) -> tuple[dict[int, str], list[str]]:
    """The rows of a question's sheet with my mark on each, as the record of marks lists
    them, and where its lists don't cover the pool exactly: an entry that is no row of the
    sheet, a row in two lists or twice in one, or a row in none."""
    number, form = question["number"], question["answer_form"]
    items = sheet.items if sheet else ()
    rows = {
        (item["id"], item["name"]) if form == "cards" else item: row
        for row, item in enumerate(items, start=1)
    }
    marks: dict[int, str] = {}
    out = []
    for field, verdict in zip(LISTS, MARKS.values(), strict=True):
        entries = was.get(field)
        if not isinstance(entries, list):
            out.append(f"question {number}: it has no list of rows marked {LISTS[field]}")
            continue
        for entry in entries:
            try:
                row = rows.get((entry["id"], entry["name"]) if form == "cards" else entry)
            except (KeyError, TypeError):
                row = None
            if row is None:
                out.append(
                    f"question {number}: {named(form, entry)} is marked {LISTS[field]}, but "
                    "is no row of its sheet"
                )
            elif row in marks:
                out.append(f"question {number}: {named(form, entry)} is marked more than once")
            else:
                marks[row] = verdict
    missing = [item for row, item in enumerate(items, start=1) if row not in marks]
    if missing:
        out.append(
            f"question {number}: {len(missing)} of the {len(items)} rows of its sheet are in "
            f"none of its lists, the first {named(form, missing[0])}"
        )
    return marks, out


def differences_in(number: int, now: dict, was: dict) -> list[str]:
    """Where a recorded question is not what the records and its marks give."""
    where = f"question {number}:"
    out = []
    if "key" in now and "key" in was:
        if now["key"] != was["key"]:
            out.append(f"{where} its key is not the one its marks give")
    elif "key" in now:
        if "unsettled" in was:
            out.append(f"{where} it is recorded as unsettled, but its marks give it a key")
        else:
            out.append(f"{where} it is recorded without the key its marks give")
    elif "key" in was:
        out.append(f"{where} it is recorded with a key, but its marks leave it unsettled")
    elif "unsettled" not in was:
        out.append(f"{where} it is recorded with neither a key nor why it is unsettled")
    elif now["unsettled"] != was["unsettled"]:
        out.append(f"{where} its reason for being unsettled is not the one its marks give")
    for field in [*now, *(field for field in was if field not in now)]:
        if field in ("key", "unsettled", "made_under") or now.get(field) == was.get(field):
            continue
        if field == "by_the_rules":
            out.append(
                f"{where} its names right and wrong by the rules are not those the record of "
                "what the rules decide holds"
            )
        elif field == "mana_values":
            out.append(f"{where} the mana values it keeps are not those of the card files")
        elif field in LISTS:
            out.append(
                f"{where} its rows marked {LISTS[field]} are not in the order the score writes them"
            )
        else:
            said = FIELDS.get(field, field.replace("_", " "))
            out.append(f"{where} its {said} is not what the records give")
    return out


def check(
    marks_record: dict,
    chosen_record: dict,
    rules_record: dict,
    mana_values: dict[str, float],
) -> list[str]:
    """Everything in a record of marks that is not what the records and the marks
    themselves give, as plain lines: a fingerprint of what the marks were made under that
    no longer holds; lists of marks that don't cover a pool's sheet exactly, with nothing
    in two lists and nothing left out; question 96's names by the rules not those the rules
    decided; and any key, or reason a question is unsettled, other than the one its marks
    give, rebuilt with the same settle() and these mana values. Last, the whole record must
    be, field for field, the one the score writes from these marks."""
    questions = marks_record.get("questions") if isinstance(marks_record, dict) else None
    if not isinstance(questions, list) or not all(isinstance(q, dict) for q in questions):
        return ["it holds no list of questions, each with its marks"]
    out = stale(marks_record, chosen_record, rules_record)
    sheets = {sheet.number: sheet for sheet in plan(chosen_record, rules_record)}
    recorded = {q.get("number"): q for q in questions}
    marked: dict[int, dict[int, str]] = {}
    for question in pooled(chosen_record):
        number = question["number"]
        if number not in recorded:
            continue
        marks, problems = marks_of(question, sheets.get(number), recorded[number])
        marked[number] = marks
        if problems:
            out += problems
            continue
        try:
            now = question_record(question, sheets.get(number), rules_record, marks, mana_values)
        except ValueError as error:
            out.append(f"question {number}: {error}")
            continue
        out += differences_in(number, now, recorded[number])
    rows = sum(len(sheet.items) for sheet in sheets.values())
    if marks_record.get("marked") != rows:
        out.append(f"it counts {marks_record.get('marked')} marks, not the {rows} rows to mark")
    pin = {key: rules_record["rules"][key] for key in ("file", "effective", "sha256")}
    if marks_record.get("rules") != pin:
        out.append("the rules it rests on are not those the record of what they decide holds")
    if marks_record.get("snapshot") != chosen_record["snapshot"]:
        out.append("its snapshot is not the one the record of my 108 holds")
    if not out and record(chosen_record, rules_record, marked, mana_values) != marks_record:
        out.append("it is not, field for field, the record the score writes from its marks")
    return out


def recorded_mana_values(marks_record: dict) -> dict[str, float]:
    """The mana values a record of marks keeps, for keys that keep the lowest."""
    out: dict[str, float] = {}
    for question in marks_record.get("questions", []):
        out.update(question.get("mana_values", {}))
    return out
