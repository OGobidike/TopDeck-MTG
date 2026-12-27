"""The page of wrong answers: under which cause each one goes, and how it is written down."""

import pytest
from test_scales import answer, asked, cards

from topdeck import failures, scales

COUNT = {"kind": "count", "count": 2}
SEEN = {"label": "S1", "kind": "card", "card": "id-ash"}


def filters(matched):
    """What contender C keeps of its filters. When it sets none, nothing is matched."""
    chosen = None if matched is None else {"types": ["Creature"]}
    return {"set": chosen, "refused": [], "matched": matched, "lines": []}


def query(found, refused=()):
    return {"written": ["SELECT 1"], "refused": list(refused), "found": found}


def rows_of(*ids):
    column = {"name": "name", "different": len(ids), "cards": sorted(ids), "values": list(ids)}
    return {"columns": [column], "rows": len(ids), "reads": []}


def causes(questions, lines):
    """The cause of each wrong answer, by its question."""
    found = failures.wrong(questions, scales.score(questions, lines), lines)
    assert tuple(found) == failures.CAUSES
    return {question.id: name for name, held in found.items() for question, _, _ in held}


def only(key, group="filter", **given):
    """The cause of one wrong answer to one question."""
    return causes([asked("q", key, group)], [answer("q", **given)])["q"]


@pytest.mark.parametrize(
    ("key", "given", "said"),
    [
        (cards("Ash"), {"form": None, "stop_reason": "max_tokens"}, failures.NO_FORM),
        (None, {"items": ["Ash"]}, failures.MADE_UP),
        ({"kind": "none"}, {"items": ["Ash"]}, failures.MADE_UP),
        (cards("Ash"), {"query": query(None)}, failures.NO_QUERY),
        (cards("Ash"), {"query": query(None, ["no", "no"])}, failures.NO_QUERY),
        (cards("Ash"), {"query": query(rows_of("id-birch"))}, failures.WRONG_QUERY),
        (cards("Ash"), {"query": query(rows_of("id-ash"))}, failures.MISREAD),
        (cards("Ash"), {"filters": filters(2)}, failures.FILTERS),
        (cards("Ash"), {"filters": filters(0)}, failures.FILTERS),
        # Without filters, it stands on the search alone, as B does.
        (cards("Ash", "Cedar"), {"handed": [SEEN], "filters": filters(None)}, failures.NOT_FOUND),
        (cards("Ash"), {"handed": [SEEN], "filters": filters(None)}, failures.THE_REST),
        (cards("Ash"), {"filters": filters(1)}, failures.THE_REST),
        (COUNT, {"kind": "number", "number": 3, "filters": filters(3)}, failures.FILTERS),
        (COUNT, {"kind": "number", "number": 3, "filters": filters(2)}, failures.THE_REST),
        (cards("Ash", "Cedar"), {"handed": [SEEN]}, failures.NOT_FOUND),
        (cards("Ash"), {"handed": [SEEN]}, failures.THE_REST),
        # What it was handed settles nothing where filters matched the right number of cards.
        (cards("Cedar"), {"handed": [SEEN], "filters": filters(1)}, failures.THE_REST),
        (cards("Ash"), {"kind": "none"}, failures.GAVE_UP),
        (cards("Ash"), {"kind": "out_of_scope"}, failures.GAVE_UP),
        (COUNT, {"kind": "number", "number": 9, "handed": [SEEN]}, failures.THE_REST),
    ],
)
def test_a_wrong_answer_goes_under_the_first_cause_that_fits(key, given, said):
    given = {"items": ["Birch"]} | given
    assert only(key, "out_of_scope" if key is None else "filter", **given) == said


def test_an_answer_right_in_the_other_wording_was_misread_whatever_else_is_wrong():
    questions = [
        asked("one", cards("Ash")),
        asked("one-again", cards("Ash"), rewords="one"),
        asked("two", cards("Ash")),
        asked("two-again", cards("Ash"), rewords="two"),
        asked("three", cards("Ash")),
        asked("three-again", cards("Ash"), rewords="three"),
    ]
    wrong = {"items": ["Birch"], "query": query(rows_of("id-birch"))}
    right = {"items": ["Ash"], "query": query(rows_of("id-ash"))}
    lines = [
        answer("one", **right),
        answer("one-again", **wrong),
        answer("two", **wrong),
        answer("two-again", **right),
        answer("three", **wrong),
        answer("three-again", **wrong),
    ]
    assert causes(questions, lines) == {
        "one-again": failures.WORDING,
        "two": failures.WORDING,
        "three": failures.WRONG_QUERY,
        "three-again": failures.WRONG_QUERY,
    }


def test_a_none_whose_twin_was_wrong_is_said_so_whatever_its_query_did():
    questions = [asked("twin", cards("Ash")), asked("q", {"kind": "none"}, "none", twin="twin")]
    lines = [
        answer("twin", items=["Birch"], query=query(rows_of("id-birch"))),
        answer("q", kind="none", query=query(rows_of())),
    ]
    assert causes(questions, lines) == {"twin": failures.WRONG_QUERY, "q": failures.TWIN}


def test_what_waits_for_a_check_by_hand_is_no_failure_and_is_listed_apart():
    questions = [asked("q", {"kind": "by hand"}, "cite or decline")]
    lines = [answer("q", items=["Ash"], sources=["S1"])]
    rows = scales.score(questions, lines)
    assert causes(questions, lines) == {}
    page = failures.render({"A": (questions, rows, lines)})
    assert page.endswith(
        "| **All** | **0** |\n"
        "\n"
        "## A, the model alone: 0 of 1\n"
        "\n"
        "<details>\n"
        "<summary>Not counted as wrong or right: answers whose source I check by hand: 1"
        "</summary>\n"
        "\n"
        "| Question | What it said | The sources it names |\n"
        "| --- | --- | --- |\n"
        "| q? | Ash | S1 |\n"
        "\n"
        "</details>\n"
    )


@pytest.mark.parametrize(
    ("key", "said"),
    [
        (None, "It can't be answered"),
        (cards("Ash", "Birch", "Cedar"), "Ash, Birch, Cedar"),
        ({"kind": "values", "values": ["1", "2", "3", "4", "5"]}, "1, 2, 3, and 2 more"),
        ({"kind": "artists", "artists": ["One Painter"]}, "One Painter"),
        ({"kind": "sets", "sets": [{"code": "abc", "name": "A Set"}]}, "A Set"),
        ({"kind": "count", "count": 1234}, "1,234"),
        ({"kind": "none"}, "None"),
        ({"kind": "card_text", "card": {"id": "x", "name": "Ash"}}, "The rules text of Ash"),
        (cards("Ash", "Birch") | {"kind": "card_texts"}, "The rules text of Ash and Birch"),
        ({"kind": "yes_or_no", "answer": "no"}, "No"),
        ({"kind": "pairs", "pairs": [["Ash", "Birch"]]}, "Ash with Birch"),
        ({"kind": "by hand"}, "It can't be answered, or an answer with a source"),
        ({"kind": "ruling", "answer": {"kind": "cited"}}, "What the rulings say, cited"),
        ({"kind": "ruling", "answer": COUNT}, "2, with the ruling cited"),
    ],
)
def test_the_true_answer_is_said_short(key, said):
    assert failures.true_answer(key) == said


@pytest.mark.parametrize(
    ("given", "said"),
    [
        ({"form": None}, "Nothing whole"),
        ({"kind": "out_of_scope"}, "It can't be answered"),
        ({"kind": "none"}, "None"),
        ({"kind": "number", "number": 1234}, "1,234"),
        ({"items": ["a", " ", "b", "c", "d"]}, "a, b, c, and 1 more"),
        ({"items": [" "]}, "An empty list"),
        ({"kind": "text", "text": ""}, "An empty text"),
        ({"kind": "text", "text": "one two three four five six seven"}, None),
        ({"kind": "text", "text": "one two three four five six seven eight"}, None),
        ({"items": ["one two three four five six seven eight"]}, None),
    ],
)
def test_what_a_contender_said_is_cut_to_a_few_words(given, said):
    cut = "one two three four five six seven"
    long = "eight" in str(given)
    assert failures.said(answer("q", **given)) == (said or cut + "…" * long)


def test_the_page_counts_every_cause_and_nothing_in_it_is_a_mark():
    odd = "[a](b) | <b>*c*\n`d`"
    questions = [asked("q", cards("Ash")), asked("r", cards("Birch")), asked("s", cards("Cedar"))]
    lines = [
        answer("q", items=[odd]),
        answer("r", items=["Birch"]),
        answer("s", kind="none", sure="unsure"),
    ]
    sides = {letter: (questions, scales.score(questions, lines), lines) for letter in "AD"}
    page = failures.render(sides)
    top, first, second = page.split("\n## ")
    assert top.endswith(
        "\n| Cause | A | D |\n"
        "| --- | --- | --- |\n"
        "| It said none, or that it can't be answered, where there is an answer | 1 | 1 |\n"
        "| It answered wrong, for no cause that code can tell | 1 | 1 |\n"
        "| **All** | **2** | **2** |\n"
    )
    assert first == (
        "A, the model alone: 2 of 3\n"
        "\n"
        "<details>\n"
        "<summary>It said none, or that it can't be answered, where there is an answer: 1"
        "</summary>\n"
        "\n"
        "| Question | The true answer | What it said | How it was wrong |\n"
        "| --- | --- | --- | --- |\n"
        "| s? | Cedar | None | said there is none |\n"
        "\n"
        "</details>\n"
        "\n"
        "<details>\n"
        "<summary>It answered wrong, for no cause that code can tell: 1</summary>\n"
        "\n"
        "| Question | The true answer | What it said | How it was wrong |\n"
        "| --- | --- | --- | --- |\n"
        "| q? | Ash | \\[a\\](b) \\| \\<b\\>\\*c\\* \\`d\\` | every name was wrong, and it was "
        "sure |\n"
        "\n"
        "</details>\n"
    )
    assert second == first.replace("A, the model alone", "D, the graph").rstrip() + "\n"
