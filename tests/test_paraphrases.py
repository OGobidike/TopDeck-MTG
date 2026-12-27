"""The 80 paraphrases: the record, the seal on its held-back half, and the check that keeps
each paraphrase on its original's side, with its original's answer and no copy of it."""

import json
from pathlib import Path

import pytest
from conftest import repo_texts

from topdeck import failures, final, golden, paraphrases, runs

ROOT = Path(__file__).parent.parent


@pytest.fixture(scope="module")
def record() -> dict:
    return json.loads((ROOT / paraphrases.PARAPHRASES).read_text())


@pytest.fixture(scope="module")
def golden_record() -> dict:
    return json.loads((ROOT / "results/golden.json").read_text())


def sealed_file(path: Path) -> dict | None:
    return json.loads(path.read_text()) if path.is_file() else None


def test_the_record_passes_its_own_check(record, golden_record):
    held = sealed_file(ROOT / paraphrases.SEALED)
    golden_held = sealed_file(ROOT / "sealed/golden-held-back.json")
    assert paraphrases.check(record, golden_record, held, golden_held) == []


def test_forty_sit_on_each_side_each_on_its_originals_side(record, golden_record):
    questions = {q["id"]: q for q in golden_record["questions"]}
    assert len(record["tuning"]) == len(record["held_back"]) == record["per_side"] == 40
    for entry in record["tuning"]:
        assert questions[entry["question_id"]]["split"] == entry["split"] == "tuning"
        assert entry["original"] == questions[entry["question_id"]]["text"]
        assert entry["type"] == questions[entry["question_id"]]["type"]
    for question_id in record["held_back"]:
        assert questions[question_id]["split"] == "held_back"
    assert record["golden_held_back_sha256"] == golden_record["held_back_sha256"]


def test_no_answer_is_copied_into_the_record(record):
    assert '"answer":' not in json.dumps(record)
    for entry in record["tuning"]:
        assert list(entry) == list(paraphrases.KEPT)


def test_no_held_back_paraphrase_is_in_the_repo(record):
    """The record keeps the held-back half as ids alone. Where the sealed half is at hand,
    none of its words is in any file of the repo either, until the final run opens it. Then it
    is in what that run opened, was answered and got wrong, and nowhere else."""
    assert all(isinstance(question_id, str) for question_id in record["held_back"])
    assert len(record["held_back_sha256"]) == 64
    held = sealed_file(ROOT / paraphrases.SEALED)
    if held is None:
        return
    assert golden.digest(held["paraphrases"]) == record["held_back_sha256"]
    secrets = {entry["paraphrase"] for entry in held["paraphrases"]}
    secrets |= {entry["why"] for entry in held["paraphrases"]}
    opened = ROOT / final.OPENED
    may_hold = {opened, ROOT / failures.FAILURES_PAGE} if opened.exists() else set()
    for path, text in repo_texts(ROOT):
        replies = path.parent == ROOT / runs.FOLDER and path.name.startswith("final-")
        if path in may_hold or (may_hold and replies):
            continue
        for secret in secrets:
            assert secret not in text and json.dumps(secret)[1:-1] not in text, path


# ------------------------------------------------------------------ on an invented golden record

GOLDEN = {
    "snapshot": "2026-11-21",
    "questions": [
        {"id": "filter-01-1", "type": "filter", "split": "tuning", "text": "Which red Goblins?"},
        {"id": "count-02-1", "type": "count", "split": "held_back"},
    ],
}
GOLDEN_HELD = [
    {"id": "count-02-1", "type": "count", "split": "held_back", "text": "How many green Elves?"}
]
WRITTEN = [
    {
        "question_id": "filter-01-1",
        "split": "tuning",
        "original": "Which red Goblins?",
        "paraphrase": "Name the Goblins that are red.",
        "why": "Same two conditions.",
    },
    {
        "question_id": "count-02-1",
        "split": "held_back",
        "original": "How many green Elves?",
        "paraphrase": "What is the number of Elves that are green?",
        "why": "Same count.",
    },
]


@pytest.fixture
def invented(monkeypatch) -> tuple[dict, dict]:
    """A golden record of one tuning and one held-back question, sealed, with one
    paraphrase of each wanted."""
    monkeypatch.setattr(paraphrases, "PER_SIDE", 1)
    digest = golden.digest(GOLDEN_HELD)
    return {**GOLDEN, "held_back_sha256": digest}, {
        "held_back_sha256": digest,
        "questions": GOLDEN_HELD,
    }


def test_the_seal_keeps_only_ids_and_one_hash_and_catches_a_change(invented):
    golden_record, golden_held = invented
    questions = paraphrases.questions_of(golden_record, golden_held)
    assert paraphrases.problems(WRITTEN, questions) == []
    kept = [paraphrases.kept(entry, questions) for entry in WRITTEN]
    record, sealed = paraphrases.seal(kept, golden_record)
    assert record["held_back"] == ["count-02-1"]
    assert "number of Elves" not in json.dumps(record)
    assert record["held_back_sha256"] == golden.digest(sealed["paraphrases"])
    assert paraphrases.check(record, golden_record, sealed, golden_held) == []
    assert paraphrases.check(record, golden_record) == []
    sealed["paraphrases"][0]["paraphrase"] = "How many Elves are green?"
    assert paraphrases.check(record, golden_record, sealed, golden_held) == [
        "the sealed held-back paraphrases do not match the record's hash"
    ]


def test_a_paraphrase_off_its_side_off_its_original_or_repeating_it_is_refused(invented):
    golden_record, golden_held = invented
    questions = paraphrases.questions_of(golden_record, golden_held)
    tuning, held = WRITTEN
    found = paraphrases.problems(
        [
            {**tuning, "split": "held_back", "original": "Which red Elves?"},
            {**held, "paraphrase": "How many GREEN elves?!"},
            {**held},
        ],
        questions,
    )
    assert found == [
        "the paraphrase of filter-01-1: it sits on another side than its original",
        "the paraphrase of filter-01-1: its original is not the golden question's words",
        "the paraphrase of count-02-1: it repeats its original",
        "the paraphrase of count-02-1: a question has one paraphrase, not two",
        "0 paraphrases sit on the tuning side, not 1",
        "3 paraphrases sit on the held_back side, not 1",
    ]


def test_a_paraphrase_carrying_an_answer_or_an_unknown_id_is_refused(invented):
    golden_record, golden_held = invented
    questions = paraphrases.questions_of(golden_record, golden_held)
    tuning, held = WRITTEN
    found = paraphrases.problems(
        [{**tuning, "answer": {"kind": "none"}}, {**held, "question_id": "count-09-9"}], questions
    )
    assert found[0].startswith("the paraphrase of filter-01-1: holds ['answer', ")
    assert found[1] == "the paraphrase of count-09-9: no golden question has that id"


def test_without_the_sealed_golden_half_the_held_back_originals_are_ids_alone(invented):
    golden_record, golden_held = invented
    assert "text" not in paraphrases.questions_of(golden_record)["count-02-1"]
    wrong = {**golden_held, "held_back_sha256": "0" * 64}
    assert "text" not in paraphrases.questions_of(golden_record, wrong)["count-02-1"]
    assert paraphrases.questions_of(golden_record, golden_held)["count-02-1"]["text"]


def test_the_command_records_then_checks_with_and_without_the_sealed_half(
    invented, tmp_path, capsys
):
    from topdeck.cli import check_paraphrases

    golden_record, golden_held = invented
    golden_file, golden_sealed = tmp_path / "golden.json", tmp_path / "golden-held.json"
    golden_file.write_text(json.dumps(golden_record))
    golden_sealed.write_text(json.dumps(golden_held))
    source = tmp_path / "all.json"
    source.write_text(json.dumps(WRITTEN))
    results, sealed = tmp_path / "paraphrases.json", tmp_path / "sealed" / "held.json"
    files = {"golden_results": golden_file, "golden_sealed": golden_sealed}
    assert check_paraphrases(results, sealed, source=source, **files) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == f"Recorded in {results}."
    assert check_paraphrases(results, sealed, **files) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        f"All 2 paraphrases match {results}: the 1 for tuning whole, the 1 held back by their hash."
    )
    sealed.unlink()
    golden_sealed.unlink()
    assert check_paraphrases(results, sealed, **files) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        f"The 1 tuning paraphrases match {results} whole, and the 1 held back match by their "
        f"ids; {sealed} is not here, so their hash was not checked."
    )
    assert check_paraphrases(results, sealed, source=source, **files) == 1
    assert "can't be checked against them" in capsys.readouterr().out
    record = json.loads(results.read_text())
    record["tuning"][0]["split"] = "held_back"
    results.write_text(json.dumps(record))
    assert check_paraphrases(results, sealed, **files) == 1
    said = capsys.readouterr().out.strip().splitlines()
    assert "it sits on another side than its original" in "\n".join(said)
    assert said[-1] == f"The paraphrases do not match {results}."
