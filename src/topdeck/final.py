"""The final run: the questions kept back until now, opened once.

Three sets are asked here that no contender has met before: the 144 held-back template questions,
the 40 held-back paraphrases, and those of my 108 that don't wait on my labels. The held-back ones
were sealed by their SHA-256 before any contender was written. Opening them writes both halves out
whole, beside the revision and the fingerprint of each contender's prompts, so anyone can work the
hashes out again.
From then on the prompts can't change: a prompt written after the opening could have been written
for the questions it opened.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path

from topdeck import golden, paraphrases, runs, scales
from topdeck.contest import (
    AGAIN,
    AGAIN_REPEATS,
    ONCE,
    OUT_OF_SCOPE,
    Question,
    from_golden,
    in_order,
    reworded,
)

RESULTS = Path("results/final.json")
OPENED = Path("results/opened.json")
CHOSEN = "chosen"  # the split of my own questions: they are on neither side
LABELLED = "labelled"  # these wait on labels I give once every system has answered
METHODS = ("proved", "pooled", "ruling", "cite or decline", "out of scope")
YES_OR_NO = ({"yes"}, {"no"})


class CantOpen(RuntimeError):
    """The sealed questions may not be opened, or not again. The message says why."""


def open_seals(
    golden_record: dict,
    golden_sealed: dict,
    reworded_record: dict,
    reworded_sealed: dict,
    asked_as: Mapping[str, dict],
) -> dict:
    """Both held-back halves, whole, once each is proved to be the one that was sealed."""
    for name, record, sealed, held in (
        ("questions", golden_record, golden_sealed, "questions"),
        ("paraphrases", reworded_record, reworded_sealed, "paraphrases"),
    ):
        if golden.digest(sealed.get(held)) != record["held_back_sha256"]:
            raise CantOpen(
                f"The held-back {name} at hand are not the ones that were sealed: their SHA-256 "
                "differs from the record's. Nothing was opened."
            )
    wrong = paraphrases.check(reworded_record, golden_record, reworded_sealed, golden_sealed)
    if wrong:
        raise CantOpen(f"The held-back paraphrases don't fit the questions: {wrong[0]}")
    return {
        **asked_as,
        "questions": golden_sealed["questions"],
        "paraphrases": reworded_sealed["paraphrases"],
    }


def check_opened(
    opened: dict, golden_record: dict, reworded_record: dict, asked_as: Mapping[str, dict]
) -> None:
    """What was opened must still be what was sealed, and the prompts those it was opened for."""
    for name, record in (("questions", golden_record), ("paraphrases", reworded_record)):
        if golden.digest(opened[name]) != record["held_back_sha256"]:
            raise CantOpen(f"The {name} in {OPENED} are not the ones that were sealed.")
    if any(opened[name] != now for name, now in asked_as.items()):
        raise CantOpen(
            "The sealed questions were opened for other prompts than these. A prompt changed since "
            "then may have been written for them, so it can't be scored on them."
        )


def write_opened(path: Path, opened: dict) -> None:
    """Written whole or not at all, and before the first question is asked."""
    path.parent.mkdir(parents=True, exist_ok=True)
    half = path.with_suffix(".half")
    with half.open("w", encoding="utf-8") as file:
        file.write(json.dumps(opened, indent=1, ensure_ascii=False) + "\n")
        file.flush()
        os.fsync(file.fileno())
    half.replace(path)


def final_side(opened: dict, chosen: dict, marks: dict) -> list[Question]:
    """Every question of the final run, in its fixed order. The 20 out-of-scope questions have no
    sides, so their answers from the tuning run stand."""
    held_back = [from_golden(entry) for entry in opened["questions"]]
    by_id = {question.id: question for question in held_back}
    again = [reworded(entry, by_id[entry["question_id"]]) for entry in opened["paraphrases"]]
    return in_order([*held_back, *again, *my_own(chosen, marks)])


# My own questions.


def chosen_id(number: int) -> str:
    return f"chosen-{number:03d}"


def my_own(chosen: dict, marks: dict) -> list[Question]:
    marked = {entry["number"]: entry["key"] for entry in marks["questions"]}
    return [
        Question(
            id=chosen_id(entry["number"]),
            text=entry["text"],
            group=entry["method"],
            split=CHOSEN,
            key=key_of(entry, marked.get(entry["number"])),
            twin=chosen_id(entry["twin"]) if entry.get("twin") else None,
        )
        for entry in chosen["questions"]
        if entry["method"] != LABELLED
    ]


def key_of(entry: dict, marked: dict | None = None) -> dict | None:
    """What an answer to one of my questions is held against. Most keys are of the kinds the
    template questions have. The others are named here, each with the rule that scores it."""
    method = entry["method"]
    if method == "out of scope":
        return None
    if method == "cite or decline":
        return {"kind": "by hand"}
    if method == "pooled":
        kind = marked["kind"]
        return {"kind": kind} | ({kind: marked[kind]} if kind != "none" else {})
    answer = _plain_kind(entry["answer"])
    if method == "ruling":
        return {"kind": "ruling", "answer": answer, "parts": entry["parts"]}
    return answer


def _plain_kind(answer: dict) -> dict:
    if answer["kind"] == "card_text" and "cards" in answer:
        return {"kind": "card_texts", "cards": answer["cards"]}
    if answer["kind"] != "values":
        return answer
    values = answer["values"]
    if set(values) in YES_OR_NO:
        return {"kind": "yes_or_no", "answer": values[0]}
    for between, alike in ((": ", False), (" and ", True)):
        pairs = [value.rpartition(between)[::2] for value in values]
        if all(first and second for first, second in pairs):
            first, second = ([*dict.fromkeys(side)] for side in zip(*pairs, strict=True))
            # Two cards of a pair can come in either order. A card and its keyword can't.
            sides = [sorted({*first, *second})] * 2 if alike else [first, second]
            return {"kind": "pairs", "pairs": [list(pair) for pair in pairs], "sides": sides}
    return answer


# The final table.


def sides(
    asked: list[Question],
    files: dict[str, runs.RunFile],
    tuning: list[Question],
    tuning_files: dict[str, runs.RunFile],
    answers: dict[str, list[dict]],
) -> dict[str, tuple[list[Question], list[dict], list[dict]]]:
    """Each contender's questions in the table, the row of each and the kept lines to find their
    answers in. Of a question asked three times, it is the first answer that was scored."""
    unanswerable = [question for question in tuning if question.group == OUT_OF_SCOPE]
    return {
        letter: (
            [*asked, *unanswerable],
            answers[letter],
            [
                *file.lines,
                *(line for line in tuning_files[letter].lines if line["repeat"] == ONCE[0]),
            ],
        )
        for letter, file in files.items()
    }


def table(
    asked: list[Question],
    files: dict[str, runs.RunFile],
    tuning: list[Question],
    tuning_files: dict[str, runs.RunFile],
    left_out: set[str],
) -> dict:
    """The record of the final run. The held-back template questions carry the table and every
    verdict. My own questions stand beside them, by the way each is scored, and settle nothing:
    they are too few of a kind. `left_out` names the templates about something contender C's
    filters leave out."""
    held_back = [question for question in asked if question.split != CHOSEN]
    mine = [question for question in asked if question.split == CHOSEN]
    unanswerable = [question for question in tuning if question.group == OUT_OF_SCOPE]
    again = tuning[:AGAIN]
    contenders, rows, chosen_rows = {}, {}, {}
    for letter, file in files.items():
        before = tuning_files[letter]
        rows[letter] = scales.score(held_back, file.lines) + scales.score(
            unanswerable, before.lines
        )
        chosen_rows[letter] = scales.score(mine, file.lines)
        contenders[letter] = {
            "replies": file.path.name,
            "settings": file.settings,
            **scales.grid([*held_back, *unanswerable], rows[letter]),
            "chosen": {
                method: scales.cell([row for row in chosen_rows[letter] if row["group"] == method])
                for method in METHODS
            },
            "asked_three_times": scales.wobble(again, before.lines, (*ONCE, *AGAIN_REPEATS)),
        }
    return {
        "questions": {
            "held_back": len(held_back),
            "chosen": len(mine),
            "out_of_scope_from_the_tuning_run": len(unanswerable),
        },
        "contenders": contenders,
        "comparisons": scales.comparisons(held_back, rows),
        "by_reach": scales.by_reach(held_back, rows, left_out),
        "answers": {letter: rows[letter] + chosen_rows[letter] for letter in rows},
    }
