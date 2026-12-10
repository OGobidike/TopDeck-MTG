"""The Comprehensive Rules, and what they decide in question 96's pool.

Question 96 asks which mechanics have only ever appeared on one single card. Its pool is
every keyword name that sits on exactly one card, and its rule is: right when the name is
a keyword ability, a keyword action or an ability word the Comprehensive Rules list. The
rules decide every name they can, and I mark only the names they can't place.

The rules are Wizards of the Coast's plain text file, pinned by its SHA-256 like the card
files (topdeck.snapshot.COMPREHENSIVE_RULES). Their text never enters the repo: the record
keeps rule numbers and names only.

How the file is read:

- The rules are the text before the second line that is exactly "Glossary"; the first is
  in the contents. The Glossary is the text after it, up to the line that is exactly
  "Credits": entries split by blank lines, each entry's first line its headword. A
  headword that names more than one term, such as "Protect, Protector", is split at each
  ", ", and "(Obsolete)" after a term that is no longer used is dropped.
- The titles are the names in the lines "701.N. Name" (keyword actions) and "702.N. Name"
  (keyword abilities), for N of 2 or more, since 701.1 and 702.1 are introductions, and
  the ability words rule 207.2c lists.

Names, titles and headwords are matched in lower case, with curly apostrophes made
straight. A word is a run of word characters and hyphens; a whole word or phrase has
neither on either side. Each name falls in one of three tiers:

- right by the rules: it is a title. The record keeps the title's rule number.
- mine to mark: it is no title, but one of five checks finds it near the rules, and the
  record keeps each that applies. It holds a title as a whole word or phrase. A title of
  at least 4 letters is glued to the start or the end of one of its words, as in
  "Halflingcycling" or "Fast Healing". It is a whole phrase in the text of a numbered
  line of rule 701 or 702, their subrules included. It is a Glossary headword. Or it is a
  whole word or phrase inside a longer headword, as "Stun" is in "Stun Counter".
- wrong by the rules: none of the five checks finds it. The rules may still use the
  words elsewhere, in an example or another rule; the checks don't read there.

topdeck.crosscheck decides every name again by the same rules written a second time,
apart from these, and must put every name in the same tier for the same reasons. That
catches a slip in the code, not a rule I wrote wrong: both follow the same rules.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from topdeck.snapshot import BulkFile

QUESTION = 96
RIGHT = "right by the rules"
MINE = "mine to mark"
WRONG = "wrong by the rules"
TIERS = (RIGHT, MINE, WRONG)
KINDS = {"701": "keyword actions", "702": "keyword abilities", "207.2c": "ability words"}
# Why the rules come near a name they don't list, in the order a sheet says them.
REASONS = ("holds", "glued", "named in", "glossary", "in a headword")
GLUED_LETTERS = 4
OBSOLETE = " (obsolete)"

_TITLE = re.compile(r"(70[12])\.(\d+)\. (.+)")
_NUMBERED = re.compile(r"(70[12]\.\d+[a-z]*)\.? (.*)")
_ABILITY_WORDS = "207.2c "
_ABILITY_WORDS_LEAD = "The ability words are "
# A whole word or phrase: no word character and no hyphen on either side.
_WHOLE = r"(?<![\w-]){}(?![\w-])"
# Glued to one word: joined on at one side and standing free at the other.
_GLUED = r"(?<![\w-]){0}(?=[\w-])|(?<=[\w-]){0}(?![\w-])"
_QUOTES = "\"'“”‘’"


def plain(text: str) -> str:
    """Text as names and titles are matched: lower case, with curly apostrophes straight."""
    return text.replace("’", "'").replace("‘", "'").lower()


@dataclass(frozen=True)
class Title:
    name: str  # as matched: plain()
    rule: str  # 701.45, 702.65 or 207.2c
    kind: str


@dataclass(frozen=True)
class Rules:
    titles: tuple[Title, ...]
    # Every numbered line of rules 701 and 702, as (its number, its text), in file order.
    lines: tuple[tuple[str, str], ...]
    headwords: frozenset[str]

    def counts(self) -> dict[str, int]:
        """How many titles of each kind the rules list."""
        return {kind: sum(t.kind == kind for t in self.titles) for kind in KINDS.values()}


def read(path: Path) -> Rules:
    """Read the rules' titles, the numbered lines of rules 701 and 702, and the Glossary's
    headwords. Raises ValueError when the file is not laid out as the rules are."""
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    glossary = [number for number, line in enumerate(lines) if line == "Glossary"]
    if len(glossary) < 2:
        raise ValueError(f"{path.name} has no Glossary after its contents")
    credits = [n for n, line in enumerate(lines) if line == "Credits" and n > glossary[1]]
    if not credits:
        raise ValueError(f"{path.name} has no Credits after its Glossary")
    rules, after = lines[: glossary[1]], lines[glossary[1] + 1 : credits[0]]
    titles = []
    for line in rules:
        found = _TITLE.fullmatch(line)
        if found and int(found[2]) >= 2:
            titles.append(Title(plain(found[3].strip()), f"{found[1]}.{found[2]}", KINDS[found[1]]))
    titles += [Title(word, "207.2c", KINDS["207.2c"]) for word in ability_words(rules)]
    numbered = tuple((found[1], found[2]) for line in rules if (found := _NUMBERED.fullmatch(line)))
    headwords, entry = set(), []
    for line in [*after, ""]:
        if line.strip():
            entry.append(line)
        elif entry:
            headwords |= terms(entry[0])
            entry = []
    return Rules(tuple(titles), numbered, frozenset(headwords))


def terms(headword: str) -> set[str]:
    """The terms a Glossary headword names, as matched: split at each ", ", each without
    its quotes, and without "(Obsolete)" after a term no longer used."""
    found = set()
    for part in plain(headword.strip()).removesuffix(OBSOLETE).split(", "):
        term = part.strip().strip(_QUOTES).strip()
        if term:
            found.add(term)
    return found


def ability_words(rules: list[str]) -> list[str]:
    """The ability words rule 207.2c lists, as matched."""
    for line in rules:
        if line.startswith(_ABILITY_WORDS) and _ABILITY_WORDS_LEAD in line:
            listed = line.split(_ABILITY_WORDS_LEAD, 1)[1].strip().removesuffix(".")
            return [plain(word.strip()) for word in re.split(r", and |, ", listed)]
    raise ValueError("rule 207.2c lists no ability words")


def letters(text: str) -> int:
    return sum(character.isalpha() for character in text)


def whole(phrase: str) -> re.Pattern:
    return re.compile(_WHOLE.format(re.escape(phrase)))


def glued(title: str, name: str) -> bool:
    """A title of at least 4 letters at the start or the end of one of the name's words,
    with more of that word joined on, and no space or other break between."""
    if letters(title) < GLUED_LETTERS:
        return False
    return bool(re.search(_GLUED.format(re.escape(title)), name))


def tiers(names: list[str], rules: Rules) -> list[dict]:
    """Each name with its tier, and its rule number or the reasons the rules come near it,
    in the order given."""
    by_title: dict[str, Title] = {}
    for title in rules.titles:
        by_title.setdefault(title.name, title)
    patterns = [(title, whole(title.name)) for title in rules.titles]
    lines = [(number, plain(text)) for number, text in rules.lines]
    headwords = sorted(rules.headwords)
    out = []
    for name in names:
        matched = plain(name)
        if matched in by_title:
            out.append({"name": name, "tier": RIGHT, "rule": by_title[matched].rule})
            continue
        reasons = []
        for title, pattern in patterns:
            if pattern.search(matched):
                reasons.append({"why": "holds", "title": title.name, "rule": title.rule})
            if glued(title.name, matched):
                reasons.append({"why": "glued", "title": title.name, "rule": title.rule})
        phrase = whole(matched)
        named = next((number for number, text in lines if phrase.search(text)), None)
        if named is not None:
            reasons.append({"why": "named in", "rule": named})
        if matched in rules.headwords:
            reasons.append({"why": "glossary"})
        inside = next((h for h in headwords if h != matched and phrase.search(h)), None)
        if inside is not None:
            reasons.append({"why": "in a headword", "headword": inside})
        if reasons:
            out.append({"name": name, "tier": MINE, "reasons": in_order(reasons)})
        else:
            out.append({"name": name, "tier": WRONG})
    return out


def in_order(reasons: list[dict]) -> list[dict]:
    """Reasons in the order a sheet says them: the kind of reason, then the title."""
    return sorted(reasons, key=lambda r: (REASONS.index(r["why"]), r.get("title", "")))


def tally(decided: list[dict]) -> dict[str, int]:
    return {tier: sum(entry["tier"] == tier for entry in decided) for tier in TIERS}


def said(reason: dict) -> str:
    """A reason in words, for the sheet I mark."""
    if reason["why"] == "holds":
        return f"holds '{reason['title']}' ({reason['rule']})"
    if reason["why"] == "glued":
        return f"glued to '{reason['title']}' ({reason['rule']})"
    if reason["why"] == "named in":
        return f"named in rule {reason['rule']}"
    if reason["why"] == "in a headword":
        return f"in the Glossary headword '{reason['headword']}'"
    return "a Glossary headword"


def record(decided: list[dict], rules: Rules, pool: dict, file: BulkFile) -> dict:
    """The record of what the rules decide: the file, the pool, and each name with its
    tier and its rule number or reasons. Names and numbers only, never the rules' text."""
    return {
        "question": QUESTION,
        "rules": {
            "name": file.name,
            "file": file.filename,
            "effective": file.snapshot,
            "bytes": file.packed_bytes,
            "sha256": file.sha256,
        },
        "pool": {"size": len(decided), "query_sha256": pool["query_sha256"]},
        "titles": rules.counts(),
        "tiers": tally(decided),
        "names": decided,
    }


def pool_of(chosen_record: dict) -> dict:
    """Question 96 as the record of my 108 keeps it. Raises ValueError when it is not
    there as a pool of names."""
    for question in chosen_record.get("questions", []):
        if question.get("number") == QUESTION:
            if question.get("method") != "pooled" or question.get("answer_form") != "values":
                raise ValueError(f"question {QUESTION} is not a pool of names in the record")
            return question
    raise ValueError(f"question {QUESTION} is not in the record")


def differences(found: dict, recorded: dict) -> list[str]:
    """Where a fresh reading differs from the record, name by name."""
    out = [
        f"{key}: differs from the record"
        for key in ("question", "rules", "pool", "titles", "tiers")
        if found.get(key) != recorded.get(key)
    ]
    mine = {entry["name"]: entry for entry in found.get("names", [])}
    theirs = {entry.get("name"): entry for entry in recorded.get("names", [])}
    for name in sorted(set(mine) | set(theirs), key=str):
        if name not in theirs:
            out.append(f"{name}: not in the record")
        elif name not in mine:
            out.append(f"{name}: recorded, but not in the pool now")
        elif mine[name].get("tier") != theirs[name].get("tier"):
            was = theirs[name].get("tier")
            out.append(f"{name}: {mine[name]['tier']} now, {was} in the record")
        elif mine[name] != theirs[name]:
            out.append(f"{name}: {mine[name]['tier']} as recorded, but for other reasons")
    if not out and [e["name"] for e in found["names"]] != [
        e.get("name") for e in recorded.get("names", [])
    ]:
        out.append("names: in another order than the record's")
    return out
