# 🃏 TopDeck: how the pools were marked

Claude marked the 765 rows of the 17 pool sheets on 2026-12-15, at my request, and I haven't checked its marks. This page keeps, word for word, what each marking run was given and what the final look decided, so a reader can see what the 18 pooled keys rest on. The marks are in [`results/pool_marks.json`](../results/pool_marks.json). The sheets and the two passes stay out of the repo, since they hold card text or reasons drawn from it, so a reader can't check the counts below against them.

## How the marks were made

1. **Ten runs, two passes.** Ten Claude runs marked the sheets, two on each of five groups: question 6; questions 46 and 64; questions 60 and 83; questions 96 and 70; and questions 3, 27, 31, 44, 49, 50, 53, 55, 71 and 80. Neither run on a group saw the other's marks.
2. **One brief, one note per group.** Every run had the brief below and the note for its group. Each prompt also named the brief's three places (the sheets, the pinned rules file and the run's own output folder) and told the run to open no folder but the sheets and its own. Both passes had the same brief and the same notes, so their agreement shows the marks are consistent, not that two judges checked each other.
3. **The passes agreed on 762 of the 765 rows.** They split on 3 rows and both marked 2 rows ?, all listed under the final look below.
4. **A final look by Claude.** It settled those 5 rows and overruled both passes on 2 rows of question 6. For the 2 rows marked ?, it read each card's power from the pinned card files, which the sheets don't show.

## The brief

Every run read this, with `SHEETS`, `RULES` and `OUT` standing for the three places its prompt named:

````markdown
# Marking brief: TopDeck-MTG pooled questions

You are one of several independent markers building the answer key for a Magic: The Gathering
question benchmark. Each sheet is one question. A broad database query gathered every card (or
word, or name) that could possibly be an answer; the question's owner wrote a rule BEFORE marking
that says which rows are right. Your job is to mark every row of your sheets by that rule.

The marks become the key that AI systems are scored against, so accuracy is everything. Another
marker is marking the same sheets blind; disagreements are re-examined. Do not look for, read or
guess at anyone else's marks.

## Where things are

- Sheets (read only, never edit them): `SHEETS/pool-NNN.md`
- Each sheet opens with the question, the answer form, **the rule**, and how to mark. Then a table:
  one row per candidate, numbered from 1. Card rows show name, Scryfall link, mana cost, type line
  and rules text (faces of a two-faced card are separated by `<br>`, and line breaks inside a
  card's text are also shown as `<br>`). The last column, "My mark", is blank.
- The pinned Comprehensive Rules (only needed for question 96): `RULES`

## How to judge

1. Read the sheet's rule word for word and apply it literally to the text shown on the row. The rule
   is the law, even where you think the question could be read another way.
2. Judge from the rules text on the row, with ordinary knowledge of how Magic's rules work
   (reminder text, keywords, what "destroy", "exile", "sacrifice", "hexproof", "commander" mean).
   The card data is from November 2026, newer than your training: trust the text shown, not memory.
3. Mark `y` if the row is right by the rule, `n` if it is not.
4. Mark `?` only when the text shown genuinely cannot settle it under the rule (for example the rule
   turns on a fact the row doesn't show and the rules can't tell you). A hard call is not a `?`:
   think it through and decide. Expect `?` to be rare.
5. For every row give a short reason (at most 25 words) that names the decisive words of the card
   text, e.g. "Destroy all creatures. MV 4, castable normally." or "Only taps for G; one mana."

## Output

For each sheet you mark, write one JSON file to `OUT/pool-NNN.json` (use the Write tool), exactly:

```json
{"sheet": "pool-NNN.md", "rows": [
  {"n": 1, "name": "<the row's name exactly as in its second column>", "mark": "y", "why": "..."},
  ...
]}
```

- One entry per table row, in order, `n` from 1 to the last row; no row skipped, none added.
- `mark` is exactly one of `"y"`, `"n"`, `"?"`.
- Write nothing anywhere else. Do not run the project's commands, do not touch the network.
- Before finishing, re-read your JSON: count its rows against the sheet's rows, and spot-check
  five reasons against the sheet.

## Your final reply

Reply with: each sheet, its row count, how many y / n / ?, and every `?` with its reason. Then any
row where the rule itself seemed unclear to you (sheet, row, name, what was unclear). Keep it short.
````

## The note for each group

Each run's prompt ended with its group's note, word for word as below.

**Question 6:**

> Your sheet: pool-006.md (question 6, 246 rows: the cheapest black board wipe). Read the whole sheet in parts if it is long; mark all 246 rows.
>
> Question 6 needs care on its rule's exact terms: one spell or ability of the card must be able to remove every creature (or every creature of a kind it names) from all players at once; the card must be castable for its mana value in the ordinary way; X counts as 0 wherever it appears. Record each card's mana value in your reason (e.g. "MV 3").

**Questions 46 and 64:**

> Your sheets: pool-046.md (question 46, 113 rows: lands that tap for any colour with no drawback at all) and pool-064.md (question 64, 45 rows: Golgari-coloured lands that can become creatures). Mark every row of both.
>
> On question 46, apply the rule's list of drawbacks strictly (no damage, life, counter, sacrifice or other cost, no entering tapped, no limit on colours or on what the mana is spent on; a limit like Command Tower's commander-colours counts as a limit).

**Questions 60 and 83:**

> Your sheets: pool-060.md (question 60, 80 rows: Elves that tap for more than one mana by themselves) and pool-083.md (question 83, 53 rows: cards that can be your commander without being a legendary creature). Mark every row of both.
>
> On question 60 the test is literal: on a battlefield where you control nothing else, does one use of the Elf's own tap ability add two or more mana? On question 83, read the rule's three routes (own text says it can be your commander; text makes it a creature everywhere but the battlefield, as Grist's does; a Background) and check the type line for "Legendary Creature".

**Questions 96 and 70:**

> Your sheets: pool-096.md (question 96, 59 rows) and pool-070.md (question 70, 45 rows). Mark every row of both.
>
> Question 96's rows are names found on one card each, which an automatic check against the rules could not place; each row says why. The rule: right only if the name is a keyword ability, a keyword action or an ability word that the Comprehensive Rules list. Check each name against RULES yourself with grep: keyword actions are the 701.x section headings, keyword abilities the 702.x headings, and ability words are listed in 207.2c. A name that is only a named mode, a flavour word or an ability's own title is not. Quote the rule number in your reason when it is right.
>
> Question 70's rows are words written just before "token", each with up to two cards naming such a token. Right only if the word names a kind of token that is not a creature when it is made, as Treasure and Food are. Words like "Attacking" or a creature type are not kinds of non-creature token.

**Questions 3, 27, 31, 44, 49, 50, 53, 55, 71 and 80:**

> Your sheets, ten small ones: pool-003.md, pool-027.md, pool-031.md, pool-044.md, pool-049.md, pool-050.md, pool-053.md, pool-055.md, pool-071.md, pool-080.md (124 rows in all). Mark every row of each, one JSON file per sheet.
>
> A fact the sheet for question 53 does not show, taken from the project's own printings table (paper printings in ordinary sets): Assault Intercessor was printed only at rare; Cruel Celebrant only at uncommon; Elas il-Kor, Sadistic Pilgrim at rare and uncommon; Embalmed Ascendant only at uncommon; Life Insurance only at rare; Zahur, Glory's Past only at rare. None of the six has a common printing, which the rule requires.
>
> Question 31 keys on the lowest mana value, so record each card's mana value in your reason (e.g. "MV 1").

## The final look

These 7 rows are the only ones where the recorded mark is not the mark both passes gave.

| Question | Row | Card | Pass 1 | Pass 2 | Recorded | Why |
| --- | --- | --- | --- | --- | --- | --- |
| 6 | 77 | Forced March | y | y | n | With X as 0 it destroys only creatures of mana value 0: X decides what it removes, which the rule's X clause rules out |
| 6 | 139 | Mutilate | y | n | y | No X; its -1/-1 grows with each Swamp you control, so one cast can remove every creature |
| 6 | 204 | Sphere of Annihilation | y | y | n | The X clause judges a card at X as 0, and a kind set by X itself then shrinks to mana value 0, not every creature |
| 6 | 210 | Swarmyard Massacre | y | n | y | No X; its -1/-1 grows with each Insect, Rat, Spider or Squirrel you control, so it can remove every creature of the kind it names |
| 6 | 215 | Terisiare's Devastation | y | n | y | With X as 0 its -1/-1 still grows with each artifact you control, so it can remove every creature |
| 60 | 73 | Topiary Lecturer | ? | ? | n | The sheet doesn't show its power; the card files give it as 1, so alone it adds one mana |
| 60 | 80 | Woodland Weavemaster | ? | ? | n | The sheet doesn't show its power; the card files give it as 1, and its boost needs another Elf to enter |

Marked as both passes gave them, Sphere of Annihilation at mana value 1 would be question 6's whole key, and Forced March would join the 8 at mana value 3. The rows that split don't move the key, since all three cost 4 or 5.
