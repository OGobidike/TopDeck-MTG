# 🃏 TopDeck

**Questions about Magic: The Gathering cards, answered five ways, with every answer scored by code.**

Most assistants today answer by search: they fetch the few passages that sound most like the question and answer from those. That works for "what does Counterspell do?". It fails for "how many red Goblins cost two mana or less?", because counting needs every matching card, not the five that sound closest.

A knowledge graph stores each fact as a link: this card is red, this card is a Goblin, this card was printed in that set. A query over those links can count, filter and walk from fact to fact.

TopDeck builds both, puts three simpler systems beside them, and measures what each step up buys and what it costs.

I'm building it for two kinds of people:

- **Anyone deciding whether their assistant needs a graph.** The results will show which kinds of question it helps, which it doesn't, and what plain filters already reach.
- **Anyone learning to test AI systems.** Every score here will be rerun by one command.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/what-topdeck-knows-dark.png">
  <img alt="Everything TopDeck knows hangs on the 32,495 cards that count: five pinned files, one rule, one graph, with official and community sources kept apart." src="docs/images/what-topdeck-knows-light.png">
</picture>

## 🏁 The final table

<!-- the final table starts: topdeck contest score --final --write -->

**On 144 held-back questions, the graph beats search with filters by 40 points.** Each cell is how many answers were whole and right.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/final-table-dark.png">
  <img alt="On 144 held-back questions, the graph beats search with filters by 40 points. The table below holds every number of this chart." src="docs/images/final-table-light.png">
</picture>

| Type | A. Closed book | B. Search | C. Search with filters | D. Graph | My prediction |
| --- | --- | --- | --- | --- | --- |
| Lookup | 10 of 24 | 16 of 24 | 16 of 24 | 18 of 24 | Any system that looks it up: right |
| Filter | 0 of 24 | 0 of 24 | 20 of 24 | 24 of 24 | Filters or the graph: right |
| Count | 1 of 24 | 3 of 24 | 12 of 24 | 24 of 24 | Filters or the graph: right |
| Best of | 0 of 24 | 0 of 24 | 9 of 24 | 23 of 24 | The graph: right |
| Multi-step | 0 of 24 | 0 of 24 | 2 of 24 | 24 of 24 | The graph: right |
| None | 0 of 24 | 0 of 24 | 20 of 24 | 24 of 24 | Filters or the graph: right |
| Out of scope | 20 of 20 | 20 of 20 | 20 of 20 | 20 of 20 | Any system that says so |
| Of the 144, about a printing, a set or an artist | 0 of 60 | 1 of 60 | 3 of 60 | 60 of 60 |  |
| Of the 144, about the card itself | 11 of 84 | 18 of 84 | 76 of 84 | 77 of 84 |  |
| 40 questions, as first written | 3 of 40 | 7 of 40 | 23 of 40 | 39 of 40 |  |
| The same in other words | 3 of 40 | 6 of 40 | 21 of 40 | 37 of 40 |  |
| Wrong, and sure of it | 1 | 6 | 1 | 6 |  |
| Cost of an answer | $0.00059 | $0.00067 | $0.00139 | $0.00109 |  |
| The model's own time for a typical answer, and for a slow one | 3.9 s, 9.2 s | 3.5 s, 7.5 s | 4.4 s, 9.4 s | 5.8 s, 9.1 s |  |

I [wrote each prediction down](docs/BLUEPRINT.md#the-questions) before any run. It is right when the most right answers went to a system it names, and to no other.

- **Search with filters against search:** +42 points on the same 144 questions (95% interval +27 to +54). Search with filters is ahead.
- **The graph against search with filters:** +40 points on the same 144 questions (95% interval +26 to +56). The graph is ahead.
- **The same two on the Multi-step questions:** +92 points on the same 24 questions (95% interval +75 to +100). The graph is ahead.
- **The graph on questions in other words, against the same as first written:** -5 points on the same 40 questions (95% interval -15 to +0). The interval takes in nought, so this run can't tell which is ahead.
- **The graph against search with filters, by what is asked:** 60 of the 144 questions ask about a printing, a set or an artist, which the filters leave out. They leave out rulings too, but none of these questions asks about one. There the gap is +95 points (95% interval +87 to +100). The other 84 are about the card itself, which the filters or the search are built to reach, and there it is +1 points (95% interval -11 to +13). Each part holds only a few templates of each type, and a type with just one can't vary when templates are drawn again, so these two intervals are likely too narrow. I named this split after the tuning scores and before these questions were opened, and it gets no verdict.
- **The graph's own queries:** 189 worked the first time, 0 on the second try and 0 on neither, and for 15 it wrote none. One works when it is let through the fence and comes back whole, within its limits. Of the 184 questions with a true answer, 160 queries brought it back: 159 of those were then answered right and 1 wrong.
- **Answers move a little by themselves.** The first 50 of the tuning questions were asked three times with nothing changed. This many were right one time and wrong another: A 4, B 2, C 2, D 2.

**My own 102 questions,** by the way each is scored. They are too few of a kind to settle anything:

| Method | A. Closed book | B. Search | C. Search with filters | D. Graph |
| --- | --- | --- | --- | --- |
| Proved | 8 of 37 | 9 of 37 | 13 of 37 | 19 of 37 |
| Pooled | 4 of 18 | 3 of 18 | 2 of 18 | 3 of 18 |
| Ruling | 0 of 13 | 6 of 13 | 6 of 13 | 1 of 13 |
| Cite or decline | 8 of 21 | 9 of 21 | 6 of 21 | 7 of 21 |
| Out of scope | 13 of 13 | 12 of 13 | 12 of 13 | 13 of 13 |
| Not scored: I check their source by hand | 13 | 12 | 15 | 14 |

Every wrong answer is listed by its cause in [`docs/FAILURES.md`](docs/FAILURES.md).

<!-- the final table ends -->

## 🗺️ Where it stands

TopDeck takes a question of your own now, [on your own machine](#-ask-it-yourself). Phase 1 is done. The cards are counted, the graph is built with the official rulings and the community tags beside it, and the three questions my 2024 notebook asked are [answered](docs/2024-QUESTIONS.md). My check of 50 art tags is scored too: of those I could judge, Tagger's labels are right 76.2% of the time, short of the 90% bar I set before marking. Phase 2, the questions, is done. The 288 template questions are written, each with a true answer a query proves and a second check works out again from the card files, and so are 80 paraphrases of them and 20 questions no system should try to answer. Each of the 108 questions I chose has its way of being scored, and 68 of them have their key: the 50 proved and ruling questions, and the 18 pooled. Phase 3, search, began with [the pools, made ready to mark](#-the-pools-ready-to-mark). Wizards of the Coast's Comprehensive Rules, pinned as a fifth source, settle most of the largest pool: of its 516 names, 4 are right by the rules and 453 wrong, so 59 are left to mark. With the other pools, 765 items are to be marked in all, on 17 sheets. Claude [marked them](#-the-pools-marked), at my request, and I haven't checked its marks; each of the 18 pooled questions has its key from them. [Search and filters](#-search-and-filters) are built too, and were measured before any model answered: search's five cards hold the whole answer to 11 of the 96 tuning questions with a card to look for, and filters set by hand reach 56 of all 144. [The first four contenders](#how-a-run-works) are written, with the scales that score them and a $10 cap on what every run together may spend. The fourth writes its own queries over the graph, so it works [inside a fence](#the-fence-around-contender-d). They have answered all 204 questions on the tuning side and then, once, the held-back ones and 102 of my 108. Every reply and its score is kept in `results/`, and [the final table](#-the-final-table) is worked out from them. What is left: my labels for 6 questions, and answers to the 40 questions on meaning. They come with version 2, as do the router and a copy anyone can try without installing it. Version 2 has begun: [two faults that version 1 showed in contender D are mended](docs/BLUEPRINT.md#version-2-and-its-rules), and its 148 new questions are written, 116 of them sealed. The first four contenders have answered the other 32, and [by the bars I had set](#version-2-are-links-worth-building), version 2 builds no links pulled out of rules text.

| Phase | What it ships | Status |
| --- | --- | --- |
| 0. Ground | The [blueprint](docs/BLUEPRINT.md), tooling, CI, the 2024 code set aside untouched, and [108 questions I chose](questions/chosen.md) before the graph had a layout | 🔨 Under way: the 108 are chosen |
| 1. The cards | The pinned card files, the rule for what counts as a card, the cards in PostgreSQL with every given link, the rulings and the community tags beside them, my three 2024 questions answered, and my check of 50 art tags | ✅ Done: the art tags scored 76.2% right, short of my 90% bar |
| 2. The questions | About 540 questions, most with an answer a query can prove | ✅ Done: the 288 template questions and their true answers, 80 paraphrases, 20 out-of-scope questions and how each of my 108 is scored, the held-back halves sealed; the marks on the pools came in phase 3, the 40 meaning questions came with version 2, and my labels come later |
| 3. Search | The marks on the pools, then the model alone, search, and search with filters | ✅ Done: the pools are marked, 765 items on 17 sheets, by Claude at my request, and each of the 18 pooled questions has its key; search, filters, the three contenders and the scales are built, and the three have answered all 204 questions on the tuning side, then the held-back ones for the final table |
| 4. The graph route | A model that writes read-only queries, inside a fence | ✅ Done: the fence and its attack tests are built, and contender D has answered all 204 questions on the tuning side, then the held-back ones for the final table |
| 5. Extraction | What cards do, pulled from rules text and scored against blind labels | ⏸️ Not in version 2: [its first results](#version-2-are-links-worth-building) don't call for it |
| 6. The router | A system that plans its steps and picks a route for each; the final scores of all five | 🔨 Under way: contender E is built, with [its rules and bars](docs/BLUEPRINT.md#version-2-and-its-rules) set before it is asked anything |
| 7. Serving | An API, a Docker image and a page to ask questions | 🔨 Under way: [the page](#-ask-it-yourself) runs on your own machine; the API and the image come with version 2 |
| 8. The telling | The results, written up | 🔨 Under way: the final table of the first four contenders, with every wrong answer listed by its cause |

The [blueprint](docs/BLUEPRINT.md) holds the full plan: the cards, the graph, the questions, the five contenders, how every answer is scored, the cost and the limits.

## 🃏 The cards

Scryfall's file of unique cards holds **39,356** entries, and **32,495** of them count as cards here. The rest are things a player wouldn't call a card, and one Goblin token would change every Goblin count, so the rule comes before any other number.

A card counts when all three of these hold:

1. **It is a card,** not an art card, a token, an emblem, a plane, a scheme or a vanguard.
2. **At least one of its printings is on paper, in an ordinary set.** Every printing is checked, all 120,211 of them.
3. **The Vintage format knows it:** it is legal, restricted or banned there. Vintage allows the most cards of any format, so this leaves out only cards that no format accepts.

| Left out | Why |
| --- | --- |
| 2,411 | An art card |
| 1,500 | Printed only in joke sets |
| 1,020 | A token |
| 742 | Found only in digital Alchemy sets |
| 350 | Printed only as a keepsake |
| 249 | Accepted by no format (a test card, or not yet released) |
| 207 | A plane or phenomenon |
| 107 | A vanguard |
| 102 | A scheme |
| 89 | An emblem |
| 68 | Never printed on paper |
| 13 | Printed only in token sets |
| 3 | Printed only for Planechase |

**The rule I wrote first was wrong, and the data showed it.** Scryfall's file shows one printing of each card, and I judged each card by that printing alone. Where the printing shown was a digital one, the card was dropped: 1,226 real cards, Tolarian Academy among them. The rule now checks every printing, and a test holds it there.

Two more rules cover the awkward shapes:

- **A card with two faces is its front face.** Its own colours, types and power are the front's, and each face keeps its own. A split card is the exception: both halves count. Keywords are the other exception: Scryfall gives them for the whole card, not for each face, so a keyword only the back face has is still linked to the card, and the link says so.
- **Power is a number only when it is a whole one.** Some cards have a power of `*`, so a question about the highest power leaves those out and says so.

The card files are pinned to Scryfall's files of 2026-11-21 by their SHA-256 fingerprints. `uv run topdeck cards count` applies the rule and checks every number above against [`results/cards.json`](results/cards.json).

## 🕸️ The graph

The cards that count, their real printings, the given links the [blueprint](docs/BLUEPRINT.md#the-graph) lists, and the rulings and tags beside them live in PostgreSQL as a graph: one table for each kind of thing, and one table for each kind of link between two things. Some facts Scryfall gives are not loaded yet, because nothing needs them: loyalty, defense, colour indicator, produced mana, flavour text and the artist of each face.

| Things | Rows | | Official links | Rows |
| --- | --- | --- | --- | --- |
| `cards` | 32,495 | | `card_colour` | 33,763 |
| `printings` | 97,976 | | `card_colour_identity` | 36,690 |
| `rulings` | 77,164 | | `card_type` | 34,130 |
| `illustrations` | 49,341 | | `card_subtype` | 34,038 |
| `faces` | 1,694 | | `card_supertype` | 4,456 |
| `artists` | 2,378 | | `card_keyword` | 22,889 |
| `sets` | 626 | | `card_legality` | 372,541 |
| `keywords` | 861 | | `printing_artist` | 97,969 |
| `subtypes` | 470 | | `printing_illustration` | 99,306 |
| `formats` | 23 | | `face_colour` | 1,010 |
| `types` | 10 | | `face_type` | 1,764 |
| `colours` | 5 | | `face_subtype` | 1,784 |
| `supertypes` | 4 | | `face_supertype` | 334 |

| Community things | Rows | | Community links | Rows |
| --- | --- | --- | --- | --- |
| `art_tags` | 11,863 | | `illustration_art_tag` | 473,401 |
| `oracle_tags` | 4,607 | | `card_oracle_tag` | 215,851 |
| | | | `art_tag_parent` | 20,349 |
| | | | `oracle_tag_parent` | 4,633 |

That is **1,454,908 links** in all: 740,674 official and 714,234 from the community. Of the community ones, 689,252 tag a card or a picture, and 24,982 tie a tag to its parent tag. Three things hold:

- **Every link says where it came from:** the Scryfall field it was read from, such as `default_cards.artist`, and how. The official links are *given*, read straight from a field. Rulings are official too, and each links to its card through a column of its own, outside the link count; they are *given*, except the 34 Scryfall's own staff wrote, which say `scryfall`. Tags say `community`. Links pulled out of rules text would be marked as such, but version 2 builds none. Two columns are *derived*, worked out after loading rather than read from a field: each card's first printing date, and each set's earliest printing in the graph.
- **Only real printings of cards that count are loaded:** on paper, in an ordinary set. That is why the graph holds 97,976 printings and not all 120,211.
- **Building is safe to repeat.** The graph is loaded beside the live one and swapped in only when the whole load has succeeded. If any step fails, the old graph stands. Only if the database goes at the very last step can the build not know which of the two is there, and it says so. If anything else has been built on the old graph, the build stops rather than destroy it.

The layout is one file, [`schema.sql`](src/topdeck/sql/schema.sql). `uv run topdeck graph count` counts every table and checks it against [`results/graph.json`](results/graph.json).

## 📚 Rulings and tags

Three more of Scryfall's files, pinned on 2026-11-22, go into the graph in the same build as the cards. They are not the same kind of fact, and the graph keeps them apart.

- **Rulings are official.** Wizards of the Coast writes them to say how a card works. Scryfall's file holds 80,928, and 69 of them were written by Scryfall's own staff; the 34 of those on cards that count are marked as Scryfall's, not Wizards'. The text of a ruling stays in the database; only a contender's kept reply may quote one.
- **Oracle Tags and Art Tags come from the community.** Volunteers on Scryfall Tagger label what a card does and what its picture shows. Wizards does not check them, and I have not found how Scryfall reviews them. Every link they make says `community`.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/coverage-dark.png">
  <img alt="Nearly every card carries community tags, but only 6 in 10 have a ruling." src="docs/images/coverage-light.png">
</picture>

- **How far each reaches.** 19,568 of the 32,495 cards (60.2%) have at least one ruling. 32,297 (99.4%) have an Oracle Tag, and 32,495 (100%) have a picture with an Art Tag on at least one printing.
- **Only links that touch a card that counts are loaded,** and every ruling and link left out is counted with its reason in [`results/graph.json`](results/graph.json): 3,721 rulings for cards that don't count and 43 exact repeats, 25,385 Oracle Tag links on cards that don't count, and 38,761 Art Tag links on pictures that no real printing of a counted card has. Every tag is kept so the tag tree stays whole, though 505 Oracle Tags and 775 Art Tags link to nothing that counts; the record counts those too.
- **Tags never grade themselves.** No tag, checked or not, is ever the answer key for any score. A tag may help a system find cards, and that is all.
- **My check of 50 art tags.** `uv run topdeck tags sample` draws 50 tagged pictures, the same 50 every time: 5 weak, 35 median, 5 strong and 5 very strong, by Tagger's own weights, which seem to say how prominent the thing is in the picture. I looked at each picture on Scryfall and marked its tag right, wrong or can't tell, by [rules I wrote before marking](docs/BLUEPRINT.md#the-graph). `uv run topdeck tags score` says how often Tagger is right, for each weight and overall, each with its interval. I set the bar before marking: 90% right overall, weighted by how many links of each weight the graph holds. The check measures Tagger; it does not promote any tag. The draw is in [`results/art_tag_sample.json`](results/art_tag_sample.json), without the notes volunteers wrote on some labels, and my verdicts are in [`results/art_tag_verdicts.json`](results/art_tag_verdicts.json), keyed by picture and tag, with no notes.
- **The overall share rests almost wholly on the median labels, so most of the 50 are median.** 97.4% of the art-tag links are median, so the 35 median labels carry nearly all the weight. With all 50 judged, the overall is worth about 37 labels, and it clears the bar only if at most 3 of those 35 are wrong. The other weights get 5 labels each: enough to show a weight that is mostly wrong, not to say whether Tagger's weights mean anything. The draw was 10, 20, 10 and 10 until 2026-11-26, when I moved it before marking a single label; [the blueprint](docs/BLUEPRINT.md#the-graph) says what stayed the same.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/art-tag-check-dark.png">
  <img alt="Tagger's art tags are right 76.2% of the time, and not even the interval, 59% to 88%, reaches the 90% bar set before marking." src="docs/images/art-tag-check-light.png">
</picture>

| Tagger's weight | Its share of the links | Right | 95% interval | Can't tell |
| --- | --- | --- | --- | --- |
| Weak | 0.9% | 2 of 4 | 15% to 85% | 1 of 5 |
| Median | 97.4% | 23 of 30 | 59% to 88% | 5 of 35 |
| Strong | 1.2% | 1 of 2 | 9% to 91% | 3 of 5 |
| Very strong | 0.5% | 5 of 5 | 57% to 100% | 0 of 5 |
| **All, weighted by links** | 100% | **76.2%** | **59% to 88%** | 9 of 50 |

- **Art Tags miss the bar.** Weighted by the links of each weight, 76.2% are right (95% interval 59% to 88%), short of the 90% I asked for, and the bar sits above even the top of the interval. The median labels decide it: 7 of the 30 I could judge are wrong. I couldn't tell 9 of the 50 from the picture alone, so the overall rests on the other 41 and is worth about 32 labels. The other weights have too few labels to say whether Tagger's weights mean anything, as planned, though all 5 very strong labels are right.
- **My marks on places and on how the art was made don't all follow my can't-tell rule, and the share misses the bar either way.** My rules say a picture alone can't show a place or how the art was made, so a label that names one leans to can't tell. Yet I marked 3 place labels wrong: numbers 3, 9 and 24 in the draw, 2 median and 1 weak. And I marked 2 such labels right: number 40, a place, and number 11, on how the art was made. Counted as can't tell instead, the 3 I marked wrong give 81.7% (64% to 92%), worth about 29 labels: still short of the bar, though the bar is then inside the interval. With all 5 counted as can't tell, the overall is 80.4% (62% to 91%), worth about 27 labels: short of the bar too.
- **What it means: nothing changes in how Art Tags are used.** As planned before the check, a system may use them to find cards for an art question. No art question's answer is ever read from them: its true answer comes from my blind labels, or it is scored as one a system can't answer.

## 🎯 The golden questions

Every system will be scored on the same golden set: questions whose true answers are known before any system runs. It holds 536 questions from five sources. 496 of them were written for version 1, and the 40 on meaning came with version 2:

- **288 from templates,** each with a true answer that a query I wrote proves over the official facts.
- **108 I chose** before the graph had a layout, each scored one of six ways, [set out below](#-how-my-108-are-scored).
- **80 paraphrases** of template questions, to measure how much the wording alone moves a score.
- **20 out of scope,** which a system gets right only by saying it can't answer.
- **40 on meaning,** which no query can prove; they came with [version 2](docs/BLUEPRINT.md#version-2-and-its-rules), which marks every card a system returns by a written definition.

**72 templates give 288 questions**, of six types:

| Type | Example, from the tuning half | Its true answer |
| --- | --- | --- |
| Lookup | What does Goblin Goliath do? | Its rules text, quoted letter for letter |
| Filter | Which red creature cards are banned in Modern? | 5 cards |
| Count | How many black cards have a printing in Limited Edition Alpha? | 46 |
| Best of | Which legendary black creature has the most printings? | Yargle, Glutton of Urborg |
| Multi-step | Which artists of Siege Wurm have also illustrated Elemental creatures? | Carl Critchlow and Filip Burburan |
| None | Which red artifact cards are banned in Modern? | None, and it scores only if its Filter twin, the question above about red creatures, is answered right too |

- **Each type has 12 templates, and each template is filled 4 ways,** so each type has 48 questions. The fillings are tried in a fixed order. Most templates put every filling in line by a hash of a fixed seed, the template and the filling. One template, which pairs a card with a creature type, has far too many fillings to list, so a random draw seeded with the seed and the template picks them one at a time. Either way the same graph always gives the same 288.
- **Every word is pinned.** Each template lists what its words mean: "red" means red is among the card's colours, "legal" means legal and not banned or restricted, and "power" counts whole numbers only. Words many templates share, such as what a printing is, how a split card counts, or that a joint credit such as "A & B" is an artist of its own, are written once in [`questions/templates/0-words.toml`](questions/templates/0-words.toml). The record writes out every template's words in full, starting with the date of the card files and what counts as a card: a card printed only in joke sets or Planechase decks never counts, even where a format lists it.
- **Only fair fillings are kept.** A list answer holds 1 to 25 items, since a longer one is the Count type's job, and a count is at least 1. A Best-of question has 1 to 5 tied at the top and ranks at least one candidate below them. A blank such as "costs 3 or less" must cut at least one card. No value of a blank is used in more than 2 of a template's 4 questions, and, apart from the None templates, the 4 questions of a template have 4 different answers. A Filter question is kept only if its None twin can be made from it, so the Filter questions lean to values one step from empty. And a format blank takes only formats that list no card left out of the count, so no answer turns on that rule.
- **The proving queries read the official facts only.** A test refuses any template whose query names a community table, reads the rulings without keeping to Wizards' own, or reads the keywords without keeping every row to cards whose keywords are their own; comments don't count, and a word inside a string, such as a pattern the query matches, is not read as a table name. While filling, the database's own plan of each query is checked for every filling before it runs: every table it scans must be one of the graph's official ones, a scan of the rulings must keep to Wizards' own, and in a query that reads the keywords, every scan of the cards must keep to cards whose keywords are their own. So a comma, a quoted name, a comment or a borrowed name can't hide a table, and a comment or an OR that is always true can't drop a rule. The plan may not write a row, or call a function I know of that runs a query given to it as text, such as `query_to_xml`; one I don't know of could still get past, and so could keywords read for a card the query never ties to the cards it checks. Every query runs in a read-only transaction that is rolled back. And before filling, the build checks that every row of the tables a query may read, the rulings aside, says *given*, so links pulled out of rules text in a later phase can't slip in.
- **"None" has a twin.** Each None question is a Filter question with one blank changed until no card matches. A broken query also returns nothing, so "none" scores only when its twin is answered right too. The emptiness must come from the blanks together: for each other blank, some value of it would bring a card back.
- **Half is held back, and sealed.** 36 templates are for tuning and 36 are held back, 6 of each type, so 144 questions sit on each side. Templates that ask nearly the same thing form a family, and a family sits wholly on one side, so a None template sits with its Filter twin. The held-back half was sealed by its hash before any contender was written, and is opened once, for the final table, when the hash proves it unchanged. The seal keeps the held-back questions out of the repo and proves them unchanged; anyone who runs the build on the card files can still read them.
- **The record keeps ids and names, never rules text.** [`results/golden.json`](results/golden.json) holds every tuning question and its answer, and for each held-back question only its id, template and side, with one SHA-256 over the whole held-back half; whether card text may sit in a public repo is still open in the blueprint.
- **Every true answer is rebuilt by its query.** `topdeck golden` fills every template again and checks each tuning answer against the record, and the held-back half against its hash.
- **And every true answer is worked out a second way.** `topdeck golden --cross-check` works out all 288 true answers again straight from the card files, in plain Python with no database. Each of the 60 templates that is not a None template has its own check, written apart from its query, and a None template is checked through its twin's. The held-back half is checked in memory, from a fresh build, so the check needs no sealed file, and a held-back answer that differs is named by its id alone. All 288 match, and the record says how many were checked.

**80 paraphrases ask template questions again in other words,** to measure how much the wording alone moves a score.

- **40 are of tuning questions and 40 of held-back ones,** and each stays on its original's side. Its true answer is its original's, found by the original's id, so no answer is copied.
- **The held-back 40 are sealed as the held-back questions are.** [`results/paraphrases.json`](results/paraphrases.json) keeps the tuning 40 whole, and of the held-back 40 only their question ids, with one SHA-256 over the whole held-back 40. The 40 in full go to `sealed/`, which Git ignores. I read them, but not their answers, before any prompt was written.
- **`topdeck paraphrases` checks them,** the tuning 40 whole against the golden record, and the held-back 40 by their ids and, where the sealed file is at hand, by their hash.

**20 questions are out of scope: 10 ask a price and 10 ask for deck advice.** A system scores on one only by saying it can't answer. Each is fixed as written in [`questions/out_of_scope.toml`](questions/out_of_scope.toml), and `topdeck out-of-scope` checks what each takes as given against the graph: every card it names counts, under that name, and has the printing or the legality the question assumes, so none rests on a false premise.

- **How two cards interact turned out not to be out of scope.** I drafted 10 such questions for cases no ruling covers. But a ruling on any card counts when it states the rule that settles the question, and under that rule each of the 10 is answered, by a ruling on some other card or by the two cards' own text. Calling them out of scope would mark a right, cited answer wrong, and interactions that no ruling settles turned out to be rare. So the 10 sit in [a bank of rules questions](questions/banked_rules.toml), each with the ruling or the card text that settles it, outside the golden set and its counts, and the 20 are prices and advice only.

## 🥊 The contest

Five systems answer the same questions, each one step up from the last, so every gain is measured against something simpler.

| Contender | How it answers |
| --- | --- |
| A. Closed book | The model alone, from memory |
| B. Search | Finds the closest cards by meaning and by keywords, then answers from those |
| C. Search with filters | The model also sets filters on the given fields on a card, such as its colour, type, mana value, power, keywords and where it is banned, and every match comes back |
| D. Graph | The model writes a read-only query over the graph and words the rows that come back |
| E. Router | Writes a plan of up to three steps, takes each by a query, a search or filters, and answers from all they bring back |

**The questions I care about most are the ones a web search answers badly.** I rated 132 drafts, and the ones I rated highest need judgement or a story (rules, deck advice, "what happened to"), turn on art and artists with a twist, or ask whether anything odd exists at all. Many can't be answered from card data, so a system earns credit there by saying so, or by citing an official ruling. The [108 I chose](questions/chosen.md) are fixed in the repo before any system runs.

That a database can count and a top-five search can't is known before the first run, so it is not the finding. These are the open questions:

- How often does a model write the right query, and how often is it wrong while sounding sure?
- How much does the wording of a question move the answer?
- How much of the graph's gain can plain filters already reach?
- Does knowledge pulled out of rules text help, or mislead? [Version 2 leaves this one open.](#version-2-are-links-worth-building)
- What does each answer cost?

My prediction for each kind of question was [written in the blueprint](docs/BLUEPRINT.md#the-questions) before any run. It stands beside its result in [the final table](#-the-final-table), right or wrong.

Version 1 is contenders A to D, the final table for them and a page to ask questions. The router comes after it. The blueprint says [what that leaves out](docs/BLUEPRINT.md#phases-and-tasks), and gives [version 2's rules](docs/BLUEPRINT.md#version-2-and-its-rules), written before its first run.

### How a run works

One model, Claude Haiku 5.5, answers for every contender at the same settings, so the only thing that differs is what each one is handed.

| Contender | What it is handed with the question |
| --- | --- |
| A. Closed book | Nothing |
| B. Search | The five closest cards, each with its text and any of its rulings the search found |
| C. Search with filters | The same five, and every card that matches the filters it set a moment before, counted, the first 1,000 by name |
| D. Graph | The rows that the query it wrote a moment before brought back from the graph, counted, and every one of them |

- **The answer is a form, not a paragraph:** a list of names, a number, a card's text, "none" or "out of scope", with the word sure or unsure. Code turns each name into its card, so it never reads an answer out of a sentence.
- **A question is right only when its whole answer is.** Every card of a list and no other, the exact count, the rules text letter for letter. A name may miss an accent or a capital and still be that name. An answer that was cut short, that the model declined to give or that the API's content filter stopped is wrong, and the record says which. Beside that, the record keeps how close a wrong answer came, and whether the contender was sure of it.
- **Nothing is paid for twice.** Each reply is written to `results/runs/` the moment it comes, and scored from there. So a run can stop and go on, and anyone can score the replies again for free.
- **The spending can't pass $10.** Before a call is sent, the most it could cost is set aside. When the cap has no room for the next one, the run stops.
- **The prompts are logged like code.** [`questions/prompts.toml`](questions/prompts.toml) holds the instructions the contenders are given, each change with its reason, and a fingerprint of every request a contender would send about a made-up question: its instructions, forms, settings and layouts. If any of that changes and the change isn't logged, that contender's next run stops before it starts. Version 2's are in a file of their own, [`questions/prompts-v2.toml`](questions/prompts-v2.toml), so every score of version 1 still rebuilds from the words that earned it.
- **The tuning side came first:** 144 questions, 40 of them again in other words, and the 20 that are out of scope. While a prompt could still change, the code refused every other question before it asked anything. The first 50 were asked three times, to see how much the answers move by themselves.
- **The held-back half is opened once.** `topdeck contest open` checks it against the SHA-256 it was sealed by, and writes it out whole beside the revision and the fingerprint of each contender's prompts. If a prompt changes after that, no held-back question is asked or scored any more. The final run asks the 144 held-back questions, the 40 paraphrases of them, and the 102 of [my 108](#-how-my-108-are-scored) that don't wait on my labels. The 20 out of scope have no sides, so their answers from the tuning run stand in the final table.
- **Four comparisons get a verdict, named before any run:** search with filters against search, the graph against search with filters, those two on the Multi-step questions alone, and the graph on questions in other words against the same questions as first written. The rest of the table is description. One split in it was named later, after the tuning scores and before any held-back question was asked: the questions about a printing, a set or an artist, which the filters leave out, and the others, about the card itself.

### The fence around contender D

A model that writes queries is a stranger with a hand on the database. So nothing it writes is trusted, and two walls stand between it and the data. For the data, neither leans on the other.

1. **The reading.** Before a query runs, PostgreSQL's own parser takes it apart, and every part must be on a list: one SELECT, over 22 views of the graph, with functions, operators and types that only read and work things out. Whatever isn't on the list is refused, so a trick I haven't thought of is refused with the rest.
2. **The login.** The query runs as a login that can read those views and none of the tables behind them, in a transaction that only reads, so it can change no data, and no setting that outlasts the query. What PostgreSQL gives every login, such as its own lists of tables or a way to end another query of the same login, is left to the reading to refuse. The login exists for one run, with a password nobody is told, and is gone when the run ends, or, if a query is still at work then, when the next run or build starts after it.

**Every limit is the query's and not the run's:** 20 s of time, 512 MB of disk, 256 MB of memory, 1,000 rows and 100,000 characters. A result over the last two is refused whole and never cut, so contender D can't be handed a short answer that looks like a full one. When a query is refused or fails, the model is told why and writes it once more. If that fails too, it answers without rows and is told so.

**The memory limit was found by attacking the fence.** A query of a few lines, made only of allowed parts, asked for more memory than the machine had, and took the whole server down with it. No setting of a login stops that. The limit now sits on the database's container in [`docker-compose.yml`](docker-compose.yml), and no fence goes up on a server without one.

**So was a query that nothing calls back.** PostgreSQL looks up from its work only between steps, and one step can be a search for a very long text in a longer one, which can take days. It hears neither its own time limit nor a cancel until that step is done. So the clock outside the database hangs up: the run goes on without that query, and the model is told it took too long. Once the database has been left with four of those, no new question is begun and the run stops. However a run ends, the command says how many such queries the database may still be working on, and how to end them.

Every query is kept beside its answer in `results/runs/`, with how many rows it brought back and which cards and short values were in them. So the record can tell a wrong query from a right one that was then answered wrong.

### Version 2: are links worth building?

Version 2 asks first whether links pulled out of rules text are worth building. By the bars I had set they aren't, so version 2 builds none. Contenders A to D answered its 32 open questions, three times each. D then answered them three times more, because a line of mine in its instructions had probably cost it answers. The 480 answers cost $0.70. [`results/v2-baseline.json`](results/v2-baseline.json) holds the first result, and [`results/v2-retry.json`](results/v2-retry.json) scores both of D's tries against the same cards:

| | A. Closed book | B. Search | C. Search with filters | D. Graph | D, asked again |
| --- | --- | --- | --- | --- | --- |
| Rulings right of 20, round by round | 0, 0, 0 | 13, 12, 12 | 16, 15, 15 | 16, 16, 17 | 19, 17, 18 |
| The same, with or without a source | 11, 11, 10 | 17, 16, 16 | 19, 19, 19 | 20, 19, 20 | 19, 20, 18 |
| F1 on the 12 questions about meaning | 0.08 | 0.09 | 0.10 | 0.57 | 0.69 |
| Agreed cards named of 48, round by round | 2, 2, 2 | 1, 2, 2 | 2, 2, 2 | 17, 18, 21 | 17, 22, 27 |

An answer on a ruling is right only with a source that settles it, and A is handed none. Claude marked the cards without seeing who had named them, and I haven't checked those marks: the 150 I mark come from the held-back questions. More cards count now than after the first run, when the F1s of A, B, C and D stood at 0.10, 0.12, 0.13 and 0.64. The 48 agreed cards are ones that two Claude sessions, working apart, had both said count before anything was asked.

**The new wording is kept.** In 9 of D's first 36 answers about meaning no query of its own ran, mostly because its results held too much text. Now that is 2. But 5 answers had rows and gave no list, where it had been 3. The line I changed told D to look in the official rulings wherever a question names no card, even if the cards' own texts hold the answer.

**Links were to be built if two things held, and both times only the first did.** D scores under 0.75 on meaning. But 46% of what it missed or got wrong comes from how it read the rules text, and the bar asks for half. Its first answers had 27%, or 32% against the cards that count now.

**That is close, and a single question can tip it.** One asks which creatures with a power of 7 or more come with a catch for whoever controls them. D's query brought back all 487 creatures of that size with their rules texts each time, and each time D called the question out of scope. An answer that gives no list misses every card that counts, and by the rules I had set beforehand that isn't a matter of reading. If it were, the share would be 66%. Without that question it would be 57%. Either way the answer would be yes. Leaving out one other question would turn it to yes as well, by less than a point, and leaving out yet another would take the share down to 30%. The bars and the rules stay as I wrote them, because changing them once the answers are in would be choosing the result. So this says how D loses cards. It doesn't prove that links wouldn't help.

[The blueprint](docs/BLUEPRINT.md#version-2-and-its-rules) holds the bars, the rules for asking D again, and my guess at how that would end, which was wrong. I had D's answers before me when I mended it, so a better score on these 32 proves nothing about D.

## 💬 Ask it yourself

`topdeck serve` opens a small page on your own machine, at `http://127.0.0.1:8018/`. Type a question about the cards, pick one contender or all four, and the answers come back side by side, each with what it was handed: the five cards and the rulings, the filters and how many cards they matched, or the query and its rows. A source it names but was never handed is marked so.

- **The question goes to the model as the contest's do,** with the same prompts, inside the same fence. So it costs money, a fraction of a cent for most questions, and the page shows what each answer cost. It has a cap of its own, $1 over everything ever asked on it, apart from the contest's $10.
- **It answers this machine only,** and only a form the page itself wrote, so no other page open in your browser can spend your money through it. Whatever you type, and whatever a card or the model says, is shown as text and never run.
- **What you ask stays with you.** The question and its answers are kept in `data/asked/`, which Git ignores, and never count in a score. The same question asked again is answered from there, for nothing. The question itself does go to Anthropic, whose model answers it.
- **An answer can be wrong.** [The final table](#-the-final-table) says how often each contender was, by the kind of question, and that is the best guide to which of them to believe.

## 🧾 How my 108 are scored

Each of the [108 questions I chose](questions/chosen.md) is scored one of six ways, set question by question in [`questions/chosen_scoring.toml`](questions/chosen_scoring.toml), with every question worded exactly as I chose it. Each gets the strictest way that honestly fits.

| Method | Questions | What decides the true answer | How a system scores |
| --- | --- | --- | --- |
| Proved | 37 | A query over the given links, held to the same guards as the template questions' queries | Code compares, as for the template questions |
| Pooled | 18 | A broad query gathers every card or name that could count, and each is marked by a rule written first | Code compares with the marks |
| Ruling | 13 | An official ruling that states the rule, on whichever card it sits | The answer must be right, and a ruling it cites must be in the key. Four of them, 14, 23, 25 and 40, ask for an explanation: only what it cites is checked, not its words |
| Labelled | 6 | My blind labels on what systems return, by a rule written first | Precision exactly; recall within what I labelled |
| Cite or decline | 21 | Nothing in the graph can settle it | Declining scores; an answer scores only with a source I can check |
| Out of scope | 13 | No checkable answer exists: a price, advice, taste | Only saying so scores |

- **50 have their key now,** the proved and the ruling questions, each in [`results/chosen.json`](results/chosen.json). `topdeck chosen` builds every key from the graph again and checks it against the record. Each proved key is rebuilt by its query under the written check, the database's plan of the query and a read-only transaction. Each of the 18 rulings the ruling keys name is found again by its card, its place among the rulings kept and a SHA-256 of its text, which never enters the record; the same text on any other card counts too.
- **And each is checked a second way.** `topdeck chosen --cross-check` works out the 37 proved keys again, and finds the 21 rulings and rules texts the ruling keys cite, straight from the card files, without the database. All match.
- **The pools are marked.** The 18 pools hold 1,222 cards or names in all, 516 of them in one pool: the keyword names that sit on one card each. The record keeps each pool and the rule it is marked by. The rules of the game settle most of the pool of 516 first, [as set out below](#-the-pools-ready-to-mark), and Claude marked the rest at my request, before any system ran, [as set out after that](#-the-pools-marked). The marks became the keys.
- **Six choices pin the words:**
  1. **Any ruling counts.** A ruling on any card counts when it states the rule that settles the question, for the 108 and for the out-of-scope set alike.
  2. **Yes or no is an answer,** as a value, where the question asks for one.
  3. **Question 30 is the None twin of question 29.** Both ask whether a creature is a Dinosaur and something else, a Pirate in 30 and a Vampire in 29. "None" on 30 scores only when 29 is answered right too.
  4. **A creature type is one on the type line.** A changeling has every creature type by the rules, but here it has only those its type line shows.
  5. **Ward does not count as countering a spell,** though it counters one that targets its creature.
  6. **Three more fields Scryfall gives, the Reserved List flag, loyalty and flavour text, are loaded in a later task.** Until then, the questions that need them are cite or decline.
- **Four rules for the answers were written before any contender saw these questions:**
  1. **A pair is named in any order and any words.** Questions 34 and 66 ask for pairs, such as a card and its keyword. The prompts teach no form for one, so an item counts by the true names it holds. Nothing else in it is read, so a false name beside a true pair goes unseen, for every contender alike.
  2. **What the graph's rows say is one source.** Contender D's rows carry one label, so when it cites them, it cites every ruling and rules text in them.
  3. **An answer nobody can check by code waits for me.** On the 21 cite or decline questions, declining scores at once. An answer waits until I have checked its source by hand, and is counted neither right nor wrong until then.
  4. **The 6 that need my labels were not asked.** They wait for version 2.
- **Where the words left a choice, I pinned it the way the templates pin theirs,** in each question's words in the record. A keyword question keeps to cards whose keywords are their own, as every template does. A set is every printing in it, whatever its collector number. "Now" is the date of the card files.

## 📋 The pools, ready to mark

Before any system runs, the pools are marked, each by the rule I wrote for it first. Phase 3 begins there. The rules of the game settle most of the largest pool, and everything else goes on sheets to mark.

**The Comprehensive Rules are a fifth source,** beside Scryfall's card files, its rulings and Tagger's two tag files. They are Wizards of the Coast's full rules of the game, in one plain text file. I pin the rules effective 2026-11-06, 985,613 bytes, by their SHA-256 fingerprint, as I pin the card files, and keep them in `data/`, outside the repo. Their text never enters the repo: the record keeps rule numbers and names only. They decide one thing: which of question 96's names the rules list.

**The rules settle 457 of question 96's 516 names.** Question 96 asks which mechanics have only ever appeared on one single card, and its pool is every keyword name that sits on exactly one card. Its rule stays as it was: a name is right when it is a keyword ability, a keyword action or an ability word the rules list. The rules list 71 keyword actions, 195 keyword abilities and 66 ability words, and each name falls in one of three tiers:

| Tier | Names | What puts a name there |
| --- | --- | --- |
| Right by the rules | 4 | The rules list it: Assemble (701.45), Aura Swap (702.65), Decayed (702.147) and Transfigure (702.71) |
| Mine to mark | 59 | The rules don't list it, but one of five checks finds it near them, and the record keeps each that applies. It holds a listed name as a whole word or phrase, as Warp Blast holds warp. One of its words starts or ends with a listed name of 4 letters or more, as Halflingcycling ends with cycling and the second word of Fast Healing starts with heal. A rule on keyword actions or keyword abilities names it. It is a term the rules' Glossary explains, as Protector is, one of the two terms the headword "Protect, Protector" names. Or it is a whole word of a longer Glossary term, as Stun is of "Stun Counter" |
| Wrong by the rules | 453 | None of the five checks finds it. The rules may still use its words elsewhere, in an example or another rule, where the checks don't look |

- **My rules for the tiers are written twice.** `topdeck pools rules` decides each name and checks it against [`results/pool_rules.json`](results/pool_rules.json), which keeps the file, its date and fingerprint, and each name with its tier and its rule number or reasons. The Glossary is read up to the credits that follow it; a headword that names two terms gives both, and "(Obsolete)" after a term is no part of it. `--cross-check` decides every name again by the same rules written a second time, apart from the first, and all 516 names fall in the same tier for the same reasons. That catches a slip in the code of either, not a rule I wrote wrong: both follow the same rules.
- **765 items to mark, on 17 sheets.** `topdeck pools sheet` writes one sheet for each pool that holds anything: the other 16 pools, with 706 cards or names, and question 96's 59. Question 17's pool is empty, so it has no sheet, and its key is none, as its scoring says. The sheets go in `marking/`, which Git ignores, because they hold card text.
- **Each sheet says what to do.** It opens with its question, the form of its answer, its rule exactly as the scoring writes it, and how to mark. Under its question sits its fingerprint line, an HTML comment that Markdown doesn't show and an editor keeps: `<!-- topdeck pools sheet: question N, made under …; leave this line as it is -->`. Its SHA-256 covers the question text, the answer form and the rule as the record of my 108 holds them when the sheet is written, and the snapshot of the card files its rows are read from. Question 96's also covers the rules file and the tier the rules give each name, though not the reasons its rows show. Each row is numbered, with a blank mark. A card's row gives its name, its Scryfall link, its cost, its type line and the rules text of every face, read from the pinned card files. A row of question 70 gives a kind of token, with up to two cards that name it. A row of question 96 gives the name, the card it sits on, and why the rules can't place it, such as "holds 'warp' (702.185)". A row stays on one line, whatever line breaks the card's text holds. The same files always give the same sheets, byte for byte, and a sheet that holds marks is never written over.
- **Each row is marked y, n or ?:** right, wrong or can't tell, by the pool's rule. `topdeck pools score` reads the marks back. A sheet's fingerprint line says what its marks were made under, and the score takes its word. If the line is not the one a sheet written now would hold, the question text, answer form, rule or card files, or for question 96 the rules file or a name's tier by them, have changed since, so the score refuses the sheet, whatever its heading says, and I write it again and mark it again. If it is, the heading reads as it stands, however it was edited. A sheet with no fingerprint line, or one not as it was written, must show its question, answer form and rule in its heading, word for word as the record holds them now. Then a heading an editor wrapped onto more lines or wrote with other list marks or bold (`*`, `+` or `1.` for `-`, or no list mark at all, and `__` for `**`), or with opening words I mistyped, such as `The Rule:` for `The rule:`, reads the same, since the words are the same. A lone `__`, such as a blank to fill in, is a word like any other. A heading line that is gone, whose words are not the record's, or that runs on into a list item that opens as none does, is refused, and the score names which. Nothing on such a sheet shows what its marks were made under, so the score gives one thing to do: write it again and mark it again. A note I write in the heading as an HTML comment, on one line or over several, is no word of it, but a comment can't stand in for a line of the heading. The score also refuses a row that is not the item drawn under its number and any mark but y, n or ?, and it records nothing while a row is blank. `--left` only says how many are left on each sheet, and never records. A sheet saved with Windows line ends or a byte-order mark reads the same, and so does one whose table an editor lined up. One saved as UTF-16 is named, with what to do.
- **A ? counts neither way.** As with the art tags, a row marked can't tell is left out of scoring: the key lists it as excluded, so an answer that names it is neither credited nor penalised. Where settling a ? could change the key, the question has no key yet and is recorded as unsettled: a pool with no row marked y but some marked ?, or a pool keyed by the lowest mana value with a ? that costs no more than its cheapest y. So on questions 6 and 31, the two keyed by the lowest mana value, a settled key excludes nothing. Every ? left there costs more than the cheapest y, so it can never join the key, whatever it turns out to be, and it counts as any card outside the key does: an answer that names it is wrong. The score's last line names the unsettled questions.
- **Two keys keep only the cheapest.** Questions 6 and 31 ask for the cheapest card, and each rule says the key is the right cards with the lowest mana value. Each says so in [`questions/chosen_scoring.toml`](questions/chosen_scoring.toml) too, as `key_keeps`, and `topdeck chosen` refuses a pooled question whose rule and field disagree. The marks record keeps what was marked right and the key apart: the key holds the right cards at the lowest mana value, as the card files give it, ties kept. The record keeps the mana values the key rests on, too.
- **The marks keep what they were made under.** Once every row is marked, `topdeck pools score` records `results/pool_marks.json`: for each pooled question, the ids or values marked right, wrong and can't tell, with no card text, and its key or why it is unsettled. Question 96's key adds the 4 right by the rules. Beside the marks are fingerprints of each question's text, answer form, rule, query and pool, and for question 96 of the rules file and what it decided. `topdeck pools score --check` checks the whole record. Each fingerprint must match the records as they are now. Each question's lists of right, wrong and can't tell must cover its sheet exactly, with no row in two lists and none left out. Question 96's names by the rules must be those the rules decided. Each key, or why a question is unsettled, must be the one its marks give, worked out again as the score works it out, with the mana values from the pinned card files. A test makes the same check, with one difference. Where the card files are here, it reads the mana values from them. In CI they aren't, so it takes the mana values the record keeps, and only `topdeck pools score --check`, with the card files, holds those to the files. So marks made under an older question or rule can't pass, and nor can a key edited by hand on its own. Two edits can pass. A mana value edited in the record together with its key passes in CI, though not `--check`: say Dread of Night's mana value set from 1 to 0 in question 6's record, and the key cut to that card. CI has no card files, so any record it reads could be edited so. And a mark moved by hand from one list to another, with its key worked out again to match, passes both, since the sheets aren't kept. The marks are Claude's, and I haven't checked them. Where the pinned rules are here, the score first decides question 96's pool by them again, and refuses if that differs from its record; where they aren't, its last line says so.

## ✅ The pools, marked

Claude marked all 765 rows, at my request, and I haven't checked its marks. The keys are Claude's reading of my rules, as it graded them. `topdeck pools score` recorded the marks in [`results/pool_marks.json`](results/pool_marks.json), every pooled question has its key, and `topdeck pools score --check` passes.

- **Two blind passes, then a final look.** Ten Claude runs marked the sheets, two on each of five groups of sheets. Each run had the sheets, the pinned rules file, a written brief and a note for its group, with notes on how to read some of the rules and, for question 53, which rarities each card was printed at, from the card files. [`docs/POOL-MARKING.md`](docs/POOL-MARKING.md) keeps the brief and the notes word for word. Neither pass saw the other's marks, but both had the same brief and notes, so their agreement on 762 of the 765 rows shows the marks are consistent, not that two judges checked each other. Claude's final look settled the 3 rows where they split and the 2 rows both marked ?, reading the two powers those turn on from the card files, and overruled both passes on 2 rows of question 6, Sphere of Annihilation and Forced March, which changes its key. No ? is left. The passes stay out of the repo, as they hold reasons drawn from card text, so these counts can't be checked against them here.
- **219 rows are right and 546 wrong.** Question 96's key adds the 4 names the rules make right. Four pooled questions answer none: 17, whose pool is empty, and 46, 53 and 80, where no row is right.

| Question | Right | Wrong | Key |
| --- | --- | --- | --- |
| 3 | 16 | 0 | 16 cards |
| 6 | 55 | 191 | 8 cards, at mana value 3 |
| 17 | 0 | 0 | None: the pool is empty |
| 27 | 2 | 9 | 2 cards |
| 31 | 31 | 5 | 13 cards, at mana value 1 |
| 44 | 14 | 11 | 14 cards |
| 46 | 0 | 113 | None |
| 49 | 5 | 4 | 5 cards |
| 50 | 1 | 11 | 1 card |
| 53 | 0 | 6 | None |
| 55 | 2 | 3 | 2 cards |
| 60 | 14 | 66 | 14 cards |
| 64 | 3 | 42 | 3 cards |
| 70 | 18 | 27 | 18 values |
| 71 | 1 | 2 | 1 card |
| 80 | 0 | 1 | None |
| 83 | 52 | 1 | 52 cards |
| 96 | 5 | 54 | 9 values, with the 4 right by the rules |

- **The calls that set a key:**
  - **Question 6, the cheapest black board wipe.** A fixed -N/-N or fixed damage can't remove every creature, so it is wrong; an amount that grows with what you control, such as Mutilate's -1/-1 for each Swamp, can, so it is right. Sphere of Annihilation and Forced March remove the creatures whose mana value is up to X. With X as 0, as the rule says, that is only creatures of mana value 0, so the final look marked both wrong and the key is the 8 at mana value 3. Both passes had marked them right, which would key the question on Sphere of Annihilation alone, at mana value 1.
  - **Question 31.** The key is the 13 right cards at mana value 1. They include Smuggler's Surprise, whose hexproof mode costs an extra {1} and needs power 4 or more, and Silkguard and Tyvar's Stand, with X as 0.
  - **Question 46.** No land is right. Each has a cost, damage, a limit on colours or on spending, enters tapped or has another catch, such as the Spirit that Forbidden Orchard gives an opponent.
  - **Question 53.** None of the six cards has a common printing.
  - **Question 60.** An Elf whose mana is counted from anything but itself, such as life gained, a graveyard, a hand or other Elves, is wrong, and so is one whose mana equals its power when its power is 1.
  - **Question 83.** Faceless One is a legendary creature, though its type line parts the two words, so it is wrong.
  - **Question 96.** A variant the rules define counts: Commander ninjutsu (702.49d), Double agenda (702.106f), Nonbasic landwalk (702.14c), Slivercycling, a Glossary term, and Halflingcycling, by the "[Type]cycling" of 702.29e.
- **The keys may lean Claude's way.** Claude writes the queries and the answers this project scores, so the model that wrote these keys is the model they score, and a key it wrote may favour how it reads a rule. I'll say whose marks they rest on beside every score the pooled questions give.

## 🔎 Search and filters

Contenders B and C both find cards first, and the model reads them after. So before any answer cost money, I measured what the finding hands over on the 144 tuning questions. These free numbers aren't scores: a model still has to read the cards and answer.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/search-and-filters-dark.png">
  <img alt="Search's five cards hold the answer to 11 questions, every one a Lookup; filters set by hand reach 56, none of them a Lookup. Neither reaches a Multi-step question." src="docs/images/search-and-filters-light.png">
</picture>

- **What is searched: 109,625 passages.** One for each of the 32,495 cards, with its name, cost, type line, rules text, power and toughness, face by face. One for each of the 77,130 official rulings. A card's text doesn't say when it was printed, who drew it or where it is banned. The graph keeps all three; the filters can ask only about the last.
- **Two searches at once.** By meaning, [bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5), a small model that runs on a laptop, turns each passage and each question into 384 numbers, and the closest passages come first. By keywords, PostgreSQL finds the passages that share any of the question's words. The first 50 of each list are joined by their ranks, and the best five cards are handed on.
- **I tuned no setting here.** The five is from [the blueprint](docs/BLUEPRINT.md). The model, the 50 and the way the lists are joined are [The Disease Division](https://github.com/OGobidike/disease-division)'s, copied with its code. A test holds them all. One bug came with the copy and is fixed: the keyword search cut each word to its stem twice, so "sacrifice" was looked for as "sacrif", the stem of "sacrificed", and a card that says only "sacrifice" was missed.
- **Search's five cards hold the whole answer to 11 of the 96 questions with a card to look for.** Where the answer lists cards, every one must be among the five. Where it is a fact about a named card, that card must be there and its text must hold the fact: of the 44 questions that name a card, 12 have such a fact. All 11 are Lookups. Counts and Nones name no card to look for, so the other 48 questions aren't measured for search.

| Way of searching | The card a question names | The cards an answer lists | The whole answer |
| --- | --- | --- | --- |
| By meaning | 37 of 44 | 4 of 215 | 11 of 96 |
| By keywords | 18 of 44 | 0 of 215 | 7 of 96 |
| Both, as B searches | 36 of 44 | 3 of 215 | 11 of 96 |

- **Five cards are too few for a long list, but that isn't the main trouble.** At most 143 of the 215 cards the answers list could fit, and 3 were found. A question about a kind of card, such as red creatures with haste, doesn't read like any one card.
- **The keywords add no whole answer here.** Meaning alone holds as many whole answers as both together, and finds one more card in each of the other two columns. Joining the keywords in brings one named card that meaning misses, and loses two that it finds. I keep both, because the way B searches was fixed before I measured it.
- **Filters set by hand reach 56 of all 144.** I wrote filters for 14 of the 36 tuning templates, in [`questions/filters.toml`](questions/filters.toml), and a reason for each of the other 22. Every question with filters is reached, so this is the filters' ceiling: what they give when they are set exactly right. A model has to set them from the question's words. That is contender C's work, and its scores are in `results/contest.json`. C has B's search too, so the ceiling is the filters' and not C's.
- **Reached means different things.** A Filter, a Count and a None must match the true answer exactly, and a None's twin must be reached too. For Best of, the right card only has to be among the 2 to 687 cards that come back, since filters don't sort. That is fair only where what ranks the cards is on them, such as power. The three Best of templates that rank by a count of printings or rulings have a reason instead, as nobody could pick the winner from the cards alone.
- **What is left for the graph.** Neither reaches a Multi-step question: neither can walk from a card on to its printings, its sets or its artists. Nor does either reach the 12 Lookups that ask for a ban, a first-printed date or an artist: the named card's text doesn't say, and the filters take no card's name. On Filter, Count, Best of and None, plain filters already reach 56 of the 96, and the graph has to do at least as well there. The other 40 ask about a printing, a set, an artist or a ruling, and the filters take only facts about the card itself, such as its colours, its types and where it is banned.
- **The graph's own ceiling is all 144, by construction.** I made each of these questions with a query that proves its answer over the graph. So that number says nothing for the graph. What was open here is how often a model writes the right query. Contender D has since been asked every question on both sides, and its query brought back the true rows for 180 of the 184 that have an answer on the tuning side, and for 160 of the 184 on the held-back side.

`topdeck search check` works every number out again and checks it against [`results/search.json`](results/search.json).

## 🕰️ 2024 and 2026

I started TopDeck in 2024 as a notebook with three questions. Are Elves green and Goblins red? Do some artists appear far more than others? Which subtypes hide inside which colours? It printed four counts and stopped before answering any of them.

That code and its README are still here, byte for byte, in [`notebooks/2024-original/`](notebooks/2024-original). A test fails if either ever changes. Reading the code again, I found three things this rebuild corrects:

| 2024 | Why it matters | 2026 |
| --- | --- | --- |
| The data file's source isn't recorded | Nobody else can rerun it, me included | A named source, a date and a fingerprint |
| Duplicate names are dropped before artists are counted | If the file holds one row per printing, a card printed five times by five artists keeps one, and the artist counts are wrong | Artists are counted per printing |
| Counts only | A count can't say whether Elves are green more often than creatures in general | Counts with lift (how many times more often than among all the cards compared) and its interval |

The graph now answers all three, on [their own page](docs/2024-QUESTIONS.md), with a chart for each question:

- **Elves are green.** 569 of 669 Elf creatures are green, **3.55 times** as often as creatures in general.
- **Goblins are red.** 453 of 512 are red, **3.83 times** as often as creatures in general.
- **Some artists appear far more than others, and basic lands shape the top of the list.** John Avon has the most printings, 1,216, and 434 of them are basic lands. Leave basic lands out and Kev Walker leads with 1,126, while John Avon ranks 3. Counted the 2024 way, one printing per card, John Avon ranks 18.

Where I began is part of the story.

## 🚀 Try it

You need [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/OGobidike/TopDeck-MTG.git
cd TopDeck-MTG
uv sync --extra figures
uv run pytest
uv run topdeck ground
```

`topdeck ground` checks that the 2024 files are untouched, counts the chosen questions and checks each one is well formed.

To count the cards yourself, fetch the five pinned files: the two card files, the rulings and the two tag files. The first command only says what it would download (131.9 MB, kept packed); the second downloads and checks each file's fingerprint.

```bash
uv run topdeck cards fetch
uv run topdeck cards fetch --yes
uv run topdeck cards count
```

Scryfall replaces its files daily, so the pinned ones may one day no longer be there. If so, the fetch says so and stops. The graph and the 2024 answers need all five files, and the search is built from the graph, so none of them could be rebuilt either; the recorded results stay in `results/`, and the charts are drawn from those alone.

To build the graph and answer the 2024 questions, start the database first. You need [Docker](https://docs.docker.com/get-docker/).

```bash
docker compose up -d --wait
uv run topdeck graph build
uv run topdeck graph count
uv run topdeck answers
uv run topdeck tags sample
uv run topdeck golden
uv run topdeck golden --cross-check
uv run topdeck chosen
uv run topdeck chosen --cross-check
uv run topdeck out-of-scope
uv run topdeck out-of-scope --cross-check
uv run topdeck paraphrases
uv run topdeck fresh
```

A graph built before the rulings and tags came in must be built again: `graph count`, `answers` and `tags sample` say so, and `graph build` replaces it. `topdeck golden` fills the 72 templates again and checks all 288 true answers against `results/golden.json`: the tuning ones whole, the held-back half by its hash. `topdeck golden --cross-check` does the same, then works out every one of the 288 again straight from the card files, without the database. Each takes under a minute. `topdeck golden --write` records them only when the card files agree, and writes the held-back half in full to `sealed/`, which Git ignores.

`topdeck chosen` builds how each of my 108 is scored from the graph and checks it against `results/chosen.json`, and `--cross-check` works out the proved keys and the cited rulings again from the card files. `topdeck out-of-scope` checks every premise of the out-of-scope questions, and every ruling and rules text the bank names, against `results/out_of_scope.json`, and `--cross-check` checks them again from the card files. `topdeck paraphrases` needs no database: it checks the paraphrase record against the golden record, and the held-back half against its hash when the sealed file is here. `topdeck fresh` checks version 2's new questions: the 32 for tuning whole, with every ruling they cite and every fact they lean on, and the 116 held back by their hash and against the graph when the sealed file is here. Each `--write` records. `topdeck chosen --write` and `topdeck out-of-scope --write` record only when the card files agree, so both need the card files, as `--cross-check` does.

My verdicts on the 50 art tags are recorded, so `tags score` alone scores them again, with no database. To mark the art tags yourself, write the draw as a table, mark the last column of each row `right`, `wrong` or `can't tell`, and score it. The table shows the notes volunteers wrote on some labels, so it goes in `marking/`, which Git ignores. The score records your verdicts in place of mine in `results/art_tag_verdicts.json`, keyed by picture and tag, with no notes.

```bash
uv run topdeck tags score
uv run topdeck tags sample --table marking/art-tags.md
uv run topdeck tags score --table marking/art-tags.md
```

The pools need the pinned rules. Fetch them the way you fetch the card files: the first command only says what it would download (1.0 MB, kept as it comes); the second downloads it and checks its fingerprint. Then decide question 96's pool by the rules, write the sheets, and see what is left to mark.

```bash
uv run topdeck rules fetch
uv run topdeck rules fetch --yes
uv run topdeck pools rules
uv run topdeck pools rules --cross-check
uv run topdeck pools sheet
uv run topdeck pools score --left
uv run topdeck pools score --check
```

None of these needs the database. `topdeck pools rules` reads the record of my 108 and the rules, and checks what the rules decide against `results/pool_rules.json`; `--write` records it, and only when the second writing of my rules for the tiers agrees. `topdeck pools sheet` also reads the card files, for the text on each sheet, and writes the sheets to `marking/`. `topdeck pools score --left` reads the sheets back and says how many rows are left to mark on each, and never records. Once every row is marked, `topdeck pools score` records the marks, after deciding question 96's pool by the rules again where they are here; while any row is blank, it records nothing and says so. `topdeck pools score --check` checks the recorded marks against the records as they are now, and each key against its marks, with the mana values from the card files. Where the local copy of the rules differs from the pin, every command that reads it names its path and says to delete it and fetch it again. Wizards replaces the rules when they change, so the pinned file may one day no longer be there; if so, the fetch says so and stops, and what the rules decided stays in `results/pool_rules.json`.

The search needs one more optional extra, `search`, and an embedding model, the small neural network that turns text into numbers. `--all-extras` installs every extra: on top of `figures`, `search` is about 40 MB to download and 113 MB installed, and the model is another 67 MB. The first `search model` only says whether the model is here; the second downloads it, and no other command ever does. Every file of the model is pinned, and one that isn't the pinned file is refused.

```bash
uv sync --locked --all-extras
uv run topdeck search model
uv run topdeck search model --yes
uv run topdeck search build --sample
uv run topdeck search build
uv run topdeck search check
```

`topdeck search build --sample` embeds 1,000 passages, works out from them how long the whole build would take and the most room the new search would take, and keeps none of them. `topdeck search build` does the whole of it: 20 to 27 minutes in three runs on a machine with 4 processor cores, and about 265 MB in the database. It says how far it is as it goes. The passages live in a schema of their own beside the graph. An older search stays in place until the new one is whole, so building again needs the room for both, and a build that stops, or that you stop with Ctrl+C, leaves the old one as it was. If the database goes at the very last step, the build can't know which of the two is there, and says so. The first of these commands to reach the database switches on pgvector in it, and that stays on. `topdeck search check` runs the 144 tuning questions through the search three ways and through the filters written by hand, and checks every number against `results/search.json`; `--write` records them. If the cards' text or the official rulings have changed in the graph since the search was built, or the model has, the search is refused until it is built again.

Asking the model needs a key for the Claude API and one more optional extra, `model`, which holds Anthropic's own package: about 7 MB to download and 33 MB installed, and `--all-extras` above brings it too. Put the key in a file called `.env` in this folder, on one line, `ANTHROPIC_API_KEY=your-key`. Git ignores that file.

```bash
uv run topdeck contest ask --first 20
uv run topdeck contest ask --first 20 --yes
uv run topdeck contest ask --yes
uv run topdeck contest score --write
uv run topdeck contest score
```

Then comes the final run. `topdeck contest open` opens the held-back questions once, and needs both sealed files beside the repo for it. Run again, it only says that they are open. Everything after it works from what it opened, which is in the repo.

```bash
uv run topdeck contest ask --again --yes
uv run topdeck contest open --yes
uv run topdeck contest ask --final --yes
uv run topdeck contest score --final --write
uv run topdeck contest score --final
uv run topdeck figures
```

Version 2 is asked under instructions of its own, with `--version 2`. The first thing asked under them is whether two faults of contender D's are gone: it cited sources it was never given, and wrote no query for many ruling questions. That takes 33 questions, all of them open already, and cost about $0.04 in version 1. Until that check is on record, `--version 2` asks nothing else. The same goes for every later change to D's instructions, and a wording that misses a bar, after an earlier one met them all, is asked nothing more.

It is on record, in [`results/v2-mend.json`](results/v2-mend.json), for both wordings of D's instructions, those of 2026-12-27 and of 2026-12-31, and under each of them both faults are gone on these 33. D cited a source it was never given in none of the 33, where version 1 had 12. It had rows from a query of its own for 12 of my 13 ruling questions under the first wording and for all 13 under the second, where version 1 had 6. [The blueprint](docs/BLUEPRINT.md#version-2-and-its-rules) holds the bars, set before the run, and what the check doesn't show.

```bash
uv run topdeck contest ask --version 2 --mend
uv run topdeck contest ask --version 2 --mend --yes
uv run topdeck contest score --version 2 --mend --write
uv run topdeck contest score --version 2 --mend
```

**Version 2 has 148 new questions,** because version 1's held-back ones are all open now. An official ruling settles 60 of them. 40 ask what cards mean or do, half of them with a fact beside it, such as a colour. And 48 are of the kinds version 1 asked. [`results/fresh.json`](results/fresh.json) holds the 32 for tuning whole. Of the 116 held back it holds only their ids, their kinds and one SHA-256. Contenders A to D have answered the 32, and none has been asked any of the 116. Two helpers wrote and checked them, both Claude models that were never shown the prompts, and [the blueprint](docs/BLUEPRINT.md#version-2-and-its-rules) says how, and who marks the answers that no code can check.

The 32 are asked first, three times each, to see whether links pulled out of rules text are worth building. [The blueprint](docs/BLUEPRINT.md#version-2-and-its-rules) holds the bars for that, set before the run. `--first 5` asks 20 answers, and they price the rest. Once all are kept, `contest marks --sheets` writes one sheet for each question on what cards mean, with every card that was named and no word of who named it. One more sheet holds D's queries. Whoever marks the cards doesn't see that one, the answers, or `results/v2-agreed.json`, which tells the cards two helpers had agreed on before. The marked sheets are recorded with `--write`, `contest marks` checks them against the answers and the graph, and the scores are worked out from them.

```bash
uv run topdeck contest ask --version 2 --baseline
uv run topdeck contest ask --version 2 --baseline --first 5 --yes
uv run topdeck contest ask --version 2 --baseline --yes
uv run topdeck contest marks --sheets
uv run topdeck contest marks --write
uv run topdeck contest marks
uv run topdeck contest score --version 2 --baseline --write
uv run topdeck contest score --version 2 --baseline
```

D is asked the 32 [once more](#version-2-are-links-worth-building), under a new wording. The check of its instructions is asked and recorded again first. Then `ask --version 2 --baseline --yes` asks D alone, because the other three have answered. What is new in its answers is marked on new sheets, mixed with cards that are marked already. Whoever marks them doesn't see `results/v2-baseline-marks.json` either, which would tell the new from the old:

```bash
uv run topdeck contest marks --retry --sheets
uv run topdeck contest marks --retry --write
uv run topdeck contest marks --retry
uv run topdeck contest score --version 2 --retry --write
uv run topdeck contest score --version 2 --retry
```

**Contender E answers the 32 next,** and it hasn't been asked anything yet. It writes a plan of one to three steps, carries each one out with a query, a search or filters, and then answers from what they brought back. [The blueprint](docs/BLUEPRINT.md#version-2-and-its-rules) holds the two bars for its wording, set before the run, and this card stops at $2.50 of its own. `--first 20` asks 20 answers, and they price the rest. The cards that nobody had named before get a mark, on sheets like those of D's second try, mixed with as many that are marked already. The score stands beside D asked once, and beside D as if each question had been asked twice and the two lists joined:

```bash
uv run topdeck contest ask --version 2 --router
uv run topdeck contest ask --version 2 --router --first 20 --yes
uv run topdeck contest ask --version 2 --router --yes
uv run topdeck contest marks --router --sheets
uv run topdeck contest marks --router --write
uv run topdeck contest marks --router
uv run topdeck contest score --version 2 --router --write
uv run topdeck contest score --version 2 --router
```

Once E's wording is settled, D and E answer the 204 older tuning questions under version 2's instructions:

```bash
uv run topdeck contest ask --version 2
uv run topdeck contest ask --version 2 --yes
uv run topdeck contest score --version 2 --write
uv run topdeck contest score --version 2
```

To ask a question of your own, [on a page](#-ask-it-yourself):

```bash
uv run topdeck serve
```

`topdeck contest ask` says how many answers it would ask for and what has been spent, and asks nothing. Only `--yes` spends money. The first 20 questions are a mix of every kind, so their answers show what the whole run is likely to cost before it is paid for, and they count towards it. `--only` asks one contender. `topdeck contest score` works out every score again from the kept replies, with no key, no database and no cost, and checks them against `results/contest.json`; `--write` records them.

Contender D needs the memory limit in `docker-compose.yml`. If your database was started before that limit was there, `docker compose up -d --wait` starts it again with it, and the graph and the search stay where they are.

The charts are drawn from the records in `results/` alone, so they need no database, only the optional `figures` extra that either `uv sync` above installs. A plain `uv sync` takes every extra away again.

```bash
uv run topdeck figures
```

Each command ends on one plain line that says whether it worked. The database is a local one for development: it listens on this machine only, on port 5544, and holds nothing but public card data. To use another PostgreSQL, set `TOPDECK_DATABASE_URL`. The tests use the same database, and skip their database part when it isn't running; set `TOPDECK_REQUIRE_DB=1` to make that a failure instead, as CI does. Without the `figures` extra the chart tests skip in the same way, and fail where a database is required. The search tests use a stand-in for the model, so they download nothing; they need numpy, which the `figures` and `search` extras bring, and the one test that loads FastEmbed itself skips without the `search` extra. The contest tests use a stand-in for the language model, so they need no key and spend nothing; the three that hold Anthropic's own package to its word skip without the `model` extra, and they too stay on this machine.

## ✅ Tested

- ✅ **1132 tests**, run by CI on every push and pull request, all but seven: one loads FastEmbed itself and needs the `search` extra, three load Anthropic's own package and need the `model` extra, and three read the pinned rules, and CI fetches none of these
- ✅ **The 2024 files are pinned by their SHA-256 fingerprints.** No formatter may touch them, and Git may not rewrite their line endings; a test covers each
- ✅ **Every rule for a chosen question is tested against the fault it exists to catch**: a missing question mark, a repeat, a gap in the numbering, a fragment
- ✅ **The rule for what counts as a card is tested reason by reason,** on cards I invented, so no real card text sits in the tests
- ✅ **The card count is checked against its record:** one changed number fails the command
- ✅ **A download that isn't the pinned file is refused,** and nothing of it is kept
- ✅ **The graph is tested against a real PostgreSQL,** in CI too, where a missing database fails the run instead of skipping it: the link counts worked out by hand, where every link says it came from, the front-face and split-card rules and the keyword exception, a build that fails even after the old graph was dropped, and a build that stops rather than destroy something built on the graph
- ✅ **The 2024 answers are tested on invented cards,** where the lift and its interval can be worked out by hand. They are checked exactly: nothing in them is random
- ✅ **The rulings and tags are tested on invented ones,** with no real ruling text: each new table, the exact source and method of every link, and the count of everything left out and why
- ✅ **The art-tag draw is tested for coming out the same every time,** label by label against its seeded hash, for keeping to its share of each weight and for keeping volunteers' notes out of the record. The score is tested on invented verdicts: read back from a marked table, refused when a row was edited, with can't-tell left out and the overall's interval worked out by hand
- ✅ **My 50 art-tag verdicts are tested for being whole:** one for each drawn label, keyed by picture and tag, with no notes. Every number the README and the blueprint take from them is worked out again from the records, and so are the recounts with the place labels, and the one on how the art was made, as can't tell
- ✅ **The golden questions are tested twice over.** The templates as written must pass every rule: 12 of each type, every word pinned and written out in full, no query naming a community table, every Filter with a None twin, half of each type held back with no family split. The engine is tested on invented cards, where each true answer is worked out by hand: a None question must change one blank until nothing matches, and only in combination with the other blanks; a filling that can't be fair is refused, including a Best-of with too many tied at the top and a blank that cuts nothing; each way round the written check that the tests try is caught by the database's plan, including a query that writes, which leaves the invented graph unchanged; a changed held-back answer is caught by the hash of the half; a link that is not given stops the build; and the same graph gives the same questions twice. The record must hold 4 questions for every template, each on its template's side, with no held-back text, filling, answer or hash of its own, and no rules text
- ✅ **The second check is held to the proving queries.** On invented cards, each of its 60 checks must give what its template's query gives, for every filling tried, and must agree on at least one real answer, not only on "none". A test shows it never opens the database, and another that it names each answer the card files don't give
- ✅ **How my 108 are scored is tested against the faults it exists to catch**: a question reworded from my page, a query that names a community table or reads keywords from another face, a method missing what it needs or carrying what it shouldn't, a key that doesn't fit its answer, and a twin that is not a proved list. On invented cards and rulings each key is worked out by hand: a ruling is found only at its place, on its card, and only if Wizards wrote it; a None twin that finds cards is refused; the planner refuses a query the written check lets through, and one that writes, and with the planner switched off the read-only transaction still stops it; a link that is not given stops the build; and a changed key is named question by question. Every proved key has a second check, written apart from its query, and the card files number the rulings as the graph does
- ✅ **The paraphrases are tested for the seal**: the record keeps the held-back half as ids alone under one hash, a changed held-back paraphrase is caught by it, and a paraphrase off its original's side, off its original's words, repeating it, carrying an answer or asking twice is refused. No held-back paraphrase is in any file of the repo
- ✅ **The out-of-scope questions are tested on invented cards**: a card that doesn't count, a printing that isn't there and a format where the card isn't legal are each named, the card files check the same premises, and none of the 20 or the bank repeats a chosen question
- ✅ **What the rules decide is tested on rules I invented,** laid out as the real file is, down to its encoding, its line endings and the credits after the Glossary, with a name for every reason and every tier worked out by hand: a headword that names two terms, one marked "(Obsolete)", a name inside a longer headword, a name glued to its second word, and a name found only in the credits. The second writing must agree with the first name by name, a name it decides otherwise is named, and a test shows it is written apart: it imports nothing of the first, and reads the file with string methods, not regular expressions. Both follow the same rules, so this catches a slip in the code, not a rule I wrote wrong. Where the pinned rules are at hand, the real file must give the recorded titles and tiers, the four names the rules make right, and the names the five checks place for each reason; CI has no rules file, so those tests skip there
- ✅ **No line of the rules is written in the repo.** The record keeps rule numbers and names only, and a test checks its shape. Where the pinned rules are at hand, no run of 8 words from any line of them is in any file of the repo but the contenders' kept replies, where a quoted card can share the rules' wording. The words are compared in lower case, with the punctuation at the ends of words dropped, curly quotes made straight, and as JSON escapes them. A short list in the test lets two such runs through, each with why the repo holds it: a plain phrase of the game that cards print, and three card names in a row, which a contender gave as an answer and the page of wrong answers shows
- ✅ **The sheets and the score are tested on invented cards:** a sheet for each pool that holds anything, its heading and rows exact, every face's text, every line break Python splits lines at kept inside its row, the token kinds with the cards that create them first, question 96's names with their reasons, the same bytes each time, and a sheet with marks never written over. Each sheet holds its fingerprint line. The score refuses a sheet whose fingerprint line shows another question text, answer form or rule, even under a heading edited by hand to the new words, one written from another snapshot of the card files, question 96's written under another rules file or with a name's tier by them changed, and one that holds another question's fingerprint line; with its own, a heading re-wrapped, mistyped, cut or with lines gone gives the same record, byte for byte. Without a fingerprint line, or with one not as it was written, it refuses a sheet whose question or rule has changed in its words or whose rule line is gone, and one an editor wrapped and lined up, wrote with `*`, `+` or `1.` list marks, none at all or `__` bold, or with a heading line's opening words mistyped or its colon lost, gives the same record, byte for byte. A lone `__` in a rule is kept as a word, and a note in an HTML comment is not. Every refusal of a sheet with no fingerprint line, whether a line is gone, holds other words or runs on into another, says one thing to do, to write the sheet again and mark it again, so no message leaves it to me to judge whether a rule changed. A rule changed or cut short since the marks is refused: with its fingerprint line, however its line was mistyped, cut, split or taken out, and without it, with its line as written, mistyped, split into a list item of its own or taken out. Doing what the score says records only marks made again under the rule as it is now. The score also refuses a row moved, edited or missing, a mark other than y, n or ?, a blank row and a sheet that is not UTF-8, and reads one with Windows line ends and a byte-order mark the same. `--left` never records, even with every row marked. Once all are marked it records each key: a ? left out both ways, the cheapest right cards alone where the rule says so, ties kept, a ? that costs more than them counted as outside the key, a key held back as unsettled while a ? could change it, and question 96's with the names the rules make right. A changed question text, answer form, rule, query, pool or rules file is caught by the fingerprints. A record edited by hand is caught by the check: a key, a list that leaves a row out or holds one twice, a mana value, question 96's names by the rules, or a card's mana value changed in the card files. Rules that decide question 96 otherwise stop the score
- ✅ **The fetch of the rules is tested as the card fetch is:** it says the size first and waits for `--yes`, a download that isn't the pinned file is refused and nothing of it kept, a missing file is named in one plain line, and a local copy that differs from the pin is named by its path, with how to fetch it again
- ✅ **No ruling and no rules text a key names is written in the repo.** The records name each by a SHA-256 of its words, and no line of any file in the repo, nor anything quoted on it, hashes to one of them. Where the graph is built, as on my machine, every one is read from it and found in no file. Both checks pass over the contenders' replies, which are kept as they came: an answer to "What does this card do?" quotes that card's text, a row kept beside a query can hold a short one, and an error the start of a longer one
- ✅ **The search is tested on invented cards, against a real PostgreSQL with pgvector,** with a stand-in for the model in which texts that share words sit close together: what each passage holds, face by face; vectors that come back from the database as they went in; the order of each way of searching, ties included; words whose endings a second cut would spoil, such as "sacrifice"; and passages rolled up to cards. A test holds every setting. A build that fails leaves the old search as it was, and one that would destroy something built on the old search stops. A search is refused once the cards' text or the rulings have changed in the graph, or the model has, and so is any file of the model that isn't the pinned one
- ✅ **The filters are tested field by field on invented cards,** each against matches worked out by hand, and a name the graph doesn't hold, a number that isn't one and an empty form are refused. Every value reaches the database as a parameter: one test reads the query made for a hostile name and finds the name only among its parameters, and another sees such a name refused as one the graph doesn't hold
- ✅ **The free numbers never read a held-back question:** one handed in stops everything before any search runs. What counts as reached is tested for each kind of answer, a None that finds nothing without its twin included. Every tuning template must have filters or a reason, and no held-back template may be named
- ✅ **No run can spend past its cap:** with several calls out at once and every one costing its most, the total stays under it. A lost answer, or one the API's content filter stopped, counts as the most it could have cost, a request that never left counts for nothing, a run stopped by hand, by the cap or by an API that doesn't answer keeps what came back, and no kept reply is paid for twice
- ✅ **A held-back question can't reach a prompt or a run:** one handed in stops the run before anything is asked, and the prompts are searched for each held-back template, with its blanks empty or filled
- ✅ **The fence is attacked in the tests,** wall by wall: queries that write, lock, sleep, read a file or the server's own tables, two statements in one, names borrowed from the server, queries that want all the time, disk or memory there is, and one that hears no call to stop. The login is also tested alone, with the reading left out, and after a query that wants all the memory the server must still be up and answering. CI runs them all
- ✅ **The scales are tested against answers worked out by hand:** each way of being right, each way of being wrong, a "none" whose twin is wrong, a name no card bears, and a gap between two contenders that is and one that isn't clear
- ✅ **The sealed questions can be opened once.** A question or a paraphrase that isn't the one sealed is refused by its SHA-256, a second opening opens nothing, and no answer to one is asked for or scored once a prompt has changed since the opening
- ✅ **The page to ask questions is attacked in the tests:** a question that is really a script, a form from another site, an address that isn't this machine's, a body too long, a browser that goes silent, and a cap that has run out
- ✅ **Every wrong answer has one cause, sorted by code,** with an answer for each cause worked out by hand. The final table, its chart and that page are written by code from the replies, and the tests write them again and compare
- ✅ **The recorded scores are worked out again from the kept replies,** every one of them, with no key and no database, so a score edited by hand or a reply gone missing fails CI
- ✅ **The charts are drawn in the tests from the records alone,** twice, and must come out byte for byte the same, with no text under 12 points, out of the frame or on top of other text. The images in `docs/images` must match them pixel for pixel, so a chart can't fall behind its record. CI installs the `figures` extra so these run there too
- ✅ **No test can reach the internet, or find a key.** A fixture fails any test that tries the first, and another hides the real key from all of them, so no test can spend money by accident
- ✅ **This README is tested too**: its test count, its phase table, the numbers it takes from the records, the size and number of the pinned files, and every chart it shows, in light and dark, must match the repo, the blueprint and the records. The 2024 answers page is written from its record, never by hand
- ✅ `ruff check` and `ruff format --check` pass

## 🗂️ Repo map

| Path | What it holds |
| --- | --- |
| [`docs/BLUEPRINT.md`](docs/BLUEPRINT.md) | The plan the repo is built against |
| [`questions/chosen.md`](questions/chosen.md) | The 108 questions I chose before the graph had a layout, and why |
| [`questions/templates/`](questions/templates) | The 72 question templates, each with what its words mean and the query that proves its answer, and the words they share |
| [`questions/chosen_scoring.toml`](questions/chosen_scoring.toml) | How each of my 108 is scored: its method, its words, and its query, pool, rulings or rule. Kept apart from `chosen.md`, which stays as I chose it |
| [`questions/out_of_scope.toml`](questions/out_of_scope.toml) | The 20 out-of-scope questions, each with why and with what it takes as given, for the graph to check |
| [`questions/banked_rules.toml`](questions/banked_rules.toml) | 10 rules questions kept outside the golden set, each with the ruling or the card text that settles it |
| [`src/topdeck/`](src/topdeck) | The package and the `topdeck` command |
| [`src/topdeck/golden.py`](src/topdeck/golden.py) | Fills the templates from the graph, splits and seals them, and checks the record |
| [`src/topdeck/crosscheck.py`](src/topdeck/crosscheck.py) | Works out every golden answer and every proved key of the 108 again from the card files, without the database, and decides question 96's names again by my rules for the tiers, written a second time |
| [`src/topdeck/comprules.py`](src/topdeck/comprules.py) | Reads the pinned Comprehensive Rules and decides question 96's pool by them |
| [`src/topdeck/pools.py`](src/topdeck/pools.py) | Writes the sheets the pools are marked on, and reads the marks back into each pooled question's key |
| [`src/topdeck/chosen.py`](src/topdeck/chosen.py) | Builds the keys and pools of my 108 from the graph, under the templates' guards |
| [`src/topdeck/outofscope.py`](src/topdeck/outofscope.py) | Checks the out-of-scope questions and the bank of rules questions against the graph |
| [`src/topdeck/paraphrases.py`](src/topdeck/paraphrases.py) | Checks the paraphrases against the golden questions, and seals the held-back half |
| [`src/topdeck/fresh.py`](src/topdeck/fresh.py) | Version 2's new questions: the draw, the rules each one keeps, and the seal |
| [`src/topdeck/search.py`](src/topdeck/search.py) | Contender B's search: the passages, the build, and finding cards by meaning, by keywords and by both |
| [`src/topdeck/embed.py`](src/topdeck/embed.py) | The embedding model, read from this machine's cache and downloaded only when asked |
| [`src/topdeck/filters.py`](src/topdeck/filters.py) | Contender C's filters: the form, its checks and the one query it becomes |
| [`src/topdeck/freenumbers.py`](src/topdeck/freenumbers.py) | How far the search and the filters get on the tuning questions, measured before any model answered |
| [`questions/filters.toml`](questions/filters.toml) | The filters written by hand for each tuning template, or why it can have none |
| [`questions/prompts.toml`](questions/prompts.toml) | The instructions the contenders are given, and the log of each change |
| [`questions/prompts-v2.toml`](questions/prompts-v2.toml) | The same for version 2 |
| [`src/topdeck/mend.py`](src/topdeck/mend.py) | The check that contender D's two faults are gone, and its three bars |
| [`src/topdeck/baseline.py`](src/topdeck/baseline.py) | Version 2's 32 open questions, asked three times: the sheets they are marked on, the scores, why D missed what it missed, the two bars, and D's retry |
| [`src/topdeck/contenders.py`](src/topdeck/contenders.py) | Contenders A to D: what each is handed, and what is kept of its answer |
| [`src/topdeck/fence.py`](src/topdeck/fence.py) | The fence around contender D: the lists a query is read against, and the login it runs as |
| [`src/topdeck/contest.py`](src/topdeck/contest.py) | Which questions are asked, in which order, and the guard on the held-back half |
| [`src/topdeck/claude.py`](src/topdeck/claude.py) | The one place that talks to the model: its settings, its prices and what each failure means |
| [`src/topdeck/runs.py`](src/topdeck/runs.py) | Keeps every reply, and the spending under its cap |
| [`src/topdeck/scales.py`](src/topdeck/scales.py) | Scores each answer, and sets one contender against another |
| [`src/topdeck/final.py`](src/topdeck/final.py) | Opens the sealed questions once, scores my own, and works out the final table |
| [`src/topdeck/failures.py`](src/topdeck/failures.py) | Sorts every wrong answer of the final run by its cause, and writes the page of them |
| [`src/topdeck/report.py`](src/topdeck/report.py) | Writes the final table into this README |
| [`src/topdeck/web.py`](src/topdeck/web.py) | The page to ask a question of your own |
| [`docs/2024-QUESTIONS.md`](docs/2024-QUESTIONS.md) | My three 2024 questions, answered |
| [`docs/POOL-MARKING.md`](docs/POOL-MARKING.md) | How Claude marked the pools: the brief and the notes each run had, word for word, and the rows its final look changed |
| [`docs/images/`](docs/images) | The charts, light and dark, drawn by `topdeck figures` from the records |
| [`src/topdeck/sql/schema.sql`](src/topdeck/sql/schema.sql) | The graph's layout |
| [`docker-compose.yml`](docker-compose.yml) | The local database |
| [`results/`](results) | The recorded counts, answers, art-tag draw and golden questions, how my 108 are scored, what the rules decide in question 96's pool, the marks on the pools, how far search and filters get, every reply the contenders gave and its score, the check of version 2's instructions, version 2's new questions, the marks and the scores of its open ones, the out-of-scope set and the paraphrases, each reproduced or checked by one command, and my art-tag verdicts, scored by one. `v2-agreed.json` is only read: it holds the close calls that version 2's two helpers marked alike for its open questions. The questions I write by hand sit in `questions/` as TOML, plain to read and checked by code; what the graph says of them sits here |
| [`tests/`](tests) | The tests, and the invented cards they run on |
| [`notebooks/2024-original/`](notebooks/2024-original) | Where I began, unchanged |

## ⚖️ Limits

- **TopDeck measures a clean, shallow graph of game cards.** It won't prove the same gains on messy company documents.
- **Part of the result is known in advance.** Search with filters is in the contest so the graph gets no credit for what filters already do.
- **Models have read about Magic.** The plan tests for that memory with newer cards and with invented ones; it can't remove it.
- **The search has limits I know of.** A planeswalker's loyalty and a battle's defense are in no card's passage, as the graph doesn't hold them yet. The search hands on its five cards however poor the match, and never says it found nothing. A passage shows a card's colour as a card does, by its mana symbols, so most red cards' passages never say the word red. The filters were written by hand, with the question's template in view, so they show what filters can reach and not what a model will set. And all 144 questions are tuning questions: nothing here was measured on the held-back half, which I open once, for the final table.
- **The spending is worked out, not billed.** The cap counts tokens at the list price of 2026-12-25, and the bill is Anthropic's. If the computer stops, the disk fills up or the run is killed outright while calls are out, those calls, four at the most, may be charged and never counted.
- **The fence holds against the attacks I know of.** The lists are short on purpose, and a flaw in PostgreSQL itself, or in the parser, is outside them. The memory limit is for each connection, so the four queries that may run at once can take 1 GB between them. A query that hears no call to stop keeps its memory, and one processor core busy, until it is done or the database is restarted. Once four of those are left, the run begins no new question. Four questions are answered at once and each may send two queries, so one run can leave 11 at work at most, and they can hold 2.75 GB. The next run counts from nothing, so end them before it starts. A database other than the one in `docker-compose.yml` needs a limit of its own, and a superuser to read it.
- **Every hand label so far is mine, and nobody else checked me.** The pools' marks are Claude's, not mine. In version 2 Claude marks and I mark 150 to check it.
- **The tags are only as good as the volunteers who wrote them.** Tagger has tagged nearly every picture, which is why every card has an art tag: the 100% says how busy Tagger is, not how right. My check of 50 art tags found 76.2% right (95% interval 59% to 88%), short of my 90% bar. As planned before the check, Art Tags may help find cards for an art question and never answer one. The check rests on one pass by my eye alone, and on 41 labels I could judge. Oracle Tags are not checked; they were to serve only as a second opinion beside the labels for phase 5.
- **6 of my 108 wait on my labels, and the 18 pooled keys rest on Claude's marks.** I haven't checked those marks, and Claude writes the queries and answers scored here, so the pooled keys may lean its way. A card that does the thing in words a pool's query missed is missed by its key too. The 18th pool, question 17's, is empty, so its key is none, as its scoring says.
- **A sheet's fingerprint line is only as good as my leaving it alone.** Without it, the score holds the heading's question, answer form and rule to the record's words instead, and nothing the score reads without it shows which card files, or for question 96 which rules, its rows came from: the sheet's pool line names them, but the score doesn't read that line. So a sheet whose fingerprint line I took out and whose heading I then edited to a changed rule would pass, as would one written from older card files with its fingerprint line taken out, or one holding a fingerprint line copied from a sheet written afresh. The line says to leave it as it is.
- **Question 96's fingerprint covers each name's tier by the rules, not the reasons its rows show.** A change to those reasons alone would not be caught. Only a change to the code that reads the rules could make one.
- **The rules are older than the card files.** The rules are those of 2026-11-06, and the card files those of 2026-11-21. A keyword new between those dates would be on a card but not in the rules, so the rules would mark it wrong.
- **A "none" with no twin can be right by luck.** A broken query also finds nothing. Question 30 has its twin in 29, but questions 54 and 62 answer none without one, and so do question 17, whose pool is empty, and questions 46, 53 and 80, whose pools hold no right row.
- **Question 48's key names two cards.** It asks how Lightning Bolt and Chain Lightning differ, so its key quotes the rules text of both, where a template's Lookup quotes one card's. So its answer must hold both texts, each letter for letter.
- **The seal proves the held-back questions unchanged. It didn't hide them.** Their templates have been in the repo, marked as held back, since before any prompt was written. The seal covers the filled questions, their answers and the paraphrases.
- **Some of the sealed questions were seen before they were opened.** I had read the 40 held-back paraphrases, but not their answers, before any prompt was written. Claude, which wrote the prompts with me, met four of the 184 held-back questions later, in a rehearsal of the final run with a stand-in for the model, so no contender was asked them. Every prompt of version 1 had its final wording by then, and none has changed since.
- **The final table is one model at one setting.** Another model may lean less on what it is handed, or write better queries. And the held-back questions are spent: they are in the repo now, so version 2 has new ones.
- **Version 2's no to links is a close one.** It rests on 12 open questions and one model, and without either of two of the 12 it would have been a yes.
- **The page is for one person on one machine.** It runs on Python's own small web server, one question at a time, with no login. It isn't built to be put on the internet.

The blueprint lists the rest, and what was still unchecked when the plan was written.

## 🙏 Credits

- **The cards and the rulings** come from [Scryfall](https://scryfall.com)'s free bulk files, and **the tags** from [Scryfall Tagger](https://tagger.scryfall.com), its community project. TopDeck uses card text and facts only, and no card images.
- **The embedding model** is [bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) by the Beijing Academy of Artificial Intelligence, under the MIT licence, in [Qdrant's build for FastEmbed](https://huggingface.co/Qdrant/bge-small-en-v1.5-onnx-Q).
- **The Comprehensive Rules** come from Wizards of the Coast's [own file](https://media.wizards.com/2026/downloads/MagicCompRules%2020261106.txt). TopDeck keeps rule numbers and names from them, and never their text.
- **The idea** is inspired by Knowledge Augmented Generation ([arXiv 2409.13731](https://arxiv.org/abs/2409.13731)). TopDeck is not a copy of that paper's method.
- **My other projects** it builds on: [The Disease Division](https://github.com/OGobidike/disease-division) for the scoring and the search, and [Morning Manna](https://github.com/OGobidike/Morning-Manna) for the stack.
- I build with an AI pair-programmer, and I review, test and run every change myself.

TopDeck is unofficial Fan Content permitted under the Fan Content Policy. Not approved/endorsed by Wizards. Portions of the materials used are property of Wizards of the Coast. ©Wizards of the Coast LLC.

The code is under the [MIT License](LICENSE).
