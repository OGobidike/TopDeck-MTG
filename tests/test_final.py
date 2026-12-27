"""The final run: which questions it asks, what opens them, and the table it ends in."""

import json
from collections import Counter

import pytest

from topdeck import contest, final, golden, ground, paraphrases, runs
from topdeck.contest import Question
from topdeck.final import key_of


@pytest.fixture
def recorded(root):
    def read(name):
        return json.loads((root / "results" / f"{name}.json").read_text(encoding="utf-8"))

    return read


@pytest.fixture
def mine(recorded):
    asked = final.my_own(recorded("chosen"), recorded("pool_marks"))
    return {question.id: question for question in asked}


# My own questions, and what each answer is held against.


def test_every_question_of_mine_is_asked_but_the_six_that_wait_for_my_labels(mine, recorded):
    assert len(mine) == 102
    assert Counter(question.group for question in mine.values()) == {
        "proved": 37,
        "pooled": 18,
        "ruling": 13,
        "cite or decline": 21,
        "out of scope": 13,
    }
    assert set(final.METHODS) == {question.group for question in mine.values()}
    left_out = {entry["number"] for entry in recorded("chosen")["questions"]} - {
        int(name.removeprefix("chosen-")) for name in mine
    }
    assert left_out == {13, 36, 86, 90, 103, 106}
    # They stand on neither side, so no rule about the sides can let one through by chance.
    assert {question.split for question in mine.values()} == {"chosen"}


def test_each_of_my_questions_is_asked_in_the_words_it_was_chosen_in(mine, root):
    words = {
        f"chosen-{one.number:03d}": one.text for one in ground.read_questions(root / ground.CHOSEN)
    }
    assert len(words) == 108
    assert all(question.text == words[name] for name, question in mine.items())


def test_the_kinds_of_key_my_questions_have(mine):
    kinds = Counter(question.key and question.key["kind"] for question in mine.values())
    assert kinds == {
        "cards": 26,
        "by hand": 21,
        "ruling": 13,
        None: 13,
        "none": 7,
        "yes_or_no": 5,
        "values": 5,
        "artists": 4,
        "count": 3,
        "pairs": 2,
        "sets": 2,
        "card_texts": 1,
    }
    asked_for_an_answer = {name for name, question in mine.items() if question.key is None}
    assert asked_for_an_answer == {
        name for name, question in mine.items() if question.group == "out of scope"
    }


def test_the_one_none_with_a_twin_among_mine_names_it(mine):
    assert {name: question.twin for name, question in mine.items() if question.twin} == {
        "chosen-030": "chosen-029"
    }


def test_the_five_yes_or_no_answers_are_known_for_what_they_are(mine):
    said = {
        name: question.key["answer"]
        for name, question in mine.items()
        if question.key and question.key["kind"] == "yes_or_no"
    }
    assert said == {
        "chosen-008": "yes",
        "chosen-016": "yes",
        "chosen-032": "no",
        "chosen-035": "yes",
        "chosen-043": "yes",
    }


def test_the_two_answers_made_of_pairs_are_taken_apart(mine):
    partners, keywords = mine["chosen-034"].key, mine["chosen-066"].key
    assert (len(partners["pairs"]), len(keywords["pairs"])) == (11, 10)
    assert ["Akiri, Line-Slinger", "Silas Renn, Seeker Adept"] in partners["pairs"]
    # Either partner may be named first, so both places take either name.
    assert partners["sides"][0] == partners["sides"][1]
    assert ["Akroma, Angel of Fury", "Flying"] in keywords["pairs"]
    assert (
        {one for one, _ in keywords["pairs"]}
        == set(keywords["sides"][0])
        == {
            "Akroma, Angel of Fury",
            "Akroma, Angel of Wrath",
        }
    )
    assert "Flying" in keywords["sides"][1]


def test_the_question_about_two_cards_wants_both_texts(mine):
    key = mine["chosen-048"].key
    assert key["kind"] == "card_texts"
    assert [card["name"] for card in key["cards"]] == ["Chain Lightning", "Lightning Bolt"]


def test_a_pooled_question_is_held_against_my_marks(mine, recorded):
    keys = {entry["number"]: entry["key"] for entry in recorded("pool_marks")["questions"]}
    pooled = {name: question for name, question in mine.items() if question.group == "pooled"}
    assert len(pooled) == len(keys) == 18
    assert pooled["chosen-083"].key == {"kind": "cards", "cards": keys[83]["cards"]}
    assert len(pooled["chosen-083"].key["cards"]) == 52
    assert pooled["chosen-017"].key == {"kind": "none"}
    assert pooled["chosen-070"].key == {"kind": "values", "values": keys[70]["values"]}


def test_a_ruling_question_keeps_each_part_and_what_may_be_cited_for_it(mine):
    rulings = {name: question.key for name, question in mine.items() if question.group == "ruling"}
    answers = Counter(key["answer"]["kind"] for key in rulings.values())
    assert answers == {"yes_or_no": 7, "cited": 4, "count": 2}
    assert {name for name, key in rulings.items() if len(key["parts"]) == 2} == {
        "chosen-040",
        "chosen-094",
    }
    assert rulings["chosen-087"]["answer"] == {"kind": "count", "count": 0}
    probe = rulings["chosen-025"]["parts"][0]
    assert (len(probe["rulings"]), len(probe["texts"])) == (0, 1)


@pytest.mark.parametrize(
    ("values", "key"),
    [
        (["yes"], {"kind": "yes_or_no", "answer": "yes"}),
        # Words that only look like it stay as they are.
        (["yes", "no"], {"kind": "values", "values": ["yes", "no"]}),
        (["green"], {"kind": "values", "values": ["green"]}),
        (
            ["Ash, the Elder and Birch", "Cedar and Dan"],
            {
                "kind": "pairs",
                "pairs": [["Ash, the Elder", "Birch"], ["Cedar", "Dan"]],
                "sides": [["Ash, the Elder", "Birch", "Cedar", "Dan"]] * 2,
            },
        ),
        (
            ["Ash: Flying", "Birch: Haste", "Ash: Haste"],
            {
                "kind": "pairs",
                "pairs": [["Ash", "Flying"], ["Birch", "Haste"], ["Ash", "Haste"]],
                "sides": [["Ash", "Birch"], ["Flying", "Haste"]],
            },
        ),
        # One that isn't a pair is enough: these are plain values.
        (["Ash and Birch", "Cedar"], {"kind": "values", "values": ["Ash and Birch", "Cedar"]}),
    ],
)
def test_values_that_are_an_answer_in_disguise_are_told_apart(values, key):
    entry = {"method": "proved", "answer": {"kind": "values", "values": values}}
    assert key_of(entry) == key


# Opening the seals.

REVISIONS = {"A": 1, "B": 1, "C": 1, "D": 2}


def sealed_away(held):
    return {"held_back_sha256": golden.digest(held), "held": held}


HELD = [
    {
        "id": "filter-02-1",
        "template": "filter-02",
        "type": "filter",
        "split": "held_back",
        "text": "Which are red?",
        "filling": {},
        "answer": {"kind": "cards", "cards": [{"id": "id-ash", "name": "Ash"}]},
    },
    {
        "id": "none-02-1",
        "template": "none-02",
        "type": "none",
        "split": "held_back",
        "text": "Which are blue?",
        "filling": {},
        "answer": {"kind": "none"},
        "twin": "filter-02-1",
    },
]
REWORDED = [
    {
        "question_id": "filter-02-1",
        "type": "filter",
        "split": "held_back",
        "original": "Which are red?",
        "paraphrase": "Name the red ones.",
        "why": "shorter",
    }
]
RECORD = {"held_back_sha256": golden.digest(HELD)}
REWORDED_RECORD = {"held_back_sha256": golden.digest(REWORDED)}
ASKED_AS = {"revisions": REVISIONS, "fingerprints": {"A": "a1", "B": "b1", "C": "c1", "D": "d2"}}
OPENED = {**ASKED_AS, "questions": HELD, "paraphrases": REWORDED}


@pytest.fixture
def fits(monkeypatch):
    """What the check of the paraphrases against the questions finds: nothing, unless it is told."""
    found = []
    monkeypatch.setattr(paraphrases, "check", lambda *given: found)
    return found


def open_them(questions=HELD, reworded=REWORDED):
    return final.open_seals(
        RECORD, {"questions": questions}, REWORDED_RECORD, {"paraphrases": reworded}, ASKED_AS
    )


def test_the_seals_open_on_exactly_what_was_sealed(fits):
    assert open_them() == OPENED


@pytest.mark.parametrize(
    ("given", "named"),
    [
        ({"questions": HELD[:1]}, "questions"),
        ({"questions": [HELD[0] | {"text": "Which are red? "}, HELD[1]]}, "questions"),
        ({"questions": HELD[::-1]}, "questions"),
        ({"questions": None}, "questions"),
        ({"reworded": []}, "paraphrases"),
        ({"reworded": [REWORDED[0] | {"why": "longer"}]}, "paraphrases"),
    ],
)
def test_anything_else_is_refused(fits, given, named):
    with pytest.raises(final.CantOpen) as raised:
        open_them(**given)
    assert str(raised.value) == (
        f"The held-back {named} at hand are not the ones that were sealed: their SHA-256 differs "
        "from the record's. Nothing was opened."
    )


def test_paraphrases_that_dont_fit_the_questions_are_refused(fits):
    fits += ["filter-02-1 is not there", "and more"]
    with pytest.raises(final.CantOpen) as raised:
        open_them()
    assert str(raised.value) == (
        "The held-back paraphrases don't fit the questions: filter-02-1 is not there"
    )


def test_what_was_opened_is_checked_again_at_every_use():
    final.check_opened(OPENED, RECORD, REWORDED_RECORD, ASKED_AS)
    for name, changed in (
        ("questions", OPENED | {"questions": HELD[:1]}),
        ("paraphrases", OPENED | {"paraphrases": []}),
    ):
        with pytest.raises(final.CantOpen) as raised:
            final.check_opened(changed, RECORD, REWORDED_RECORD, ASKED_AS)
        assert str(raised.value) == (
            f"The {name} in results/opened.json are not the ones that were sealed."
        )


@pytest.mark.parametrize(
    "now",
    [
        ASKED_AS | {"revisions": REVISIONS | {"D": 3}},
        # Rewritten under the same number.
        ASKED_AS | {"fingerprints": ASKED_AS["fingerprints"] | {"D": "d3"}},
    ],
)
def test_a_prompt_changed_after_the_opening_is_never_scored_on_what_it_opened(now):
    with pytest.raises(final.CantOpen) as raised:
        final.check_opened(OPENED, RECORD, REWORDED_RECORD, now)
    assert str(raised.value) == (
        "The sealed questions were opened for other prompts than these. A prompt changed since "
        "then may have been written for them, so it can't be scored on them."
    )


def test_the_opened_file_is_written_whole_or_not_at_all(tmp_path, monkeypatch):
    path, on_the_disk = tmp_path / "results" / "opened.json", []

    def sync(held):
        [half] = path.parent.glob("*.half")
        on_the_disk.append((json.loads(half.read_text(encoding="utf-8")), path.exists()))

    monkeypatch.setattr(final.os, "fsync", sync)
    final.write_opened(path, OPENED)
    assert on_the_disk == [(OPENED, False)]
    assert json.loads(path.read_text(encoding="utf-8")) == OPENED
    assert [one.name for one in path.parent.iterdir()] == ["opened.json"]
    # The power goes while a second one is written: the first still stands.
    monkeypatch.setattr(type(path), "replace", lambda *given: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        final.write_opened(path, {"questions": []})
    assert json.loads(path.read_text(encoding="utf-8")) == OPENED


# The questions of the final run.

CHOSEN = {
    "questions": [
        {
            "number": 2,
            "text": "Is it any good?",
            "method": "cite or decline",
        },
        {
            "number": 13,
            "text": "Which are best?",
            "method": "labelled",
        },
        {
            "number": 17,
            "text": "Which are green?",
            "method": "pooled",
        },
    ]
}
MARKS = {"questions": [{"number": 17, "key": {"kind": "none", "excluded": []}}]}


def test_the_final_side_is_both_opened_halves_and_mine():
    side = {question.id: question for question in final.final_side(OPENED, CHOSEN, MARKS)}
    assert list(sorted(side)) == [
        "chosen-002",
        "chosen-017",
        "filter-02-1",
        "filter-02-1-again",
        "none-02-1",
    ]
    assert side["filter-02-1"] == Question(
        "filter-02-1", "Which are red?", "filter", "held_back", HELD[0]["answer"], "filter-02"
    )
    again = side["filter-02-1-again"]
    assert (again.text, again.rewords, again.key) == (
        "Name the red ones.",
        "filter-02-1",
        HELD[0]["answer"],
    )
    assert side["none-02-1"].twin == "filter-02-1"
    assert side["chosen-017"].key == {"kind": "none"}
    assert side["chosen-002"].key == {"kind": "by hand"}


# The table.


def asked(name, group="filter", split="held_back", **others):
    key = {"kind": "count", "count": 1}
    return Question(name, f"{name}?", group, split, key, f"{group}-01", **others)


def line(name, number, repeat=1, cost=0.001):
    form = {
        "answer": "number",
        "items": [],
        "number": number,
        "text": "",
        "sources": [],
        "sure": "sure",
    }
    call = {"line": "call", "question": name, "repeat": repeat, "request": "r"}
    answer = {"line": "answer", "question": name, "repeat": repeat, "form": form, "handed": []}
    return [
        call | {"cost": cost, "seconds": 1.0},
        answer | {"stop_reason": "end_turn", "cards": [], "reads": []},
    ]


def test_the_table_holds_the_held_back_side_and_sets_mine_beside_it(tmp_path):
    held_back = [asked("f1"), asked("f1-again", rewords="f1"), asked("c1", "count")]
    mine = [asked("chosen-005", "proved", "chosen"), asked("chosen-006", "pooled", "chosen")]
    unanswerable = Question("o1", "o1?", "out_of_scope", "tuning", None)
    tuning = [asked("t1", "lookup", "tuning"), unanswerable]
    left_out = {"filter-01"}  # so f1 is about something the filters leave out, and c1 isn't
    # C is right on nothing. D is right on the filter question and one of mine.
    right = {"C": set(), "D": {"f1", "chosen-006"}}
    files, before = {}, {}
    for letter, names in right.items():
        files[letter] = runs.RunFile(tmp_path / f"final-{letter}.jsonl", f"{letter} settings")
        before[letter] = runs.RunFile(tmp_path / f"tuning-{letter}.jsonl", f"{letter} settings")
        for question in [*held_back, *mine]:
            for one in line(question.id, 1 if question.id in names else 2):
                files[letter].add(one)
        for repeat in (1, 2, 3):  # D is right once of three times
            for one in line("t1", 1 if (letter, repeat) == ("D", 2) else 2, repeat, cost=5.0):
                before[letter].add(one)
            for one in line("o1", 0, repeat, cost=0.01):
                before[letter].add(one)
        for one in before[letter].lines:
            if one["line"] == "answer" and one["question"] == "o1" and letter == "D":
                one["form"]["answer"] = "out_of_scope"
    found = final.table([*held_back, *mine], files, tuning, before, left_out)

    assert found["questions"] == {
        "held_back": 3,
        "chosen": 2,
        "out_of_scope_from_the_tuning_run": 1,
    }
    ours = found["contenders"]["D"]
    assert (ours["replies"], ours["settings"]) == ("final-D.jsonl", "D settings")
    counted = {
        group: (cell["right"], cell["questions"])
        for group, cell in ours["types"].items()
        if cell["questions"]
    }
    # The tuning run gives its out-of-scope answers and nothing else.
    assert counted == {"filter": (1, 1), "count": (0, 1), "out_of_scope": (1, 1)}
    assert (ours["wording"]["originals"]["right"], ours["wording"]["paraphrases"]["right"]) == (
        1,
        0,
    )
    assert list(ours["chosen"]) == list(final.METHODS)
    assert {
        method: (cell["right"], cell["questions"])
        for method, cell in ours["chosen"].items()
        if cell["questions"]
    } == {"proved": (0, 1), "pooled": (1, 1)}
    assert ours["asked_three_times"] == {"questions": 2, "right": [1, 2, 1], "moved": 1}
    assert found["contenders"]["C"]["asked_three_times"]["moved"] == 0
    # Three answers of the held-back side, and one out of scope: none of mine, and nothing else of
    # the tuning side's.
    assert (ours["cost"], ours["cost_per_answer"]) == (0.013, 0.00325)
    # My own questions settle nothing: the gap is one of two, and D's gain on mine isn't in it.
    assert found["comparisons"]["C against D"]["questions"] == 2
    assert found["comparisons"]["C against D"]["difference"] == 0.5
    # In two parts, the gain is all on one of them, and the paraphrase counts in neither.
    parts = found["by_reach"]
    assert {
        name: (
            {letter: (one["right"], one["questions"]) for letter, one in part["right"].items()},
            part["C against D"]["difference"],
        )
        for name, part in parts.items()
    } == {
        "left_out": ({"C": (0, 1), "D": (1, 1)}, 1.0),
        "the_rest": ({"C": (0, 1), "D": (0, 1)}, 0.0),
    }
    assert [row["id"] for row in found["answers"]["D"]] == [
        "f1",
        "f1-again",
        "c1",
        "o1",
        "chosen-005",
        "chosen-006",
    ]


def test_only_the_first_of_the_tuning_order_are_looked_at_for_how_far_answers_move(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(final, "AGAIN", 1)
    tuning = [asked(name, "lookup", "tuning") for name in ("t1", "t2")]
    files, before = ({"D": runs.RunFile(tmp_path / f"{run}.jsonl", "D")} for run in "ab")
    for name, repeats in (("t1", (1, 2, 3)), ("t2", (1,))):
        for repeat in repeats:
            for one in line(name, 1, repeat):
                before["D"].add(one)
    for one in line("f1", 1):
        files["D"].add(one)
    found = final.table([asked("f1")], files, tuning, before, set())["contenders"]["D"]
    assert found["asked_three_times"] == {"questions": 1, "right": [1, 1, 1], "moved": 0}


def test_of_a_question_asked_three_times_the_first_answer_goes_to_the_page(tmp_path):
    files, before = ({"D": runs.RunFile(tmp_path / f"{run}.jsonl", "D")} for run in "ab")
    unanswerable = Question("o1", "o1?", "out_of_scope", "tuning", None)
    tuning = [asked("t1", "lookup", "tuning"), unanswerable]
    for one in line("f1", 1):
        files["D"].add(one)
    for repeat, number in ((1, 5), (2, 6), (3, 7)):
        for one in line("o1", number, repeat):
            before["D"].add(one)
    rows = [{"id": "f1"}, {"id": "o1"}]
    questions, scored, lines = final.sides([asked("f1")], files, tuning, before, {"D": rows})["D"]
    assert [question.id for question in questions] == ["f1", "o1"]
    assert scored == rows
    answers = [one for one in lines if one["line"] == "answer"]
    assert [(one["question"], one["form"]["number"]) for one in answers] == [("f1", 1), ("o1", 5)]


def test_the_questions_asked_three_times_are_the_first_fifty_of_the_tuning_order():
    assert (contest.AGAIN, contest.ONCE, contest.AGAIN_REPEATS) == (50, (1,), (2, 3))
