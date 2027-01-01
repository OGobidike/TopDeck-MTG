"""The README and the blueprint make claims. These tests fail when a claim drifts."""

import json
import re
from collections import Counter
from dataclasses import fields
from math import sqrt
from statistics import NormalDist, fmean, variance

import pgparse
import pytest
from psycopg.conninfo import conninfo_to_dict

from topdeck import (
    baseline,
    claude,
    cli,
    contenders,
    contest,
    embed,
    failures,
    fence,
    filters,
    final,
    freenumbers,
    golden,
    graph,
    mend,
    report,
    router,
    runs,
    scales,
    search,
    tags,
    web,
)
from topdeck.cli import score_tags
from topdeck.graph import COMMUNITY_LINK_TABLES, GIVEN_LINK_TABLES, LINK_TABLES
from topdeck.pages import ANSWERS_PAGE, artist_headline, render_answers
from topdeck.snapshot import ALL_FILES, ART_TAGS, ORACLE_TAGS, RULINGS

PHASE_ROW = re.compile(r"^\| (\d\. [^|]+?) \|", flags=re.MULTILINE)
# What an unfinished write-up leaves behind: $TOTAL_REVENUE, COUNTRY_1, TODO, TBD.
PLACEHOLDER = re.compile(r"\$[A-Z_]{4,}|\b[A-Z]{4,}_\d\b|\bTODO\b|\bTBD\b|⟦")


def test_the_test_count_in_the_readme_is_current(root):
    written = sum(
        len(re.findall(r"^def test_", path.read_text(), flags=re.MULTILINE))
        for path in (root / "tests").glob("test_*.py")
    )
    quoted = re.findall(r"\*\*(\d+) tests\*\*", (root / "README.md").read_text())
    assert quoted == [str(written)], f"README says {quoted}, tests/ holds {written}"


def test_the_tests_ci_skips_are_the_ones_the_readme_counts(root):
    tests = "\n".join(path.read_text() for path in (root / "tests").glob("test_*.py"))
    fastembed = len(re.findall(r'^ +pytest\.importorskip\("fastembed"', tests, flags=re.MULTILINE))
    package = len(re.findall(r"^    model, httpx2 = real_client\(", tests, flags=re.MULTILINE))
    rules = len(re.findall(r"^@real$", tests, flags=re.MULTILINE))
    skipped = fastembed + package + rules
    assert (
        f"all but {NUMBER_WORDS[skipped]}: {NUMBER_WORDS[fastembed]} loads FastEmbed itself and "
        f"needs the `search` extra, {NUMBER_WORDS[package]} load Anthropic's own package and need "
        f"the `model` extra, and {NUMBER_WORDS[rules]} read the pinned rules, and CI fetches none "
        "of these" in (root / "README.md").read_text()
    )


def test_the_readme_and_the_blueprint_name_the_same_phases(root):
    readme = PHASE_ROW.findall((root / "README.md").read_text())
    blueprint = PHASE_ROW.findall((root / "docs/BLUEPRINT.md").read_text())
    assert len(blueprint) == 9
    assert readme == blueprint


def test_every_task_from_t0_to_t11_is_in_the_blueprint_once(root):
    table = "\n".join(
        line
        for line in (root / "docs/BLUEPRINT.md").read_text().splitlines()
        if PHASE_ROW.match(line)
    )
    assert sorted(re.findall(r"\bT(\d+)\b", table), key=int) == [str(n) for n in range(12)]
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    assert "Nine phases, twelve tasks" in blueprint


def test_the_question_counts_in_the_blueprint_add_up(root):
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    sources = [int(n) for n in re.findall(r"^- \*\*(\d+) ", blueprint, flags=re.MULTILINE)]
    assert sources == [288, 40, 108, 80, 20]
    assert sum(sources) == 536  # "about 540"
    assert "about 540 questions" in blueprint


def test_no_placeholder_is_left_in_any_paper(root):
    for name in (
        "README.md",
        "docs/BLUEPRINT.md",
        "docs/2024-QUESTIONS.md",
        "docs/POOL-MARKING.md",
        "questions/chosen.md",
    ):
        found = PLACEHOLDER.findall((root / name).read_text())
        assert not found, f"{name} still holds {found}"


def test_every_link_inside_the_repo_leads_somewhere(root):
    readme = (root / "README.md").read_text()
    for target in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", readme):
        if not target.startswith("http"):
            assert (root / target).exists(), f"README links to {target}, which isn't there"


def test_the_readme_says_no_prompt_has_changed_only_while_none_has(root):
    prompts = contenders.read_prompts()
    # What each contender was told on the day four sealed questions were seen in a rehearsal.
    assert {name: contenders.fingerprint(name, prompts) for name in contenders.LETTERS} == {
        "A": "e18c0b7a4bbb4926",
        "B": "1291abb2afee68a6",
        "C": "072669e95eb2d10d",
        "D": "0ebbabd0c806f405",
    }, "a prompt has changed, so say so where the README tells of the four questions seen"
    said = "Every prompt of version 1 had its final wording by then, and none has changed since."
    assert said in (root / "README.md").read_text(encoding="utf-8")


def test_the_blueprint_heading_the_readme_points_at_exists(root):
    assert "\n## The questions\n" in (root / "docs/BLUEPRINT.md").read_text()


def test_the_card_numbers_in_the_readme_are_the_recorded_ones(root):
    readme = (root / "README.md").read_text()
    record = json.loads((root / "results/cards.json").read_text())
    for key in ("entries", "cards", "printings"):
        assert f"{record[key]:,}" in readme, f"README is missing {key} = {record[key]:,}"
    for reason, number in record["left_out"].items():
        row = f"| {number:,} | {reason[0].upper()}{reason[1:]} |"
        assert row in readme, f"README is missing the row {row}"
    assert record["snapshot"] in readme


def test_the_recorded_count_adds_up(root):
    record = json.loads((root / "results/cards.json").read_text())
    assert record["cards"] + sum(record["left_out"].values()) == record["entries"]
    assert len(record["card_ids_sha256"]) == 64


def test_the_graph_numbers_in_the_readme_are_the_recorded_ones(root):
    readme = (root / "README.md").read_text()
    tables = json.loads((root / "results/graph.json").read_text())["tables"]
    for table, rows in tables.items():
        assert f"| `{table}` | {rows:,} |" in readme, f"README is missing {table} = {rows:,}"
    assert set(LINK_TABLES) <= set(tables)
    links = sum(tables[table] for table in LINK_TABLES)
    assert f"**{links:,} links**" in readme


def test_the_graph_and_the_card_count_agree(root):
    tables = json.loads((root / "results/graph.json").read_text())["tables"]
    cards = json.loads((root / "results/cards.json").read_text())
    assert tables["cards"] == cards["cards"]
    assert tables["printings"] <= cards["printings"]
    assert tables["printing_artist"] <= tables["printings"]


def test_the_answers_page_is_exactly_what_the_record_writes(root):
    recorded = json.loads((root / "results/answers_2024.json").read_text())
    assert (root / ANSWERS_PAGE).read_text() == render_answers(recorded)


def test_the_headline_answers_in_the_readme_are_the_recorded_ones(root):
    readme = (root / "README.md").read_text()
    recorded = json.loads((root / "results/answers_2024.json").read_text())
    elf = recorded["elves_and_goblins"]["elves_green"]
    goblin = recorded["elves_and_goblins"]["goblins_red"]
    for claim in (
        f"{elf['with_colour']:,} of {elf['cards']:,} Elf creatures are green, "
        f"**{elf['lift']:.2f} times**",
        f"{goblin['with_colour']:,} of {goblin['cards']:,} are red, **{goblin['lift']:.2f} times**",
        artist_headline(recorded["artists"]),
    ):
        assert claim in readme, f"README is missing: {claim}"


def test_the_recorded_answers_add_up(root):
    recorded = json.loads((root / "results/answers_2024.json").read_text())
    tables = json.loads((root / "results/graph.json").read_text())["tables"]
    assert recorded["artists"]["printings"] == tables["printing_artist"]
    assert recorded["artists"]["artists"] == tables["artists"]
    assert recorded["subtypes_in_colours"]["cards"] == tables["cards"]
    three = recorded["subtypes_in_colours"]
    for row in recorded["elves_and_goblins"]["commonest_subtypes"] + three["strongest"]:
        assert row["share_low"] <= row["share"] <= row["share_high"]
        assert row["lift_low"] <= row["lift"] <= row["lift_high"]
        assert row["with_colour"] <= row["cards"]
    for row in three["most_even"]:
        assert abs(sum(row["share"].values()) - 1) < 1e-5, row["subtype"]
        assert row["one_coloured_cards"] >= 30
    leader = recorded["artists"]["by_printings"][0]
    assert leader["basic_lands"] <= leader["printings"]


PICTURE = re.compile(
    r'<picture>\s*<source media="\(prefers-color-scheme: dark\)" srcset="([^"]+)-dark\.png">'
    r'\s*<img alt="([^"]+)" src="([^"]+)-light\.png">\s*</picture>'
)
PAGES = ("README.md", "docs/2024-QUESTIONS.md")


def charts_on(root, page: str) -> list[str]:
    """The charts a page shows, as paths from the repo's root, each checked to come as a
    light and dark pair with words for a reader who can't see it."""
    found = []
    for dark, alt, light in PICTURE.findall((root / page).read_text()):
        assert dark == light, f"{page} pairs {dark} with {light}"
        assert len(alt) > 20, f"{page} gives {dark} too little alt text"
        found.append(str((root / page).parent.joinpath(dark).relative_to(root)))
    return found


def test_every_chart_a_page_shows_is_drawn_light_and_dark(root):
    shown = {page: charts_on(root, page) for page in PAGES}
    for page, charts in shown.items():
        assert charts, f"{page} shows no chart"
        for chart in charts:
            for mode in ("light", "dark"):
                assert (root / f"{chart}-{mode}.png").is_file(), f"{page}: {chart}-{mode}"
    drawn = {
        str(path.relative_to(root)).rsplit("-", 1)[0]
        for path in (root / "docs/images").glob("*.png")
    }
    assert drawn == {chart for charts in shown.values() for chart in charts}


def test_the_hero_is_near_the_top_and_each_question_has_its_chart(root):
    readme = (root / "README.md").read_text()
    assert readme.index("what-topdeck-knows-dark.png") < readme.index("## 🗺️ Where it stands")
    page = (root / "docs/2024-QUESTIONS.md").read_text()
    sections = re.split(r"^## \d\. ", page, flags=re.MULTILINE)[1:]
    charts = ["lift-by-subtype", "artists-basic-lands", "subtypes-by-colour"]
    for section, chart in zip(sections, charts, strict=True):
        assert f"images/{chart}-dark.png" in section


def test_the_sources_numbers_in_the_readme_are_the_recorded_ones(root):
    readme = (root / "README.md").read_text()
    record = json.loads((root / "results/graph.json").read_text())
    cards = record["tables"]["cards"]
    reach, read, skipped = record["coverage"], record["files_read"], record["skipped"]
    official = sum(record["tables"][table] for table in GIVEN_LINK_TABLES)
    community = sum(record["tables"][table] for table in COMMUNITY_LINK_TABLES)
    for claim in (
        f"{official:,} official and {community:,} from the community",
        f"pinned on {record['sources_snapshot']}",
        f"Scryfall's file holds {read['rulings']:,}, and "
        f"{read['rulings written by Scryfall']:,} of them were written by Scryfall's own staff",
        f"except the {record['methods']['rulings']['scryfall']:,} Scryfall's own staff wrote",
        f"the {record['methods']['rulings']['scryfall']:,} of those on cards that count are "
        "marked as Scryfall's",
        f"{reach['rulings']:,} of the {cards:,} cards ({reach['rulings'] / cards:.1%}) have at "
        "least one ruling",
        f"only {round(reach['rulings'] / cards * 10)} in 10 have a ruling",
        f"{record['unlinked_tags']['oracle tags']:,} Oracle Tags and "
        f"{record['unlinked_tags']['art tags']:,} Art Tags link to nothing that counts",
        f"{reach['oracle tags']:,} ({reach['oracle tags'] / cards:.1%}) have an Oracle Tag",
        f"{reach['art tags']:,} ({reach['art tags'] / cards:.0%}) have a picture with an Art Tag",
        f"{skipped['rulings']['for a card that doesn' + chr(39) + 't count']:,} rulings for "
        f"cards that don't count and {skipped['rulings']['an exact repeat of another ruling']:,} "
        "exact repeats",
        f"{sum(skipped['oracle tag links'].values()):,} Oracle Tag links on cards that don't count",
        f"{sum(skipped['art tag links'].values()):,} Art Tag links on pictures that no real "
        "printing of a counted card has",
    ):
        assert claim in readme, f"README is missing: {claim}"


def test_the_art_tag_draw_in_the_readme_is_the_recorded_one(root):
    readme = (root / "README.md").read_text()
    record = json.loads((root / "results/art_tag_sample.json").read_text())
    quotas = record["quotas"]
    drawn = sum(quotas.values())
    assert len(record["sample"]) == drawn
    assert f"draws {drawn} tagged pictures" in readme
    words = ", ".join(f"{quotas[w]} {w.replace('_', ' ')}" for w in list(quotas)[:-1])
    last = list(quotas)[-1]
    assert f"{words} and {quotas[last]} {last.replace('_', ' ')}" in readme
    assert f"my check of {drawn} art tags" in readme


def test_the_art_tag_draw_is_whole(root):
    record = json.loads((root / "results/art_tag_sample.json").read_text())
    rows = record["sample"]
    assert record["seed"] == tags.SEED
    assert record["quotas"] == tags.QUOTAS
    assert record["how"] == tags.how(tags.QUOTAS)
    assert [row["number"] for row in rows] == list(range(1, len(rows) + 1))
    for weight, quota in record["quotas"].items():
        assert sum(row["weight"] == weight for row in rows) == quota
        assert quota <= record["labels_in_the_graph"][weight]
    tables = json.loads((root / "results/graph.json").read_text())["tables"]
    assert sum(record["labels_in_the_graph"].values()) == tables["illustration_art_tag"]
    for row in rows:
        assert row["link"] == tags.link(row["set"], row["collector_number"])
        assert row["card"] and row["tag"] and row["illustration_id"] and row["tag_id"]
        assert row["face"] in ("front", "back")
        assert "annotation" not in row, "volunteers' notes stay out of the repo"
    assert len({(row["illustration_id"], row["tag_id"]) for row in rows}) == len(rows)


NUMBER_WORDS = dict(enumerate("nought one two three four five six seven".split()))


def test_the_pinned_files_in_the_readme_are_the_pinned_ones(root):
    readme = (root / "README.md").read_text()
    assert f"{sum(file.packed_bytes for file in ALL_FILES) / 1e6:.1f} MB" in readme
    assert f"fetch the {NUMBER_WORDS[len(ALL_FILES)]} pinned files" in readme
    assert f"{NUMBER_WORDS[len(ALL_FILES)]} pinned files, one rule" in readme


def test_the_blueprint_table_of_rulings_and_tags_is_the_recorded_one(root):
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    read = json.loads((root / "results/graph.json").read_text())["files_read"]
    for row in (
        f"| {read['rulings']:,} rulings, {read['rulings written by Scryfall']:,} of them written "
        f"by Scryfall's staff; {RULINGS.packed_bytes / 1e6:.1f} MB packed |",
        f"| {read['oracle tags']:,} tags used {read['oracle tag links']:,} times; "
        f"{ORACLE_TAGS.packed_bytes / 1e6:.1f} MB packed |",
        f"| {read['art tags']:,} tags used {read['art tag links']:,} times; "
        f"{ART_TAGS.packed_bytes / 1e6:.1f} MB packed |",
    ):
        assert row in blueprint, f"the blueprint is missing: {row}"
    assert f"All {NUMBER_WORDS[len(ALL_FILES)]} are gzipped JSON Lines files" in blueprint


def test_the_community_links_in_the_readme_split_as_recorded(root):
    readme = (root / "README.md").read_text()
    tables = json.loads((root / "results/graph.json").read_text())["tables"]
    on_cards = tables["card_oracle_tag"] + tables["illustration_art_tag"]
    between = tables["art_tag_parent"] + tables["oracle_tag_parent"]
    assert on_cards + between == sum(tables[table] for table in COMMUNITY_LINK_TABLES)
    assert (
        f"Of the community ones, {on_cards:,} tag a card or a picture, and {between:,} tie a "
        "tag to its parent tag" in readme
    )


def test_what_the_papers_say_the_art_tag_bar_takes_is_what_the_score_does(root):
    """The share of median links, what the overall is worth, and how many of the
    median labels may be wrong with the bar still cleared, worked out from the record."""
    readme = (root / "README.md").read_text()
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    record = json.loads((root / "results/art_tag_sample.json").read_text())
    in_graph, quotas = record["labels_in_the_graph"], record["quotas"]
    median = quotas["median"]
    assert f"{in_graph['median'] / sum(in_graph.values()):.1%} of the art-tag links are median" in (
        readme
    )
    _, worth = tags.weighted(in_graph, {w: (quotas[w], quotas[w]) for w in quotas})
    for paper in (readme, blueprint):
        assert f"worth about {worth:.0f} labels" in paper

    def clears(wrong_median: int) -> bool:
        marks = []
        for row in record["sample"]:
            wrong = row["weight"] == "median" and wrong_median > 0
            wrong_median -= wrong
            marks.append(
                {
                    "illustration_id": row["illustration_id"],
                    "tag_id": row["tag_id"],
                    "verdict": "wrong" if wrong else "right",
                }
            )
        return tags.score(record, {"verdicts": marks})["clears_the_bar"]

    most = max(k for k in range(median + 1) if clears(k))
    assert not clears(most + 1)
    for paper in (readme, blueprint):
        assert f"only if at most {most} of those {median} are wrong" in paper


def art_tag_records(root) -> tuple[dict, dict]:
    """The draw of 50 art tags and my verdicts on it."""
    draw = json.loads((root / "results/art_tag_sample.json").read_text())
    marked = json.loads((root / "results/art_tag_verdicts.json").read_text())
    return draw, marked


def test_my_art_tag_verdicts_are_whole(root):
    """One verdict for each drawn label, keyed by picture and tag, with no notes, in the
    shape `tags score --table` writes."""
    path = root / "results/art_tag_verdicts.json"
    draw, marked = art_tag_records(root)
    assert path.read_text() == json.dumps(marked, indent=2) + "\n"
    assert set(marked) == {"seed", "verdicts"}
    assert marked["seed"] == draw["seed"] == tags.SEED
    drawn = {(row["illustration_id"], row["tag_id"]): row["number"] for row in draw["sample"]}
    verdicts = marked["verdicts"]
    assert len(verdicts) == len(drawn) == sum(draw["quotas"].values()) == 50
    for entry in verdicts:
        assert set(entry) == {"number", "illustration_id", "tag_id", "verdict"}, "no notes"
        key = (entry["illustration_id"], entry["tag_id"])
        assert drawn.get(key) == entry["number"], f"#{entry['number']} is not that drawn label"
        assert entry["verdict"] in tags.VERDICTS
    assert {(entry["illustration_id"], entry["tag_id"]) for entry in verdicts} == set(drawn)
    assert [entry["number"] for entry in verdicts] == sorted(drawn.values())


def test_the_art_tag_score_in_the_papers_is_the_recorded_one(root):
    readme = (root / "README.md").read_text()
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    draw, marked = art_tag_records(root)
    found = tags.score(draw, marked)
    overall, rows = found["overall"], found["by_weight"]
    assert found["marked"] == found["drawn"] and found["clears_the_bar"] is False
    assert overall["share_high"] < found["bar"], "the papers say the bar is above the interval"
    share = f"{overall['share_right']:.1%}"
    interval = f"{overall['share_low']:.0%} to {overall['share_high']:.0%}"
    bar = f"{found['bar']:.0%}"
    judged = found["drawn"] - found["cant_tell"]
    worth = overall["worth_about"]

    def said(row) -> str:
        return f"{row['right']} of {row['right'] + row['wrong']}"

    def span(row) -> str:
        return f"{row['share_low']:.0%} to {row['share_high']:.0%}"

    in_graph = draw["labels_in_the_graph"]
    links = sum(in_graph.values())
    median = rows["median"]
    for claim in (
        f"My check of 50 art tags is scored too: of those I could judge, Tagger's labels are "
        f"right {share} of the time, short of the {bar} bar I set before marking",
        f"| ✅ Done: the art tags scored {share} right, short of my {bar} bar |",
        f"<img alt=\"Tagger's art tags are right {share} of the time, and not even the "
        f'interval, {interval}, reaches the {bar} bar set before marking."',
        f"{share} are right (95% interval {interval}), short of the {bar} I asked for, and the "
        "bar sits above even the top of the interval",
        f"{median['wrong']} of the {median['right'] + median['wrong']} I could judge are wrong",
        f"I couldn't tell {found['cant_tell']} of the {found['drawn']} from the picture alone, "
        f"so the overall rests on the other {judged} and is worth about {worth} labels",
        f"all {rows['very_strong']['drawn']} very strong labels are right",
        f"My check of 50 art tags found {share} right (95% interval {interval}), short of my "
        f"{bar} bar",
        f"on {judged} labels I could judge",
        f"| **All, weighted by links** | 100% | **{share}** | **{interval}** | "
        f"{found['cant_tell']} of {found['drawn']} |",
    ):
        assert claim in readme, f"README is missing: {claim}"
    assert rows["very_strong"]["right"] == rows["very_strong"]["drawn"]
    for weight, row in rows.items():
        name = tags.words(weight).capitalize()
        table_row = (
            f"| {name} | {in_graph[weight] / links:.1%} | {said(row)} | {span(row)} | "
            f"{row['cant_tell']} of {row['drawn']} |"
        )
        assert table_row in readme, f"README is missing the row {table_row}"
    by_weight = ", ".join(
        f"{tags.words(w)} {said(rows[w])}{' right' if i == 0 else ''} ({span(rows[w])})"
        for i, w in enumerate(list(rows)[:-1])
    )
    last = list(rows)[-1]
    for claim in (
        f"{share} are right (95% interval {interval}), so even the top of the interval is short "
        f"of {bar}",
        f"I couldn't tell {found['cant_tell']} of the {found['drawn']} from the picture alone, "
        f"so the overall rests on {judged} labels and is worth about {worth}",
        f"By weight: {by_weight} and {tags.words(last)} {said(rows[last])} ({span(rows[last])})",
        f"Done: both reproduce, and the art tags score {share} right, short of the {bar} bar |",
        f"I checked a fixed sample of 50 art tags by eye: {share} are right (95% interval "
        f"{interval}), short of my {bar} bar",
        "(the first six landed in Phase 1, the seventh in Phase 3, and the eighth is the final "
        "table's)",
    ):
        assert claim in blueprint, f"the blueprint is missing: {claim}"
    drawn = {path.name for path in (root / "docs/images").glob("*-light.png")}
    assert len(drawn - {f"{report.CHART}-light.png"}) == 7


# The drawn labels whose tag names a place: a plane, a city, a region or a country, and
# those whose tag says how the art was made. By my rules a picture alone can't show either,
# so each of these leans to can't tell.
PLACES = {
    3: "otawara",
    9: "zendikar",
    24: "orazca",
    26: "panorama-ltr-isengard",
    33: "italy",
    38: "zendikar",
    40: "helm's deep",
    41: "arcavios",
    45: "indatha",
}
MADE = {11: "digital painting"}


def test_the_place_recount_in_the_papers_is_the_score_with_places_as_cant_tell(root):
    """Counting the place labels I marked wrong as can't tell still misses the bar, and
    counting the place and the how-it-was-made labels I marked right as can't tell too only
    lowers the share, and still misses."""
    readme = (root / "README.md").read_text()
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    draw, marked = art_tag_records(root)
    rows = {row["number"]: row for row in draw["sample"]}
    assert {number: rows[number]["tag"] for number in PLACES} == PLACES
    assert {number: rows[number]["tag"] for number in MADE} == MADE
    given = {entry["number"]: entry["verdict"] for entry in marked["verdicts"]}
    wrong = sorted(number for number in PLACES if given[number] == "wrong")
    right = sorted(number for number in PLACES if given[number] == "right")
    made = sorted(number for number in MADE if given[number] != "can't tell")
    assert all(given[number] == "right" for number in made), "the papers say I marked it right"
    departures = wrong + right + made

    def recount(numbers) -> dict:
        return tags.score(
            draw,
            {
                "verdicts": [
                    {**entry, "verdict": "can't tell"} if entry["number"] in numbers else entry
                    for entry in marked["verdicts"]
                ]
            },
        )

    found = recount(wrong)
    overall = found["overall"]
    assert found["clears_the_bar"] is False
    assert overall["share_low"] <= found["bar"] <= overall["share_high"]
    assert overall["share_right"] > tags.score(draw, marked)["overall"]["share_right"]
    every = recount(departures)
    assert every["clears_the_bar"] is False
    assert every["overall"]["share_right"] < overall["share_right"]
    assert every["cant_tell"] == tags.score(draw, marked)["cant_tell"] + len(departures)
    weights = [rows[number]["weight"] for number in wrong]
    numbers = f"{', '.join(map(str, wrong[:-1]))} and {wrong[-1]}"
    kinds = f"{weights.count('median')} median and {weights.count('weak')} weak"
    assert len(weights) == weights.count("median") + weights.count("weak")

    def share(recounted) -> str:
        said = recounted["overall"]
        return f"{said['share_right']:.1%} ({said['share_low']:.0%} to {said['share_high']:.0%})"

    assert len(right) == len(made) == 1, "the papers name one of each, marked right"
    named = f"number {right[0]}, a place, and number {made[0]}, on how the art was made"
    for claim in (
        f"Yet I marked {len(wrong)} place labels wrong: numbers {numbers} in the draw, {kinds}.",
        f"And I marked {len(right + made)} such labels right: {named}.",
        f"Counted as can't tell instead, the {len(wrong)} I marked wrong give {share(found)}, "
        f"worth about {overall['worth_about']} labels: still short of the bar, though the bar "
        "is then inside the interval",
        f"With all {len(departures)} counted as can't tell, the overall is {share(every)}, worth "
        f"about {every['overall']['worth_about']} labels: short of the bar too.",
    ):
        assert claim in readme, f"README is missing: {claim}"
    for claim in (
        f"though {len(departures)} of my marks on places and on how the art was made depart "
        "from the can't-tell rule",
        f"I marked wrong {len(wrong)} labels that name a place",
        f"Counted as can't tell instead, the overall is {share(found)}, still short of the bar",
        f"I marked right {len(right + made)} where the rules lean the same way: {named}.",
        f"With all {len(departures)} counted as can't tell, the overall is {share(every)}, "
        "short of the bar too.",
    ):
        assert claim in blueprint, f"the blueprint is missing: {claim}"


def test_the_score_command_says_plainly_that_the_art_tags_miss_the_bar(root, capsys):
    draw, marked = art_tag_records(root)
    found = tags.score(draw, marked)
    overall = found["overall"]
    assert (
        score_tags(root / "results/art_tag_sample.json", root / "results/art_tag_verdicts.json")
        == 0
    )
    said = capsys.readouterr().out.strip().splitlines()
    assert said[-2] == (
        "Weighted by the art tags of each weight in the graph, the verdicts are worth about "
        f"{overall['worth_about']} labels. Marked can't tell, and left out: {found['cant_tell']}."
    )
    assert said[-1] == (
        f"{overall['share_right']:.1%} are right (95% interval {overall['share_low']:.0%} to "
        f"{overall['share_high']:.0%}), which misses the bar of {tags.BAR:.0%}."
    )


def golden_record(root) -> dict:
    return json.loads((root / "results/golden.json").read_text())


def test_the_readme_gives_the_golden_records_own_numbers(root):
    from topdeck import golden

    readme = (root / "README.md").read_text()
    record = golden_record(root)
    templates, questions = record["templates"], record["questions"]
    per_type = len(templates) // len(golden.TYPES)
    held = sum(t["split"] == "held_back" for t in templates)
    for claim in (
        f"**{len(templates)} templates give {len(questions)} questions**",
        f"Each type has {per_type} templates, and each template is filled "
        f"{record['fillings_per_template']} ways",
        f"each type has {per_type * record['fillings_per_template']} questions",
        f"the same graph always gives the same {len(questions)}",
        f"{len(templates) - held} templates are for tuning and {held} are held back, "
        f"{per_type // 2} of each type, so {len(questions) // 2} questions sit on each side",
        f"A list answer holds 1 to {record['list_max']} items",
        f"A Best-of question has 1 to {record['tie_max']} tied at the top",
        f"No value of a blank is used in more than {golden.SAME_VALUE_MAX} of a template's "
        f"{record['fillings_per_template']} questions",
        f"the {record['fillings_per_template']} questions of a template have "
        f"{record['fillings_per_template']} different answers",
        f"fills the {len(templates)} templates again",
        f"checks all {len(questions)} true answers",
        f"The {len(questions)} template questions are written",
        f"Done: the {len(questions)} template questions and their true answers",
        f"works out every one of the {len(questions)} again",
        f"The {len(templates)} question templates",
    ):
        assert claim in readme, f"README is missing: {claim}"
    assert "seconds" not in readme and "half a minute" not in readme
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    assert f"holds 1 to {record['list_max']} items" in blueprint
    date = golden.SEED.removeprefix("topdeck-golden-")
    for claim in (
        f"**The template questions are written** ({date}, the first part of T4). "
        f"The {len(templates)} templates are in",
        f"Their {len(questions)} questions are recorded",
        f"**{len(questions)} from templates.** Each of the six provable types gets {per_type} "
        f"templates, and each template is filled in {record['fillings_per_template']} ways.",
    ):
        assert claim in blueprint, f"the blueprint is missing: {claim}"
    sealed = (
        "The held-back half was sealed by its hash before any contender was written, and is "
        "opened once, for the final table, when the hash proves it unchanged. The seal keeps the "
        "held-back questions "
        "out of the repo and proves them unchanged; anyone who runs the build on the card "
        "files can still read them."
    )
    assert sealed in readme and sealed in blueprint
    assert "**The seal proves; it does not hide.**" in blueprint
    held = [q for q in questions if q["split"] == "held_back"]
    assert held and all(set(q) == {"id", "template", "type", "split"} for q in held)
    assert len(record["held_back_sha256"]) == 64
    assert "only its id, template and side, with one SHA-256 over the whole held-back half" in (
        readme
    )


def records(root) -> dict[str, dict]:
    """The records of the golden set's parts: the templates, my 108, the paraphrases and
    the out-of-scope set."""
    return {
        name: json.loads((root / f"results/{name}.json").read_text())
        for name in ("golden", "chosen", "paraphrases", "out_of_scope")
    }


def test_the_golden_sets_sources_in_the_papers_are_the_records(root):
    readme = (root / "README.md").read_text()
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    found = records(root)
    templates = len(found["golden"]["questions"])
    chosen = len(found["chosen"]["questions"])
    paraphrased = len(found["paraphrases"]["tuning"]) + len(found["paraphrases"]["held_back"])
    out_of_scope = len(found["out_of_scope"]["questions"])
    meaning = int(re.search(r"^- \*\*(\d+) on meaning,", blueprint, flags=re.MULTILINE)[1])
    written = templates + chosen + paraphrased + out_of_scope
    sources = [int(n) for n in re.findall(r"^- \*\*(\d+) ", blueprint, flags=re.MULTILINE)]
    assert sources == [templates, meaning, chosen, paraphrased, out_of_scope]
    for claim in (
        f"It holds {written + meaning} questions from five sources. {written} of them were "
        f"written for version 1, and the {meaning} on meaning came with version 2:",
        f"- **{templates} from templates,**",
        f"- **{chosen} I chose**",
        f"- **{paraphrased} paraphrases**",
        f"- **{out_of_scope} out of scope,**",
        f"- **{meaning} on meaning,**",
        f"the {meaning} questions on meaning.",
    ):
        assert claim in readme, f"README is missing: {claim}"
    assert f"Four of the five were written for version 1: {written} questions." in blueprint
    assert f"The {meaning} on meaning came with version 2" in blueprint
    fresh = json.loads((root / "results/fresh.json").read_text())
    named = [q["kind"] for q in [*fresh["tuning"], *fresh["held_back"]]]
    assert named.count("meaning") + named.count("mixed") == meaning


def test_how_the_108_are_scored_in_the_papers_is_the_record(root):
    from topdeck import chosen

    readme = (root / "README.md").read_text()
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    record = records(root)["chosen"]
    counts = chosen.tally(record)
    for method, count in counts.items():
        name = method[0].upper() + method[1:]
        assert f"| {name} | {count} |" in readme, method
        assert f"| {name} | {count} |" in blueprint, method
    keyed = counts["proved"] + counts["ruling"]
    rulings = len(chosen.citations(record))
    pools = [q["pool_size"] for q in record["questions"] if q["method"] == "pooled"]
    holding = sum(size > 0 for size in pools)
    assert holding == counts["pooled"] - 1, "one pool, question 17's, is empty"
    cross = record["cross_checked"]
    for claim in (
        f"Each of the {len(record['questions'])} questions I chose has its way of being scored, "
        f"and {keyed + counts['pooled']} of them have their key: the {keyed} proved and ruling "
        f"questions, and the {counts['pooled']} pooled.",
        f"What is left: my labels for {counts['labelled']} questions, and answers to the 40 "
        "questions on meaning.",
        f"- **{keyed} have their key now,** the proved and the ruling questions",
        f"Each of the {rulings} rulings the ruling keys name is found again",
        f"works out the {cross['proved']} proved keys again, and finds the "
        f"{cross['citations']} rulings and rules texts",
        f"The {counts['pooled']} pools hold {chosen.pool_job(record):,} cards or names in all, "
        f"{max(pools)} of them in one pool",
        f"- **{counts['labelled']} of my 108 wait on my labels, and the "
        f"{counts['pooled']} pooled keys rest on Claude's marks.**",
        f"The {counts['pooled']}th pool, question 17's, is empty, so its key is none, as its "
        "scoring says.",
    ):
        assert claim in readme, f"README is missing: {claim}"
    for claim in (
        f"The {keyed} proved and ruling questions have their keys now",
        f"A ruling key names each of its {rulings} rulings",
        f"works out the {cross['proved']} proved keys and the {cross['citations']} rulings and "
        "rules texts again",
        f"The {counts['pooled']} pools hold {chosen.pool_job(record):,} cards or names",
    ):
        assert claim in blueprint, f"the blueprint is missing: {claim}"


def test_the_none_answers_the_papers_name_are_the_records(root):
    readme = (root / "README.md").read_text()
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    questions = records(root)["chosen"]["questions"]
    twinned = [(q["number"], q["twin"]) for q in questions if "twin" in q]
    alone = [
        q["number"]
        for q in questions
        if q["method"] == "proved" and q["answer"] == {"kind": "none"} and "twin" not in q
    ]
    empty = [q["number"] for q in questions if q["method"] == "pooled" and q["pool_size"] == 0]
    assert twinned == [(30, 29)] and alone == [54, 62] and empty == [17]
    assert (
        "Question 30 has its twin in 29, but questions 54 and 62 answer none without one, "
        "and so do question 17, whose pool is empty,"
    ) in readme
    assert (
        "Only question 30 of the 108 has a twin; 54 and 62 answer none without one, "
        "and so do 17, whose pool is empty,"
    ) in blueprint
    assert "**Question 30 is the None twin of question 29.**" in readme
    assert "**Question 30 is the None twin of question 29,**" in blueprint


def test_the_six_choices_are_in_both_papers(root):
    readme = (root / "README.md").read_text()
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    for paper in (readme, blueprint):
        for choice in (
            "**Any ruling counts.** A ruling on any card counts when it states the rule that "
            "settles the question",
            "**Yes or no is an answer,**",
            "**A creature type is one on the type line.**",
            "**Ward does not count as countering a spell",
            "the Reserved List flag, loyalty and flavour text",
        ):
            assert choice in paper, choice
    assert "- [ ] Load three more fields Scryfall already gives, in a later task" in blueprint


def test_the_one_key_that_names_two_cards_text_is_the_records(root):
    readme = (root / "README.md").read_text()
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    found = records(root)
    lookups = [
        q["answer"]
        for q in found["golden"]["questions"]
        if q.get("answer", {}).get("kind") == "card_text"
    ]
    assert lookups and all(set(answer) == {"kind", "card"} for answer in lookups)
    (two,) = [
        q for q in found["chosen"]["questions"] if q.get("answer", {}).get("kind") == "card_text"
    ]
    names = [card["name"] for card in two["answer"]["cards"]]
    assert two["number"] == 48 and sorted(names) == ["Chain Lightning", "Lightning Bolt"]
    assert "**Question 48's key names two cards.** It asks how Lightning Bolt and Chain " in readme
    assert "Question 48 asks how Lightning Bolt and Chain Lightning differ" in blueprint


def test_the_questions_waiting_on_three_fields_are_the_ones_the_scoring_names(root):
    from topdeck import chosen

    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    scoring = chosen.load(root / chosen.SCORING)
    waiting = {
        entry.number: entry.how
        for entry in scoring.entries
        if entry.method == "cite or decline" and entry.how.endswith(" is not loaded.")
    }
    flavour = sorted(n for n, how in waiting.items() if how.startswith("Flavour text"))
    assert sorted(waiting) == [21, 51, 52, 89, 95] and flavour == [21, 89, 95]
    (item,) = [line for line in blueprint.splitlines() if "Load three more fields" in line]
    said = item.split("With them,")[1].split(";")[0]
    assert {int(n) for n in re.findall(r"\b\d+\b", said)} - {108} == set(waiting)
    assert "and 21, 89 and 95, which need flavour text," in said


def test_the_paraphrases_in_the_papers_are_the_record(root):
    readme = (root / "README.md").read_text()
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    record = records(root)["paraphrases"]
    tuning, held = len(record["tuning"]), len(record["held_back"])
    for claim in (
        f"- **{tuning} are of tuning questions and {held} of held-back ones,**",
        f"keeps the tuning {tuning} whole, and of the held-back {held} only their question ids",
        f"The {held} in full go to `sealed/`",
    ):
        assert claim in readme, f"README is missing: {claim}"
    for claim in (
        f"{tuning} ask tuning questions again in other words and {held} ask held-back ones",
        f"I read the {held} held-back paraphrases, not their answers, before any prompt was "
        "written.",
    ):
        assert claim in blueprint, f"the blueprint is missing: {claim}"


def test_the_out_of_scope_set_and_the_bank_in_the_papers_are_the_record(root):
    readme = (root / "README.md").read_text()
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    record = records(root)["out_of_scope"]
    kinds = {kind: sum(q["kind"] == kind for q in record["questions"]) for kind in record["kinds"]}
    assert kinds == record["kinds"]
    bank = len(record["bank"])
    for claim in (
        f"**{len(record['questions'])} questions are out of scope: {kinds['price']} ask a price "
        f"and {kinds['deck advice']} ask for deck advice.**",
        f"I drafted {bank} such questions",
        f"each of the {bank} is answered",
        f"So the {bank} sit in [a bank of rules questions]",
        f"{len(record['questions'])} out-of-scope questions",
    ):
        assert claim in readme, f"README is missing: {claim}"
    for claim in (
        f"- **{len(record['questions'])} out of scope:** {kinds['price']} on prices and "
        f"{kinds['deck advice']} asking for deck advice.",
        f"and drafted {bank}",
        f"each of the {bank} is answered",
        f"The {bank} are kept in",
    ):
        assert claim in blueprint, f"the blueprint is missing: {claim}"


def test_what_the_papers_say_of_the_none_values_is_what_the_engine_does(root):
    from topdeck import golden

    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    assert "The twin's own values for that blank are tried first." in blueprint
    wider = {name: golden.DOMAINS[name] for name in ("any_mana_value", "any_power")}
    assert "generate_series(0, 16)" in wider["any_mana_value"]
    assert "generate_series(0, 20)" in wider["any_power"]
    assert "any mana value up to 16 or any power up to 20" in blueprint


def test_the_readme_golden_examples_are_tuning_questions_with_those_answers(root):
    readme = (root / "README.md").read_text()
    section = readme.split("## 🎯 The golden questions", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(
        r"^\| ([A-Z][A-Za-z -]*[a-z]) \| (.+?) \| (.+?) \|$", section, flags=re.MULTILINE
    )
    by_text = {q["text"]: q for q in golden_record(root)["questions"] if "text" in q}
    shown = {kind: (text, answer) for kind, text, answer in rows if kind != "Type"}
    assert set(shown) == {"Lookup", "Filter", "Count", "Best of", "Multi-step", "None"}
    for text, _ in shown.values():
        assert by_text[text]["split"] == "tuning", text

    def answer(kind):
        return by_text[shown[kind][0]]["answer"]

    assert answer("Lookup")["card"]["name"] in shown["Lookup"][0]
    assert shown["Filter"][1] == f"{len(answer('Filter')['cards'])} cards"
    assert shown["Count"][1] == str(answer("Count")["count"])
    assert shown["Best of"][1] == " and ".join(c["name"] for c in answer("Best of")["cards"])
    assert shown["Multi-step"][1] == " and ".join(answer("Multi-step")["artists"])
    none = by_text[shown["None"][0]]
    assert none["answer"] == {"kind": "none"}
    assert by_text[shown["Filter"][0]]["id"] == none["twin"]


def test_the_papers_give_the_recorded_cross_check(root):
    from topdeck import crosscheck

    record = golden_record(root)
    checked = record["cross_checked"]
    assert checked == {"questions": len(record["questions"]), "templates": len(record["templates"])}
    readme = (root / "README.md").read_text()
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    claim = f"works out all {checked['questions']} true answers again straight from the card files"
    for paper in (readme, blueprint):
        assert claim in paper
        assert f"All {checked['questions']} match" in paper
        assert "64 of the card answers" not in paper
    assert f"each of its {len(crosscheck.PREDICATES)} checks" in readme
    each = f"Each of the {len(crosscheck.PREDICATES)} templates that is not a None template"
    assert each in readme and each in blueprint
    assert len(crosscheck.PREDICATES) == sum(t["type"] != "none" for t in record["templates"])
    assert "uv run topdeck golden --cross-check" in readme


def test_the_readme_gives_the_searchs_commands_in_the_order_they_are_run(root):
    commands = (
        "uv sync --locked --all-extras\n"
        "uv run topdeck search model\n"
        "uv run topdeck search model --yes\n"
        "uv run topdeck search build --sample\n"
        "uv run topdeck search build\n"
        "uv run topdeck search check\n"
    )
    assert f"```bash\n{commands}```" in (root / "README.md").read_text(encoding="utf-8")


def test_the_papers_say_the_split_is_exactly_half_of_each_type(root):
    from topdeck import golden

    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    half = golden.TEMPLATES_PER_TYPE // 2
    assert f"with exactly {half} templates of each type on each side" in blueprint
    sides = {}
    for template in golden_record(root)["templates"]:
        key = (template["type"], template["split"])
        sides[key] = sides.get(key, 0) + 1
    assert set(sides.values()) == {half}


def test_the_guards_the_blueprint_counts_are_the_ones_the_build_has(root):
    from topdeck import golden

    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    lead = "**The proving queries are guarded four ways.**"
    assert lead in blueprint
    paragraph = blueprint.split(lead, 1)[1].split("\n", 1)[0]
    guards = ("First, a written check", "Second, while filling, the database's own plan")
    guards += ("Third, every query runs in a read-only transaction", "Fourth, before filling")
    assert all(guard in paragraph for guard in guards)
    assert "Fifth" not in paragraph
    code = (root / "src/topdeck/golden.py").read_text()
    assert golden.problems and golden.plan_problems and golden.not_given
    assert "SET LOCAL transaction_read_only = on" in code
    assert "every way round the written check I know of" not in (root / "README.md").read_text()


def test_the_cell_size_the_blueprint_gives_is_the_records(root):
    from topdeck.answers import wilson

    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    record = golden_record(root)
    held = [q for q in record["questions"] if q["split"] == "held_back"]
    per_type = {q["type"] for q in held}
    questions = len(held) // len(per_type)
    templates = sum(t["split"] == "held_back" for t in record["templates"]) // len(per_type)
    assert all(sum(q["type"] == kind for q in held) == questions for kind in per_type)
    low, high = wilson(questions // 2, questions)
    for claim in (
        f"Each type has {questions} held-back template questions, from {templates} templates.",
        f"A score of half right on {questions} questions is only good to within about "
        f"{round((high - low) / 2 * 100)} points either way",
        f"{questions} held-back template questions per type, from {templates} templates,",
    ):
        assert claim in blueprint, claim
    assert "about 24" not in blueprint


def test_the_template_the_readme_says_is_drawn_one_at_a_time_is_the_records(root):
    from topdeck import golden

    readme = (root / "README.md").read_text()
    drawn = golden_record(root)["drawn_one_at_a_time"]
    assert len(drawn) == 1
    (template,) = [t for t in golden.load(root / golden.TEMPLATES).templates if t.id in drawn]
    assert sorted(template.slots.values()) == ["card", "creature_subtype"]
    assert "One template, which pairs a card with a creature type, has far too many" in readme


def pool_records(root) -> tuple[dict, dict]:
    """The record of my 108 and the record of what the rules decide in question 96's pool."""
    return records(root)["chosen"], json.loads((root / "results/pool_rules.json").read_text())


def test_what_the_rules_decide_in_the_papers_is_the_record(root):
    from topdeck import comprules
    from topdeck.snapshot import COMPREHENSIVE_RULES

    readme = (root / "README.md").read_text()
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    chosen_record, decided = pool_records(root)
    pin, tiers, titles = decided["rules"], decided["tiers"], decided["titles"]
    assert pin == {
        "name": COMPREHENSIVE_RULES.name,
        "file": COMPREHENSIVE_RULES.filename,
        "effective": COMPREHENSIVE_RULES.snapshot,
        "bytes": COMPREHENSIVE_RULES.packed_bytes,
        "sha256": COMPREHENSIVE_RULES.sha256,
    }
    size = decided["pool"]["size"]
    (pool,) = [q for q in chosen_record["questions"] if q["number"] == comprules.QUESTION]
    assert size == pool["pool_size"] == sum(tiers.values()) == decided["cross_checked"]
    right, mine, wrong = (tiers[tier] for tier in comprules.TIERS)
    listed = [
        f"{e['name']} ({e['rule']})" for e in decided["names"] if e["tier"] == comprules.RIGHT
    ]
    named = f"{', '.join(listed[:-1])} and {listed[-1]}"
    kinds = (
        f"{titles['keyword actions']} keyword actions, {titles['keyword abilities']} keyword "
        f"abilities and {titles['ability words']} ability words"
    )
    settled = size - mine
    checks = NUMBER_WORDS[len(comprules.REASONS)]
    cards = json.loads((root / "results/cards.json").read_text())["snapshot"]
    twice = (
        f"`--cross-check` decides every name again by the same rules written a second time, "
        f"apart from the first, and all {size} names fall in the same tier for the same "
        "reasons. That catches a slip in the code of either, not a rule I wrote wrong"
    )
    for claim in (
        "Comprehensive Rules, pinned as a fifth source, settle most of the largest pool: of its "
        f"{size} names, {right} are right by the rules and {wrong} wrong, so {mine} are left "
        "to mark",
        "**The Comprehensive Rules are a fifth source,**",
        f"I pin the rules effective {pin['effective']}, {pin['bytes']:,} bytes, by their SHA-256",
        f"**The rules settle {settled} of question 96's {size} names.**",
        f"The rules list {kinds}, and each name falls in one of three tiers",
        f"| Right by the rules | {right} | The rules list it: {named} |",
        f"| Mine to mark | {mine} | The rules don't list it, but one of {checks} checks finds "
        "it near them",
        f"| Wrong by the rules | {wrong} | None of the {checks} checks finds it. The rules may "
        "still use its words elsewhere",
        f"a listed name of {comprules.GLUED_LETTERS} letters or more",
        twice,
        f"Question 96's key adds the {right} right by the rules",
        f"what it would download ({COMPREHENSIVE_RULES.packed_bytes / 1e6:.1f} MB, kept as it "
        "comes)",
        f"The rules are those of {pin['effective']}, and the card files those of {cards}.",
    ):
        assert claim in readme, f"README is missing: {claim}"
    for claim in (
        "**The Comprehensive Rules join as a fifth source**",
        f"| Comprehensive Rules | The rules of the game, effective {pin['effective']} | Deciding "
        f"which of question 96's names the rules list | {kinds}; {pin['bytes']:,} bytes, kept as "
        "it comes |",
        f"Its pool is the {size} keyword names that sit on one card each",
        f"- **Right by the rules: {right}.** The rules list {named}.",
        f"- **Mine to mark: {mine}.** The rules don't list the name, but one of {checks} checks "
        "finds it near them",
        f"a listed name of {comprules.GLUED_LETTERS} letters or more",
        f"- **Wrong by the rules: {wrong}.** None of the {checks} checks finds the name.",
        twice,
        f"with question 96's {right} right by the rules added",
        f"and Claude marked the {mine} names they can't place",
        f"The rules are those of {pin['effective']}, and the card files those of {cards}.",
        f"MagicCompRules%20{pin['file'].split()[-1]}",
    ):
        assert claim in blueprint, f"the blueprint is missing: {claim}"


def test_recorded_marks_were_made_under_the_records_as_they_are_now(root):
    """No skip: with no marks recorded, the README must say none are; with marks, the
    record must pass the check topdeck pools score --check makes. Each fingerprint must
    match the question text, answer form, rule, query and pool the records hold now, and
    for question 96 the rules file and what it decided; each question's lists must cover
    its sheet exactly; question 96's names by the rules must be those the rules decided;
    and each key must be the one its marks give. The mana values come from the card files
    where they are here. Where they are not, as in CI, they come from those the record
    keeps, so there a mana value edited together with its key passes: only topdeck pools
    score --check, which always reads the card files, holds them to the files."""
    from topdeck import pools
    from topdeck.snapshot import DATA_DIR, FILES

    readme = (root / "README.md").read_text()
    path = root / "results/pool_marks.json"
    if not path.exists():
        assert "I haven't marked a row yet." in readme, "no marks are recorded"
        return
    assert "I haven't marked a row yet." not in readme, "marks are recorded"
    assert "Claude marked all" in readme, "the README says who made the marks"
    marks = json.loads(path.read_text())
    chosen_record, decided = pool_records(root)
    data = root / DATA_DIR
    if all((data / file.filename).is_file() for file in FILES):
        cards = pools.read_cards(data, *FILES)
        mana_values = {card_id: card["mana_value"] for card_id, card in cards.items()}
    else:
        mana_values = pools.recorded_mana_values(marks)
    assert pools.check(marks, chosen_record, decided, mana_values) == []


def test_the_pools_to_mark_in_the_papers_are_the_records(root):
    from topdeck import comprules, pools

    readme = (root / "README.md").read_text()
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    chosen_record, decided = pool_records(root)
    sheets = pools.plan(chosen_record, decided)
    pooled = [q for q in chosen_record["questions"] if q["method"] == "pooled"]
    others = [q for q in pooled if q["number"] != comprules.QUESTION and q["pool_size"]]
    empty = [q["number"] for q in pooled if not q["pool_size"]]
    held = sum(q["pool_size"] for q in others)
    mine = decided["tiers"][comprules.MINE]
    rows = sum(len(sheet.items) for sheet in sheets)
    assert rows == held + mine and len(sheets) == len(others) + 1
    assert [sheet.number for sheet in sheets] == sorted(
        q["number"] for q in pooled if q["pool_size"]
    )
    assert empty == [17]
    for claim in (
        f"With the other pools, {rows:,} items are to be marked in all, on {len(sheets)} sheets.",
        f"| ✅ Done: the pools are marked, {rows:,} items on {len(sheets)} sheets,",
        f"**{rows:,} items to mark, on {len(sheets)} sheets.**",
        f"the other {len(others)} pools, with {held:,} cards or names, and question 96's {mine}.",
        f"Question {empty[0]}'s pool is empty, so it has no sheet, and its key is none, as its "
        "scoring says.",
        f"A row of question 70 gives a kind of token, with up to {NUMBER_WORDS[pools.EXAMPLES]} "
        "cards that name it",
        "Phase 3, search, began with [the pools, made ready to mark]",
    ):
        assert claim in readme, f"README is missing: {claim}"
    for claim in (
        f"{len(sheets)} sheets, with the other {len(others)} pools' {held:,} cards or names and "
        f"question 96's {mine}, so {rows:,} items are to be marked in all",
        f"Done: the pools are marked, {rows:,} items on {len(sheets)} sheets,",
        "**The pools are ready to mark** (2026-12-07, the first part of T5).",
    ):
        assert claim in blueprint, f"the blueprint is missing: {claim}"
    for command in ("rules fetch", "rules fetch --yes", "pools rules", "pools sheet"):
        assert f"uv run topdeck {command}\n" in readme, command


def pooled_keys(root) -> list[dict]:
    """Each pooled question in the record of the marks: its number, rights, wrongs and key."""
    return json.loads((root / "results/pool_marks.json").read_text())["questions"]


def key_cell(question: dict) -> str:
    """A question's key as the README's table of keys words it."""
    key = question["key"]
    if key["kind"] == "none":
        return "None: the pool is empty" if not question["pool_size"] else "None"
    items = key[key["kind"]]
    noun = {"cards": "card", "values": "value"}[key["kind"]]
    cell = f"{len(items)} {noun}{'' if len(items) == 1 else 's'}"
    if "lowest_mana_value" in key:
        cell += f", at mana value {key['lowest_mana_value']}"
    if question.get("by_the_rules"):
        cell += f", with the {len(question['by_the_rules']['right'])} right by the rules"
    return cell


def test_the_keys_in_the_papers_are_the_recorded_marks(root):
    """The README's table of keys, its totals and the blueprint's are the record's: each
    pooled question's rights, wrongs and key, the questions keyed none, and who marked."""
    readme = (root / "README.md").read_text()
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    questions = pooled_keys(root)
    chosen_record, _ = pool_records(root)
    pooled = sorted(q["number"] for q in chosen_record["questions"] if q["method"] == "pooled")
    assert [q["number"] for q in questions] == pooled
    table = readme.split("| Question | Right | Wrong | Key |\n| --- | --- | --- | --- |\n")
    assert len(table) == 2, "the README holds one table of keys"
    rows = table[1].split("\n\n")[0].splitlines()
    assert rows == [
        f"| {q['number']} | {len(q['right'])} | {len(q['wrong'])} | {key_cell(q)} |"
        for q in questions
    ], "the README's table of keys is the record's, row for row"
    assert not any(q["cant_tell"] for q in questions), "the papers say no ? is left"
    by_number = {q["number"]: q for q in questions}

    def names(number: int, part: str) -> set[str]:
        items = (
            by_number[number]["key"][by_number[number]["key"]["kind"]]
            if part == "key"
            else (by_number[number][part])
        )
        return {item["name"] if isinstance(item, dict) else item for item in items}

    named = {
        (6, "right"): ["Mutilate"],
        (6, "wrong"): ["Sphere of Annihilation", "Forced March"],
        (31, "key"): ["Smuggler's Surprise", "Silkguard", "Tyvar's Stand"],
        (46, "wrong"): ["Forbidden Orchard"],
        (83, "wrong"): ["Faceless One"],
        (96, "right"): [
            "Commander ninjutsu",
            "Double agenda",
            "Nonbasic landwalk",
            "Slivercycling",
            "Halflingcycling",
        ],
    }
    for (number, part), cards in named.items():
        for card in cards:
            assert card in readme, f"the README names {card}"
            assert card in names(number, part), f"question {number}'s {part} holds {card}"
    assert "| Query writing and answers | Claude, through its API |" in blueprint, (
        "the papers say Claude writes the answers scored here"
    )
    marking = (root / "docs/POOL-MARKING.md").read_text()
    changed = re.findall(
        r"^\| (\d+) \| (\d+) \| ([^|]+) \| ([yn?]) \| ([yn?]) \| ([yn]) \|", marking, re.MULTILINE
    )
    assert len(changed) == 7, "the marking page lists the 7 rows the final look changed"
    for number, _, card, first, second, recorded in changed:
        part = {"y": "right", "n": "wrong"}[recorded]
        assert card in names(int(number), part), f"{card} is recorded {recorded}"
        assert first != recorded or second != recorded, f"{card} was changed by the final look"
    right = sum(len(q["right"]) for q in questions)
    wrong = sum(len(q["wrong"]) for q in questions)
    rows = right + wrong
    none = [q["number"] for q in questions if q["key"]["kind"] == "none"]
    empty = [q["number"] for q in questions if not q["pool_size"]]
    full = [number for number in none if number not in empty]
    listed = ", ".join(str(number) for number in full[:-1]) + f" and {full[-1]}"
    for claim in (
        f"Claude marked all {rows:,} rows, at my request, and I haven't checked its marks.",
        f"- **{right} rows are right and {wrong} wrong.**",
        f"Four pooled questions answer none: {empty[0]}, whose pool is empty, and {listed}, "
        "where no row is right.",
        f"and so do question {empty[0]}, whose pool is empty, and questions {listed}, whose "
        "pools hold no right row.",
        f"each of the {len(questions)} pooled questions has its key",
    ):
        assert claim in readme, f"README is missing: {claim}"
    for claim in (
        f"Claude marked all {rows:,} rows, at my request, in two blind passes and a final look",
        f"{right} right and {wrong} wrong, and each of the {len(questions)} pooled questions "
        f"keyed, {', '.join(str(n) for n in none[:-1])} and {none[-1]} as none.",
        f"and so do {empty[0]}, whose pool is empty, and {listed}, whose pools hold no right row.",
    ):
        assert claim in blueprint, f"the blueprint is missing: {claim}"
    assert len(none) == 4, "the papers say four pooled questions answer none"


def search_record(root):
    return json.loads((root / "results/search.json").read_text())


def tuning_questions(root):
    golden = json.loads((root / "results/golden.json").read_text())
    return [q for q in golden["questions"] if q["split"] == "tuning"]


def test_the_recorded_search_adds_up_and_was_made_with_these_settings(root):
    """The free numbers' record holds the tuning questions and no other, its totals are its own
    rows counted again, and its settings and written filters are the ones in the repo now."""
    record, questions = search_record(root), tuning_questions(root)
    ids = [q["id"] for q in questions]
    assert len(ids) == record["tuning_questions"] == 144
    rows = record["search"]["questions"]
    assert [row["id"] for row in rows] == ids
    assert record["search"]["by_method"] == freenumbers.summarise_search(rows)
    written = filters.read_written(root / filters.FILTERS)
    reached = record["filters"]["questions"]
    has_filters = [q["id"] for q in questions if written[q["template"]].reason is None]
    assert [row["id"] for row in reached] == has_filters
    counted = freenumbers.summarise_filters(reached, questions, written)
    assert {key: record["filters"][key] for key in counted} == counted
    for row, question in zip(rows, questions, strict=True):
        assert row["key_cards"] == len(freenumbers.key_cards(question["answer"])), row["id"]
        assert ("answer_in_text" in row) == ("card" in question["filling"]), row["id"]
    assert record["model"] == embed.MODEL and record["dimensions"] == embed.DIMENSIONS
    assert record["question_prefix"] == embed.QUESTION_PREFIX
    assert record["methods"] == list(search.METHODS)
    assert (record["pool"], record["rrf_k"], record["top"]) == (
        search.POOL,
        search.RRF_K,
        search.TOP,
    )


def total(cells, key):
    return sum(cell[key] for cell in cells.values())


def test_the_search_numbers_in_the_papers_are_the_recorded_ones(root):
    readme = (root / "README.md").read_text()
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    record = search_record(root)
    passages = record["passages"]
    cards, rulings = passages["cards"], passages["rulings"]
    by_method = record["search"]["by_method"]
    names = {"meaning": "By meaning", "keyword": "By keywords", "hybrid": "Both, as B searches"}
    model = embed.MODEL.split("/")[1]
    assert f"By meaning, [{model}](" in readme
    assert f"| Search by meaning | FastEmbed with {model}, on the processor |" in blueprint
    head = (
        "| Way of searching | The card a question names | The cards an answer lists "
        "| The whole answer |\n| --- | --- | --- | --- |\n"
    )
    assert readme.count(head) == 1
    rows = readme.split(head)[1].split("\n\n")[0].splitlines()
    assert rows == [
        f"| {names[method]} | {total(cells, 'named_found')} of {total(cells, 'named')} "
        f"| {total(cells, 'key_found')} of {total(cells, 'key_cards')} "
        f"| {total(cells, 'whole_answer')} of {total(cells, 'looked_for')} |"
        for method, cells in by_method.items()
    ]
    both, by_filters = by_method["hybrid"], record["filters"]["by_type"]
    held, looked_for = total(both, "whole_answer"), total(both, "looked_for")
    reached, asked = total(by_filters, "reached"), record["tuning_questions"]
    written = len(record["filters"]["templates"]["written"])
    templates = written + len(record["filters"]["templates"]["not_written"])
    for paper in (readme, blueprint):
        # Every mention, not only one: the same number stands in more than one place.
        for claim, numbers in (
            (r"([\d,]+) passages[ .,]", (cards + rulings,)),
            (r"[Oo]ne for each of the ([\d,]+) cards", (cards,)),
            (r"[Oo]ne for each of the ([\d,]+) official rulings", (rulings,)),
            (r"the whole answer to (\d+) of the (\d+)", (held, looked_for)),
            (r"reach (\d+) of all (\d+)", (reached, asked)),
            (r"for (\d+) of the (\d+) tuning templates", (written, templates)),
            (r"[Tt]he first (\d+) of each list", (record["pool"],)),
            (r"(?<!of the )\b(\d+) tuning questions", (asked,)),
        ):
            said = set(re.findall(claim, paper))
            said -= {f"{cli.SAMPLE_SIZE:,}"}  # the sample's own size, held below
            wanted = tuple(f"{number:,}" for number in numbers)
            assert said == {wanted if len(wanted) > 1 else wanted[0]}, claim
        top = re.findall(
            r"(?:[Ss]earch's |the best |hands on its |[Tt]he (?=\w+ cards of the search)"
            r"|\*\*(?=\w+ cards are too few))(\w+) cards\b",
            paper,
        )
        top += re.findall(r"must be among the (\w+)\.", paper)
        top += re.findall(r"\bThe (\w+) is (?:from \[the blueprint\]|this plan's)", paper)
        assert {word.lower() for word in top} == {NUMBER_WORDS[record["top"]]}
        assert set(re.findall(r"\bbge-\w+-en-v[\d.]*\d", paper)) == {model}
    # Costs measured by hand: the two papers must at least quote the same ones. Two of them stand
    # for the `search` extra and for the `model` extra.
    for cost, quoted in (
        (r"(\d+) MB in the database", 1),
        (r"(\d+) MB installed", 2),
        (r"(\d+) MB (?:more )?to download", 2),
        (r"(\d+ to \d+ minutes in \w+ runs) on a", 1),
        (r"(\d+) processor cores", 1),
    ):
        assert len(set(re.findall(cost, readme))) == quoted, cost
        assert set(re.findall(cost, readme)) == set(re.findall(cost, blueprint)), cost
    assert f"constant of {record['rrf_k']}" in blueprint
    assert f"into {record['dimensions']} numbers" in readme
    assert f"a reason for each of the other {templates - written}" in readme
    assert f"embeds {cli.SAMPLE_SIZE:,} passages" in readme
    assert f"The model, the {record['pool']} and the way the lists are joined" in readme
    assert f"questions through the search {NUMBER_WORDS[len(record['methods'])]} ways" in readme
    assert f"all {asked} questions are tuning questions" in readme
    assert f"the model is another {embed.DOWNLOAD_MB} MB" in readme
    assert f"a model of {embed.DOWNLOAD_MB} MB" in blueprint
    # The chart's own words, for a reader who can't see it.
    said = re.search(r'alt="(Search\'s five cards[^"]*)"', readme)[1]
    assert said == (
        f"Search's five cards hold the answer to {held} questions, every one a Lookup; filters "
        f"set by hand reach {reached}, none of them a Lookup. Neither reaches a Multi-step "
        "question."
    )
    assert f"the other {asked - looked_for} questions" in readme
    assert (
        f"At most {total(both, 'key_ceiling')} of the {total(both, 'key_cards')} cards the answers "
        f"list could fit, and {total(both, 'key_found')} were found" in readme
    )
    # "All 11 are Lookups", and "neither reaches a Multi-step question".
    assert f"All {held} are Lookups" in readme and both["lookup"]["whole_answer"] == held
    # "as many whole answers as both together, and finds one more card in each of the other two".
    meaning = by_method["meaning"]
    assert (
        "Meaning alone holds as many whole answers as both together, and finds one more card in "
        "each of the other two columns." in readme
    )
    more = {"named_found": 1, "key_found": 1, "whole_answer": 0}
    assert {part: total(meaning, part) - total(both, part) for part in more} == more
    # "Brings one named card that meaning misses, and loses two that it finds".
    assert "The keywords add no whole answer here." in readme
    assert "brings one named card that meaning misses, and loses two that it finds" in readme
    named = [row for row in record["search"]["questions"] if "named_at" in row["hybrid"]]
    assert len(named) == total(both, "named")
    found = [
        tuple(row[method]["named_at"] is not None for method in ("meaning", "hybrid"))
        for row in named
    ]
    assert (found.count((False, True)), found.count((True, False))) == (1, 2)
    held_text = total(both, "answer_in_text")
    assert f"of the {total(both, 'named')} questions that name a card, {held_text} " in readme
    best = by_filters["best_of"]
    assert f"among the {best['fewest_matches']} to {best['most_matches']} cards" in readme
    # "The three Best of templates that rank by a count of printings or rulings".
    counted = [
        reason
        for template, reason in record["filters"]["templates"]["not_written"].items()
        if template.startswith("best_of-")
    ]
    assert f"The {NUMBER_WORDS[len(counted)]} Best of templates that rank by a count" in readme
    assert all(
        re.match(r"It ranks by a count of (printings|official rulings),", reason)
        for reason in counted
    )
    # "Every question whose template has filters is reached", and no Lookup or Multi-step one.
    assert reached == total(by_filters, "written")
    assert all(by_filters[kind]["written"] == 0 for kind in ("lookup", "multi_step"))
    assert "stay in `results/`, and the charts are drawn from those alone" in readme
    # "Nor does either reach the 12 Lookups that ask for a ban, a first-printed date or an artist".
    golden = json.loads((root / "results/golden.json").read_text(encoding="utf-8"))["questions"]
    asked_of = {q["id"]: q["text"] for q in golden if q["split"] == "tuning"}
    unreached = [
        asked_of[row["id"]]
        for row in record["search"]["questions"]
        if row["type"] == "lookup" and not row["answer_in_text"]
    ]
    assert (
        f"Nor does either reach the {len(unreached)} Lookups that ask for a ban, a first-printed "
        "date or an artist" in readme
    )
    for asks in ("banned?", "first printed?", "Who illustrated the first printing"):
        assert sum(asks in text for text in unreached) == len(unreached) // 3
    # "Plain filters already reach 56 of the 96", and what "the other 40" ask about.
    plain = {kind: by_filters[kind] for kind in ("filter", "count", "best_of", "none")}
    assert total(plain, "reached") == reached
    of_these = total(plain, "questions")
    assert (
        f"On Filter, Count, Best of and None, plain filters already reach {reached} of the "
        f"{of_these}, and the graph has to do at least as well there. The other "
        f"{of_these - reached} ask about a printing, a set, an artist or a ruling, and the "
        "filters take only facts about the card itself, such as its colours, its types and where "
        "it is banned."
    ) in readme
    why = [
        reason
        for template, reason in record["filters"]["templates"]["not_written"].items()
        if template.rsplit("-", 1)[0] in plain
    ]
    assert len(why) == (of_these - reached) // 4  # each template asks four questions
    assert all(re.search(r"printing|\bset\b|artist|ruling", reason) for reason in why)
    assert record["model_file_sha256"] in blueprint


def test_the_papers_say_where_the_database_listens(root):
    port = conninfo_to_dict(graph.DEFAULT_DATABASE_URL)["port"]
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert f"it listens on this machine only, on port {port}, and" in readme
    assert f'- "127.0.0.1:{port}:5432"' in (root / "docker-compose.yml").read_text(encoding="utf-8")


def test_the_blueprint_lists_every_field_the_filters_take(root):
    said = {
        "colours": "colours",
        "colour_identity": "colour identity",
        "types": "types",
        "supertypes": "supertypes",
        "subtypes": "subtypes",
        "keywords": "keywords",
        "mana_value": "mana value",
        "power": "power",
        "toughness": "toughness",
        "formats": "its status in a format",
        "one_face": "whether it has one face",
    }
    assert set(said) == {field.name for field in fields(filters.Filters)}
    blueprint = (root / "docs/BLUEPRINT.md").read_text(encoding="utf-8")
    listed = re.search(r"takes these given fields on the card itself: (.*?)\. ", blueprint)
    assert sorted(re.split(r", and |, | and ", listed[1])) == sorted(said.values())


def test_the_papers_say_what_the_final_run_and_the_page_do(root):
    readme = (root / "README.md").read_text(encoding="utf-8")
    blueprint = (root / "docs/BLUEPRINT.md").read_text(encoding="utf-8")
    chosen = records(root)["chosen"]["questions"]
    mine = [entry for entry in chosen if entry["method"] != final.LABELLED]
    by_hand = [entry for entry in chosen if entry["method"] == "cite or decline"]
    paraphrased = records(root)["paraphrases"]
    held = [entry for entry in records(root)["golden"]["questions"] if entry["split"] != "tuning"]
    for claim in (
        f"The final run asks the {len(held)} held-back questions, the "
        f"{len(paraphrased['held_back'])} paraphrases of them, and the {len(mine)} of [my "
        f"{len(chosen)}](#-how-my-108-are-scored) that don't wait on my labels.",
        f"The first {contest.AGAIN} were asked three times",
        f"On the {len(by_hand)} cite or decline questions, declining scores at once.",
        f"4. **The {len(chosen) - len(mine)} that need my labels were not asked.**",
        f"at `http://{web.HOST}:{web.PORT}/`",
        f"${web.CAP:.0f} over everything ever asked on it, apart from the contest's "
        f"${runs.CAP:.0f}.",
        f"are kept in `{web.FOLDER}/`, which Git ignores",
    ):
        assert claim in readme, f"README is missing: {claim}"
    assert f"Four comparisons get a verdict, named before any run:** {VERDICTS}." in readme
    assert len(report.SAID) == 4
    assert f"the {len(mine)} of my {len(chosen)} that don't wait on my labels" in blueprint
    assert contest.AGAIN_REPEATS == (2, 3)
    ignored = (root / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert f"{web.FOLDER.parts[0]}/" in ignored


def test_the_split_the_blueprint_names_is_the_one_the_code_makes(root):
    """How many templates of each side ask about something the filters leave out, and how much of
    the tuning side's lead came from them."""
    left_out = filters.left_out(golden.load(root / golden.TEMPLATES))
    questions = records(root)["golden"]["questions"]
    sides = {}
    for side in ("tuning", "held_back"):
        templates = {one["template"] for one in questions if one["split"] == side}
        sides[side] = (len(templates & left_out), len(templates))
    blueprint = (root / "docs/BLUEPRINT.md").read_text()
    tuning, held_back = ("{} of the {}".format(*sides[side]) for side in ("tuning", "held_back"))
    assert f"On the tuning side {tuning} templates are of the first kind" in blueprint
    assert f"On the held-back side {held_back} are, counted by the same code" in blueprint
    # Every Multi-step question walks from a card to another kind of thing.
    assert {one["template"] for one in questions if one["type"] == "multi_step"} <= left_out

    rows = json.loads((root / cli.CONTEST_RESULTS).read_text())["answers"]
    template = {one["id"]: one["template"] for one in questions}
    lead = {True: 0, False: 0}
    for letter, sign in (("C", -1), ("D", 1)):
        for row in rows[letter]:
            if row["id"] in template:  # neither a paraphrase nor out of scope
                lead[template[row["id"]] in left_out] += sign * row["right"]
    assert lead[True] > 0.9 * sum(lead.values()), "nearly all of the lead"


def test_the_meanings_only_held_back_templates_use_are_as_many_as_the_blueprint_says(root):
    library = golden.load(root / golden.TEMPLATES)
    by_id, sides = library.by_id(), golden.split(library)
    used = {}
    for template in library.templates:
        for one in (template, by_id.get(template.twin)):
            for name in one.shared if one else ():
                used.setdefault(name, set()).add(sides[template.id])
    alone = sum(found == {golden.HELD_BACK} for found in used.values())
    said = f"{NUMBER_WORDS[alone]} of them are used by held-back templates alone"
    assert said in (root / "docs/BLUEPRINT.md").read_text()


VERDICTS = (
    "search with filters against search, the graph against search with filters, those two on the "
    "Multi-step questions alone, and the graph on questions in other words against the same "
    "questions as first written"
)


def test_the_final_table_is_what_the_kept_replies_give(root, monkeypatch, capsys):
    """Every number of the final table, the README's part about it and the list of wrong answers
    is worked out again from the replies beside them. Before the final run there is none of it."""
    readme = (root / "README.md").read_text(encoding="utf-8")
    if not (root / final.RESULTS).exists():
        assert report.put_in(readme, report.SEALED) == readme
        begun = [root / final.OPENED, root / failures.FAILURES_PAGE]
        begun += (root / runs.FOLDER).glob("final-*.jsonl")
        begun += (root / "docs/images").glob(f"{report.CHART}-*.png")
        begun = [path.name for path in begun if path.exists()]
        assert not begun, "begun and not scored: uv run topdeck contest score --final --write"
        pytest.skip("the sealed questions are still sealed")
    monkeypatch.chdir(root)
    assert cli.score_final(final.RESULTS, False) == 0, capsys.readouterr().out[-300:]


def test_the_check_on_record_is_what_the_kept_replies_give(root, monkeypatch, capsys):
    """Whether D is mended is worked out again from its replies in both versions, and the papers
    say what the record says."""
    monkeypatch.chdir(root)
    assert cli.score_mend(mend.RESULTS, False) == 0, capsys.readouterr().out[-300:]
    record = json.loads((root / mend.RESULTS).read_text(encoding="utf-8"))
    was, once = record["before"], record["tries"][0]
    assert once["revision"] == 1 and once["mended"]
    mine, others = once["after"]["rulings"], once["after"]["tuning"]
    assert mine["wrote_a_query"] == mine["questions"] == 13
    assert others["right"] == others["questions"] == 20
    assert mine["cite_what_was_not_given"] + others["cite_what_was_not_given"] == 0
    unseen = sum(part["cite_what_was_not_given"] for part in was.values())
    asked, _ = cli._mend_side()
    keyed = sum(q.key is not None for q in asked if q.group != "ruling")
    final_run = contest.open_files(("D",), contenders.read_prompts(), run="final")["D"]
    rows = scales.score(asked, final_run.lines)
    answered = [row["answer_right"] for row in rows if "answer_right" in row]
    blueprint = (root / "docs/BLUEPRINT.md").read_text(encoding="utf-8")
    _, _, outcome = blueprint.partition("\n**The outcome: D is mended, on the first try**")
    outcome = outcome.partition("\n**")[0]
    for said in (
        f"for about ${mine['cost'] + others['cost']:.2f})",
        "It cited nothing it was not given in any of the 33, and it cited a source in "
        f"{mine['cite_a_source']} of the 13 and in {others['cite_a_source']} of the 20.",
        f"It wrote a query for all 13, and had rows from it for {mine['had_rows']}, which is the "
        "least the bar allows.",
        f"It got all 20 right again. For {others['brought_the_true_rows']} of the {keyed} that "
        "have an answer, its query brought back the true rows, where version 1 had "
        f"{was['tuning']['brought_the_true_rows']}.",
        f"It also got {mine['right']} of the 13 right, where version 1 had "
        f"{was['rulings']['right']}.",
        f"D had the answer itself right in {sum(answered)} of the {len(answered)} that ask for",
    ):
        assert said in outcome, said
    assert mine["had_rows"] == mend.LEAST_WITH_ROWS
    again = record["tries"][1]
    assert len(record["tries"]) == 2 and again["revision"] == 2 and again["mended"]
    assert sum(part["cite_what_was_not_given"] for part in again["after"].values()) == 0
    assert again["after"]["rulings"]["had_rows"] == 13
    wordings = contenders.read_prompts(contenders.VERSIONS[2]).revisions
    readme = (root / "README.md").read_text(encoding="utf-8")
    for said in (
        "It is on record, in [`results/v2-mend.json`](results/v2-mend.json), for both wordings of "
        f"D's instructions, those of {wordings[0]['date']} and of {wordings[1]['date']}, and under "
        "each of them both faults are gone on these 33.",
        f"D cited a source it was never given in none of the 33, where version 1 had {unseen}.",
        f"its own for {mine['had_rows']} of my 13 ruling questions under the first wording and for "
        f"all 13 under the second, where version 1 had {was['rulings']['had_rows']}.",
    ):
        assert said in readme, said


def test_what_the_rules_of_version_2_say_of_version_1_is_on_record(root, monkeypatch):
    """The faults the first card mends, its bars, and why D against E overall is not the test."""
    monkeypatch.chdir(root)
    prompts = contenders.read_prompts()
    tuning, _ = cli._tuning_side()
    final_side, problem = cli._final_side(final.OPENED, runs.FOLDER)
    assert problem is None
    asked = {
        run: contest.open_files(contenders.LETTERS, prompts, run=run) for run in ("tuning", "final")
    }

    def cites(questions, run):
        rows = scales.score(questions, asked[run]["D"].lines)
        unseen = sum(row.get("cited_unseen", 0) > 0 for row in rows)
        return unseen, sum("cited" in row for row in rows)

    held_back = [question for question in final_side if question.split != final.CHOSEN]
    originals = [question for question in held_back if not question.rewords]
    assert (len(held_back), len(originals)) == (184, 144)
    right = {
        letter: {row["id"] for row in scales.score(originals, file.lines) if row["right"]}
        for letter, file in asked["final"].items()
    }
    best = len(right["B"] | right["C"] | right["D"])
    lines = [line for files in asked.values() for line in files["D"].lines]
    before = mend.measured(cli._mend_side()[0], lines)
    mine, others = before["rulings"], before["tuning"]
    assert (mine["questions"], others["questions"], others["right"]) == (13, 20, 20)
    unseen = mine["cite_what_was_not_given"] + others["cite_what_was_not_given"]
    sample = tuning[: contest.SAMPLE]
    kept = [line for line in lines if line["question"] in {question.id for question in sample}]
    cited = [
        sum(
            "cited" in row
            for row in scales.score(
                sample, [line | {"repeat": 1} for line in kept if line["repeat"] == repeat]
            )
        )
        for repeat in (1, 2, 3)
    ]
    assert cited[0] == others["cite_a_source"]
    blueprint = (root / "docs/BLUEPRINT.md").read_text(encoding="utf-8")
    _, _, rules = blueprint.partition("\n### Version 2, and its rules\n")
    rules = rules.partition("\n### ")[0]
    for said in (
        "never given in {} of the {} answers that cite one on the tuning".format(
            *cites(tuning, "tuning")
        ),
        "and in {} of {} on the held-back side".format(*cites(held_back, "final")),
        f"For {13 - mine['wrote_a_query']} of my 13 ruling questions it wrote no query, and it got "
        f"{mine['right']} of the 13 right.",
        f"it cited what it wasn't given in {unseen} of these 33, wrote a query for "
        f"{mine['wrote_a_query']} of the 13, had rows from it for {mine['had_rows']}, and had all "
        "20 right.",
        f"cites a source in at least {mine['cite_a_source']} of the 13, as in version 1, and in at "
        f"least {others['cite_a_source'] - mend.MOST_SILENT} of the 20, where version 1's three "
        "repeats did so in {}, {} and {};".format(*cited),
        f"rows from a query of its own before it answers, for at least {mend.LEAST_WITH_ROWS} of "
        "the 13;",
        f"at most {mend.MOST_LOST} fewer of the 20 right than in version 1.",
        f"would have had {best} of its 144 held-back questions right, and D alone had "
        f"{len(right['D'])}.",
    ):
        assert said in rules, said
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "](docs/BLUEPRINT.md#version-2-and-its-rules)" in readme
    cost = mine["cost"] + others["cost"]
    assert f"all of them open already, and cost about ${cost:.2f} in version 1." in readme


def test_the_scores_on_record_are_what_the_kept_replies_give(root, monkeypatch):
    """Every score in the record is worked out again from the replies beside it."""
    record = root / cli.CONTEST_RESULTS
    if not record.exists():
        kept = list((root / runs.FOLDER).glob("*.jsonl"))
        assert not kept, "replies are kept and no scores: uv run topdeck contest score --write"
        pytest.skip("no scores are recorded yet")
    recorded = json.loads(record.read_text())
    monkeypatch.chdir(root)
    questions, problem = cli._tuning_side()
    assert problem is None
    files = contest.open_files(tuple(recorded["contenders"]), contenders.read_prompts())
    for letter, file in files.items():
        missing = [question.id for question in questions if (question.id, 1) not in file.answers]
        assert not missing, f"{letter} has no kept answer to {missing}"
    found = json.loads(json.dumps(scales.result(questions, files)))
    for part in found:
        assert recorded[part] == found[part], f"the recorded {part} are not what the replies give"
    for paper in ("README.md", "docs/BLUEPRINT.md"):
        said = f"have answered all {recorded['questions']} questions on the tuning side"
        assert said in (root / paper).read_text(), paper
    final = json.loads((root / "results" / "final.json").read_text(encoding="utf-8"))
    ours, theirs = (made["contenders"]["D"]["queries"] for made in (recorded, final))
    said = (
        f"the true rows for {ours['right']} of the {ours['questions_with_an_answer']} that have an "
        f"answer on the tuning side, and for {theirs['right']} of the "
        f"{theirs['questions_with_an_answer']} on the held-back side."
    )
    assert said in (root / "README.md").read_text(encoding="utf-8")


def test_the_new_questions_in_the_papers_are_the_records(root):
    record = json.loads((root / "results/fresh.json").read_text())
    made = record["made"]
    ours, dropped = made["rulings"], dict(made["rulings"]["dropped"])
    spare = dropped.pop("not needed", 0)
    assert dropped == {} and ours["same_ruling"] == ours["written"]
    out, opened = ours["doubted"]["skipped"], made["opened"]
    tested = made["definitions"]
    misses = tested["cards_marked"] - tested["that_count"]
    held = Counter(question["kind"] for question in record["held_back"])
    asked = held + Counter(question["kind"] for question in record["tuning"])
    assert tested["marked_alike"] == tested["cards_marked"] * (asked["meaning"] + asked["mixed"])
    named, code = asked["meaning"] + asked["mixed"], sum(asked[kind] for kind in golden.TYPES)
    side = f"Of the {len(record['held_back'])} held back it holds only their ids and their kinds"
    blueprint = plain_words(root / "docs/BLUEPRINT.md")
    for said in (
        f"The {ours['drawn_from']:,} different rulings that no older question rests on",
        f"It looked at {ours['looked_at']}, wrote a question for {ours['written'] + out} and "
        f"skipped {sum(ours['skipped'].values()) - out}, each for a reason",
        f"{sum(ours['doubted'].values())} of those questions came into doubt later: {out} were "
        f"skipped after all, {ours['doubted']['reworded']} were reworded, and "
        f"{ours['doubted']['kept']} stayed as it was",
        f"On all {ours['written']} that were left, the second helper reached the same answer from "
        f"the same ruling, and {spare} of them weren't needed",
        f"{tested['written_again']} of the {named} had their question or their definition worded",
        f"the two marked all {tested['marked_alike']} cards alike",
        f"had the first {len(record['tuning'])} open to us",
        f"The reader then read the {len(record['tuning'])} that stood after that",
        f"the second helper searched all {ours['written']} ruling questions and all {named} "
        "definitions for those as well",
        f"{opened['left'] + opened['stayed']} questions had been open to one of us by then, and "
        f"{opened['left']} of those were taken out. The {opened['stayed']} that are left, some of "
        "them in other words, are all for tuning",
        f"takes away those of the {asked['mixed'] - held['mixed']} open Mixed questions knows "
        f"which facts the {held['mixed']} held-back ones lean on",
        f"marked the same {tested['cards_marked']} cards by it, apart, and had to "
        f"agree on at least {tested['must_agree']}. The first {tested['cards_marked']} came",
        f"{tested['that_count']} cards that count but only just and {misses} that just miss",
        f"the second helper worked all {made['second_way']} out again",
        f"The {len(record['tuning'])} for tuning stand whole in `results/fresh.json`. {side}",
        f"**The {asked['ruling']} on rulings.** The {ours['drawn_from']:,} different",
        f"**The {named} on Meaning and Mixed.** Each",
        f"**The {code} from new templates.** Two",
        f"`topdeck fresh` checks the {len(record['tuning'])} against the graph. Where the sealed "
        f"file is at hand it checks the {len(record['held_back'])} too",
        f"And {held['ruling']} held-back rulings can show only a large gap",
        f"The spending cap goes up from $5 to ${runs.CAP:.0f}, over every run of both versions "
        "together",
        "None shares more than five words in a row",
    ):
        assert blueprint.count(said) == 1, said
    changed = f"changed the words of {made['reworded']}." if made["reworded"] else "changed none of"
    said = f"I read the final {len(record['tuning'])} before they went in, and {changed}"
    assert said in blueprint
    assert f"The other {len(record['held_back'])} I haven't read." in blueprint
    readme = plain_words(root / "README.md")
    total = len(record["tuning"]) + len(record["held_back"])
    assert f"**Version 2 has {total} new questions,**" in readme
    for said in (
        f"holds the {len(record['tuning'])} for tuning whole. {side.replace(' and', ',')}",
        f"and its {total} new questions are written, {len(record['held_back'])} of them sealed.",
        f"An official ruling settles {asked['ruling']} of them. {named} ask what cards mean or do",
        f"And {code} are of the kinds version 1 asked.",
        f"`topdeck fresh` checks version 2's new questions: the {len(record['tuning'])} for tuning "
        "whole, with every ruling they cite and every fact "
        f"they lean on, and the {len(record['held_back'])} held back by their hash",
    ):
        assert readme.count(said) == 1, said


def test_the_baseline_in_the_papers_is_the_one_the_code_runs(root, monkeypatch):
    """Its rules and its bars were set before its run, so the numbers are also here by hand: a
    change of the code alone, or of the papers alone, is told."""
    assert (baseline.ROUNDS, baseline.LIMIT, baseline.UNDER) == ((1, 2, 3), 1.00, 0.75)
    assert (baseline.LEAST_AGREED, baseline.LEAST_READING) == (36, 0.5)
    record = json.loads((root / "results/fresh.json").read_text())
    kinds = Counter(question["kind"] for question in record["tuning"])
    kept_back = Counter(question["kind"] for question in record["held_back"])
    assert kinds == {"ruling": 20, "meaning": 6, "mixed": 6}
    agreed = json.loads((root / baseline.AGREED).read_text())["questions"]
    count, miss = (sum(len(sides[side]) for sides in agreed.values()) for side in ("count", "miss"))
    assert count == miss == 48
    marked, open_ones = kinds["meaning"] + kinds["mixed"], len(record["tuning"])
    letters, rounds = len(contenders.LETTERS), len(baseline.ROUNDS)
    monkeypatch.chdir(root)
    older = len(cli._tuning_side()[0])
    blueprint = plain_words(root / "docs/BLUEPRINT.md")
    for said in (
        "**The baseline has its rules and its bars too, set before its run** (2026-12-29).",
        f"The cap was $5 for version 1 and is ${runs.CAP:.0f} now, over every run together.",
        f"Contenders A to D are asked the {open_ones} open questions under version 2's "
        "instructions, three times each.",
        f"That is {letters * rounds * open_ones} answers, and this run stops at "
        f"${baseline.LIMIT:.0f} of its own.",
        f"The {len(record['held_back'])} sealed questions aren't touched. The {older} older "
        "tuning questions wait for the fifth card",
        f"**The {kinds['ruling']} on rulings** are scored as before",
        f"**The {marked} on Meaning and Mixed** are scored from the marks.",
        f"both marked {count} cards as counting for these {marked} questions, "
        f"{count // marked} for each and every one a close call.",
        f"They are in `{baseline.AGREED}`, beside the {miss} that just miss.",
        f"says how many of the {count} each contender named.",
        "are called for if both of these hold for D** over the three rounds:",
        f"on average, its F1 on the {marked} is under {baseline.UNDER} or it names fewer than "
        f"{baseline.LEAST_AGREED} of the {count} cards;",
        "at least half of the cards it missed or named wrongly, those of all three rounds counted "
        "together, come from how it read the rules text.",
        f"It is {baseline.UNDER} because the verdict on the links rests on {kept_back['mixed']} "
        "sealed Mixed questions",
        f"and those of the {count} that nobody named.",
        f"{marked} questions are few, and all {open_ones} are open",
    ):
        assert blueprint.count(said) == 1, said
    # The causes stand in the blueprint's own words, so they are only counted there.
    part = blueprint[blueprint.index("Three causes are a matter of reading") :]
    part = part[: part.index("Most queries choose by both")]
    reading, others = part.split("The others are not:")
    assert len(baseline.READING) == 3 == reading.count(" - ")
    assert len(baseline.CAUSES) - 3 == 7 == others.count(" - ")
    readme = plain_words(root / "README.md")
    for said in (
        f"The {open_ones} are asked first, three times each, to see whether links",
        "`--first 5` asks 20 answers, and they price the rest.",
        f"a ${runs.CAP:.0f} cap on what every run together may spend.",
        f"**The spending can't pass ${runs.CAP:.0f}.**",
        "it holds the close calls that version 2's two helpers marked alike",
        f"[`src/topdeck/baseline.py`](src/topdeck/baseline.py) | Version 2's {open_ones} open "
        "questions, asked three times",
    ):
        assert readme.count(said) == 1, said
    assert 5 * letters == contest.SAMPLE == 20
    for step in (
        "ask --version 2 --baseline",
        "ask --version 2 --baseline --first 5 --yes",
        "ask --version 2 --baseline --yes",
        "marks --sheets",
        "marks --write",
        "marks",
        "score --version 2 --baseline --write",
        "score --version 2 --baseline",
    ):
        command = f"uv run topdeck contest {step}"
        assert (root / "README.md").read_text().splitlines().count(command) == 1, command


def sorted_lots(replies, marks, agreed):
    """D's answers on Meaning and Mixed by how far they got, each with why it missed what it
    missed."""
    entries = {entry["id"]: entry for entry in marks["questions"]}
    left_out = {(one["question"], one["query"]) for one in marks["queries"] if one["mark"] == "n"}
    lots = {"list": [], "no query": [], "no list": []}
    for line in replies:
        if line["question"] in entries:
            query = baseline.ran(line)
            about = line["question"], contenders.words_hash(query or "")
            lost = baseline.causes(
                line, entries[line["question"]], agreed[line["question"]], about not in left_out
            )
            lot = "no query" if query is None else "no list" if lost[baseline.NO_LIST] else "list"
            lots[lot].append((line, lost))
    return lots


def f1_by_answer(record, name):
    return {
        (row["id"], repeat): row["f1"]
        for repeat, rows in enumerate(record["answers"][name], 1)
        for row in rows
        if row["group"] in baseline.MARKED
    }


def lot_row(said, lot, f1):
    """A lot's row in the blueprint's table: how many, their average F1, and what they missed."""
    average = fmean(f1[line["question"], line["repeat"]] for line, _ in lot)
    return f"| {said} | {len(lot)} | {average:.2f} | {sum(lost.total() for _, lost in lot)} |"


def too_much_text(line, place):
    """Whether the query at this place was refused because its result held too much text."""
    refused = line["query"]["refused"][place : place + 1]
    return any(why.startswith("the result holds more than 100,000 char") for why in refused)


def test_the_first_result_in_the_papers_is_what_the_replies_give(root, monkeypatch, capsys):
    """The record is worked out again from the replies and the marks, and the papers say what it
    says. How D's answers were lost is counted here from its replies."""
    monkeypatch.chdir(root)
    code = cli.score_baseline(baseline.RESULTS, False, runs.FOLDER, baseline.MARKS)
    assert code == 0, capsys.readouterr().out[-300:]
    record = json.loads(baseline.RESULTS.read_text(encoding="utf-8"))
    a, b, c, d = record["contenders"].values()
    rulings = [side["ruling"]["right_by_round"] for side in (a, b, c, d)]
    scores = [f"{side['both']['f1']:.2f}" for side in (a, b, c, d)]
    named = [side["agreed_by_round"] for side in (a, b, c, d)]
    cost = f"${sum(side['cost'] for side in (a, b, c, d)):.2f}"
    why = record["why_d_missed"]
    everything, reading = sum(why.values()), sum(why[cause] for cause in baseline.READING)
    assert not record["links_are_called_for"] and list(record["bars"].values()) == [True, False]
    assert record["revisions"] == dict.fromkeys("ABCD", 1)
    assert sum(rulings[0]) == 0

    marks = json.loads(baseline.MARKS.read_text(encoding="utf-8"))
    agreed = json.loads(baseline.AGREED.read_text(encoding="utf-8"))["questions"]
    entries = {entry["id"]: entry for entry in marks["questions"]}
    f1 = f1_by_answer(record, "D")
    assert {question for question, _ in f1} == set(entries)
    replies = baseline.answers(runs.read_lines(runs.FOLDER / d["replies"]))
    lots = sorted_lots(replies, marks, agreed)
    assert sum((lost for lot in lots.values() for _, lost in lot), Counter()) == +Counter(why)

    of_lists = sum((lost for _, lost in lots["list"]), Counter())
    in_lists = sum(of_lists[cause] for cause in baseline.READING)
    theirs = sum(
        len(baseline.named(line) & {card["id"] for card in agreed[line["question"]]["count"]})
        for line, _ in lots["list"]
    )
    could = 4 * len(lots["list"])

    marked = [line for lot in lots.values() for line, _ in lot]
    first = [line for line in marked if too_much_text(line, 0)]
    twice = [line for line in first if too_much_text(line, 1)]

    def rulings_in(parts):
        tables = [part["RangeVar"]["relname"] for part in parts if "RangeVar" in part]
        return tables.count("rulings")

    def brings_rulings(query):
        """Whether it reads the rulings anywhere but in a condition on which cards to bring."""
        parts = list(baseline._parts(pgparse.parse(query)))
        looks = [part["SubLink"] for part in parts if "SubLink" in part]
        return rulings_in(parts) > sum(rulings_in(baseline._parts(look)) for look in looks)

    with_rulings = sum(brings_rulings(line["query"]["written"][1]) for line in twice)
    joined = [
        {part["RangeVar"]["relname"] for part in baseline._parts(tree) if "RangeVar" in part}
        for tree in (pgparse.parse(line["query"]["written"][0]) for line in first)
    ]
    assert all({"cards", "rulings"} <= tables for tables in joined)
    assert all(len(line["query"]["refused"]) == 2 for line, _ in lots["no query"])
    assert all(too_much_text(line, 0) or too_much_text(line, 1) for line, _ in lots["no query"])
    assert not any(too_much_text(line, 0) for line in replies if line["question"] not in entries)
    others = [
        line
        for side in (a, b, c)
        for line in baseline.answers(runs.read_lines(runs.FOLDER / side["replies"]))
    ]
    assert all(line["form"] and line["stop_reason"] == "end_turn" for line in others)
    outside = [
        sum(line["form"] is not None and line["form"]["answer"] == "out_of_scope" for line in those)
        for those in (others, replies)
    ]
    assert outside == [5, 2]

    alike = {mark: sum(len(two[mark]) for two in agreed.values()) for mark in ("count", "miss")}
    met = record["marks"]
    assert met["agreed_cards_that_came_back"] == met["marked_as_the_helpers_did"]
    tried = json.loads((root / "results/v2-mend.json").read_text())["tries"][0]["after"]
    checked = sum(side["cost"] for side in tried.values())
    by_round = "{}, {} and {}".format
    blueprint = plain_words(root / "docs/BLUEPRINT.md")
    for said in (
        f"**The first result doesn't call for links** (asked on 2026-12-31, for {cost}).",
        f"- Its F1 on the 12 is {scores[3]}, and it named {by_round(*named[3])} of the 48 cards.",
        f"- It missed or named wrongly {everything} cards over the three rounds, and {reading} of "
        f"those come from how it read the rules text. That is {reading / everything:.0%}, where "
        "the bar asks for half.",
        f"A, B and C have an F1 of {by_round(*scores[:3])} there. On the rulings D had "
        f"{by_round(*rulings[3])} of the 20 right, C {by_round(*rulings[2])}, and B "
        f"{by_round(*rulings[1])}. A had none, because",
        f"Claude marked {met['cards']} cards and {len(marks['queries'])} of D's queries. "
        f"{met['count']} of the cards count. The two helpers had agreed on "
        f"{sum(alike.values())} cards, {alike['count']} that count and {alike['miss']} that don't. "
        f"{met['agreed_cards_that_came_back']} of them were named by some contender, and Claude "
        f"marked all {met['marked_as_the_helpers_did']} as the helpers had.",
        f"Its {len(marked)} answers on the 12 fall into three lots:",
        lot_row("It had rows and gave a list", lots["list"], f1),
        lot_row("No query of its own ran", lots["no query"], f1),
        lot_row("It had rows and gave no list", lots["no list"], f1),
        f"In all {len(lots['no query'])} of the second lot, both queries that D may write were "
        f"refused, and at least one of them because its result held more than {fence.LETTERS:,} "
        f"characters. {len(first)} of the {len(marked)} first queries were refused for that, and "
        f"{len(twice)} of those {len(first)} were refused for it a second time. All {len(first)} "
        "had joined the official rulings to the cards",
        f"Of the {len(twice)} second ones, {with_rulings} brought rulings back again. The other "
        f"{len(twice) - with_rulings} brought the cards' names and rules texts and nothing "
        "else, and those alone were too much.",
        f"The {len(others)} answers of A, B and C were searched for any that its instructions had "
        f"lost. All {len(others)} came whole. Five of them called a fair question out of scope, as "
        "D did twice.",
        f"It should cost about ${checked + d['cost']:.2f}, going by what D cost before: "
        f"${checked:.2f} for the check and ${d['cost']:.2f} for the {len(replies)} answers.",
        f"Each of the {len(lots['list'])} answers with rows and a list could name 4 agreed cards, "
        f"{could} in all, and D named {theirs}. That is {theirs / could:.0%}, and the bar of "
        f"{baseline.LEAST_AGREED} of the 48 is {baseline.LEAST_AGREED / 48:.0%}. Of what it missed "
        f"or named wrongly there, {in_lists / of_lists.total():.0%} comes from how it read",
    ):
        assert blueprint.count(said) == 1, said
    # The log of D's instructions tells the same.
    entry = contenders.read_prompts(contenders.VERSIONS[2]).revisions[1]
    assert (
        f"so {len(first)} of D's {len(marked)} first queries on those were refused for too much "
        f"text. {len(twice)} of the second ones were refused for it too, {with_rulings} of them "
        "with rulings in what they brought."
    ) in entry["why"]


def test_the_second_result_in_the_papers_is_what_the_replies_give(root, monkeypatch, capsys):
    """The same for D's second answers, and for how little it would take to turn the verdict."""
    monkeypatch.chdir(root)
    code = cli.score_retry(baseline.RETRY, False)
    assert code == 0, capsys.readouterr().out[-300:]
    record = json.loads(baseline.RETRY.read_text(encoding="utf-8"))
    first = json.loads(baseline.RESULTS.read_text(encoding="utf-8"))
    columns = list(record["contenders"].values())
    before, after = columns[3:]
    assert list(record["contenders"]) == [*"ABCD", baseline.AGAIN]
    assert list(record["bars"].values()) == [True, False] and not record["links_are_called_for"]
    assert list(record["kept_if"].values()) == [True] * 3 and record["the_new_wording_is_kept"]
    was, why = record["why_d_missed"].values()
    everything, reading = sum(why.values()), sum(why[cause] for cause in baseline.READING)

    marks, second = (
        json.loads(path.read_text(encoding="utf-8"))
        for path in (baseline.MARKS, baseline.RETRY_MARKS)
    )
    both = baseline.together(marks, second)
    twice = both["marked_twice"]
    marked = {(one["id"], card["id"]) for one in marks["questions"] for card in one["cards"]}
    sheets = {
        (one["id"], card["id"]): card["mark"]
        for one in second["questions"]
        for card in one["cards"]
    }
    new = [mark for card, mark in sheets.items() if card not in marked]
    old = [mark for card, mark in sheets.items() if card in marked]
    assert (len(old), len(new)) == (twice["cards"], len(sheets) - twice["cards"])
    # Each of them counts exactly where its mark says so: no fact rules one out.
    assert record["marks"]["count"] - first["marks"]["count"] == new.count("y")
    agreed = json.loads(baseline.AGREED.read_text(encoding="utf-8"))["questions"]
    lots_of = {
        name: sorted_lots(
            baseline.answers(runs.read_lines(runs.FOLDER / side["replies"])), both, agreed
        )
        for name, side in (("D", before), (baseline.AGAIN, after))
    }
    for name, causes in (("D", was), (baseline.AGAIN, why)):
        lots = lots_of[name].values()
        assert sum((lost for lot in lots for _, lost in lot), Counter()) == +Counter(causes), name
    lots, f1 = lots_of[baseline.AGAIN], f1_by_answer(record, baseline.AGAIN)
    answers = [one for lot in lots.values() for one in lot]
    sent_back = [
        sum(too_much_text(line, 0) for lot in of.values() for line, _ in lot)
        for of in lots_of.values()
    ]

    def share(those):
        causes = sum((lost for _, lost in those), Counter())
        return sum(causes[cause] for cause in baseline.READING) / causes.total()

    def without(question):
        """The share that reading has, and the verdict, if one question is left out. Both bars are
        held to the eleven that are left, whose agreed cards are 44."""
        rest = [(line, lost) for line, lost in answers if line["question"] != question]
        causes = sum((lost for _, lost in rest), Counter())
        score = fmean(value for (one, _), value in f1.items() if one != question)
        named = sum(
            len(baseline.named(line) & {card["id"] for card in agreed[line["question"]]["count"]})
            for line, _ in rest
        )
        assert named / record["rounds"] < 44 * baseline.LEAST_AGREED / 48
        return share(rest), all(baseline.bars(score, 0, causes).values())

    left_out = {
        question: without(question) for question in {line["question"] for line, _ in answers}
    }
    assert len(left_out) == 12
    tips = {question: part for question, (part, turned) in left_out.items() if turned}
    lowest = min(part for part, _ in left_out.values())
    texts = {
        entry["id"]: entry["text"]
        for entry in json.loads((root / "results/fresh.json").read_text())["tuning"]
    }
    (catch, most), (tap, least) = sorted(tips.items(), key=lambda one: -one[1])
    assert texts[catch] == (
        "Which creatures with a power of 7 or more come with a catch for whoever controls them?"
    )
    assert texts[tap] == (
        "Which creatures with a power of 1 have a tap ability that deals damage to something?"
    )
    assert 0.5 < least < 0.51
    silent = [line for line, _ in lots["no list"]]
    outside = [line for line in silent if line["form"]]
    assert {line["question"] for line in outside} == {catch} and len(outside) == 3
    assert {line["form"]["answer"] for line in outside} == {"out_of_scope"}
    (rows,) = {line["query"]["found"]["rows"] for line in outside}
    # It had every card the question is about, with its rules text, and the rule of 2026-12-29
    # files an answer with no list under another cause all the same.
    meet = {
        entry["id"]: entry.get("meet")
        for entry in json.loads((root / "results/fresh.json").read_text())["tuning"]
    }
    assert rows == meet[catch]
    assert all("rules_text" in baseline.ran(line) for line in outside)
    lost = sum((gone for line, gone in lots["no list"] if line["question"] == catch), Counter())
    assert not any(lost[cause] for cause in baseline.READING)
    given_up = (reading + lost.total()) / everything
    f1_was = f1_by_answer(record, "D")
    at_first = [line for lot in lots_of["D"].values() for line, _ in lot]
    at_first = [line for line in at_first if line["question"] == catch]
    (answered,) = (line for line in at_first if line["form"]["answer"] == "list")
    assert [line["form"]["answer"] for line in at_first].count("out_of_scope") == 2
    scored = f1_was[catch, answered["repeat"]]
    everything_was, reading_was = sum(was.values()), sum(was[one] for one in baseline.READING)
    first_why = first["why_d_missed"]
    first_share = sum(first_why[one] for one in baseline.READING) / sum(first_why.values())
    cut_off = [line for line in silent if not line["form"]]
    assert {line["stop_reason"] for line in cut_off} == {"max_tokens"}
    assert [line["question"] for line in cut_off].count(tap) == 1
    in_round = [
        f"{share([one for one in answers if one[0]['repeat'] == repeat]):.0%}"
        for repeat in (1, 2, 3)
    ]
    tried = json.loads((root / "results/v2-mend.json").read_text())["tries"][1]
    assert tried["mended"]
    checked = sum(part["cost"] for part in tried["after"].values())
    by_round = "{}, {} and {}".format
    blueprint = plain_words(root / "docs/BLUEPRINT.md")
    rulings = after["ruling"]["right_by_round"]
    once, now = (f"{side['both']['f1']:.2f}" for side in (before, after))
    stood = f"{first['contenders']['D']['both']['f1']:.2f}"
    for said in (
        "**The second result doesn't call for links either** (asked on 2026-12-31 and marked on "
        f"2027-01-01, for ${checked + after['cost']:.2f} with the check).",
        f"- D got {by_round(*rulings)} of the 20 rulings right, which is {fmean(rulings):g} on "
        "average.",
        f"- Its F1 on the 12 is {now}. Its first answers have {once} against the same cards, where "
        f"they had {stood} before.",
        f"- All {twice['cards_the_same']} cards that were marked twice got the same mark. That "
        f"says little about close calls, because {old.count('y')} of them count and "
        f"{old.count('n')} don't.",
        f"Claude marked {len(sheets)} cards on the new sheets and {len(second['queries'])} of D's "
        f"queries. {len(new)} of the cards were new, and {new.count('y')} of those count.",
        f"I haven't checked its marks on any of the {record['marks']['cards']} cards, old or new: "
        "the 150 I mark come from the held-back questions.",
        f"- Its F1 is under {baseline.UNDER}, and it named {by_round(*after['agreed_by_round'])} "
        "of the 48 cards.",
        f"- It missed or named wrongly {everything} cards over the three rounds, and {reading} of "
        f"those come from how it read the rules text. That is {reading / everything:.0%}, where "
        f"the bar asks for half. Against the same cards, its first answers have {reading_was} of "
        f"{everything_was}, which is {reading_was / everything_was:.0%}, where they had "
        f"{first_share:.0%} before.",
        "The bars were written on 2026-12-29, before any of this was asked, but they reached "
        "GitHub in the same commit as the first answers, `6d69286`. So the history doesn't show "
        "that order for the first result. For the second it does: the bars were there already, the "
        "rules of the retry went up in `7f3b32a`, and D's second answers came after them, in "
        "`1832db4`.",
        "| D's second answers | How many | Average F1 | Cards missed or wrong |",
        lot_row("It had rows and gave a list", lots["list"], f1),
        lot_row("No query of its own ran", lots["no query"], f1),
        lot_row("It had rows and gave no list", lots["no list"], f1),
        f"{sent_back[1]} of the {len(answers)} first queries were refused for too much text, where "
        f"it had been {sent_back[0]}. But {len(silent)} answers had rows and gave no list, where "
        f"it had been {len(lots_of['D']['no list'])}.",
        f"**My guess was wrong.** Where D had rows and gave a list, {share(lots['list']):.0%} of "
        "what it missed or named wrongly does come from how it read the rules text. But "
        f"{len(silent)} answers gave no list, and such an answer misses every card that counts. "
        f"{len(outside)} of the {len(silent)} are D's answers to one question: which creatures "
        "with a power of 7 or more come with a catch for whoever controls them. Its query brought "
        f"back {rows} creatures each time, and each time it called the question out of scope. The "
        f"other {len(cut_off)} were cut off at the limit on an answer's length.",
        "**So a single question can tip the verdict.** Without that one the share is "
        f"{most:.0%}, and both bars hold. Without the one on creatures with a power of 1 that can "
        f"tap to deal damage, where one answer was cut off, it is {least:.1%}, and both hold too. "
        "No other question turns the answer if it is left out, and one of them would take the "
        f"share down to {lowest:.0%}. Round by round it is {by_round(*in_round)}.",
        f"But D had the rules texts of all {rows} creatures before it when it called that question "
        f"out of scope. If those three answers counted as reading, the share would be "
        f"{given_up:.0%}, and both bars would hold. It can answer the question: two of its first "
        "three answers called it out of scope as well, and the third, whose query brought back "
        f"{answered['query']['found']['rows']} of the creatures, has an F1 of {scored:.2f}.",
        "**Version 2 builds no links** (decided 2027-01-01). The fourth card falls away, and with "
        "it D before and after the effects. So one comparison gets a verdict in version 2: E "
        "against D on the held-back Ruling, Meaning and Mixed questions together. The 150 cards I "
        "mark are 75 from Meaning and 75 from Mixed.",
        "It doesn't prove that links wouldn't help, so the plan for them stays on this page.",
        "and D before and after extraction fell away on 2027-01-01: [its rules]",
    ):
        assert blueprint.count(said) == 1, said

    readme = plain_words(root / "README.md")

    def table_row(name, given):
        return " | ".join([f"| {name}", *(", ".join(map(str, one)) for one in given)]) + " |"

    asked = len(columns) * record["rounds"] * sum(record["questions"].values())
    both_said = sum(len(one["count"]) for one in agreed.values())
    no_query = [len(of["no query"]) for of in lots_of.values()]
    for said in (
        f"The {asked} answers cost ${sum(side['cost'] for side in columns):.2f}.",
        table_row(
            "Rulings right of 20, round by round",
            [side["ruling"]["right_by_round"] for side in columns],
        ),
        table_row(
            "The same, with or without a source",
            [side["ruling"]["answer_right_by_round"] for side in columns],
        ),
        table_row(
            "F1 on the 12 questions about meaning",
            [[f"{side['both']['f1']:.2f}"] for side in columns],
        ),
        table_row(
            "Agreed cards named of 48, round by round",
            [side["agreed_by_round"] for side in columns],
        ),
        "More cards count now than after the first run, when the F1s of A, B, C and D stood at "
        "{}, {}, {} and {}.".format(
            *(f"{side['both']['f1']:.2f}" for side in first["contenders"].values())
        ),
        f"The {both_said} agreed cards are ones that two Claude sessions, working apart, had both "
        "said count before anything was asked.",
        f"In {no_query[0]} of D's first {len(answers)} answers about meaning no query of its own "
        f"ran, mostly because its results held too much text. Now that is {no_query[1]}. But "
        f"{len(silent)} answers had rows and gave no list, where it had been "
        f"{len(lots_of['D']['no list'])}.",
        f"D scores under {baseline.UNDER} on meaning. But {reading / everything:.0%} of what it "
        "missed or got wrong comes from how it read the rules text, and the bar asks for half. Its "
        f"first answers had {first_share:.0%}, or {reading_was / everything_was:.0%} against the "
        "cards that count now.",
        "One asks which creatures with a power of 7 or more come with a catch for whoever controls "
        f"them. D's query brought back all {rows} creatures of that size with their rules texts "
        "each time, and each time D called the question out of scope. An answer that gives no list "
        "misses every card that counts, and by the rules I had set beforehand that isn't a matter "
        f"of reading. If it were, the share would be {given_up:.0%}. Without that question it "
        f"would be {most:.0%}. Either way the answer would be yes. Leaving out one other question "
        "would turn it to yes as well, by less than a point, and leaving out yet another would "
        f"take the share down to {lowest:.0%}.",
        "It rests on 12 open questions and one model, and without either of two of the 12 it would "
        "have been a yes.",
    ):
        assert readme.count(said) == 1, said
    # No paper still says that the answer is waited for, or promises the links.
    assert "Links pulled out of rules text would be marked as such" in readme
    for paper in (blueprint, readme):
        assert "#version-2-the-first-result" not in paper and "gets one more try" not in paper
        assert "come in a later phase" not in paper


def test_the_rules_of_the_retry_stand_as_they_were_written_before_it(root):
    """They were fixed before D was asked again, so their words are kept here by hand."""
    assert (baseline.LEAST_RULINGS, baseline.UNDER, baseline.LEAST_AGREED) == (15, 0.75, 36)
    assert baseline.LEAST_ALIKE == 90
    blueprint = plain_words(root / "docs/BLUEPRINT.md")
    for said in (
        "**So D's instructions are mended once more, and D is asked once more.** These rules were "
        "written on 2026-12-31, before the retry is asked:",
        "Those words are now part of what D's fingerprint covers. The limits stay as they were, "
        "and so do the two tries. So a query that fits too many cards is still refused, as 2 of "
        "D's second queries were, and the refusal's new words are there to help the second try.",
        "It asks for fewer rows first, where the old one asked for fewer columns alone, because "
        "the rules text that D has to read is a column too.",
        "The new sheets are marked once: if the two lots of marks turn out too far apart, nobody "
        "marks them again to bring them closer.",
        "**Only D's instructions change,** and that gives D one revision more than the others.",
        "**The check from the first card comes first,** with the same three bars. If the new "
        "wording misses one, nothing more is asked, and the first result stands.",
        "**Then D answers the 32 again, three times each.** The two bars for links don't move, and "
        "the new answers decide them.",
        "**The new wording is kept only if three things hold.** D gets at least 15 of the 20 "
        "rulings right on average. Its F1 on the 12 is no lower than before, against the same "
        "cards. And at least 90% of the cards that are marked twice get the same mark. If one of "
        "them fails, the first result stands, and D goes back to its old wording and the answers "
        "it gave under it.",
        "**There is one retry and no second one.** The first result stays on record, and the "
        "README will show both.",
        "**A card that is marked keeps its mark.** What is new is marked on new sheets, mixed with "
        "as many cards that are marked already, as far as a question has them.",
        "**My guess, written before the retry is asked, is that it will call for links.**",
        "Version 2 breaks the rule on revisions once: contender D has one more than the others, "
        "and [its rules](#version-2-and-its-rules) say why.",
        "Whoever marks isn't shown the first marks, as those tell which cards are new.",
    ):
        assert blueprint.count(said) == 1, said
    second = contenders.read_prompts(root / contenders.VERSIONS[2], root / contenders.WORDS)
    changed = {letter: len(contenders.revisions(letter, second)) for letter in contenders.LETTERS}
    assert changed == {"A": 1, "B": 1, "C": 1, "D": 2}
    fresh = json.loads((root / "results/fresh.json").read_text(encoding="utf-8"))
    those, held = len(fresh["tuning"]), len(fresh["held_back"])
    assert f"The {held} sealed questions aren't touched by any of it." in blueprint
    readme = plain_words(root / "README.md")
    for said in (
        f"The first four contenders have answered the other {those}, and [by the bars I had set]"
        "(#version-2-are-links-worth-building), version 2 builds no links pulled out of rules "
        "text.",
        "By the bars I had set they aren't, so version 2 builds none. Contenders A to D answered "
        f"its {those} open questions, three times each. D then answered them three times more,",
        "and I haven't checked those marks: the 150 I mark come from the held-back questions.",
        "and my guess at how that would end, which was wrong.",
        f"so a better score on these {those} proves nothing about D.",
        f"Contenders A to D have answered the {those}, and none has been asked any of the {held}.",
        f"D is asked the {those} [once more](#version-2-are-links-worth-building), under a new "
        "wording.",
    ):
        assert readme.count(said) == 1, said
    for step in (
        "marks --retry --sheets",
        "marks --retry --write",
        "marks --retry",
        "score --version 2 --retry --write",
        "score --version 2 --retry",
    ):
        command = f"uv run topdeck contest {step}"
        assert (root / "README.md").read_text().splitlines().count(command) == 1, command


def test_what_the_fifth_cards_rules_say_of_ds_answers_is_what_they_give(root, monkeypatch):
    """Where a gain could come from, and what the final table can show, worked out from the kept
    answers. The joining is done here by sets of cards, apart from the code that the card uses."""
    monkeypatch.chdir(root)

    def read(name):
        return json.loads((root / name).read_text(encoding="utf-8"))

    marks = baseline.together(read(baseline.MARKS), read(baseline.RETRY_MARKS))
    asked = baseline.keyed(baseline.questions(read("results/fresh.json")), marks)
    prompts = contenders.read_prompts(contenders.VERSIONS[2])
    letters = contenders.LETTERS
    run = contest.run_name(baseline.RUN, 2)
    files = contest.open_files(letters, prompts, run=run)
    counts = {entry["id"]: baseline.counting(entry) for entry in marks["questions"]}
    rulings = [question.id for question in asked if question.group == "ruling"]
    others = [question.id for question in asked if question.group != "ruling"]
    assert (len(rulings), len(others)) == (20, 12)

    def scored(lines):
        found = {}
        for number in baseline.ROUNDS:
            for row in scales.score(asked, lines, number):
                score = row["f1"] if row["id"] in others else float(row["right"])
                found.setdefault(row["id"], []).append(score)
        return found

    def f1(named, right):
        return 2 * len(named & right) / (len(named) + len(right))

    scores = {letter: scored(files[letter].lines) for letter in letters}
    answers = {(a["question"], a["repeat"]): a for a in baseline.answers(files["D"].lines)}
    named = {
        question: [baseline.named(answers[question, number]) for number in (1, 2, 3)]
        for question in others
    }
    pairs = ((0, 1), (1, 2), (2, 0))
    joined = {q: [lists[a] | lists[b] for a, b in pairs] for q, lists in named.items()}
    first_stands = {
        q: [
            lists[a] | lists[b]
            if (answers[q, a + 1]["form"] or {}).get("answer") == "list"
            else lists[a]
            for a, b in pairs
        ]
        for q, lists in named.items()
    }
    twice = {q: [f1(cards, counts[q]) for cards in lists] for q, lists in joined.items()}
    code = scored(router.twice(asked, files["D"].lines))
    assert {q: [round(f, 4) for f in those] for q, those in twice.items()} == {
        q: code[q] for q in others
    }
    assert {q: code[q] for q in rulings} == {q: scores["D"][q] for q in rulings}

    def over(those, ids):
        return fmean(fmean(those[question]) for question in ids)

    def weighted(those):
        return (40 * over(those, rulings) + 28 * over(those, others)) / 68

    held = Counter(held["kind"] for held in read("results/fresh.json")["held_back"])
    assert (held["ruling"], held["meaning"] + held["mixed"]) == (40, 28)
    picker = {q: [max(fmean(scores[one][q]) for one in "BCD")] for q in [*rulings, *others]}
    all_twice = {q: scores["D"][q] for q in rulings} | twice
    mix = {
        name: 100 * weighted(those)
        for name, those in {"once": scores["D"], "picker": picker, "twice": all_twice}.items()
    }
    gains = [fmean(twice[q]) - fmean(scores["D"][q]) for q in others]
    raised = sum(gain > 1e-9 for gain in gains)
    assert min(gains) > -1e-9
    once, again = over(scores["D"], others), over(twice, others)
    literal = over(
        {q: [f1(c, counts[q]) for c in lists] for q, lists in first_stands.items()}, others
    )
    # What else had named a right card: the other contenders, D's first wording, or both helpers.
    elsewhere = {
        q: {card["id"] for card in read(baseline.AGREED)["questions"][q]["count"]} for q in others
    }
    first_d = contest.run_path("D", 1, runs.FOLDER, run)
    lines = [json.loads(line) for line in first_d.read_text(encoding="utf-8").splitlines()]
    for a in baseline.answers([*lines, *(line for one in "ABC" for line in files[one].lines)]):
        if a["question"] in elsewhere:
            elsewhere[a["question"]] |= baseline.named(a) & counts[a["question"]]
    finds = [
        fmean(fmean(len(c & elsewhere[q]) / len(elsewhere[q]) for c in those[q]) for q in others)
        for those in (named, joined)
    ]
    # How far three answers lie apart only estimates how far all would, so it is divided by two.
    spread = (
        40 * fmean(variance(scores["D"][q]) for q in rulings)
        + 28 * fmean(variance(scores["D"][q]) for q in others)
    ) / 68
    ranges = [1.96 * 100 * sqrt(2 * spread / rounds / 68) for rounds in (3, 1)]
    called = [NormalDist().cdf(1.96 * ((mix["twice"] - mix["once"]) / half - 1)) for half in ranges]
    assert called == [pytest.approx(0.57, abs=0.01), pytest.approx(1 / 4, abs=0.02)]
    # By its route alone D loses less than by being asked only once.
    assert mix["twice"] - mix["once"] > mix["picker"] - mix["once"]
    cut = [a for a in answers.values() if a["stop_reason"] == "max_tokens"]
    assert {a["question"] for a in cut} <= set(others)
    meaning = {
        one: over(scores[one], [q for q in others if q.startswith("meaning")]) for one in "BD"
    }
    left_out = 204 * sum(
        fmean(
            row["cost"] for rows in read("results/v2-baseline.json")["answers"][one] for row in rows
        )
        for one in "ABC"
    )
    blueprint = plain_words(root / "docs/BLUEPRINT.md")
    for said in (
        f"| D, asked once | {mix['once']:.1f} |",
        "| A picker that always chose the best of B, C and D for a question | "
        f"{mix['picker']:.1f} |",
        f"| D asked twice, with its two lists joined into one | {mix['twice']:.1f} |",
        f"gains only about {mix['picker'] - mix['once']:.0f} points.",
        f"one answer has an F1 of {once:.2f} and two joined have {again:.2f}. Joining raises the "
        f"score on {raised} of the 12 and lowers it on none.",
        f"One answer finds {finds[0]:.0%} of those, and two joined find {finds[1]:.0%}.",
        f"Then D asked twice would have {literal:.2f} on the 12, not {again:.2f}.",
        f"there B has an F1 of {meaning['B']:.2f} where D has {meaning['D']:.2f}.",
        f"leaving them out saves about ${left_out:.2f}.",
        f"its F1 on the 12 is at least {(once + again) / 2:.2f}, which is halfway between D asked "
        "once and D asked twice.",
        f"where D gets {sum(map(fmean, (scores['D'][q] for q in rulings))):.0f};",
        f"One of the 12 can move that second score by up to {1 / 12:.2f},",
        f"moves the gap between them by about {ranges[0]:.0f} points either way, and by about "
        f"{ranges[1]:.0f} if it asks them once. A gain as large as the one from joining would then "
        "be called a little more than half the time, or one time in four.",
        f"An answer stops at {claude.MAX_TOKENS:,} tokens, thinking included.",
        f"Of D's {3 * len(others)} answers on the 12, {len(cut)} were cut off there.",
    ):
        assert blueprint.count(said) == 1, said


def test_the_rules_of_the_fifth_card_stand_as_they_were_written_before_its_run(root):
    """They were fixed before E was asked anything, so their words are kept here by hand."""
    assert (router.LEAST_RULINGS, router.LEAST_F1, router.LIMIT) == (17, 0.76, 2.5)
    assert (contenders.STEPS, contenders.HANDED) == (3, 200_000)
    assert fence.LETTERS == contenders.HANDED / 2
    assert claude.LONG_PROMPT == 100_000
    assert claude.LONG_PRICES == tuple(5 * price for price in claude.PRICES)
    assert router.OLDER == ("D", "E")
    blueprint = plain_words(root / "docs/BLUEPRINT.md")
    for said in (
        "**The fifth card has its rules and its bars before its run as well** (2027-01-01).",
        "The sealed questions that the verdict rests on are 40 on rulings and 28 on Meaning and "
        "Mixed, so I weighted the scores on the 32 open ones that way. An answer on a ruling "
        "scores 1 or 0, and any other scores its F1: | What answers | Score, of 100 |",
        "On the 12, one answer has an F1 of",
        "The verdict stays what it was: E against D, on the 68 sealed questions. Beside it stands "
        "a second comparison, named here: E against D asked twice.",
        "1. **Plan.** E writes one to three steps.",
        "A plan that can't be carried out is sent back once, with the reason.",
        "A later step is told what the earlier ones asked and how much they brought back, but not "
        "what it was. E can't add or rewrite a step once it has begun.",
        "3. **Answer.** E answers once, from everything the steps brought back, in the same form "
        "as the others.",
        "- **D loses more by being unsteady than by its route.**",
        "All the steps together hand over about 200,000 characters at most, where D's one query "
        "may bring 100,000. That should keep a prompt under 100,000 tokens, above which the model "
        "costs five times as much. I wrote E's instructions with D's answers to the 32 open "
        "questions before me. The 116 sealed ones aren't touched.",
        "Those instructions say that a question about which cards do something needs a second "
        "query in other words, and that the search can't give a full list. D is told neither. So a "
        "gain on such questions may come partly from that hint, and so may E's choice of routes.",
        "- **E gets the 32 open questions, three times each,** as the others did. The first 20 "
        "are asked once to begin with, and they price the rest.",
        "- **D and E get the 204 older ones, once each.** E waits until its wording is settled. A, "
        "B and C don't get them. That changes what I wrote on 2026-12-29, when all of them were to "
        "wait for this card.",
        "- **This card stops at $2.50 of its own,** under the cap of $10 over everything. I "
        "expect $1.35 to $1.85: $0.50 for E on the 32, the same again if its wording changes, and "
        "$0.85 for D and E on the 204.",
        "- **Rulings and the 204** are scored by code, as before.",
        "If E brings right cards that are new, everyone is held against the longer list, so D's "
        "scores can come out lower than they are above. The bars below don't move with them.",
        "the first with the second, the second with the third, and the third with the first. A "
        "card that both name counts once, and both answers are paid for. On a ruling the first of "
        "the two stands, because a yes can't be joined to a no. An answer that names no card adds "
        "nothing, so the other one's list counts.",
        "- **E has less room for a long list than D asked twice.**",
        "E writes its whole list in one answer, and D asked twice has two.",
        "Such an answer scores 0, unless D's other list makes up for it. The limit stays, since "
        "all are asked with the same settings, and the scores say how many of E's answers were cut "
        "off.",
        "- **Routes are counted, not scored.**",
        "So the scores on the 32 and on the 204 print every route, and no bar hangs on it.",
        "**Two bars decide whether E's wording gets its one change.** It is ready as it stands if "
        "both hold on the 32: - it gets at least 17 of the 20 rulings right on average,",
        "If a bar is missed, E's wording is changed once, and it answers the 32 three times more. "
        "After that it goes to the final table as it is, whatever it scores.",
        "These are estimates from D's answers to the 32, where I gave 14 points further up from "
        "version 1's.",
        "The memory tests aren't among version 2's seven cards, so they wait.",
        "**My guess, written before the run:** E beats D asked once, and lands close to D asked "
        "twice.",
        "(Changed on 2027-01-01: only D and E are asked those.)",
    ):
        assert blueprint.count(said) == 1, said
    assert "a gap of less than about 14 points on those 68 questions can't be called" in blueprint
    plain = plain_words(root / "README.md")
    for said in (
        "**Contender E answers the 32 next,** and it hasn't been asked anything yet.",
        "and this card stops at $2.50 of its own. `--first 20` asks 20 answers, and they price "
        "the rest.",
        "Once E's wording is settled, D and E answer the 204 older tuning questions",
    ):
        assert plain.count(said) == 1, said
    readme = (root / "README.md").read_text(encoding="utf-8").splitlines()
    for step in (
        "ask --version 2 --router",
        "ask --version 2 --router --first 20 --yes",
        "ask --version 2 --router --yes",
        "marks --router --sheets",
        "marks --router --write",
        "marks --router",
        "score --version 2 --router --write",
        "score --version 2 --router",
        "ask --version 2",
        "ask --version 2 --yes",
        "score --version 2 --write",
        "score --version 2",
    ):
        command = f"uv run topdeck contest {step}"
        assert readme.count(command) == 1, command


def test_who_marks_stands_as_it_was_fixed_before_the_questions(root):
    """The rule was decided before the new questions were written, and its gaps were filled
    before any contender had answered. So its words are kept here by hand."""
    blueprint = plain_words(root / "docs/BLUEPRINT.md")
    for said in (
        "**Who marks the Meaning and Mixed answers** (decided 2026-12-28, before the new "
        "questions were written). Claude does, and I check its marks:",
        "- Claude marks every card a contender brings back, by the question's written definition, "
        "without seeing which contender brought it. A card that two to five contenders bring for "
        "one question is marked once, and so is one that the same contender brings again. For the "
        "effects it labels the cards, by each effect's written rule.",
        "- I mark 150 of the same cards, drawn by a seed and without seeing Claude's marks: 50 "
        "from Meaning, 50 from Mixed and 50 for the effects, or 75 and 75 if the effects aren't "
        "built. The Meaning and Mixed ones are drawn from the held-back questions, once every "
        "contender has answered. The effects' 50 are drawn from Claude's labels, before any link "
        "joins the graph.",
        "- Where the two of us differ on a card, my mark stands.",
        "- Where we agree on fewer than 90% of a group's cards, I mark the rest of that group too, "
        "and my marks count. The rest is every other card that my sample could have been drawn "
        "from.",
        "That second figure is there to read and decides nothing.",
        "whose mark stands, where the 150 are drawn from and when, what the rest of a group is, "
        "that a card is marked once for each question, that Claude labels the cards for the "
        "effects, and that the second figure decides nothing.",
        "chose by a seed which questions sit on which side, save that any already open stay for "
        "tuning (in the end those filled all 32 places there), and sealed the held-back ones.",
        "and to label 50 of the cards again a week later to see how steady I am.",
        "I was to mark 50 of them without seeing its labels. It builds no links, so those 50 go to "
        "its Meaning and Mixed cards, as",
        "I marked the 50 art tags once, and nobody checked me.",
        "In version 2 Claude marks and I check 150, as",
        "and I mark 150 to check it, or a whole group where we agree too seldom. The choice of "
        "108 questions is done.",
        "**How the new questions were made** (2026-12-28).",
        "so from then on one to three more cards were mixed in, and their marks weren't counted.",
        "It named four of the five that the reader had found, and it looked again at everything "
        "that was new or changed.",
        "It named 15 of the questions and 23 of the definitions. Four of the reader's five were "
        "among them, and the fifth was a close call that I left as it was. All 38 were mended, "
        "and each one was answered or marked again without the first helper's answer. The second "
        "helper had proposed some of the new words itself, so its agreement on those shows less.",
        "That look, at the 38 alone, found ten close calls and three faults to mend, and what was "
        "mended was tested once more.",
        "a fault that could cost a contender a point is mended or its question taken out, and a "
        "close call is left.",
        "So a few faults may still be among the 116. The 48 from templates had no such search.",
        "In version 1 the held-back templates sat in the repo, where anyone could fill them again.",
        "Version 2 changed who does the marking: Claude marks them all, and I mark 150 to check it",
    ):
        assert blueprint.count(said) == 1, said
    moved = (
        "the marks on the pools came in phase 3, the 40 meaning questions came with version 2, "
        "and my labels come later |",
        "they came with [version 2](docs/BLUEPRINT.md#version-2-and-its-rules)",
    )
    readme = plain_words(root / "README.md")
    assert blueprint.count(moved[0]) == 1
    assert all(readme.count(said) == 1 for said in moved)
    assert readme.count("In version 2 Claude marks and I mark 150 to check it.") == 1
    for paper in (blueprint, readme):
        assert "my held-back labels" not in paper and "the only labeller. " not in paper
        assert "my effect labels" not in paper


def plain_words(paper) -> str:
    return " ".join(paper.read_text(encoding="utf-8").split())
