"""The final table in the README and its chart: both say what results/final.json says."""

import copy
from dataclasses import replace

import pytest

from topdeck import report, scales
from topdeck.contest import Question


def cell(right, questions=24, **others):
    low, high = scales.wilson(right, questions)
    share = right / questions
    return {
        "questions": questions,
        "right": right,
        "share": round(share, 4),
        "low": round(low, 4),
        "high": round(high, 4),
        "sure_and_wrong": 1,
        "invented": 0,
    } | others


def column(right, unanswerable, cost):
    return {
        "types": {kind: cell(right) for kind in list(report.TYPES)[:-1]}
        | {"out_of_scope": cell(unanswerable, 20)},
        "wording": {"originals": cell(right, 40), "paraphrases": cell(right - 1, 40)},
        "chosen": {
            "proved": cell(7, 37),
            "pooled": cell(6, 18),
            "ruling": cell(5, 13),
            "cite or decline": cell(4, 21, to_check_by_hand=9),
            "out of scope": cell(3, 13),
        },
        "asked_three_times": {"questions": 50, "right": [9, 8, 9], "moved": right},
        "cost_per_answer": cost,
        "seconds": {"typical": 2.345, "slow": 11.0},
    }


QUERIES = {
    "ran first time": 150,
    "ran on the second try": 21,
    "never ran": 3,
    "none written": 30,
    "questions_with_an_answer": 184,
    "right": 141,
    "right_but_answered_wrong": 4,
    "wrong_but_answered_right": 5,
}


def gap(difference, low, high, questions=144):
    clear = low > 0 or high < 0
    values = {"difference": difference, "low": low, "high": high, "clear": clear}
    return {"questions": questions} | values


def reach(right, questions, between):
    counted = zip("ABCD", right, strict=True)
    return {
        "right": {letter: {"questions": questions, "right": count} for letter, count in counted},
        "C against D": between,
    }


@pytest.fixture
def record():
    return {
        "questions": {"held_back": 184, "chosen": 102, "out_of_scope_from_the_tuning_run": 20},
        "contenders": {
            "A": column(2, 18, 0.0001),
            "B": column(5, 17, 0.0002),
            "C": column(9, 16, 0.00034),
            "D": column(20, 15, 0.000456) | {"queries": QUERIES},
        },
        "comparisons": {
            "B against C": gap(0.0208, -0.0139, 0.0556),
            "C against D": gap(0.4583, 0.3611, 0.5486),
            "C against D on multi step questions": gap(-0.25, -0.5, -0.0417, 24),
            "originals against paraphrases on D": gap(-0.025, -0.1, 0.05, 40),
        },
        "by_reach": {
            "left_out": reach((1, 2, 3, 55), 60, gap(0.8667, 0.7833, 0.95, 60)),
            "the_rest": reach((4, 5, 6, 70), 84, gap(0.0595, -0.0119, 0.1429, 84)),
        },
    }


def test_the_readme_says_the_whole_record(record):
    said = report.render(record)
    assert said == (
        "**On 144 held-back questions, the graph beats search with filters by 46 "
        "points.** Each cell is how many answers were whole and right.\n"
        "\n"
        "<picture>\n"
        '  <source media="(prefers-color-scheme: dark)" '
        'srcset="docs/images/final-table-dark.png">\n'
        '  <img alt="On 144 held-back questions, the graph beats search with filters '
        'by 46 points. The table below holds every number of this chart." '
        'src="docs/images/final-table-light.png">\n'
        "</picture>\n"
        "\n"
        "| Type | A. Closed book | B. Search | C. Search with filters | D. Graph | "
        "My prediction |\n"
        "| --- | --- | --- | --- | --- | --- |\n"
        "| Lookup | 2 of 24 | 5 of 24 | 9 of 24 | 20 of 24 | Any system that looks it up: right |\n"
        "| Filter | 2 of 24 | 5 of 24 | 9 of 24 | 20 of 24 | Filters or the graph: right |\n"
        "| Count | 2 of 24 | 5 of 24 | 9 of 24 | 20 of 24 | Filters or the graph: right |\n"
        "| Best of | 2 of 24 | 5 of 24 | 9 of 24 | 20 of 24 | The graph: right |\n"
        "| Multi-step | 2 of 24 | 5 of 24 | 9 of 24 | 20 of 24 | The graph: right |\n"
        "| None | 2 of 24 | 5 of 24 | 9 of 24 | 20 of 24 | Filters or the graph: right |\n"
        "| Out of scope | 18 of 20 | 17 of 20 | 16 of 20 | 15 of 20 | Any system that says so |\n"
        "| Of the 144, about a printing, a set or an artist | 1 of 60 | 2 of 60 | 3 of 60 | "
        "55 of 60 |  |\n"
        "| Of the 144, about the card itself | 4 of 84 | 5 of 84 | 6 of 84 | 70 of 84 |  |\n"
        "| 40 questions, as first written | 2 of 40 | 5 of 40 | 9 of 40 | 20 of 40 |  |\n"
        "| The same in other words | 1 of 40 | 4 of 40 | 8 of 40 | 19 of 40 |  |\n"
        "| Wrong, and sure of it | 7 | 7 | 7 | 7 |  |\n"
        "| Cost of an answer | $0.00010 | $0.00020 | $0.00034 | $0.00046 |  |\n"
        "| The model's own time for a typical answer, and for a slow one | 2.3 s, 11.0 s | "
        "2.3 s, 11.0 s | 2.3 s, 11.0 s | 2.3 s, 11.0 s |  |\n"
        "\n"
        "I [wrote each prediction down](docs/BLUEPRINT.md#the-questions) before any run. It is "
        "right when the most right answers went to a system it names, and to no other.\n"
        "\n"
        "- **Search with filters against search:** +2 points on the same 144 questions (95% "
        "interval -1 to +6). The interval takes in nought, so this run can't tell which is ahead.\n"
        "- **The graph against search with filters:** +46 points on the same 144 questions (95% "
        "interval +36 to +55). The graph is ahead.\n"
        "- **The same two on the Multi-step questions:** -25 points on the same 24 questions "
        "(95% interval -50 to -4). Search with filters is ahead.\n"
        "- **The graph on questions in other words, against the same as first written:** -2 "
        "points on the same 40 questions (95% interval -10 to +5). The interval takes in nought, "
        "so this run can't tell which is ahead.\n"
        "- **The graph against search with filters, by what is asked:** 60 of the 144 questions "
        "ask about a printing, a set or an artist, which the filters leave out. They leave out "
        "rulings too, but none of these questions asks about one. There "
        "the gap is +87 points (95% interval +78 to +95). The other 84 are about the card itself, "
        "which the filters or the search are built to reach, and there it is +6 points (95% "
        "interval -1 to +14). Each part holds only a few templates of each type, and a type with "
        "just one can't vary when templates are drawn again, so these two intervals are likely "
        "too narrow. I named this split after the tuning scores and before these questions were "
        "opened, and it gets no verdict.\n"
        "- **The graph's own queries:** 150 worked the first time, 21 on the second try and 3 on "
        "neither, and for 30 it wrote none. One works when it is let through the fence and comes "
        "back whole, within its limits. Of the 184 questions with a true answer, 141 queries "
        "brought it back: 134 of those were then answered right and 4 wrong. The other 3 got no "
        "whole answer, or a right one whose twin was not answered right.\n"
        "- **Answers move a little by themselves.** The first 50 of the tuning questions were "
        "asked three times with nothing changed. This many were right one time and wrong another: "
        "A 2, B 5, C 9, D 20.\n"
        "\n"
        "**My own 102 questions,** by the way each is scored. They are too few of a kind to "
        "settle anything:\n"
        "\n"
        "| Method | A. Closed book | B. Search | C. Search with filters | D. Graph |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| Proved | 7 of 37 | 7 of 37 | 7 of 37 | 7 of 37 |\n"
        "| Pooled | 6 of 18 | 6 of 18 | 6 of 18 | 6 of 18 |\n"
        "| Ruling | 5 of 13 | 5 of 13 | 5 of 13 | 5 of 13 |\n"
        "| Cite or decline | 4 of 21 | 4 of 21 | 4 of 21 | 4 of 21 |\n"
        "| Out of scope | 3 of 13 | 3 of 13 | 3 of 13 | 3 of 13 |\n"
        "| Not scored: I check their source by hand | 9 | 9 | 9 | 9 |\n"
        "\n"
        "Every wrong answer is listed by its cause in "
        "[`docs/FAILURES.md`](docs/FAILURES.md)."
    )


def test_every_right_query_is_accounted_for_and_no_more_is_said_where_none_is_left(record):
    record["contenders"]["D"]["queries"] = QUERIES | {"right_but_answered_wrong": 7}
    line = next(line for line in report.render(record).splitlines() if "own queries" in line)
    assert line.endswith(
        "141 queries brought it back: 134 of those were then answered right and 7 wrong."
    )


@pytest.mark.parametrize(
    ("found", "said"),
    [
        (gap(0.1, 0.02, 0.2), "the graph beats search with filters by 10 points"),
        (gap(-0.1, -0.2, -0.02), "search with filters beats the graph by 10 points"),
        (gap(0.1, 0.0, 0.2), "the graph and search with filters are too close to call"),
        (gap(-0.1, -0.2, 0.0), "the graph and search with filters are too close to call"),
    ],
)
def test_a_winner_is_named_only_where_the_interval_leaves_nought_out(record, found, said):
    record["comparisons"]["C against D"] = found
    assert report.finding(record) == f"On 144 held-back questions, {said}"


@pytest.mark.parametrize(
    ("kind", "right", "held"),
    [
        ("best_of", {"C": 20}, "The graph: wrong"),  # level with one it doesn't name
        ("best_of", {"C": 21}, "The graph: wrong"),
        ("best_of", {"C": 19}, "The graph: right"),
        ("filter", {"C": 20}, "Filters or the graph: right"),  # level, and it names both
        ("filter", {"B": 22}, "Filters or the graph: wrong"),
        ("count", {"C": 22}, "Filters or the graph: right"),
        ("count", {"D": 22}, "Filters or the graph: right"),
        ("count", {"B": 22}, "Filters or the graph: wrong"),
        ("lookup", {"B": 22}, "Any system that looks it up: right"),
        ("lookup", {"A": 22}, "Any system that looks it up: wrong"),
        ("none", dict.fromkeys("ABCD", 0), "Filters or the graph: wrong"),
    ],
)
def test_a_prediction_is_right_when_only_those_it_names_did_best(record, kind, right, held):
    for letter, count in right.items():
        record["contenders"][letter]["types"][kind] = cell(count)
    line = next(
        line
        for line in report.render(record).splitlines()
        if line.startswith(f"| {report.TYPES[kind]} |")
    )
    assert line.endswith(f"| {held} |")


def test_the_predictions_are_the_blueprints_own_words(root):
    rows = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in (root / "docs/BLUEPRINT.md").read_text(encoding="utf-8").splitlines()
        if line.startswith("| ")
    ]
    head = rows.index(["Type", "Example", "What it tests", "My prediction"])
    written = {row[0]: row[3] for row in rows[head + 1 : head + 11]}
    assert {report.TYPES[kind]: said for kind, (said, _) in report.PREDICTED.items()} == {
        name: written[name] for name in report.TYPES.values()
    }


def test_the_table_goes_between_its_marks_and_nowhere_else():
    readme = f"before\n{report.START}\nold\nlines\n{report.END}\nafter\n"
    once = report.put_in(readme, "new")
    assert once == f"before\n{report.START}\n\nnew\n\n{report.END}\nafter\n"
    assert report.put_in(once, "new") == once


@pytest.mark.parametrize("lost", [report.START, report.END])
def test_a_readme_that_lost_a_mark_is_refused(lost):
    readme = f"{report.START}\n{report.END}\n".replace(lost, "")
    with pytest.raises(ValueError, match="README.md has lost the marks"):
        report.put_in(readme, "new")


def test_every_comparison_the_scoring_names_has_its_words():
    key = {"kind": "count", "count": 1}
    first = Question("m1", "m1?", "multi_step", "held_back", key, "multi_step-01")
    questions = [first, replace(first, id="m1-again", rewords="m1")]
    rows = [{"id": one.id, "right": True} for one in questions]
    named = scales.comparisons(questions, dict.fromkeys("ABCD", rows))
    assert list(report.SAID) == list(named)


@pytest.mark.figures
def test_the_chart_is_drawn_once_there_is_a_record(root, record, tmp_path):
    figures = pytest.importorskip("topdeck.figures", exc_type=ImportError)
    cards = {"cards": {"snapshot": "2026-11-21"}}
    for theme in figures.THEMES.values():
        figures._style(theme)
        drawn = figures.final_table(cards | {"final": record})(theme)
        drawn.fig.canvas.draw()
        assert drawn.lint() == []
        figures.plt.close(drawn.fig)
    spoilt = copy.deepcopy(record)
    spoilt["contenders"]["B"]["types"]["count"]["right"] = 25
    records = figures.read_records(root)
    assert "B's count: 25 of 24" in figures.cross_check(records | {"final": spoilt})
