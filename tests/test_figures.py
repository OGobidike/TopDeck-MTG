"""The charts: every one drawn from the records in results/ alone, the same every time.

These need matplotlib, from the optional `figures` extra. Without it they skip, except
where a database is required (in CI, or with TOPDECK_REQUIRE_DB set): there a missing
extra fails the run, as a missing database does, so a skip can never leave CI green.
"""

import json
import shutil

import pytest
from conftest import database_required

from topdeck import graph
from topdeck.cli import draw_figures

try:
    import matplotlib  # noqa: F401
except ModuleNotFoundError:
    if database_required():
        pytest.fail(
            "Drawing needs the figures extra, and it is required here: "
            "uv sync --locked --all-extras",
            pytrace=False,
        )
    pytest.skip("drawing needs the figures extra", allow_module_level=True)

from PIL import Image  # noqa: E402

from topdeck import figures  # noqa: E402

pytestmark = pytest.mark.figures

RECORDS = (
    "cards.json",
    "graph.json",
    "answers_2024.json",
    "art_tag_sample.json",
    "art_tag_verdicts.json",
    "search.json",
)


@pytest.fixture
def records_only(root, tmp_path, monkeypatch):
    """A folder holding the records and nothing else, with no way to reach a database."""
    (tmp_path / "results").mkdir()
    for name in RECORDS:
        shutil.copyfile(root / "results" / name, tmp_path / "results" / name)

    def no_database(*args, **kwargs):
        raise AssertionError("a chart tried to reach the database")

    monkeypatch.setattr(graph, "connect", no_database)
    return tmp_path


def test_every_chart_is_drawn_light_and_dark_from_the_records_alone(records_only):
    written = figures.draw_all(records_only)
    expected = {
        records_only / figures.OUT / f"{name}-{mode}.png"
        for name in figures.NAMES
        for mode in ("light", "dark")
    }
    assert set(written) == expected
    for path in written:
        assert path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_the_same_records_always_give_the_same_bytes(records_only, tmp_path):
    first = figures.draw_all(records_only, out=tmp_path / "first")
    second = figures.draw_all(records_only, out=tmp_path / "second")
    for a, b in zip(first, second, strict=True):
        assert a.read_bytes() == b.read_bytes(), a.name


def pixels(path):
    with Image.open(path) as image:
        return image.size, image.mode, image.tobytes()


def test_the_committed_charts_are_the_ones_the_records_draw(root, records_only):
    """The images in docs/images match, pixel for pixel, what the records draw now, so a
    chart can't fall behind its record. Pixels, not bytes: a PNG packer elsewhere may
    pack the same picture differently. The rehearsal compares the bytes as well."""
    final = root / "results" / "final.json"
    if final.exists():
        shutil.copyfile(final, records_only / "results" / "final.json")
    for path in figures.draw_all(records_only):
        committed = root / figures.OUT / path.name
        assert committed.is_file(), f"{path.name} is drawn but not in docs/images"
        assert pixels(committed) == pixels(path), f"{path.name} is out of date: topdeck figures"


def test_a_changed_record_changes_the_charts(root, records_only):
    record = records_only / "results" / "graph.json"
    changed = json.loads(record.read_text())
    changed["coverage"]["rulings"] = 12000
    record.write_text(json.dumps(changed))
    drawn = {path.name: path for path in figures.draw_all(records_only)}
    for name in ("coverage-light.png", "what-topdeck-knows-dark.png"):
        assert pixels(drawn[name]) != pixels(root / figures.OUT / name), name


def test_a_changed_verdict_changes_the_art_tag_chart_and_nothing_else(root, records_only):
    record = records_only / "results" / "art_tag_verdicts.json"
    changed = json.loads(record.read_text())
    wrong = next(entry for entry in changed["verdicts"] if entry["verdict"] == "wrong")
    wrong["verdict"] = "right"
    record.write_text(json.dumps(changed))
    for path in figures.draw_all(records_only):
        moved = pixels(path) != pixels(root / figures.OUT / path.name)
        assert moved == path.name.startswith("art-tag-check-"), path.name


def test_a_changed_search_record_changes_its_chart_and_nothing_else(root, records_only):
    record = records_only / "results" / "search.json"
    changed = json.loads(record.read_text())
    changed["search"]["by_method"]["hybrid"]["multi_step"]["whole_answer"] += 5
    record.write_text(json.dumps(changed))
    for path in figures.draw_all(records_only):
        moved = pixels(path) != pixels(root / figures.OUT / path.name)
        assert moved == path.name.startswith("search-and-filters-"), path.name


def rename_a_type(reach):
    for cells in (reach["search"]["by_method"]["hybrid"], reach["filters"]["by_type"]):
        cells["riddle"] = cells.pop("count")


@pytest.mark.parametrize(
    "spoil, said",
    [
        (rename_a_type, "the types charted: "),
        (
            lambda reach: reach["passages"].update(cards=32494),
            "cards searched: 32494 against 32495",
        ),
        (
            lambda reach: reach["passages"].update(rulings=77164),
            "rulings searched: 77164 against 77130",
        ),
        (
            lambda reach: reach.update(snapshot="2025-01-01"),
            "the search's card files: '2025-01-01' against ",
        ),
        (
            lambda reach: reach.update(sources_snapshot="2025-01-01"),
            "the search's rulings: '2025-01-01' against ",
        ),
        (
            lambda reach: reach.update(tuning_questions=143),
            "tuning questions by type: 144 against 143",
        ),
        (
            lambda reach: reach["filters"]["by_type"]["none"].update(questions=23),
            "the types searched: ",
        ),
        (
            lambda reach: reach["search"]["by_method"]["hybrid"]["count"].update(whole_answer=1),
            "count answers: 1 held of 0 looked for, in 24 questions",
        ),
        (
            lambda reach: reach["search"]["by_method"]["hybrid"]["filter"].update(looked_for=25),
            "filter answers: ",
        ),
    ],
)
def test_a_search_record_that_does_not_fit_the_others_is_refused(records_only, capsys, spoil, said):
    record = records_only / "results" / "search.json"
    reach = json.loads(record.read_text())
    spoil(reach)
    record.write_text(json.dumps(reach))
    assert draw_figures(records_only) == 1
    printed = capsys.readouterr().out.strip()
    assert printed.startswith(f"The charts were not drawn: the records disagree: {said}")
    assert not (records_only / figures.OUT).exists()


@pytest.mark.parametrize(
    "key",
    ["snapshot", "sources_snapshot", "top", "passages", "tuning_questions", "search", "filters"],
)
def test_a_search_record_without_one_of_its_parts_is_refused_by_name(records_only, key):
    record = records_only / "results" / "search.json"
    reach = json.loads(record.read_text())
    del reach[key]
    record.write_text(json.dumps(reach))
    with pytest.raises(ValueError, match=f"results/search.json has no '{key}'"):
        figures.read_records(records_only)


def test_the_search_charts_title_says_only_what_the_record_holds(root):
    reach = json.loads((root / "results/search.json").read_text())
    assert figures.search_finding(reach) == (
        "Search's five cards hold the answer to 11 questions, every one a Lookup; "
        "filters set by hand reach 56, none of them a Lookup"
    )
    reach["filters"]["by_type"]["lookup"]["reached"] = 1
    assert figures.search_finding(reach) == (
        "Search's five cards hold the answer to 11 questions, every one a Lookup; "
        "filters set by hand reach 57"
    )
    reach["search"]["by_method"]["hybrid"]["filter"]["whole_answer"] = 2
    assert figures.search_finding(reach) == (
        "Search's five cards hold the answer to 13 questions; filters set by hand reach 57"
    )


def test_the_search_chart_says_how_many_templates_have_filters(root):
    reach = json.loads((root / "results/search.json").read_text())
    assert figures.search_method(reach) == (
        "The 144 tuning questions, 24 of each type, before any model reads or answers. Search: "
        "the whole answer is in the text of the five cards it hands on. Filters: written by hand "
        "for the 14 of the 36 question templates they fit, and set exactly right, so this is "
        "their ceiling."
    )
    reach["filters"]["templates"]["written"]["lookup-01"] = {"types": ["Elf"]}
    assert "for the 15 of the 37 question templates" in figures.search_method(reach)


def test_a_small_number_is_written_in_words():
    assert [figures.number_word(value) for value in (0, 5, 9, 10)] == ["no", "five", "nine", "10"]


@pytest.mark.parametrize(
    "spoil, said",
    [
        (lambda marked: marked["verdicts"].pop(), "art-tag verdicts: 49 of 50 marked"),
        (
            lambda marked: marked["verdicts"][0].update(tag_id="not drawn"),
            "art-tag verdicts: a verdict is for a label that was not drawn",
        ),
        (lambda marked: marked.update(seed="another seed"), "art-tag verdicts' seed"),
        (
            lambda marked: [entry.update(verdict="can't tell") for entry in marked["verdicts"]],
            "art-tag verdicts: none of the 50 could be judged",
        ),
    ],
)
def test_verdicts_that_do_not_fit_the_draw_are_refused_before_anything_is_drawn(
    records_only, capsys, spoil, said
):
    record = records_only / "results" / "art_tag_verdicts.json"
    marked = json.loads(record.read_text())
    spoil(marked)
    record.write_text(json.dumps(marked))
    assert draw_figures(records_only) == 1
    printed = capsys.readouterr().out.strip()
    assert printed.startswith(f"The charts were not drawn: the records disagree: {said}")
    assert not (records_only / figures.OUT).exists()


@pytest.mark.parametrize(
    "spoil, said",
    [
        (
            lambda draw: draw["labels_in_the_graph"].update(
                weak=draw["labels_in_the_graph"]["weak"] + 1
            ),
            "art tag links by weight: ",
        ),
        (
            lambda draw: draw.update(snapshot="2025-01-01"),
            "art tags' snapshot: '2025-01-01' against ",
        ),
    ],
)
def test_a_draw_that_does_not_fit_the_graph_is_refused_before_anything_is_drawn(
    records_only, capsys, spoil, said
):
    record = records_only / "results" / "art_tag_sample.json"
    draw = json.loads(record.read_text())
    spoil(draw)
    record.write_text(json.dumps(draw))
    assert draw_figures(records_only) == 1
    printed = capsys.readouterr().out.strip()
    assert printed.startswith(f"The charts were not drawn: the records disagree: {said}")
    assert not (records_only / figures.OUT).exists()


def test_the_art_tag_title_states_where_the_share_stands_against_the_bar():
    def found(share, low, high):
        return {
            "bar": 0.9,
            "clears_the_bar": share >= 0.9,
            "overall": {"share_right": share, "share_low": low, "share_high": high},
        }

    said = "Tagger's art tags are right"
    assert figures.art_tag_finding(found(0.762303, 0.59, 0.88)) == (
        f"{said} 76.2% of the time, and not even the interval reaches the 90% bar"
    )
    assert figures.art_tag_finding(found(0.81, 0.64, 0.92)) == (
        f"{said} 81.0% of the time, short of the 90% bar"
    )
    assert figures.art_tag_finding(found(0.95, 0.8, 0.99)) == (
        f"{said} 95.0% of the time, clearing the 90% bar"
    )


def test_the_figures_command_ends_on_a_plain_line(records_only, capsys):
    assert draw_figures(records_only) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "Drew 14 images into docs/images/ from the records in results/."
    )


def test_records_that_disagree_are_refused_before_anything_is_drawn(records_only, capsys):
    record = records_only / "results" / "graph.json"
    record.write_text(record.read_text().replace('"rulings": 77164', '"rulings": 77000'))
    assert draw_figures(records_only) == 1
    printed = capsys.readouterr().out.strip()
    assert printed.startswith("The charts were not drawn: the records disagree: rulings read")
    assert not (records_only / figures.OUT).exists()


@pytest.mark.parametrize(
    "broken, said",
    [
        ("[]", "results/graph.json is not the shape its command writes"),
        ('{"broken', "results/graph.json is not valid JSON"),
        ("{}", "results/graph.json has no 'sources_snapshot'"),
    ],
)
def test_a_broken_record_ends_on_a_plain_sentence(records_only, capsys, broken, said):
    (records_only / "results" / "graph.json").write_text(broken)
    assert draw_figures(records_only) == 1
    last = capsys.readouterr().out.strip().splitlines()[-1]
    assert last.startswith(f"The charts were not drawn: {said}")


def test_a_broken_layout_leaves_the_charts_already_there_untouched(records_only, monkeypatch):
    out = records_only / figures.OUT
    figures.draw_all(records_only)
    before = {path.name: path.read_bytes() for path in out.glob("*.png")}
    finish = figures.Canvas.finish

    def spill(canvas, bottom, notes, gap=64):
        finish(canvas, bottom, notes, gap)
        canvas.text(canvas.w - 10, 100, "past the edge")

    monkeypatch.setattr(figures.Canvas, "finish", spill)
    with pytest.raises(ValueError, match="the layout is broken"):
        figures.draw_all(records_only)
    assert {path.name: path.read_bytes() for path in out.glob("*.png")} == before
    assert [path.name for path in out.parent.iterdir()] == [out.name], "no scratch left"


def test_every_rank_above_the_break_is_drawn_on_both_sides(root):
    """No rank is missing down to the deepest one drawn to scale, on either side."""
    answers = json.loads((root / "results/answers_2024.json").read_text())
    ranks = figures.artist_ranks(answers["artists"])
    deepest = ranks["deepest"]
    for side in ("left", "right"):
        drawn = sorted(rank for rank in ranks[side].values() if rank <= deepest)
        assert drawn == list(range(1, deepest + 1)), side
    assert all(ranks["right"][a] <= deepest for a in ranks["right_only"])
    for artist in ranks["left"]:
        assert artist in ranks["left_count"] and artist in ranks["right_count"]


def test_the_break_names_the_ranks_it_leaves_out():
    assert figures.skipped_ranks(18, [23, 40]) == "ranks 19 to 22 and 24 to 39"
    assert figures.skipped_ranks(18, [20]) == "rank 19"
    assert figures.skipped_ranks(18, [19]) == ""


def test_text_below_twelve_points_is_refused():
    figures._style(figures.THEMES["light"])
    canvas = figures.Canvas(figures.THEMES["light"], height=200)
    with pytest.raises(ValueError, match="below the 12 pt floor"):
        canvas.text(100, 100, "too small", size=11)


def test_the_layout_check_catches_text_on_text_and_out_of_the_frame():
    figures._style(figures.THEMES["dark"])
    canvas = figures.Canvas(figures.THEMES["dark"], height=300)
    canvas.text(200, 100, "one line")
    canvas.text(210, 104, "another line")
    canvas.text(1590, 200, "past the edge")
    canvas.fig.canvas.draw()
    problems = canvas.lint()
    assert any(p.startswith("text on text: 'one line'") for p in problems)
    assert any(p.startswith("out of the frame: 'past the edge'") for p in problems)


def test_orange_is_kept_for_community_data_alone():
    for theme in figures.THEMES.values():
        others = {key: value for key, value in theme.items() if not key.startswith("community")}
        assert theme["community"] not in str(others)


def test_white_and_black_dots_look_the_same_in_both_themes():
    light, dark = (figures.THEMES[mode]["mana"] for mode in ("light", "dark"))
    for colour in ("white", "black"):
        fill, ring = light[colour]
        assert (fill, ring) == dark[colour]
        assert ring  # a fill with a ring, never a bare ring
