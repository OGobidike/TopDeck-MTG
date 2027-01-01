"""The `topdeck` command."""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import sys
import time
import urllib.request
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

import psycopg

from topdeck import answers as answers_module
from topdeck import (
    baseline,
    claude,
    comprules,
    contenders,
    contest,
    crosscheck,
    embed,
    failures,
    fence,
    final,
    freenumbers,
    graph,
    mend,
    outofscope,
    pools,
    report,
    router,
    runs,
    scales,
    search,
    web,
)
from topdeck import chosen as chosen_module
from topdeck import filters as filters_module
from topdeck import fresh as fresh_module
from topdeck import golden as golden_module
from topdeck import paraphrases as paraphrases_module
from topdeck import tags as tags_module
from topdeck.census import load_cards
from topdeck.ground import (
    CHOSEN,
    CHOSEN_TARGET,
    ORIGINALS,
    changed_originals,
    check_questions,
    read_questions,
)
from topdeck.pages import ANSWERS_PAGE, render_answers
from topdeck.snapshot import (
    ALL_FILES,
    COMPREHENSIVE_RULES,
    DATA_DIR,
    DEFAULT_CARDS,
    FILES,
    ORACLE_CARDS,
    RULINGS,
    SNAPSHOT_DATE,
    SOURCE_FILES,
    SOURCES_SNAPSHOT_DATE,
    BulkFile,
    fetch,
    verify,
)

RESULTS = Path("results/cards.json")


def first_line(error: BaseException) -> str:
    """An error's message, cut to its first line so a verdict stays one plain line."""
    text = str(error).strip().splitlines()
    return text[0] if text else type(error).__name__


def read_record(results: Path) -> tuple[dict | None, str | None]:
    """A recorded result, or the plain reason it can't be read."""
    try:
        recorded = json.loads(results.read_text(encoding="utf-8"))
    except OSError:
        return None, f"There is no record at {results} to check against."
    except ValueError as error:
        return None, f"The record at {results} is not valid JSON: {first_line(error)}."
    if not isinstance(recorded, dict):
        return None, f"The record at {results} is not the shape this command writes."
    return recorded, None


GRAPH_RESULTS = Path("results/graph.json")
ANSWERS_RESULTS = Path("results/answers_2024.json")
SAMPLE_RESULTS = Path("results/art_tag_sample.json")
VERDICTS_RESULTS = Path("results/art_tag_verdicts.json")
GOLDEN_RESULTS = Path("results/golden.json")
GOLDEN_SEALED = Path("sealed/golden-held-back.json")
CHOSEN_RESULTS = Path("results/chosen.json")
OUT_OF_SCOPE_RESULTS = Path("results/out_of_scope.json")
PARAPHRASE_RESULTS = paraphrases_module.PARAPHRASES
PARAPHRASE_SEALED = paraphrases_module.SEALED
FRESH_RESULTS = fresh_module.FRESH
FRESH_SEALED = fresh_module.SEALED
CONTEST_RESULTS = Path("results/contest.json")
CONTEST_2_RESULTS = Path("results/v2-contest.json")
POOL_RULES_RESULTS = Path("results/pool_rules.json")
POOL_MARKS_RESULTS = Path("results/pool_marks.json")


def ground(root: Path) -> int:
    """Run the Phase 0 checks from the repo's root. Returns the exit code."""
    problems = []

    changed = changed_originals(root)
    print(f"The 2024 files: {len(ORIGINALS) - len(changed)} of {len(ORIGINALS)} untouched")
    for path in changed:
        problems.append(f"{path} is missing or changed; it must stay byte for byte as it was")

    try:
        questions = read_questions(root / CHOSEN)
    except OSError as error:
        print(f"Could not read the chosen questions: {error}")
        return 1
    print(f"Chosen questions: {len(questions)} of {CHOSEN_TARGET}")
    problems.extend(check_questions(questions))

    if problems:
        print(f"\n{len(problems)} problem(s):")
        for problem in problems:
            print(f"  - {problem}")
        print("\nThe ground does not hold.")
        return 1
    print("\nThe ground holds.")
    return 0


NUMBERS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}


def megabytes(size: int) -> str:
    return f"{size / 1e6:.1f} MB"


def fetch_cards(
    folder: Path,
    agreed: bool,
    files: tuple[BulkFile, ...] = ALL_FILES,
    open_url: Callable = urllib.request.urlopen,
) -> int:
    """Download the pinned files. Says what they will cost first, and waits for --yes."""
    total = sum(file.packed_bytes for file in files)
    print("Scryfall's pinned files:")
    for file in files:
        held = " (already here)" if (folder / file.filename).is_file() else ""
        print(
            f"  {file.name:14} {megabytes(file.packed_bytes):>9}  {file.snapshot}  "
            f"{file.filename}{held}"
        )
    print(f"  {'In all':14} {megabytes(total):>9}  kept packed in {folder}/, never unpacked")
    if not agreed:
        if all((folder / file.filename).is_file() for file in files):
            print(
                f"\nAll {NUMBERS.get(len(files), len(files))} pinned files are already here; "
                "nothing to download. Run it again with --yes to check their fingerprints."
            )
            return 0
        print("\nNothing was downloaded. Run it again with --yes to fetch them.")
        return 0
    print()
    for file in files:
        held = (folder / file.filename).is_file()
        try:
            fetch(file, folder, open_url)
        except (OSError, ValueError) as error:
            print(f"\nCould not fetch {file.name}: {error}")
            print("Scryfall replaces its files daily, so this pinned one may be gone.")
            return 1
        print(f"  {'already here, verified' if held else 'fetched and verified'}: {file.filename}")
    print(f"\nEvery pinned file is in {folder}/ and matches its fingerprint.")
    return 0


def fetch_rules(
    folder: Path,
    agreed: bool,
    file: BulkFile = COMPREHENSIVE_RULES,
    open_url: Callable = urllib.request.urlopen,
) -> int:
    """Download the pinned Comprehensive Rules, as `topdeck cards fetch` downloads the card
    files: it says what they will cost first, and waits for --yes."""
    held = (folder / file.filename).is_file()
    print("Wizards of the Coast's pinned rules:")
    print(
        f"  {file.name:20} {megabytes(file.packed_bytes):>7} ({file.packed_bytes:,} bytes)  "
        f"effective {file.snapshot}  {file.filename}{' (already here)' if held else ''}"
    )
    print(f"  kept as they come in {folder}/; their text never enters the repo")
    if not agreed:
        if held:
            print(
                "\nThe pinned rules are already here; nothing to download. Run it again with "
                "--yes to check their fingerprint."
            )
            return 0
        print("\nNothing was downloaded. Run it again with --yes to fetch them.")
        return 0
    print()
    if held:
        try:
            verify(folder / file.filename, file)
        except ValueError as error:
            print(f"{error}.")
            print(damaged(folder / file.filename, file))
            return 1
    try:
        fetch(file, folder, open_url)
    except (OSError, ValueError) as error:
        print(f"\nCould not fetch the {file.name}: {error}")
        print("Wizards replaces the rules when they change, so this pinned file may be gone.")
        return 1
    print(f"  {'already here, verified' if held else 'fetched and verified'}: {file.filename}")
    print(f"\nThe pinned {file.name} are in {folder}/ and match their fingerprint.")
    return 0


def damaged(path: Path, file: BulkFile) -> str:
    """What to do about a local copy of the rules that is not the pinned file."""
    return (
        f"The local copy of the {file.name} at {path} differs from the pin. Delete it and "
        "fetch it again with: topdeck rules fetch --yes"
    )


def show(census: dict) -> None:
    print(f"Scryfall's files of {census['snapshot']}:")
    print(f"  {census['entries']:>7,} entries in Oracle Cards")
    print(f"  {census['printings']:>7,} printings in Default Cards")
    print(f"  {census['cards']:>7,} count as cards\n")
    print("Left out, and why:")
    for reason, number in census["left_out"].items():
        print(f"  {number:>7,}  {reason}")


def count_cards(
    folder: Path,
    results: Path,
    write: bool,
    files: tuple[BulkFile, BulkFile] = FILES,
) -> int:
    """Apply the rule for what counts as a card, and check the count against the record."""
    if not files_are_in_place(folder, files):
        return 1

    _, census = load_cards(folder, *files)
    show(census)

    if write:
        results.parent.mkdir(parents=True, exist_ok=True)
        results.write_text(json.dumps(census, indent=2) + "\n", encoding="utf-8")
        print(f"\nRecorded in {results}.")
        return 0

    recorded, problem = read_record(results)
    if problem:
        print(f"\n{problem}")
        return 1
    differences = [
        f"{key}: counted {census.get(key)!r}, recorded {recorded.get(key)!r}"
        for key in sorted(set(census) | set(recorded))
        if census.get(key) != recorded.get(key)
    ]
    if differences:
        print("\nWhere it differs:")
        for difference in differences:
            print(f"  - {difference}")
        print(f"\nThe count does not match {results}.")
        return 1
    print(f"\nEvery number matches {results}.")
    return 0


def files_are_in_place(folder: Path, files: tuple[BulkFile, ...]) -> bool:
    """Check the pinned files are there and whole, and say so plainly if not."""
    try:
        for file in files:
            verify(folder / file.filename, file)
    except OSError:
        print(
            f"Scryfall's files aren't all in {folder}/. Fetch them with: topdeck cards fetch --yes"
        )
        return False
    except ValueError as error:
        print(error)
        return False
    return True


def build_graph(
    folder: Path,
    url: str | None = None,
    schema: str = graph.SCHEMA,
    files: tuple[BulkFile, BulkFile] = FILES,
    sources: tuple[BulkFile, BulkFile, BulkFile] = SOURCE_FILES,
) -> int:
    """Load the cards that count, their real printings, their rulings and every link."""
    if not files_are_in_place(folder, (*files, *sources)):
        return 1
    try:
        connection = graph.connect(url)
    except graph.DatabaseUnreachable as error:
        print(error)
        return 1
    try:
        cards, _ = load_cards(folder, *files)
        printings = graph.read_printings(folder, cards, files[1])
        extra = graph.read_sources(folder, cards, printings, sources)
        with connection:
            # The views of a run that was cut off hold on to the graph's tables.
            in_use = fence.take_down(connection)
            connection.commit()
            if in_use:
                print(
                    "A contest is asking its questions of this graph now, or one that ended left a "
                    f"query running. Build it once that ends. {END_A_QUERY}"
                )
                return 1
            counts = graph.build(connection, cards, printings, schema, extra)
    except graph.AnswerLost as lost:
        print(
            "Every card and link is loaded, but the database went before it said whether the new "
            f"graph took the old one's place, so it may have: {lost}. To check the graph that is "
            "there, run: topdeck graph count"
        )
        return 1
    except (psycopg.Error, ValueError, KeyError) as error:
        print(
            f"The graph was not built, and any graph already there is unchanged: "
            f"{first_line(error)}"
        )
        return 1
    given = sum(counts[table] for table in graph.GIVEN_LINK_TABLES)
    community = sum(counts[table] for table in graph.COMMUNITY_LINK_TABLES)
    print(
        f"The graph is built: {counts['cards']:,} cards, {counts['printings']:,} printings, "
        f"{counts['rulings']:,} rulings, {given:,} official links and "
        f"{community:,} community ones."
    )
    return 0


# How the record's keys are said on screen.
SAID = {
    "given links": "official links",
    "rulings": "rulings",
    "oracle tags": "Oracle Tags",
    "art tags": "Art Tags",
}


def count_graph(
    results: Path, write: bool, url: str | None = None, schema: str = graph.SCHEMA
) -> int:
    """Count every table of the graph, and check the counts against the record."""
    try:
        connection = graph.connect(url)
    except graph.DatabaseUnreachable as error:
        print(error)
        return 1
    try:
        with connection:
            waiting = graph.not_ready(connection, schema)
            if waiting:
                print(waiting)
                return 1
            counts = graph.count(connection, schema)
            reach = graph.coverage(connection, schema)
            read = graph.files_read(connection, schema)
            left_out = graph.skipped(connection, schema)
            by_method = graph.methods(connection, schema)
            unlinked = graph.unlinked_tags(connection, schema)
    except (psycopg.Error, ValueError) as error:
        print(f"The graph could not be counted: {first_line(error)}")
        return 1

    print("The graph holds:")
    for table in graph.THING_TABLES:
        print(f"  {counts[table]:>9,}  {table}")
    print("\nIts official links:")
    for table in graph.GIVEN_LINK_TABLES:
        print(f"  {counts[table]:>9,}  {table}")
    print("\nIts community links:")
    for table in graph.COMMUNITY_LINK_TABLES:
        print(f"  {counts[table]:>9,}  {table}")
    print(f"\nOf the {counts['cards']:,} cards, how many each source reaches:")
    for name, cards in reach.items():
        share = f" ({cards / counts['cards']:.1%})" if counts["cards"] else ""
        print(f"  {cards:>9,}  {SAID.get(name, name)}{share}")
    if left_out:
        print("\nRead from the files but not loaded, and why:")
        for what, reasons in left_out.items():
            for reason, rows in reasons.items():
                print(f"  {rows:>9,}  {what}: {reason}")
    print("\nTags kept so the tag tree stays whole, though no loaded link uses them:")
    for name, tags in unlinked.items():
        print(f"  {tags:>9,}  {SAID.get(name, name)}")

    found = {
        "snapshot": SNAPSHOT_DATE,
        "sources_snapshot": SOURCES_SNAPSHOT_DATE,
        "tables": counts,
        "coverage": reach,
        "files_read": read,
        "skipped": left_out,
        "methods": by_method,
        "unlinked_tags": unlinked,
    }
    if write:
        results.parent.mkdir(parents=True, exist_ok=True)
        results.write_text(json.dumps(found, indent=2) + "\n", encoding="utf-8")
        print(f"\nRecorded in {results}.")
        return 0
    recorded, problem = read_record(results)
    if problem:
        print(f"\n{problem}")
        return 1
    tables_recorded = recorded.get("tables")
    if not isinstance(tables_recorded, dict):
        print(f"\nThe record at {results} has no table counts to check against.")
        return 1
    differences = [
        f"{table}: counted {counts.get(table)!r}, recorded {tables_recorded.get(table)!r}"
        for table in sorted(set(counts) | set(tables_recorded))
        if counts.get(table) != tables_recorded.get(table)
    ]
    for key in sorted(set(found) - {"tables"}):
        if found[key] != recorded.get(key):
            differences.append(f"{key}: counted {found[key]!r}, recorded {recorded.get(key)!r}")
    if differences:
        print("\nWhere it differs:")
        for difference in differences:
            print(f"  - {difference}")
        print(f"\nThe graph does not match {results}.")
        return 1
    print(f"\nEvery number matches {results}.")
    return 0


def answer_2024(
    results: Path,
    page: Path,
    write: bool,
    url: str | None = None,
    schema: str = graph.SCHEMA,
) -> int:
    """Answer the three 2024 questions from the graph, and check them against the record."""
    try:
        connection = graph.connect(url)
    except graph.DatabaseUnreachable as error:
        print(error)
        return 1
    try:
        with connection:
            waiting = graph.not_ready(connection, schema)
            if waiting:
                print(waiting)
                return 1
            found = answers_module.answer(connection, schema)
    except (psycopg.Error, ValueError, KeyError) as error:
        print(f"The questions could not be answered: {first_line(error)}")
        return 1

    one, two = found["elves_and_goblins"], found["artists"]
    elf, goblin = one["elves_green"], one["goblins_red"]
    if elf and goblin:
        print(
            f"Elves: {elf['with_colour']:,} of {elf['cards']:,} are green, "
            f"{elf['lift']:.2f} times the share among all creatures."
        )
        print(
            f"Goblins: {goblin['with_colour']:,} of {goblin['cards']:,} are red, "
            f"{goblin['lift']:.2f} times the share among all creatures."
        )
    if two["by_printings"]:
        leader = two["by_printings"][0]
        rank = leader["rank_2024"] if leader["rank_2024"] is not None else "not ranked"
        print(
            f"Artists: {leader['artist']} leads with {leader['printings']:,} printings, "
            f"{leader['basic_lands']:,} of them basic lands; the 2024 way ranks them {rank}."
        )

    if write:
        results.parent.mkdir(parents=True, exist_ok=True)
        results.write_text(json.dumps(found, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(render_answers(found), encoding="utf-8")
        print(f"\nRecorded in {results} and written up in {page}.")
        return 0
    recorded, problem = read_record(results)
    if problem:
        print(f"\n{problem}")
        return 1
    problems = answers_module.differences(found, recorded)
    if problems:
        print("\nWhere it differs:")
        for problem in problems[:20]:
            print(f"  - {problem}")
        print(f"\nThe answers do not match {results}.")
        return 1
    print(f"\nEvery answer matches {results}.")
    return 0


def sample_tags(
    results: Path,
    write: bool,
    url: str | None = None,
    schema: str = graph.SCHEMA,
    table: Path | None = None,
) -> int:
    """Draw the 50 art tags to check by eye, and check the draw against the record."""
    try:
        connection = graph.connect(url)
    except graph.DatabaseUnreachable as error:
        print(error)
        return 1
    try:
        with connection:
            waiting = graph.not_ready(connection, schema)
            if waiting:
                print(waiting)
                return 1
            found = tags_module.sample(connection, schema)
    except (psycopg.Error, ValueError, KeyError) as error:
        print(f"The art tags could not be drawn: {first_line(error)}")
        return 1

    weights = ", ".join(
        f"{sum(row['weight'] == weight for row in found['sample'])} {weight.replace('_', ' ')}"
        for weight in graph.WEIGHTS
    )
    print(f"Drew {len(found['sample'])} art tags to check by eye: {weights}.")
    if table is not None:
        table.parent.mkdir(parents=True, exist_ok=True)
        table.write_text(tags_module.table(found), encoding="utf-8")
        print(f"The table to mark by hand is in {table}.")
    kept = tags_module.public(found)
    if write:
        results.parent.mkdir(parents=True, exist_ok=True)
        results.write_text(json.dumps(kept, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\nRecorded in {results}.")
        return 0
    recorded, problem = read_record(results)
    if problem:
        print(f"\n{problem}")
        return 1
    if kept != recorded:
        print(f"\nThe draw does not match {results}.")
        return 1
    print(f"\nThe draw matches {results}.")
    return 0


def build_golden(
    results: Path,
    write: bool,
    url: str | None = None,
    schema: str = graph.SCHEMA,
    folder: Path = golden_module.TEMPLATES,
    sealed_file: Path = GOLDEN_SEALED,
    cross_check: bool = False,
    data: Path = DATA_DIR,
    files: tuple[BulkFile, BulkFile, BulkFile] = (ORACLE_CARDS, DEFAULT_CARDS, RULINGS),
) -> int:
    """Fill every template from the graph with its true answer, and check the record: the
    tuning questions whole, the held-back half by its hash. With --write, the record
    is written, and the held-back questions in full go to a file Git ignores.

    With --cross-check, and always with --write, every true answer, held-back ones
    included, is also worked out again straight from the card files, without the
    database, and must match the build. The record keeps how many were checked."""
    library = golden_module.load(folder)
    wrong = golden_module.problems(library)
    if wrong:
        print(f"The templates in {folder} are not ready:")
        for problem in wrong[:20]:
            print(f"  - {problem}")
        print("\nNo question was filled.")
        return 1
    try:
        connection = graph.connect(url)
    except graph.DatabaseUnreachable as error:
        print(error)
        return 1
    try:
        # The build only reads, so the connection is read-only: no proving query can write.
        connection.read_only = True
        with connection:
            waiting = graph.not_ready(connection, schema)
            if waiting:
                print(waiting)
                return 1
            found = golden_module.build(connection, library, schema)
    except (psycopg.Error, ValueError, KeyError) as error:
        print(f"The questions could not be filled: {first_line(error)}")
        return 1
    full = found
    found, sealed = golden_module.seal(full)

    counts = golden_module.tally(found)
    tuning = sum(side["tuning"] for side in counts.values())
    held_back = sum(side["held_back"] for side in counts.values())
    print(
        f"Filled {len(library.templates)} templates into {len(found['questions'])} questions, "
        f"{tuning} for tuning and {held_back} held back:"
    )
    for kind, side in counts.items():
        print(
            f"  {kind.replace('_', ' '):<11} {side['tuning'] + side['held_back']:>3}"
            f"  ({side['tuning']} tuning, {side['held_back']} held back)"
        )

    outcome = None
    if write or cross_check:
        outcome = cross_check_golden(full, data, files)
        if outcome is None:
            return 1
        if write and outcome.differences:
            print("\nNothing was recorded: the card files give other true answers.")
            return 1
    if write:
        found["cross_checked"] = {
            "questions": outcome.checked,
            "templates": len(outcome.templates),
        }
        for path, what in ((results, found), (sealed_file, sealed)):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(what, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\nThe held-back questions are sealed in {sealed_file}, which Git ignores.")
        print(f"Recorded in {results}.")
        return 0
    recorded, problem = read_record(results)
    if problem:
        print(f"\n{problem}")
        return 1
    problems = golden_module.differences(found, recorded)
    if problems:
        print("\nWhere it differs:")
        for difference in problems[:20]:
            print(f"  - {difference}")
        print(f"\nThe true answers do not match {results}.")
        return 1
    print(
        f"\nEvery true answer matches {results}: the tuning questions whole, "
        "the held-back half by its hash."
    )
    if outcome is None:
        return 0
    expected = (recorded.get("cross_checked") or {}).get("questions")
    if outcome.differences:
        print(
            f"{len(outcome.differences)} of the {outcome.checked} true answers worked out "
            "again straight from the card files do not match the build."
        )
        return 1
    if outcome.checked != expected:
        said = "records no cross-check" if expected is None else f"says {expected} were checked"
        print(
            f"All {outcome.checked} true answers worked out again straight from the card files "
            f"match the build, but {results} {said}."
        )
        return 1
    print(
        f"All {outcome.checked} true answers worked out again straight from the card files, "
        "without the database, match the build."
    )
    return 0


def cross_check_golden(
    full: dict, data: Path, files: tuple[BulkFile, BulkFile, BulkFile]
) -> crosscheck.Outcome | None:
    """Work out every true answer of a whole build again from the card files, and say
    where they differ. None, after a plain line, when the files can't be read."""
    missing = [file.filename for file in files if not (data / file.filename).is_file()]
    if missing:
        print(
            f"\nNothing was worked out again: {missing[0]} is not in {data}/. "
            "Fetch the files with: uv run topdeck cards fetch --yes"
        )
        return None
    try:
        facts = crosscheck.read_facts(data, *files)
    except (OSError, ValueError, KeyError) as error:
        print(f"\nThe card files could not be read: {first_line(error)}")
        return None
    outcome = crosscheck.cross_check(facts, full)
    total = len(full["questions"])
    verdict = (
        f"{len(outcome.differences)} differ from the build"
        if outcome.differences
        else "each matches the build"
    )
    print(
        f"\nWorked out {outcome.checked} of the {total} true answers again, from "
        f"{len(outcome.templates)} templates, straight from the card files: {verdict}."
    )
    if outcome.differences:
        print("Where the card files differ from the build:")
        for difference in outcome.differences[:20]:
            print(f"  - {difference}")
    return outcome


def read_facts_or_say(data: Path, files: tuple[BulkFile, BulkFile, BulkFile]):
    """The facts the second check reads from the card files, or None after a plain line
    saying why they can't be read."""
    missing = [file.filename for file in files if not (data / file.filename).is_file()]
    if missing:
        print(
            f"\nNothing was worked out again: {missing[0]} is not in {data}/. "
            "Fetch the files with: uv run topdeck cards fetch --yes"
        )
        return None
    try:
        return crosscheck.read_facts(data, *files)
    except (OSError, ValueError, KeyError) as error:
        print(f"\nThe card files could not be read: {first_line(error)}")
        return None


def build_on_the_graph(url: str | None, schema: str, build: Callable, what: str):
    """Run a build over the graph on a read-only connection. The build, or None after a
    plain line saying why it could not be made."""
    try:
        connection = graph.connect(url)
    except graph.DatabaseUnreachable as error:
        print(error)
        return None
    try:
        # The build only reads, so the connection is read-only: no query can write.
        connection.read_only = True
        with connection:
            waiting = graph.not_ready(connection, schema)
            if waiting:
                print(waiting)
                return None
            return build(connection)
    except (psycopg.Error, ValueError, KeyError) as error:
        print(f"{what} could not be built: {first_line(error)}")
        return None


def build_chosen(
    results: Path,
    write: bool,
    url: str | None = None,
    schema: str = graph.SCHEMA,
    scoring_file: Path = chosen_module.SCORING,
    templates: Path = golden_module.TEMPLATES,
    page: Path = CHOSEN,
    cross_check: bool = False,
    data: Path = DATA_DIR,
    files: tuple[BulkFile, BulkFile, BulkFile] = (ORACLE_CARDS, DEFAULT_CARDS, RULINGS),
) -> int:
    """Build how each of my 108 chosen questions is scored, from the graph, and check the
    record: every proved key rebuilt by its query, every ruling a key names found again,
    and every pool gathered again. With --write, the record is written.

    With --cross-check, and always with --write, every proved key and every ruling a key
    names is also worked out again straight from the card files, without the database."""
    try:
        scoring = chosen_module.load(scoring_file)
        library = golden_module.load(templates)
        questions = read_questions(page)
    except (OSError, ValueError, KeyError) as error:
        print(f"The scoring could not be read: {first_line(error)}")
        return 1
    wrong = chosen_module.problems(scoring, questions, library)
    if wrong:
        print(f"The scoring in {scoring_file} is not ready:")
        for problem in wrong[:20]:
            print(f"  - {problem}")
        print("\nNo key was built.")
        return 1
    meanings = chosen_module.meanings_of(scoring, library)
    found = build_on_the_graph(
        url,
        schema,
        lambda connection: chosen_module.build(connection, scoring, meanings, schema),
        "The keys",
    )
    if found is None:
        return 1
    counts = chosen_module.tally(found)
    cited = chosen_module.citations(found)
    print(f"Scored my {len(found['questions'])} chosen questions six ways:")
    said = {
        "proved": "each key proved by its query",
        "pooled": f"{chosen_module.pool_job(found):,} cards or names gathered for me to mark",
        "ruling": f"{len(cited)} rulings named in the keys, each found in the graph",
        "labelled": "each with the rule I label by",
        "cite or decline": "each with why nothing in the graph settles it",
        "out of scope": "each with why it can't be answered",
    }
    for method in chosen_module.METHODS:
        print(f"  {method:<16} {counts[method]:>3}  {said[method]}")

    outcome = None
    if write or cross_check:
        facts = read_facts_or_say(data, files)
        if facts is None:
            return 1
        outcome = crosscheck.cross_check_chosen(facts, found)
        keys, citations = outcome
        print(
            f"\nWorked out {keys.checked} proved keys and {citations.checked} citations again, "
            "straight from the card files."
        )
        for difference in (keys.differences + citations.differences)[:20]:
            print(f"  - {difference}")
        if write and (keys.differences or citations.differences):
            print("\nNothing was recorded: the card files give other keys.")
            return 1
    if write:
        keys, citations = outcome
        found["cross_checked"] = {"proved": keys.checked, "citations": citations.checked}
        results.parent.mkdir(parents=True, exist_ok=True)
        results.write_text(json.dumps(found, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\nRecorded in {results}.")
        return 0
    recorded, problem = read_record(results)
    if problem:
        print(f"\n{problem}")
        return 1
    problems = chosen_module.differences(found, recorded)
    if problems:
        print("\nWhere it differs:")
        for difference in problems[:20]:
            print(f"  - {difference}")
        print(f"\nThe keys do not match {results}.")
        return 1
    print(
        f"\nEvery key matches {results}: {counts['proved']} proved keys rebuilt, "
        f"{len(cited)} rulings found in the graph and {counts['pooled']} pools gathered again."
    )
    if outcome is None:
        return 0
    keys, citations = outcome
    expected = recorded.get("cross_checked") or {}
    if keys.differences or citations.differences:
        print(
            f"{len(keys.differences) + len(citations.differences)} worked out again straight "
            "from the card files do not match the build."
        )
        return 1
    if expected != {"proved": keys.checked, "citations": citations.checked}:
        print(
            f"All {keys.checked} proved keys and {citations.checked} citations worked out "
            f"again match the build, but {results} records another cross-check."
        )
        return 1
    print(
        f"All {keys.checked} proved keys and {citations.checked} citations worked out again "
        "straight from the card files, without the database, match the build."
    )
    return 0


def build_out_of_scope(
    results: Path,
    write: bool,
    url: str | None = None,
    schema: str = graph.SCHEMA,
    questions_file: Path = outofscope.OUT_OF_SCOPE,
    bank_file: Path = outofscope.BANK,
    page: Path = CHOSEN,
    cross_check: bool = False,
    data: Path = DATA_DIR,
    files: tuple[BulkFile, BulkFile, BulkFile] = (ORACLE_CARDS, DEFAULT_CARDS, RULINGS),
) -> int:
    """Check the out-of-scope questions and the banked rules questions against the graph:
    every premise of the first, and every ruling and rules text that settles the second.
    With --write, the record is written. With --cross-check, and always with --write,
    the same is checked again straight from the card files, without the database."""
    try:
        written = outofscope.load(questions_file, bank_file)
        questions = read_questions(page)
    except (OSError, ValueError, KeyError) as error:
        print(f"The out-of-scope questions could not be read: {first_line(error)}")
        return 1
    wrong = outofscope.problems(written, questions)
    if wrong:
        print("The out-of-scope questions are not ready:")
        for problem in wrong[:20]:
            print(f"  - {problem}")
        print("\nNothing was checked against the graph.")
        return 1
    found = build_on_the_graph(
        url,
        schema,
        lambda connection: outofscope.build(connection, written, schema),
        "The out-of-scope questions",
    )
    if found is None:
        return 1
    kinds = ", ".join(f"{n} on {kind}" for kind, n in found["kinds"].items())
    bank_cited = sum(
        len(part["rulings"]) + len(part["texts"]) for q in found["bank"] for part in q["parts"]
    )
    print(
        f"{len(found['questions'])} out-of-scope questions, {kinds}: every premise holds "
        "in the graph."
    )
    print(
        f"{len(found['bank'])} banked rules questions, settled by {bank_cited} rulings and "
        "rules texts, each found in the graph."
    )
    outcome = None
    if write or cross_check:
        facts = read_facts_or_say(data, files)
        if facts is None:
            return 1
        outcome = crosscheck.cross_check_out_of_scope(facts, found)
        print(
            f"\nChecked {outcome.checked} questions and citations again, straight from the "
            "card files."
        )
        for difference in outcome.differences[:20]:
            print(f"  - {difference}")
        if write and outcome.differences:
            print("\nNothing was recorded: the card files say otherwise.")
            return 1
    if write:
        results.parent.mkdir(parents=True, exist_ok=True)
        results.write_text(json.dumps(found, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\nRecorded in {results}.")
        return 0
    recorded, problem = read_record(results)
    if problem:
        print(f"\n{problem}")
        return 1
    problems = outofscope.differences(found, recorded)
    if problems:
        print("\nWhere it differs:")
        for difference in problems[:20]:
            print(f"  - {difference}")
        print(f"\nThe out-of-scope questions do not match {results}.")
        return 1
    print(
        f"\nThe {len(found['questions'])} out-of-scope questions and the {len(found['bank'])} "
        f"banked ones match {results}."
    )
    if outcome is None:
        return 0
    if outcome.differences:
        print(f"{len(outcome.differences)} checked again from the card files do not hold.")
        return 1
    print(
        f"All {outcome.checked} checked again straight from the card files, without the "
        "database, hold."
    )
    return 0


def read_written(folder: Path) -> dict:
    """What the two helpers wrote for the new questions, by file name."""
    texts = {name: (folder / name).read_text(encoding="utf-8") for name in fresh_module.WRITTEN}
    return {
        name: json.loads(text) if name.endswith(".json") else text for name, text in texts.items()
    }


def asked_before() -> tuple[set[str], list[str]]:
    """The hashes of the rulings that settle a question version 1 asked, and the words of all
    its questions, the opened ones and the paraphrases with them."""
    records = {}
    for name, path in (
        ("golden", GOLDEN_RESULTS),
        ("chosen", CHOSEN_RESULTS),
        ("outside", OUT_OF_SCOPE_RESULTS),
        ("opened", final.OPENED),
        ("reworded", PARAPHRASE_RESULTS),
    ):
        records[name], problem = read_record(path)
        if problem:
            raise ValueError(problem)
    resting = [*records["chosen"]["questions"], *records["outside"]["bank"]]
    used = {
        cite["sha256"]
        for question in resting
        for part in question.get("parts", ())
        for cite in part["rulings"]
    }
    questions = [
        *resting,
        *records["golden"]["questions"],
        *records["outside"]["questions"],
        *records["opened"]["questions"],
    ]
    reworded = [*records["reworded"]["tuning"], *records["opened"]["paraphrases"]]
    asked = [question["text"] for question in questions if "text" in question]
    return used, asked + [one["paraphrase"] for one in reworded]


def check_fresh(
    results: Path,
    sealed_file: Path,
    source: Path | None = None,
    url: str | None = None,
    schema: str = graph.SCHEMA,
) -> int:
    """Check version 2's new questions: the tuning side whole, and against the graph. When the
    sealed file is here the held-back side is checked too, by its hash and against the graph,
    and the rulings are drawn again with the sealed key. Nothing it prints holds a held-back
    question's words.

    With a source, a folder of what the two helpers wrote, the record is made from it."""
    if source is not None:
        try:
            files, (used, asked) = read_written(source), asked_before()
        except (OSError, ValueError) as error:
            print(f"Nothing was recorded: {first_line(error)}")
            return 1
        made = build_on_the_graph(
            url,
            schema,
            lambda connection: fresh_module.make(connection, files, used, asked, schema),
            "The new questions",
        )
        if made is None:
            return 1
        for path, what in zip((results, sealed_file), made, strict=True):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(what, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Recorded in {results}, with the held-back side sealed in {sealed_file}.\n")
    record, problem = read_record(results)
    if problem:
        print(problem)
        return 1
    sealed = None
    if sealed_file.exists():
        sealed, problem = read_record(sealed_file)
        if problem:
            print(problem)
            return 1
        try:
            used, _ = asked_before()
        except ValueError as error:
            print(first_line(error))
            return 1
    wrong = fresh_module.check(record, sealed)
    tuning, held = len(record.get("tuning", [])), len(record.get("held_back", []))
    print(f"{tuning + held} new questions: {tuning} for tuning, {held} held back.")
    if not wrong:

        def on_the_graph(connection):
            found = fresh_module.graph_problems(connection, record["tuning"], schema)
            if sealed is not None:
                drawn = fresh_module.draw_again(connection, sealed["draw_key"], used, schema)
                both = [*record["tuning"], *sealed["questions"]]
                found += fresh_module.draw_problems(drawn, both, record["made"]["rulings"])
                found += fresh_module.graph_problems(connection, sealed["questions"], schema)
                again = fresh_module.template_questions(connection, sealed["templates"], schema)
                theirs = {q["id"]: q for q in sealed["questions"]}
                found += [
                    f"{q['id']}: the graph gives another question or answer"
                    for q in again
                    if theirs.get(q["id"]) != q
                ]
            return found

        wrong = build_on_the_graph(url, schema, on_the_graph, "The new questions")
        if wrong is None:
            return 1
    if wrong:
        print("\nWhere it fails:")
        for difference in wrong[:20]:
            print(f"  - {difference}")
        print(f"\nThe new questions do not match {results}.")
        return 1
    if sealed is None:
        print(
            f"\nThe {tuning} for tuning match {results} and the graph. The {held} held back are "
            f"only listed there: {sealed_file} is not here, so nothing else about them was checked."
        )
        return 0
    print(
        f"\nAll {tuning + held} match {results} and the graph: the {tuning} for tuning whole, "
        f"the {held} held back by their hash."
    )
    return 0


def check_paraphrases(
    results: Path,
    sealed_file: Path,
    golden_results: Path = GOLDEN_RESULTS,
    golden_sealed: Path = GOLDEN_SEALED,
    source: Path | None = None,
) -> int:
    """Check the paraphrase record: the tuning half whole against the golden questions,
    and the held-back half by its ids and, when its sealed file is here, by its hash.

    With a source, the paraphrases in full are read from it, checked, and recorded: the
    tuning half whole, and the held-back half sealed, in a file Git ignores."""
    golden_record, problem = read_record(golden_results)
    if problem:
        print(problem)
        return 1
    golden_held, _ = read_record(golden_sealed)
    if source is not None:
        try:
            written = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            print(f"Nothing was recorded: {source} could not be read: {first_line(error)}")
            return 1
        questions = paraphrases_module.questions_of(golden_record, golden_held)
        held = [q for q in questions.values() if q["split"] == golden_module.HELD_BACK]
        if not held or not all("text" in q for q in held):
            print(
                f"Nothing was recorded: the held-back golden questions are not whole in "
                f"{golden_sealed}, so the held-back paraphrases can't be checked against them."
            )
            return 1
        wrong = paraphrases_module.problems(written, questions)
        if wrong:
            print(f"The paraphrases in {source} are not ready:")
            for difference in wrong[:20]:
                print(f"  - {difference}")
            print("\nNothing was recorded.")
            return 1
        kept = [paraphrases_module.kept(entry, questions) for entry in written]
        record, sealed = paraphrases_module.seal(kept, golden_record)
        for path, what in ((results, record), (sealed_file, sealed)):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(what, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(
            f"Read {len(kept)} paraphrases: {len(record['tuning'])} for tuning and "
            f"{len(record['held_back'])} held back."
        )
        print(f"The held-back paraphrases are sealed in {sealed_file}, which Git ignores.")
        print(f"Recorded in {results}.")
        return 0
    record, problem = read_record(results)
    if problem:
        print(problem)
        return 1
    sealed, _ = read_record(sealed_file)
    wrong = paraphrases_module.check(record, golden_record, sealed, golden_held)
    tuning, held = len(record.get("tuning", [])), len(record.get("held_back", []))
    print(
        f"{tuning + held} paraphrases of golden questions: {tuning} for tuning, {held} held back."
    )
    if wrong:
        print("\nWhere it fails:")
        for difference in wrong[:20]:
            print(f"  - {difference}")
        print(f"\nThe paraphrases do not match {results}.")
        return 1
    if sealed is None:
        print(
            f"\nThe {tuning} tuning paraphrases match {results} whole, and the {held} held "
            f"back match by their ids; {sealed_file} is not here, so their hash was not checked."
        )
        return 0
    print(
        f"\nAll {tuning + held} paraphrases match {results}: the {tuning} for tuning whole, "
        f"the {held} held back by their hash."
    )
    return 0


def rules_are_in_place(folder: Path, file: BulkFile) -> bool:
    """Check the pinned rules are there and whole, and say so plainly if not."""
    try:
        verify(folder / file.filename, file)
    except OSError:
        print(f"The {file.name} aren't in {folder}/. Fetch them with: topdeck rules fetch --yes")
        return False
    except ValueError as error:
        print(f"{error}.")
        print(damaged(folder / file.filename, file))
        return False
    return True


def decide_by_the_rules(
    results: Path,
    write: bool,
    cross_check: bool = False,
    data: Path = DATA_DIR,
    chosen_results: Path = CHOSEN_RESULTS,
    file: BulkFile = COMPREHENSIVE_RULES,
) -> int:
    """Decide question 96's pool by the Comprehensive Rules: each name right by the rules,
    mine to mark, or wrong by the rules, and check it against the record. With --write,
    the record is written.

    With --cross-check, and always with --write, every name is decided again by the same
    rules written a second time, apart from the first, and must fall the same way. That
    catches a slip in the code, not a rule written wrong."""
    chosen_record, problem = read_record(chosen_results)
    if problem:
        print(problem)
        return 1
    try:
        pool = comprules.pool_of(chosen_record)
    except ValueError as error:
        print(f"Nothing was decided: {first_line(error)}, at {chosen_results}.")
        return 1
    if not rules_are_in_place(data, file):
        return 1
    try:
        rules = comprules.read(data / file.filename)
    except (OSError, ValueError) as error:
        print(f"The {file.name} could not be read: {first_line(error)}.")
        return 1
    decided = comprules.tiers(pool["pool"], rules)
    found = comprules.record(decided, rules, pool, file)
    titles, tiers = found["titles"], found["tiers"]
    print(
        f"The {file.name} of {file.snapshot} list {titles['keyword actions']} keyword actions, "
        f"{titles['keyword abilities']} keyword abilities and {titles['ability words']} "
        "ability words."
    )
    print(f"Of question {comprules.QUESTION}'s {len(decided):,} names, each on one card:")
    for tier in comprules.TIERS:
        print(f"  {tiers[tier]:>5,}  {tier}")

    outcome = None
    if write or cross_check:
        try:
            outcome = crosscheck.cross_check_rules(data / file.filename, found)
        except (OSError, ValueError) as error:
            print(f"\nThe rules could not be read the second time: {first_line(error)}.")
            return 1
        verdict = (
            f"{len(outcome.differences)} fall otherwise"
            if outcome.differences
            else "each falls the same way"
        )
        print(
            f"\nDecided {outcome.checked:,} names again by the same rules written a second "
            f"time: {verdict}."
        )
        for difference in outcome.differences[:20]:
            print(f"  - {difference}")
        if write and outcome.differences:
            print("\nNothing was recorded: the rules written a second time decide otherwise.")
            return 1
    if write:
        found["cross_checked"] = outcome.checked
        results.parent.mkdir(parents=True, exist_ok=True)
        results.write_text(json.dumps(found, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\nRecorded in {results}.")
        return 0
    recorded, problem = read_record(results)
    if problem:
        print(f"\n{problem}")
        return 1
    problems = comprules.differences(found, recorded)
    if problems:
        print("\nWhere it differs:")
        for difference in problems[:20]:
            print(f"  - {difference}")
        print(f"\nWhat the rules decide does not match {results}.")
        return 1
    print(
        f"\nEvery name matches {results}: {tiers[comprules.RIGHT]} right by the rules, "
        f"{tiers[comprules.MINE]} mine to mark and {tiers[comprules.WRONG]} wrong by the rules."
    )
    if outcome is None:
        return 0
    if outcome.differences:
        print(
            f"{len(outcome.differences)} of the {outcome.checked:,} names decided again by "
            "the rules written a second time fall otherwise."
        )
        return 1
    if outcome.checked != recorded.get("cross_checked"):
        print(
            f"All {outcome.checked:,} names decided again fall the same way, but {results} "
            "records another cross-check."
        )
        return 1
    print(
        f"All {outcome.checked:,} names, decided again by the same rules written a second "
        "time, fall in the same tier for the same reasons."
    )
    return 0


def read_pool_records(chosen_results: Path, rules_results: Path):
    """The record of my 108 and the record of what the rules decide, with the sheets they
    give, or None after a plain line saying why they can't be read."""
    chosen_record, problem = read_record(chosen_results)
    if problem is None:
        rules_record, problem = read_record(rules_results)
    if problem:
        print(problem)
        return None
    try:
        sheets = pools.plan(chosen_record, rules_record)
    except (ValueError, KeyError, TypeError) as error:
        print(f"The pools could not be laid out: {first_line(error)}.")
        return None
    return chosen_record, rules_record, sheets


def write_sheets(
    folder: Path = pools.SHEETS,
    data: Path = DATA_DIR,
    chosen_results: Path = CHOSEN_RESULTS,
    rules_results: Path = POOL_RULES_RESULTS,
    scoring_file: Path = chosen_module.SCORING,
    files: tuple[BulkFile, BulkFile] = FILES,
) -> int:
    """Write one sheet to mark for each pool, with the card text from the pinned card
    files. A sheet already there that holds marks is never written over."""
    laid_out = read_pool_records(chosen_results, rules_results)
    if laid_out is None:
        return 1
    chosen_record, rules_record, sheets = laid_out
    try:
        scoring = chosen_module.load(scoring_file)
    except (OSError, ValueError, KeyError) as error:
        print(f"The scoring could not be read: {first_line(error)}")
        return 1
    if not files_are_in_place(data, files):
        return 1
    cards = pools.read_cards(data, *files)
    try:
        written = {
            sheet.name: pools.write(sheet, scoring, chosen_record, rules_record, cards)
            for sheet in sheets
        }
    except (ValueError, KeyError) as error:
        print(f"No sheet was written: {first_line(error)}.")
        return 1
    for name in written:
        target = folder / name
        if not target.is_file():
            continue
        try:
            held = target.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            print(
                f"No sheet was written: {target} is already there and is not UTF-8 text, so "
                "I can't tell whether it holds marks. Save it as UTF-8, or move it, first."
            )
            return 1
        if pools.has_marks(held):
            print(
                f"No sheet was written: {target} is already there and holds marks. Move it "
                "first, or write the sheets elsewhere with --folder."
            )
            return 1
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in written.items():
        (folder / name).write_text(text, encoding="utf-8")
    print("The sheets to mark, one for each pool that holds anything:")
    for sheet in sheets:
        print(f"  {sheet.name}  {len(sheet.items):>4} rows  question {sheet.number}")
    rows = sum(len(sheet.items) for sheet in sheets)
    print(f"\nWrote {len(sheets)} sheets to mark in {folder}/: {rows:,} rows, each mark blank.")
    return 0


def rules_checked_again(
    data: Path, file: BulkFile, chosen_record: dict, rules_record: dict, rules_results: Path
) -> bool | None:
    """Decide question 96's pool again by the rules, when they are here, and check it
    against the record of what they decide. True when it matches, None when the rules are
    not here, and False, after a plain line saying why, when it can't be trusted."""
    if not (data / file.filename).exists():
        return None
    if not rules_are_in_place(data, file):
        return False
    try:
        pool = comprules.pool_of(chosen_record)
        rules = comprules.read(data / file.filename)
    except (OSError, ValueError) as error:
        print(f"The {file.name} could not be read: {first_line(error)}.")
        return False
    found = comprules.record(comprules.tiers(pool["pool"], rules), rules, pool, file)
    problems = comprules.differences(found, rules_record)
    if problems:
        print("What the rules decide in question 96's pool differs from its record:")
        for difference in problems[:20]:
            print(f"  - {difference}")
        print(
            f"\nNothing was recorded: the rules no longer decide question 96's pool as "
            f"{rules_results} says. Check it with: topdeck pools rules"
        )
        return False
    return True


def score_pools(
    folder: Path = pools.SHEETS,
    results: Path = POOL_MARKS_RESULTS,
    show_left: bool = False,
    chosen_results: Path = CHOSEN_RESULTS,
    rules_results: Path = POOL_RULES_RESULTS,
    data: Path = DATA_DIR,
    files: tuple[BulkFile, BulkFile] = FILES,
    rules_file: BulkFile = COMPREHENSIVE_RULES,
) -> int:
    """Read my marks back from the sheets and, when every row is marked, record them with
    each pooled question's key, or why it is unsettled. A sheet whose fingerprint line
    shows it was written under another question text, answer form, rule or snapshot of
    the card files, or, with no fingerprint line, whose heading is not the record's words,
    a row that is not the one drawn under its number, or a mark that is not y, n or ? stops
    it. Blank marks stop it too.
    With --left, it only says how many are left on each sheet, and never records.

    Where the pinned rules are here, question 96's pool is decided by them again first and
    must match its record; where they are not, the last line says so."""
    laid_out = read_pool_records(chosen_results, rules_results)
    if laid_out is None:
        return 1
    chosen_record, rules_record, sheets = laid_out
    questions = {q["number"]: q for q in chosen_record["questions"]}
    rechecked = rules_checked_again(data, rules_file, chosen_record, rules_record, rules_results)
    if rechecked is False:
        return 1
    marked = {}
    for sheet in sheets:
        path = folder / sheet.name
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            print(
                f"Nothing was recorded: {path} is not UTF-8 text. Save it as UTF-8 and score again."
            )
            return 1
        except OSError:
            print(
                f"Nothing was recorded: there is no sheet at {path}. Write the sheets with: "
                "topdeck pools sheet"
            )
            return 1
        try:
            question = questions[sheet.number]
            under = pools.sheet_under(question, chosen_record, rules_record)
            marked[sheet.number] = pools.read(sheet, text, question, under)
        except ValueError as error:
            print(f"Nothing was recorded: in {path}, {first_line(error)}.")
            return 1
    total = sum(len(marks) for marks in marked.values())
    blank = {number: pools.left(marks) for number, marks in marked.items()}
    waiting = sum(len(rows) for rows in blank.values())
    if show_left:
        print("Left to mark, sheet by sheet:")
        for sheet in sheets:
            print(f"  {sheet.name}  {len(blank[sheet.number]):>4} of {len(sheet.items):>4}")
        if waiting:
            print(f"\n{waiting:,} of the {total:,} rows are left to mark, so nothing was recorded.")
        else:
            print(
                f"\nAll {total:,} rows are marked; nothing was recorded. Record them with: "
                "topdeck pools score"
            )
        return 0
    if waiting:
        first = next(sheet for sheet in sheets if blank[sheet.number])
        print(
            f"Nothing was recorded: {waiting:,} of the {total:,} rows are not marked yet, the "
            f"first of them row {blank[first.number][0]} of {folder / first.name}. To see "
            "how many are left on each sheet: topdeck pools score --left"
        )
        return 1
    if not files_are_in_place(data, files):
        return 1
    cards = pools.read_cards(data, *files)
    try:
        found = pools.record(
            chosen_record,
            rules_record,
            marked,
            {card_id: card["mana_value"] for card_id, card in cards.items()},
        )
    except ValueError as error:
        print(f"Nothing was recorded: {first_line(error)}.")
        return 1
    results.parent.mkdir(parents=True, exist_ok=True)
    results.write_text(json.dumps(found, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Read {total:,} marks from {len(sheets)} sheets in {folder}/:")
    for question in found["questions"]:
        by_rules = question.get("by_the_rules")
        more = f", and {len(by_rules['right'])} right by the rules" if by_rules else ""
        print(
            f"  question {question['number']:>3}  {len(question['right']):>3} right, "
            f"{len(question['wrong']):>3} wrong, {len(question['cant_tell']):>3} can't tell"
            f"{more}: {said_key(question)}"
        )
    open_questions = pools.unsettled(found)
    keyed = len(found["questions"]) - len(open_questions)
    if open_questions:
        listed = ", ".join(map(str, open_questions[:-1]))
        listed = f"{listed} and {open_questions[-1]}" if listed else str(open_questions[0])
        last = (
            f"Recorded my {total:,} marks in {results}: {keyed} pooled questions have their "
            f"key, and {len(open_questions)} {'is' if len(open_questions) == 1 else 'are'} "
            f"unsettled until I settle a row marked ?: question"
            f"{'s' if len(open_questions) > 1 else ''} {listed}"
        )
    else:
        last = (
            f"Recorded my {total:,} marks in {results}, with the key of each of the "
            f"{keyed} pooled questions"
        )
    if rechecked is None:
        last += (
            f"; what the rules decide in question 96's pool was not checked again, as "
            f"{data / rules_file.filename} is not here"
        )
    print(f"\n{last}.")
    return 0


def said_key(question: dict) -> str:
    """A question's key in a few words, for the score's summary."""
    if "unsettled" in question:
        return f"unsettled, as {question['unsettled']}"
    key = question["key"]
    if key["kind"] == "none":
        return "its key is none"
    held = len(key[key["kind"]])
    at = f" at mana value {key['lowest_mana_value']}" if "lowest_mana_value" in key else ""
    left_out = f", leaving out {len(key['excluded'])} marked ?" if key["excluded"] else ""
    dearer = len(question["cant_tell"]) - len(key["excluded"])
    if dearer:
        said = "costs more, so counts" if dearer == 1 else "cost more, so count"
        left_out += f"; {dearer} marked ? {said} as outside it"
    return f"its key holds {held}{at}{left_out}"


def check_pool_marks(
    results: Path = POOL_MARKS_RESULTS,
    chosen_results: Path = CHOSEN_RESULTS,
    rules_results: Path = POOL_RULES_RESULTS,
    data: Path = DATA_DIR,
    files: tuple[BulkFile, BulkFile] = FILES,
) -> int:
    """Check the record of my marks against the records as they are now and against its
    own marks: each fingerprint of what the marks were made under must still hold, each
    question's lists must cover its sheet exactly, question 96's names by the rules must be
    those the rules decided, and each key must be the one its marks give, built again with
    the mana values of the pinned card files."""
    if not results.is_file():
        print(f"There are no recorded marks to check: {results} is not there.")
        return 1
    records = []
    for path in (results, chosen_results, rules_results):
        found, problem = read_record(path)
        if problem:
            print(problem)
            return 1
        records.append(found)
    marks_record, chosen_record, rules_record = records
    if not files_are_in_place(data, files):
        return 1
    cards = pools.read_cards(data, *files)
    try:
        problems = pools.check(
            marks_record,
            chosen_record,
            rules_record,
            {card_id: card["mana_value"] for card_id, card in cards.items()},
        )
    except (ValueError, KeyError, TypeError) as error:
        print(f"The marks could not be checked: {first_line(error)}.")
        return 1
    if problems:
        print("Where the record of my marks is not what it should be:")
        for problem in problems[:20]:
            print(f"  - {problem}")
        more = f", and {len(problems) - 20} more" if len(problems) > 20 else ""
        print(
            f"\nThe marks in {results} don't pass{more}: score the sheets again, or mark "
            "again what changed."
        )
        return 1
    print(
        f"The marks in {results} were made under the question texts, answer forms, rules, "
        "queries and pools the records hold now, cover each pool exactly, and give every key "
        "recorded."
    )
    return 0


def score_tags(draw_record: Path, verdicts: Path, table: Path | None = None) -> int:
    """Score my verdicts on the 50 drawn art tags, by weight and weighted overall.

    With `table`, the verdicts are first read from the table I marked, and recorded in
    `verdicts`, keyed by picture and tag. Without it, the recorded verdicts are scored."""
    draw, problem = read_record(draw_record)
    if problem:
        print(problem)
        return 1
    if table is not None:
        try:
            marked = tags_module.read_table(draw, table.read_text(encoding="utf-8"))
        except OSError:
            print(f"Nothing was scored: there is no marked table at {table}.")
            return 1
        except (ValueError, KeyError, TypeError) as error:
            print(f"The table at {table} could not be read: {first_line(error)}.")
            return 1
    elif not verdicts.is_file():
        print("To score, mark the table and run: topdeck tags score --table <the table>")
        print(f"Nothing was scored: no verdicts are recorded yet in {verdicts}.")
        return 0
    else:
        marked, problem = read_record(verdicts)
        if problem:
            print(problem)
            return 1
    try:
        found = tags_module.score(draw, marked)
    except (ValueError, KeyError, TypeError) as error:
        print(f"The verdicts could not be scored: {first_line(error)}.")
        return 1
    if table is not None:
        verdicts.parent.mkdir(parents=True, exist_ok=True)
        verdicts.write_text(json.dumps(marked, indent=2) + "\n", encoding="utf-8")
        print(f"Read {len(marked['verdicts'])} verdicts from {table}, recorded in {verdicts}.\n")
    print(f"Marked {found['marked']} of the {found['drawn']} drawn art tags:")
    for weight, row in found["by_weight"].items():
        judged = row["right"] + row["wrong"]
        interval = (
            f" (95% interval {row['share_low']:.0%} to {row['share_high']:.0%})" if judged else ""
        )
        unsure = f", {row['cant_tell']} can't tell" if row["cant_tell"] else ""
        print(
            f"  {tags_module.words(weight):12} {row['right']:>3} of {judged:>3} "
            f"right{interval}{unsure}"
        )
    if found["overall"] is None and found["marked"] < found["drawn"]:
        print(f"\nThe score is not final: {found['drawn'] - found['marked']} are still unmarked.")
        return 0
    if found["overall"] is None:
        print(f"\nNothing was scored: none of the {found['drawn']} could be judged.")
        return 0
    overall = found["overall"]
    verdict = "clears" if found["clears_the_bar"] else "misses"
    print(
        f"\nWeighted by the art tags of each weight in the graph, the verdicts are worth "
        f"about {overall['worth_about']} labels. Marked can't tell, and left out: "
        f"{found['cant_tell']}."
    )
    print(
        f"{overall['share_right']:.1%} are right (95% interval {overall['share_low']:.0%} to "
        f"{overall['share_high']:.0%}), which {verdict} the bar of {found['bar']:.0%}."
    )
    return 0


SEARCH_RESULTS = Path("results/search.json")
SAMPLE_SIZE = 1000
SAY_EVERY = 20  # seconds between two lines of a build's progress
INTERRUPTED = 130  # what a shell calls a command stopped by Ctrl+C
END_A_QUERY = "To end such a query: docker compose restart database"


def sample_size(text: str) -> int:
    """The N of --sample and --first: a whole number above nought. Nought must never mean all."""
    try:
        size = int(text)
    except ValueError:
        size = 0
    if size < 1:
        raise argparse.ArgumentTypeError(f"N is a whole number above nought, not {text!r}")
    return size


def search_model(agreed: bool, make: Callable = embed.FastEmbedder) -> int:
    """Say whether the embedding model is cached, and download it only with --yes."""
    try:
        path = make().file()
        verdict = "is already here, so nothing was downloaded"
    except KeyboardInterrupt:
        print("\nStopped. Nothing was downloaded.")
        return INTERRUPTED
    except embed.ModelNotCached:
        print(f"The embedding model, {embed.MODEL}, is not in {embed.cache_dir()}.")
        print(
            f"It is about {embed.DOWNLOAD_MB} MB, from Hugging Face, and stays in that folder "
            "for every project that uses it."
        )
        if not agreed:
            print("\nNothing was downloaded. Run it again with --yes to fetch it.")
            return 0
        try:
            path = make(download=True).file()
        except KeyboardInterrupt:
            print("\nStopped. The model was not downloaded.")
            return INTERRUPTED
        except embed.ModelNotReady as error:
            print(f"\n{error}")
            return 1
        except Exception as error:
            # The download runs through three libraries, and each raises errors of its own.
            print(f"\nThe model was not downloaded: {first_line(error)}")
            return 1
        verdict = "is downloaded"
        print()
    except embed.ModelNotReady as error:
        print(error)
        return 1
    # Nothing is left to stop, so a Ctrl+C now comes too late, and the verdict is still said.
    with embed.ctrl_c_held_back():
        print(f"  {megabytes(path.stat().st_size)}  {path}")
        print(f"  SHA-256 {embed.fingerprint(path)}, as pinned")
        print(f"The embedding model, {embed.MODEL}, {verdict}.")
    return 0


def _ready_embedder(make: Callable) -> tuple[object, str] | tuple[None, None]:
    """The model, loaded from the cache, and its file's fingerprint; or None, said why."""
    try:
        embedder = make()
        return embedder, embed.fingerprint(embedder.file())
    except embed.ModelNotReady as error:
        print(error)
        return None, None


def _search_ready(
    connection: psycopg.Connection, embedder, model_file: str, graph_schema: str, schema: str
) -> bool:
    """Whether the contenders can be handed what they need, or False, said why. From then on each
    read ends by itself, so a run of many minutes holds nothing open."""
    search.prepare(connection)
    waiting_for = search.not_ready(connection, embedder, model_file, graph_schema, schema)
    if waiting_for:
        print(waiting_for)
        return False
    connection.commit()
    connection.autocommit = True
    return True


def _build_progress() -> Callable[[int, int, float], None]:
    """Says how far a build is, every SAY_EVERY seconds and at its end."""
    started = said = time.perf_counter()

    def say(done: int, total: int, share: float) -> None:
        nonlocal said
        now = time.perf_counter()
        if done == total or now - said >= SAY_EVERY:
            said = now
            print(
                f"  {share:4.0%} of the text, {done:,} of the {total:,} passages, "
                f"{now - started:,.0f} s",
                flush=True,
            )

    return say


def _say_waiting(users: list[int]) -> None:
    """Says why a build that has embedded everything hasn't ended."""
    who = f" (PostgreSQL process {', '.join(map(str, users))})" if users else ""
    print(
        f"  Every passage is embedded, and the old search is still in use{who}. The new one "
        "takes its place as soon as that ends.",
        flush=True,
    )


def _say_too_late() -> None:
    """Says why Ctrl+C doesn't stop a build that is down to its last step."""
    print(
        "\n  Too late to stop: the new search is taking the old one's place. If nothing more is "
        "said, the database has stopped answering: close this window, and to see which search is "
        "there, run: topdeck search check",
        flush=True,
    )


def build_search(
    sample: int | None,
    url: str | None = None,
    graph_schema: str = graph.SCHEMA,
    schema: str = search.SCHEMA,
    make: Callable = embed.FastEmbedder,
) -> int:
    """Embed every passage and store it, or, with --sample, time a sample and say what the
    whole build would take, keeping nothing."""
    ended: list[dict | graph.AnswerLost] = []
    try:
        with graph.connect(url) as connection:
            waiting = graph.not_ready(connection, graph_schema)
            if waiting:
                print(waiting)
                return 1
            embedder, model_file = _ready_embedder(make)
            if embedder is None:
                return 1
            search.prepare(connection)
            if sample is not None:
                print("Timing a sample, which is thrown away once it is measured.", flush=True)
                timed = search.time_sample(connection, embedder, sample, graph_schema, schema)
                minutes = timed["scaled_seconds"] / 60
                print(
                    f"Timed on {timed['sample']:,} of the {timed['passages']:,} passages, "
                    "spread evenly through them:"
                )
                print(
                    f"  embedding and storing them took {timed['seconds']:.1f} s, and they take "
                    f"{megabytes(timed['bytes'])} in the database."
                )
                print(
                    f"Scaled to all {timed['passages']:,}: about {minutes:.0f} minutes, and no "
                    f"more than about {timed['scaled_bytes'] / 1e6:,.0f} MB, as the word index "
                    "packs closer the more it holds."
                )
                print("The sample is timed, and none of its passages were kept.")
                return 0
            total = len(search.read_passages(connection, graph_schema))
            print(
                f"Embedding {total:,} passages with {embed.MODEL}, the longest first; the old "
                "search, if any, stays until the new one is whole.",
                flush=True,
            )
            search.build(
                connection,
                embedder,
                model_file,
                graph_schema,
                schema,
                progress=_build_progress(),
                waiting=_say_waiting,
                too_late=_say_too_late,
                ended=ended.append,
            )
    except KeyboardInterrupt:
        if not ended:
            print("\nStopped. The search was not built, and any search already there is unchanged.")
            return INTERRUPTED
        # Too late to stop it: how it ended is known, and only the goodbye was cut short.
    except graph.DatabaseUnreachable as error:
        print(error)
        return 1
    except graph.AnswerLost:
        pass  # `ended` holds it
    except (psycopg.Error, ValueError, embed.ModelNotReady) as error:
        print(
            f"The search was not built, and any search already there is unchanged: "
            f"{first_line(error)}"
        )
        return 1
    built = ended[0]
    if isinstance(built, graph.AnswerLost):
        print(
            "Every passage is embedded, but the database went before it said whether the new "
            f"search took the old one's place, so it may have: {built}. To see which search is "
            "there, run: topdeck search check"
        )
        return 1
    print(
        f"The search is built: {built['cards']:,} card passages and {built['rulings']:,} "
        f"ruling passages, embedded by {embed.MODEL}."
    )
    return 0


def _say_search(found: dict) -> None:
    print(
        f"Contender B's search, its top five cards, on the {found['tuning_questions']} tuning "
        "questions:"
    )
    for method, by_type in found["search"]["by_method"].items():
        cells = by_type.values()
        whole = sum(cell["whole_answer"] for cell in cells)
        looked_for = sum(cell["looked_for"] for cell in cells)
        named = sum(cell["named"] for cell in cells)
        named_found = sum(cell["named_found"] for cell in cells)
        keyed = sum(cell["with_key_cards"] for cell in cells)
        every = sum(cell["every_key_found"] for cell in cells)
        keys = sum(cell["key_cards"] for cell in cells)
        keys_found = sum(cell["key_found"] for cell in cells)
        ceiling = sum(cell["key_ceiling"] for cell in cells)
        held = sum(cell["answer_in_text"] for cell in cells)
        held_found = sum(cell["answer_in_text_found"] for cell in cells)
        print(
            f"  {method:8} the five hold the whole answer to {whole} of the {looked_for} "
            "questions with a card to look for; "
            f"the named card found in {named_found} of {named}, and in {held_found} "
            f"of the {held} whose answer is in its text; "
            f"{keys_found} of the {keys} cards the answers list found (at most {ceiling} fit), "
            f"every one in {every} of {keyed} questions"
        )
    filters_found = found["filters"]
    written = filters_found["templates"]["written"]
    print(
        f"\nThe ceiling of contender C's filters: written for {len(written)} of the "
        f"{len(written) + len(filters_found['templates']['not_written'])} tuning templates."
    )
    for kind, cell in filters_found["by_type"].items():
        if cell["written"]:
            how = "exactly right"
            if kind == "best_of":
                fewest, most = cell["fewest_matches"], cell["most_matches"]
                how = f"with the answer among the {fewest:,} to {most:,} cards that come back"
            print(
                f"  {kind.replace('_', ' '):10} {cell['reached']} of {cell['written']} {how} "
                f"(of {cell['questions']} questions)"
            )


def check_search(
    results: Path,
    write: bool,
    url: str | None = None,
    graph_schema: str = graph.SCHEMA,
    schema: str = search.SCHEMA,
    make: Callable = embed.FastEmbedder,
    golden: Path = GOLDEN_RESULTS,
    written_path: Path = filters_module.FILTERS,
) -> int:
    """Work out the free numbers on the tuning questions, and check them against the record."""
    if not golden.exists():
        print(f"The golden questions, {golden}, aren't here. Run this from the repo's own folder.")
        return 1
    recorded_golden, problem = read_record(golden)
    if problem:
        print(problem)
        return 1
    questions = [q for q in recorded_golden.get("questions", []) if q.get("split") == "tuning"]
    recorded = None
    if not write:
        # Said before the searches, which take minutes, and not after them.
        recorded, problem = read_record(results)
        if problem:
            print(f"{problem} Record it with: topdeck search check --write")
            return 1
    try:
        written = filters_module.read_written(written_path)
    except (OSError, ValueError) as error:
        print(f"The written filters can't be read: {first_line(error)}")
        return 1
    try:
        embedder, model_file = _ready_embedder(make)
        if embedder is None:
            return 1
        connection = graph.connect(url)
        with connection:
            search.prepare(connection)
            waiting = search.not_ready(connection, embedder, model_file, graph_schema, schema)
            if waiting:
                print(waiting)
                return 1
            made = search.recorded(connection, schema)
            # The filters first: they take seconds, and everything read from the graph is then
            # read before the searches, which take minutes and read only the passages. The commit
            # lets go of the graph, so a build of it needn't wait for them, and the search is held
            # as it is instead, for as long as they take.
            filtered = freenumbers.filter_reach(connection, questions, written, graph_schema)
            connection.commit()
            search.hold(connection, schema)
            if search.recorded(connection, schema) != made:
                raise ValueError("the search was built again meanwhile; run this once more")
            started = time.perf_counter()
            every = max(len(questions) // 4, 1)
            print(f"Searching for {len(questions)} tuning questions, three ways each.", flush=True)
            reach = freenumbers.search_reach(
                connection,
                embedder,
                questions,
                schema,
                progress=lambda done, all_: (
                    done % every == 0
                    and print(
                        f"  {done} of {all_}, {time.perf_counter() - started:,.0f} s", flush=True
                    )
                ),
            )
    except KeyboardInterrupt:
        print("\nStopped. Nothing was recorded, and nothing was checked.")
        return INTERRUPTED
    except graph.DatabaseUnreachable as error:
        print(error)
        return 1
    except (psycopg.Error, ValueError, embed.ModelNotReady) as error:
        print(f"The free numbers could not be worked out: {first_line(error)}")
        return 1
    found = {
        "snapshot": SNAPSHOT_DATE,
        "sources_snapshot": SOURCES_SNAPSHOT_DATE,
        "model": embed.MODEL,
        "model_file_sha256": model_file,
        "other_files_sha256": embed.OTHER_FILES,
        "dimensions": embed.DIMENSIONS,
        "question_prefix": embed.QUESTION_PREFIX,
        "methods": list(search.METHODS),
        "pool": search.POOL,
        "rrf_k": search.RRF_K,
        "top": search.TOP,
        "passages": {
            "cards": int(made["cards"]),
            "rulings": int(made["rulings"]),
            "texts_sha256": made["texts"],
        },
        "tuning_questions": len(questions),
        "search": {
            "by_method": freenumbers.summarise_search(reach),
            "questions": reach,
        },
        "filters": {
            **freenumbers.summarise_filters(filtered, questions, written),
            "questions": filtered,
        },
    }
    print()
    _say_search(found)
    if write:
        results.parent.mkdir(parents=True, exist_ok=True)
        results.write_text(json.dumps(found, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\nRecorded in {results}.")
        return 0
    differences = [
        key for key in sorted(set(found) | set(recorded)) if found.get(key) != recorded.get(key)
    ]
    if differences:
        print(f"\nThese differ from {results}: {', '.join(differences)}.")
        print("The free numbers do not match the record.")
        return 1
    print(f"\nEvery number matches {results}.")
    return 0


def _port(text: str) -> int:
    """A port an ordinary user may open."""
    if not (text.isascii() and text.isdigit() and 1_024 <= int(text) <= 65_535):
        raise argparse.ArgumentTypeError("a port is a number from 1024 to 65535")
    return int(text)


def main(argv: list[str] | None = None) -> int:
    # What the database driver logs, as when Ctrl+C cuts it short, is for whoever looks for it.
    # Python prints it on the screen when nobody does, and the command says what happened itself.
    logging.getLogger("psycopg").addHandler(logging.NullHandler())
    parser = argparse.ArgumentParser(
        prog="topdeck",
        description="Questions about Magic: The Gathering cards, answered five ways.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    ground_parser = commands.add_parser(
        "ground", help="check the 2024 files are untouched and count the chosen questions"
    )
    ground_parser.add_argument(
        "--root", type=Path, default=Path("."), help="the repo's root (default: here)"
    )

    cards = commands.add_parser("cards", help="fetch Scryfall's pinned files, or count the cards")
    actions = cards.add_subparsers(dest="action", required=True)
    fetch_parser = actions.add_parser(
        "fetch", help="download the pinned card, rulings and tag files"
    )
    fetch_parser.add_argument("--yes", action="store_true", help="agree to the download")
    count_parser = actions.add_parser(
        "count", help="apply the rule for what counts as a card and check the recorded count"
    )
    count_parser.add_argument(
        "--write", action="store_true", help="record the count instead of checking it"
    )
    graph_parser = commands.add_parser("graph", help="build the graph in PostgreSQL, or count it")
    graph_actions = graph_parser.add_subparsers(dest="action", required=True)
    build_parser = graph_actions.add_parser(
        "build",
        help="load the cards, their printings, every given link, the rulings and the tags",
    )
    graph_count_parser = graph_actions.add_parser(
        "count", help="count every table and check the recorded counts"
    )
    answers_parser = commands.add_parser(
        "answers", help="answer the three 2024 questions and check the recorded answers"
    )
    tags_parser = commands.add_parser("tags", help="the art-tag check")
    tags_actions = tags_parser.add_subparsers(dest="action", required=True)
    sample_parser = tags_actions.add_parser(
        "sample", help="draw the 50 art tags to check by eye, and check the recorded draw"
    )
    sample_parser.add_argument(
        "--table", type=Path, help="also write the draw as a table to mark by hand, here"
    )
    score_parser = tags_actions.add_parser(
        "score", help="score my verdicts on the drawn art tags, by weight and overall"
    )
    score_parser.add_argument(
        "--table", type=Path, help="read the verdicts from this marked table, and record them"
    )
    commands.add_parser(
        "figures", help="draw every chart from the recorded results, light and dark"
    )
    golden_parser = commands.add_parser(
        "golden",
        help="fill the question templates from the graph and check their recorded true answers",
    )
    for sub in (graph_count_parser, answers_parser, sample_parser, golden_parser):
        sub.add_argument(
            "--write", action="store_true", help="record the result instead of checking it"
        )
    golden_parser.add_argument(
        "--cross-check",
        action="store_true",
        help="also work out every true answer again straight from the card files",
    )
    golden_parser.add_argument(
        "--data", type=Path, default=DATA_DIR, help="where the card files live"
    )
    chosen_parser = commands.add_parser(
        "chosen",
        help="build how each of my 108 chosen questions is scored, and check the recorded keys",
    )
    out_of_scope_parser = commands.add_parser(
        "out-of-scope",
        help="check the out-of-scope questions and the banked rules questions against the graph",
    )
    for sub in (chosen_parser, out_of_scope_parser):
        sub.add_argument(
            "--write", action="store_true", help="record the result instead of checking it"
        )
        sub.add_argument(
            "--cross-check",
            action="store_true",
            help="also check them again straight from the card files",
        )
        sub.add_argument("--data", type=Path, default=DATA_DIR, help="where the card files live")
    paraphrase_parser = commands.add_parser(
        "paraphrases",
        help="check the recorded paraphrases: the tuning half whole, the held-back half by hash",
    )
    paraphrase_parser.add_argument(
        "--write",
        type=Path,
        metavar="FILE",
        help="read all 80 paraphrases in full from FILE, check them, and record them",
    )
    fresh_parser = commands.add_parser(
        "fresh",
        help="check version 2's new questions: the tuning side whole, the held-back side by hash",
    )
    fresh_parser.add_argument(
        "--make",
        type=Path,
        metavar="FOLDER",
        help="make the record from what the two helpers wrote in FOLDER, and seal it",
    )
    rules_parser = commands.add_parser("rules", help="fetch the pinned Comprehensive Rules")
    rules_actions = rules_parser.add_subparsers(dest="action", required=True)
    rules_fetch_parser = rules_actions.add_parser(
        "fetch", help="download the pinned Comprehensive Rules"
    )
    rules_fetch_parser.add_argument("--yes", action="store_true", help="agree to the download")
    pools_parser = commands.add_parser(
        "pools", help="the pools of my 108, made ready to mark, and my marks read back"
    )
    pools_actions = pools_parser.add_subparsers(dest="action", required=True)
    pool_rules_parser = pools_actions.add_parser(
        "rules",
        help="decide question 96's pool by the Comprehensive Rules, and check the record",
    )
    pool_rules_parser.add_argument(
        "--write", action="store_true", help="record the result instead of checking it"
    )
    pool_rules_parser.add_argument(
        "--cross-check",
        action="store_true",
        help="also decide every name again by the same rules written a second time",
    )
    sheet_parser = pools_actions.add_parser(
        "sheet", help="write one sheet to mark for each pool, with the card text"
    )
    pool_score_parser = pools_actions.add_parser(
        "score", help="read my marks back from the sheets, and record each pool's key"
    )
    pool_score_parser.add_argument(
        "--left",
        action="store_true",
        help="only say how many rows are left on each sheet; never records",
    )
    pool_score_parser.add_argument(
        "--check",
        action="store_true",
        help="check the recorded marks against the records as they are now, and each key "
        "against its marks",
    )
    for sub in (sheet_parser, pool_score_parser):
        sub.add_argument("--folder", type=Path, default=pools.SHEETS, help="where the sheets live")

    search_parser = commands.add_parser(
        "search",
        help="contender B's search and C's filters: the model, the build, the free numbers",
    )
    search_actions = search_parser.add_subparsers(dest="action", required=True)
    model_parser = search_actions.add_parser(
        "model", help="say whether the embedding model is here, and download it with --yes"
    )
    model_parser.add_argument("--yes", action="store_true", help="agree to the download")
    search_build_parser = search_actions.add_parser(
        "build", help="embed the card text and the official rulings, and store them"
    )
    search_build_parser.add_argument(
        "--sample",
        type=sample_size,
        nargs="?",
        const=SAMPLE_SIZE,
        metavar="N",
        help=f"time N passages (default {SAMPLE_SIZE}) and scale up, keeping nothing",
    )
    search_check_parser = search_actions.add_parser(
        "check", help="the free numbers on the tuning questions, checked against the record"
    )
    search_check_parser.add_argument(
        "--write", action="store_true", help="record the result instead of checking it"
    )

    contest_parser = commands.add_parser(
        "contest", help="ask the contenders the questions, and score what they answer"
    )
    contest_actions = contest_parser.add_subparsers(dest="action", required=True)
    ask_parser = contest_actions.add_parser(
        "ask", help="say what a run would ask, and ask it with --yes, which spends money"
    )
    ask_parser.add_argument(
        "--first",
        type=sample_size,
        metavar="N",
        help=f"only the first N, a mix of every kind ({contest.SAMPLE} price the whole run)",
    )
    ask_parser.add_argument(
        "--only",
        choices=tuple(contenders.CONTENDERS),
        action="append",
        help="only this contender; may be given more than once (default: all that the run has)",
    )
    ask_parser.add_argument("--yes", action="store_true", help="agree to the spending")
    which_parser = ask_parser.add_mutually_exclusive_group()
    which_parser.add_argument(
        "--again",
        action="store_const",
        const="again",
        dest="which",
        help=f"the first {contest.AGAIN} two more times, to see how far answers move by themselves",
    )
    which_parser.add_argument(
        "--final",
        action="store_const",
        const="final",
        dest="which",
        help="the questions kept back until now, once they are opened",
    )
    which_parser.add_argument(
        "--mend",
        action="store_const",
        const="mend",
        dest="which",
        help="with --version 2: the 33 questions that show whether D's two faults are gone",
    )
    which_parser.add_argument(
        "--baseline",
        action="store_const",
        const="baseline",
        dest="which",
        help="with --version 2: the 32 open questions of the new kinds, three times each",
    )
    which_parser.add_argument(
        "--router",
        action="store_const",
        const="router",
        dest="which",
        help="with --version 2: the same 32, three times each, for contender E alone",
    )
    ask_parser.set_defaults(which="tuning")
    open_parser = contest_actions.add_parser(
        "open", help="check the seals of the held-back questions, and open them once with --yes"
    )
    open_parser.add_argument("--yes", action="store_true", help="open them, for good")
    contest_score_parser = contest_actions.add_parser(
        "score", help="score every kept answer again, with no key and no cost"
    )
    contest_score_parser.add_argument(
        "--write", action="store_true", help="record the scores instead of checking them"
    )
    scored_parser = contest_score_parser.add_mutually_exclusive_group()
    scored_parser.add_argument(
        "--final", action="store_true", help="the final run's scores, not the tuning side's"
    )
    scored_parser.add_argument(
        "--mend", action="store_true", help="with --version 2: whether D's two faults are gone"
    )
    scored_parser.add_argument(
        "--baseline", action="store_true", help="with --version 2: the 32 open questions' scores"
    )
    scored_parser.add_argument(
        "--retry",
        action="store_true",
        help="with --version 2: the same, with D's second answers beside its first",
    )
    scored_parser.add_argument(
        "--router",
        action="store_true",
        help="with --version 2: contender E on the 32, beside D asked once and D asked twice",
    )
    marks_parser = contest_actions.add_parser(
        "marks", help="check the marks on the baseline's cards against its answers and the graph"
    )
    lot_parser = marks_parser.add_mutually_exclusive_group()
    lot_parser.add_argument(
        "--retry", action="store_true", help="the marks on what came only with D's second answers"
    )
    lot_parser.add_argument(
        "--router", action="store_true", help="the marks on what came only with E's answers"
    )
    marks_group = marks_parser.add_mutually_exclusive_group()
    marks_group.add_argument(
        "--sheets", action="store_true", help="write the sheets to mark, instead of checking"
    )
    marks_group.add_argument(
        "--write", action="store_true", help="record the marks on the sheets, instead of checking"
    )
    for sub in (ask_parser, contest_score_parser):
        sub.add_argument(
            "--version",
            type=int,
            choices=contenders.VERSIONS,
            default=1,
            help="under which version's instructions (default 1)",
        )

    serve_parser = commands.add_parser(
        "serve", help="open a page on this machine to ask a question, which spends money"
    )
    serve_parser.add_argument("--port", type=_port, default=web.PORT, help="where it opens")

    for sub in (fetch_parser, count_parser, build_parser, rules_fetch_parser):
        sub.add_argument("--data", type=Path, default=DATA_DIR, help="where the card files live")
    for sub in (pool_rules_parser, sheet_parser, pool_score_parser):
        sub.add_argument("--data", type=Path, default=DATA_DIR, help="where the pinned files live")

    arguments = parser.parse_args(argv)
    if arguments.command == "ground":
        return ground(arguments.root)
    if arguments.command == "answers":
        return answer_2024(ANSWERS_RESULTS, ANSWERS_PAGE, arguments.write)
    if arguments.command == "tags":
        if arguments.action == "score":
            return score_tags(SAMPLE_RESULTS, VERDICTS_RESULTS, arguments.table)
        return sample_tags(SAMPLE_RESULTS, arguments.write, table=arguments.table)
    if arguments.command == "figures":
        return draw_figures()
    if arguments.command == "golden":
        return build_golden(
            GOLDEN_RESULTS, arguments.write, cross_check=arguments.cross_check, data=arguments.data
        )
    if arguments.command == "chosen":
        return build_chosen(
            CHOSEN_RESULTS, arguments.write, cross_check=arguments.cross_check, data=arguments.data
        )
    if arguments.command == "out-of-scope":
        return build_out_of_scope(
            OUT_OF_SCOPE_RESULTS,
            arguments.write,
            cross_check=arguments.cross_check,
            data=arguments.data,
        )
    if arguments.command == "paraphrases":
        return check_paraphrases(PARAPHRASE_RESULTS, PARAPHRASE_SEALED, source=arguments.write)
    if arguments.command == "fresh":
        return check_fresh(FRESH_RESULTS, FRESH_SEALED, source=arguments.make)
    if arguments.command == "rules":
        return fetch_rules(arguments.data, arguments.yes)
    if arguments.command == "pools":
        if arguments.action == "rules":
            return decide_by_the_rules(
                POOL_RULES_RESULTS,
                arguments.write,
                cross_check=arguments.cross_check,
                data=arguments.data,
            )
        if arguments.action == "sheet":
            return write_sheets(arguments.folder, arguments.data)
        if arguments.check:
            return check_pool_marks(data=arguments.data)
        return score_pools(arguments.folder, show_left=arguments.left, data=arguments.data)
    if arguments.command == "search":
        if arguments.action == "model":
            return search_model(arguments.yes)
        if arguments.action == "build":
            return build_search(arguments.sample)
        return check_search(SEARCH_RESULTS, arguments.write)
    if arguments.command == "serve":
        return serve_page(arguments.port)
    if arguments.command == "contest":
        if arguments.action == "open":
            return open_the_seals(arguments.yes)
        if arguments.action == "marks":
            marking = mark_retry if arguments.retry else mark_baseline
            if arguments.router:
                marking = mark_router
            return marking(arguments.sheets, arguments.write)
        asks, version = arguments.action == "ask", arguments.version
        mends = arguments.which == "mend" if asks else arguments.mend
        if version != 1 and (arguments.which == "final" if asks else arguments.final):
            contest_parser.error(f"--final is version 1's: version {version} has none yet")
        if version != 2 and mends:
            contest_parser.error("--mend is version 2's, so it needs --version 2")
        whole = arguments.which == "baseline" if asks else arguments.baseline
        if version != 2 and whole:
            contest_parser.error("--baseline is version 2's, so it needs --version 2")
        plans = arguments.which == "router" if asks else arguments.router
        if version != 2 and plans:
            contest_parser.error("--router is version 2's, so it needs --version 2")
        if not asks:
            if plans:
                return score_router(router.RESULTS, arguments.write)
            if arguments.retry:
                if version != 2:
                    contest_parser.error("--retry is version 2's, so it needs --version 2")
                return score_retry(baseline.RETRY, arguments.write)
            if whole:
                return score_baseline(baseline.RESULTS, arguments.write)
            if mends:
                return score_mend(mend.RESULTS, arguments.write)
            if arguments.final:
                return score_final(final.RESULTS, arguments.write)
            results = CONTEST_RESULTS if version == 1 else CONTEST_2_RESULTS
            return score_contest(results, arguments.write, version=version)
        everyone = contenders.LETTERS
        if mends:
            everyone = mend.LETTERS
        elif plans:
            everyone = ("E",)
        elif version == 2 and not whole:
            everyone = router.OLDER
        letters = tuple(sorted(set(arguments.only or everyone)))
        if mends and letters != mend.LETTERS:
            contest_parser.error("--mend asks contender D alone")
        if plans and letters != everyone:
            contest_parser.error("--router asks contender E alone")
        if "E" in letters and version != 2:
            contest_parser.error("contender E is version 2's, so it needs --version 2")
        if "E" in letters and whole:
            contest_parser.error("contender E is asked the 32 open questions with --router")
        if version == 2 and arguments.which == "again":
            contest_parser.error("version 2 asks the older questions once, so it has no --again")
        if version == 2 and not set(letters) <= set(everyone):
            contest_parser.error(
                "version 2 asks the older questions of D and E alone, as the blueprint says"
            )
        return ask_contenders(
            letters, arguments.first, arguments.yes, which=arguments.which, version=version
        )
    if arguments.command == "graph":
        if arguments.action == "build":
            return build_graph(arguments.data)
        return count_graph(GRAPH_RESULTS, arguments.write)
    if arguments.action == "fetch":
        return fetch_cards(arguments.data, arguments.yes)
    return count_cards(arguments.data, RESULTS, arguments.write)


def _questions_in(*paths: Path) -> tuple[list[dict] | None, str | None]:
    """The records that hold the questions, or why they can't be read."""
    records = []
    for path in paths:
        if not path.exists():
            return (
                None,
                f"The questions in {path} aren't here. Run this from the repo's own folder.",
            )
        record, problem = read_record(path)
        if problem:
            return None, problem
        records.append(record)
    return records, None


def _tuning_side() -> tuple[list[contest.Question] | None, str | None]:
    """The questions that may be asked before the final run, or why they can't be read."""
    records, problem = _questions_in(GOLDEN_RESULTS, PARAPHRASE_RESULTS, OUT_OF_SCOPE_RESULTS)
    return (None, problem) if problem else (contest.tuning_side(*records), None)


def _mend_side() -> tuple[list[contest.Question] | None, str | None]:
    """The questions that show whether version 2's instructions end D's two faults."""
    tuning, problem = _tuning_side()
    if problem:
        return None, problem
    records, problem = _questions_in(CHOSEN_RESULTS, POOL_MARKS_RESULTS)
    return (None, problem) if problem else (mend.questions(tuning, final.my_own(*records)), None)


def _baseline_side() -> tuple[list[contest.Question] | None, str | None]:
    """The open questions of version 2's new kinds."""
    records, problem = _questions_in(FRESH_RESULTS)
    return (None, problem) if problem else (baseline.questions(*records), None)


def _opened_before(opened_file: Path, folder: Path) -> str | None:
    """What to do where the opened questions are gone, and answers to them are not."""
    if opened_file.exists() or not (asked := sorted(folder.glob("final-*.jsonl"))):
        return None
    return (
        f"{asked[0]} holds answers to the held-back questions, so they were opened before. Bring "
        f"{opened_file} back, from Git if it was committed."
    )


def _final_side(
    opened_file: Path, folder: Path
) -> tuple[list[contest.Question] | None, str | None]:
    """The questions of the final run, or why they may not be asked."""
    if gone := _opened_before(opened_file, folder):
        return None, gone
    if not opened_file.exists():
        return (
            None,
            "The held-back questions are still sealed. Open them with: topdeck contest open",
        )
    records, problem = _questions_in(
        opened_file, GOLDEN_RESULTS, PARAPHRASE_RESULTS, CHOSEN_RESULTS, POOL_MARKS_RESULTS
    )
    if problem:
        return None, problem
    opened, golden_record, reworded_record, chosen_record, marks = records
    try:
        final.check_opened(
            opened, golden_record, reworded_record, _asked_as(contenders.read_prompts())
        )
    except (final.CantOpen, contenders.NotLogged) as why:
        return None, str(why)
    return final.final_side(opened, chosen_record, marks), None


def _revisions(
    prompts: contenders.Prompts, letters: Iterable[str] = contenders.LETTERS
) -> dict[str, int]:
    return {letter: contenders.revision(letter, prompts) for letter in letters}


def _asked_as(prompts: contenders.Prompts) -> dict[str, dict]:
    """How each contender is asked: its revision, and the fingerprint of everything it is told. A
    number alone would still fit a prompt rewritten under it."""
    prints = {letter: contenders.fingerprint(letter, prompts) for letter in contenders.LETTERS}
    return {"revisions": _revisions(prompts), "fingerprints": prints}


def _retry_is_over(prompts: contenders.Prompts, which: str, retried: Path) -> str | None:
    """Why D is asked nothing under its present wording, by the rules of its one retry."""
    number = contenders.standing("D", prompts)
    if which == "baseline" and number in list(contenders.revisions("D", prompts))[2:]:
        return (
            "The open questions are asked under two wordings of D's at most, and revision "
            f"{number} is a third."
        )
    if retried.exists():
        record = json.loads(retried.read_text(encoding="utf-8"))
        if not record["the_new_wording_is_kept"] and record["revisions"][baseline.AGAIN] == number:
            return (
                f"By {retried}, revision {number} of D's instructions isn't kept. Put the wording "
                f"before it back in {prompts.path}, and log that. Its answers are kept, and stand."
            )
    return None


def _plan_is_over(prompts: contenders.Prompts, planned: Path) -> str | None:
    """Why E isn't asked the open questions under its present wording: it may be changed once, and
    only after a bar is missed."""
    number = contenders.standing("E", prompts)
    earlier = [one for one in contenders.revisions("E", prompts) if one < number]
    if len(earlier) > 1:
        return f"What E is told may be changed once, and revision {number} is a second change."
    if not earlier:
        return None
    record = json.loads(planned.read_text(encoding="utf-8")) if planned.exists() else None
    if record is None or record["revisions"]["E"] not in (earlier[0], number):
        return (
            f"What E is told is changed only after a bar is missed, and {planned} holds no scores "
            f"of revision {earlier[0]}. Put that wording back in {prompts.path}, and take revision "
            f"{number} out of its log."
        )
    if record["ready_as_it_stands"] and record["revisions"]["E"] == earlier[0]:
        return (
            f"By {planned}, E is ready as revision {earlier[0]} words it, so that wording "
            f"stands. Put it back in {prompts.path}, and log that."
        )
    return None


def _plan_waits(prompts: contenders.Prompts, planned: Path) -> str | None:
    """Why E isn't asked the older questions yet: what it is told could still change, and then
    they would be paid for twice."""
    number = contenders.standing("E", prompts)
    record = json.loads(planned.read_text(encoding="utf-8")) if planned.exists() else None
    if record is None or record["revisions"]["E"] != number:
        return (
            f"E is asked these once its wording is settled, and {planned} holds no scores of "
            f"revision {number}. Ask it the open questions with: topdeck contest ask --version 2 "
            "--router --yes. Then record them with: topdeck contest score --version 2 --router "
            "--write"
        )
    first = min(contenders.revisions("E", prompts))
    if not record["ready_as_it_stands"] and number == first:
        return (
            f"Revision {number} of E's instructions misses a bar in {planned}, so they get their "
            "one change before it is asked the rest."
        )
    return None


def _on_record(records: Iterable[Path], folder: Path, run: str) -> Iterator[tuple[Path, Path]]:
    """Each file of replies that a record's scores stand on."""
    for path in records:
        if path.exists():
            record = json.loads(path.read_text(encoding="utf-8"))
            under = [("D", one["revision"]) for one in record.get("tries", [])]
            for name, number in [*under, *record.get("revisions", {}).items()]:
                yield path, contest.run_path(name[0], number, folder, run)


def _not_whole(record: Path, answers: Path) -> str:
    return (
        f"The scores in {record} stand on {answers}, which doesn't hold all of its answers any "
        "more. Bring it back from Git, so that none is paid for twice."
    )


def _missing(
    questions: list[contest.Question],
    files: dict[str, runs.RunFile],
    repeats: tuple[int, ...],
    how: str,
) -> str | None:
    """Which contender still has questions to answer, and how to ask them."""
    for letter, file in files.items():
        missing = sum((q.id, repeat) not in file.answers for q in questions for repeat in repeats)
        if missing:
            return (
                f"{letter} has {missing:,} of the {len(questions) * len(repeats)} questions still "
                f"to answer, so there is nothing to score yet. Ask them with: {how}"
            )
    return None


def open_the_seals(
    yes: bool,
    opened_file: Path = final.OPENED,
    results: Path = CONTEST_RESULTS,
    folder: Path = runs.FOLDER,
    golden_sealed: Path = GOLDEN_SEALED,
    reworded_sealed: Path = PARAPHRASE_SEALED,
) -> int:
    """Open the held-back questions, once, when everything the tuning side can say is written
    down. Without a yes, say whether they could be opened."""
    if opened_file.exists():
        print(f"The held-back questions are open already, in {opened_file}.")
        return 0
    if gone := _opened_before(opened_file, folder):
        print(f"Nothing was opened. {gone}")
        return 1
    questions, problem = _tuning_side()
    if problem:
        print(problem)
        return 1
    try:
        prompts = contenders.read_prompts()
        files = contest.open_files(contenders.LETTERS, prompts, folder)
        again = questions[: contest.AGAIN]
        problem = _missing(questions, files, contest.ONCE, "topdeck contest ask --yes") or _missing(
            again, files, contest.AGAIN_REPEATS, "topdeck contest ask --again --yes"
        )
        if problem:
            print(f"Nothing was opened. {problem}")
            return 1
        recorded, problem = read_record(results)
        if problem or recorded != _scored(questions, files, prompts):
            print(
                f"Nothing was opened. The tuning side's scores are not the ones in {results}. "
                "Record them first with: topdeck contest score --write"
            )
            return 1
        sealed = []
        for path, how in (
            (golden_sealed, "It is written again from the card files by: topdeck golden --write"),
            (reworded_sealed, "It is kept beside the repo, and Git ignores it."),
        ):
            record, problem = read_record(path)
            if problem:
                print(f"Nothing was opened. {path} can't be read. {how}")
                return 1
            sealed.append(record)
        (golden_record, reworded_record), problem = _questions_in(
            GOLDEN_RESULTS, PARAPHRASE_RESULTS
        )
        opened = final.open_seals(
            golden_record, sealed[0], reworded_record, sealed[1], _asked_as(prompts)
        )
    except (final.CantOpen, contenders.NotLogged, runs.CantRun, OSError, ValueError) as error:
        print(first_line(error))
        return 1
    print(
        f"The seals hold: {len(opened['questions'])} questions and {len(opened['paraphrases'])} "
        "paraphrases, each the ones whose SHA-256 is on record."
    )
    if not yes:
        print(
            "Nothing was opened. They can be opened only once, and no prompt may change after it. "
            "Open them with: topdeck contest open --yes"
        )
        return 0
    final.write_opened(opened_file, opened)
    print(f"They are open now, in {opened_file}. Ask them with: topdeck contest ask --final")
    return 0


# How often each question is asked, as the commands say it.
TIMES = {contest.ONCE: "", contest.AGAIN_REPEATS: " twice more", baseline.ROUNDS: " three times"}
# The runs on the open questions of version 2's new kinds, and each one's name in its files.
OPEN_RUNS = {"baseline": baseline.RUN, "router": router.RUN}


def ask_contenders(
    letters: tuple[str, ...],
    first: int | None,
    yes: bool,
    url: str | None = None,
    graph_schema: str = graph.SCHEMA,
    schema: str = search.SCHEMA,
    make: Callable = embed.FastEmbedder,
    model: claude.Model | None = None,
    folder: Path = runs.FOLDER,
    cap: float = runs.CAP,
    workers: int = runs.WORKERS,
    which: str = "tuning",
    opened_file: Path = final.OPENED,
    version: int = 1,
    checked: Path = mend.RESULTS,
    scored: Path = baseline.RESULTS,
    retried: Path = baseline.RETRY,
    planned: Path = router.RESULTS,
    older: Path = CONTEST_2_RESULTS,
    **waiting,
) -> int:
    """Ask the contenders the tuning questions, part of them two more times, the final run's,
    those of the check that D is mended or the open ones of version 2's new kinds. Every reply is
    kept, and the cap is never passed."""
    if which == "final":
        questions, problem = _final_side(opened_file, folder)
    else:
        side = {"mend": _mend_side} | dict.fromkeys(OPEN_RUNS, _baseline_side)
        questions, problem = side.get(which, _tuning_side)()
    if problem:
        print(problem)
        return 1
    repeats = contest.ONCE
    run = ({"final": "final"} | OPEN_RUNS).get(which, "tuning")
    run = contest.run_name(run, version)
    sides = (freenumbers.TUNING, final.CHOSEN) if which == "mend" else (freenumbers.TUNING,)
    if which == "again":
        questions, repeats = questions[: contest.AGAIN], contest.AGAIN_REPEATS
    asked, whole = questions[:first], repeats
    if which in OPEN_RUNS:
        # The first few are asked once, and price all three rounds.
        whole = baseline.ROUNDS
        repeats = whole if first is None else contest.ONCE
    times = TIMES[repeats]
    try:
        prompts = contenders.read_prompts(contenders.VERSIONS[version])
        files = contest.open_files(letters, prompts, folder, run)
        if version != 1 and which != "mend":
            words = contenders.revision("D", prompts), contenders.fingerprint("D", prompts)
            if not mend.checked(checked, *words):
                print(
                    f"Nothing was asked. Version {version}'s instructions are checked on a few "
                    f"questions before the rest are paid for, and {checked} holds no check of "
                    "today's. Ask them with: topdeck contest ask --version 2 --mend --yes. Then "
                    "record it with: topdeck contest score --version 2 --mend --write"
                )
                return 1
            if not mend.stands(checked, words[0]):
                print(
                    f"Nothing was asked. Revision {words[0]} of D's instructions misses a bar in "
                    f"{checked} that an earlier one met, so it doesn't take that one's place."
                )
                return 1
            why = _retry_is_over(prompts, which, retried) if "D" in letters else None
            if "E" in letters:
                over = _plan_is_over if which == "router" else _plan_waits
                why = why or over(prompts, planned)
            if why:
                print(f"Nothing was asked. {why}")
                return 1
        spent = runs.spent_so_far(folder)
        left = {
            letter: sum((q.id, repeat) not in file.answers for q in asked for repeat in repeats)
            for letter, file in files.items()
        }
        # What a record's scores stand on was paid for, so a file that lost some of it comes back.
        paid: list[contest.Question] = []  # what D was asked in its check, before this card
        records: list[tuple[Path, list[contest.Question], tuple[int, ...]]] = []
        if which in OPEN_RUNS:
            stand = (planned,) if which == "router" else (scored, retried)
            records = [(path, questions, baseline.ROUNDS) for path in stand]
        if version != 1 and which != "baseline":
            paid, problem = _mend_side()
            if problem:
                print(problem)
                return 1
        if version != 1 and which not in OPEN_RUNS:
            records = [(checked, paid, contest.ONCE)]
            if which != "mend":
                records.append((older, _tuning_side()[0], contest.ONCE))
        for record, those, rounds in records:
            for path, answers in _on_record((record,), folder, run):
                stands_on = {name: file for name, file in files.items() if file.path == answers}
                if _missing(those, stands_on, rounds, ""):
                    print(f"Nothing was asked. {_not_whole(path, answers)}")
                    return 1

        def limited() -> tuple[float, float, float] | None:
            """The run's or the card's own limit: what may be spent in all before it is reached,
            what it has spent, and the limit itself."""
            if which == "baseline":
                return *baseline.limited(folder, run, cap), baseline.LIMIT
            if version != 1 and which != "mend":
                return *router.limited(folder, {one.id for one in paid}, cap), router.LIMIT
            return None

        print(
            f"{len(asked)} questions{times} for {_and(letters)}, answered by {claude.MODEL}: "
            f"{sum(left.values()):,} answers to get, and "
            f"{len(asked) * len(repeats) * len(files) - sum(left.values()):,} already kept in "
            f"{folder}/."
        )
        print(f"Spent so far: ${spent:.4f}. The cap is ${cap:.2f}, over every run together.")
        part = "run" if which == "baseline" else "card"
        if own := limited():
            print(
                f"This {part} has a limit of its own as well, ${own[2]:.2f}, and has spent "
                f"${own[1]:.4f} of it."
            )
        if not any(left.values()):
            _say_prices(questions, files, whole)
            print("Every one of these is answered already, so nothing was asked.")
            return 0
        if not yes:
            if which != "mend" and (version != 1 or which == "again"):
                _say_prices(questions, files, whole)
            print("Nothing was asked. This spends money, so say yes to it with: --yes")
            return 0
        if model is None:
            model = claude.Claude().connect()
        embedder, model_file = _ready_embedder(make)
        if embedder is None:
            return 1
        with runs.only_run(folder), graph.connect(url) as connection:
            if not _search_ready(connection, embedder, model_file, graph_schema, schema):
                return 1
            # Read again now that no other run can add to them.
            files = contest.open_files(letters, prompts, folder, run)
            most, _, limit = limited() or (cap, 0.0, cap)
            purse = runs.Purse(runs.spent_so_far(folder), most)
            started = time.perf_counter()

            def told(done: int, all_: int) -> None:
                if done % max(all_ // 10, 1) == 0 or done == all_:
                    print(
                        f"  {done:,} of {all_:,}, {time.perf_counter() - started:,.0f} s, "
                        f"${purse.spent:.4f} spent in all",
                        flush=True,
                    )

            def stopping() -> None:
                print(
                    "\nStopping. The calls already sent are waited for, which can take a few "
                    "minutes.",
                    flush=True,
                )

            stopped = stands = None
            try:
                with _fence_for(letters, connection, url, graph_schema) as stands:
                    cards = contenders.Cards(connection, embedder, graph_schema, schema, stands)
                    failed = contest.ask(
                        asked,
                        files,
                        prompts,
                        model,
                        cards,
                        purse,
                        told,
                        stopping,
                        workers,
                        repeats,
                        opened=which == "final",
                        sides=sides,
                        **waiting,
                    )
            except runs.CapReached:
                stopped = f"Stopped: the next question could take the total past ${cap:.2f}."
                if most < cap:
                    stopped = (
                        f"Stopped: the next question could take this {part} past its own limit, "
                        f"${limit:.2f}."
                    )
            except KeyboardInterrupt:
                stopped = "Stopped."
            finally:  # however the run ends
                if stands is not None:
                    _say_left(stands)
            if stopped:
                goes_on = "The same command goes on from here."
                if stopped != "Stopped.":
                    goes_on = "The same command asks more only if the limit has room for it."
                print(
                    f"\n{stopped} Every reply that came back is kept, and ${purse.spent:.4f} is "
                    f"spent in all. {goes_on}"
                )
                return 1 if stopped != "Stopped." else INTERRUPTED
    except KeyboardInterrupt:
        # Before the first question, or just after the last call came back.
        print("\nStopped. Whatever came back is kept, and the same command goes on from here.")
        return INTERRUPTED
    except (
        claude.CannotAsk,
        contenders.NotLogged,
        fence.NoLimit,
        fence.StillAtWork,
        runs.CantRun,
        graph.DatabaseUnreachable,
    ) as why:
        print(why)
        return 1
    except (psycopg.Error, OSError, ValueError, embed.ModelNotReady) as error:
        print(f"The run stopped, and what was written down until then is kept: {first_line(error)}")
        return 1
    print()
    _say_prices(questions, files, whole)
    if failed:
        for name, why in sorted(failed.items()):
            print(f"  no answer from {name}: {why}")
        print(
            f"{len(failed)} answers are still to get. The same command asks for those again, and "
            "for nothing else."
        )
        return 1
    print(
        f"All {len(asked)} questions are answered{times} by {_and(letters)}, and every reply is "
        "kept."
    )
    return 0


def serve_page(
    port: int = web.PORT,
    cap: float = web.CAP,
    url: str | None = None,
    graph_schema: str = graph.SCHEMA,
    schema: str = search.SCHEMA,
    make: Callable = embed.FastEmbedder,
    model: claude.Model | None = None,
    folder: Path = web.FOLDER,
    ready: Callable[[web.Page], None] | None = None,
    **waiting,
) -> int:
    """Keep the page for questions of one's own open, on this machine only, until Ctrl+C."""
    try:
        prompts = contenders.read_prompts()
        if model is None:
            model = claude.Claude().connect()
        embedder, model_file = _ready_embedder(make)
        if embedder is None:
            return 1
        with runs.only_run(folder), graph.connect(url) as connection:
            if not _search_ready(connection, embedder, model_file, graph_schema, schema):
                return 1
            purse = runs.Purse(runs.spent_so_far(folder), cap)
            with _fence_for(("D",), connection, url, graph_schema) as stands:
                cards = contenders.Cards(connection, embedder, graph_schema, schema, stands)
                desk = web.Desk(prompts, model, cards, purse, folder, **waiting)
                try:
                    server = web.Page(desk, port)
                except OSError as error:
                    print(
                        f"The page can't open on port {port}: {first_line(error)}. Try another "
                        "one with: topdeck serve --port"
                    )
                    return 1

                def opened() -> None:
                    print(
                        f"The page is open at http://{web.HOST}:{server.server_port}/ on this "
                        "machine, and nowhere else.\n"
                        "Every question asked on it spends money. Spent on it so far: "
                        f"${purse.spent:.4f}. Its cap is ${cap:.2f}, and the contest's own is "
                        "apart from it.\nCtrl+C closes it.",
                        flush=True,
                    )
                    if ready:
                        ready(server)

                web.serve(server, purse, opened)
                _say_left(stands)
    except KeyboardInterrupt:
        print("\nStopped before the page was open.")
        return INTERRUPTED
    except (
        claude.CannotAsk,
        contenders.NotLogged,
        fence.NoLimit,
        fence.StillAtWork,
        runs.CantRun,
        graph.DatabaseUnreachable,
    ) as why:
        print(why)
        return 1
    except (psycopg.Error, OSError, ValueError, embed.ModelNotReady) as error:
        print(f"The page stopped, and every reply that came back is kept: {first_line(error)}")
        return 1
    print(f"\nThe page is closed. ${purse.spent:.4f} is spent on it in all.")
    return 0


def _fence_for(letters: tuple[str, ...], connection: psycopg.Connection, url, graph_schema: str):
    """The fence the model's queries run in, or nothing when no contender that writes any is
    asked."""
    if not {"D", "E"} & set(letters):
        return contextlib.nullcontext()
    return fence.standing(connection, url or graph.database_url(), graph_schema)


def _say_left(stands: fence.Fence) -> None:
    """How many queries the database may still be at work on, if any, and what to do."""
    if stands.left:
        print(
            f"\nQueries that did not end when told to: {len(stands.left)}. The database "
            f"may still be at work on them. {END_A_QUERY}"
        )


def _and(names) -> str:
    *most, last = names
    return f"{', '.join(most)} and {last}" if most else last


def _say_prices(
    questions: list[contest.Question],
    files: dict[str, runs.RunFile],
    repeats: tuple[int, ...] = contest.ONCE,
) -> None:
    """What each contender's answers to these have cost, and what all of them are likely to."""
    whole = 0.0
    these = {(question.id, repeat) for question in questions for repeat in repeats}
    times = TIMES[repeats]
    for letter, file in files.items():
        lines = [line for line in file.lines if (line["question"], line["repeat"]) in these]
        answers, spent = len(these & file.answers.keys()), runs.spent_in(lines)
        likely = contest.estimate(questions, file, repeats)
        whole = None if likely is None or whole is None else whole + likely
        given = f"{answers} answers for ${spent:.4f}, ${spent / max(answers, 1):.5f} each"
        print(
            f"{letter}: {given if answers else 'no answers yet'}"
            + (f"; about ${likely:.2f} for all {len(questions)}{times}." if likely else ".")
        )
    blocked = sum(
        file.answers[one]["stop_reason"] == runs.BLOCKED
        for file in files.values()
        for one in these & file.answers.keys()
    )
    if blocked:
        print(
            f"Answers the API's content filter stopped: {blocked:,}. Each is kept as a wrong one, "
            "and counted at the most it could have cost."
        )
    if whole:
        print(f"All {len(questions)} questions{times}, for {_and(files)}: about ${whole:.2f}.")


def score_contest(results: Path, write: bool, folder: Path = runs.FOLDER, version: int = 1) -> int:
    """Score every kept answer again from the replies, and check the scores against the record."""
    questions, problem = _tuning_side()
    if problem:
        print(problem)
        return 1
    try:
        prompts = contenders.read_prompts(contenders.VERSIONS[version])
        run = contest.run_name("tuning", version)
        letters = contenders.LETTERS if version == 1 else router.OLDER
        files = contest.open_files(letters, prompts, folder, run)
    except (contenders.NotLogged, runs.CantRun, OSError, ValueError) as error:
        print(first_line(error))
        return 1
    typed = "" if version == 1 else f" --version {version}"
    if problem := _missing(questions, files, contest.ONCE, f"topdeck contest ask{typed} --yes"):
        print(problem)
        return 1
    found = _scored(questions, files, prompts)
    if version != 1:  # the revisions alone would read like version 1's
        found = {"version": version} | found
        found["plans"] = router.plans(questions, files["E"].lines)
    _say_grid(found)
    if version != 1:
        _say_plans(found["plans"])
    return _keep_or_check(found, results, write, f"topdeck contest score{typed} --write")


def score_mend(results: Path, write: bool, folder: Path = runs.FOLDER) -> int:
    """Whether version 2's instructions ended D's two faults, from its kept replies to the same
    questions in both versions."""
    questions, problem = _mend_side()
    if problem:
        print(problem)
        return 1
    try:
        first, second = (contenders.read_prompts(path) for path in contenders.VERSIONS.values())
        last = contenders.revision("D", second)
        tries = {
            number: runs.RunFile(
                contest.run_path("D", number, folder, contest.run_name("tuning", 2)), words
            )
            for number, words in contenders.revisions("D", second).items()
        }
        kept = [
            contest.open_files(mend.LETTERS, first, folder, contest.run_name(run))["D"]
            for run in ("tuning", "final")
        ]
    except (contenders.NotLogged, runs.CantRun, OSError, ValueError) as error:
        print(first_line(error))
        return 1
    gone = sum(all((q.id, 1) not in file.answers for file in kept) for q in questions)
    if gone:
        print(
            f"D's version 1 answers to {gone} of the {len(questions)} questions aren't in "
            f"{folder}/, so there is nothing to set the new ones beside. Bring its files back from "
            "Git."
        )
        return 1
    how = "topdeck contest ask --version 2 --mend --yes"
    # A wording that was changed again before all of it was asked has no check of its own.
    whole = {
        number: file.lines
        for number, file in tries.items()
        if not _missing(questions, {"D": file}, contest.ONCE, how)
    }
    record, _ = read_record(results)
    for one in (record or {}).get("tries", []):
        answers = tries.get(one["revision"])
        if one["revision"] not in whole and answers and answers.settings == one["fingerprint"]:
            print(f"Nothing was scored. {_not_whole(results, answers.path)}")
            return 1
    # Until the last wording is asked anything, the checks of those before it can be made again.
    begun = any((question.id, 1) in tries[last].answers for question in questions)
    if begun or not whole:
        if problem := _missing(questions, {"D": tries[last]}, contest.ONCE, how):
            print(problem)
            return 1
    before = [line for file in kept for line in file.lines]
    found = {
        "version": 2,
        "snapshot": SNAPSHOT_DATE,
        "model": claude.MODEL,
        "effort": claude.EFFORT,
        "max_tokens": claude.MAX_TOKENS,
    } | mend.result(questions, before, whole)
    for one in found["tries"]:
        one["fingerprint"] = tries[one["revision"]].settings
    _say_mend(found, last)
    if last not in whole:
        print(f"\nRevision {last} hasn't been asked yet. Ask it with: {how}")
    return _keep_or_check(found, results, write, "topdeck contest score --version 2 --mend --write")


def _say_mend(found: dict, last: int) -> None:
    """Every try beside version 1, and how it stands with the wording the log ends on, or with the
    last one tried where that one hasn't been asked yet."""
    was, tries = found["before"], found["tries"]
    print("Contender D on the same questions, in version 1 and under version 2's instructions:\n")
    names = ["version 1", *(f"revision {one['revision']}" for one in tries)]
    for part, name in (
        ("rulings", "My {} ruling questions"),
        ("tuning", "The {} tuning questions"),
    ):
        columns = [was[part], *(one["after"][part] for one in tries)]
        print(f"  {name.format(was[part]['questions']):38}" + "".join(f"{n:>12}" for n in names))
        for key, words in (
            ("whole_answers", "gave a whole answer"),
            ("wrote_a_query", "wrote a query"),
            ("had_rows", "had rows from it"),
            ("brought_the_true_rows", "brought the true rows"),
            ("cite_a_source", "cited a source"),
            ("cite_what_was_not_given", "cited one it was not given"),
            ("right", "right"),
        ):
            if key in was[part]:
                print(f"    {words:36}" + "".join(f"{column[key]:>12}" for column in columns))
    for one in tries:
        print(f"\nRevision {one['revision']}:")
        for bar, met in one["bars"].items():
            print(f"  {'met' if met else 'MISSED':8}{bar}")
    met = {one["revision"]: one["mended"] for one in tries}
    said = last if last in met else tries[-1]["revision"]
    print(
        f"\nBoth faults are mended under revision {said}: every bar set before the run is met."
        if met[said]
        else f"\nNot mended under revision {said}: a bar set before the run is missed."
    )


def _baseline_answers(
    folder: Path, retry: bool = False
) -> tuple[tuple[dict, dict[str, int], dict[str, runs.RunFile]] | None, str | None]:
    """The open questions' record, the revision that each contender was first asked them under,
    and every reply to them, or what is still missing. For the retry, D's second revision and the
    replies to that come beside the others, as contender D again."""
    records, problem = _questions_in(FRESH_RESULTS)
    if problem:
        return None, problem
    try:
        prompts = contenders.read_prompts(contenders.VERSIONS[2])
        under = {letter: contenders.revisions(letter, prompts) for letter in contenders.LETTERS}
        those = {letter: list(every.items())[0] for letter, every in under.items()}
        if retry:
            if len(under["D"]) < 2:
                return None, "D's instructions have one revision, so there is no retry to look at."
            those[baseline.AGAIN] = list(under["D"].items())[1]
        run = contest.run_name(baseline.RUN, 2)
        files = {
            name: runs.RunFile(contest.run_path(name[0], number, folder, run), words)
            for name, (number, words) in those.items()
        }
    except (runs.CantRun, OSError, ValueError) as error:
        return None, first_line(error)
    how = "topdeck contest ask --version 2 --baseline --yes"
    questions = baseline.questions(*records)
    for name, (number, _) in those.items():
        if number != contenders.standing(name[0], prompts) and _missing(
            questions, {name: files[name]}, baseline.ROUNDS, how
        ):
            return None, (
                f"{files[name].path} doesn't hold every answer of revision {number}, and nothing "
                "is asked under that one any more. Bring it back from Git."
            )
    problem = _missing(questions, files, baseline.ROUNDS, how)
    revisions = {name: number for name, (number, _) in those.items()}
    return (None, problem) if problem else ((records[0], revisions, files), None)


def _router_answers(
    folder: Path,
) -> tuple[tuple[dict, dict[str, int], dict[str, runs.RunFile]] | None, str | None]:
    """The open questions' record, the revisions that E and D stand on, and every reply of theirs
    to them, or what is still missing."""
    records, problem = _questions_in(FRESH_RESULTS)
    if problem:
        return None, problem
    try:
        prompts = contenders.read_prompts(contenders.VERSIONS[2])
        revisions = _revisions(prompts, ("E", "D"))
        files = {
            letter: contest.open_files((letter,), prompts, folder, contest.run_name(run, 2))[letter]
            for letter, run in (("E", router.RUN), ("D", baseline.RUN))
        }
    except (contenders.NotLogged, runs.CantRun, OSError, ValueError) as error:
        return None, first_line(error)
    questions = baseline.questions(*records)
    for letter, run in (("E", "router"), ("D", "baseline")):
        how = f"topdeck contest ask --version 2 --{run} --yes"
        if problem := _missing(questions, {letter: files[letter]}, baseline.ROUNDS, how):
            return None, problem
    return (records[0], revisions, files), None


def _marks_before() -> tuple[dict | None, str | None]:
    """Both lots of marks that were given before E was asked anything, as one."""
    records, problem = _questions_in(baseline.MARKS, baseline.RETRY_MARKS)
    return (None, problem) if problem else (baseline.together(*records), None)


def _write_the_sheets(lot: str = "") -> str:
    return f"Write the sheets with: topdeck contest marks{lot} --sheets"


def mark_retry(write_sheets: bool, write: bool, **settings) -> int:
    """The same for what came only with D's second answers, with some that is marked already
    beside it."""
    places = {"sheets": baseline.RETRY_SHEETS, "results": baseline.RETRY_MARKS}
    return mark_baseline(write_sheets, write, **places | settings, lot=" --retry")


def mark_router(write_sheets: bool, write: bool, **settings) -> int:
    """The same for what came only with E's answers. Its queries aren't marked: nothing that this
    card decides hangs on why a card was missed."""
    places = {"sheets": router.SHEETS, "results": router.MARKS}
    return mark_baseline(write_sheets, write, **places | settings, lot=" --router")


def mark_baseline(
    write_sheets: bool,
    write: bool,
    url: str | None = None,
    schema: str = graph.SCHEMA,
    folder: Path = runs.FOLDER,
    sheets: Path = baseline.SHEETS,
    results: Path = baseline.MARKS,
    lot: str = "",
) -> int:
    """Write the sheets that every card the contenders named is marked on, record the marks, or
    check the recorded ones against the answers and the graph. A second and a third lot hold what
    came only with D's second answers, and with E's."""
    plans, retry = lot == " --router", lot == " --retry"
    found, problem = _router_answers(folder) if plans else _baseline_answers(folder, retry)
    before = None
    if plans and not problem:
        before, problem = _marks_before()
    if problem:
        print(problem)
        return 1
    record, _, files = found
    queries: list[tuple[str, str]] = []
    if plans:
        cards = router.to_mark(record, before, files["E"].lines)
    elif retry:
        again = files.pop(baseline.AGAIN)
        cards, queries = baseline.to_mark(record, files, again)
    else:
        cards = baseline.brought(record, [line for file in files.values() for line in file.lines])
        queries = baseline.its_queries(record, files["D"].lines)
    how = _write_the_sheets(lot)
    looked = build_on_the_graph(
        url,
        schema,
        lambda connection: baseline.look_up(connection, record, cards, schema),
        "The sheets",
    )
    if looked is None:
        return 1
    names, texts, facts = looked
    now = baseline.sheets(record, cards, queries, texts)
    number = sum(map(len, cards.values()))
    marked = f"{number:,} cards"
    if plans:
        del now[baseline.QUERIES]
    else:
        marked += f" and {len(queries)} queries"
    if write_sheets:
        sheets.mkdir(parents=True, exist_ok=True)
        kept = []
        for name, sheet in now.items():
            path = sheets / f"{name}.json"
            # A file that can't be read comes back as None, and is left alone like one with marks.
            if path.exists() and baseline.has_marks(read_record(path)[0]):
                kept.append(path.name)
                continue
            words = json.dumps(sheet, indent=2, ensure_ascii=False)
            path.write_text(words + "\n", encoding="utf-8")
        and_queries = "" if plans else f" on {len(cards)}, and {len(queries)} queries on one"
        print(f"{len(now)} sheets are in {sheets}/: {number:,} cards{and_queries}.")
        if kept:
            print(
                f"Left as they were, since they may hold marks: {', '.join(kept)}. To start one "
                "again, move it aside first."
            )
        unseen = ["the answers", f"{baseline.AGREED}"]
        if not plans:
            unseen.append(f"{baseline.QUERIES}.json, which shows what D looked for")
        if lot:
            earlier = f"{baseline.MARKS}, nor the sheets it came from"
            if plans:
                earlier = (
                    f"{baseline.MARKS}, nor {baseline.RETRY_MARKS}, nor the sheets they came from"
                )
            unseen.append(f"{earlier}, which show which cards are new")
        print(
            f"Mark every row y or n. Whoever marks the cards sees neither {', nor '.join(unseen)}. "
            f"Then record the marks with: topdeck contest marks{lot} --write"
        )
        return 0
    if write:
        marks = {}
        for name, sheet in now.items():
            path = sheets / f"{name}.json"
            if not path.exists():
                print(f"Nothing was recorded. {path} isn't here. {how}")
                return 1
            filled, problem = read_record(path)
            if problem:
                print(f"Nothing was recorded. {problem}")
                return 1
            try:
                marks[name] = baseline.marks_on(name, filled, sheet)
            except ValueError as error:
                print(f"Nothing was recorded. {first_line(error)}.")
                return 1
        said = {
            "version": 2,
            "snapshot": SNAPSHOT_DATE,
            "questions": baseline.recorded(record, cards, marks, names, facts),
            "queries": [
                {
                    "question": question,
                    "query": contenders.words_hash(query),
                    "mark": "y" if mark else "n",
                }
                for (question, query), mark in zip(
                    queries, marks.get(baseline.QUERIES, []), strict=True
                )
            ],
        }
        results.write_text(json.dumps(said, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"The marks on {marked} are in {results}.")
        return 0
    if not results.exists():
        print(f"The cards aren't marked yet. {how}")
        return 1
    records, problem = _questions_in(baseline.AGREED, results)
    if problem:
        print(problem)
        return 1
    agreed, said = records
    if lot:
        wrong = baseline.unfit(record, cards, queries, said)
    else:
        wrong = baseline.problems(record, files, agreed, said)
    if not wrong:
        marks = {
            entry["id"]: [card["mark"] == "y" for card in entry["cards"]]
            for entry in said["questions"]
        }
        again = baseline.recorded(record, cards, marks, names, facts)
        wrong = [
            f"{old['id']}: the graph says something else of its cards"
            for old, new in zip(said["questions"], again, strict=True)
            if old != new
        ]
    for difference in wrong:
        print(f"  - {difference}")
    if wrong:
        print(f"The marks in {results} don't fit the answers or the graph.")
        return 1
    print(f"The marks on {marked} in {results} fit the answers and the graph.")
    return 0


def score_baseline(
    results: Path, write: bool, folder: Path = runs.FOLDER, marked: Path = baseline.MARKS
) -> int:
    """Version 2's baseline, from the kept replies and the marks: every contender's scores, why D
    missed what it missed, and whether that calls for links pulled out of rules text."""
    found, problem = _baseline_answers(folder)
    if not problem and not marked.exists():
        problem = f"The cards aren't marked yet. {_write_the_sheets()}"
    if not problem:
        records, problem = _questions_in(baseline.AGREED, marked)
    if problem:
        print(problem)
        return 1
    record, revisions, files = found
    if wrong := baseline.problems(record, files, *records):
        print(f"Nothing was scored. {marked} doesn't fit the answers: {wrong[0]}.")
        return 1
    scored = (
        {"version": 2}
        | _asked_with(revisions, freenumbers.TUNING)
        | baseline.result(record, files, *records)
    )
    _say_baseline(scored)
    how = "topdeck contest score --version 2 --baseline --write"
    return _keep_or_check(scored, results, write, how)


def score_retry(
    results: Path,
    write: bool,
    folder: Path = runs.FOLDER,
    marked: Path = baseline.MARKS,
    marked_again: Path = baseline.RETRY_MARKS,
) -> int:
    """D before and after its instructions were mended, against the same cards, and which of the
    two results decides on links."""
    found, problem = _baseline_answers(folder, retry=True)
    for path, lot in ((marked, ""), (marked_again, " --retry")):
        if not problem and not path.exists():
            problem = f"{path} isn't here. {_write_the_sheets(lot)}"
    if not problem:
        records, problem = _questions_in(baseline.AGREED, marked, marked_again)
    if problem:
        print(problem)
        return 1
    record, revisions, files = found
    again = files.pop(baseline.AGAIN)
    agreed, first, second = records
    for path, wrong in (
        (marked, baseline.problems(record, files, agreed, first)),
        (marked_again, baseline.unfit(record, *baseline.to_mark(record, files, again), second)),
    ):
        if wrong:
            print(f"Nothing was scored. {path} doesn't fit the answers: {wrong[0]}.")
            return 1
    scored = (
        {"version": 2}
        | _asked_with(revisions, freenumbers.TUNING)
        | baseline.retried(record, files, again, agreed, first, second)
    )
    _say_retry(scored)
    how = "topdeck contest score --version 2 --retry --write"
    return _keep_or_check(scored, results, write, how)


def score_router(
    results: Path,
    write: bool,
    folder: Path = runs.FOLDER,
    marked: Path = router.MARKS,
) -> int:
    """Contender E on the open questions, beside D asked once and D asked twice, all against the
    same cards, and whether E's wording stands."""
    found, problem = _router_answers(folder)
    if not problem and not marked.exists():
        problem = f"{marked} isn't here. {_write_the_sheets(' --router')}"
    if not problem:
        records, problem = _questions_in(baseline.AGREED, marked)
    if not problem:
        before, problem = _marks_before()
    if problem:
        print(problem)
        return 1
    record, revisions, files = found
    agreed, said = records
    cards = router.to_mark(record, before, files["E"].lines)
    if wrong := baseline.unfit(record, cards, [], said):
        print(f"Nothing was scored. {marked} doesn't fit the answers: {wrong[0]}.")
        return 1
    scored = (
        {"version": 2}
        | _asked_with(revisions, freenumbers.TUNING)
        | router.result(record, files, agreed, baseline.together(before, said))
    )
    wordings = contenders.revisions("E", contenders.read_prompts(contenders.VERSIONS[2]))
    _say_router(scored, changed=revisions["E"] != min(wordings))
    how = "topdeck contest score --version 2 --router --write"
    return _keep_or_check(scored, results, write, how)


def _say_columns(found: dict) -> None:
    """Every contender's scores, side by side."""
    columns, kinds = found["contenders"], found["questions"]

    def row(name: str, cells: Iterable[object]) -> None:
        print(f"  {name:34}" + "".join(f"{cell:>12}" for cell in cells))

    def rounds(numbers: Iterable[int]) -> str:
        return ", ".join(map(str, numbers))

    row("", columns)
    row(
        f"rulings right, of {kinds['ruling']}",
        [rounds(column["ruling"]["right_by_round"]) for column in columns.values()],
    )
    row(
        "right with or without a source",
        [rounds(column["ruling"]["answer_right_by_round"]) for column in columns.values()],
    )
    for kind in ("meaning", "mixed", "both"):
        for name in scales.MEASURES:
            row(f"{kind}, {name}", [f"{column[kind][name]:.4f}" for column in columns.values()])
    row(
        f"agreed cards named, of {found['agreed_cards']}",
        [rounds(column["agreed_by_round"]) for column in columns.values()],
    )
    row("names no card bears", [column["invented"] for column in columns.values()])
    row("cost", [f"${column['cost']:.4f}" for column in columns.values()])


def _say_baseline(found: dict) -> None:
    print(f"The {sum(found['questions'].values())} open questions, asked three times each:\n")
    _say_columns(found)
    marks = found["marks"]
    print(
        f"\nThe marks: {marks['count']} of {marks['cards']} cards count. Of the "
        f"{marks['agreed_cards_that_came_back']} cards that came back and that both helpers had "
        f"marked alike, {marks['marked_as_the_helpers_did']} were marked as they did."
    )
    print("\nWhy D missed a card that counts, or named one that doesn't, over the three rounds:\n")
    for cause, count in found["why_d_missed"].items():
        print(f"  {count:6}  {cause}")
    print("\nThe two bars for links pulled out of rules text, both set before the run:")
    _say_bars(found["bars"])
    print(
        "\nBoth hold, so the results call for links."
        if found["links_are_called_for"]
        else "\nThey don't both hold, so the results don't call for links."
    )


def _say_router(found: dict, changed: bool) -> None:
    print(
        f"The {sum(found['questions'].values())} open questions, asked three times each, of E, of "
        "D, and of D as if each had been asked twice:\n"
    )
    _say_columns(found)
    marks = found["marks"]
    twice = marks["marked_twice"]
    print(
        f"\nThe marks: {marks['count']} of {marks['cards']} cards count. Of the {twice['cards']} "
        f"cards that were marked before, {twice['cards_the_same']} got the same mark."
    )
    cut = ", ".join(f"{count} of {name}'s" for name, count in found["cut_off"].items())
    print(f"Answers that ran out of room before they were whole: {cut}.")
    _say_plans(found["plans"])
    out = found["f1_without_each"]
    print("\nThe F1 on Meaning and Mixed, with each question left out in turn:\n")
    for name in found["contenders"]:
        low, high = (pick(out, key=lambda one: out[one][name]) for pick in (min, max))
        print(
            f"  {name:8} from {out[low][name]:.4f} without {low} to {out[high][name]:.4f} without "
            f"{high}"
        )
    print("\nThe two bars for E's wording, both set before the run:")
    _say_bars(found["bars"])
    if found["ready_as_it_stands"]:
        print("\nBoth hold, so E is ready as it stands.")
    elif changed:
        print("\nThey don't both hold, but E's wording has had its one change, so it stays.")
    else:
        print("\nThey don't both hold, so E's wording gets its one change.")


def _say_plans(found: dict[str, dict]) -> None:
    print("\nThe routes E's steps took, and its plans step by step:\n")
    for kind, plans in found.items():
        routes = ", ".join(f"{route} {count}" for route, count in plans["routes"].items())
        print(f"  {kind}, {plans['plans']} plans: {routes}")
        for taken, count in plans["in_order"].items():
            print(f"  {count:6}  {taken or 'no plan that could be used'}")


def _say_bars(bars: dict[str, bool]) -> None:
    for bar, met in bars.items():
        print(f"  {'holds' if met else 'does not':10}{bar}")


def _say_retry(found: dict) -> None:
    print(
        f"The {sum(found['questions'].values())} open questions, asked three times each, and D "
        "three times more under its new wording:\n"
    )
    _say_columns(found)
    marks = found["marks"]
    twice = marks["marked_twice"]
    print(
        f"\nThe marks: {marks['count']} of {marks['cards']} cards count. Of the {twice['cards']} "
        f"cards that were marked a second time, {twice['cards_the_same']} got the same mark, and "
        f"of the {twice['queries']} queries {twice['queries_the_same']} did."
    )
    print("\nWhy D missed a card that counts, or named one that doesn't, before and after:\n")
    was, now = found["why_d_missed"].values()
    for cause, count in was.items():
        print(f"  {count:6}  {now[cause]:6}  {cause}")
    print("\nThe two bars for links pulled out of rules text, on D's second answers:")
    _say_bars(found["bars"])
    print("\nThe new wording is kept if all of these hold:")
    _say_bars(found["kept_if"])
    print(
        "\nThey do, so it is kept, and its answers decide."
        if found["the_new_wording_is_kept"]
        else "\nThey don't, so the old wording and the first result stand."
    )
    call = found["links_are_called_for"]
    print(f"The results {'call' if call else 'do not call'} for links.")


def _scored(
    questions: list[contest.Question],
    files: dict[str, runs.RunFile],
    prompts: contenders.Prompts,
) -> dict:
    """The record of the tuning side: how it was asked, and every score."""
    revisions = _revisions(prompts, files)
    return _asked_with(revisions, freenumbers.TUNING) | scales.result(questions, files)


def _asked_with(revisions: dict[str, int], side: str) -> dict:
    return {
        "snapshot": SNAPSHOT_DATE,
        "side": side,
        "model": claude.MODEL,
        "effort": claude.EFFORT,
        "max_tokens": claude.MAX_TOKENS,
        "revisions": revisions,
    }


def score_final(
    results: Path,
    write: bool,
    folder: Path = runs.FOLDER,
    opened_file: Path = final.OPENED,
    page: Path = failures.FAILURES_PAGE,
    readme: Path = Path("README.md"),
) -> int:
    """The final table, the README's part about it and the page of wrong answers, all from the
    kept replies, checked against the ones on record."""
    questions, problem = _final_side(opened_file, folder)
    tuning, wrong = _tuning_side()
    if problem or wrong:
        print(problem or wrong)
        return 1
    try:
        prompts = contenders.read_prompts()
        files = contest.open_files(contenders.LETTERS, prompts, folder, "final")
        before = contest.open_files(contenders.LETTERS, prompts, folder)
        left_out = filters_module.left_out(golden_module.load())
    except (contenders.NotLogged, runs.CantRun, OSError, ValueError) as error:
        print(first_line(error))
        return 1
    problem = (
        _missing(questions, files, contest.ONCE, "topdeck contest ask --final --yes")
        or _missing(tuning, before, contest.ONCE, "topdeck contest ask --yes")
        or _missing(
            tuning[: contest.AGAIN],
            before,
            contest.AGAIN_REPEATS,
            "topdeck contest ask --again --yes",
        )
    )
    if problem:
        print(problem)
        return 1
    found = _asked_with(_revisions(prompts), golden_module.HELD_BACK) | final.table(
        questions, files, tuning, before, left_out
    )
    _say_grid(found)
    _say_chosen(found)
    how = "topdeck contest score --final --write"
    wrong = failures.render(final.sides(questions, files, tuning, before, found["answers"]))
    try:
        table = report.put_in(readme.read_text(encoding="utf-8"), report.render(found))
    except (OSError, ValueError) as error:
        print(f"\n{first_line(error)}")
        return 1
    for path, said in ((page, wrong), (readme, table)):
        if write:
            path.write_text(said, encoding="utf-8")
        elif not path.exists() or path.read_text(encoding="utf-8") != said:
            print(f"\n{path} doesn't say what the replies say. Write it with: {how}")
            return 1
    return _keep_or_check(found, results, write, how)


def _keep_or_check(found: dict, results: Path, write: bool, how: str) -> int:
    """Write the scores down, or set them against the ones on record."""
    if write:
        results.parent.mkdir(parents=True, exist_ok=True)
        results.write_text(json.dumps(found, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\nRecorded in {results}.")
        return 0
    recorded, problem = read_record(results)
    if problem:
        print(f"\n{problem} Record it with: {how}")
        return 1
    differences = [
        key for key in sorted(set(found) | set(recorded)) if found.get(key) != recorded.get(key)
    ]
    if differences:
        print(f"\nThese differ from {results}: {', '.join(differences)}.")
        print("The scores do not match the record.")
        return 1
    print(f"\nEvery score matches {results}.")
    return 0


def _say_chosen(found: dict) -> None:
    """My own questions, by the way each is scored, and how far answers move by themselves."""
    columns = found["contenders"]
    print(f"\nMy own {found['questions']['chosen']} questions, by the way they are scored:\n")
    print(f"  {'':16}" + "".join(f"{letter:>12}" for letter in columns))
    for method in final.METHODS:
        cells = [column["chosen"][method] for column in columns.values()]
        print(
            f"  {method:16}"
            + "".join(f"{f'{cell["right"]} of {cell["questions"]}':>12}" for cell in cells)
        )
    by_hand = [
        column["chosen"]["cite or decline"].get("to_check_by_hand", 0)
        for column in columns.values()
    ]
    print(f"  {'to check':16}" + "".join(f"{count:>12}" for count in by_hand))
    print()
    for letter, column in columns.items():
        again = column["asked_three_times"]
        print(
            f"  {letter}: asked {again['questions']} questions three times, it got "
            f"{', '.join(map(str, again['right']))} right, and {again['moved']} of them were "
            "right one time and wrong another"
        )


def _say_grid(found: dict) -> None:
    columns = found["contenders"]
    side = found["side"].replace("_", "-")
    print(f"Questions answered whole and right, on the {side} side:\n")
    print(f"  {'':14}" + "".join(f"{letter:>12}" for letter in columns))
    for group in contest.GROUPS:
        cells = [column["types"][group] for column in columns.values()]
        print(
            f"  {group.replace('_', ' '):14}"
            + "".join(f"{f'{cell["right"]} of {cell["questions"]}':>12}" for cell in cells)
        )
    for name in ("originals", "paraphrases"):
        cells = [column["wording"][name] for column in columns.values()]
        print(
            f"  {name:14}"
            + "".join(f"{f'{cell["right"]} of {cell["questions"]}':>12}" for cell in cells)
        )
    wrong = [
        sum(cell["sure_and_wrong"] for cell in column["types"].values())
        for column in columns.values()
    ]
    print(f"  {'sure and wrong':14}" + "".join(f"{count:>12}" for count in wrong))
    print()
    for letter, column in columns.items():
        seconds = column["seconds"]
        print(
            f"  {letter}: ${column['cost_per_answer']:.5f} an answer, ${column['cost']:.2f} in "
            f"all; the model's own time is {seconds['typical']:.1f} s for a typical answer and "
            f"{seconds['slow']:.1f} s for a slow one"
        )
        if queries := column.get("queries"):
            print(
                f"     its queries: {queries['ran first time']:,} worked the first time, "
                f"{queries['ran on the second try']:,} on the second try and "
                f"{queries['never ran']:,} on neither, and none was written for "
                f"{queries['none written']:,}; {queries['right']:,} of "
                f"{queries['questions_with_an_answer']:,} brought the true rows back"
            )
    print()
    for name, gap in found["comparisons"].items():
        both, on, where = name.partition(" on ")
        first, second = both.split(" against ")
        print(
            f"  {second} less {first}{on}{where}: "
            f"{100 * gap['difference']:+.0f} points on the same "
            f"{gap['questions']} questions (95% interval {100 * gap['low']:+.0f} to "
            f"{100 * gap['high']:+.0f})"
        )


def draw_figures(root: Path = Path(".")) -> int:
    """Draw every chart from the recorded results. Needs the figures extra."""
    try:
        from topdeck import figures
    except ModuleNotFoundError as error:
        if error.name != "matplotlib" and not (error.name or "").startswith("matplotlib."):
            raise
        print("Drawing needs matplotlib. Install every extra with: uv sync --locked --all-extras")
        return 1
    try:
        written = figures.draw_all(root)
    except (OSError, ValueError) as error:
        print(f"The charts were not drawn: {first_line(error)}")
        return 1
    print(f"Drew {len(written)} images into {figures.OUT}/ from the records in results/.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
