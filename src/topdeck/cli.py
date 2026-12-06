"""The `topdeck` command."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from collections.abc import Callable
from pathlib import Path

import psycopg

from topdeck import answers as answers_module
from topdeck import chosen as chosen_module
from topdeck import crosscheck, graph, outofscope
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
            counts = graph.build(connection, cards, printings, schema, extra)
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


def main(argv: list[str] | None = None) -> int:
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

    for sub in (fetch_parser, count_parser, build_parser):
        sub.add_argument("--data", type=Path, default=DATA_DIR, help="where the card files live")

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
    if arguments.command == "graph":
        if arguments.action == "build":
            return build_graph(arguments.data)
        return count_graph(GRAPH_RESULTS, arguments.write)
    if arguments.action == "fetch":
        return fetch_cards(arguments.data, arguments.yes)
    return count_cards(arguments.data, RESULTS, arguments.write)


def draw_figures(root: Path = Path(".")) -> int:
    """Draw every chart from the recorded results. Needs the figures extra."""
    try:
        from topdeck import figures
    except ModuleNotFoundError as error:
        if error.name != "matplotlib" and not (error.name or "").startswith("matplotlib."):
            raise
        print("Drawing needs matplotlib. Install it with: uv sync --extra figures")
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
