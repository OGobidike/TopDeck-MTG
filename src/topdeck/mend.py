"""The check of version 2's instructions, before anything else is asked under them.

Version 1's answers showed two faults in contender D. It cited a source it was never given, and it
answered most of my 13 ruling questions from memory, writing no query for 6 of them. Version 2's
instructions are written to end both.
Whether they do is seen on 33 questions, my 13 on rulings and the first 20 of the tuning side,
beside what D answered to the same 33 in version 1.

What counts as mended is set here, before the run. All 33 were open when these instructions were
written, so a better score on them is no proof that D is better at anything.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

from topdeck import contest, scales
from topdeck.contest import Question

RESULTS = Path("results/v2-mend.json")
LETTERS = ("D",)
LEAST_WITH_ROWS = 12  # of the 13 ruling questions, how many D must have rows of its own for
MOST_LOST = 1  # how many fewer of the 20 D may get right, as answers move a little by themselves
MOST_SILENT = 2  # and how many fewer of them may cite a source: version 1's repeats gave 18, 18, 17


def questions(tuning: list[Question], mine: list[Question]) -> list[Question]:
    """Each is judged by itself. Elsewhere a right "none" counts only beside its twin, and here
    the twin may not be among those asked."""
    rulings = [question for question in mine if question.group == "ruling"]
    return [replace(question, twin=None) for question in (*rulings, *tuning[: contest.SAMPLE])]


def measured(questions: list[Question], lines: Iterable[dict]) -> dict[str, dict]:
    """What the check counts, for the ruling questions and for the others."""
    lines = list(lines)
    rows = scales.score(questions, lines)
    first = {
        line["question"]: line for line in lines if line["line"] == "answer" and line["repeat"] == 1
    }

    def part(those: list[dict]) -> dict:
        answers = [first[row["id"]] for row in those]
        return {
            "questions": len(those),
            "whole_answers": sum(line["form"] is not None for line in answers),
            "wrote_a_query": sum(bool(line["query"]["written"]) for line in answers),
            "had_rows": sum(map(_had_rows, answers)),
            "cite_a_source": sum("cited" in row for row in those),
            "cite_what_was_not_given": sum(row.get("cited_unseen", 0) > 0 for row in those),
            "right": sum(row["right"] for row in those),
            "cost": round(sum(row["cost"] for row in those), 4),
        }

    tuning = [row for row in rows if row["group"] != "ruling"]
    # No bar: the new words on rulings could spoil a query that needs none, and this shows it.
    true_rows = sum(bool(row.get("query_right")) for row in tuning)
    return {
        "rulings": part([row for row in rows if row["group"] == "ruling"]),
        "tuning": part(tuning) | {"brought_the_true_rows": true_rows},
    }


def _had_rows(line: dict) -> bool:
    """Whether D answered with rows of its own before it. A query that was refused, or that
    brought nothing back, leaves it to answer from memory, as no query does."""
    found = line["query"]["found"]
    return line["form"] is not None and found is not None and found["rows"] > 0


def bars(before: dict[str, dict], after: dict[str, dict]) -> dict[str, bool]:
    """What D must do to count as mended, and whether it did. An answer that cites nothing names
    no wrong source either, so the first bar also says how many must cite one."""
    rulings, tuning = after["rulings"], after["tuning"]
    wrong = sum(part["cite_what_was_not_given"] for part in after.values())
    cited = before["rulings"]["cite_a_source"], before["tuning"]["cite_a_source"] - MOST_SILENT
    return {
        f"D cites nothing it was not given, and cites a source in at least {cited[0]} of the "
        f"{rulings['questions']} ruling questions and {cited[1]} of the {tuning['questions']} "
        "tuning questions": wrong == 0
        and rulings["cite_a_source"] >= cited[0]
        and tuning["cite_a_source"] >= cited[1],
        f"D has rows from a query of its own for at least {LEAST_WITH_ROWS} of the "
        f"{rulings['questions']} ruling questions": rulings["had_rows"] >= LEAST_WITH_ROWS,
        f"D gets at most {MOST_LOST} fewer of the {tuning['questions']} tuning questions right "
        "than in version 1": tuning["right"] >= before["tuning"]["right"] - MOST_LOST,
    }


def result(
    questions: list[Question], before: Iterable[dict], tries: dict[int, Iterable[dict]]
) -> dict:
    """The record of the check: D's kept replies in version 1, and those under each wording of
    version 2's instructions that was tried, so a miss stays on record beside what followed."""
    was = measured(questions, before)
    found = []
    for revision, lines in tries.items():
        now = measured(questions, lines)
        met = bars(was, now)
        found.append({"revision": revision, "after": now, "bars": met, "mended": all(met.values())})
    return {"before": was, "tries": found}


def checked(record: Path, revision: int, fingerprint: str) -> bool:
    """Whether the record holds a check of D under these very instructions, met or missed."""
    if not record.exists():
        return False
    tries = json.loads(record.read_text(encoding="utf-8"))["tries"]
    return any((one["revision"], one["fingerprint"]) == (revision, fingerprint) for one in tries)


def stands(record: Path, revision: int) -> bool:
    """Whether the rest may be asked under a revision whose check is on record. The first ones may
    go on with a bar missed. One that follows a revision that met every bar may not, since it
    would take the place of a better one."""
    tries = json.loads(record.read_text(encoding="utf-8"))["tries"]
    before = any(one["mended"] for one in tries if one["revision"] < revision)
    return not before or any(one["mended"] for one in tries if one["revision"] == revision)
