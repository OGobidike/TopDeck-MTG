"""80 paraphrases of template questions, to measure how much the wording alone moves a
score: 40 of tuning questions and 40 of held-back ones.

A paraphrase asks what its original asks, in other words, and its true answer is its
original's, found by the original's id; no answer is copied here. A paraphrase stays on its
original's side of the split. The held-back 40 are sealed exactly as the held-back
questions are: the record keeps only their question ids and one SHA-256 over the whole
held-back half, the same canonical JSON golden.digest hashes, and the half in full goes to
a file Git ignores. The hash proves the half unchanged; it doesn't hide it from anyone who
holds the file.
"""

from __future__ import annotations

import re
from pathlib import Path

from topdeck import golden

PARAPHRASES = Path("results/paraphrases.json")
SEALED = Path("sealed/paraphrases-held-back.json")
# How many paraphrases sit on each side of the split.
PER_SIDE = 40
SIDES = (golden.TUNING, golden.HELD_BACK)
# What a written paraphrase holds, and what each one in the record holds: the type is
# read from the golden record, never written by hand.
WRITTEN = ("question_id", "split", "original", "paraphrase", "why")
KEPT = ("question_id", "type", "split", "original", "paraphrase", "why")


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def questions_of(golden_record: dict, golden_sealed: dict | None = None) -> dict[str, dict]:
    """Every golden question by id: the tuning ones whole, from the record, and the
    held-back ones whole only when their sealed file is at hand and its hash is the
    record's; otherwise each held-back one as the record keeps it, by id alone."""
    found = {question["id"]: question for question in golden_record.get("questions", [])}
    if golden_sealed and golden_sealed.get("held_back_sha256") == golden_record.get(
        "held_back_sha256"
    ):
        if golden.digest(golden_sealed["questions"]) == golden_record["held_back_sha256"]:
            found |= {question["id"]: question for question in golden_sealed["questions"]}
    return found


def problems(paraphrases: list[dict], questions: dict[str, dict], whole: bool = True) -> list[str]:
    """Everything wrong with a set of paraphrases, checked against the golden questions.
    With `whole`, it must be the whole set: 40 on each side."""
    found = []
    seen: set[str] = set()
    for entry in paraphrases:
        question_id = entry.get("question_id", "?")
        where = f"the paraphrase of {question_id}"
        if set(entry) - set(KEPT) or not set(WRITTEN) <= set(entry):
            found.append(f"{where}: holds {sorted(entry)}, not {list(WRITTEN)}")
            continue
        if question_id in seen:
            found.append(f"{where}: a question has one paraphrase, not two")
        seen.add(question_id)
        original = questions.get(question_id)
        if original is None:
            found.append(f"{where}: no golden question has that id")
            continue
        if entry["split"] != original["split"]:
            found.append(f"{where}: it sits on another side than its original")
        if "type" in entry and entry["type"] != original["type"]:
            found.append(f"{where}: its type is not its original's")
        if "text" in original and entry["original"] != original["text"]:
            found.append(f"{where}: its original is not the golden question's words")
        if _plain(entry["paraphrase"]) == _plain(entry["original"]):
            found.append(f"{where}: it repeats its original")
        if not entry["paraphrase"].strip() or not entry["why"].strip():
            found.append(f"{where}: it is empty, or says nothing of why it means the same")
    if whole:
        for side in SIDES:
            count = sum(entry.get("split") == side for entry in paraphrases)
            if count != PER_SIDE:
                found.append(f"{count} paraphrases sit on the {side} side, not {PER_SIDE}")
    return found


def kept(entry: dict, questions: dict[str, dict]) -> dict:
    """A paraphrase as the record keeps it, with its original's type."""
    out = {name: entry[name] for name in WRITTEN}
    out["type"] = questions[entry["question_id"]]["type"]
    return {name: out[name] for name in KEPT}


def seal(paraphrases: list[dict], golden_record: dict) -> tuple[dict, dict]:
    """The record for the repo, and the held-back half in full for a file Git ignores.

    The record keeps the tuning paraphrases whole, and of the held-back ones only their
    question ids, in order, with one SHA-256 over the whole held-back half."""
    ordered = sorted(paraphrases, key=lambda entry: entry["question_id"])
    held = [entry for entry in ordered if entry["split"] == golden.HELD_BACK]
    overall = golden.digest(held)
    record = {
        "snapshot": golden_record.get("snapshot"),
        "golden_held_back_sha256": golden_record.get("held_back_sha256"),
        "per_side": PER_SIDE,
        "held_back_sha256": overall,
        "tuning": [entry for entry in ordered if entry["split"] == golden.TUNING],
        "held_back": [entry["question_id"] for entry in held],
    }
    sealed = {"held_back_sha256": overall, "paraphrases": held}
    return record, sealed


def check(
    record: dict,
    golden_record: dict,
    sealed: dict | None = None,
    golden_sealed: dict | None = None,
) -> list[str]:
    """Where the record, and the sealed half when it is at hand, fail. The tuning half is
    checked whole against the golden questions; the held-back half by its ids, which
    must be held-back golden questions, and, with its sealed file, by its hash."""
    found = []
    questions = questions_of(golden_record, golden_sealed)
    if record.get("golden_held_back_sha256") != golden_record.get("held_back_sha256"):
        found.append("the record was made against another golden record")
    if record.get("per_side") != PER_SIDE:
        found.append(f"the record holds {record.get('per_side')!r} on each side, not {PER_SIDE}")
    tuning = record.get("tuning", [])
    found += problems(tuning, questions, whole=False)
    for entry in tuning:
        if entry.get("split") != golden.TUNING:
            found.append(f"the paraphrase of {entry.get('question_id')}: held back, yet in full")
        if list(entry) != list(KEPT):
            found.append(f"the paraphrase of {entry.get('question_id')}: holds {list(entry)}")
    held = record.get("held_back", [])
    if not all(isinstance(question_id, str) for question_id in held):
        found.append("the held-back half keeps more than its question ids")
        return found
    if held != sorted(held) or len(set(held)) != len(held):
        found.append("the held-back ids are not each once, in order")
    for question_id in held:
        original = questions.get(question_id)
        if original is None or original["split"] != golden.HELD_BACK:
            found.append(f"the paraphrase of {question_id}: not a held-back golden question")
    for side, count in ((golden.TUNING, len(tuning)), (golden.HELD_BACK, len(held))):
        if count != PER_SIDE:
            found.append(f"{count} paraphrases sit on the {side} side, not {PER_SIDE}")
    if [entry["question_id"] for entry in tuning] != sorted(e["question_id"] for e in tuning):
        found.append("the tuning paraphrases are not in order")
    if sealed is None:
        return found
    paraphrases = sealed.get("paraphrases", [])
    if golden.digest(paraphrases) != record.get("held_back_sha256"):
        found.append("the sealed held-back paraphrases do not match the record's hash")
    elif sealed.get("held_back_sha256") != record.get("held_back_sha256"):
        found.append("the sealed file names another hash than the record")
    if [entry.get("question_id") for entry in paraphrases] != held:
        found.append("the sealed held-back paraphrases are not the record's ids")
    found += problems(paraphrases, questions, whole=False)
    return found
