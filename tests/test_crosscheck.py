"""The cross-check: every golden answer worked out a second way, from the card files in
plain Python, never from the database. Tested on invented cards against the proving
queries themselves, so each predicate is held to the query it stands beside."""

import ast
import itertools
import json
from pathlib import Path

import psycopg
import pytest
from conftest import FIXTURES, pack
from psycopg import sql

from topdeck import crosscheck, golden, graph
from topdeck.census import load_cards
from topdeck.crosscheck import NONE

ROOT = Path(__file__).parent.parent

# More invented cards, beside the shared ones, so the predicates meet bans, keywords,
# legal formats, a promo printed before its set, two artists and a second set. Every
# name, set and ruling here is made up.
CARD = "00000000-0000-4000-8000-0000000001{:02d}"
EXTRA_CARDS = [
    {
        "name": "Ashen Duelist",
        "layout": "normal",
        "cmc": 3.0,
        "mana_cost": "{2}{R}",
        "colors": ["R"],
        "color_identity": ["R"],
        "type_line": "Legendary Creature — Goblin Warrior",
        "keywords": ["Haste", "Flying"],
        "legalities": {"vintage": "legal", "legacy": "banned", "pauper": "banned"},
        "power": "4",
        "toughness": "2",
    },
    {
        "name": "Glass Sentry",
        "layout": "normal",
        "cmc": 2.0,
        "mana_cost": "{1}{R}",
        "colors": ["R"],
        "color_identity": ["R"],
        "type_line": "Artifact Creature — Goblin Construct",
        "keywords": ["Flying"],
        "legalities": {"vintage": "legal", "modern": "legal", "commander": "banned"},
        "power": "3",
        "toughness": "5",
    },
    {
        "name": "Tidecaller's Riddle",
        "layout": "normal",
        "cmc": 2.0,
        "mana_cost": "{1}{U}",
        "colors": ["U"],
        "color_identity": ["U"],
        "type_line": "Instant",
        "keywords": [],
        "legalities": {
            "vintage": "legal",
            "standard": "legal",
            "legacy": "banned",
            "duel": "banned",
        },
    },
    {
        "name": "Flamewing Elder",
        "layout": "normal",
        "cmc": 3.0,
        "mana_cost": "{1}{R}{G}",
        "colors": ["R", "G"],
        "color_identity": ["R", "G"],
        "type_line": "Creature — Elf Warrior",
        "keywords": ["Flying", "Trample"],
        "legalities": {"vintage": "legal", "modern": "banned", "pauper": "legal"},
        "power": "3",
        "toughness": "3",
    },
]
# (card, set, set type, set name, date, rarity, artist)
EXTRA_PRINTINGS = [
    (0, "ixx", "expansion", "Invented Ember", "2024-03-01", "rare", "Third Artist"),
    (0, "pixx", "promo", "Invented Ember Promos", "2024-02-20", "rare", "Third Artist"),
    (0, "ixx", "expansion", "Invented Ember", "2024-03-01", "mythic", "Second Artist"),
    (1, "ixx", "expansion", "Invented Ember", "2024-03-01", "common", "Third Artist"),
    (1, "inv", "expansion", "Invented Lands", "2020-01-01", "uncommon", "Invented Artist"),
    (2, "ixx", "expansion", "Invented Ember", "2024-03-01", "uncommon", "Second Artist"),
    (3, "ixx", "expansion", "Invented Ember", "2024-03-01", "common", "Third Artist"),
    (3, "inv2", "core", "Invented Core", "2023-05-05", "common", "Invented Artist"),
]
EXTRA_RULINGS = [
    (0, "wotc", "2024-03-01", "An invented ruling on an invented card."),
    (0, "wotc", "2024-03-02", "Another invented ruling."),
    (0, "scryfall", "2024-03-03", "An invented note in Scryfall's own name."),
    (3, "wotc", "2024-03-01", "One more invented ruling."),
]


def oracle_entry(number: int, card: dict) -> dict:
    return {
        "object": "card",
        "oracle_id": CARD.format(number),
        "lang": "en",
        "set": "ixx",
        "set_type": "expansion",
        "games": ["paper"],
        "digital": False,
        "oracle_text": "Invented text.",
        **card,
    }


def printing_entry(number: int, row: tuple) -> dict:
    card, code, kind, name, date, rarity, artist = row
    return {
        "object": "card",
        "id": f"10000000-0000-4000-8000-0000000001{number:02d}",
        "oracle_id": CARD.format(card),
        "set": code,
        "set_type": kind,
        "games": ["paper"],
        "digital": False,
        "layout": "normal",
        "lang": "en",
        "artist": artist,
        "released_at": date,
        "set_name": name,
        "collector_number": str(100 + number),
        "rarity": rarity,
        "illustration_id": f"20000000-0000-4000-8000-0000000001{number:02d}",
    }


def ruling_entry(row: tuple) -> dict:
    card, source, date, comment = row
    return {
        "object": "ruling",
        "oracle_id": CARD.format(card),
        "source": source,
        "published_at": date,
        "comment": comment,
    }


def extended(folder: Path, name: str, extra: list[dict]):
    """A fixture with more invented entries after its own, packed and pinned."""
    plain = folder / f"{name}.jsonl"
    lines = (FIXTURES / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()
    plain.write_text("\n".join([*lines, *map(json.dumps, extra)]) + "\n", encoding="utf-8")
    return pack(plain, folder / f"{name}.jsonl.gz")


@pytest.fixture
def richer(tmp_path):
    """The invented files with the extra cards, as (folder, oracle, printings, rulings,
    oracle tags, art tags)."""
    folder = tmp_path / "files"
    folder.mkdir()
    oracle = extended(folder, "oracle", [oracle_entry(n, c) for n, c in enumerate(EXTRA_CARDS)])
    printings = extended(
        folder, "printings", [printing_entry(n, row) for n, row in enumerate(EXTRA_PRINTINGS)]
    )
    rulings = extended(folder, "rulings", [ruling_entry(row) for row in EXTRA_RULINGS])
    tags = [
        pack(FIXTURES / f"{n}.jsonl", folder / f"{n}.jsonl.gz") for n in ("oracle_tags", "art_tags")
    ]
    return folder, oracle, printings, rulings, *tags


@pytest.fixture
def richer_graph(database_url, schema, richer):
    folder, oracle, printings_file, rulings, oracle_tags, art_tags = richer
    cards, _ = load_cards(folder, oracle, printings_file)
    printings = graph.read_printings(folder, cards, printings_file)
    sources = graph.read_sources(folder, cards, printings, (rulings, oracle_tags, art_tags))
    with psycopg.connect(database_url) as connection:
        graph.build(connection, cards, printings, schema, sources)
        connection.commit()
        yield connection, schema


@pytest.fixture(scope="module")
def library() -> golden.Library:
    return golden.load(ROOT / golden.TEMPLATES)


# ------------------------------------------------------------------ what the check covers


def test_every_template_has_a_predicate_of_its_own_or_through_its_twin(library):
    for template in library.templates:
        proving = template.twin if template.type == "none" else template.id
        assert proving in crosscheck.PREDICATES, template.id
    assert set(crosscheck.PREDICATES) == {t.id for t in library.templates if t.type != "none"}


def test_the_cross_check_never_opens_the_database():
    tree = ast.parse((ROOT / "src/topdeck/crosscheck.py").read_text())
    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert not {"psycopg", "topdeck.graph", "topdeck.golden"} & imported
    assert {"topdeck.cards", "topdeck.census"} <= imported


# ------------------------------------------------------------------ each check against its query

# The values each blank takes on the invented cards: every one the graph holds.
VALUES = {
    "colour": "SELECT code FROM colours",
    "creature_subtype": "SELECT name FROM subtypes",
    "legendary_subtype": "SELECT name FROM subtypes",
    "keyword": "SELECT name FROM keywords",
    "mana_value": "SELECT generate_series(0, 4)",
    "any_mana_value": "SELECT generate_series(0, 4)",
    "power": "SELECT generate_series(1, 5)",
    "any_power": "SELECT generate_series(1, 5)",
    "banned_format": "SELECT unnest(ARRAY['standard', 'modern', 'legacy', 'vintage', 'pauper', "
    "'commander'])",
    "legal_format": "SELECT unnest(ARRAY['standard', 'modern', 'legacy', 'vintage', 'pauper', "
    "'commander'])",
    "card_type": "SELECT name FROM types",
    "rarity": "SELECT unnest(ARRAY['common', 'uncommon', 'rare', 'mythic'])",
    "year": "SELECT DISTINCT extract(year FROM released_at)::int FROM printings",
    "set": "SELECT code FROM sets",
    "artist": "SELECT artist_id FROM artists",
    "card": "SELECT card_id FROM cards",
    "identity_card": "SELECT card_id FROM cards",
}
MOST = 400


def from_rows(template: golden.Template, rows: list[tuple]) -> dict:
    """What the query's rows say, in the record's shape, with no fairness rule applied."""
    if template.type == "best_of":
        rows, _ = golden.ranked(rows)
    if template.answer == "count":
        return {"kind": "count", "count": int(rows[0][0] or 0)}
    if template.answer == "card_text":
        return golden.answer_of("card_text", rows) or NONE
    return golden.answer_of(template.answer, rows) if rows else NONE


@pytest.mark.db
def test_each_predicate_gives_what_its_proving_query_gives_on_invented_cards(
    richer_graph, richer, library, monkeypatch
):
    connection, schema = richer_graph
    monkeypatch.setattr(golden, "LIST_MAX", 10_000)
    facts = crosscheck.read_facts(richer[0], *richer[1:4])
    answered: set[str] = set()
    with connection.cursor() as cursor:
        cursor.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
        values = {name: [row[0] for row in cursor.execute(q)] for name, q in VALUES.items()}
        for template in library.templates:
            if template.type == "none":
                continue
            slots = list(template.slots)
            every = list(itertools.product(*(values[template.slots[s]] for s in slots)))
            for combination in every[:: max(1, len(every) // MOST)]:
                filling = dict(zip(slots, combination, strict=True))
                expected = from_rows(template, cursor.execute(template.query, filling).fetchall())
                plain = {slot: golden.plain(value) for slot, value in filling.items()}
                found = crosscheck.PREDICATES[template.id](facts, plain)
                assert found == expected, (template.id, plain)
                if expected not in (NONE, {"kind": "count", "count": 0}):
                    answered.add(template.id)
    # A predicate that only ever agreed on "none" would prove little: each one must also
    # agree on at least one filling that has a real answer.
    never = {t.id for t in library.templates if t.type != "none"} - answered
    assert never == set()


# ------------------------------------------------------------------ the check names what differs


def record_of(facts: crosscheck.Facts, *questions: tuple[str, str, dict]) -> dict:
    """A small record of whole questions, each answered as the predicates answer it."""
    templates = [
        {"id": "filter-02", "type": "filter"},
        {"id": "none-02", "type": "none", "twin": "filter-02"},
        {"id": "count-04", "type": "count"},
    ]
    built = []
    for question_id, template_id, filling in questions:
        twin = "filter-02" if template_id == "none-02" else template_id
        answer = crosscheck.PREDICATES[twin](facts, filling)
        built.append(
            {
                "id": question_id,
                "template": template_id,
                "text": f"A question about {facts.artist_name.get(filling.get('artist'), 'cards')}",
                "filling": filling,
                "answer": answer,
            }
        )
    return {"templates": templates, "questions": built}


def test_the_cross_check_names_each_answer_the_card_files_do_not_give(richer):
    facts = crosscheck.read_facts(richer[0], *richer[1:4])
    goblins = {"colour": "R", "creature_subtype": "Goblin", "mana_value": 3}
    nothing = {"colour": "W", "creature_subtype": "Goblin", "mana_value": 3}
    record = record_of(
        facts,
        ("filter-02-1", "filter-02", goblins),
        ("none-02-1", "none-02", nothing),
        ("count-04-1", "count-04", {"artist": 1}),
    )
    names = [c["name"] for c in record["questions"][0]["answer"]["cards"]]
    assert names == ["Ashen Duelist", "Cinderpot Raider", "Glass Sentry"]
    assert record["questions"][1]["answer"] == NONE
    outcome = crosscheck.cross_check(facts, record)
    assert (outcome.checked, outcome.differences) == (3, [])
    assert outcome.templates == {"filter-02", "none-02", "count-04"}

    record["questions"][0]["answer"]["cards"].pop()
    record["questions"][1]["filling"] = goblins
    record["questions"][2]["text"] = "A question about someone else"
    outcome = crosscheck.cross_check(facts, record)
    assert outcome.differences == [
        "filter-02-1: the card files give Ashen Duelist, Cinderpot Raider, Glass Sentry",
        "none-02-1: the card files give Ashen Duelist, Cinderpot Raider, Glass Sentry",
        "count-04-1: its artist number names another",
    ]
    # A held-back answer is never shown, even where the card files give another.
    record["questions"][0]["split"] = "held_back"
    outcome = crosscheck.cross_check(facts, record)
    assert (
        outcome.differences[0] == "filter-02-1: held back, and the card files give another answer"
    )


def test_the_card_files_give_dates_counts_and_rulings_their_own_way(richer):
    facts = crosscheck.read_facts(richer[0], *richer[1:4])
    duelist = CARD.format(0)
    # The promo came out before its set, so the card was first printed in the promo set.
    assert facts.first[duelist] == "2024-02-20"
    assert facts.first_sets[duelist] == {"pixx"}
    # Two of its three rulings are Wizards'; Scryfall's own note is not counted.
    assert facts.official_rulings[duelist] == 2
    # Artists are numbered in the order of their names, as the graph numbers them.
    assert list(facts.artist_name.values()) == sorted(facts.artist_name.values())
    assert crosscheck.mana_value_words(3.0) == "3" and crosscheck.mana_value_words(0.5) == "0.5"
    assert crosscheck.whole("*") is None and crosscheck.whole("-1") == -1


# ------------------------------------------------------------------ the command


def small_predicates(monkeypatch, wrong: bool = False) -> None:
    """A predicate for the invented Filter template, and through it its None twin."""

    def filter_t(facts, f):
        if wrong:
            return NONE
        return crosscheck.cards_answer(
            facts,
            crosscheck.each(
                facts,
                lambda c: (
                    crosscheck.creature(c, colour=f["colour"]) and c.mana_value <= f["mana_value"]
                ),
            ),
        )

    monkeypatch.setattr(crosscheck, "PREDICATES", {"filter-t": filter_t})


@pytest.mark.db
def test_the_command_cross_checks_both_halves_and_records_how_many(
    database_url, invented_graph, card_files, source_files, tmp_path, capsys, monkeypatch
):
    from test_golden import SMALL, SMALL_DOMAINS

    from topdeck.cli import build_golden

    _, schema, _ = invented_graph
    folder = tmp_path / "templates"
    folder.mkdir()
    (folder / "small.toml").write_text(SMALL)
    monkeypatch.setattr(golden, "TEMPLATES_PER_TYPE", 1)
    monkeypatch.setattr(golden, "FILLINGS", 1)
    monkeypatch.setattr(golden, "DOMAINS", dict(SMALL_DOMAINS))
    small_predicates(monkeypatch)
    results = tmp_path / "golden.json"
    arguments = {
        "url": database_url,
        "schema": schema,
        "folder": folder,
        "sealed_file": tmp_path / "sealed" / "held-back.json",
        "data": card_files[0],
        "files": (card_files[1], card_files[2], source_files[0]),
    }

    assert build_golden(results, True, **arguments) == 0
    out = capsys.readouterr().out
    # With one template of each type, every question is held back, and still checked.
    assert "Worked out 2 of the 6 true answers again, from 2 templates" in out
    assert json.loads(results.read_text())["cross_checked"] == {"questions": 2, "templates": 2}

    assert build_golden(results, False, cross_check=True, **arguments) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "All 2 true answers worked out again straight from the card files, "
        "without the database, match the build."
    )

    small_predicates(monkeypatch, wrong=True)
    assert build_golden(results, False, cross_check=True, **arguments) == 1
    out = capsys.readouterr().out
    # The question is held back, so where it differs is said without its answer.
    assert "  - filter-t-1: held back, and the card files give another answer" in out
    assert "no answer" not in out
    assert out.strip().splitlines()[-1] == (
        "1 of the 2 true answers worked out again straight from the card files "
        "do not match the build."
    )
    assert build_golden(results, True, **arguments) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "Nothing was recorded: the card files give other true answers."
    )


@pytest.mark.db
def test_the_cross_check_says_plainly_when_the_card_files_are_missing(
    database_url, invented_graph, tmp_path, capsys, monkeypatch
):
    from test_golden import SMALL, SMALL_DOMAINS

    from topdeck.cli import build_golden

    _, schema, _ = invented_graph
    folder = tmp_path / "templates"
    folder.mkdir()
    (folder / "small.toml").write_text(SMALL)
    monkeypatch.setattr(golden, "TEMPLATES_PER_TYPE", 1)
    monkeypatch.setattr(golden, "FILLINGS", 1)
    monkeypatch.setattr(golden, "DOMAINS", dict(SMALL_DOMAINS))
    code = build_golden(
        tmp_path / "golden.json",
        False,
        url=database_url,
        schema=schema,
        folder=folder,
        cross_check=True,
        data=tmp_path / "nowhere",
    )
    assert code == 1
    last = capsys.readouterr().out.strip().splitlines()[-1]
    assert last.startswith("Nothing was worked out again: ")
    assert last.endswith("Fetch the files with: uv run topdeck cards fetch --yes")
