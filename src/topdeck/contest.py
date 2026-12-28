"""The contest: which questions are asked, in which order, and of whom.

Until the final run only the tuning side is asked: the 144 tuning questions, the 40 that ask some
of them again in other words, and the 20 out-of-scope questions, which have no sides. A held-back
question is refused before anything is asked, whoever hands it in. The final run is in final.py.

The order is fixed and mixed: one question of each kind in turn, and within a kind by a hash of
its id. So the first 20 are a fair sample of the whole, which is how a run is priced before it is
paid for, and their answers are kept and count.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from topdeck import claude, contenders, golden, runs
from topdeck.freenumbers import TUNING, HeldBackRefused

OUT_OF_SCOPE = "out_of_scope"
GROUPS = (*golden.TYPES, OUT_OF_SCOPE)
SAMPLE = 20  # the answers a run is priced on
ONCE = (1,)
AGAIN = 50  # how many questions are asked two more times, to see how far answers move by themselves
AGAIN_REPEATS = (2, 3)


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    group: str  # its type, or out of scope
    split: str
    key: dict | None = None  # the true answer; an out-of-scope question has none
    template: str | None = None
    twin: str | None = None  # for a None question, the Filter question it was made from
    rewords: str | None = None  # for a paraphrase, the question it asks again

    @property
    def kind(self) -> str:
        return "paraphrase" if self.rewords else self.group


def tuning_side(golden_record: dict, paraphrases: dict, out_of_scope: dict) -> list[Question]:
    """Every question that may be asked before the final run."""
    asked = [from_golden(one) for one in golden_record["questions"] if one["split"] == TUNING]
    originals = {question.id: question for question in asked}
    again = [reworded(one, originals[one["question_id"]]) for one in paraphrases["tuning"]]
    unanswerable = [
        Question(one["id"], one["text"], OUT_OF_SCOPE, TUNING) for one in out_of_scope["questions"]
    ]
    return in_order([*asked, *again, *unanswerable])


def from_golden(entry: dict) -> Question:
    return Question(
        id=entry["id"],
        text=entry["text"],
        group=entry["type"],
        split=entry["split"],
        key=entry["answer"],
        template=entry["template"],
        twin=entry.get("twin"),
    )


def reworded(entry: dict, original: Question) -> Question:
    """A paraphrase, which has its original's answer."""
    return replace(
        original,
        id=f"{original.id}-again",
        text=entry["paraphrase"],
        split=entry["split"],
        rewords=original.id,
    )


def in_order(questions: list[Question]) -> list[Question]:
    """One of each kind in turn, and within a kind by a hash of the id."""
    piles: dict[str, list[Question]] = {}
    for question in sorted(questions, key=lambda q: hashlib.sha256(q.id.encode()).hexdigest()):
        piles.setdefault(question.kind, []).append(question)
    first = [kind for kind in (*GROUPS, "paraphrase") if kind in piles]
    kinds = [*first, *sorted(set(piles) - set(first))]
    longest = max(map(len, piles.values()), default=0)
    return [
        piles[kind][turn] for turn in range(longest) for kind in kinds if turn < len(piles[kind])
    ]


def texts_of(question: Question) -> tuple[str, ...]:
    """The cards whose texts a question asks for side by side. Only one question does."""
    key = question.key or {}
    return tuple(card["id"] for card in key["cards"]) if key.get("kind") == "card_texts" else ()


def refuse_held_back(questions: list[Question], sides: tuple[str, ...] = (TUNING,)) -> None:
    for question in questions:
        if question.split not in sides:
            raise HeldBackRefused(
                "Only the tuning side may be asked before the final run, and one question here "
                f"is not on it: {question.id}."
            )


def run_name(run: str, version: int = 1) -> str:
    """What the files of a run are called. They all lie in one folder, so one cap holds over the
    spending of every version."""
    return run if version == 1 else f"v{version}-{run}"


def run_path(letter: str, revision: int, folder: Path = runs.FOLDER, run: str = "tuning") -> Path:
    return folder / f"{run}-{letter}-r{revision}.jsonl"


def open_files(
    letters: tuple[str, ...],
    prompts: contenders.Prompts,
    folder: Path = runs.FOLDER,
    run: str = "tuning",
) -> dict[str, runs.RunFile]:
    """Each contender's file for the last logged revision of what it is told."""
    return {
        letter: runs.RunFile(
            run_path(letter, contenders.revision(letter, prompts), folder, run),
            contenders.fingerprint(letter, prompts),
        )
        for letter in letters
    }


def ask(
    questions: list[Question],
    files: dict[str, runs.RunFile],
    prompts: contenders.Prompts,
    model: claude.Model,
    cards: contenders.Cards,
    purse: runs.Purse,
    told: Callable[[int, int], None] | None = None,
    stopping: Callable[[], None] | None = None,
    workers: int = runs.WORKERS,
    repeats: tuple[int, ...] = ONCE,
    opened: bool = False,
    sides: tuple[str, ...] = (TUNING,),
    **waiting,
) -> dict[str, str]:
    """Ask every contender every question it hasn't answered yet, and keep the answers. What
    comes back is the questions that got no reply this time, each with the reason. The
    contenders take turns, so a run cut short has asked each of them nearly the same. Only the
    final run says that the held-back side was opened, and only a run that names another side in
    `sides` may ask what is on it."""
    if not opened:
        refuse_held_back(questions, sides)

    def job(letter: str, question: Question, repeat: int) -> Callable[[], str]:
        def answer() -> str:
            file = files[letter]
            asker = runs.Asker(model, file, purse, question.id, repeat, **waiting)
            answered = contenders.CONTENDERS[letter](question.text, prompts, asker, cards)
            file.add(
                contenders.answer_line(question.id, repeat, answered, cards, texts_of(question))
            )
            return answered.stop_reason

        return answer

    jobs = [
        (
            f"{letter} on {question.id}" + (f", time {repeat}" if repeats != ONCE else ""),
            job(letter, question, repeat),
        )
        for repeat in repeats
        for question in questions
        for letter, file in files.items()
        if (question.id, repeat) not in file.answers
    ]
    return runs.ask_all(jobs, purse, workers, told, stopping)


def estimate(
    questions: list[Question], file: runs.RunFile, repeats: tuple[int, ...] = ONCE
) -> float | None:
    """What asking one contender every question is likely to cost, from the answers it has given
    to these: each kind at the average its own answers cost. None until each kind has one."""
    spent: dict[tuple[str, int], float] = {}
    for line in file.lines:
        one = line["question"], line["repeat"]
        spent[one] = spent.get(one, 0.0) + line.get("cost", 0.0)
    total = 0.0
    for kind in {question.kind for question in questions}:
        those = {question.id for question in questions if question.kind == kind}
        paid = [spent[one] for one in file.answers if one[0] in those]
        if not paid:
            return None
        total += sum(paid) / len(paid) * len(those) * len(repeats)
    return total
