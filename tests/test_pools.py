"""The pools of my 108, made ready to mark: question 96's pool decided by the
Comprehensive Rules, a sheet to mark for each pool, and my marks read back. Tested on
invented rules, invented cards and invented pools, so no real rules text or card text sits
in the tests, and on the real rules where their pinned file is here."""

import ast
import hashlib
import io
import json
import re
import shutil
import string
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import pack, written_texts

from topdeck import chosen, comprules, crosscheck, pools
from topdeck.cli import (
    check_pool_marks,
    decide_by_the_rules,
    fetch_rules,
    main,
    score_pools,
    write_sheets,
)
from topdeck.snapshot import ALL_FILES, COMPREHENSIVE_RULES, DATA_DIR, BulkFile, fingerprint

ROOT = Path(__file__).parent.parent
REAL_RULES = ROOT / DATA_DIR / COMPREHENSIVE_RULES.filename

# Invented rules, laid out as the real file is: a byte-order mark, Windows line ends, the
# contents with a Glossary line, the rules, then the Glossary and the credits, which are
# laid out in blocks as the Glossary is but are no part of it. Every word is mine; none is
# the rules' own.
INVENTED_RULES = "\r\n".join(
    [
        "\ufeffInvented Rules for the Tests",
        "",
        "Contents",
        "1. Ideas",
        "7. More Rules",
        "Glossary",
        "Credits",
        "",
        "207. Words in Italics",
        "",
        "207.2c An invented ability word opens some invented abilities. Ability words are "
        "a test. The ability words are grove call, giant’s call, and tidemark.",
        "",
        "503. An Invented Step",
        "",
        "503.1. Upkeep is named here, and here alone.",
        "",
        "701. Keyword Actions",
        "",
        "701.1. This opening is called Clash and is no title.",
        "",
        "701.2. Whirl",
        "",
        "701.2a To whirl a thing is to spin it.",
        "",
        "701.3. Hex",
        "",
        "701.3a To hex is to curse a thing.",
        "",
        "702. Keyword Abilities",
        "",
        "702.1. Another opening.",
        "",
        "702.2. Cycling",
        "",
        "702.2a Cycling is an invented ability here.",
        "",
        "702.2b Stockwise is an invented word near cycling.",
        "",
        "702.3. Tidewalk",
        "",
        "702.3a Tidewalk is an invented evasion.",
        "",
        "702.3b Nonbasic tidewalk is a kind of tidewalk.",
        "",
        "Example: A Lantern Moth has tidewalk.",
        "",
        "702.4. Partner",
        "",
        "702.4c Two partners may be Friends who pair.",
        "",
        "Glossary",
        "",
        "Full Crew",
        "An invented term. A crewmate is not a headword.",
        "",
        "Moonlit Tide (Obsolete)",
        "An invented term no longer used.",
        "",
        "Nonbasic Tidewalk",
        "See rule 702.3b.",
        "",
        "Thornstep",
        "An invented term with no rule of its own.",
        "",
        "Ward, Warden",
        "Two invented terms under one headword.",
        "",
        "Whirl",
        "See rule 701.2.",
        "",
        "Credits",
        "",
        "Invented by the tests.",
        "",
        "Lantern Moth",
        "Drawn by an invented artist.",
        "",
    ]
)

# Each invented name, and what the invented rules make of it, worked out by hand.
BY_HAND = {
    # A title, matched in lower case, with curly apostrophes made straight.
    "Whirl": {"tier": comprules.RIGHT, "rule": "701.2"},
    "TIDEWALK": {"tier": comprules.RIGHT, "rule": "702.3"},
    "Giant's Call": {"tier": comprules.RIGHT, "rule": "207.2c"},
    "Grove Call": {"tier": comprules.RIGHT, "rule": "207.2c"},
    "Tidemark": {"tier": comprules.RIGHT, "rule": "207.2c"},
    # A title in the name as a whole word, even one of 3 letters.
    "Old Hex": {"why": [{"why": "holds", "title": "hex", "rule": "701.3"}]},
    # A title of 4 letters or more glued to the start or the end of one of its words, a
    # hyphen included.
    "Stormcycling": {"why": [{"why": "glued", "title": "cycling", "rule": "702.2"}]},
    "Whirlwind": {"why": [{"why": "glued", "title": "whirl", "rule": "701.2"}]},
    "Whirl-Dancer": {"why": [{"why": "glued", "title": "whirl", "rule": "701.2"}]},
    "Fast Whirling": {"why": [{"why": "glued", "title": "whirl", "rule": "701.2"}]},
    # Named in a numbered line of rule 701 or 702: a subrule, or an opening that is no
    # title of its own.
    "Friends": {"why": [{"why": "named in", "rule": "702.4c"}]},
    "Clash": {"why": [{"why": "named in", "rule": "701.1"}]},
    # A Glossary headword: one of the terms a headword names, without "(Obsolete)".
    "Full Crew": {"why": [{"why": "glossary"}]},
    "Warden": {"why": [{"why": "glossary"}]},
    "Moonlit Tide": {"why": [{"why": "glossary"}]},
    # A whole word or phrase inside a longer headword.
    "Crew": {"why": [{"why": "in a headword", "headword": "full crew"}]},
    # Every reason that applies is kept, in the order a sheet says them.
    "Nonbasic tidewalk": {
        "why": [
            {"why": "holds", "title": "tidewalk", "rule": "702.3"},
            {"why": "named in", "rule": "702.3b"},
            {"why": "glossary"},
        ]
    },
    # A 3-letter title is no whole word beside a hyphen, and too short to glue.
    "Hex-Ward": {"tier": comprules.WRONG},
    "Hexcraft": {"tier": comprules.WRONG},
    # Named only in a rule outside 701 and 702, in an example or the credits, or below a
    # headword.
    "Upkeep": {"tier": comprules.WRONG},
    "Lantern Moth": {"tier": comprules.WRONG},
    "Crewmate": {"tier": comprules.WRONG},
}


def by_hand(name: str) -> dict:
    said = BY_HAND[name]
    if "why" in said:
        return {"name": name, "tier": comprules.MINE, "reasons": said["why"]}
    return {"name": name, **said}


@pytest.fixture
def invented_rules(tmp_path) -> tuple[Path, BulkFile]:
    """The invented rules in a folder of their own, pinned as the real ones are."""
    folder = tmp_path / "rules"
    folder.mkdir()
    path = folder / "Invented Rules 20260101.txt"
    path.write_bytes(INVENTED_RULES.encode("utf-8"))
    pinned = replace(
        COMPREHENSIVE_RULES,
        filename=path.name,
        url="https://example.invalid/Invented%20Rules%2020260101.txt",
        packed_bytes=path.stat().st_size,
        sha256=fingerprint(path),
        snapshot="2026-01-01",
    )
    return folder, pinned


# ------------------------------------------------------------------ the pin and the fetch


def test_the_rules_are_pinned_like_the_card_files():
    pin = COMPREHENSIVE_RULES
    assert (pin.name, pin.snapshot, pin.packed_bytes) == (
        "Comprehensive Rules",
        "2026-11-06",
        985_613,
    )
    assert pin.sha256 == "524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829"
    assert pin.filename == "MagicCompRules 20261106.txt"
    assert pin.url == "https://media.wizards.com/2026/downloads/MagicCompRules%2020261106.txt"
    assert pin.url.endswith(pin.filename.replace(" ", "%20"))
    assert pin not in ALL_FILES, "Scryfall's files are fetched apart from the rules"


def test_the_fetch_says_what_it_costs_and_waits_for_a_yes(tmp_path, capsys):
    assert main(["rules", "fetch", "--data", str(tmp_path)]) == 0
    said = capsys.readouterr().out
    assert "1.0 MB (985,613 bytes)  effective 2026-11-06  MagicCompRules 20261106.txt" in said
    assert said.strip().splitlines()[-1] == (
        "Nothing was downloaded. Run it again with --yes to fetch them."
    )
    assert list(tmp_path.iterdir()) == []


def test_the_fetch_downloads_and_verifies_with_a_yes(invented_rules, tmp_path, capsys):
    folder, pinned = invented_rules
    asked = []

    def fake_open(request):
        asked.append(request)
        return io.BytesIO((folder / pinned.filename).read_bytes())

    target = tmp_path / "data"
    assert fetch_rules(target, agreed=True, file=pinned, open_url=fake_open) == 0
    assert asked[0].full_url == pinned.url
    assert fingerprint(target / pinned.filename) == pinned.sha256
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        f"The pinned Comprehensive Rules are in {target}/ and match their fingerprint."
    )
    assert fetch_rules(target, agreed=False, file=pinned) == 0
    assert "already here; nothing to download" in capsys.readouterr().out


def test_the_fetch_keeps_nothing_that_is_not_the_pinned_file(invented_rules, tmp_path, capsys):
    _, pinned = invented_rules
    target = tmp_path / "data"
    code = fetch_rules(target, True, pinned, open_url=lambda request: io.BytesIO(b"other rules"))
    assert code == 1
    said = capsys.readouterr().out
    assert "Could not fetch the Comprehensive Rules" in said and "is not the pinned" in said
    assert said.strip().splitlines()[-1].endswith("so this pinned file may be gone.")
    assert list(target.iterdir()) == []


def test_a_missing_or_wrong_rules_file_is_named_plainly(invented_rules, tmp_path, capsys):
    folder, pinned = invented_rules
    record = tmp_path / "chosen.json"
    record.write_text(json.dumps(invented_record()))
    arguments = {"chosen_results": record, "file": pinned}
    assert decide_by_the_rules(tmp_path / "r.json", False, data=tmp_path, **arguments) == 1
    assert capsys.readouterr().out.strip() == (
        f"The Comprehensive Rules aren't in {tmp_path}/. Fetch them with: topdeck rules fetch --yes"
    )
    (folder / pinned.filename).write_text("Rules someone changed.")
    assert decide_by_the_rules(tmp_path / "r.json", False, data=folder, **arguments) == 1
    said = capsys.readouterr().out.strip().splitlines()
    assert said[0].startswith(f"{pinned.filename} is not the pinned Comprehensive Rules file of ")
    assert said[1:] == [
        f"The local copy of the Comprehensive Rules at {folder / pinned.filename} differs from "
        "the pin. Delete it and fetch it again with: topdeck rules fetch --yes"
    ]


def test_a_damaged_local_copy_is_named_with_what_to_do_not_blamed_on_wizards(
    invented_rules, capsys
):
    folder, pinned = invented_rules
    path = folder / pinned.filename
    path.write_text("Rules someone changed.")

    def no_download(request):
        raise AssertionError("a damaged copy is named, not downloaded over")

    assert fetch_rules(folder, agreed=True, file=pinned, open_url=no_download) == 1
    said = capsys.readouterr().out.strip().splitlines()
    assert said[-2].startswith(f"{pinned.filename} is not the pinned Comprehensive Rules file of ")
    assert said[-1] == (
        f"The local copy of the Comprehensive Rules at {path} differs from the pin. Delete it "
        "and fetch it again with: topdeck rules fetch --yes"
    )
    assert "Wizards" not in "\n".join(said[-2:])
    assert path.read_text() == "Rules someone changed."


# ------------------------------------------------------------------ what the rules decide


def test_the_invented_rules_are_read_as_the_rules_are_laid_out(invented_rules):
    folder, pinned = invented_rules
    rules = comprules.read(folder / pinned.filename)
    assert rules.counts() == {"keyword actions": 2, "keyword abilities": 3, "ability words": 3}
    assert [(t.name, t.rule) for t in rules.titles] == [
        ("whirl", "701.2"),
        ("hex", "701.3"),
        ("cycling", "702.2"),
        ("tidewalk", "702.3"),
        ("partner", "702.4"),
        ("grove call", "207.2c"),
        ("giant's call", "207.2c"),
        ("tidemark", "207.2c"),
    ]
    assert [number for number, _ in rules.lines][:3] == ["701.1", "701.2", "701.2a"]


def test_the_glossary_ends_at_the_credits_and_each_headword_names_its_terms(invented_rules):
    """A headword naming two terms gives both, "(Obsolete)" is no part of a term, and the
    credits, laid out in blocks as the Glossary is, give none. Both readings agree."""
    folder, pinned = invented_rules
    terms = {"full crew", "moonlit tide", "nonbasic tidewalk", "thornstep", "ward", "warden"}
    terms.add("whirl")
    assert comprules.read(folder / pinned.filename).headwords == terms
    assert crosscheck.read_rules_again(folder / pinned.filename)[2] == terms


def test_rules_with_no_credits_after_the_glossary_are_refused(tmp_path):
    path = tmp_path / "rules.txt"
    path.write_text(INVENTED_RULES.replace("\r\nCredits\r\n\r\nInvented", "\r\nInvented"))
    with pytest.raises(ValueError, match="has no Credits after its Glossary"):
        comprules.read(path)
    with pytest.raises(ValueError, match="has no Credits line after its Glossary"):
        crosscheck.read_rules_again(path)


def test_each_name_falls_in_the_tier_worked_out_by_hand(invented_rules):
    folder, pinned = invented_rules
    rules = comprules.read(folder / pinned.filename)
    names = list(BY_HAND)
    assert comprules.tiers(names, rules) == [by_hand(name) for name in names]


def test_every_reason_and_every_tier_is_exercised():
    tiers = {comprules.RIGHT, comprules.WRONG} & {s.get("tier") for s in BY_HAND.values()}
    reasons = {r["why"] for said in BY_HAND.values() for r in said.get("why", [])}
    assert tiers == {comprules.RIGHT, comprules.WRONG}
    assert reasons == set(comprules.REASONS)
    rules = {s.get("rule") for s in BY_HAND.values()}
    assert {"701.2", "702.3", "207.2c"} <= rules


def test_the_reasons_read_plainly_on_a_sheet():
    said = [comprules.said(reason) for reason in BY_HAND["Nonbasic tidewalk"]["why"]]
    assert said == ["holds 'tidewalk' (702.3)", "named in rule 702.3b", "a Glossary headword"]
    assert comprules.said(BY_HAND["Stormcycling"]["why"][0]) == "glued to 'cycling' (702.2)"
    assert comprules.said(BY_HAND["Crew"]["why"][0]) == "in the Glossary headword 'full crew'"


def test_rules_with_no_glossary_after_the_contents_are_refused(tmp_path):
    path = tmp_path / "rules.txt"
    path.write_text(INVENTED_RULES.replace("\r\nGlossary\r\n\r\nFull Crew", "\r\n\r\nFull Crew"))
    with pytest.raises(ValueError, match="has no Glossary after its contents"):
        comprules.read(path)


# ------------------------------------------------------------------ the second reading


def test_the_rules_read_a_second_way_decide_each_name_the_same(invented_rules):
    folder, pinned = invented_rules
    path = folder / pinned.filename
    found = {"names": comprules.tiers(list(BY_HAND), comprules.read(path))}
    outcome = crosscheck.cross_check_rules(path, found)
    assert (outcome.checked, outcome.differences) == (len(BY_HAND), [])
    assert crosscheck.rule_tiers_again(path, list(BY_HAND)) == found["names"]


def test_a_name_the_second_reading_decides_otherwise_is_named(invented_rules):
    folder, pinned = invented_rules
    path = folder / pinned.filename
    names = comprules.tiers(list(BY_HAND), comprules.read(path))
    names[0] = {"name": "Whirl", "tier": comprules.WRONG}
    names[5] = {**names[5], "reasons": [{"why": "glossary"}]}
    outcome = crosscheck.cross_check_rules(path, {"names": names})
    assert outcome.differences == [
        "Whirl: right by the rules as written the second time, wrong by the rules as written first",
        "Old Hex: mine to mark both ways, but for other reasons",
    ]


def test_the_second_reading_is_written_apart_from_the_first():
    """The second reading reads the file with string methods, not the first reading's
    patterns, and calls nothing of topdeck.comprules."""
    code = (ROOT / "src/topdeck/crosscheck.py").read_text()
    imported = {
        alias.name
        for node in ast.walk(ast.parse(code))
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in node.names
    }
    assert "comprules" not in imported and "topdeck.comprules" not in imported
    second = code.split("-- the Comprehensive Rules\n", 1)[1]
    assert "re." not in second


# ------------------------------------------------------------------ the command and its record


def invented_record(names: list[str] | None = None) -> dict:
    """A record of my 108 holding question 96's pool, of invented names."""
    pool = sorted(names if names is not None else BY_HAND)
    return {
        "snapshot": "2026-11-21",
        "questions": [
            {
                "number": 96,
                "text": "Which mechanics have only ever appeared on one single card?",
                "method": "pooled",
                "answer_form": "values",
                "rule": "Right: an invented rule.",
                "query_sha256": "0" * 64,
                "pool": pool,
                "pool_size": len(pool),
            }
        ],
    }


def test_the_command_writes_the_record_then_checks_it(invented_rules, tmp_path, capsys):
    folder, pinned = invented_rules
    chosen_results = tmp_path / "chosen.json"
    chosen_results.write_text(json.dumps(invented_record()))
    results = tmp_path / "pool_rules.json"
    arguments = {"data": folder, "chosen_results": chosen_results, "file": pinned}
    assert decide_by_the_rules(results, True, **arguments) == 0
    said = capsys.readouterr().out.strip().splitlines()
    assert said[0] == (
        "The Comprehensive Rules of 2026-01-01 list 2 keyword actions, 3 keyword abilities and "
        "3 ability words."
    )
    assert said[-1] == f"Recorded in {results}."
    assert decide_by_the_rules(results, False, **arguments) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        f"Every name matches {results}: 5 right by the rules, 12 mine to mark and 5 wrong by "
        "the rules."
    )
    assert decide_by_the_rules(results, False, cross_check=True, **arguments) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "All 22 names, decided again by the same rules written a second time, fall in the "
        "same tier for the same reasons."
    )
    record = json.loads(results.read_text())
    assert record["rules"] == {
        "name": "Comprehensive Rules",
        "file": pinned.filename,
        "effective": "2026-01-01",
        "bytes": pinned.packed_bytes,
        "sha256": pinned.sha256,
    }
    assert record["pool"] == {"size": 22, "query_sha256": "0" * 64}
    assert record["cross_checked"] == 22
    whirl = next(entry for entry in record["names"] if entry["name"] == "Whirl")
    whirl["tier"] = comprules.WRONG
    results.write_text(json.dumps(record))
    assert decide_by_the_rules(results, False, **arguments) == 1
    said = capsys.readouterr().out
    assert "Whirl: right by the rules now, wrong by the rules in the record" in said
    assert said.strip().splitlines()[-1] == f"What the rules decide does not match {results}."


def test_a_pool_that_changed_since_the_record_is_named(invented_rules, tmp_path, capsys):
    folder, pinned = invented_rules
    chosen_results = tmp_path / "chosen.json"
    chosen_results.write_text(json.dumps(invented_record()))
    results = tmp_path / "pool_rules.json"
    arguments = {"data": folder, "chosen_results": chosen_results, "file": pinned}
    decide_by_the_rules(results, True, **arguments)
    chosen_results.write_text(json.dumps(invented_record([*BY_HAND, "Spin Cycle"])))
    capsys.readouterr()
    assert decide_by_the_rules(results, False, **arguments) == 1
    said = capsys.readouterr().out
    assert "Spin Cycle: not in the record" in said and "pool: differs from the record" in said


def test_the_record_holds_rule_numbers_and_names_only(root):
    """No rules text: each entry is a name of the pool with its tier, and its rule number
    or its reasons, each a title or headword of a few words, a rule number or nothing
    more."""
    record = json.loads((root / "results/pool_rules.json").read_text())
    pool = comprules.pool_of(json.loads((root / "results/chosen.json").read_text()))
    assert [entry["name"] for entry in record["names"]] == pool["pool"]
    assert record["pool"] == {"size": pool["pool_size"], "query_sha256": pool["query_sha256"]}
    assert set(record) == {"question", "rules", "pool", "titles", "tiers", "names", "cross_checked"}
    number = re.compile(r"\d{3}\.\d+[a-z]?")
    for entry in record["names"]:
        assert set(entry) <= {"name", "tier", "rule", "reasons"}
        assert entry["tier"] in comprules.TIERS
        assert ("rule" in entry) == (entry["tier"] == comprules.RIGHT)
        assert ("reasons" in entry) == (entry["tier"] == comprules.MINE)
        if "rule" in entry:
            assert number.fullmatch(entry["rule"])
        for reason in entry.get("reasons", []):
            assert set(reason) <= {"why", "title", "rule", "headword"}
            assert reason["why"] in comprules.REASONS
            assert number.fullmatch(reason.get("rule", "701.1"))
            assert len(reason.get("title", "").split()) <= 6
            assert len(reason.get("headword", "").split()) <= 6
    assert comprules.tally(record["names"]) == record["tiers"]
    assert record["cross_checked"] == len(record["names"])


# ------------------------------------------------------------------ on the real rules

real = pytest.mark.skipif(
    not REAL_RULES.is_file(),
    reason=f"the pinned rules are not in {DATA_DIR}/; fetch them with: topdeck rules fetch --yes",
)


@real
def test_the_real_rules_decide_question_96_as_recorded(root):
    record = json.loads((root / "results/pool_rules.json").read_text())
    rules = comprules.read(REAL_RULES)
    assert (
        rules.counts()
        == record["titles"]
        == {
            "keyword actions": 71,
            "keyword abilities": 195,
            "ability words": 66,
        }
    )
    pool = comprules.pool_of(json.loads((root / "results/chosen.json").read_text()))
    found = comprules.record(comprules.tiers(pool["pool"], rules), rules, pool, COMPREHENSIVE_RULES)
    assert comprules.differences(found, record) == []
    right = {entry["name"]: entry["rule"] for entry in found["names"] if "rule" in entry}
    assert right == {
        "Assemble": "701.45",
        "Aura Swap": "702.65",
        "Decayed": "702.147",
        "Transfigure": "702.71",
    }
    mine = {e["name"]: e["reasons"] for e in found["names"] if e["tier"] == comprules.MINE}
    assert len(mine) == 59
    assert {"Commander ninjutsu", "Double agenda", "Slivercycling", "Halflingcycling"} <= set(mine)
    assert {"Nonbasic landwalk", "Full Party", "Friends", "Ability", "Attack", "No"} <= set(mine)
    assert {"Abandon Ship", "Warp Blast"} <= set(mine)
    # Glued to one of the name's words, not only to the name's start or end.
    assert mine["Fast Healing"] == [{"why": "glued", "title": "heal", "rule": "701.69"}]
    assert mine["Remain Fused"] == [{"why": "glued", "title": "fuse", "rule": "702.102"}]
    # One of the terms a headword names, as "Protect, Protector" names two.
    assert mine["Protector"] == [{"why": "glossary"}]
    # A whole word inside a longer headword.
    assert mine["Stun"] == [{"why": "in a headword", "headword": "stun counter"}]
    assert mine["Tax"] == [{"why": "in a headword", "headword": "commander tax"}]
    assert mine["Chaos"] == [{"why": "in a headword", "headword": "chaos ability"}]


@real
def test_the_real_rules_read_a_second_way_decide_all_516_the_same(root):
    record = json.loads((root / "results/pool_rules.json").read_text())
    outcome = crosscheck.cross_check_rules(REAL_RULES, record)
    assert (outcome.checked, outcome.differences) == (516, [])


RUN = 8
# Runs of 8 words the repo may share with the rules, each with why the repo holds it: a plain
# phrase of the game that any player writes, or card names in a row.
SHARED_PHRASES = {
    "can't be the target of spells or abilities": (
        "question 31's how says its query looks for these words on cards: hexproof as cards "
        "print it in other words"
    ),
    "Ali Baba, Ali from Cairo, Army of Allah": (
        "three card names from a contender's answer, side by side on the page of wrong answers; "
        "rule 206.3a lists the names of the Arabian Nights set in the same order"
    ),
}


def words_of(text: str) -> list[str]:
    """A text's words as compared: in lower case, with curly apostrophes and quotes made
    straight, and the punctuation at either end of a word dropped."""
    straight = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"'})
    found = (word.strip(string.punctuation) for word in text.translate(straight).lower().split())
    return [word for word in found if word]


def runs_of(text: str) -> set[tuple[str, ...]]:
    """Every run of 8 words in a text."""
    words = words_of(text)
    return {tuple(words[at : at + RUN]) for at in range(len(words) - RUN + 1)}


def as_written(text: str) -> str:
    """A file's text with what JSON escapes written out: quotes, line ends and \\uXXXX."""
    text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda found: chr(int(found[1], 16)), text)
    return text.replace('\\"', '"').replace("\\n", " ")


def test_the_shared_phrases_are_runs_of_8_words_each_with_its_reason():
    for phrase, why in SHARED_PHRASES.items():
        assert len(words_of(phrase)) == RUN, phrase
        assert why.strip(), phrase


def test_a_shared_run_of_8_words_is_caught():
    """The check below, on invented text: a run of 8 words is caught wherever it sits in a
    longer line, whatever its case and punctuation, and as JSON escapes it; 7 are not."""
    rule = "702.9a An invented rule says that the moth flies over every wall at night."
    held = runs_of(as_written('{"how": "The Moth FLIES over every \\u201cwall,\\u201d at night."}'))
    assert runs_of(rule) & held == {tuple("the moth flies over every wall at night".split())}
    assert runs_of(rule) & runs_of("So the moth flies over every wall at dawn.") == set()


@real
def test_no_run_of_8_words_of_the_rules_is_in_the_repo(root):
    """The rules' text never enters the repo. No run of 8 words of any line of the pinned
    rules, a numbered rule, an example or a Glossary line, is in any file of the repo, as
    written or as JSON escapes it, but for the few let through above and the contenders' kept
    replies."""
    held, elsewhere = set(), set()
    for path, text in written_texts(root):
        runs = runs_of(text) | runs_of(as_written(text))
        held |= runs
        if path.name != Path(__file__).name:  # the list itself holds its phrases
            elsewhere |= runs
    lines = REAL_RULES.read_text(encoding="utf-8-sig").splitlines()
    own = [re.sub(r"^\d{3}(\.\d+[a-z]*)?\.? ", "", line.strip()) for line in lines]
    assert sum(len(words_of(line)) >= RUN for line in own) > 3900
    allowed = {tuple(words_of(phrase)) for phrase in SHARED_PHRASES}
    shared = set().union(*(runs_of(line) & held for line in own))
    assert sorted(" ".join(run) for run in shared - allowed) == []
    assert allowed <= shared & elsewhere, "a phrase no longer shared comes off the list"


# ------------------------------------------------------------------ the sheets, on invented pools


def card(number: int, name: str, text: str, **more) -> dict:
    """An invented card, in the shape of Scryfall's Oracle entries."""
    return {
        "object": "card",
        "oracle_id": f"00000000-0000-4000-9000-{number:012d}",
        "name": name,
        "layout": "normal",
        "set": "inv",
        "set_type": "expansion",
        "games": ["paper"],
        "digital": False,
        "mana_cost": "{1}{G}",
        "cmc": 2.0,
        "type_line": "Creature — Faerie",
        "oracle_text": text,
        "keywords": [],
        "legalities": {"vintage": "legal"},
        **more,
    }


INVENTED_CARDS = [
    card(1, "Pantry Sprite", "Flying\nWhen this creature enters, create a Food token."),
    card(
        2,
        "Gilded Prospector",
        "Whenever this creature attacks, create a Treasure token.\nPay {1} | {2}: Scry 1.",
        mana_cost="{2}{R}",
        cmc=3.0,
        type_line="Creature — Dwarf",
    ),
    card(
        3,
        "Bramble // Bloom",
        None,
        layout="split",
        mana_cost="{G} // {1}{G}",
        cmc=3.0,
        type_line="Instant // Sorcery",
        keywords=["Thornstep"],
        card_faces=[
            {
                "name": "Bramble",
                "mana_cost": "{G}",
                "type_line": "Instant",
                "oracle_text": "Counter target spell.",
            },
            {
                "name": "Bloom",
                "mana_cost": "{1}{G}",
                "type_line": "Sorcery",
                "oracle_text": "Create a Food token.",
            },
        ],
    ),
    card(4, "Larder Keeper", "Food tokens you control have shroud.", keywords=["Stockwise"]),
    card(5, "Food Token", "Sacrifice this token: Gain 3 life.", layout="token"),
]


def invented_cards(folder: Path, cards: list[dict] | None = None) -> tuple[BulkFile, BulkFile]:
    """The invented cards, or others given, and one paper printing of each, packed and
    pinned."""
    raw = folder / "raw"
    raw.mkdir(parents=True)
    entries = []
    for entry in INVENTED_CARDS if cards is None else cards:
        entry = {key: value for key, value in entry.items() if value is not None}
        entries.append(entry)
    (raw / "oracle.jsonl").write_text("\n".join(json.dumps(e) for e in entries) + "\n")
    printings = [
        {**entry, "id": f"10000000-0000-4000-9000-{n:012d}", "collector_number": str(n)}
        for n, entry in enumerate(entries, start=1)
    ]
    (raw / "printings.jsonl").write_text("\n".join(json.dumps(p) for p in printings) + "\n")
    return (
        pack(raw / "oracle.jsonl", folder / "oracle.jsonl.gz"),
        pack(raw / "printings.jsonl", folder / "printings.jsonl.gz"),
    )


def card_id(number: int) -> str:
    return f"00000000-0000-4000-9000-{number:012d}"


def item(name: str) -> dict:
    """An invented card as a pool and the record of marks hold it: its id and name."""
    (number,) = [n for n, entry in enumerate(INVENTED_CARDS, start=1) if entry["name"] == name]
    return {"id": card_id(number), "name": name}


INVENTED_SCORING = """
[[question]]
number = 3
text = "Are there any green cards that counter a spell?"
method = "pooled"
how = "An invented pool."
answer = "cards"
rule = "Right: an invented rule for cards."
pool = "SELECT 1"

[[question]]
number = 6
text = "What is the cheapest invented card that does the thing?"
method = "pooled"
how = "An invented pool, keyed by the lowest mana value."
answer = "cards"
rule = "Right: an invented rule for cards. The key is the right cards with the lowest mana value."
key_keeps = "lowest mana value"
pool = "SELECT 1"

[[question]]
number = 17
text = "Is there a card nobody pooled?"
method = "pooled"
how = "An empty invented pool."
answer = "cards"
rule = "Right: nothing is."
pool = "SELECT 1"

[[question]]
number = 70
text = "What kinds of tokens aren't creatures?"
method = "pooled"
how = "An invented pool of token kinds."
answer = "values"
rule = "Right: the word names a token that is no creature."
pool = "SELECT 1"

[[question]]
number = 96
text = "Which mechanics have only ever appeared on one single card?"
method = "pooled"
how = "An invented pool of names."
answer = "values"
rule = "Right: the rules list it."
pool = "SELECT 1"
"""


@pytest.fixture
def invented_pools(tmp_path, invented_rules) -> dict:
    """Invented pools of every kind, their records, the scoring they are written in and the
    card files they read: a pool of cards, one keyed by the lowest mana value, an empty one,
    one of token kinds, and question 96's names, decided by the invented rules: one right,
    two wrong and two they can't place. The rules sit apart from the card files, so a score
    reads them only when a test puts them beside the cards."""
    oracle, printings = invented_cards(tmp_path)
    scoring_file = tmp_path / "scoring.toml"
    scoring_file.write_text(INVENTED_SCORING)
    scoring = chosen.load(scoring_file)

    def pooled(number, form, pool):
        entry = scoring.by_number()[number]
        question = {
            "number": number,
            "text": entry.text,
            "method": "pooled",
            "answer_form": form,
            "rule": entry.rule,
            "query_sha256": f"{number:02d}" * 32,
            "pool": pool,
            "pool_size": len(pool),
        }
        if entry.key_keeps:
            question["key_keeps"] = entry.key_keeps
        return question

    bramble = {"id": card_id(3), "name": "Bramble // Bloom"}
    gilded = {"id": card_id(2), "name": "Gilded Prospector"}
    larder = {"id": card_id(4), "name": "Larder Keeper"}
    pantry = {"id": card_id(1), "name": "Pantry Sprite"}
    names = ["Hex-Ward", "Hexcraft", "Stockwise", "Thornstep", "Whirl"]
    chosen_record = {
        "snapshot": "2026-11-21",
        "questions": [
            pooled(3, "cards", [bramble, gilded, pantry]),
            pooled(6, "cards", [bramble, gilded, larder, pantry]),
            pooled(17, "cards", []),
            pooled(70, "values", ["Food", "Treasure"]),
            pooled(96, "values", names),
        ],
    }
    folder, pinned = invented_rules
    rules = comprules.read(folder / pinned.filename)
    pool = comprules.pool_of(chosen_record)
    rules_record = comprules.record(comprules.tiers(names, rules), rules, pool, pinned)
    rules_record["cross_checked"] = len(names)
    paths = {"chosen": tmp_path / "chosen.json", "rules": tmp_path / "pool_rules.json"}
    paths["chosen"].write_text(json.dumps(chosen_record))
    paths["rules"].write_text(json.dumps(rules_record))
    return {
        "folder": tmp_path / "marking",
        "data": tmp_path,
        "files": (oracle, printings),
        "rules": folder / pinned.filename,
        "pinned": pinned,
        "scoring": scoring_file,
        "chosen_record": chosen_record,
        "rules_record": rules_record,
        "arguments": {"chosen_results": paths["chosen"], "rules_results": paths["rules"]},
    }


def written(invented_pools) -> int:
    return write_sheets(
        invented_pools["folder"],
        invented_pools["data"],
        scoring_file=invented_pools["scoring"],
        files=invented_pools["files"],
        **invented_pools["arguments"],
    )


def test_a_sheet_is_written_for_each_pool_that_holds_anything(invented_pools, capsys):
    assert written(invented_pools) == 0
    folder = invented_pools["folder"]
    assert sorted(path.name for path in folder.iterdir()) == [
        "pool-003.md",
        "pool-006.md",
        "pool-070.md",
        "pool-096.md",
    ]
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        f"Wrote 4 sheets to mark in {folder}/: 11 rows, each mark blank."
    )


def test_a_sheet_opens_with_its_question_its_form_its_rule_and_how_to_mark(invented_pools):
    """Under its title, a sheet holds its fingerprint line: a SHA-256 of the fingerprints of
    its question text, answer form and rule that the record of marks keeps, as the record
    of my 108 holds them, and of the snapshot of the card files its rows are read from."""
    written(invented_pools)
    lines = (invented_pools["folder"] / "pool-003.md").read_text().splitlines()
    question_3 = invented_pools["chosen_record"]["questions"][0]
    under = {
        "text_sha256": sha256(question_3["text"]),
        "answer_form": "cards",
        "rule_sha256": sha256(question_3["rule"]),
        "snapshot": "2026-11-21",
    }
    assert lines[:7] == [
        "# Question 3: Are there any green cards that counter a spell?",
        f"<!-- topdeck pools sheet: question 3, made under {canonical_sha256(under)}; leave this "
        "line as it is -->",
        "",
        "- **Answer form:** cards",
        "- **The rule:** Right: an invented rule for cards.",
        "- **How to mark:** In the last column, write y if the row is right by the rule, n if "
        "it is not, or ? if you can't tell.",
        "- **The pool:** 3 cards, each with its cost, type line and rules text from Scryfall's "
        "Oracle Cards of 2026-11-21.",
    ]


def test_a_card_row_shows_its_link_cost_type_and_the_text_of_every_face(invented_pools):
    written(invented_pools)
    table = (invented_pools["folder"] / "pool-003.md").read_text().split("\n| # |", 1)[1]
    rows = table.splitlines()[2:]
    link = "https://scryfall.com/search?q=oracleid%3A"
    assert rows == [
        f"| 1 | Bramble // Bloom | {link}{card_id(3)} | {{G}} // {{1}}{{G}} | Instant // "
        "Sorcery | **Bramble:** Counter target spell.<br>//<br>**Bloom:** Create a Food token. "
        "|  |",
        f"| 2 | Gilded Prospector | {link}{card_id(2)} | {{2}}{{R}} | Creature — Dwarf | "
        "Whenever this creature attacks, create a Treasure token.<br>Pay {1} \\| {2}: Scry 1. "
        "|  |",
        f"| 3 | Pantry Sprite | {link}{card_id(1)} | {{1}}{{G}} | Creature — Faerie | Flying<br>"
        "When this creature enters, create a Food token. |  |",
    ]


def test_a_token_kind_shows_cards_that_name_it_those_that_create_it_first(invented_pools):
    written(invented_pools)
    text = (invented_pools["folder"] / "pool-070.md").read_text()
    link = "https://scryfall.com/search?q=oracleid%3A"
    (food,) = [line for line in text.splitlines() if line.startswith("| 1 |")]
    assert food == (
        f"| 1 | Food | [Bramble // Bloom]({link}{card_id(3)}): Create a Food token.; "
        f"[Pantry Sprite]({link}{card_id(1)}): When this creature enters, create a Food token. "
        "|  |"
    )
    assert "Larder Keeper" not in text, "it only names Food tokens, and two cards create them"
    assert "Sacrifice this token" not in text, "a token is no card that counts"


def test_question_96s_sheet_holds_only_the_names_the_rules_cant_place(invented_pools):
    written(invented_pools)
    text = (invented_pools["folder"] / "pool-096.md").read_text()
    assert (
        "5 names, each on one card. The Comprehensive Rules of 2026-01-01 decide 3 of them: "
        "1 right and 2 wrong. These 2 are the names the rules can't place" in text
    )
    rows = [line for line in text.splitlines() if re.match(r"\| \d+ \|", line)]
    link = "https://scryfall.com/search?q=oracleid%3A"
    assert rows == [
        f"| 1 | Stockwise | Larder Keeper | {link}{card_id(4)} | Food tokens you control have "
        "shroud. | named in rule 702.2b |  |",
        f"| 2 | Thornstep | Bramble // Bloom | {link}{card_id(3)} | **Bramble:** Counter target "
        "spell.<br>//<br>**Bloom:** Create a Food token. | a Glossary headword |  |",
    ]


def test_a_sheet_comes_out_byte_for_byte_the_same_each_time(invented_pools, tmp_path):
    written(invented_pools)
    first = {p.name: p.read_bytes() for p in invented_pools["folder"].iterdir()}
    again = {**invented_pools, "folder": tmp_path / "again"}
    written(again)
    assert {p.name: p.read_bytes() for p in again["folder"].iterdir()} == first


def test_every_line_break_a_line_split_honours_is_written_so_a_row_reads_back():
    """A break of any kind Python splits lines at would end a table row: each is written as
    <br>, and a row whose text holds them all is one line that reads back with its mark."""
    breaks = [chr(code) for code in range(0x110000) if len(f"a{chr(code)}b".splitlines()) == 2]
    assert breaks == [
        "\n",
        "\x0b",
        "\x0c",
        "\r",
        "\x1c",
        "\x1d",
        "\x1e",
        "\x85",
        "\u2028",
        "\u2029",
    ]
    for line_break in [*breaks, "\r\n"]:
        assert pools.cell(f"a{line_break}b") == "a<br>b"
    assert pools.cell("a | b") == "a \\| b"
    text = "Flying".join([*breaks, "\r\n", " | "])
    face = {"name": "Pantry Sprite", "cost": "{1}{G}", "type": "Creature", "text": text}
    item = {"id": card_id(1), "name": "Pantry Sprite"}
    sheet = pools.Sheet(
        3, pools.CARD_COLUMNS, (item,), ((pools.cell(item["name"]), pools.link(item["id"])),)
    )
    (row,) = pools.rows(
        sheet, {card_id(1): {"name": "Pantry Sprite", "faces": [face]}}, {"names": []}
    )
    assert len(row.splitlines()) == 1
    question = {"number": 3, "text": "An invented question?", "answer_form": "cards"}
    question["rule"] = "Right: one."
    under = pools.sheet_under(question, {"snapshot": "2026-11-21"}, {})
    lines = [
        *pools.heading_lines(3, question).values(),
        "| " + " | ".join(pools.CARD_COLUMNS) + " |",
        "| " + " | ".join("---" for _ in pools.CARD_COLUMNS) + " |",
        row.removesuffix("  |") + " y |",
    ]
    assert pools.read(sheet, "\n".join(lines), question, under) == {1: "right"}


def test_a_sheet_that_holds_marks_is_never_written_over(invented_pools, capsys):
    written(invented_pools)
    sheet = invented_pools["folder"] / "pool-070.md"
    marked = sheet.read_text().replace(" |  |\n", " | y |\n", 1)
    sheet.write_text(marked)
    assert written(invented_pools) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        f"No sheet was written: {sheet} is already there and holds marks. Move it first, or "
        "write the sheets elsewhere with --folder."
    )
    assert sheet.read_text() == marked


def test_a_sheet_whose_question_reads_otherwise_in_the_record_is_refused(invented_pools, capsys):
    invented_pools["chosen_record"]["questions"][0]["rule"] = "Right: a rule since changed."
    invented_pools["arguments"]["chosen_results"].write_text(
        json.dumps(invented_pools["chosen_record"])
    )
    assert written(invented_pools) == 1
    assert capsys.readouterr().out.strip() == (
        "No sheet was written: question 3 reads otherwise in the scoring than in the record of "
        "my 108; build the record again with: topdeck chosen --write."
    )


# ------------------------------------------------------------------ my marks, read back


def mark(path: Path, *marks: str) -> None:
    """Mark a sheet's rows in order."""
    lines, left = [], list(marks)
    for line in path.read_text().splitlines():
        if re.match(r"\| \d+ \|", line) and left:
            line = line.removesuffix("  |") + f" {left.pop(0)} |"
        lines.append(line)
    path.write_text("\n".join(lines) + "\n")


# A mark on every row: question 3 with a ?, question 6 with a ? that costs more than its
# cheapest y, question 70 and question 96's two names.
MARKED = {
    "pool-003.md": ("y", "?", "N"),
    "pool-006.md": ("?", "y", "y", "y"),
    "pool-070.md": ("y", "n"),
    "pool-096.md": ("n", "y"),
}


def mark_every_row(invented_pools, **changed: tuple[str, ...]) -> None:
    written(invented_pools)
    for name, marks in MARKED.items():
        mark(invented_pools["folder"] / name, *changed.get(name[:8].replace("-", "_"), marks))


def scored(invented_pools, tmp_path, show_left=False) -> int:
    return score_pools(
        invented_pools["folder"],
        tmp_path / "pool_marks.json",
        show_left,
        data=invented_pools["data"],
        files=invented_pools["files"],
        rules_file=invented_pools["pinned"],
        **invented_pools["arguments"],
    )


def not_checked_again(invented_pools) -> str:
    """How the score's last line ends when the rules are not beside the card files."""
    path = invented_pools["data"] / invented_pools["pinned"].filename
    return (
        f"; what the rules decide in question 96's pool was not checked again, as {path} is "
        "not here"
    )


def test_blank_marks_are_refused_or_counted_sheet_by_sheet(invented_pools, tmp_path, capsys):
    written(invented_pools)
    capsys.readouterr()
    folder = invented_pools["folder"]
    mark(folder / "pool-003.md", "y", "n")
    assert scored(invented_pools, tmp_path) == 1
    assert capsys.readouterr().out.strip() == (
        f"Nothing was recorded: 9 of the 11 rows are not marked yet, the first of them row 3 "
        f"of {folder / 'pool-003.md'}. To see how many are left on each sheet: topdeck pools "
        "score --left"
    )
    assert scored(invented_pools, tmp_path, show_left=True) == 0
    said = capsys.readouterr().out.strip().splitlines()
    assert said[1:5] == [
        "  pool-003.md     1 of    3",
        "  pool-006.md     4 of    4",
        "  pool-070.md     2 of    2",
        "  pool-096.md     2 of    2",
    ]
    assert said[-1] == "9 of the 11 rows are left to mark, so nothing was recorded."
    assert not (tmp_path / "pool_marks.json").exists()


def test_left_never_records_even_with_every_row_marked(invented_pools, tmp_path, capsys):
    mark_every_row(invented_pools)
    capsys.readouterr()
    assert scored(invented_pools, tmp_path, show_left=True) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "All 11 rows are marked; nothing was recorded. Record them with: topdeck pools score"
    )
    assert not (tmp_path / "pool_marks.json").exists()


def test_a_row_moved_or_edited_is_refused_naming_its_sheet_and_row(
    invented_pools, tmp_path, capsys
):
    written(invented_pools)
    capsys.readouterr()
    sheet = invented_pools["folder"] / "pool-003.md"
    text = sheet.read_text()
    sheet.write_text(text.replace("| 1 | Bramble // Bloom |", "| 2 | Bramble // Bloom |"))
    assert scored(invented_pools, tmp_path) == 1
    assert capsys.readouterr().out.strip() == (
        f"Nothing was recorded: in {sheet}, row 2 is not the item drawn as row 2."
    )
    sheet.write_text(text.replace("| 3 | Pantry Sprite |", "| 3 | Pantry Sprites |"))
    assert scored(invented_pools, tmp_path) == 1
    assert "row 3 is not the item drawn as row 3" in capsys.readouterr().out
    sheet.write_text(re.sub(r"\n\| 2 \|[^\n]*", "", text))
    assert scored(invented_pools, tmp_path) == 1
    assert "row 2 is not in the sheet" in capsys.readouterr().out


def test_a_mark_other_than_y_n_or_a_question_mark_is_refused(invented_pools, tmp_path, capsys):
    written(invented_pools)
    capsys.readouterr()
    sheet = invented_pools["folder"] / "pool-070.md"
    mark(sheet, "y", "yes")
    assert scored(invented_pools, tmp_path) == 1
    assert capsys.readouterr().out.strip() == (
        f"Nothing was recorded: in {sheet}, row 2 is marked 'yes', not y, n or ?."
    )


REDO = "Move the sheet aside, write it again with topdeck pools sheet, and mark it again."


def stale(sheet: Path, number: int) -> str:
    """What the score says of a sheet whose fingerprint line is not the one a sheet written
    now would hold."""
    covered = "question text, answer form, rule or snapshot of the card files"
    if number == 96:
        covered = (
            "question text, answer form, rule, snapshot of the card files, Comprehensive "
            "Rules file or decision of the rules"
        )
    return (
        f"Nothing was recorded: in {sheet}, its fingerprint line shows it was written under "
        f"another {covered} than question {number}'s as the records hold them now, so its "
        f"marks were made under another. {REDO}"
    )


def no_fingerprint_says_only_to_redo(said: str) -> bool:
    """Whether a refusal of a sheet with no fingerprint line says one thing to do: write
    the sheet again and mark it again, never to take a line out or open it otherwise."""
    return said.endswith(REDO) and not any(
        words in said for words in ("take it out", "score again", "Open that line", "only if")
    )


def changed(sheet: Path, number: int, what: str) -> str:
    """What the score says of a sheet with no fingerprint line whose heading line holds
    words that are not the record's."""
    return (
        f"Nothing was recorded: in {sheet}, the words of its {what} line are not question "
        f"{number}'s {what} as the record of my 108 holds it now, so its marks were made under "
        f"another. {REDO}"
    )


def gone(sheet: Path, number: int, what: str, opening: str) -> str:
    """What the score says of a sheet with no fingerprint line whose heading has no line
    that shows one of its question, answer form and rule as the record holds it now."""
    return (
        f'Nothing was recorded: in {sheet}, no line of its heading opens "{opening}" or holds '
        f"question {number}'s {what} as the record of my 108 holds it now, and it has no "
        "fingerprint line as it was written, so nothing on it shows what its marks were made "
        f"under. {REDO}"
    )


def without_fingerprint(*sheets: Path) -> None:
    """Take each sheet's fingerprint line out, so its heading alone must show what its marks
    were made under."""
    for sheet in sheets:
        text = sheet.read_text()
        assert text.count("<!-- topdeck pools sheet: ") == 1
        sheet.write_text(re.sub(r"(?m)^<!-- topdeck pools sheet: [^\n]*\n", "", text))


def edited(sheet: Path, *changes: tuple[str, str]) -> None:
    """A sheet with each piece of its text changed, each found in it once."""
    text = sheet.read_text()
    for was, now in changes:
        assert text.count(was) == 1, was
        text = text.replace(was, now)
    sheet.write_text(text)


def test_a_sheet_marked_under_another_question_or_rule_is_refused(invented_pools, tmp_path, capsys):
    """The marks were made under the question and rule a sheet was written with, as its
    fingerprint line shows: one whose fingerprint line is not the record's now was marked
    under another, whatever its heading says. A sheet with no fingerprint line is held to
    the words of its heading instead."""
    mark_every_row(invented_pools)
    capsys.readouterr()
    sheet = invented_pools["folder"] / "pool-003.md"
    invented_pools["chosen_record"]["questions"][0]["rule"] = "Right: a rule since changed."
    record_file = invented_pools["arguments"]["chosen_results"]
    record_file.write_text(json.dumps(invented_pools["chosen_record"]))
    assert scored(invented_pools, tmp_path) == 1
    assert capsys.readouterr().out.strip() == stale(sheet, 3)
    without_fingerprint(sheet)
    assert scored(invented_pools, tmp_path) == 1
    assert capsys.readouterr().out.strip() == changed(sheet, 3, "rule")
    invented_pools["chosen_record"]["questions"][0]["rule"] = "Right: an invented rule for cards."
    record_file.write_text(json.dumps(invented_pools["chosen_record"]))
    text = sheet.read_text()
    sheet.write_text(text.replace("green cards", "blue cards"))
    assert scored(invented_pools, tmp_path) == 1
    assert capsys.readouterr().out.strip() == changed(sheet, 3, "question")
    assert not (tmp_path / "pool_marks.json").exists()
    sheet.write_text(text)
    assert scored(invented_pools, tmp_path) == 0


def test_a_sheet_saved_with_windows_line_ends_and_a_byte_order_mark_reads_the_same(
    invented_pools, tmp_path
):
    mark_every_row(invented_pools)
    assert scored(invented_pools, tmp_path) == 0
    plain = (tmp_path / "pool_marks.json").read_text()
    for sheet in invented_pools["folder"].iterdir():
        sheet.write_bytes(("\ufeff" + sheet.read_text().replace("\n", "\r\n")).encode("utf-8"))
    assert b"\r\n" in sheet.read_bytes() and sheet.read_bytes().startswith(b"\xef\xbb\xbf")
    assert scored(invented_pools, tmp_path) == 0
    assert (tmp_path / "pool_marks.json").read_text() == plain


def as_an_editor_saves_it(text: str) -> str:
    """A sheet as prettier --prose-wrap always saves it: a blank line between its title and
    its fingerprint line, each list item of the heading wrapped at 80 columns onto lines
    indented two spaces, and each table cell padded to the width of its column."""
    lines = text.split("\n")
    table = [line for line in lines if line.startswith("|")]
    cells = [[part.strip() for part in re.split(r"(?<!\\)\|", row[1:-1])] for row in table]
    widths = [max(3, *(len(row[n]) for row in cells)) for n in range(len(cells[0]))]
    cells[1] = ["-" * width for width in widths]
    out, rows = [], iter(cells)
    for line in lines:
        if line.startswith("|"):
            padded = (cell.ljust(width) for cell, width in zip(next(rows), widths, strict=True))
            out.append("| " + " | ".join(padded) + " |")
            continue
        if line.startswith("<!--") and out and out[-1].startswith("#"):
            out.append("")
        wrapped = []
        for word in line.split(" ") if line.startswith("- ") else [line]:
            if wrapped and len(wrapped[-1]) + 1 + len(word) <= 80:
                wrapped[-1] += " " + word
            else:
                wrapped.append(("  " if wrapped else "") + word)
        out += wrapped or [""]
    return "\n".join(out)


def test_a_sheet_an_editor_wrapped_and_lined_up_reads_the_same(invented_pools, tmp_path, capsys):
    """An editor may wrap a sheet's heading and line up its table as it saves it, and it
    keeps the fingerprint line. The record comes out byte for byte the same, and so it does
    with the fingerprint lines taken out, as the words of each question, answer form and
    rule are the same; then a word changed is refused."""
    mark_every_row(invented_pools)
    assert scored(invented_pools, tmp_path) == 0
    plain = (tmp_path / "pool_marks.json").read_bytes()
    folder = invented_pools["folder"]
    for sheet in folder.iterdir():
        sheet.write_text(as_an_editor_saves_it(sheet.read_text()))
    sheet = folder / "pool-006.md"
    lines = sheet.read_text().splitlines()
    assert lines[1:3] == ["", lines[2]] and lines[2].startswith("<!-- topdeck pools sheet: ")
    assert lines[5:7] == [
        "- **The rule:** Right: an invented rule for cards. The key is the right cards",
        "  with the lowest mana value.",
    ]
    table = [line for line in lines if line.startswith("|")]
    assert table[0].startswith("| #   | Card              | Link   ")
    assert table[1].startswith("| --- | ----------------- | -------")
    capsys.readouterr()
    assert scored(invented_pools, tmp_path) == 0
    assert (tmp_path / "pool_marks.json").read_bytes() == plain
    without_fingerprint(*folder.iterdir())
    assert scored(invented_pools, tmp_path) == 0
    assert (tmp_path / "pool_marks.json").read_bytes() == plain
    sheet.write_text(sheet.read_text().replace("  with the lowest", "  with the highest"))
    capsys.readouterr()
    assert scored(invented_pools, tmp_path) == 1
    assert capsys.readouterr().out.strip() == changed(sheet, 6, "rule")
    # A mark an editor writes with a backslash before it, so it reads as itself, is the same.
    assert pools.in_words("Right:  a \\*rule\\*\n  for\tcards.") == "Right: a *rule* for cards."


def test_with_its_fingerprint_line_a_sheet_reads_the_same_however_its_heading_was_edited(
    invented_pools, tmp_path, capsys
):
    """The fingerprint line is the authority on what a sheet's marks were made under. While
    it is the line a sheet written now would hold, the heading reads as it stands:
    re-wrapped, its opening words mistyped, its words cut, its lines gone. The record comes
    out byte for byte the same, and the rows are still checked as ever."""
    mark_every_row(invented_pools)
    assert scored(invented_pools, tmp_path) == 0
    plain = (tmp_path / "pool_marks.json").read_bytes()
    folder = invented_pools["folder"]
    for sheet in folder.iterdir():
        sheet.write_text(as_an_editor_saves_it(sheet.read_text()))
    edited(
        folder / "pool-003.md",
        ("**The rule:**", "**The Rule:**"),
        ("- **Answer form:** cards\n", ""),
    )
    edited(
        folder / "pool-006.md",
        ("# Question 6: What is", "# Questoin 6: Which is"),
        ("\n  with the lowest mana value.", ""),
    )
    sheet = folder / "pool-070.md"
    sheet.write_text(re.sub(r"(?m)^(- |  )[^\n]*\n", "", sheet.read_text()))
    assert "Answer form" not in sheet.read_text() and "The rule" not in sheet.read_text()
    edited(folder / "pool-096.md", ("Right: the rules list it.", "Right: as I see it."))
    capsys.readouterr()
    assert scored(invented_pools, tmp_path) == 0
    assert (tmp_path / "pool_marks.json").read_bytes() == plain
    sheet.write_text(sheet.read_text().rstrip("\n").rsplit("\n", 1)[0] + "\n")
    assert scored(invented_pools, tmp_path) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        f"Nothing was recorded: in {sheet}, row 2 is not in the sheet."
    )


def test_a_stale_fingerprint_line_is_refused_under_a_heading_edited_to_the_record(
    invented_pools, tmp_path, capsys
):
    """What the fingerprint line is there to stop: question 3's rule changed after its
    sheet was marked, and the sheet's rule line edited by hand to the new words. Its
    heading is the record's now, but its fingerprint line still shows the rule its marks
    were made under, so it is refused. So is a sheet that holds another question's
    fingerprint line beside its own."""
    mark_every_row(invented_pools)
    capsys.readouterr()
    old = "Right: an invented rule for cards."
    new = "Right: an invented rule for cards that counter."
    scoring = invented_pools["scoring"]
    scoring.write_text(scoring.read_text().replace(f'rule = "{old}"', f'rule = "{new}"', 1))
    record_file = invented_pools["arguments"]["chosen_results"]
    invented_pools["chosen_record"]["questions"][0]["rule"] = new
    record_file.write_text(json.dumps(invented_pools["chosen_record"]))
    folder = invented_pools["folder"]
    sheet = folder / "pool-003.md"
    marked = sheet.read_text()
    edited(sheet, (f"- **The rule:** {old}\n", f"- **The rule:** {new}\n"))
    assert scored(invented_pools, tmp_path) == 1
    assert capsys.readouterr().out.strip() == stale(sheet, 3)
    assert not (tmp_path / "pool_marks.json").exists()
    scoring.write_text(scoring.read_text().replace(f'rule = "{new}"', f'rule = "{old}"', 1))
    invented_pools["chosen_record"]["questions"][0]["rule"] = old
    record_file.write_text(json.dumps(invented_pools["chosen_record"]))
    (line,) = [x for x in (folder / "pool-006.md").read_text().split("\n") if x.startswith("<!--")]
    sheet.write_text(marked.replace("\n\n- **Answer form:**", f"\n{line}\n\n- **Answer form:**"))
    assert scored(invented_pools, tmp_path) == 1
    assert capsys.readouterr().out.strip() == (
        f"Nothing was recorded: in {sheet}, its fingerprint line shows it was written for "
        f"question 6, not question 3, so its marks were made under another. {REDO}"
    )
    sheet.write_text(marked)
    assert scored(invented_pools, tmp_path) == 0


def test_a_sheet_written_from_other_card_files_or_rules_is_refused(
    invented_pools, tmp_path, capsys
):
    """A sheet's rows show the card text of the card files it was written from, and
    question 96's the reasons of the rules, so its fingerprint line covers those too. A
    sheet written under one snapshot of the card files is refused once the record of my 108
    holds another, though its question, answer form and rule are unchanged, and question
    96's is refused once the rules file or what the rules decide is another."""
    mark_every_row(invented_pools)
    results = tmp_path / "pool_marks.json"
    assert scored(invented_pools, tmp_path) == 0
    plain = results.read_bytes()
    results.unlink()
    capsys.readouterr()
    folder = invented_pools["folder"]
    chosen_record = invented_pools["chosen_record"]
    chosen_file = invented_pools["arguments"]["chosen_results"]
    chosen_record["snapshot"] = "2026-12-05"
    chosen_file.write_text(json.dumps(chosen_record))
    assert scored(invented_pools, tmp_path) == 1
    assert capsys.readouterr().out.strip() == stale(folder / "pool-003.md", 3)
    assert not results.exists()
    chosen_record["snapshot"] = "2026-11-21"
    chosen_file.write_text(json.dumps(chosen_record))
    rules_file = invented_pools["arguments"]["rules_results"]
    for change in ("rules file", "decision"):
        rules_record = json.loads(json.dumps(invented_pools["rules_record"]))
        if change == "rules file":
            rules_record["rules"]["sha256"] = "0" * 64
        else:
            (right,) = [e for e in rules_record["names"] if e["tier"] == comprules.RIGHT]
            right["tier"] = comprules.WRONG
        rules_file.write_text(json.dumps(rules_record))
        assert scored(invented_pools, tmp_path) == 1, change
        assert capsys.readouterr().out.strip() == stale(folder / "pool-096.md", 96)
        assert not results.exists()
    rules_file.write_text(json.dumps(invented_pools["rules_record"]))
    assert scored(invented_pools, tmp_path) == 0
    assert results.read_bytes() == plain


def test_a_note_written_as_an_html_comment_is_no_word_of_the_heading(
    invented_pools, tmp_path, capsys
):
    """With no fingerprint line, a note I wrote in the heading as an HTML comment, on one
    line or over several, is no word of it, so the heading reads the same. A comment can't
    stand in for a line of the heading: a rule line inside one is gone."""
    mark_every_row(invented_pools)
    results = tmp_path / "pool_marks.json"
    assert scored(invented_pools, tmp_path) == 0
    plain = results.read_bytes()
    sheet = invented_pools["folder"] / "pool-003.md"
    without_fingerprint(sheet)
    text = sheet.read_text()
    for note in ("<!-- a note of mine -->", "<!-- a note of mine,\n  over two lines -->"):
        sheet.write_text(text.replace("\n- **How to mark:**", f"\n{note}\n- **How to mark:**"))
        capsys.readouterr()
        assert scored(invented_pools, tmp_path) == 0
        assert results.read_bytes() == plain
    (rule,) = [line for line in text.split("\n") if line.startswith("- **The rule:**")]
    sheet.write_text(text.replace(rule, f"<!-- I once wrote\n{rule}\n-->"))
    results.unlink()
    capsys.readouterr()
    assert scored(invented_pools, tmp_path) == 1
    said = capsys.readouterr().out.strip()
    assert said == gone(sheet, 3, "rule", "The rule:")
    assert not results.exists()


def test_a_rule_cut_short_since_the_marks_is_refused_and_nothing_said_records_them(
    invented_pools, tmp_path, capsys
):
    """The fifth review's case: question 6's rule cut short in the scoring and the record
    after its sheet was marked and an editor wrapped it, so the words cut were a line of
    the rule's own. With its fingerprint line the sheet is refused, and still is with that
    line taken out. Without it, the words left are refused as changed, never as a line to
    take out. The sixth review's case: without it, and with that line made a list item of
    its own, the rule's words are the record's and run on into it, and that is refused
    too, with the same one thing to do. Doing as the score says, only marks made again
    under the rule as it is now are recorded."""
    mark_every_row(invented_pools)
    folder = invented_pools["folder"]
    for sheet in folder.iterdir():
        sheet.write_text(as_an_editor_saves_it(sheet.read_text()))
    capsys.readouterr()
    cut = " with the lowest mana value."
    scoring = invented_pools["scoring"]
    scoring.write_text(scoring.read_text().replace(f"right cards{cut}", "right cards"))
    question_6 = invented_pools["chosen_record"]["questions"][1]
    question_6["rule"] = question_6["rule"].removesuffix(cut)
    arguments = invented_pools["arguments"]
    arguments["chosen_results"].write_text(json.dumps(invented_pools["chosen_record"]))
    sheet = folder / "pool-006.md"
    wrapped = sheet.read_text()
    results = tmp_path / "pool_marks.json"

    def refusal() -> str:
        assert scored(invented_pools, tmp_path) == 1
        assert not results.exists()
        said = capsys.readouterr().out.strip()
        assert "take it out" not in said and "only if" not in said
        return said

    assert refusal() == stale(sheet, 6)
    edited(sheet, ("\n  with the lowest mana value.", ""))
    assert refusal() == stale(sheet, 6)
    sheet.write_text(wrapped)
    without_fingerprint(sheet)
    assert refusal() == changed(sheet, 6, "rule")
    edited(sheet, ("\n  with the lowest mana value.", "\n- with the lowest mana value."))
    said = refusal()
    assert said == (
        f'Nothing was recorded: in {sheet}, its rule line runs on into the line after it, "- '
        'with the lowest mana value.", a list item that opens as no line of the heading does, '
        "so its rule may not be question 6's rule as the record of my 108 holds it now, and it "
        "has no fingerprint line as it was written, so nothing on it shows what its marks were "
        f"made under. {REDO}"
    )
    assert no_fingerprint_says_only_to_redo(said)
    # As the score says: the sheet moved aside and written again. The other sheets hold
    # marks, so it is written elsewhere, as that says, and put in its place to mark.
    sheet.rename(tmp_path / "pool-006 marked under the old rule.md")
    assert written(invented_pools) == 1
    afresh = tmp_path / "afresh"
    assert (
        write_sheets(
            afresh,
            invented_pools["data"],
            scoring_file=invented_pools["scoring"],
            files=invented_pools["files"],
            **arguments,
        )
        == 0
    )
    shutil.copy(afresh / "pool-006.md", sheet)
    under = pools.sheet_under(
        question_6, invented_pools["chosen_record"], invented_pools["rules_record"]
    )
    assert pools.fingerprint(6, under) in sheet.read_text()
    mark(sheet, "?", "n", "y", "y")
    capsys.readouterr()
    assert scored(invented_pools, tmp_path) == 0
    recorded = {q["number"]: q for q in json.loads(results.read_text())["questions"]}[6]
    assert recorded["made_under"]["rule_sha256"] == sha256(question_6["rule"])
    assert (recorded["right"], recorded["wrong"], recorded["cant_tell"]) == (
        [item("Larder Keeper"), item("Pantry Sprite")],
        [item("Gilded Prospector")],
        [item("Bramble // Bloom")],
    )


def test_a_fingerprint_line_not_as_it_was_written_leaves_the_heading_to_show_it(
    invented_pools, tmp_path, capsys
):
    """A fingerprint line cut short or reworded can't say what a sheet's marks were made
    under, so its heading must, as on a sheet with no fingerprint line: one whose heading
    shows the record's words gives the same record, byte for byte, and one whose rule line
    is gone, or holds other words, is refused."""
    mark_every_row(invented_pools)
    assert scored(invented_pools, tmp_path) == 0
    plain = (tmp_path / "pool_marks.json").read_bytes()
    folder = invented_pools["folder"]
    sheet = folder / "pool-003.md"
    marked = sheet.read_text()
    (line,) = [x for x in marked.split("\n") if x.startswith("<!--")]
    edited(sheet, (line, line.replace("; leave", "f; leave")))
    edited(folder / "pool-006.md", ("leave this line as it is", "leave this line alone"))
    edited(folder / "pool-070.md", ("question 70, made under", "question 70 made under"))
    capsys.readouterr()
    assert scored(invented_pools, tmp_path) == 0
    assert (tmp_path / "pool_marks.json").read_bytes() == plain
    capsys.readouterr()
    text = sheet.read_text()
    sheet.write_text(re.sub(r"\n- \*\*The rule:\*\*[^\n]*", "", text))
    assert scored(invented_pools, tmp_path) == 1
    assert capsys.readouterr().out.strip() == gone(sheet, 3, "rule", "The rule:")
    sheet.write_text(text.replace("rule for cards.", "rule for some cards."))
    assert scored(invented_pools, tmp_path) == 1
    assert capsys.readouterr().out.strip() == changed(sheet, 3, "rule")


def test_a_heading_an_editor_wrote_with_other_list_marks_and_bold_reads_the_same(
    invented_pools, tmp_path
):
    """With no fingerprint line, the heading alone shows what the marks were made under. An
    editor may write its list marks as * or + and its bold as __. The words are the same,
    so the marks read the same and the record comes out byte for byte the same."""
    mark_every_row(invented_pools)
    assert scored(invented_pools, tmp_path) == 0
    plain = (tmp_path / "pool_marks.json").read_bytes()
    folder = invented_pools["folder"]
    without_fingerprint(*folder.iterdir())
    for bullet, sheet in zip("*+*+", sorted(folder.iterdir()), strict=True):
        lines = [
            f"{bullet} " + line[2:].replace("**", "__") if line.startswith("- ") else line
            for line in sheet.read_text().split("\n")
        ]
        sheet.write_text("\n".join(lines))
    assert (folder / "pool-003.md").read_text().splitlines()[2:4] == [
        "* __Answer form:__ cards",
        "* __The rule:__ Right: an invented rule for cards.",
    ]
    assert (folder / "pool-006.md").read_text().splitlines()[2] == "+ __Answer form:__ cards"
    assert scored(invented_pools, tmp_path) == 0
    assert (tmp_path / "pool_marks.json").read_bytes() == plain


def test_a_heading_line_whose_opening_words_were_mistyped_reads_the_same(invented_pools, tmp_path):
    """With no fingerprint line, opening words mistyped, set in italics or written without
    their colon change nothing a line shows while its words after them are the record's,
    so the record comes out byte for byte the same."""
    mark_every_row(invented_pools)
    assert scored(invented_pools, tmp_path) == 0
    plain = (tmp_path / "pool_marks.json").read_bytes()
    folder = invented_pools["folder"]
    without_fingerprint(*folder.iterdir())
    edited(
        folder / "pool-003.md",
        ("**The rule:**", "**The Rule:**"),
        ("**Answer form:**", "**Answer from:**"),
    )
    edited(
        folder / "pool-006.md", ("# Question 6:", "# Questoin 6:"), ("**The rule:**", "*The rule:*")
    )
    edited(folder / "pool-070.md", ("**The rule:**", "**The rule**"))
    edited(
        folder / "pool-096.md", ("# Question 96:", "Question 96:"), ("**The rule:**", "_The rule:_")
    )
    assert scored(invented_pools, tmp_path) == 0
    assert (tmp_path / "pool_marks.json").read_bytes() == plain


def test_a_rule_changed_since_the_marks_is_refused_however_its_line_was_mistyped_or_lost(
    invented_pools, tmp_path, capsys
):
    """The fourth review's case: question 6's rule changed in the scoring and the record
    after its sheet was marked. With its fingerprint line, the sheet is refused as written
    under another rule, however its rule line was mistyped and with that line gone. So it
    is without its fingerprint line: as marked under another rule while its rule line opens
    as written, and otherwise because nothing on it shows what its marks were made under.
    No message leaves it to me to judge whether the rule changed. Doing as the score says,
    only marks made again under the rule as it is now are recorded."""
    mark_every_row(invented_pools)
    capsys.readouterr()
    old = "Right: an invented rule for cards. The key is the right cards with the lowest mana"
    new = "Right: a rule since changed. The key is the right cards with the lowest mana"
    scoring = invented_pools["scoring"]
    scoring.write_text(scoring.read_text().replace(old, new))
    question_6 = invented_pools["chosen_record"]["questions"][1]
    question_6["rule"] = question_6["rule"].replace(old, new)
    arguments = invented_pools["arguments"]
    arguments["chosen_results"].write_text(json.dumps(invented_pools["chosen_record"]))
    folder = invented_pools["folder"]
    sheet = folder / "pool-006.md"
    marked = sheet.read_text()
    results = tmp_path / "pool_marks.json"

    def refusal() -> str:
        assert scored(invented_pools, tmp_path) == 1
        assert not results.exists()
        said = capsys.readouterr().out.strip()
        assert "can stay" not in said and "only if" not in said
        return said

    for text in [
        marked,
        *(marked.replace("**The rule:**", typed) for typed in ("**The Rule:**", "**The rul:**")),
        marked.replace("**The rule:**", "*The rule:*"),
        re.sub(r"\n- \*\*The rule:\*\*[^\n]*", "", marked),
    ]:
        sheet.write_text(text)
        assert refusal() == stale(sheet, 6)
        without_fingerprint(sheet)
        if text == marked:
            assert refusal() == changed(sheet, 6, "rule")
        else:
            assert refusal() == gone(sheet, 6, "rule", "The rule:")
    sheet.rename(tmp_path / "pool-006 marked under the old rule.md")
    assert written(invented_pools) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        f"No sheet was written: {folder / 'pool-003.md'} is already there and holds marks. "
        "Move it first, or write the sheets elsewhere with --folder."
    )
    afresh = tmp_path / "afresh"
    assert (
        write_sheets(
            afresh,
            invented_pools["data"],
            scoring_file=invented_pools["scoring"],
            files=invented_pools["files"],
            **arguments,
        )
        == 0
    )
    shutil.copy(afresh / "pool-006.md", sheet)
    assert f"- **The rule:** {question_6['rule']}" in sheet.read_text()
    mark(sheet, "?", "n", "y", "y")
    assert scored(invented_pools, tmp_path) == 0
    recorded = {q["number"]: q for q in json.loads(results.read_text())["questions"]}[6]
    assert recorded["made_under"]["rule_sha256"] == sha256(question_6["rule"])
    assert (recorded["right"], recorded["wrong"], recorded["cant_tell"]) == (
        [item("Larder Keeper"), item("Pantry Sprite")],
        [item("Gilded Prospector")],
        [item("Bramble // Bloom")],
    )
    capsys.readouterr()
    assert checked(invented_pools, results) == 0
    assert capsys.readouterr().out.strip() == passed(results)


def test_a_heading_line_that_is_gone_with_no_fingerprint_line_is_refused(
    invented_pools, tmp_path, capsys
):
    """A sheet with no fingerprint line whose answer form line is gone shows nothing of
    what its marks were made under, so it is refused, even where the answer form has not
    changed, and never left to me to judge."""
    mark_every_row(invented_pools)
    capsys.readouterr()
    sheet = invented_pools["folder"] / "pool-070.md"
    without_fingerprint(sheet)
    sheet.write_text(re.sub(r"\n- \*\*Answer form:\*\*[^\n]*", "", sheet.read_text()))
    assert scored(invented_pools, tmp_path) == 1
    said = capsys.readouterr().out.strip()
    assert said == gone(sheet, 70, "answer form", "Answer form:")
    assert "can stay" not in said and "only if" not in said
    assert not (tmp_path / "pool_marks.json").exists()


def test_a_heading_line_with_no_list_mark_or_numbered_reads_the_same(
    invented_pools, tmp_path, capsys
):
    """With no fingerprint line, a rule or answer form line an editor wrote with no list
    mark, or with 1. for -, still opens with its opening words, so it is a line of its own
    and reads the same. One that has lost its list mark and its opening words both runs on
    into the line before it, and that is what is named, never words changed, since its
    words are the record's. A list item after a line of the heading that opens as none
    does is named as running on. Either way, with no fingerprint line, the one thing to do
    is to write the sheet again and mark it again."""
    mark_every_row(invented_pools)
    assert scored(invented_pools, tmp_path) == 0
    plain = (tmp_path / "pool_marks.json").read_bytes()
    folder = invented_pools["folder"]
    without_fingerprint(*folder.iterdir())
    for name, was, now in [
        ("pool-003.md", "- **The rule:**", "**The rule:**"),
        ("pool-006.md", "- **The rule:**", "1. **The rule:**"),
        ("pool-070.md", "- **Answer form:**", "**Answer form:**"),
        ("pool-096.md", "- **The rule:**", "2) **The rule:**"),
    ]:
        edited(folder / name, (was, now))
    capsys.readouterr()
    assert scored(invented_pools, tmp_path) == 0
    assert (tmp_path / "pool_marks.json").read_bytes() == plain
    sheet = folder / "pool-003.md"
    text = sheet.read_text()
    sheet.write_text(text.replace("**The rule:**", "**The Rule:**"))
    capsys.readouterr()
    assert scored(invented_pools, tmp_path) == 1
    said = capsys.readouterr().out.strip()
    assert said == (
        f"Nothing was recorded: in {sheet}, its answer form line runs on into the line after "
        'it, "**The Rule:** Right: an invented rule fo", which holds its rule line as the '
        "record holds it but opens no list item of its own, and it has no fingerprint line as "
        f"it was written, so nothing on it shows what its marks were made under. {REDO}"
    )
    assert no_fingerprint_says_only_to_redo(said)
    sheet.write_text(text.replace("**The rule:**", "- **The Rule:**"))
    assert scored(invented_pools, tmp_path) == 0
    assert (tmp_path / "pool_marks.json").read_bytes() == plain
    capsys.readouterr()
    sheet.write_text(
        text.replace("**The rule:**", "- **The rule:**").replace(
            "\n- **How to mark:**", "\n- a note of mine\n- **How to mark:**"
        )
    )
    assert scored(invented_pools, tmp_path) == 1
    said = capsys.readouterr().out.strip()
    assert said == (
        f'Nothing was recorded: in {sheet}, its rule line runs on into the line after it, "- a '
        'note of mine", a list item that opens as no line of the heading does, so its rule may '
        "not be question 3's rule as the record of my 108 holds it now, and it has no "
        "fingerprint line as it was written, so nothing on it shows what its marks were made "
        f"under. {REDO}"
    )
    assert no_fingerprint_says_only_to_redo(said)
    # A wrapped line that opens with # and a word carries on the line before it, as Markdown
    # reads it; # and a space opens a title.
    assert pools.heading_items(["- **The rule:** Right: card", "#5 in its set.", "# Title"]) == [
        ["- **The rule:** Right: card", "#5 in its set."],
        ["# Title"],
    ]


def test_a_lone_double_underscore_is_a_word_of_the_rule_not_bold(invented_pools, tmp_path, capsys):
    """__ is bold only as a pair around words. A lone __, as a blank to fill in, is a word of
    the rule like any other: with no fingerprint line, written with a backslash before each
    _, it reads the same, and a sheet that has lost it is refused."""
    assert pools.heading_words("- __The rule:__ Right: a __bold__ word, and __ alone.") == (
        "The rule: Right: a bold word, and __ alone."
    )
    assert pools.heading_words("Right: snake__case__words, and ____.") == (
        "Right: snake__case__words, and ____."
    )
    rule = "Right: an invented rule for cards."
    blank = "Right: a card whose name fills the blank in __ Sprite."
    scoring = invented_pools["scoring"]
    scoring.write_text(scoring.read_text().replace(f'rule = "{rule}"', f'rule = "{blank}"', 1))
    invented_pools["chosen_record"]["questions"][0]["rule"] = blank
    invented_pools["arguments"]["chosen_results"].write_text(
        json.dumps(invented_pools["chosen_record"])
    )
    mark_every_row(invented_pools)
    sheet = invented_pools["folder"] / "pool-003.md"
    without_fingerprint(sheet)
    text = sheet.read_text()
    assert f"- **The rule:** {blank}" in text
    assert scored(invented_pools, tmp_path) == 0
    plain = (tmp_path / "pool_marks.json").read_bytes()
    sheet.write_text(text.replace(" __ ", " \\_\\_ "))
    assert scored(invented_pools, tmp_path) == 0
    assert (tmp_path / "pool_marks.json").read_bytes() == plain
    capsys.readouterr()
    sheet.write_text(text.replace(" __ ", " "))
    assert scored(invented_pools, tmp_path) == 1
    assert capsys.readouterr().out.strip() == changed(sheet, 3, "rule")


def test_a_sheet_that_is_not_utf8_is_named_with_what_to_do(invented_pools, tmp_path, capsys):
    """A sheet saved as UTF-16, as some editors save it, can't be read for marks: the score
    and the writing of the sheets each say so, and what to do, rather than fail."""
    written(invented_pools)
    capsys.readouterr()
    sheet = invented_pools["folder"] / "pool-070.md"
    mark(sheet, "y", "n")
    sheet.write_bytes(sheet.read_text().encode("utf-16"))
    assert scored(invented_pools, tmp_path) == 1
    assert capsys.readouterr().out.strip() == (
        f"Nothing was recorded: {sheet} is not UTF-8 text. Save it as UTF-8 and score again."
    )
    assert written(invented_pools) == 1
    assert capsys.readouterr().out.strip() == (
        f"No sheet was written: {sheet} is already there and is not UTF-8 text, so I can't tell "
        "whether it holds marks. Save it as UTF-8, or move it, first."
    )


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_sha256(value: object) -> str:
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


def test_every_sheet_marked_gives_each_pooled_question_its_key(invented_pools, tmp_path, capsys):
    mark_every_row(invented_pools)
    capsys.readouterr()
    assert scored(invented_pools, tmp_path) == 0
    said = capsys.readouterr().out.strip().splitlines()
    assert said[-1] == (
        f"Recorded my 11 marks in {tmp_path / 'pool_marks.json'}, with the key of each of the 5 "
        f"pooled questions{not_checked_again(invented_pools)}."
    )
    assert said[1:6] == [
        "  question   3    1 right,   1 wrong,   1 can't tell: its key holds 1, leaving out 1 "
        "marked ?",
        "  question   6    3 right,   0 wrong,   1 can't tell: its key holds 2 at mana value 2; "
        "1 marked ? costs more, so counts as outside it",
        "  question  17    0 right,   0 wrong,   0 can't tell: its key is none",
        "  question  70    1 right,   1 wrong,   0 can't tell: its key holds 1",
        "  question  96    1 right,   1 wrong,   0 can't tell, and 1 right by the rules: its "
        "key holds 2",
    ]
    record = json.loads((tmp_path / "pool_marks.json").read_text())
    by_number = {q["number"]: q for q in record["questions"]}
    bramble = {"id": card_id(3), "name": "Bramble // Bloom"}
    gilded = {"id": card_id(2), "name": "Gilded Prospector"}
    larder = {"id": card_id(4), "name": "Larder Keeper"}
    pantry = {"id": card_id(1), "name": "Pantry Sprite"}
    question_3 = invented_pools["chosen_record"]["questions"][0]
    assert by_number[3] == {
        "number": 3,
        "answer_form": "cards",
        "pool_size": 3,
        "marked": 3,
        "made_under": {
            "text_sha256": sha256(question_3["text"]),
            "answer_form": "cards",
            "rule_sha256": sha256(question_3["rule"]),
            "query_sha256": "03" * 32,
            "pool_sha256": canonical_sha256(question_3["pool"]),
        },
        "right": [bramble],
        "wrong": [pantry],
        "cant_tell": [gilded],
        "key": {"kind": "cards", "cards": [bramble], "excluded": [gilded]},
    }
    # What I marked right, and the key apart: only the right cards of the lowest mana
    # value, ties kept. The ? costs more than the cheapest y, so it can never join the key,
    # whatever it becomes: it is not excluded, and counts as any card outside the key does.
    # The mana values the key rests on are kept, so it can be checked without the card files.
    assert {k: v for k, v in by_number[6].items() if k != "made_under"} == {
        "number": 6,
        "answer_form": "cards",
        "pool_size": 4,
        "marked": 4,
        "key_keeps": "lowest mana value",
        "right": [gilded, larder, pantry],
        "wrong": [],
        "cant_tell": [bramble],
        "mana_values": {card_id(3): 3, card_id(2): 3, card_id(4): 2, card_id(1): 2},
        "key": {
            "kind": "cards",
            "cards": [larder, pantry],
            "lowest_mana_value": 2,
            "excluded": [],
        },
    }
    assert by_number[17]["key"] == {"kind": "none", "excluded": []} and by_number[17]["marked"] == 0
    assert by_number[70]["key"] == {"kind": "values", "values": ["Food"], "excluded": []}
    assert by_number[96]["by_the_rules"] == {"right": ["Whirl"], "wrong": ["Hex-Ward", "Hexcraft"]}
    assert (by_number[96]["right"], by_number[96]["wrong"]) == (["Thornstep"], ["Stockwise"])
    assert by_number[96]["key"] == {
        "kind": "values",
        "values": ["Thornstep", "Whirl"],
        "excluded": [],
    }
    pinned = invented_pools["pinned"]
    assert set(by_number[96]["made_under"]) == {
        "text_sha256",
        "answer_form",
        "rule_sha256",
        "query_sha256",
        "pool_sha256",
        "rules_sha256",
        "tiers_sha256",
    }
    assert by_number[96]["made_under"]["rules_sha256"] == pinned.sha256
    assert record["marked"] == 11
    assert record["rules"] == {
        "file": pinned.filename,
        "effective": "2026-01-01",
        "sha256": pinned.sha256,
    }
    text = json.dumps(record)
    assert "Counter target spell" not in text and "Food token" not in text, "no card text"


def test_a_key_is_held_back_while_a_question_mark_could_change_it():
    values = {card_id(n): mana for n, mana in [(1, 2.0), (2, 3.0), (3, 3.0), (4, 2.0), (5, 0.5)]}
    c = {n: {"id": card_id(n), "name": f"Card {n}"} for n in range(1, 6)}
    lowest = pools.LOWEST_MANA_VALUE
    # Every card marked right is the key, and a ? is left out of it both ways.
    assert pools.settle("cards", [c[2]], [c[1]], None, values) == (
        {"kind": "cards", "cards": [c[2]], "excluded": [c[1]]},
        None,
    )
    # Nothing marked right and nothing marked ?: the key is none, as such a pool's scoring
    # says.
    assert pools.settle("values", [], [], None, {}) == ({"kind": "none", "excluded": []}, None)
    # Nothing marked right, but a ? could be: no key yet.
    assert pools.settle("values", [], ["Food"], None, {}) == (
        None,
        "no row is marked y, and 1 marked ? could be right",
    )
    # The lowest mana value: ties kept. A ? that costs more than the cheapest y can never
    # join the key, so it is not excluded: it counts as any card outside the key does.
    assert pools.settle("cards", [c[1], c[2], c[4]], [c[3]], lowest, values) == (
        {"kind": "cards", "cards": [c[1], c[4]], "lowest_mana_value": 2, "excluded": []},
        None,
    )
    # A ? that costs no more than the cheapest y, below it or tied with it, could change
    # the key: no key yet.
    assert pools.settle("cards", [c[2], c[3]], [c[4]], lowest, values) == (
        None,
        "1 marked ? costs no more than the cheapest marked y, at mana value 3",
    )
    assert pools.settle("cards", [c[2]], [c[3], c[1]], lowest, values) == (
        None,
        "2 marked ? cost no more than the cheapest marked y, at mana value 3",
    )
    # Half a mana reads as it is.
    key, _ = pools.settle("cards", [c[5], c[2]], [], lowest, values)
    assert key["lowest_mana_value"] == 0.5 and key["cards"] == [c[5]]


def test_an_unsettled_question_is_recorded_without_a_key_and_named_last(
    invented_pools, tmp_path, capsys
):
    mark_every_row(invented_pools, pool_006=("y", "y", "?", "n"), pool_070=("?", "n"))
    capsys.readouterr()
    assert scored(invented_pools, tmp_path) == 0
    said = capsys.readouterr().out.strip().splitlines()
    assert said[-1] == (
        f"Recorded my 11 marks in {tmp_path / 'pool_marks.json'}: 3 pooled questions have "
        "their key, and 2 are unsettled until I settle a row marked ?: questions 6 and 70"
        f"{not_checked_again(invented_pools)}."
    )
    assert said[2] == (
        "  question   6    2 right,   1 wrong,   1 can't tell: unsettled, as 1 marked ? costs no "
        "more than the cheapest marked y, at mana value 3"
    )
    by_number = {
        q["number"]: q for q in json.loads((tmp_path / "pool_marks.json").read_text())["questions"]
    }
    assert "key" not in by_number[6] and "key" not in by_number[70]
    assert by_number[6]["cant_tell"] == [{"id": card_id(4), "name": "Larder Keeper"}]
    assert by_number[70]["unsettled"] == "no row is marked y, and 1 marked ? could be right"
    assert "unsettled" not in by_number[3] and "key" in by_number[3]


def checked(invented_pools, results: Path, **more) -> int:
    """topdeck pools score --check, on the invented records and card files."""
    places = {"data": invented_pools["data"], "files": invented_pools["files"], **more}
    return check_pool_marks(results, **invented_pools["arguments"], **places)


def passed(results: Path) -> str:
    return (
        f"The marks in {results} were made under the question texts, answer forms, rules, "
        "queries and pools the records hold now, cover each pool exactly, and give every key "
        "recorded."
    )


def refused(results: Path, *problems: str) -> list[str]:
    return [
        "Where the record of my marks is not what it should be:",
        *(f"  - {problem}" for problem in problems),
        "",
        f"The marks in {results} don't pass: score the sheets again, or mark again what changed.",
    ]


def test_the_marks_keep_what_they_were_made_under_and_a_check_finds_a_change(
    invented_pools, tmp_path, capsys
):
    mark_every_row(invented_pools)
    assert scored(invented_pools, tmp_path) == 0
    capsys.readouterr()
    results = tmp_path / "pool_marks.json"
    arguments = invented_pools["arguments"]
    assert checked(invented_pools, results) == 0
    assert capsys.readouterr().out.strip() == passed(results)
    by_number = {q["number"]: q for q in invented_pools["chosen_record"]["questions"]}
    by_number[3]["query_sha256"] = "ff" * 32
    by_number[6]["pool"] = by_number[6]["pool"][:3]
    by_number[70]["rule"] = "Right: a rule since changed."
    arguments["chosen_results"].write_text(json.dumps(invented_pools["chosen_record"]))
    invented_pools["rules_record"]["rules"]["sha256"] = "2" * 64
    arguments["rules_results"].write_text(json.dumps(invented_pools["rules_record"]))
    assert checked(invented_pools, results) == 1
    assert capsys.readouterr().out.strip().splitlines() == refused(
        results,
        "question 3: marked under another query",
        "question 6: marked under another pool",
        "question 70: marked under another rule",
        "question 96: marked under another Comprehensive Rules file",
        "question 6: Pantry Sprite is marked right, but is no row of its sheet",
        "it counts 11 marks, not the 10 rows to mark",
        "the rules it rests on are not those the record of what they decide holds",
    )
    assert checked(invented_pools, tmp_path / "none.json") == 1
    assert capsys.readouterr().out.strip() == (
        f"There are no recorded marks to check: {tmp_path / 'none.json'} is not there."
    )


def test_the_marks_keep_the_question_text_and_answer_form_they_were_made_under(
    invented_pools, tmp_path, capsys
):
    mark_every_row(invented_pools)
    assert scored(invented_pools, tmp_path) == 0
    capsys.readouterr()
    results = tmp_path / "pool_marks.json"
    chosen_record = invented_pools["chosen_record"]
    by_number = {q["number"]: q for q in chosen_record["questions"]}
    by_number[3]["text"] = "Are there any green cards that counter a creature spell?"
    invented_pools["arguments"]["chosen_results"].write_text(json.dumps(chosen_record))
    assert checked(invented_pools, results) == 1
    assert capsys.readouterr().out.strip().splitlines() == refused(
        results, "question 3: marked under another question text"
    )
    by_number[70]["answer_form"] = "cards"
    assert pools.stale(
        json.loads(results.read_text()), chosen_record, invented_pools["rules_record"]
    ) == [
        "question 3: marked under another question text",
        "question 70: marked under another answer form",
    ]


def test_a_key_kept_by_the_lowest_mana_value_is_checked_against_the_card_files(
    invented_pools, tmp_path, capsys
):
    """The mana values that decide a key come from the card files, so the check reads them
    there again: a card files pin whose mana value for one card differs gives question 6
    another key, and the check says so."""
    mark_every_row(invented_pools)
    assert scored(invented_pools, tmp_path) == 0
    capsys.readouterr()
    results = tmp_path / "pool_marks.json"
    dearer = [
        {**entry, "cmc": 3.0} if entry["name"] == "Larder Keeper" else entry
        for entry in INVENTED_CARDS
    ]
    files = invented_cards(tmp_path / "dearer", dearer)
    assert checked(invented_pools, results, data=tmp_path / "dearer", files=files) == 1
    assert capsys.readouterr().out.strip().splitlines() == refused(
        results,
        "question 6: its key is not the one its marks give",
        "question 6: the mana values it keeps are not those of the card files",
    )
    (tmp_path / "none").mkdir()
    assert checked(invented_pools, results, data=tmp_path / "none") == 1
    assert capsys.readouterr().out.strip() == (
        f"Scryfall's files aren't all in {tmp_path / 'none'}/. Fetch them with: topdeck cards "
        "fetch --yes"
    )


# Records of marks edited by hand, each with what the check says of it. Question 6 has a row
# marked n here, and a ? that costs more than its cheapest y.
EDITED_BY_HAND = {
    "a card marked n added to a key": (
        lambda record, q: q[6]["key"]["cards"].append(item("Pantry Sprite")),
        ["question 6: its key is not the one its marks give"],
    ),
    "a key set to none while its card stays right": (
        lambda record, q: q[70].update(key={"kind": "none", "excluded": []}),
        ["question 70: its key is not the one its marks give"],
    ),
    "the lists of right and wrong emptied": (
        lambda record, q: q[3].update(right=[], wrong=[]),
        [
            "question 3: 2 of the 3 rows of its sheet are in none of its lists, the first "
            "Bramble // Bloom"
        ],
    ),
    "a card in two lists": (
        lambda record, q: q[3]["wrong"].append(item("Bramble // Bloom")),
        ["question 3: Bramble // Bloom is marked more than once"],
    ),
    "a card that is no row of the sheet": (
        lambda record, q: q[3]["cant_tell"].append(item("Larder Keeper")),
        ["question 3: Larder Keeper is marked ?, but is no row of its sheet"],
    ),
    "a name moved between the rules' lists": (
        lambda record, q: q[96].update(
            by_the_rules={"right": ["Hexcraft", "Whirl"], "wrong": ["Hex-Ward"]}
        ),
        [
            "question 96: its names right and wrong by the rules are not those the record of "
            "what the rules decide holds"
        ],
    ),
    "a mana value changed": (
        lambda record, q: q[6]["mana_values"].update({card_id(1): 1}),
        ["question 6: the mana values it keeps are not those of the card files"],
    ),
    "a dearer ? excluded after all": (
        lambda record, q: q[6]["key"].update(excluded=[item("Bramble // Bloom")]),
        ["question 6: its key is not the one its marks give"],
    ),
    "a key made unsettled": (
        lambda record, q: q[3].update(unsettled=q[3].pop("key") and "a reason of my own"),
        ["question 3: it is recorded as unsettled, but its marks give it a key"],
    ),
    "a count of rows changed": (
        lambda record, q: record.update(marked=12),
        ["it counts 12 marks, not the 11 rows to mark"],
    ),
    "a field the score never writes": (
        lambda record, q: q[70].update(note="settled by hand"),
        ["question 70: its note is not what the records give"],
    ),
    "the questions in another order": (
        lambda record, q: record["questions"].reverse(),
        ["it is not, field for field, the record the score writes from its marks"],
    ),
}


@pytest.mark.parametrize("edit", EDITED_BY_HAND)
def test_a_record_of_marks_edited_by_hand_is_refused_naming_what_differs(
    edit, invented_pools, tmp_path, capsys
):
    """The check builds each key again from the marks recorded, with the same settle() and
    the mana values of the card files, and checks that the lists of marks cover each pool
    exactly and that question 96's names by the rules are those the rules decided: a record
    edited by hand, even with every fingerprint whole, is refused."""
    mark_every_row(invented_pools, pool_006=("?", "y", "y", "n"))
    assert scored(invented_pools, tmp_path) == 0
    capsys.readouterr()
    results = tmp_path / "pool_marks.json"
    assert checked(invented_pools, results) == 0
    assert capsys.readouterr().out.strip() == passed(results)
    record = json.loads(results.read_text())
    change, problems = EDITED_BY_HAND[edit]
    change(record, {q["number"]: q for q in record["questions"]})
    results.write_text(json.dumps(record, indent=2))
    assert checked(invented_pools, results) == 1
    assert capsys.readouterr().out.strip().splitlines() == refused(results, *problems)


def test_a_question_mark_dearer_than_the_cheapest_y_counts_as_outside_the_key(
    invented_pools, tmp_path, capsys
):
    """On a question keyed by the lowest mana value, a ? that costs more than the cheapest
    y can never join the key, whatever it becomes, so it is not excluded: an answer that
    names it is wrong, as one naming any card outside the key is. It stays in my marks as
    can't tell. A ? that costs no more than the cheapest y could join the key, so the
    question waits for it."""
    mark_every_row(invented_pools, pool_006=("?", "n", "n", "y"))
    capsys.readouterr()
    assert scored(invented_pools, tmp_path) == 0
    assert capsys.readouterr().out.strip().splitlines()[2] == (
        "  question   6    1 right,   2 wrong,   1 can't tell: its key holds 1 at mana value 2; "
        "1 marked ? costs more, so counts as outside it"
    )
    question = {
        q["number"]: q for q in json.loads((tmp_path / "pool_marks.json").read_text())["questions"]
    }[6]
    assert question["cant_tell"] == [item("Bramble // Bloom")]
    assert question["key"] == {
        "kind": "cards",
        "cards": [item("Pantry Sprite")],
        "lowest_mana_value": 2,
        "excluded": [],
    }
    shutil.rmtree(invented_pools["folder"])
    mark_every_row(invented_pools, pool_006=("n", "n", "?", "y"))
    assert scored(invented_pools, tmp_path) == 0
    question = {
        q["number"]: q for q in json.loads((tmp_path / "pool_marks.json").read_text())["questions"]
    }[6]
    assert question["unsettled"] == (
        "1 marked ? costs no more than the cheapest marked y, at mana value 2"
    )


def test_the_score_decides_question_96_again_where_the_rules_are_here(
    invented_pools, tmp_path, capsys
):
    mark_every_row(invented_pools)
    shutil.copy(invented_pools["rules"], invented_pools["data"])
    capsys.readouterr()
    results = tmp_path / "pool_marks.json"
    assert scored(invented_pools, tmp_path) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        f"Recorded my 11 marks in {results}, with the key of each of the 5 pooled questions."
    )
    results.unlink()
    rules_record = invented_pools["rules_record"]
    assert rules_record["names"][2]["name"] == "Stockwise"
    rules_record["names"][2]["reasons"] = [{"why": "glossary"}]
    rules_results = invented_pools["arguments"]["rules_results"]
    rules_results.write_text(json.dumps(rules_record))
    assert scored(invented_pools, tmp_path) == 1
    assert capsys.readouterr().out.strip().splitlines() == [
        "What the rules decide in question 96's pool differs from its record:",
        "  - Stockwise: mine to mark as recorded, but for other reasons",
        "",
        f"Nothing was recorded: the rules no longer decide question 96's pool as {rules_results} "
        "says. Check it with: topdeck pools rules",
    ]
    assert not results.exists()
    damaged = invented_pools["data"] / invented_pools["pinned"].filename
    damaged.write_text("Rules someone changed.")
    assert scored(invented_pools, tmp_path) == 1
    said = capsys.readouterr().out.strip().splitlines()
    assert said[-1] == (
        f"The local copy of the Comprehensive Rules at {damaged} differs from the pin. Delete "
        "it and fetch it again with: topdeck rules fetch --yes"
    )
    assert not results.exists()


def test_the_marks_must_be_of_the_pool_the_rules_decided(invented_pools, tmp_path, capsys):
    written(invented_pools)
    capsys.readouterr()
    invented_pools["rules_record"]["names"].pop()
    invented_pools["arguments"]["rules_results"].write_text(
        json.dumps(invented_pools["rules_record"])
    )
    assert scored(invented_pools, tmp_path) == 1
    assert capsys.readouterr().out.strip() == (
        "The pools could not be laid out: the record of what the rules decide is not of "
        "question 96's pool as the record of my 108 keeps it."
    )


def test_the_real_pools_give_17_sheets_and_765_rows_to_mark(root):
    sheets = pools.plan(
        json.loads((root / "results/chosen.json").read_text()),
        json.loads((root / "results/pool_rules.json").read_text()),
    )
    sizes = {sheet.number: len(sheet.items) for sheet in sheets}
    assert sizes == {
        3: 16,
        6: 246,
        27: 11,
        31: 36,
        44: 25,
        46: 113,
        49: 9,
        50: 12,
        53: 6,
        55: 5,
        60: 80,
        64: 45,
        70: 45,
        71: 3,
        80: 1,
        83: 53,
        96: 59,
    }
    assert sum(sizes.values()) == 765
