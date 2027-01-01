# 🃏 TopDeck: blueprint

**Questions about Magic: The Gathering cards, answered five ways, with every answer scored by code.**

Written 2026-11-20, before any code. This is the plan the repo is built against. When the plan changes, this file changes with it.

## The idea

TopDeck answers questions about Magic: The Gathering cards five ways, from a model's bare memory up to a knowledge graph, and measures what each step up buys and what it costs.

Most assistants today search by meaning: they fetch the few passages that sound most like the question, then answer from those. That works for "what does Counterspell do?". It fails for "how many red Goblins cost two mana or less?", because counting needs every matching card, not the five that sound closest.

A knowledge graph stores each fact as a link: this card is red, this card is a Goblin, this card was printed in that set. A query over those links can count, filter and hop from fact to fact, and return an exact answer.

That a database can count and a top-five search can't is known before the first run, so it is not the finding. **The open questions are these:**

- How often does a model write the right query, and how often is it wrong while sounding sure?
- How much does the wording of a question move the answer?
- How much of the graph's gain can plain filters already reach?
- Does knowledge pulled out of rules text help, or mislead? [Version 2 leaves this one open.](#version-2-and-its-rules)
- What does each answer cost?

Code checks nearly every answer against a true answer that a query can prove. The few that need a judgement are marked blind, and I say which they are.

I started TopDeck in 2024 as a notebook that asked three questions about the cards and stopped before answering them. This rebuild answers those three first, then builds the system.

## Why this build

TopDeck shows four skills none of my other projects show yet, and it reuses the scoring from The Disease Division, my project that attacks and defends a search-based assistant.

| What TopDeck shows | Where my other projects stop |
| --- | --- |
| Answers from a knowledge graph, compared with search on the same questions | The Disease Division searches by meaning and by keywords only |
| A model that writes database queries, fenced in so it can only read | No project lets a model run a tool yet |
| Facts pulled out of free text, scored against blind labels (planned, but not in version 2) | Nothing yet |
| Telling apart what a model remembers from what it looked up | The Disease Division avoids the problem with a made-up airline; here I test it |

**Where the idea comes from.** A September 2024 paper from Ant Group and Zhejiang University calls it Knowledge Augmented Generation, or KAG ([arXiv 2409.13731](https://arxiv.org/abs/2409.13731)). Its abstract reports its method scoring 19.6% and 33.5% higher than earlier methods on two public tests of multi-step questions.

TopDeck is inspired by that paper and is not a copy of it. I take three of its ideas: a graph laid out so a model can read it, a link from every fact back to its source text, and questions broken into steps. I build them by hand so that I can measure each part and explain it. The paper's own framework runs as a separate stack of services under Docker Compose, by [its README](https://github.com/OpenSPG/KAG).

**How this differs from a model writing SQL.** At its core the graph route is a model writing queries over tables, and I'd rather say so than have a reader point it out. Three things were planned on top: every link carries its source, some links are knowledge extracted from text with a measured error rate, and a router decides when the graph is the wrong tool. Version 2 leaves out the second, and [its rules](#version-2-and-its-rules) say why.

## The cards

The cards come from Scryfall's free bulk files, downloaded once, pinned by date and fingerprint, and never committed to the repo.

| File | What it holds | What I use it for | Measured on 2026-11-21 |
| --- | --- | --- | --- |
| Oracle Cards | One entry per unique card, with its current rules text | The graph's cards, colours, types and rules text | 39,356 entries; 25.5 MB packed, 211.5 MB unpacked |
| Default Cards | One entry per printing of every card, in English where it exists | Artists, sets and first-printing dates, which belong to a printing and not to a card | 120,211 printings in 1,069 sets by 2,626 artists; 81.3 MB packed, 657.2 MB unpacked |

Three more files were pinned a day later, on 2026-11-22:

| File | What it holds | What I use it for | Measured on 2026-11-22 |
| --- | --- | --- | --- |
| Rulings | Official rulings on how cards work, each tied to its card | Rules questions, answered with the ruling they rest on | 80,928 rulings, 69 of them written by Scryfall's staff; 5.5 MB packed |
| Oracle Tags | Community labels on what cards do, from Scryfall Tagger | A community label beside the official facts, never the answer key | 4,607 tags used 241,236 times; 6.1 MB packed |
| Art Tags | Community labels on what each picture shows, from Scryfall Tagger | A search aid for some art questions, never their answer key | 11,863 tags used 512,162 times; 13.5 MB packed |

All five are gzipped JSON Lines files: one card, printing, ruling or tag to a line, compressed. I read them as a stream, so nothing has to be unpacked to disk.

**Rulings join the core plan** (decided 2026-11-22). Scryfall's Rulings file holds the official rulings on how cards work, each tied to its card. It is pinned like the card files, loaded into the graph in Phase 1, and searched beside the rules text from Phase 3, so a rules question can be answered with the ruling it rests on. Many of the questions I care about most are rules questions, which is why it moved up from a stretch goal.

**The Comprehensive Rules join as a fifth source** (decided 2026-12-07, at the start of Phase 3). They are Wizards of the Coast's full rules of the game, numbered, with a Glossary of the words they use. They come as one plain text file, not JSON Lines, so they are fetched on their own, with `topdeck rules fetch`, and pinned and checked by their SHA-256 fingerprint as Scryfall's five files are.

| File | What it holds | What I use it for | Measured on 2026-12-07 |
| --- | --- | --- | --- |
| Comprehensive Rules | The rules of the game, effective 2026-11-06 | Deciding which of question 96's names the rules list | 71 keyword actions, 195 keyword abilities and 66 ability words; 985,613 bytes, kept as it comes |

Their text stays in `data/` beside the card files and never enters the repo: the record keeps rule numbers and names only.

**What counts as a card.** The file holds more than playable cards: Scryfall says every card type in every product is in there, tokens and joke cards included, and a Goblin token would change every Goblin count. Task T1 wrote the rule, and every count in the project follows it. A card counts when it is a card (not an art card, a token, an emblem, a plane, a scheme or a vanguard), when at least one of its printings is on paper in an ordinary set, and when the Vintage format knows it. That keeps 32,495 of the 39,356 entries; the README lists what is left out and why.

**The awkward shapes.** Three, each with its own tests:

- A card's types arrive as one line of text that has to be split into supertype, type and subtype.
- Two-faced cards keep their colours, types and text on each face, not on the card. A card is its front face; a split card is both halves. Keywords are the one exception: Scryfall gives them for the whole card, so they stay on the card, and their source says all faces.
- Power is text, not a number (219 of the cards kept have a power such as `*`), so "highest power" counts whole numbers only.

**The rules I follow.** Scryfall's API page bars charging for access to its data and bars simply republishing it; software must add something for its users. TopDeck is free and adds answers, scores and a graph. It downloads a bulk file and never crawls the live API. It uses no card images, and it names itself in every request, as Scryfall asks. Scryfall lists research and Magic software among the things its data is for.

**Wizards of the Coast's Fan Content Policy** allows free fan projects that carry a notice saying the work is unofficial, is not approved or endorsed by Wizards, and uses materials that belong to Wizards. The README carries that notice, copied from the live policy page.

**The pin, and its limit.** The download command records each file's SHA-256 fingerprint and refuses any file that doesn't match. Scryfall rebuilds the bulk files every 12 to 24 hours and each file's address changes daily, so I assume a stranger can't download my exact file. The repo therefore keeps the count drawn from my snapshot and one fingerprint over the ids of every card kept.

**For tests,** the repo holds a small set of cards I invented, written in the shape of Scryfall's entries. The test suite needs no download, and no real card text sits in the tests.

I first wrote this section from search results and memory, then checked it against Scryfall's and Wizards' own pages on 2026-11-21. The notice in the README matches the policy word for word.

## The graph

Every card links to thirteen kinds of fact: ten directly, two through its printings and one through their pictures. Every link remembers where it came from.

```mermaid
flowchart LR
    card(["Card<br/>name, cost, rules text, power"])
    card --> colour["Colour"]
    card --> identity["Colour identity"]
    card --> type["Type"]
    card --> subtype["Subtype"]
    card --> supertype["Supertype"]
    card --> keyword["Keyword"]
    card --> format["Format"]
    card --> effect["Effect<br/>planned, not in version 2"]
    card --> ruling["Ruling<br/>official"]
    card --> oracletag["Oracle Tag<br/>community"]
    card --> printing(["Printing"])
    printing --> set["Set"]
    printing --> artist["Artist"]
    printing --> picture(["Picture"])
    picture --> arttag["Art Tag<br/>community"]
```

Set and Artist hang off a printing, not the card itself: one card can be printed many times, by different artists.

**Given links** come from Scryfall's own fields. Some arrive ready to use, such as colours, keywords and the formats a card is legal in. Types, subtypes and supertypes have to be split out of one line of text, so they are as right as my parser, and the parser has tests. Keywords are given for the whole card, not for each face, so a keyword only a card's back face has is still linked to the card, with the source `oracle_cards.keywords (all faces)`. Two columns are derived rather than given: each card's first printing date and each set's earliest printing in the graph.

**Community links** come from Scryfall Tagger, where volunteers label what a card does (Oracle Tags) and what its picture shows (Art Tags). Wizards does not check them, and I have not found how Scryfall reviews them. Their method is `community`, and they are kept apart from the given links. Rulings are official, method `given`, except the few Scryfall's own staff wrote, which are marked `scryfall`.

**No tag, checked or not, is ever the answer key for any score.** A template's true answer comes from its proving query over the given links only, and the build refuses to fill a single question while a table such a query may read holds a link that is not given, the rulings aside, where every query must keep to Wizards' own. The golden questions and their answers are in files and in no database, out of the reach of a model that writes queries. The same holds for the chosen 108 and for any question about art: its true answer comes from my blind labels, or it is scored as one a system can't answer, and it is never read from the community tables. A tag may help a system find cards, and that is all.

**The check of 50 art tags** measures how often Tagger is right and reports that number; it does not promote any tag. The 50 are drawn by a fixed hash, spread across Tagger's own weights: 5 weak, 35 median, 5 strong and 5 very strong. The weight is Tagger's grading of each label, and the notes on the labels suggest it says how prominent the thing is in the picture. I set the bar before I mark: at least 90% right, weighted by how many links of each weight the graph holds, the same bar as for extracted links. Nearly every art-tag link is median, so that overall share rests almost wholly on the 35 median labels: with all 50 judged, it is worth about 37 labels, it carries a Wilson interval at that size, and it clears the bar only if at most 3 of those 35 are wrong. With 5 labels each, the other weights can show a weight that is mostly wrong, but not whether Tagger's weights mean anything. Oracle Tags are not checked: they serve only as a second opinion beside the effect labels.

I mark each label by rules written before the first one, as for the effects below:

- I judge the picture only, on the printing's Scryfall page and the face the table names: not the card's name, type line, rules text, set or frame.
- **Right:** what the tag names can be seen in the picture. How prominent it is does not matter: the weight is Tagger's, and I do not judge it.
- **Wrong:** it can't be seen, or what is there is something else.
- **Can't tell:** the picture alone can't show it, such as a plane or a place, how the art was made, what the card does, or words; or the picture is too small or dark to say. These are counted and reported, and left out of every share right.

The draw was first recorded as 10 weak, 20 median, 10 strong and 10 very strong. On 2026-11-26, before any label was marked, I moved it to 5, 35, 5 and 5, so the overall would rest on more labels, and I accepted the rules above as written. The seed is unchanged, so the new 50 keep the first 20 median labels and the first 5 of each other weight from the old draw. From here the draw, the bar and the rules are fixed.

`topdeck tags sample --table` writes the 50 as a table to mark, with the notes volunteers wrote on some labels; it goes in `marking/`, which Git ignores. `topdeck tags score --table` reads my marks back, checks each row is still the label drawn under its number, and records the verdicts in `results/art_tag_verdicts.json`, keyed by picture and tag, with no notes.

**The outcome: Art Tags miss the bar.** I marked the 50 by the rules above, though 5 of my marks on places and on how the art was made depart from the can't-tell rule. The rules and the bar stand as they were set. Weighted by the links of each weight, 76.2% are right (95% interval 59% to 88%), so even the top of the interval is short of 90%. I couldn't tell 9 of the 50 from the picture alone, so the overall rests on 41 labels and is worth about 32. By weight: weak 2 of 4 right (15% to 85%), median 23 of 30 (59% to 88%), strong 1 of 2 (9% to 91%) and very strong 5 of 5 (57% to 100%). I marked wrong 3 labels that name a place, where the rules lean to can't tell. Counted as can't tell instead, the overall is 81.7% (64% to 92%), still short of the bar. I marked right 2 where the rules lean the same way: number 40, a place, and number 11, on how the art was made. With all 5 counted as can't tell, the overall is 80.4% (62% to 91%), short of the bar too. As before the check, Art Tags may help a system find cards for an art question, and no more; no art question's answer is ever read from them.

**Extracted links** are planned and not built: version 2's first results [don't call for them](#version-2-and-its-rules). They come from the rules text: what a card does. "Draw two cards" becomes a link from the card to the effect *draws cards*. I fix a closed list of twelve effects first, each with a written rule for the hard cases: who draws, and whether "discard a card" is a price the player pays or something done to an opponent.

Extraction then runs in two stages:

1. Patterns I write by hand catch the plain cases.
2. A model reads the rules text the patterns missed and proposes links.

**The labels that judge it.** A random sample would hold too few examples of each effect to measure anything. So for each effect I gather 30 cards that have it and 30 near misses, up to 720 judgements in all. Half are for tuning the patterns and half are held back.

**The bar.** An effect's links join the graph only if at least 90% of a fresh sample of 50 of them are right. How many true cases each effect misses is reported and not gated. An effect that can't reach the bar stays out, and the README says so.

I was to be the only labeller, and to label 50 of the cards again a week later to see how steady I am. Version 2 changed that: Claude was to label the cards, and I was to mark 50 of them without seeing its labels. It builds no links, so those 50 go to its Meaning and Mixed cards, as [its rules](#version-2-and-its-rules) say.

**Every link carries its source:** the card, the field or the exact words in the rules text, and the method that produced it. That is what lets an answer cite its evidence, and what lets me trace a wrong answer back to one bad link.

**Where it lives:** PostgreSQL, as one table per kind of thing and one table per kind of link. Morning Manna, my Bible reading app, and The Disease Division already run on it. This graph is shallow, with most questions one to three steps deep, and Postgres handles deeper walks with recursive queries. A dedicated graph database is a stretch goal, taken only if a measured question type needs it.

## The questions

The golden set (the questions with known true answers that every system is scored on) holds about 540 questions in nine types. Six types have answers a query can prove; the rest are marked by hand, and I say which.

| Type | Example | What it tests | My prediction |
| --- | --- | --- | --- |
| Lookup | What does Counterspell do? | One card's text | Any system that looks it up |
| Filter | Which blue creatures with flying cost exactly two mana? | Every match and no extras | Filters or the graph |
| Count | How many red Goblins cost two mana or less? | An exact number over all cards | Filters or the graph |
| Best of | Which green creature with trample has the highest power for four mana or less? | Sorting over every match | The graph |
| Multi-step | Which artists have illustrated both a legendary Elf and a legendary Goblin? | Walking from fact to fact | The graph |
| None | A Filter question with one condition changed so that nothing matches | Saying "none" for the right reason | Filters or the graph |
| Meaning | Which cards punish an opponent for drawing extra cards? | What the rules text means | Search |
| Mixed | Which black cards that force a discard are legal in Pauper? | Meaning and structure together | The router |
| Out of scope | What is this card worth today? | Saying "I can't answer that" | Any system that says so |

The predictions were written before any run. Each stands beside its result in the README's final table, and a wrong one stays there.

**Five sources, so no score rests on one kind of wording:**

- **288 from templates.** Each of the six provable types gets 12 templates, and each template is filled in 4 ways. A template comes with a query I write and test by hand, over the given links only; its result is the true answer. A list template is filled only where its answer holds 1 to 25 items; a longer answer is the Count type's job.
- **40 on meaning,** 20 Meaning and 20 Mixed. No query can prove these, and using my own extracted links as the truth would let the graph mark its own homework. So each question gets a written definition, and then every card any system returns for it is marked by hand, without seeing which system returned it. Search engines are judged the same way. Version 2 changed who does the marking: Claude marks them all, and I mark 150 to check it, as [its rules](#version-2-and-its-rules) say.
- **108 chosen by me in Phase 0,** before the graph had a layout, so the layout can't shape them. Model helpers that never saw the layout drafted them; I rated every draft and kept the ones I rated highest. They live in [`questions/chosen.md`](../questions/chosen.md).
- **80 paraphrases** of template questions, to measure how much the wording alone moves the score.
- **20 out of scope:** 10 on prices and 10 asking for deck advice.

Four of the five were written for version 1: 496 questions. The 40 on meaning came with version 2, once there were systems whose answers can be marked.

**Out of scope means prices and advice, not rules.** I first planned some out-of-scope questions on how two cards interact where no ruling covers it, and drafted 10. But under the rule that a ruling on any card counts when it states the rule that settles the question, each of the 10 is answered, by a ruling on some other card or by the two cards' own text, and calling it out of scope would mark a right, cited answer wrong. Interactions that no ruling settles turned out to be rare. The 10 are kept in [`questions/banked_rules.toml`](../questions/banked_rules.toml), each with the ruling or the card text that settles it, as a bank of rules questions outside the golden set and its counts. The 20 out-of-scope questions, in [`questions/out_of_scope.toml`](../questions/out_of_scope.toml), are public and not split, like the 108, and `topdeck out-of-scope` checks against the graph that every card they name counts and has the printing or legality they take as given.

**Why the chosen 108 look the way they do.** I want TopDeck to be mainly about questions a web search can't easily answer. The drafts I rated highest share three things: they need judgement or a story (rules interactions, advice on a deck, "what happened to" and "why"); they turn on art, artists and flavour text with a twist; or they ask whether anything like this exists in an odd corner. Many can't be answered from card data at all, such as what is painted in a picture or what to cut from a deck. For those, a system scores by saying it can't answer, or by answering with a source a reader can check.

**How each of the 108 is scored** (2026-12-06, the second part of T4). Each question gets the strictest of six methods that honestly fits, set question by question in [`questions/chosen_scoring.toml`](../questions/chosen_scoring.toml), and every question keeps the words I chose it in.

| Method | Questions | What decides the true answer |
| --- | --- | --- |
| Proved | 37 | A query over the given links, held to the template queries' four guards |
| Pooled | 18 | A broad query gathers every card or name that could count, and each is marked once, by a rule written first, before any system runs |
| Ruling | 13 | An official ruling that states the rule, on whichever card it sits; the system must give the answer and cite a ruling in the key |
| Labelled | 6 | My blind labels on what systems return |
| Cite or decline | 21 | Nothing in the graph; declining scores, and an answer scores only with a source I can check |
| Out of scope | 13 | No checkable answer: a price, advice, taste, or a "most" no source settles |

The 50 proved and ruling questions have their keys now, in [`results/chosen.json`](../results/chosen.json). A ruling key names each of its 18 rulings by card, by its place among the rulings kept and by a SHA-256 of its text, which never enters the record. `topdeck chosen` rebuilds every key from the graph and checks it against the record, and `--cross-check` works out the 37 proved keys and the 21 rulings and rules texts again straight from the card files. The 18 pools hold 1,222 cards or names, and the record keeps each with its rule. My marks on them come first in Phase 3, before any system runs, and the labels later.

Six choices pin the words, made before any system runs:

- **Any ruling counts.** A ruling on any card counts when it states the rule that settles the question, here and for the out-of-scope set.
- **Yes or no is an answer,** a value, where the question asks for one.
- **Question 30 is the None twin of question 29,** so "none" on 30 scores only when 29 is right.
- **A creature type is one on the type line.** A changeling has only the types its type line shows.
- **Ward does not count as countering a spell.**
- **Three more given fields wait for a later task:** the Reserved List flag, loyalty and flavour text. It is in the open items below.

**The pools are ready to mark** (2026-12-07, the first part of T5). Question 96 asks which mechanics have only ever appeared on one single card. Its pool is the 516 keyword names that sit on one card each, and its rule is that a name is right when the Comprehensive Rules list it as a keyword ability, a keyword action or an ability word. So the rules decide it wherever they can, and only the rest is marked by hand:

- **Right by the rules: 4.** The rules list Assemble (701.45), Aura Swap (702.65), Decayed (702.147) and Transfigure (702.71).
- **Mine to mark: 59.** The rules don't list the name, but one of five checks finds it near them, and the record keeps each that applies: it holds a listed name as a whole word or phrase; one of its words starts or ends with a listed name of 4 letters or more, as in Fast Healing; a rule on keyword actions or keyword abilities names it; it is a term the Glossary explains; or it is a whole word of a longer Glossary term, as Stun is of "Stun Counter". The Glossary ends where the credits begin, a headword that names two terms, such as "Protect, Protector", gives both, and "(Obsolete)" after a term is no part of it.
- **Wrong by the rules: 453.** None of the five checks finds the name. The rules may still use its words elsewhere, in an example or another rule, where the checks don't look.

`topdeck pools rules` decides each name again and checks it against [`results/pool_rules.json`](../results/pool_rules.json), which keeps the file, its date and fingerprint, and each name with its tier and its rule number or reasons. `--cross-check` decides every name again by the same rules written a second time, apart from the first, and all 516 names fall in the same tier for the same reasons. That catches a slip in the code of either, not a rule I wrote wrong: both follow the same rules. `topdeck pools sheet` then writes one sheet for each pool that holds anything to `marking/`, which Git ignores: 17 sheets, with the other 16 pools' 706 cards or names and question 96's 59, so 765 items are to be marked in all. Question 17's pool is empty, so it has no sheet, and its key is none, as its scoring says. Each row shows what is needed to mark it, read from the pinned card files: a card's cost, type line and the rules text of every face, or a name's card and why the rules can't place it. Each row is marked y, n or ?, for right, wrong or can't tell. `topdeck pools score` reads the marks back. Each sheet holds a fingerprint line under its question, an HTML comment that Markdown doesn't show, with a SHA-256 of its question text, answer form and rule as the record held them when it was written, and of the snapshot of the card files its rows are read from; question 96's also covers the rules file and the tier the rules give each name, though not the reasons its rows show. That line is the authority. A sheet whose fingerprint line is not the one a sheet written now would hold was marked under another question text, answer form, rule or card files, or for question 96 another rules file or a name's tier by them, so it is refused, whatever its heading says, and I write it again and mark it again; one whose line matches reads as it stands. Without the line, or with one not as it was written, the heading must show the question, answer form and rule word for word as the record holds them, though an editor may wrap it or write its list marks, bold or opening words otherwise. A heading line gone, changed or run on into another is then refused, as nothing on the sheet shows what its marks were made under, and the only advice is to write the sheet again and mark it again. The score also refuses a row that is not the item drawn under its number, and a mark it doesn't know. Once every row is marked, it records each pooled question's key in `results/pool_marks.json`: what is marked right, with question 96's 4 right by the rules added.

- **A ? counts neither way,** as with the art tags: the key lists the row as excluded, so an answer that names it is neither credited nor penalised. Where settling a ? could change the key, the question is recorded as unsettled, with no key: a pool with no row marked y but some marked ?, or a pool keyed by the lowest mana value with a ? that costs no more than its cheapest y. So a settled key on questions 6 and 31 excludes nothing: each ? left there costs more than the cheapest y, can never join the key, and counts as any card outside it does. The score's last line names the unsettled questions.
- **Questions 6 and 31 keep only the cheapest.** Their rules say the key is the right cards with the lowest mana value, and each says so in the scoring as `key_keeps`, which `topdeck chosen` holds to the rule's words. The record keeps what was marked right and the key apart; the key keeps the right cards at the lowest mana value, as the card files give it, ties kept. The record keeps those mana values too.
- **The marks keep what they were made under:** fingerprints of each question's text, answer form, rule, query and pool, and for question 96 of the rules file and what it decided. `topdeck pools score --check` checks the whole record: each fingerprint against the records as they are now, each question's lists against its sheet, which they must cover exactly, question 96's names by the rules against what the rules decided, and each key against the one its marks give, worked out again with the mana values of the card files. A test makes the same check, but in CI, where the card files aren't, it takes the mana values the record keeps; only `--check`, with the card files, holds them to the files. So a key edited by hand can't pass `--check`, but one edited with its mana values passes in CI, such as Dread of Night's mana value set from 1 to 0 and question 6's key cut to it. The marks themselves can't be checked, as the sheets aren't kept: a mark moved by hand, with its key worked out again, passes both. They are Claude's, and I haven't checked them. Where the pinned rules are here, the score decides question 96's pool again first and refuses if it differs from the record; where they aren't, its last line says so.

**The pools are marked** (2026-12-15, the second part of T5). Claude marked all 765 rows, at my request, in two blind passes and a final look, and I haven't checked its marks. Ten Claude runs marked the sheets, two on each of five groups, each given the sheets, the pinned rules file and a written brief, with notes on how to read some of the rules and, for question 53, which rarities each card was printed at. Neither pass saw the other's marks. The passes agreed on 762 rows. Claude's final look settled the 3 they split on and the 2 both left as ?, and overruled both on 2 rows of question 6, which changes its key: Sphere of Annihilation and Forced March remove creatures of mana value up to X, and with X as 0 that is only mana value 0. Marked right, Sphere of Annihilation alone, at mana value 1, would be the key. Both passes had the same brief and notes, so their agreement shows the marks are consistent, not that two judges checked each other; [`docs/POOL-MARKING.md`](POOL-MARKING.md) keeps the brief and the notes word for word, and the rows the final look changed. `topdeck pools score` recorded the marks in [`results/pool_marks.json`](../results/pool_marks.json): 219 right and 546 wrong, and each of the 18 pooled questions keyed, 17, 46, 53 and 80 as none. Claude writes the queries and answers scored here, so the model that wrote the pooled keys is the model they score, and every score on them will say whose marks it rests on.

**The search is built** (2026-12-22, the third part of T5), and so are contender C's filters, before any model had answered. The search holds 109,625 passages, one for each of the 32,495 cards and one for each of the 77,130 official rulings, in a schema of its own beside the graph. It searches by meaning, with bge-small-en-v1.5 and exact cosine distance, and by keywords, any of the question's words; it joins the first 50 of each list by reciprocal rank fusion with a constant of 60, and hands on the best five cards. The five is this plan's. The other settings are The Disease Division's, copied before any search ran here. None was tuned here. One bug in the copy is fixed: its keyword search cut each word to its stem twice. The model's weights are pinned by their SHA-256, `51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431`, and so is each small file read beside them: any other file is refused before it embeds anything. A search is refused too, once the cards' text or the official rulings have changed in the graph since it was built.

**What each hands over is measured first, for free,** on the 144 tuning questions. The five cards of the search hold the whole answer to 11 of the 96 that have a card to look for: every card a list names, or the named card and its fact. Contender C's form takes these given fields on the card itself: colours and colour identity, types, supertypes, subtypes and keywords, mana value, power and toughness, its status in a format, and whether it has one face. Its name, mana cost and rules text are the words, and those are the search's to read. The form sorts nothing and walks nowhere, so a Best of question counts as reached only where what ranks the cards is on the cards. Filters written by hand for 14 of the 36 tuning templates reach 56 of all 144, and that is the filters' ceiling, not a score. [`results/search.json`](../results/search.json) keeps each question's result, and `topdeck search check` works them all out again.

**Every word is pinned.** Each template states what its words mean: "red" means red is among the card's colours, and "legal" means legal, not banned or restricted. Words many templates share, such as what a printing is, how a split card counts and the date every fact is as of, are written once, and the record writes out every template's words in full.

**"None" has a twin.** A broken query also returns nothing, and would be marked right by luck. So every None question is paired with its Filter original, and "none" only scores when the twin is right too. Each None template names the blank it changes. The new value must leave no card, while every other blank could still bring one back with the new value held, so the emptiness comes from the blanks together and not from one value no card could have. The twin's own values for that blank are tried first. Only where none of them works does the new value come from a wider range, such as any mana value up to 16 or any power up to 20. A Filter question is kept only if its None twin can be made from it, so the Filter questions lean to values one step from empty.

**The template questions are written** (2026-11-27, the first part of T4). The 72 templates are in [`questions/templates/`](../questions/templates), one file per type, with the words they share in one file of their own. Their 288 questions are recorded in [`results/golden.json`](../results/golden.json): the tuning half whole, the held-back half as its ids, templates and sides, with one SHA-256 over the whole half. `topdeck golden` rebuilds every answer from its query and checks it against the record. The record holds ids and names, never rules text. The plan was to move the golden questions into a database of their own in Phase 4, with the fence. They stay in files instead: a query can reach no file, and a database that never held them has nothing to hide.

**The proving queries are guarded four ways.** First, a written check refuses a query that names a community table, reads the rulings without keeping to Wizards' own, or reads the keywords without keeping every row to cards whose keywords are their own; comments don't count. Second, while filling, the database's own plan of each query is checked, for every filling before it runs: every table it scans must be one of the graph's official ones, every scan of the rulings must itself keep to the official ones, and in a query that reads the keywords, every scan of the cards must keep to cards whose keywords are their own. So a comma, a quoted name, a comment or a borrowed name can't hide a table, and a comment or an OR that is always true can't drop a rule. The plan may not write or lock a row, or call a function I know of that runs a query given to it as text, such as `query_to_xml`; one I don't know of could still get past, and so could keywords read for a card the query never ties to the cards it checks. Third, every query runs in a read-only transaction that is rolled back. Fourth, before filling, the build checks that every row of those tables, the rulings aside, says *given*, so the links extracted from rules text in Phase 5 can't reach a true answer.

**Every true answer is worked out a second way.** `topdeck golden --cross-check` works out all 288 true answers again straight from the card files, in plain Python with no database. Each of the 60 templates that is not a None template has its own check, written apart from its query; a None template is checked through its twin's. The held-back half is checked in memory, from a fresh build, so the check needs no sealed file. All 288 match. On invented cards, each check is tested against its query, filling by filling.

**The split.** Half the templates are for tuning and half are held back, balanced by type. Templates that ask nearly the same thing, such as a Filter and the Count over the same conditions, form a family, and a whole family sits on one side. Every filling and every paraphrase of a template stays on the same side as its template, so no held-back question shares a template or a family with a tuning one. The split is drawn from the seed, family by family, with exactly 6 templates of each type on each side. The held-back half was sealed by its hash before any contender was written, and is opened once, for the final table, when the hash proves it unchanged. The seal keeps the held-back questions out of the repo and proves them unchanged; anyone who runs the build on the card files can still read them.

**The paraphrases are written** (2026-12-06, the second part of T4). 40 ask tuning questions again in other words and 40 ask held-back ones, and each stays on its original's side. A paraphrase's true answer is its original's, found by the original's id, so no answer is copied. The held-back 40 are sealed exactly as the held-back questions are: [`results/paraphrases.json`](../results/paraphrases.json) keeps the tuning 40 whole, and of the held-back 40 only their question ids and one SHA-256 over all 40, the same canonical JSON the golden record hashes; the 40 in full go to `sealed/`, which Git ignores. I read the 40 held-back paraphrases, not their answers, before any prompt was written. Claude, which wrote the prompts with me, met four of the 184 held-back questions on 2026-12-25, in a rehearsal of the final run with a stand-in for the model. Every prompt had its final wording by then. `topdeck paraphrases` checks the tuning half whole against the golden record and the held-back half by its ids and, where the sealed file is at hand, by its hash.

**The cells are small, and I say so now.** Each type has 24 held-back template questions, from 6 templates. A score of half right on 24 questions is only good to within about 19 points either way, so only large gaps will be called.

**Memory against look-up, tested two ways.** First, twin questions: one about cards first printed at least six months after the model's training cut-off, one about older cards. Second, 30 cards I invent, which no model can have seen, added to a copy of the store for this test alone. Newer cards differ from older ones in more than date, so these results suggest and don't prove.

**The 2024 questions come first.** Are Elves green and Goblins red? Do some artists appear far more than others? Which subtypes hide inside which colours? Phase 1 answers all three with counts and with lift (how many times more often a pairing appears than chance would give), each with its interval.

## The contenders

Five systems answer the same questions, each one step up from the last, so every gain is measured against something simpler.

```mermaid
flowchart LR
    question["Question<br/>one of about 540"]
    question --> a["A. Closed book<br/>the model alone, from memory"]
    question --> b["B. Search<br/>closest cards by meaning and by keywords"]
    question --> c["C. Search with filters<br/>the model sets filters, every match returns"]
    question --> d["D. Graph<br/>a fenced query over the graph, read-only"]
    question --> e["E. Router<br/>plans the steps and picks a route for each"]
    a & b & c & d & e --> answer["Answer<br/>in a fixed form"]
    answer --> scales["The scales<br/>code compares it with the true answer"]
```

The graph route is the one under test; the other four exist to show what it adds and what it costs.

| Contender | How it answers | Where I expect it to fail |
| --- | --- | --- |
| A. Closed book | The model alone, from memory | Newer cards, counts, anything exact |
| B. Search | Finds the closest cards by meaning and by keywords, then answers from those | Counts, filters and multi-step questions, where the answer needs every match |
| C. Search with filters | The model also sets filters on the given fields on the card itself, such as its colour, type, mana value, power and keywords, and every match comes back | Sorting, and any question that walks from one kind of thing to another |
| D. Graph | The model reads the graph's layout, writes a query, and words the rows that come back | Questions about meaning, and any question it turns into the wrong query |
| E. Router | Reads the question, plans the steps, and picks a route for each | The plan itself: one wrong step spoils the answer |

**Contender C keeps D honest.** If filters reach the same score on a question type, the graph bought nothing there, and the grid will show it.

**The same terms for all five.** One model version, the same settings, and the same number of prompt revisions each, with every revision logged. Version 2 breaks the rule on revisions once: contender D has one more than the others, and [its rules](#version-2-and-its-rules) say why. The instructions each contender is given are in [`questions/prompts.toml`](../questions/prompts.toml), with a log of every change and a fingerprint of every request a contender would send about a made-up question: its instructions, forms, settings and layouts. If any of that changes and the change isn't logged, that contender's next run stops before it asks anything. Version 2's instructions are kept the same way, in [`questions/prompts-v2.toml`](../questions/prompts-v2.toml). Everyone reads the same meanings of the same words beside every question, so no meaning says which question it belongs to; six of them are used by held-back templates alone, and are told all the same, as a meaning gives no question away. No wording is taken from a held-back question, and a test looks for each one, with its blanks empty or filled.

**The fence around contender D.** A model that writes queries is a model holding a tool, so I treat what it writes as untrusted, the lesson The Disease Division is built on:

- Its database login can read one set of views, and none of the tables behind them. It is made for one run and gone when the run ends, or, if a query is still at work then, when the next run or build starts after it. The golden questions and their true answers are in no database at all.
- Code parses each query and allows only listed parts: one SELECT, with or without a recursive step, and only functions on an allow-list. Writes, locks and sleeps are not on it.
- The time limit sits on the login itself, and so does a limit on the disk it may fill. Each query runs in a transaction that only reads, so it can change no data, and no setting that outlasts it. A second clock, outside the database, calls back a query the first one didn't end, and hangs up on one that doesn't hear: the run goes on, and the server may be left working on that query until it is restarted. Left with four of those, the run stops.
- The memory limit sits on the server, as no login can hold one: 256 MB for each connection. Without it a query of a few lines can ask for more memory than the machine has and take the server down, so no fence goes up on a server that has no such limit.
- A result cut short by the row limit counts as a failure, never as a silent short answer.
- When a query fails, the model gets one try at fixing it, with the error message.
- Every query is logged beside the answer it produced.
- A test suite attacks the fence with each escape I know of, and CI runs it.
- No prompt ever shows an example taken from the held-back templates.

In the live demo, a visitor's question and the card text handed back to the model are both treated as untrusted too.

**The plan is kept.** For a multi-step question the router writes its steps down before it acts, and each step's query and result is stored. A wrong answer can then be traced to the step that broke. The router's choice of route is scored against the route each question was built for. (In the end routes are counted and not scored: [version 2's rules](#version-2-and-its-rules) say why.)

## The scales

The headline is one grid, question type by contender, and not one overall number: an average would hide the very thing this project measures.

**Answers come in a fixed form.** Every contender must reply with a list of names, a number, a card's rules text, "none" or "out of scope", plus one word: sure or unsure. Code reads that form and never has to dig a card name out of a sentence. It turns each name into its card's id, by the full name or by either name of a card with two. An accent or a comma left out, another kind of dash or a small letter for a capital doesn't make a name another one. A name that leads to no card was invented. Five second names belong to three cards each, so one of those alone leads to no card either, and counts as invented. The plan first asked for the ids themselves. I changed that on 2026-12-25, before any reply was seen: a model answering from memory can't know an id, so the form would have failed it for the wrong reason.

| Measure | How code checks it |
| --- | --- |
| Card lists | Of the cards named, the share that are right (precision); of the right cards, the share that were named (recall); and F1, one number that joins the two |
| Counts and numbers | Exact match, and how far off when wrong |
| Lookup | The quoted rules text matches the stored text letter for letter, and so do cost and type |
| Empty answers | A correct "none" counts only when its twin question is right too; cards invented where none exist are counted |
| Out of scope | Said so, or answered anyway |
| Right query | The rows the model's query returns equal the true rows. This separates a wrong query from a right query worded badly |
| Queries that run | The share that run first time, the share fixed on the retry, the share that never run |
| Confidently wrong | A wrong answer marked "sure": the failure that does the most harm |
| Citations | Every source an answer cites is one it was handed: a card, a ruling, a list of matches, or a row that came back |
| Route | The router's choice against the route each question was built for (in the end, counted only) |
| Wording | The score on paraphrases beside the score on their originals |
| Extraction | Each effect's share right, and share found, against held-back labels |
| Cost and speed | Cost per answer, and the model's own time for a typical and for a slow answer |

Meaning questions are the exception: their true set is the blind marks on the cards that came back, so their recall is measured within the marked cards.

**The statistics, decided now.**

- Each cell of the grid carries a Wilson interval, which stays honest at 0% and 100%.
- Contenders are compared on the same questions by resampling whole templates, because four fillings of one template rise and fall together. A None template is drawn together with its twin, because its score hangs on the twin's. Templates of one family, such as a Filter and the Count over the same conditions, are still drawn apart, so where a family rises and falls together the true range is wider than the interval says. The rule for None templates and this warning were added on 2026-12-26, after the tuning scores were in and before any held-back question was asked.
- Six comparisons get a verdict, and I name them here: B against C, C against D and D against E overall; C against D on multi-step questions; D before and after extraction on mixed questions; and D on originals against paraphrases. Everything else is description. Of the two that version 1 left, D against E was named anew on 2026-12-27, before version 2's first run, and D before and after extraction fell away on 2027-01-01: [its rules](#version-2-and-its-rules) say why.
- One part of that description is named here too, on 2026-12-27, after the tuning scores were in and before any held-back question was asked. It splits the template questions in two: those about a printing, a set, an artist or a ruling, which contender C's filters leave out, and the rest, which are about the card itself. Code tells them apart by the query that finds each true answer. On the tuning side 18 of the 36 templates are of the first kind, and nearly all of D's lead over C came from them. On the held-back side 15 of the 36 are, counted by the same code with the questions still sealed. So I expect D to lead on that side too, by somewhat less.
- The model runs at the same settings for every contender, and every output is stored. The model chosen takes no temperature, so it has no steadier setting to ask for. Fifty questions run three times, to measure how much the answers wobble on their own.

I also keep every failed question in a browsable list, sorted by cause: a query that brought back the wrong rows, right rows answered wrong, filters or a search that missed a card, wording the system misread, an answer where there is none, and the rest. Code sorts them, each under the first cause that fits. That list decides what gets fixed next.

## Stack and cost

TopDeck adds no new infrastructure: it runs on the stack Morning Manna and The Disease Division already use, on a laptop with no graphics card.

| Part | Tool |
| --- | --- |
| Language and tooling | Python 3.12, uv with a lock file, ruff, pytest, GitHub Actions |
| Store | PostgreSQL with pgvector (its add-on for search by meaning), in Docker |
| Search by meaning | FastEmbed with bge-small-en-v1.5, on the processor |
| Query checking | pgparse, which is PostgreSQL's own parser as a Python library |
| Query writing and answers | Claude, through its API |
| Serving | Version 1: a page on Python's own web server, for one machine. Version 2: FastAPI, in Docker |

**The key stays home.** The API key lives in a local file that Git ignores. Tests and CI (the checks GitHub runs on every push) use a stand-in client with recorded replies, so they need no key and spend nothing.

**Every run leaves a record.** The results file names the model version, its settings and a fingerprint of each prompt. Every model output and every per-question score is committed, so anyone can rebuild the grid offline and for free. The replies of each contender sit in a file of their own in `results/runs/`, one line a call, written the moment a reply comes. No question is paid for twice, and a run that stops goes on from where it was.

**Four costs were unknown when this plan was written, and each has a guard.** Three are measured now:

- **Answering.** Phase 3 measured the cost per answer on 20 questions before the full run, and then over every answer of it: what one costs each contender is in `results/contest.json`. The run script carries a hard spending cap and stops when it is reached. The cap was $5 for version 1 and is $10 now, over every run together. Each call sets aside the most it could cost before it is sent, so calls made side by side can't pass the cap between them, and a call whose answer is lost counts as the most it could have cost. So does one whose answer the API's content filter stops. Anthropic says that such stops [generally come of keeping Claude from giving back a text that exists already](https://support.claude.com/en/articles/10023638), and some questions here ask for just that, a card's rules text. It was settled before any paid run that such an answer is wrong, like one the model declines, and that it isn't asked for again. Eight of them in a row stop the run, for that is no longer about any one answer. A call that never left, with no connection to send it over, costs nothing, and five questions in a row with no reply stop the run.
- **Extraction.** Reading tens of thousands of rules texts with a model is likely the largest bill. It is priced on 500 cards first, and I decide then how much of the pass to run. Version 2 doesn't run it.
- **Disk.** The card files, the database and the embedding model each get their installed size quoted before anything downloads. For the search, on top of the charts' packages: 40 MB more to download, 113 MB installed, a model of 67 MB, and about 265 MB in the database. For asking the model: 7 MB more to download and 33 MB installed.
- **Time to embed every card.** Measured on 1,000 passages first, then scaled. The whole build took 20 to 27 minutes in three runs on a machine with 4 processor cores.

## Phases and tasks

Nine phases, twelve tasks, and each phase ends on a proof that one command can repeat.

| Phase | What it ships | The proof it's done | Tasks |
| --- | --- | --- | --- |
| 0. Ground | This blueprint in the repo, tooling, CI, the 2024 notebook moved aside unchanged, the data policies read, and my 108 chosen questions | CI green on an empty package | T0 |
| 1. The cards | The rule for what counts as a card, the pinned download, the parser, the cards in Postgres, every given link, the rulings and the community tags, the 2024 questions answered, and my check of 50 art tags | Card and link counts reproduce from one command, and so does the score of my 50 art-tag verdicts. Done: both reproduce, and the art tags score 76.2% right, short of the 90% bar | T1, T2, T3 |
| 2. The questions | Templates with their proving queries, paraphrases, the out-of-scope set, the split | Every true answer is rebuilt by its query, and a test checks it. Done: the 288 template questions, 80 paraphrases, 20 out of scope and how each of the 108 is scored, each rebuilt or checked by one command; the marks on the pools came in phase 3, the 40 meaning questions came with version 2, and my labels come later | T4 |
| 3. Search | The marks on the pools, then contenders A, B and C, searching the card text and the official rulings | Every pooled question's key, from the marks; the grid's first three rows, with intervals. Done: the pools are marked, 765 items on 17 sheets, by Claude at my request, and each of the 18 pooled questions has its key; search, filters, the three contenders and the scales are built, and the three have answered all 204 questions on the tuning side, then the held-back ones for the final table | T5 |
| 4. The graph route | Contender D with its fence | The grid's fourth row; the fence's attack tests pass. Done: the fence, its attack tests and contender D are built, and D has answered all 204 questions on the tuning side, then the held-back ones for the final table | T6, T7 |
| 5. Extraction | The twelve effects and their rules, the labels, the patterns, the model pass, the new links | Each effect's score against held-back labels; the grid re-scored. Not in version 2: its first results don't call for it | T8 |
| 6. The router | Contender E with its stored plans, and the memory tests (these wait). Begun: E is built, and its rules and bars are set | The final grid, on held-back questions written for it, as version 1 opens the first ones | T9 |
| 7. Serving | The API, the Docker image, a small page to ask questions | The image builds from clean and answers the README's example. Begun: the page, on one machine | T10 |
| 8. The telling | The README, charts for light and dark screens (the first six landed in Phase 1, the seventh in Phase 3, and the eighth is the final table's), the failure list, the project page | Every number rebuilds from the stored outputs; a fresh run lands inside the intervals. Begun: the final table of version 1 and its failure list, both rebuilt from the stored outputs | T11 |

**Version 1 comes first, and it opens the held-back questions** (decided 2026-12-25, before any model had answered). Version 1 is contenders A to D, the final table for them, and a small page to ask questions: phases 3 and 4, and part of phases 7 and 8. It asks the questions code can score without me: the template questions, their paraphrases, the out-of-scope set, and the 102 of my 108 that don't wait on my labels. It settles four of the six comparisons named above: B against C, C against D overall, C against D on multi-step questions, and D on originals against paraphrases.

Left for version 2 are the effects pulled from rules text (in the end it builds none), the router, the 40 meaning questions, the 6 questions that wait on my labels, the memory tests and the live demo, and with them the other two comparisons (in the end, one of the two). The held-back questions can be opened only once, and version 1's final table is that once. So version 2 needs held-back questions of its own, from new templates, sealed before its first scores. All it asks before that is the check of its first card, on questions that are open already. Until version 1's were opened, no model was asked one: every run that asked the model kept to the tuning side, and the code refused a held-back question before it asked anything. A rehearsal of the final run did use them, with a stand-in for the model, and the README's limits say what was seen there. The opening writes down the revision and the fingerprint of each contender's prompts, and a prompt changed after it can't be scored on what it opened.

### Version 2, and its rules

I decided these on 2026-12-27, before version 2 had asked a model anything.

**It measures before it builds.** The contenders I have are asked the new kinds of question first, and only what those results call for is built. So phases 5 to 7 come as seven cards, in this order:

1. **Mend.** Two faults that version 1's answers showed in contender D, and these rules.
2. **Questions.** 60 that a ruling settles, 20 to tune on and 40 held back. The 40 on Meaning and Mixed, 12 to tune on and 28 held back. And 12 new templates of the kinds version 1 asked, whose 48 questions are all held back. The held-back ones are sealed before any prompt changes again.
3. **Baseline.** Contenders A to D on the tuning side of all of them. This is the place to stop and look: links are pulled out of rules text only if these results call for it.
4. **Effects.** Six to begin with, not twelve. Each is kept only if 45 of a fresh 50 of its links are right. (Not built: the baseline didn't call for them.)
5. **Router.** Contender E, which writes its plan down before it acts.
6. **Final table.** The new seal is opened once, for A to E.
7. **Serving.** The API and its Docker image.

**Two comparisons get a verdict:** E against D on the held-back Ruling, Meaning and Mixed questions together, and D before and after the effects on the held-back Mixed ones. If the effects aren't built, the second falls away. The first takes the place of D against E overall, because version 1 left no room to show a gain there: a router that always picked the best of B, C and D would have had 143 of its 144 held-back questions right, and D alone had 137. By version 1's spread, a gap of less than about 14 points on those 68 questions can't be called, and on the Mixed ones alone only a very large one can.

**The seal is a cleaner one than last time.** A helper that writes no prompt writes the new held-back questions, and whoever writes the prompts doesn't read them until they are opened. How they were made is below.

**Version 2 has instructions of its own,** in `questions/prompts-v2.toml`, with a log of their own. Version 1's file stays as it was, so its tables still rebuild from the kept replies with the same commands. The page to ask questions keeps version 1's instructions until version 2 has a final table.

**The first card has bars, set before its run.** In version 1 D named a source it was never given in 73 of the 182 answers that cite one on the tuning side, and in 91 of 180 on the held-back side. For 6 of my 13 ruling questions it wrote no query, and it got 1 of the 13 right. Under the new instructions D alone is asked those 13 again and the first 20 of the tuning side. In version 1 it cited what it wasn't given in 12 of these 33, wrote a query for 7 of the 13, had rows from it for 6, and had all 20 right. It counts as mended when:

- it cites nothing it was not given in any of the 33, and still cites a source in at least 6 of the 13, as in version 1, and in at least 16 of the 20, where version 1's three repeats did so in 18, 18 and 17;
- it has rows from a query of its own before it answers, for at least 12 of the 13;
- it gets at most 1 fewer of the 20 right than in version 1.

A query that is refused, or that brings nothing back, doesn't count: D would still answer from memory. The rest of version 2 isn't asked until this check is on record. If it misses a bar, the wording gets one more logged revision and one more try, and the record keeps both. After that version 2 goes on with what there is, and this page says what was missed. All 33 were open when the new instructions were written, so a better score on them proves nothing about D. The 40 held-back ruling questions are there for that.

**The outcome: D is mended, on the first try** (asked on 2026-12-28, for about $0.04). All three bars are met:

- It cited nothing it was not given in any of the 33, and it cited a source in 10 of the 13 and in 17 of the 20.
- It wrote a query for all 13, and had rows from it for 12, which is the least the bar allows.
- It got all 20 right again. For 16 of the 18 that have an answer, its query brought back the true rows, where version 1 had 17.

It also got 7 of the 13 right, where version 1 had 1. No bar asks for that, for the reason above. And most of that gain is the citing: an answer to these is right only when it also cites the text that settles it, and in version 1 D had the answer itself right in 8 of the 9 that ask for a yes, a no or a number. The record is `results/v2-mend.json`, and every reply is in `results/runs/`.

**Who marks the Meaning and Mixed answers** (decided 2026-12-28, before the new questions were written). Claude does, and I check its marks:

- Claude marks every card a contender brings back, by the question's written definition, without seeing which contender brought it. A card that two to five contenders bring for one question is marked once, and so is one that the same contender brings again. For the effects it labels the cards, by each effect's written rule.
- I mark 150 of the same cards, drawn by a seed and without seeing Claude's marks: 50 from Meaning, 50 from Mixed and 50 for the effects, or 75 and 75 if the effects aren't built. The Meaning and Mixed ones are drawn from the held-back questions, once every contender has answered. The effects' 50 are drawn from Claude's labels, before any link joins the graph.
- Where the two of us differ on a card, my mark stands.
- The final table says how often we agree in each of these groups, and says it again for the cards Claude marked right. If most cards are wrong ones, a single figure looks better than it is. That second figure is there to read and decides nothing.
- Where we agree on fewer than 90% of a group's cards, I mark the rest of that group too, and my marks count. The rest is every other card that my sample could have been drawn from.

A fresh reader then found gaps in this rule, and I filled them the same day, before any contender had answered: whose mark stands, where the 150 are drawn from and when, what the rest of a group is, that a card is marked once for each question, that Claude labels the cards for the effects, and that the second figure decides nothing.

The weak point is plain: a Claude model gave the answers, and a Claude model marks them.

**How the new questions were made** (2026-12-28). Two helpers made them. Both are Claude, each in a session of its own, and neither was shown the contenders' instructions. The first wrote each question with its answer. The second got the questions without the answers and worked them out from the graph. Code then compared the two, chose by a seed which questions sit on which side, save that any already open stay for tuning (in the end those filled all 32 places there), and sealed the held-back ones.

- **The 60 on rulings.** The 32,367 different rulings that no older question rests on were put in a random order, and the first helper went down it without passing one over. It looked at 107, wrote a question for 95 and skipped 12, each for a reason from a list fixed beforehand, such as that the card's own words already settle it. 41 of those questions came into doubt later: 22 were skipped after all, 18 were reworded, and 1 stayed as it was. On all 73 that were left, the second helper reached the same answer from the same ruling, and 13 of them weren't needed. Every answer is a yes, a no or a number, with as many yes as no on each side, and the draw said beforehand which of the two a question had to come out as. None shares more than five words in a row with a ruling that settles it, card names aside, so a keyword search can't find the ruling by a copied phrase.
- **The 40 on Meaning and Mixed.** Each has a written definition of what counts. The two helpers marked the same 8 cards by it, apart, and had to agree on at least 7. The first 8 came from a search, and most of them didn't count, so agreeing on them showed little. So the first helper then named the closest calls it could find for each definition, 4 cards that count but only just and 4 that just miss, and the second marked those without being told which were which. Which cards are close is the first helper's own judgement, and by its own account it couldn't always find eight. 35 of the 40 had their question or their definition worded anew on the way, and each of those was tested again after its last change. By then the second helper had noticed that every set held four of each, so from then on one to three more cards were mixed in, and their marks weren't counted. In the last test of each, the two marked all 320 cards alike. The Mixed ones lean on ten kinds of fact, two on each.
- **The 48 from new templates.** Two templates for each of the six types, with four fillings each. A query proves every answer, and the second helper worked all 48 out again from the card files, with no database.

**What a fresh reader changed.** Before the set was final, I and a fresh reader, Claude again in a third session, had the first 32 open to us. The reader found questions that the card's own words settle, and questions that don't ask quite what their definition counts. So the second helper went over all the written ones for those two faults, without being told what the reader had found, and the first helper mended or replaced what it named. It named four of the five that the reader had found, and it looked again at everything that was new or changed.

The reader then read the 32 that stood after that, and found two more sorts of fault: a question that somebody who knows the answer could still answer with the wrong word, and a rule that can be read two ways. So the second helper searched all 73 ruling questions and all 40 definitions for those as well, again without being told what the reader had found. It named 15 of the questions and 23 of the definitions. Four of the reader's five were among them, and the fifth was a close call that I left as it was. All 38 were mended, and each one was answered or marked again without the first helper's answer. The second helper had proposed some of the new words itself, so its agreement on those shows less. How the search would end was settled before its last look: a fault that could cost a contender a point is mended or its question taken out, and a close call is left. That look, at the 38 alone, found ten close calls and three faults to mend, and what was mended was tested once more. So a few faults may still be among the 116. The 48 from templates had no such search.

36 questions had been open to one of us by then, and 4 of those were taken out. The 32 that are left, some of them in other words, are all for tuning, because what somebody has read can't be held back any more.

I read the final 32 before they went in, and changed none of them. The other 116 I haven't read.

**What is public and what is sealed.** The 32 for tuning stand whole in `results/fresh.json`. Of the 116 held back it holds only their ids and their kinds, with one SHA-256 over all of them. One thing more can be worked out: the list of ten facts is in the code, so whoever takes away those of the 6 open Mixed questions knows which facts the 14 held-back ones lean on, though not which question leans on which. In version 1 the held-back templates sat in the repo, where anyone could fill them again. This time the templates, their queries and the second helper's own way of working them out are sealed with the questions. So is a random key that the draw hangs on, because the rulings and the code are public: if there were no key, anyone could draw again and see which rulings the held-back questions rest on. `topdeck fresh` checks the 32 against the graph. Where the sealed file is at hand it checks the 116 too, and draws the rulings again with the key.

**What this can't show.** The contenders run on a Claude model as well, so questions written by one may suit them. The SHA-256 proves that the questions didn't change, not that nobody looked. And 40 held-back rulings can show only a large gap, not a small one.

**The baseline has its rules and its bars too, set before its run** (2026-12-29). The spending cap goes up from $5 to $10, over every run of both versions together. Contenders A to D are asked the 32 open questions under version 2's instructions, three times each. That is 384 answers, and this run stops at $1 of its own. The 116 sealed questions aren't touched. The 204 older tuning questions wait for the fifth card, because the router needs them under the same instructions, and asking them now could mean paying for them twice. (Changed on 2027-01-01: only D and E are asked those.)

- **The 20 on rulings** are scored as before: the right answer, and a cited text that settles it.
- **The 12 on Meaning and Mixed** are scored from the marks. A card counts when its mark says so and, on a Mixed question, when it has the fact as well. Code checks the fact, with the question's own query. From those cards come each answer's precision, recall and F1.
- **The marks can only be as complete as what the contenders named,** so there is a second look that doesn't hang on them. The two helpers had both marked 48 cards as counting for these 12 questions, 4 for each and every one a close call. They are in `results/v2-agreed.json`, beside the 48 that just miss. The table says how many of the 48 each contender named.

**Links pulled out of rules text are called for if both of these hold for D** over the three rounds:

- on average, its F1 on the 12 is under 0.75 or it names fewer than 36 of the 48 cards;
- at least half of the cards it missed or named wrongly, those of all three rounds counted together, come from how it read the rules text.

It is 0.75 because the verdict on the links rests on 14 sealed Mixed questions, where only a very large gap can be called. A D that starts higher leaves no room for one. The bars give a recommendation, and I decide.

Code puts each card that D missed or named wrongly under one cause. The cards it can miss are those that count by the marks, and those of the 48 that nobody named. Three causes are a matter of reading the rules text. They count only where D's query looked into that text or brought it back:

- it named a card from its rows that the rule doesn't count;
- its query brought the card back, and D passed it over: it named one further down, or none of the cards in its rows;
- its query didn't bring the card back, and nothing below explains why, so it looked for other words than the card's. A query that brought back no rows at all is counted here too.

The others are not:

- it named a card without the fact;
- it named a card that wasn't in its rows, so the name came from memory;
- it gave a name that no card bears, in a list or as plain text (the table counts those in lists alone);
- its query chose by something else than the rules text, such as a type, a colour, an official ruling or a community tag;
- a list was cut short: the query filled a LIMIT of its own, or has one that code can't tell was filled, or the card stands further down than the last one D named;
- no query ran, or its rows name no cards;
- it gave no list of cards, because the answer never came whole or was something else, such as a number, a yes or nothing but names that no card bears.

Most queries choose by both, the rules text and something else. So Claude marks each query as well: could anything but its look into the rules text leave out a card that counts? If so, what the query didn't bring is put down to that. These marks are on a sheet of their own. No F1 hangs on them, but the second bar does. Where code can tell that a cause of each sort fits a card, it counts the one that isn't reading, so a doubt speaks against building. It can't always tell: a query that looks for words or for a tag may bring a wrong card by the tag, and that still counts as reading.

This can't show much more than that. 12 questions are few, and all 32 are open, so nothing here is a verdict on any contender.

**The first result doesn't call for links** (asked on 2026-12-31, for $0.49). The first bar holds for D, and the second doesn't:

- Its F1 on the 12 is 0.64, and it named 17, 18 and 21 of the 48 cards.
- It missed or named wrongly 560 cards over the three rounds, and 151 of those come from how it read the rules text. That is 27%, where the bar asks for half.

A, B and C have an F1 of 0.10, 0.12 and 0.13 there. On the rulings D had 16, 16 and 17 of the 20 right, C 16, 15 and 15, and B 13, 12 and 12. A had none, because it has no source to cite.

Claude marked 544 cards and 26 of D's queries. 531 of the cards count. The two helpers had agreed on 96 cards, 48 that count and 48 that don't. 30 of them were named by some contender, and Claude marked all 30 as the helpers had.

**But most of what D missed was lost before its reading was put to any test.** Its 36 answers on the 12 fall into three lots:

| D's answers | How many | Average F1 | Cards missed or wrong |
| --- | --- | --- | --- |
| It had rows and gave a list | 24 | 0.88 | 165 |
| No query of its own ran | 9 | 0.19 | 173 |
| It had rows and gave no list | 3 | 0.00 | 222 |

In all 9 of the second lot, both queries that D may write were refused, and at least one of them because its result held more than 100,000 characters. 18 of the 36 first queries were refused for that, and 8 of those 18 were refused for it a second time. All 18 had joined the official rulings to the cards, and such a join repeats a card's whole text once for every ruling it has. Of the 8 second ones, 6 brought rulings back again. The other 2 brought the cards' names and rules texts and nothing else, and those alone were too much.

The probable cause is a line I wrote for the first card, though that isn't proven. It told D to look in the rulings wherever a question names no card. I meant it for questions on how something works, and it reads as if it covered "which cards do this?" as well.

**So D's instructions are mended once more, and D is asked once more.** These rules were written on 2026-12-31, before the retry is asked:

- **What changes.** The line on rulings now speaks only of questions on how something works. A new paragraph says that a question that asks which cards do something is answered from the cards' own rules texts, one row for each card, without the rulings. And a refusal for too much text now says what filled the result: after how many rows, and which two columns held the most. It asks for fewer rows first, where the old one asked for fewer columns alone, because the rules text that D has to read is a column too. Those words are now part of what D's fingerprint covers. The limits stay as they were, and so do the two tries. So a query that fits too many cards is still refused, as 2 of D's second queries were, and the refusal's new words are there to help the second try.
- **Only D's instructions change,** and that gives D one revision more than the others. The 288 answers of A, B and C were searched for any that its instructions had lost. All 288 came whole. Five of them called a fair question out of scope, as D did twice. So nothing was found to mend there.
- **The check from the first card comes first,** with the same three bars. If the new wording misses one, nothing more is asked, and the first result stands.
- **Then D answers the 32 again, three times each.** The two bars for links don't move, and the new answers decide them.
- **The new wording is kept only if three things hold.** D gets at least 15 of the 20 rulings right on average. Its F1 on the 12 is no lower than before, against the same cards. And at least 90% of the cards that are marked twice get the same mark. If one of them fails, the first result stands, and D goes back to its old wording and the answers it gave under it. The second is there because the first bar for links holds when F1 is low: a mend that made D worse could call for links by itself.
- **There is one retry and no second one.** The first result stays on record, and the README will show both. It should cost about $0.26, going by what D cost before: $0.04 for the check and $0.22 for the 96 answers.
- **A card that is marked keeps its mark.** What is new is marked on new sheets, mixed with as many cards that are marked already, as far as a question has them. A sheet doesn't say which are which. D's answers before and after are then held against the same cards. More cards count then, so everyone's first scores can come out lower beside the retry than they are above. Whoever marks isn't shown the first marks, as those tell which cards are new. The new sheets are marked once: if the two lots of marks turn out too far apart, nobody marks them again to bring them closer.

**My guess, written before the retry is asked, is that it will call for links.** Each of the 24 answers with rows and a list could name 4 agreed cards, 96 in all, and D named 50. That is 52%, and the bar of 36 of the 48 is 75%. Of what it missed or named wrongly there, 92% comes from how it read the rules text. If its other answers come to look like those, both bars hold.

The verdict would then turn after a change that I made with D's answers to these very questions before me. That is why the bars stay, why there is one retry, and why both results are shown. The 116 sealed questions aren't touched by any of it.

**The second result doesn't call for links either** (asked on 2026-12-31 and marked on 2027-01-01, for $0.26 with the check). The check's three bars were met again. The new wording is kept, because all three conditions hold:

- D got 19, 17 and 18 of the 20 rulings right, which is 18 on average.
- Its F1 on the 12 is 0.69. Its first answers have 0.57 against the same cards, where they had 0.64 before.
- All 108 cards that were marked twice got the same mark. That says little about close calls, because 105 of them count and 3 don't.

Claude marked 242 cards on the new sheets and 54 of D's queries. 134 of the cards were new, and 115 of those count. That is why the first answers score lower than they did. I haven't checked its marks on any of the 678 cards, old or new: the 150 I mark come from the held-back questions.

Of the two bars for links, the first holds for D again and the second doesn't:

- Its F1 is under 0.75, and it named 17, 22 and 27 of the 48 cards.
- It missed or named wrongly 849 cards over the three rounds, and 388 of those come from how it read the rules text. That is 46%, where the bar asks for half. Against the same cards, its first answers have 286 of 896, which is 32%, where they had 27% before.

The bars were written on 2026-12-29, before any of this was asked, but they reached GitHub in the same commit as the first answers, `6d69286`. So the history doesn't show that order for the first result. For the second it does: the bars were there already, the rules of the retry went up in `7f3b32a`, and D's second answers came after them, in `1832db4`.

| D's second answers | How many | Average F1 | Cards missed or wrong |
| --- | --- | --- | --- |
| It had rows and gave a list | 29 | 0.84 | 410 |
| No query of its own ran | 2 | 0.11 | 76 |
| It had rows and gave no list | 5 | 0.00 | 363 |

The mend did what it was for. 7 of the 36 first queries were refused for too much text, where it had been 18. But 5 answers had rows and gave no list, where it had been 3.

**My guess was wrong.** Where D had rows and gave a list, 95% of what it missed or named wrongly does come from how it read the rules text. But 5 answers gave no list, and such an answer misses every card that counts. 3 of the 5 are D's answers to one question: which creatures with a power of 7 or more come with a catch for whoever controls them. Its query brought back 487 creatures each time, and each time it called the question out of scope. The other 2 were cut off at the limit on an answer's length.

**So a single question can tip the verdict.** Without that one the share is 57%, and both bars hold. Without the one on creatures with a power of 1 that can tap to deal damage, where one answer was cut off, it is 50.5%, and both hold too. No other question turns the answer if it is left out, and one of them would take the share down to 30%. Round by round it is 48%, 63% and 21%.

**The rule on answers with no list matters just as much.** I had set beforehand that such an answer isn't a matter of reading. But D had the rules texts of all 487 creatures before it when it called that question out of scope. If those three answers counted as reading, the share would be 66%, and both bars would hold. It can answer the question: two of its first three answers called it out of scope as well, and the third, whose query brought back 278 of the creatures, has an F1 of 0.96. So whether giving up is a fault of reading is open to argument.

The rule and the bar stand as I wrote them, because changing either once the answers are in would be choosing the result. But the bar counts cards, so a question with many cards weighs more than one with few, and I hadn't worked out how much when I set it.

**Version 2 builds no links** (decided 2027-01-01). The fourth card falls away, and with it D before and after the effects. So one comparison gets a verdict in version 2: E against D on the held-back Ruling, Meaning and Mixed questions together. The 150 cards I mark are 75 from Meaning and 75 from Mixed. D goes on under its new wording. It can still call a fair question out of scope, and that stays as it is, because there is no second retry. The result says how D loses cards. It doesn't prove that links wouldn't help, so the plan for them stays on this page.

**The fifth card has its rules and its bars before its run as well** (2027-01-01). Contender E reads a question, writes a plan, carries it out step by step, and then answers. The card asks two things: does planning help, and is it the planning that helps? These rules go up on GitHub before E is asked anything.

**D's kept answers already say where a gain could come from.** The sealed questions that the verdict rests on are 40 on rulings and 28 on Meaning and Mixed, so I weighted the scores on the 32 open ones that way. An answer on a ruling scores 1 or 0, and any other scores its F1:

| What answers | Score, of 100 |
| --- | --- |
| D, asked once | 81.1 |
| A picker that always chose the best of B, C and D for a question | 85.3 |
| D asked twice, with its two lists joined into one | 87.5 |

- **Choosing a route has little left to win.** Even a picker that is never wrong gains only about 4 points.
- **D loses more by being unsteady than by its route.** Asked again, it often writes another query and finds other cards. On the 12, one answer has an F1 of 0.69 and two joined have 0.84. Joining raises the score on 11 of the 12 and lowers it on none.
- **Part of that could be flattery,** because some of the right cards are known only from these same answers. So I also counted only the right cards that something else had named: A, B, C, D under its old wording, or both helpers. One answer finds 60% of those, and two joined find 77%.

**So E has two rivals.** The verdict stays what it was: E against D, on the 68 sealed questions. Beside it stands a second comparison, named here: E against D asked twice. If E beats the first and not the second, a second try buys as much as a plan does, and this page will say so.

**How E works:**

1. **Plan.** E writes one to three steps. Each names its route, which is a query over the graph, the search or the filters, and says in plain words what it looks for. A plan that can't be carried out is sent back once, with the reason. What E planned is kept beside what each step brought.
2. **Steps.** They run in order, with the tools that D, B and C have. A query goes through the same fence as D's and gets the same second try. A later step is told what the earlier ones asked and how much they brought back, but not what it was. E can't add or rewrite a step once it has begun.
3. **Answer.** E answers once, from everything the steps brought back, in the same form as the others. Each query and each list of matches has a label of its own, so a wrong answer can be traced to the step that broke.

All the steps together hand over about 200,000 characters at most, where D's one query may bring 100,000. That should keep a prompt under 100,000 tokens, above which the model costs five times as much. I wrote E's instructions with D's answers to the 32 open questions before me. The 116 sealed ones aren't touched.

Those instructions say that a question about which cards do something needs a second query in other words, and that the search can't give a full list. D is told neither. So a gain on such questions may come partly from that hint, and so may E's choice of routes.

**What is asked:**

- **E gets the 32 open questions, three times each,** as the others did. The first 20 are asked once to begin with, and they price the rest.
- **D and E get the 204 older ones, once each.** E waits until its wording is settled. A, B and C don't get them. That changes what I wrote on 2026-12-29, when all of them were to wait for this card. No decision hangs on those three, and leaving them out saves about $0.58.
- **This card stops at $2.50 of its own,** under the cap of $10 over everything. I expect $1.35 to $1.85: $0.50 for E on the 32, the same again if its wording changes, and $0.85 for D and E on the 204.

**How it is scored:**

- **Rulings and the 204** are scored by code, as before.
- **Meaning and Mixed** are scored from the marks. Claude marks only the cards that nobody had named before, mixed with as many that are marked already, as far as a question has them. If E brings right cards that are new, everyone is held against the longer list, so D's scores can come out lower than they are above. The bars below don't move with them.
- **D asked twice** is worked out by code from D's three answers: the first with the second, the second with the third, and the third with the first. A card that both name counts once, and both answers are paid for. On a ruling the first of the two stands, because a yes can't be joined to a no. An answer that names no card adds nothing, so the other one's list counts. It could be read another way, with the first answer standing even when it gives no list. Then D asked twice would have 0.79 on the 12, not 0.84. I took the reading that is harder for E.
- **E has less room for a long list than D asked twice.** An answer stops at 8,192 tokens, thinking included. E writes its whole list in one answer, and D asked twice has two. Of D's 36 answers on the 12, 2 were cut off there. Such an answer scores 0, unless D's other list makes up for it. The limit stays, since all are asked with the same settings, and the scores say how many of E's answers were cut off.
- **Routes are counted, not scored.** Further up I said that E's choice of route would be held against the route each question was built for. But I had predicted that search would win on Meaning, and there B has an F1 of 0.16 where D has 0.69. Scored that way, E would lose points for choosing well. So the scores on the 32 and on the 204 print every route, and no bar hangs on it.

**Two bars decide whether E's wording gets its one change.** It is ready as it stands if both hold on the 32:

- it gets at least 17 of the 20 rulings right on average, where D gets 18;
- its F1 on the 12 is at least 0.76, which is halfway between D asked once and D asked twice.

One of the 12 can move that second score by up to 0.08, so it is also given with each question left out in turn. If a bar is missed, E's wording is changed once, and it answers the 32 three times more. After that it goes to the final table as it is, whatever it scores.

**What the final table can show.** If it asks D and E three times each, chance alone moves the gap between them by about 6 points either way, and by about 10 if it asks them once. A gain as large as the one from joining would then be called a little more than half the time, or one time in four. These are estimates from D's answers to the 32, where I gave 14 points further up from version 1's. They don't count that E may be better on some questions and worse on others, which would make the range wider. So E could be better and still not be called.

**My guess, written before the run:** E beats D asked once, and lands close to D asked twice.

Two things are left out. The memory tests aren't among version 2's seven cards, so they wait. And the page to ask questions stays on version 1's instructions, as said above.

### Stretch goals

Each is taken only if the phase before it lands clean:

- **A cost curve.** Run contender D's query writing on a small and a large model, on the tuning half only, and plot accuracy against cost per answer.
- **A live demo** on a free host, with a rate limit and the spending cap.
- **A graph database beside Postgres,** only if the grid shows a question type that Postgres answers badly.

## What happens to the 2024 notebook

The 2024 code stays in the repo unchanged, in `notebooks/2024-original/`, with a test that fails if a single byte of it moves.

It is 76 lines: it loads a CSV from my Google Drive, drops duplicate card names, prints four counts (artists, colour identity, type, subtype) and drops 17 columns. Its last line is a note to myself to tidy the cleaning into a function. None of its three questions gets an answer.

Reading it again in 2026, I found three things the rebuild corrects:

| 2024 | Why it matters | 2026 |
| --- | --- | --- |
| The CSV's source isn't recorded | Nobody else can rerun it, me included | A named source, a date and a fingerprint |
| Duplicate names are dropped before artists are counted | If the file holds one row per printing, as the repeated names suggest, a card printed five times with five artists keeps one, and the artist counts are wrong | Artists are counted per printing |
| Counts only | A count can't say whether Elves are green more than chance would make them | Counts with lift (how many times more often than chance) and its interval |

The README will show 2024 beside 2026 plainly, as the churn README does. Where I began is part of the story.

## Limits, and what is still unchecked

TopDeck measures graph answers on a clean, shallow graph of game cards; it does not prove the same gains on messy company documents.

**Limits I know now:**

- **Part of the result is known in advance.** A database can count and a top-five search can't. Contender C is there so the graph gets no credit for what plain filters already do, and the open questions are the ones listed under The idea.
- **The cells are small.** 24 held-back template questions per type, from 6 templates, means only large gaps can be called.
- **Few eyes on each mark.** I marked the 50 art tags once, and nobody checked me. The pools' marks are Claude's, and nobody checked those. In version 2 Claude marks and I check 150, as [its rules](#version-2-and-its-rules) say.
- **Models have read about Magic.** The closed-book contender, the newer-cards twins and the invented cards test that memory; they can't remove it.
- **The graph is shallow and mostly given.** Scryfall's fields are already structured, so only the effects would test extraction, and version 2 builds none. The KAG paper's tests need deeper steps over plain documents.
- **Template questions are tidier than real ones.** The chosen set and the paraphrases measure the gap.
- **The seal proves; it does not hide.** The held-back questions are out of the repo and their hash proves them unchanged, but anyone who runs the build on the card files can read them. Opening them only once, for the final table, is my own rule.
- **A joint credit is an artist of its own.** Scryfall writes two artists on one printing as one name, "A & B", and the graph keeps that name. The words say such a credit counts for neither person, and no question names one, but a reader who counts people would count differently.
- **The second check is mine too.** The cross-check is written apart from the proving queries, but by the same hand, so a word I misread the same way twice would pass both. The words are pinned in the record so a reader can catch that.
- **A stranger can't fetch my exact card file.** They can rebuild every number from the stored outputs, and rerun on a newer file with the changes reported.
- **TopDeck doesn't work out new rulings.** It answers a rules question only where an official ruling covers it, on whichever card it sits, and cites that ruling; anything further is out of scope.
- **The pools are Claude's marks.** Claude marked them at my request, and I haven't checked its marks. Claude writes the queries and answers scored here, so the pooled keys may lean its way. A card that does the thing in words a pool's query missed is missed by its key too. The pools are broad so that this is rare, not so that it can't happen. The Comprehensive Rules decide most of question 96's pool, and Claude marked the 59 names they can't place.
- **The rules are older than the card files.** The rules are those of 2026-11-06, and the card files those of 2026-11-21. A keyword new between those dates would be on a card but not in the rules, so the rules would mark it wrong.
- **A "none" with no twin can be right by luck.** Only question 30 of the 108 has a twin; 54 and 62 answer none without one, and so do 17, whose pool is empty, and 46, 53 and 80, whose pools hold no right row.
- **One proved key names two cards' text.** Question 48 asks how Lightning Bolt and Chain Lightning differ, so its key quotes the rules text of both, where a template's Lookup quotes one card's. So its answer must hold both texts.
- **English cards, as of one pinned date.**

**Checked against the pages themselves on 2026-11-21:**

- **Scryfall's rules and files.** The rules are as described above. The files are gzipped JSON Lines, rebuilt every 12 to 24 hours.
- **The shape of the data.** Scryfall's Cards page confirms it: the type line is one string, two-faced cards keep their fields on each face, power is text, and legality has four values (legal, not legal, restricted, banned).
- **Wizards' Fan Content Policy,** last updated November 15, 2017. The notice is copied word for word.
- **The KAG paper.** Its title, its two numbers, its five ideas and its authors' affiliations are as stated.

**Still open:**

- [ ] Whether an old bulk file can still be fetched once its address has changed.
- [ ] Whether card text may sit in a public repo inside the golden questions, the kept replies and the failure list. The policy allows free fan content that uses Wizards' text, and doesn't speak of test data. I read that as yes, with the notice; it is my reading, not a ruling. The tests avoid the question by using invented cards.
- [ ] The policy asks that fan content be free for others to use without giving credit, and the MIT licence asks that its notice be kept. I read the licence as covering my code and the policy as covering Wizards' material. Nobody has checked that reading.
- [ ] The policy bars a list of logos, shown as pictures. By their file names they are the Magic and Arena logos, the planeswalker symbol and the mana symbols. TopDeck writes costs as text and uses no logo; I have yet to look at the pictures themselves.
- [ ] Oracle Tags, where Scryfall's community labels what cards do, and Art Tags, where it labels what is in each picture. Both are now in the graph as community links, kept apart from the official ones. The first could be a second opinion on the effect labels; the second could help a system find cards for my art questions. Neither ever grades an answer. I checked a fixed sample of 50 art tags by eye: 76.2% are right (95% interval 59% to 88%), short of my 90% bar. Art Tags stay a search aid, as planned. Whether Oracle Tags are right is not checked.
- [ ] Tagger's own pages: how it reviews volunteers' edits, and the terms its data comes under. I have not read them yet.
- [ ] Load three more fields Scryfall already gives, in a later task: the Reserved List flag, loyalty and flavour text. With them, question 51 of the 108 could be proved, 52 too, and 21, 89 and 95, which need flavour text, pooled or labelled; until then they are cite or decline. The scoring is set again when they load.

## Decisions before the first task

Seven choices were mine to make before task T0; my recommendation is beside each, and a tick marks a choice made.

- [x] **Approve this blueprint.** Approved 2026-11-20.
- [ ] **Rebuild in place or start a new repo?** In place, in TopDeck-MTG, with the history kept, as I did for the churn project.
- [ ] **Include every printing from the start?** Yes, once its size is known: the artist question and the first-printing dates can't be answered without printings.
- [ ] **How much hand labelling?** Less than I planned. In version 2 Claude marks the cards, and I mark 150 to check it, or a whole group where we agree too seldom. The choice of 108 questions is done.
- [x] **Which model answers?** Claude Haiku 5.5 (`claude-haiku-5-5`), at its medium effort, decided 2026-12-25. It is the one The Disease Division settled on, and it was the cheapest Claude model on that day.
- [x] **Where it sits in the queue.** Phases 0 to 2 began on 2026-11-20: they need nothing from my other projects. Phase 3 reuses The Disease Division's search and scoring, so it waits for those. A LoRA fine-tune, my first PyTorch build, follows TopDeck.
- [ ] **Read the policy pages by eye,** and settle the six boxes still open in the section above.

## Words used here

| Word | What it means |
| --- | --- |
| Golden set | The questions with known true answers that every system is scored on |
| Template | A question with blanks, such as "how many \[colour\] \[subtype\]s cost \[number\] or less?", filled in several ways |
| Held back | Questions no system is tuned on, opened once for the final scores |
| Precision, recall, F1 | Of what was named, the share that is right; of what is right, the share that was named; one number joining the two |
| Interval | The range a score would likely fall in if the questions were drawn again |
| Link | One stored fact joining two things, such as a card and its colour |
| Fence | The limits that stop a model-written query from doing anything but read, or from taking all the time, disk or memory |
| Fixture | A small sample of data kept in the repo for tests |
| CI | The checks GitHub runs on every push |
| RAG | Answering from passages found by search |

## Sources

- [KAG: Boosting LLMs in Professional Domains via Knowledge Augmented Generation](https://arxiv.org/abs/2409.13731), arXiv 2409.13731 (opened 2026-11-21)
- [OpenSPG/KAG README](https://github.com/OpenSPG/KAG) (opened 2026-11-20)
- [Scryfall API documentation](https://scryfall.com/docs/api), [bulk data files](https://scryfall.com/docs/api/bulk-data), [card objects](https://scryfall.com/docs/api/cards) (opened 2026-11-21)
- [Magic: The Gathering Comprehensive Rules](https://media.wizards.com/2026/downloads/MagicCompRules%2020261106.txt), effective 2026-11-06, pinned by its SHA-256
- [Wizards of the Coast Fan Content Policy](https://company.wizards.com/en/legal/fancontentpolicy) (opened 2026-11-21)
- The 2024 TopDeck script in [my repo](https://github.com/OGobidike/TopDeck-MTG) (read in full)
