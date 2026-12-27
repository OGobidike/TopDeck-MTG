# Every answer of the final run that was wrong

Code sorted these, each under the first cause below that fits it. A cause says where the answer went wrong, as far as the kept replies show it, and not why the model did so. Long lists and texts are cut short here; the whole replies are in [`results/runs/`](../results/runs).

This page is written by `topdeck contest score --final --write`, and a test checks that it says what the replies say.

| Cause | A | B | C | D |
| --- | --- | --- | --- | --- |
| Asked in other words, the same question was answered right | 2 | 1 | 2 | 2 |
| It answered what has no answer | 3 | 5 | 8 | 3 |
| It said none, as it should, and got the question's twin wrong | 31 | 31 | 3 | 0 |
| None of its queries worked, or it wrote none | 0 | 0 | 0 | 8 |
| Its query brought back the wrong rows | 0 | 0 | 0 | 27 |
| Its query was right, and what it said of the rows was not | 0 | 0 | 0 | 6 |
| Its filters matched more or fewer cards than the answer holds | 0 | 0 | 26 | 0 |
| The search did not bring it every card of the answer | 0 | 75 | 8 | 0 |
| It said none, or that it can't be answered, where there is an answer | 72 | 33 | 25 | 0 |
| It answered wrong, for no cause that code can tell | 118 | 65 | 60 | 9 |
| **All** | **226** | **210** | **132** | **55** |

## A, the model alone: 226 of 306

<details>
<summary>Asked in other words, the same question was answered right: 2</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| How many sorcery cards were first printed in 2009? | 60 | 95 | off by +35 |
| Of all Samurai creatures, how many have flash? | 2 | 0 | off by -2 |

</details>

<details>
<summary>It answered what has no answer: 3</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| Which artifacts with indestructible and a mana value of 7 are legal in Pioneer? | None | Kaldra Compleat | answered where there is none |
| Which cards have a printed power or toughness that includes a fraction? | None | Little Girl | answered where there is none |
| Is there a creature that has flying, trample and deathtouch all printed on it at once? | None | no | answered where there is none |

</details>

<details>
<summary>It said none, as it should, and got the question's twin wrong: 31</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| Which black Giant creatures have flying? | None | None | right, but its twin was answered wrong |
| Which green Troll creatures have ward? | None | None | right, but its twin was answered wrong |
| Out of all the Archer creatures, which have six or more power? | None | None | right, but its twin was answered wrong |
| Which red enchantment cards first printed in 2017 have a mana value of 7? | None | An empty list | right, but its twin was answered wrong |
| Which black Griffin creatures cost 3 or less? | None | None | right, but its twin was answered wrong |
| Which green Bard creatures cost 1 or less? | None | None | right, but its twin was answered wrong |
| Which Advisor creatures have a power of 8 or more? | None | None | right, but its twin was answered wrong |
| Which artifacts with first strike and a mana value of 1 are legal in Standard? | None | None | right, but its twin was answered wrong |
| Which blue sorcery cards first printed in 2000 have a mana value of 1? | None | None | right, but its twin was answered wrong |
| Which artifacts with vigilance and a mana value of 1 are legal in Standard? | None | None | right, but its twin was answered wrong |
| Give me the Premodern-legal red instants that have a mana value of eight. | None | None | right, but its twin was answered wrong |
| Which green sorcery cards first printed in 1995 have a mana value of 4? | None | None | right, but its twin was answered wrong |
| Which red Fox creatures cost 2 or less? | None | None | right, but its twin was answered wrong |
| What blue sorceries at mana value one first saw print in 2000? | None | None | right, but its twin was answered wrong |
| Which Archer creatures have a power of 6 or more? | None | None | right, but its twin was answered wrong |
| I'm looking for green instants at mana value nine that are Standard-legal. | None | None | right, but its twin was answered wrong |
| Which artifacts with defender and a mana value of 0 are legal in Pioneer? | None | None | right, but its twin was answered wrong |
| Which red instants with a mana value of 8 are legal in Standard? | None | None | right, but its twin was answered wrong |
| Which green Officer creatures cost 2 or less? | None | None | right, but its twin was answered wrong |
| Which green instants with a mana value of 9 are legal in Standard? | None | None | right, but its twin was answered wrong |
| Show me every Advisor creature with at least 8 power. | None | None | right, but its twin was answered wrong |
| Which Monk creatures have a power of 7 or more? | None | None | right, but its twin was answered wrong |
| Which blue Klingon creatures have flying? | None | None | right, but its twin was answered wrong |
| Which blue artifact cards first printed in 2019 have a mana value of 6? | None | None | right, but its twin was answered wrong |
| Which white Goblin creatures have menace? | None | None | right, but its twin was answered wrong |
| Which red instants with a mana value of 8 are legal in Premodern? | None | None | right, but its twin was answered wrong |
| Which black instants with a mana value of 7 are legal in Premodern? | None | None | right, but its twin was answered wrong |
| Which Spellshaper creatures have a power of 4 or more? | None | None | right, but its twin was answered wrong |
| Name the Klingon creatures that are blue and have flying. | None | None | right, but its twin was answered wrong, and it was sure |
| List the red instants that are legal in Standard and have a mana value of eight. | None | None | right, but its twin was answered wrong |
| Are there any creatures that are both a Dinosaur and a Pirate? | None | None | right, but its twin was answered wrong |

</details>

<details>
<summary>It said none, or that it can't be answered, where there is an answer: 72</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| Which artifacts with vigilance and a mana value of 3 are legal in Standard? | Aetherjacket, Air Response Unit, Iron Lad, Diverging Destiny, and 3 more | None | said there is none |
| Do any Druid creatures have 6 or more power? Which ones? | Aurora Awakener, Earthshaker Giant, Tuinvale Treefolk // Oaken Boon | None | said there is none |
| What are the power and toughness of Raging Regisaur? | 4/4 | None | said there is none |
| Which artifacts with indestructible and a mana value of 1 are legal in Pioneer? | Diamond Pick-Axe, Nutrient Block, Vibranium Energy Daggers | None | said there is none |
| Which artists illustrated a blue Artificer creature in New Phyrexia? | Kev Walker | None | said there is none |
| Which blue sorcery cards first printed in 2000 have a mana value of 3? | Distorting Wake, Probe | An empty list | said there is none |
| How many white Bat creatures cost 1 or less? | 3 | None | said there is none |
| In which formats is at least one black sorcery card first printed in 2006 banned? | Modern | None | said there is none |
| Which red instants with a mana value of 7 are legal in Premodern? | Ember Shot, Inferno, Order // Chaos | None | said there is none |
| What is the colour identity of Twilight Panther? | black, white | None | said there is none |
| Which green Assassin creatures cost 1 or less? | Virulent Emissary | None | said there is none |
| Which artist is credited on the most printings of green Wizard creatures? | Mark Zug, Willian Murai | None | said there is none |
| In which expansions or core sets was a blue Nightmare creature with ward first printed? | Phyrexia: All Will Be One | None | said there is none |
| In which expansions or core sets was a red Elemental creature with reach first printed? | Bloomburrow, Edge of Eternities, Lorwyn Eclipsed | None | said there is none |
| What core sets or expansions did any red Elemental creature with reach first get printed in? | Bloomburrow, Edge of Eternities, Lorwyn Eclipsed | None | said there is none |
| Which green instants with a mana value of 6 are legal in Standard? | Betrayal at the Vault, Kin-Tree Severance, Rakshasa's Bargain | None | said there is none |
| Which green Fox creature was printed first? | Vulpine Goliath | None | said there is none |
| Name the artists who've illustrated at least one legendary Rat creature and at least one legendary Mercenary creature. | Christina Kraus, Kevin Sidharta, Manuel Castañón | None | said there is none |
| Which blue artifact cards first printed in 2019 have a mana value of 7? | Sphinx of the Guildpact | An empty list | said there is none |
| Which black Lizard creature was printed first? | Deathgazer, Rampart Crawler | None | said there is none |
| Which artists have illustrated both a legendary Mercenary creature and a legendary Rat creature? | Christina Kraus, Kevin Sidharta, Manuel Castañón | None | said there is none |
| How many mythic rare printings are in Reality Fracture? | 91 | None | said there is none |
| Which artists have illustrated both a legendary Cat creature and a legendary Doctor creature? | Matt Stewart, Ryan Pancoast | An empty list | said there is none |
| Show me every Dryad creature whose power is at least 4. | Bramble Sovereign, Conclave Naturalists, Trostani, Three Whispers | None | said there is none |
| Which green sorcery cards first printed in 1995 have a mana value of 1? | Forgotten Lore | None | said there is none |
| Which artists illustrated a blue Turtle creature in Tempest? | DiTerlizzi | None | said there is none |
| Which formats ban at least one black creature whose first printing was in 2019? | Modern, Pioneer | None | said there is none |
| What are the power and toughness of Living Phone? | 2/1 | None | said there is none |
| Which Druid creatures have a power of 6 or more? | Aurora Awakener, Earthshaker Giant, Tuinvale Treefolk // Oaken Boon | None | said there is none |
| In which expansions or core sets was a black Avatar creature with hexproof first printed? | March of the Machine: The Aftermath, Murders at Karlov Manor | None | said there is none |
| What is the colour identity of Heavyweight Demolisher? | red | None | said there is none |
| Which Turtle creatures have a power of 7 or more? | Ancient Adamantoise, Kogla and Yidaro, Raph & Mikey, Troublemakers, and 3 more | None | said there is none |
| In which expansions or core sets was a black Bard creature with first strike first printed? | Lorwyn Eclipsed | None | said there is none |
| Which red Ape creatures cost 2 or less? | Gorilla Shaman, Kird Ape, Yavimaya Steelcrusher | None | said there is none |
| Which artists have illustrated both a legendary Horror creature and a legendary Treefolk creature? | Andrea Piparo, Campbell White, Carl Critchlow, and 5 more | None | said there is none |
| Which black Mutant creatures have flying? | Bloatfly Swarm, Infesting Radroach, Insectoid Exterminator, and 2 more | None | said there is none |
| Which Citizen creature has the highest toughness? | Cleanup Crew | An empty list | said there is none |
| In which formats is at least one black creature card first printed in 2019 banned? | Modern, Pioneer | None | said there is none |
| Which black Spellshaper creatures cost 3 or less? | Bog Witch, Cackling Witch, Divining Witch, and 6 more | None | said there is none |
| Which artist is credited on the most printings of white Wurm creatures? | Quinton Hoover | None | said there is none |
| Which artists illustrated a green Beast creature in Dominaria United? | Brent Hollowell, Eugene Frost, Nicholas Gregory | None | said there is none |
| Which green Officer creature was printed first? | Benjamin Sisko, Besieged | None | said there is none |
| In which formats is at least one blue enchantment card first printed in 2024 banned? | Standard | None | said there is none |
| Which Dryad creatures have a power of 4 or more? | Bramble Sovereign, Conclave Naturalists, Trostani, Three Whispers | None | said there is none |
| List the green sorceries with mana value 1 whose first printing was in 1995. | Forgotten Lore | None | said there is none |
| Which red enchantment cards first printed in 2017 have a mana value of 3? | Hazoret's Favor, Imminent Doom, Pia's Revolution, and 3 more | None | said there is none |
| What card types does Kyren Sniper have? | Creature | None | said there is none |
| Which formats' banned lists include at least one blue enchantment card that debuted in 2024? | Standard | None | said there is none |
| Which red instants with a mana value of 6 are legal in Standard? | Raphael's Technique | None | said there is none |
| Which blue Advisor creatures have flying? | Aven Courier, Celestial Regulator, Chancellor of Tales, and 6 more | None | said there is none |
| Which green Ooze creatures have ward? | Felix Five-Boots | None | said there is none |
| Which Sorcerer creature has the highest toughness? | Zaffai and the Tempests | None | said there is none |
| Which white Noble creatures have menace? | Neva, Stalked by Nightmares | None | said there is none |
| Which Mercenary creature was first printed most recently? | Gideon the Oathless, Tetsuko Umezawa, Pursuer | None | said there is none |
| Which artists have illustrated both a legendary Halfling creature and a legendary Klingon creature? | Kieran Yanner | None | said there is none |
| Looking at black sorceries first printed in 2006, which formats is at least one of them banned in? | Modern | None | said there is none |
| Find me the Sorcerer creature with the most toughness. | Zaffai and the Tempests | None | said there is none |
| Black Avatar creatures: which artist is credited on the most of their printings? | rk post | An empty list | said there is none |
| In Tempest, which artists drew blue Turtle creatures? | DiTerlizzi | None | said there is none |
| Red instants, mana value 6, legal in Standard: which cards fit? | Raphael's Technique | None | said there is none |
| Name every Standard-legal artifact that has first strike and mana value 7. | Valor's Flagship | None | said there is none |
| Has there ever been a creature with protection from everything other than Progenitus? | Hexdrinker | None | said there is none |
| Has there ever been a creature that's both a Dinosaur and a Vampire? | Ghalta and Mavren, Sauron, Dino Devotee | None | said there is none |
| Is there a red enchantment that punishes opponents for drawing extra cards? | Phyrexian Tyranny, Spiteful Visions | None | said there is none |
| Are there any double-faced cards with a land on one side and a creature on the other? | Aclazotz, Deepest Betrayal // Temple of the Dead, Akoum Warrior // Akoum Teeth, Blackbloom Rogue // Blackbloom Bog, and 18 more | None | said there is none |
| Is there a blue-green instant that both counters a spell and ramps me? | Plasm Capture | None | said there is none |
| Which mechanics have only ever appeared on one single card? | Assemble, Aura Swap, Commander ninjutsu, and 6 more | An empty list | said there is none |
| Is there an Equipment with an equip cost of zero that also gives a power boost? | Grafted Wargear, Shuko | None | said there is none |
| What's the cheapest way to give my commander hexproof at instant speed in mono-green? | Blossoming Defense, Defend the Rider, Hapatra's Mark, and 10 more | It can't be answered | said it can't be answered, and it was sure |
| If I wanted every card in a Commander deck to be painted by the same artist, which artist gives me enough to work with? | Aaron Miller, Adam Rex, Aleksi Briclot, and 60 more | It can't be answered | said it can't be answered, and it was sure |
| What five-colour legendary creatures exist with mana value five or less? | Atogatog, Child of Alara, Cosmic Spider-Man, and 21 more | None | said there is none |
| Who illustrated the Lorwyn printing of Thoughtseize? | Aleksi Briclot | None | said there is none, and it was sure |

</details>

<details>
<summary>It answered wrong, for no cause that code can tell: 118</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| What is the mana value of Godsend? | 3 | 4 | every name was wrong |
| How many artifact cards were first printed in 1996? | 54 | 15 | off by -39 |
| Which Serpent creature was first printed most recently? | Undulating Witness | Serpent of the Endless Sea | every name was wrong |
| How many different artists have illustrated red Troll creatures? | 7 | 40 | off by +33 |
| How many printings credit Justin Sweet as the artist? | 148 | 180 | off by +32 |
| Which black creature card that is legal in Standard has the highest mana value? | Karn, Gilded Guardian, Progenitus | Sheoldred, the Apocalypse | every name was wrong |
| Which artist is credited on the most printings of green Peasant creatures? | Tyler Walpole, Xavier Ribeiro | Christopher Rush | every name was wrong |
| On how many printings is Randy Vargas the credited artist? | 357 | 80 | off by -277 |
| What subtypes does Lathnu Sailback have? | Lizard | Human, Pirate | every name was wrong |
| Which expansion or core set holds the most different Ogre creature cards? | Betrayers of Kamigawa, Champions of Kamigawa | Dungeons & Dragons: Adventures in the Forgotten… | every name was wrong |
| How many different artists have illustrated black Spellshaper creatures? | 11 | 4 | off by -7 |
| Which subtypes appear on the type line of Kiyomaro, First to Stand? | Spirit | Human, Samurai | every name was wrong, and it was sure |
| How many white Insect creatures cost 4 or less? | 7 | 1 | off by -6 |
| Which green Kithkin creatures cost 2 or less? | Bristlebane Battler, Dundoolin Weaver, Eclipsed Kithkin, and 5 more | Thistledown Players | every name was wrong |
| How many uncommon printings are in Ixalan? | 82 | 80 | off by -2 |
| Which Horror creature was first printed most recently? | Armus, Skin of Evil, Badgey, Malicious Glitch | Lumbering Laundry | every name was wrong |
| How many cards with indestructible are legal in Standard? | 19 | 45 | off by +26 |
| In how many different sets has Tyler Walpole illustrated a printing? | 53 | 20 | off by -33 |
| What is the mana value of Nasty End? | 2 | 3 | every name was wrong |
| How many cards with flash are legal in Pioneer? | 358 | 170 | off by -188 |
| Which artifacts with first strike and a mana value of 7 are legal in Standard? | Valor's Flagship | Kaldra Compleat | every name was wrong |
| Which white Kor creature was printed first? | Lancers en-Kor, Nomads en-Kor, Shaman en-Kor, and 2 more | Kor Skyfisher | every name was wrong |
| How many mythic rare printings are in Tarkir: Dragonstorm? | 66 | 30 | off by -36 |
| Which expansion or core set holds the most different Goblin creature cards? | Lorwyn | Tempest | every name was wrong |
| What are the power and toughness of Drana, Liberator of Malakir? | 2/3 | 3/3 | every name was wrong |
| Which artifacts with defender and a mana value of 3 are legal in Pioneer? | Brimstone Trebuchet, Custodian of the Trove, Fire Navy Trebuchet, and 9 more | Gargoyle Sentinel | every name was right, and some were missing |
| How many land cards were first printed in 1993? | 23 | 22 | off by -1 |
| Which green instant card that is legal in Modern has the highest mana value? | Spring // Mind | Dragonscale Boon | every name was wrong |
| In how many different sets has Howard Lyon illustrated a printing? | 147 | 20 | off by -127 |
| How many printings credit Scott Chou as the artist? | 133 | 50 | off by -83 |
| Which Rogue creature has the highest toughness? | Marvo, Deep Operative | Balustrade Spy | every name was wrong |
| How many printings credit Randy Vargas as the artist? | 357 | 60 | off by -297 |
| Which Treefolk creature has the highest toughness? | Fangorn, Tree Shepherd, Ghoultree, Indomitable Ancients | Woodfall Primus | every name was wrong |
| What are the colours of Ajani, Mentor of Heroes? | green, white | White | every name was right, and some were missing, and it was sure |
| How many cards with flying are legal in Pioneer? | 1,427 | 1,000 | off by -427 |
| Which red planeswalker card that is legal in Standard has the highest mana value? | Chandra, Flameshaper | Chandra, Awakened Inferno | every name was wrong |
| I'm counting blue Illusion creatures that cost two or less. How many are there? | 30 | 2 | off by -28 |
| How many enchantment cards were first printed in 1997? | 118 | 40 | off by -78 |
| How many sets include at least one printing with art by Mark Winters? | 70 | 40 | off by -30 |
| How many Ooze creatures have trample? | 5 | 1 | off by -4 |
| What's the highest-toughness Treefolk creature? | Fangorn, Tree Shepherd, Ghoultree, Indomitable Ancients | Treefolk Harbinger | every name was wrong |
| Which Golem creatures have a power of 8 or more? | Ancient Stone Idol, Blightsteel Colossus, Colossus of Akros, and 7 more | Blightsteel Colossus, Darksteel Colossus | every name was right, and some were missing |
| How many common printings are in Ixalan? | 125 | 116 | off by -9 |
| What is the mana value of Annie Flash, the Veteran? | 6 | 4 | every name was wrong |
| How many cards with haste are legal in Premodern? | 59 | 40 | off by -19 |
| Which green creature card that is legal in Modern has the highest mana value? | Autochthon Wurm | Craterhoof Behemoth | every name was wrong |
| How many different artists have illustrated white Sorcerer creatures? | 2 | 5 | off by +3 |
| What subtypes does Kiyomaro, First to Stand have? | Spirit | Human, Samurai | every name was wrong |
| How many Djinn creatures have first strike? | 1 | 3 | off by +2 |
| Which expansion or core set holds the most different Skeleton creature cards? | Foundations | Dominaria | every name was wrong |
| How many different artists have illustrated blue Rebel creatures? | 4 | 40 | off by +36 |
| Show me the artifacts that are legal in Standard, have vigilance, and have a mana value of three. | Aetherjacket, Air Response Unit, Iron Lad, Diverging Destiny, and 3 more | Heart of Kiran | every name was wrong |
| Which black instants with a mana value of 4 are legal in Premodern? | Agonizing Demise, Death Bomb, Death Pulse, and 7 more | Snuff Out | every name was right, and some were missing |
| Which expansion or core set holds the most different Wurm creature cards? | Ninth Edition, Tempest, The Brothers' War, and 1 more | Dominaria | every name was wrong |
| In which formats is at least one green enchantment card first printed in 1998 banned? | Legacy | Vintage | every name was wrong |
| How many black Dog creatures cost 1 or less? | 2 | 0 | off by -2 |
| Which Samurai creature was first printed most recently? | Yuriko, Blade of the Mighty | Bushi Tenderfoot | every name was wrong |
| In how many different sets has Brom illustrated a printing? | 56 | 50 | off by -6 |
| For Annie Flash, the Veteran, what's the mana value? | 6 | 4 | every name was wrong |
| How many blue Illusion creatures cost 2 or less? | 30 | 2 | off by -28 |
| Which artist is credited on the most printings of black Avatar creatures? | rk post | Svetlin Velinov | every name was wrong |
| In how many different sets has Mark Winters illustrated a printing? | 70 | 45 | off by -25 |
| Godsend: what's its mana value? | 3 | 4 | every name was wrong |
| What is the colour identity of Teferi's Isle? | blue | Blue, White | named every right one, and others |
| How many Devil creatures have trample? | 4 | 2 | off by -2 |
| Which artists illustrated a red Goblin creature in Betrayers of Kamigawa? | Christopher Rush, Darrell Riche, Martina Pilcerova, and 1 more | Ittoku, Scott M. Fischer | every name was wrong |
| What's the newest Mercenary creature, going by the date it was first printed? | Gideon the Oathless, Tetsuko Umezawa, Pursuer | Hired Claw | every name was wrong |
| What are the power and toughness of Gold-Forged Thopteryx? | 1/3 | 2, 2 | every name was wrong |
| How many printings credit Cynthia Sheppard as the artist? | 177 | 120 | off by -57 |
| Count the lands that first saw print in 1993. | 23 | 15 | off by -8 |
| Among creatures with the Citizen creature type, which has the most toughness? | Cleanup Crew | Ponyback Brigade | every name was wrong |
| How many creatures with trample are Devils? | 4 | 2 | off by -2 |
| What power and toughness is printed on Gold-Forged Thopteryx? | 1/3 | 1/1 | every name was wrong |
| Give me all the red Ape creatures at mana value two or below. | Gorilla Shaman, Kird Ape, Yavimaya Steelcrusher | Kird Ape | every name was right, and some were missing |
| Out of all the expansions and core sets, which has the largest number of different Wurm creature cards in it? | Ninth Edition, Tempest, The Brothers' War, and 1 more | Ravnica: City of Guilds | every name was wrong |
| Can you tell me Nasty End's mana value? | 2 | 3 | every name was wrong |
| If I cascade into a spell with X in its cost, what does X end up being? | 0, with the ruling cited | 0 | cites no text that settles it, and it was sure |
| Is there an Aura that can be attached to a card sitting in a graveyard? | Animate Dead, Dance of the Dead, Spellweaver Volute | no | every name was wrong, and it was sure |
| Can you explain what banding does in words I can actually understand? | What the rulings say, cited | Banding is an old keyword from the… | cites no text that settles it |
| Which cards can be my commander without being a legendary creature? | Acolyte of Bahamut, Agent of the Iron Throne, Agent of the Shadow Thieves, and 49 more | Acolyte of Bahamut, Agent of the Shadow Thieves | every name was right, and some were missing |
| How many legendary creatures were in the Lord of the Rings set? | 85 | 40 | off by -45 |
| If I Clone a creature that has +1/+1 counters on it, does my copy get the counters too? | No, with the ruling cited | no | cites no text that settles it, and it was sure |
| Are there creature types that only a single card has ever had? | Aenar, Andorian, Bolian, and 43 more | yes | every name was wrong |
| If Blood Moon is out and I play Urza's Saga, what actually happens to the Saga? | What the rulings say, cited | (\{T\}: Add \{C\}.) (As this Saga enters… | cites no text that settles it |
| Are there any green cards that can counter a spell? | Avoid Fate, Bant Charm, Decisive Denial, and 13 more | Mystic Snake | every name was right, and some were missing |
| Is Fblthp the only legendary Homunculus? | No | yes | said yes |
| What does that Phyrexian mana symbol on Gitaxian Probe mean? | What the rulings say, cited | The \{U/P\} symbol means the cost can… | cites no text that settles it, and it was sure |
| Are there any Golgari-coloured lands that can become creatures? | Hissing Quagmire, Restless Cottage, Svogthos, the Restless Tomb | Hissing Quagmire | every name was right, and some were missing |
| If Teferi's Protection phases out my board, do my tokens and the Auras on my creatures come back too? | Yes, with the ruling cited | yes | cites no text that settles it, and it was sure |
| What's the cheapest board wipe in black by mana value? | Bontu's Last Reckoning, Nature's Ruin, Necroplasm, and 5 more | Crypt Rats | every name was wrong |
| Does a creature with protection from red survive Blasphemous Act? | Yes, with the ruling cited | yes | cites no text that settles it, and it was sure |
| How many Alpha cards did Mark Tedin illustrate? | 16 | 10 | off by -6 |
| What happened to all the old creatures that used to say "Summon Lord" on the type line? | What the rulings say, cited | None | cites no text that settles it, and it was sure |
| Is there any difference between Wrath of God and Damnation besides the colour? | Yes | Destroy all creatures. They can't be regenerated. | gave no yes or no, and it was sure |
| Does Ward trigger if my opponent's spell targets my creature with a copy made by Fork? | Yes, with the ruling cited | yes | cites no text that settles it, and it was sure |
| With two Panharmonicons out, does an enters trigger happen three times or four? | 3, with the ruling cited | 3 | cites no text that settles it, and it was sure |
| Which Elves can tap for more than one mana by themselves? | Canopy Tactician, Elfhame Druid, Elvish Aberration, and 11 more | Elvish Harbinger, Priest of Titania | every name was wrong |
| What's the actual difference between Lightning Bolt and Chain Lightning? | The rules text of Chain Lightning and Lightning Bolt | Lightning Bolt: Lightning Bolt deals 3 damage… | not the text of both cards, letter for letter, and it was sure |
| If my opponent has Rest in Peace out, do my creatures' death triggers still happen? | No, with the ruling cited | No | cites no text that settles it, and it was sure |
| Is there a card that makes me win the game if my library is empty? | Doctor Doom, Unrivaled, Fblthp, Impossibly Lost, Jace, Wielder of Mysteries, and 2 more | Laboratory Maniac, Thassa's Oracle | every name was right, and some were missing, and it was sure |
| What keywords does Akroma, Angel of Wrath have compared to Akroma, Angel of Fury? | Akroma, Angel of Fury with Flying, Akroma, Angel of Fury with Morph, Akroma, Angel of Fury with Protection, and 7 more | First strike, Protection | every name was wrong |
| Does Doubling Season double the loyalty a planeswalker comes in with? | Yes, with the ruling cited | yes | cites no text that settles it, and it was sure |
| Does Dauthi Voidwalker's exile effect stop my opponent's Kroxa from escaping later? | Yes, with the ruling cited | yes | cites no text that settles it, and it was sure |
| Which creature has the highest printed toughness in the game? | The Walls of Ba Sing Se | Emrakul, the Aeons Torn | every name was wrong |
| What kinds of tokens are there that aren't creatures, like Treasure and Food? | Blood, Clue, Equipment, and 15 more | Treasure, Food, Clue, and 8 more | every name was right, and some were missing |
| Is there a mono-white card that lets me draw a card whenever a creature enters under my control? | Belladonna Took, Caretaker's Talent, Enduring Innocence, and 11 more | yes | every name was wrong |
| Which mono-black creatures with mana value three have lifelink and flying together? | Nighthawk Scavenger, Qarsi Revenant, Sadistic Skymarcher, and 1 more | Vampire Nighthawk | every name was right, and some were missing |
| What's the creature with the biggest printed power and toughness outside the joke sets? | Impervious Greatwurm | Emrakul, the Aeons Torn, Emrakul, the World Anew | every name was wrong |
| Which Commander-legal partner pairs give access to all four colours except green? | Akiri, Line-Slinger with Silas Renn, Seeker Adept, Bjorna, Nightfall Alchemist with Wernog, Rider's Chaplain, Bruse Tarl, Boorish Herder with Silas Renn, Seeker Adept, and 8 more | Kraum, Ludevic's Opus + Tymna the Weaver | every name was right, and some were missing |
| Which cards are banned in Pauper right now? | Aarakocra Sneak, Adriana's Valor, All That Glitters, and 46 more | Carrion Feeder, Crypt Rats | every name was wrong |
| Which planeswalkers got the Japanese alternate art in War of the Spark? | Ajani, the Greathearted, Angrath, Captain of Chaos, Arlinn, Voice of the Pack, and 33 more | Ajani, Adversary of Tyrants, Liliana, Dreadhorde General | some names were wrong and some were missing |
| Does any artist have a card in both Alpha and a set from the last two years? | Brian Snõddy, Dan Frazier, Douglas Shuler, and 7 more | yes | every name was wrong |
| What are all the cards that say "you win the game" and cost four mana or less? | Biovisionary, Chance Encounter, Darksteel Reactor, and 22 more | Laboratory Maniac, Thassa's Oracle | every name was right, and some were missing |
| Does any card have both flash and cascade? | Sakashima's Protege, Sweet-Gum Recluse | no | every name was wrong |
| Are there any four-colour commanders besides the ones from the 2016 Commander decks? | Aragorn, the Uniter, Atraxa, Grand Unifier, Crystal, Inhuman Princess, and 10 more | Muldrotha, the Gravetide | every name was wrong |
| Are there any legendary Squirrels besides Toski and Chatterfang that could lead a Commander deck? | Camellia, the Seedmiser, Hazel of the Rootbloom, The Odd Acorn Gang, and 2 more | Hazel of the Rootbloom | every name was right, and some were missing |
| How many cards has John Avon painted that aren't lands? | 147 | 14 | off by -133 |
| Has Rebecca Guay illustrated any black cards? | Bitterbloom Bearer, Bitterblossom, Blessing of Leeches, and 10 more | yes | every name was wrong |

</details>

<details>
<summary>Not counted as wrong or right: answers whose source I check by hand: 13</summary>

| Question | What it said | The sources it names |
| --- | --- | --- |
| What does Shahrazad do and why is it banned everywhere? | Each player separates all nonland cards in… |  |
| Which old cards had real-world quotes as flavor text that got replaced with in-world text on later printings? | None |  |
| Does any card have flavor text quoting Shakespeare? | yes |  |
| Is Little Girl the only creature with half a point of power? | no |  |
| What was the first card ever printed with the word "planeswalker" in its rules text? | None |  |
| Which artists have painted themselves, their friends or their pets into a card? | None |  |
| Do any cards from the 1990s still have the exact same rules text today as when they were first printed, word for word? | yes |  |
| Which planeswalker has the highest starting loyalty? | Ugin, the Spirit Dragon |  |
| Which cards were banned for reasons that had nothing to do with being too powerful? | Upheaval |  |
| Which cards were made for one specific person or event and never sold in packs? | Richard Garfield, Ph.D. |  |
| Are there any cards whose art was originally painted for a completely different card and got swapped before printing? | None |  |
| Has any creature been legendary on one printing and not legendary on another? | yes |  |
| Which cards from Arabian Nights are on the Reserved List? | Abu Ja'far, Aladdin, Aladdin's Ring, and 5 more |  |

</details>

## B, search: 210 of 306

<details>
<summary>Asked in other words, the same question was answered right: 1</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| Can you tell me Nasty End's mana value? | 2 | 4 | every name was wrong |

</details>

<details>
<summary>It answered what has no answer: 5</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| Is there a land that can counter a spell? | None | no | answered where there is none, and it was sure |
| Which cards have a printed power or toughness that includes a fraction? | None | Little Girl | answered where there is none |
| Which card works the most differently today from what's actually printed on the original cardboard? | It can't be answered | None | answered what has no answer to check |
| Is there a creature that has flying, trample and deathtouch all printed on it at once? | None | no | answered where there is none |
| Are there any creatures that are both a Dinosaur and a Pirate? | None | no | answered where there is none |

</details>

<details>
<summary>It said none, as it should, and got the question's twin wrong: 31</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| Which black Giant creatures have flying? | None | None | right, but its twin was answered wrong |
| Which green Troll creatures have ward? | None | None | right, but its twin was answered wrong |
| Out of all the Archer creatures, which have six or more power? | None | None | right, but its twin was answered wrong |
| Which artifacts with indestructible and a mana value of 7 are legal in Pioneer? | None | None | right, but its twin was answered wrong |
| Which red enchantment cards first printed in 2017 have a mana value of 7? | None | None | right, but its twin was answered wrong |
| Which black Griffin creatures cost 3 or less? | None | None | right, but its twin was answered wrong |
| Which green Bard creatures cost 1 or less? | None | None | right, but its twin was answered wrong |
| Which Advisor creatures have a power of 8 or more? | None | None | right, but its twin was answered wrong |
| Which artifacts with first strike and a mana value of 1 are legal in Standard? | None | None | right, but its twin was answered wrong |
| Which blue sorcery cards first printed in 2000 have a mana value of 1? | None | None | right, but its twin was answered wrong |
| Which artifacts with vigilance and a mana value of 1 are legal in Standard? | None | None | right, but its twin was answered wrong, and it was sure |
| Give me the Premodern-legal red instants that have a mana value of eight. | None | None | right, but its twin was answered wrong |
| Which green sorcery cards first printed in 1995 have a mana value of 4? | None | An empty list | right, but its twin was answered wrong |
| Which red Fox creatures cost 2 or less? | None | None | right, but its twin was answered wrong |
| What blue sorceries at mana value one first saw print in 2000? | None | None | right, but its twin was answered wrong |
| Which Archer creatures have a power of 6 or more? | None | None | right, but its twin was answered wrong |
| I'm looking for green instants at mana value nine that are Standard-legal. | None | None | right, but its twin was answered wrong, and it was sure |
| Which artifacts with defender and a mana value of 0 are legal in Pioneer? | None | None | right, but its twin was answered wrong |
| Which red instants with a mana value of 8 are legal in Standard? | None | None | right, but its twin was answered wrong |
| Which green Officer creatures cost 2 or less? | None | None | right, but its twin was answered wrong |
| Which green instants with a mana value of 9 are legal in Standard? | None | None | right, but its twin was answered wrong |
| Show me every Advisor creature with at least 8 power. | None | None | right, but its twin was answered wrong |
| Which Monk creatures have a power of 7 or more? | None | None | right, but its twin was answered wrong |
| Which blue Klingon creatures have flying? | None | None | right, but its twin was answered wrong |
| Which blue artifact cards first printed in 2019 have a mana value of 6? | None | An empty list | right, but its twin was answered wrong, and it was sure |
| Which white Goblin creatures have menace? | None | None | right, but its twin was answered wrong |
| Which red instants with a mana value of 8 are legal in Premodern? | None | None | right, but its twin was answered wrong |
| Which black instants with a mana value of 7 are legal in Premodern? | None | None | right, but its twin was answered wrong |
| Which Spellshaper creatures have a power of 4 or more? | None | None | right, but its twin was answered wrong |
| Name the Klingon creatures that are blue and have flying. | None | None | right, but its twin was answered wrong |
| List the red instants that are legal in Standard and have a mana value of eight. | None | None | right, but its twin was answered wrong |

</details>

<details>
<summary>The search did not bring it every card of the answer: 75</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| Which artifacts with vigilance and a mana value of 3 are legal in Standard? | Aetherjacket, Air Response Unit, Iron Lad, Diverging Destiny, and 3 more | None | said there is none |
| Which Serpent creature was first printed most recently? | Undulating Witness | Cryptic Serpent | every name was wrong |
| Do any Druid creatures have 6 or more power? Which ones? | Aurora Awakener, Earthshaker Giant, Tuinvale Treefolk // Oaken Boon | None | said there is none |
| Which artifacts with indestructible and a mana value of 1 are legal in Pioneer? | Diamond Pick-Axe, Nutrient Block, Vibranium Energy Daggers | Diamond Pick-Axe | every name was right, and some were missing |
| Which black creature card that is legal in Standard has the highest mana value? | Karn, Gilded Guardian, Progenitus | Sire of Seven Deaths | every name was wrong |
| Which blue sorcery cards first printed in 2000 have a mana value of 3? | Distorting Wake, Probe | None | said there is none |
| Which red instants with a mana value of 7 are legal in Premodern? | Ember Shot, Inferno, Order // Chaos | None | said there is none |
| Which green Assassin creatures cost 1 or less? | Virulent Emissary | None | said there is none |
| Which green Kithkin creatures cost 2 or less? | Bristlebane Battler, Dundoolin Weaver, Eclipsed Kithkin, and 5 more | None | said there is none |
| Which Horror creature was first printed most recently? | Armus, Skin of Evil, Badgey, Malicious Glitch | Shrill Howler | every name was wrong |
| Which green instants with a mana value of 6 are legal in Standard? | Betrayal at the Vault, Kin-Tree Severance, Rakshasa's Bargain | None | said there is none |
| Which green Fox creature was printed first? | Vulpine Goliath | None | said there is none |
| Which blue artifact cards first printed in 2019 have a mana value of 7? | Sphinx of the Guildpact | None | said there is none |
| Which black Lizard creature was printed first? | Deathgazer, Rampart Crawler | None | said there is none |
| Which artifacts with first strike and a mana value of 7 are legal in Standard? | Valor's Flagship | None | said there is none |
| Which white Kor creature was printed first? | Lancers en-Kor, Nomads en-Kor, Shaman en-Kor, and 2 more | Attended Healer | every name was wrong |
| Show me every Dryad creature whose power is at least 4. | Bramble Sovereign, Conclave Naturalists, Trostani, Three Whispers | None | said there is none |
| Which green sorcery cards first printed in 1995 have a mana value of 1? | Forgotten Lore | None | said there is none |
| Which artifacts with defender and a mana value of 3 are legal in Pioneer? | Brimstone Trebuchet, Custodian of the Trove, Fire Navy Trebuchet, and 9 more | Pillar of War, Wall of Spears | some names were wrong and some were missing |
| Which green instant card that is legal in Modern has the highest mana value? | Spring // Mind | Accelerated Mutation | every name was wrong |
| Which Druid creatures have a power of 6 or more? | Aurora Awakener, Earthshaker Giant, Tuinvale Treefolk // Oaken Boon | None | said there is none |
| Which Rogue creature has the highest toughness? | Marvo, Deep Operative | None | said there is none |
| Which Turtle creatures have a power of 7 or more? | Ancient Adamantoise, Kogla and Yidaro, Raph & Mikey, Troublemakers, and 3 more | None | said there is none |
| Which Treefolk creature has the highest toughness? | Fangorn, Tree Shepherd, Ghoultree, Indomitable Ancients | Ancient Lumberknot | every name was wrong |
| Which red Ape creatures cost 2 or less? | Gorilla Shaman, Kird Ape, Yavimaya Steelcrusher | Kird Ape | every name was right, and some were missing, and it was sure |
| Which red planeswalker card that is legal in Standard has the highest mana value? | Chandra, Flameshaper | Chandra, Torch of Defiance | every name was wrong |
| Which black Mutant creatures have flying? | Bloatfly Swarm, Infesting Radroach, Insectoid Exterminator, and 2 more | None | said there is none |
| Which Citizen creature has the highest toughness? | Cleanup Crew | Bess, Soul Nourisher | every name was wrong |
| Which black Spellshaper creatures cost 3 or less? | Bog Witch, Cackling Witch, Divining Witch, and 6 more | None | said there is none |
| What's the highest-toughness Treefolk creature? | Fangorn, Tree Shepherd, Ghoultree, Indomitable Ancients | Ancient Lumberknot | every name was wrong |
| Which Golem creatures have a power of 8 or more? | Ancient Stone Idol, Blightsteel Colossus, Colossus of Akros, and 7 more | Darksteel Colossus | every name was right, and some were missing |
| Which green Officer creature was printed first? | Benjamin Sisko, Besieged | None | said there is none |
| Which Dryad creatures have a power of 4 or more? | Bramble Sovereign, Conclave Naturalists, Trostani, Three Whispers | None | said there is none |
| Which green creature card that is legal in Modern has the highest mana value? | Autochthon Wurm | Craterhoof Behemoth, Terastodon | every name was wrong |
| List the green sorceries with mana value 1 whose first printing was in 1995. | Forgotten Lore | None | said there is none |
| Which red enchantment cards first printed in 2017 have a mana value of 3? | Hazoret's Favor, Imminent Doom, Pia's Revolution, and 3 more | None | said there is none |
| Show me the artifacts that are legal in Standard, have vigilance, and have a mana value of three. | Aetherjacket, Air Response Unit, Iron Lad, Diverging Destiny, and 3 more | None | said there is none, and it was sure |
| Which black instants with a mana value of 4 are legal in Premodern? | Agonizing Demise, Death Bomb, Death Pulse, and 7 more | None | said there is none |
| Which red instants with a mana value of 6 are legal in Standard? | Raphael's Technique | None | said there is none |
| Which Samurai creature was first printed most recently? | Yuriko, Blade of the Mighty | Kentaro, the Smiling Cat | every name was wrong |
| Which blue Advisor creatures have flying? | Aven Courier, Celestial Regulator, Chancellor of Tales, and 6 more | None | said there is none |
| Which green Ooze creatures have ward? | Felix Five-Boots | None | said there is none, and it was sure |
| Which Sorcerer creature has the highest toughness? | Zaffai and the Tempests | None | said there is none |
| What's the newest Mercenary creature, going by the date it was first printed? | Gideon the Oathless, Tetsuko Umezawa, Pursuer | Seifer, Balamb Rival | every name was wrong |
| Which white Noble creatures have menace? | Neva, Stalked by Nightmares | None | said there is none |
| Which Mercenary creature was first printed most recently? | Gideon the Oathless, Tetsuko Umezawa, Pursuer | Seifer, Balamb Rival | every name was wrong |
| Find me the Sorcerer creature with the most toughness. | Zaffai and the Tempests | Serendib Sorcerer | every name was wrong |
| Among creatures with the Citizen creature type, which has the most toughness? | Cleanup Crew | None | said there is none |
| Red instants, mana value 6, legal in Standard: which cards fit? | Raphael's Technique | None | said there is none |
| Name every Standard-legal artifact that has first strike and mana value 7. | Valor's Flagship | None | said there is none |
| Give me all the red Ape creatures at mana value two or below. | Gorilla Shaman, Kird Ape, Yavimaya Steelcrusher | Kird Ape, Gorilla Shaman | every name was right, and some were missing |
| Has there ever been a creature with protection from everything other than Progenitus? | Hexdrinker | no | every name was wrong |
| Which cards can be my commander without being a legendary creature? | Acolyte of Bahamut, Agent of the Iron Throne, Agent of the Shadow Thieves, and 49 more | Grist, the Hunger Tide | every name was right, and some were missing |
| Is there a red enchantment that punishes opponents for drawing extra cards? | Phyrexian Tyranny, Spiteful Visions | None | said there is none, and it was sure |
| Are there any green cards that can counter a spell? | Avoid Fate, Bant Charm, Decisive Denial, and 13 more | Mystic Snake | every name was right, and some were missing |
| Are there any Golgari-coloured lands that can become creatures? | Hissing Quagmire, Restless Cottage, Svogthos, the Restless Tomb | no | every name was wrong |
| What's the cheapest board wipe in black by mana value? | Bontu's Last Reckoning, Nature's Ruin, Necroplasm, and 5 more | Shrivel | every name was wrong |
| Are there any double-faced cards with a land on one side and a creature on the other? | Aclazotz, Deepest Betrayal // Temple of the Dead, Akoum Warrior // Akoum Teeth, Blackbloom Rogue // Blackbloom Bog, and 18 more | Hanweir Garrison // Hanweir, the Writhing Township | every name was wrong |
| Is there a blue-green instant that both counters a spell and ramps me? | Plasm Capture | None | said there is none |
| Which Elves can tap for more than one mana by themselves? | Canopy Tactician, Elfhame Druid, Elvish Aberration, and 11 more | None | said there is none, and it was sure |
| Is there a card that makes me win the game if my library is empty? | Doctor Doom, Unrivaled, Fblthp, Impossibly Lost, Jace, Wielder of Mysteries, and 2 more | Laboratory Maniac | every name was right, and some were missing |
| Is there an Equipment with an equip cost of zero that also gives a power boost? | Grafted Wargear, Shuko | None | said there is none, and it was sure |
| Which creature has the highest printed toughness in the game? | The Walls of Ba Sing Se | Ulamog, the Infinite Gyre | every name was wrong |
| Is there a mono-white card that lets me draw a card whenever a creature enters under my control? | Belladonna Took, Caretaker's Talent, Enduring Innocence, and 11 more | Mentor of the Meek | every name was right, and some were missing |
| What's the cheapest way to give my commander hexproof at instant speed in mono-green? | Blossoming Defense, Defend the Rider, Hapatra's Mark, and 10 more | Ranger's Guile, Snakeskin Veil, Blossoming Defense | every name was right, and some were missing |
| Which mono-black creatures with mana value three have lifelink and flying together? | Nighthawk Scavenger, Qarsi Revenant, Sadistic Skymarcher, and 1 more | Vampire Nighthawk | every name was right, and some were missing |
| What's the creature with the biggest printed power and toughness outside the joke sets? | Impervious Greatwurm | Emrakul, the Aeons Torn | every name was wrong |
| Which cards are banned in Pauper right now? | Aarakocra Sneak, Adriana's Valor, All That Glitters, and 46 more | Carrion Feeder, Gurmag Angler | every name was wrong |
| Which planeswalkers got the Japanese alternate art in War of the Spark? | Ajani, the Greathearted, Angrath, Captain of Chaos, Arlinn, Voice of the Pack, and 33 more | An empty list | said there is none |
| What five-colour legendary creatures exist with mana value five or less? | Atogatog, Child of Alara, Cosmic Spider-Man, and 21 more | None | said there is none |
| What are all the cards that say "you win the game" and cost four mana or less? | Biovisionary, Chance Encounter, Darksteel Reactor, and 22 more | Laboratory Maniac, Test of Endurance, Thassa's Oracle | every name was right, and some were missing |
| Does any card have both flash and cascade? | Sakashima's Protege, Sweet-Gum Recluse | no | every name was wrong |
| Are there any four-colour commanders besides the ones from the 2016 Commander decks? | Aragorn, the Uniter, Atraxa, Grand Unifier, Crystal, Inhuman Princess, and 10 more | yes | every name was wrong |
| Are there any legendary Squirrels besides Toski and Chatterfang that could lead a Commander deck? | Camellia, the Seedmiser, Hazel of the Rootbloom, The Odd Acorn Gang, and 2 more | The Unbeatable Squirrel Girl, The Odd Acorn Gang | every name was right, and some were missing |
| Has Rebecca Guay illustrated any black cards? | Bitterbloom Bearer, Bitterblossom, Blessing of Leeches, and 10 more | yes | every name was wrong |

</details>

<details>
<summary>It said none, or that it can't be answered, where there is an answer: 33</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| Which artist is credited on the most printings of green Peasant creatures? | Tyler Walpole, Xavier Ribeiro | None | said there is none |
| In which formats is at least one black sorcery card first printed in 2006 banned? | Modern | None | said there is none |
| How many different artists have illustrated black Spellshaper creatures? | 11 | None | said there is none |
| Which artist is credited on the most printings of green Wizard creatures? | Mark Zug, Willian Murai | An empty list | said there is none |
| In which expansions or core sets was a blue Nightmare creature with ward first printed? | Phyrexia: All Will Be One | None | said there is none |
| What subtypes does Megatherium have? | Beast | None | said there is none |
| Name the artists who've illustrated at least one legendary Rat creature and at least one legendary Mercenary creature. | Christina Kraus, Kevin Sidharta, Manuel Castañón | None | said there is none |
| Which artists have illustrated both a legendary Mercenary creature and a legendary Rat creature? | Christina Kraus, Kevin Sidharta, Manuel Castañón | None | said there is none |
| How many mythic rare printings are in Reality Fracture? | 91 | None | said there is none |
| Which artists have illustrated both a legendary Cat creature and a legendary Doctor creature? | Matt Stewart, Ryan Pancoast | An empty list | said there is none |
| Which artists illustrated a blue Turtle creature in Tempest? | DiTerlizzi | None | said there is none |
| Which formats ban at least one black creature whose first printing was in 2019? | Modern, Pioneer | None | said there is none |
| What are the power and toughness of Living Phone? | 2/1 | None | said there is none, and it was sure |
| In which expansions or core sets was a black Avatar creature with hexproof first printed? | March of the Machine: The Aftermath, Murders at Karlov Manor | None | said there is none |
| What is the colour identity of Heavyweight Demolisher? | red | None | said there is none |
| Which artists have illustrated both a legendary Horror creature and a legendary Treefolk creature? | Andrea Piparo, Campbell White, Carl Critchlow, and 5 more | None | said there is none |
| In which formats is at least one black creature card first printed in 2019 banned? | Modern, Pioneer | None | said there is none |
| Which artist is credited on the most printings of white Wurm creatures? | Quinton Hoover | None | said there is none |
| Which artists illustrated a green Beast creature in Dominaria United? | Brent Hollowell, Eugene Frost, Nicholas Gregory | None | said there is none |
| In which formats is at least one blue enchantment card first printed in 2024 banned? | Standard | None | said there is none |
| In which formats is at least one green enchantment card first printed in 1998 banned? | Legacy | None | said there is none |
| Which formats' banned lists include at least one blue enchantment card that debuted in 2024? | Standard | None | said there is none |
| Which artist is credited on the most printings of black Avatar creatures? | rk post | An empty list | said there is none |
| Which artists illustrated a red Goblin creature in Betrayers of Kamigawa? | Christopher Rush, Darrell Riche, Martina Pilcerova, and 1 more | None | said there is none |
| What are the power and toughness of Gold-Forged Thopteryx? | 1/3 | None | said there is none |
| Which artists have illustrated both a legendary Halfling creature and a legendary Klingon creature? | Kieran Yanner | An empty list | said there is none |
| Looking at black sorceries first printed in 2006, which formats is at least one of them banned in? | Modern | None | said there is none |
| In Tempest, which artists drew blue Turtle creatures? | DiTerlizzi | None | said there is none |
| If my opponent has Rest in Peace out, do my creatures' death triggers still happen? | No, with the ruling cited | An empty text | said there is none, and it was sure |
| Which mechanics have only ever appeared on one single card? | Assemble, Aura Swap, Commander ninjutsu, and 6 more | None | said there is none |
| If I wanted every card in a Commander deck to be painted by the same artist, which artist gives me enough to work with? | Aaron Miller, Adam Rex, Aleksi Briclot, and 60 more | It can't be answered | said it can't be answered |
| Which Commander-legal partner pairs give access to all four colours except green? | Akiri, Line-Slinger with Silas Renn, Seeker Adept, Bjorna, Nightfall Alchemist with Wernog, Rider's Chaplain, Bruse Tarl, Boorish Herder with Silas Renn, Seeker Adept, and 8 more | None | said there is none |
| Who illustrated the Lorwyn printing of Thoughtseize? | Aleksi Briclot | None | said there is none, and it was sure |

</details>

<details>
<summary>It answered wrong, for no cause that code can tell: 65</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| What is the mana value of Godsend? | 3 | 4 | every name was wrong |
| How many artifact cards were first printed in 1996? | 54 | 20 | off by -34 |
| How many different artists have illustrated red Troll creatures? | 7 | 0 | off by -7 |
| What are the power and toughness of Raging Regisaur? | 4/4 | 5/3 | every name was wrong |
| How many printings credit Justin Sweet as the artist? | 148 | 12 | off by -136 |
| Which artists illustrated a blue Artificer creature in New Phyrexia? | Kev Walker | Chippy | every name was wrong |
| How many white Bat creatures cost 1 or less? | 3 | 0 | off by -3 |
| On how many printings is Randy Vargas the credited artist? | 357 | 30 | off by -327 |
| Which expansion or core set holds the most different Ogre creature cards? | Betrayers of Kamigawa, Champions of Kamigawa | Dominaria | every name was wrong |
| What is the colour identity of Twilight Panther? | black, white | White and black | every name was wrong, and it was sure |
| How many white Insect creatures cost 4 or less? | 7 | 0 | off by -7 |
| How many uncommon printings are in Ixalan? | 82 | 80 | off by -2 |
| In which expansions or core sets was a red Elemental creature with reach first printed? | Bloomburrow, Edge of Eternities, Lorwyn Eclipsed | Ice Age | every name was wrong |
| What core sets or expansions did any red Elemental creature with reach first get printed in? | Bloomburrow, Edge of Eternities, Lorwyn Eclipsed | Ice Age | every name was wrong |
| How many cards with indestructible are legal in Standard? | 19 | 35 | off by +16 |
| In how many different sets has Tyler Walpole illustrated a printing? | 53 | 5 | off by -48 |
| How many cards with flash are legal in Pioneer? | 358 | 120 | off by -238 |
| How many mythic rare printings are in Tarkir: Dragonstorm? | 66 | 30 | off by -36 |
| Which expansion or core set holds the most different Goblin creature cards? | Lorwyn | Tempest | every name was wrong |
| What are the power and toughness of Drana, Liberator of Malakir? | 2/3 | 3/3 | every name was wrong |
| How many land cards were first printed in 1993? | 23 | 22 | off by -1 |
| In how many different sets has Howard Lyon illustrated a printing? | 147 | 14 | off by -133 |
| How many printings credit Scott Chou as the artist? | 133 | 20 | off by -113 |
| How many printings credit Randy Vargas as the artist? | 357 | 0 | off by -357 |
| In which expansions or core sets was a black Bard creature with first strike first printed? | Lorwyn Eclipsed | Strixhaven: School of Mages | every name was wrong, and it was sure |
| How many cards with flying are legal in Pioneer? | 1,427 | 850 | off by -577 |
| I'm counting blue Illusion creatures that cost two or less. How many are there? | 30 | 1 | off by -29 |
| How many enchantment cards were first printed in 1997? | 118 | 50 | off by -68 |
| How many sets include at least one printing with art by Mark Winters? | 70 | 20 | off by -50 |
| How many Ooze creatures have trample? | 5 | 1 | off by -4 |
| How many common printings are in Ixalan? | 125 | 101 | off by -24 |
| How many cards with haste are legal in Premodern? | 59 | 25 | off by -34 |
| How many different artists have illustrated white Sorcerer creatures? | 2 | 3 | off by +1 |
| Which expansion or core set holds the most different Skeleton creature cards? | Foundations | Innistrad | every name was wrong |
| How many different artists have illustrated blue Rebel creatures? | 4 | 0 | off by -4 |
| Which expansion or core set holds the most different Wurm creature cards? | Ninth Edition, Tempest, The Brothers' War, and 1 more | Dominaria | every name was wrong |
| How many black Dog creatures cost 1 or less? | 2 | 0 | off by -2, and it was sure |
| In how many different sets has Brom illustrated a printing? | 56 | 50 | off by -6 |
| How many blue Illusion creatures cost 2 or less? | 30 | 1 | off by -29 |
| In how many different sets has Mark Winters illustrated a printing? | 70 | 30 | off by -40 |
| Godsend: what's its mana value? | 3 | 4 | every name was wrong |
| How many Devil creatures have trample? | 4 | 1 | off by -3 |
| How many printings credit Cynthia Sheppard as the artist? | 177 | 50 | off by -127 |
| Black Avatar creatures: which artist is credited on the most of their printings? | rk post | Mark Tedin | every name was wrong |
| Count the lands that first saw print in 1993. | 23 | 20 | off by -3 |
| How many creatures with trample are Devils? | 4 | 2 | off by -2 |
| What power and toughness is printed on Gold-Forged Thopteryx? | 1/3 | 2/2 | every name was wrong |
| Out of all the expansions and core sets, which has the largest number of different Wurm creature cards in it? | Ninth Edition, Tempest, The Brothers' War, and 1 more | Dominaria | every name was wrong |
| Has there ever been a creature that's both a Dinosaur and a Vampire? | Ghalta and Mavren, Sauron, Dino Devotee | Yes | every name was wrong, and it was sure |
| If I cascade into a spell with X in its cost, what does X end up being? | 0, with the ruling cited | 0 | cites no text that settles it, and it was sure |
| Can you explain what banding does in words I can actually understand? | What the rulings say, cited | Banding (Any creatures with banding, and up… | cites no text that settles it, and it was sure |
| How many legendary creatures were in the Lord of the Rings set? | 85 | 48 | off by -37 |
| If I Clone a creature that has +1/+1 counters on it, does my copy get the counters too? | No, with the ruling cited | no | cites no text that settles it, and it was sure |
| Are there creature types that only a single card has ever had? | Aenar, Andorian, Bolian, and 43 more | yes | every name was wrong |
| If Blood Moon is out and I play Urza's Saga, what actually happens to the Saga? | What the rulings say, cited | As this Saga enters and after your… | cites no text that settles it |
| Does a creature with protection from red survive Blasphemous Act? | Yes, with the ruling cited | yes | cites no text that settles it, and it was sure |
| How many Alpha cards did Mark Tedin illustrate? | 16 | 4 | off by -12 |
| Is there any difference between Wrath of God and Damnation besides the colour? | Yes | no | said no |
| Does Ward trigger if my opponent's spell targets my creature with a copy made by Fork? | Yes, with the ruling cited | yes | cites no text that settles it, and it was sure |
| What's the actual difference between Lightning Bolt and Chain Lightning? | The rules text of Chain Lightning and Lightning Bolt | Chain Lightning deals 3 damage to any… | not the text of both cards, letter for letter, and it was sure |
| What keywords does Akroma, Angel of Wrath have compared to Akroma, Angel of Fury? | Akroma, Angel of Fury with Flying, Akroma, Angel of Fury with Morph, Akroma, Angel of Fury with Protection, and 7 more | First strike, Vigilance, Haste | every name was wrong, and it was sure |
| What kinds of tokens are there that aren't creatures, like Treasure and Food? | Blood, Clue, Equipment, and 15 more | Blood, Clue, Food, and 7 more | every name was right, and some were missing |
| What was the first set to have mythic rares? | Shards of Alara | Zendikar | every name was wrong |
| Does any artist have a card in both Alpha and a set from the last two years? | Brian Snõddy, Dan Frazier, Douglas Shuler, and 7 more | yes | every name was wrong |
| How many cards has John Avon painted that aren't lands? | 147 | 20 | off by -127 |

</details>

<details>
<summary>Not counted as wrong or right: answers whose source I check by hand: 12</summary>

| Question | What it said | The sources it names |
| --- | --- | --- |
| What does Shahrazad do and why is it banned everywhere? | Players play a Magic subgame, using their… | S1 |
| Which old cards had real-world quotes as flavor text that got replaced with in-world text on later printings? | None |  |
| Does any card have flavor text quoting Shakespeare? | None |  |
| Is Little Girl the only creature with half a point of power? | yes |  |
| What was the first card ever printed with the word "planeswalker" in its rules text? | None |  |
| Do any cards from the 1990s still have the exact same rules text today as when they were first printed, word for word? | yes |  |
| Which planeswalker has the highest starting loyalty? | Sarkhan the Masterless, Lukka, Wayward Bonder | S1, S9 |
| Which cards were banned for reasons that had nothing to do with being too powerful? | Biorhythm |  |
| Which cards were made for one specific person or event and never sold in packs? | None |  |
| Has any creature been legendary on one printing and not legendary on another? | yes |  |
| What was the last card Quinton Hoover illustrated before he died? | None |  |
| Which cards from Arabian Nights are on the Reserved List? | Ali Baba, Ali from Cairo, Bazaar of Baghdad, and 15 more |  |

</details>

## C, search with filters: 132 of 306

<details>
<summary>Asked in other words, the same question was answered right: 2</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| What's the highest-toughness Treefolk creature? | Fangorn, Tree Shepherd, Ghoultree, Indomitable Ancients | Ghoultree, Fangorn, Tree Shepherd | every name was right, and some were missing, and it was sure |
| Can you tell me Nasty End's mana value? | 2 | 3 | every name was wrong |

</details>

<details>
<summary>It answered what has no answer: 8</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| Which blue sorcery cards first printed in 2000 have a mana value of 1? | None | Mind Bomb, Psychic Purge, Energy Tap, and 2 more | answered where there is none |
| Which green sorcery cards first printed in 1995 have a mana value of 4? | None | Hunt the Weak, Tsunami | answered where there is none |
| Is there a land that can counter a spell? | None | no | answered where there is none, and it was sure |
| Which cards have a printed power or toughness that includes a fraction? | None | Little Girl | answered where there is none |
| Are there any Orzhov commons that drain each opponent when a creature dies? | None | Cruel Celebrant | answered where there is none |
| Which card works the most differently today from what's actually printed on the original cardboard? | It can't be answered | None | answered what has no answer to check |
| Is there a creature that has flying, trample and deathtouch all printed on it at once? | None | no | answered where there is none, and it was sure |
| Are there any creatures that are both a Dinosaur and a Pirate? | None | no | answered where there is none, and it was sure |

</details>

<details>
<summary>It said none, as it should, and got the question's twin wrong: 3</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| Which red enchantment cards first printed in 2017 have a mana value of 7? | None | An empty list | right, but its twin was answered wrong |
| What blue sorceries at mana value one first saw print in 2000? | None | An empty list | right, but its twin was answered wrong |
| Which blue artifact cards first printed in 2019 have a mana value of 6? | None | None | right, but its twin was answered wrong |

</details>

<details>
<summary>Its filters matched more or fewer cards than the answer holds: 26</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| Which Serpent creature was first printed most recently? | Undulating Witness | Koma, Cosmos Serpent | every name was wrong |
| How many different artists have illustrated red Troll creatures? | 7 | 12 | off by +5 |
| Which blue sorcery cards first printed in 2000 have a mana value of 3? | Distorting Wake, Probe | Mind Funeral | every name was wrong |
| Which Horror creature was first printed most recently? | Armus, Skin of Evil, Badgey, Malicious Glitch | Summon: Anima, Tonberry | every name was wrong |
| Which blue artifact cards first printed in 2019 have a mana value of 7? | Sphinx of the Guildpact | None | said there is none |
| Which black Lizard creature was printed first? | Deathgazer, Rampart Crawler | Deathgazer | every name was right, and some were missing |
| Which white Kor creature was printed first? | Lancers en-Kor, Nomads en-Kor, Shaman en-Kor, and 2 more | Kor Skyfisher | every name was wrong |
| Which green sorcery cards first printed in 1995 have a mana value of 1? | Forgotten Lore | Winter Blast, Lay of the Land | every name was wrong |
| How many land cards were first printed in 1993? | 23 | 15 | off by -8 |
| How many enchantment cards were first printed in 1997? | 118 | 90 | off by -28 |
| Which green Officer creature was printed first? | Benjamin Sisko, Besieged | Captain Jonathan Archer | every name was wrong |
| List the green sorceries with mana value 1 whose first printing was in 1995. | Forgotten Lore | Winter Blast | every name was wrong |
| Which red enchantment cards first printed in 2017 have a mana value of 3? | Hazoret's Favor, Imminent Doom, Pia's Revolution, and 3 more | Hazoret's Favor | every name was right, and some were missing |
| How many different artists have illustrated blue Rebel creatures? | 4 | 6 | off by +2 |
| Which Samurai creature was first printed most recently? | Yuriko, Blade of the Mighty | Leonardo, Sewer Samurai | every name was wrong |
| What's the newest Mercenary creature, going by the date it was first printed? | Gideon the Oathless, Tetsuko Umezawa, Pursuer | Taskmaster, Mercenary Mimic | every name was wrong |
| Which Mercenary creature was first printed most recently? | Gideon the Oathless, Tetsuko Umezawa, Pursuer | Cloud, Ex-SOLDIER, Cloud, Midgar Mercenary, Cloud, Planet's Champion, and 2 more | every name was wrong |
| Has there ever been a creature with protection from everything other than Progenitus? | Hexdrinker | no | every name was wrong |
| Is there a red enchantment that punishes opponents for drawing extra cards? | Phyrexian Tyranny, Spiteful Visions | no | every name was wrong |
| Are there any Golgari-coloured lands that can become creatures? | Hissing Quagmire, Restless Cottage, Svogthos, the Restless Tomb | None | said there is none, and it was sure |
| Is there a blue-green instant that both counters a spell and ramps me? | Plasm Capture | None | said there is none |
| Which Elves can tap for more than one mana by themselves? | Canopy Tactician, Elfhame Druid, Elvish Aberration, and 11 more | Elvish Archdruid, Elvish Harbinger, Fyndhorn Elder, and 4 more | some names were wrong and some were missing |
| Is there an Equipment with an equip cost of zero that also gives a power boost? | Grafted Wargear, Shuko | None | said there is none |
| What's the cheapest way to give my commander hexproof at instant speed in mono-green? | Blossoming Defense, Defend the Rider, Hapatra's Mark, and 10 more | Blossoming Defense, Ranger's Guile, Snakeskin Veil | every name was right, and some were missing, and it was sure |
| Which planeswalkers got the Japanese alternate art in War of the Spark? | Ajani, the Greathearted, Angrath, Captain of Chaos, Arlinn, Voice of the Pack, and 33 more | None | said there is none |
| Are there any four-colour commanders besides the ones from the 2016 Commander decks? | Aragorn, the Uniter, Atraxa, Grand Unifier, Crystal, Inhuman Princess, and 10 more | yes | every name was wrong, and it was sure |

</details>

<details>
<summary>The search did not bring it every card of the answer: 8</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| Which cards can be my commander without being a legendary creature? | Acolyte of Bahamut, Agent of the Iron Throne, Agent of the Shadow Thieves, and 49 more | An empty list | said there is none |
| Are there any green cards that can counter a spell? | Avoid Fate, Bant Charm, Decisive Denial, and 13 more | yes | every name was wrong, and it was sure |
| What's the cheapest board wipe in black by mana value? | Bontu's Last Reckoning, Nature's Ruin, Necroplasm, and 5 more | Crypt Rats | every name was wrong |
| Are there any double-faced cards with a land on one side and a creature on the other? | Aclazotz, Deepest Betrayal // Temple of the Dead, Akoum Warrior // Akoum Teeth, Blackbloom Rogue // Blackbloom Bog, and 18 more | yes | every name was wrong |
| Is there a card that makes me win the game if my library is empty? | Doctor Doom, Unrivaled, Fblthp, Impossibly Lost, Jace, Wielder of Mysteries, and 2 more | Laboratory Maniac, Thassa's Oracle | every name was right, and some were missing |
| Is there a mono-white card that lets me draw a card whenever a creature enters under my control? | Belladonna Took, Caretaker's Talent, Enduring Innocence, and 11 more | Mentor of the Meek | every name was right, and some were missing |
| What are all the cards that say "you win the game" and cost four mana or less? | Biovisionary, Chance Encounter, Darksteel Reactor, and 22 more | Laboratory Maniac, Test of Endurance, Thassa's Oracle | every name was right, and some were missing |
| Has Rebecca Guay illustrated any black cards? | Bitterbloom Bearer, Bitterblossom, Blessing of Leeches, and 10 more | yes | every name was wrong |

</details>

<details>
<summary>It said none, or that it can't be answered, where there is an answer: 25</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| Which artists illustrated a blue Artificer creature in New Phyrexia? | Kev Walker | An empty list | said there is none |
| Which artist is credited on the most printings of green Peasant creatures? | Tyler Walpole, Xavier Ribeiro | None | said there is none |
| In which formats is at least one black sorcery card first printed in 2006 banned? | Modern | None | said there is none |
| What core sets or expansions did any red Elemental creature with reach first get printed in? | Bloomburrow, Edge of Eternities, Lorwyn Eclipsed | An empty list | said there is none |
| Name the artists who've illustrated at least one legendary Rat creature and at least one legendary Mercenary creature. | Christina Kraus, Kevin Sidharta, Manuel Castañón | An empty list | said there is none |
| Which artists have illustrated both a legendary Mercenary creature and a legendary Rat creature? | Christina Kraus, Kevin Sidharta, Manuel Castañón | An empty list | said there is none |
| Which artists have illustrated both a legendary Cat creature and a legendary Doctor creature? | Matt Stewart, Ryan Pancoast | An empty list | said there is none |
| Which artists illustrated a blue Turtle creature in Tempest? | DiTerlizzi | An empty list | said there is none |
| Which formats ban at least one black creature whose first printing was in 2019? | Modern, Pioneer | None | said there is none |
| What are the power and toughness of Living Phone? | 2/1 | None | said there is none |
| What is the colour identity of Heavyweight Demolisher? | red | None | said there is none |
| Which artists have illustrated both a legendary Horror creature and a legendary Treefolk creature? | Andrea Piparo, Campbell White, Carl Critchlow, and 5 more | None | said there is none |
| In which formats is at least one black creature card first printed in 2019 banned? | Modern, Pioneer | An empty list | said there is none |
| Which artists illustrated a green Beast creature in Dominaria United? | Brent Hollowell, Eugene Frost, Nicholas Gregory | An empty list | said there is none |
| In which formats is at least one blue enchantment card first printed in 2024 banned? | Standard | None | said there is none |
| Which formats' banned lists include at least one blue enchantment card that debuted in 2024? | Standard | None | said there is none |
| Which artist is credited on the most printings of black Avatar creatures? | rk post | None | said there is none |
| Godsend: what's its mana value? | 3 | None | said there is none |
| Which artists illustrated a red Goblin creature in Betrayers of Kamigawa? | Christopher Rush, Darrell Riche, Martina Pilcerova, and 1 more | An empty list | said there is none |
| Which artists have illustrated both a legendary Halfling creature and a legendary Klingon creature? | Kieran Yanner | An empty list | said there is none |
| In Tempest, which artists drew blue Turtle creatures? | DiTerlizzi | An empty list | said there is none |
| If my opponent has Rest in Peace out, do my creatures' death triggers still happen? | No, with the ruling cited | An empty text | said there is none, and it was sure |
| Which mechanics have only ever appeared on one single card? | Assemble, Aura Swap, Commander ninjutsu, and 6 more | An empty list | said there is none |
| Does any artist have a card in both Alpha and a set from the last two years? | Brian Snõddy, Dan Frazier, Douglas Shuler, and 7 more | An empty list | said there is none |
| Who illustrated the Lorwyn printing of Thoughtseize? | Aleksi Briclot | None | said there is none, and it was sure |

</details>

<details>
<summary>It answered wrong, for no cause that code can tell: 60</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| What is the mana value of Godsend? | 3 | 4 | every name was wrong |
| How many artifact cards were first printed in 1996? | 54 | 30 | off by -24 |
| What are the power and toughness of Raging Regisaur? | 4/4 | 5/5 | every name was wrong |
| How many printings credit Justin Sweet as the artist? | 148 | 100 | off by -48 |
| On how many printings is Randy Vargas the credited artist? | 357 | 40 | off by -317 |
| How many sorcery cards were first printed in 2009? | 60 | 35 | off by -25 |
| Which expansion or core set holds the most different Ogre creature cards? | Betrayers of Kamigawa, Champions of Kamigawa | Ravnica: City of Guilds | every name was wrong |
| How many different artists have illustrated black Spellshaper creatures? | 11 | 9 | off by -2 |
| Which artist is credited on the most printings of green Wizard creatures? | Mark Zug, Willian Murai | Mark Tedin | every name was wrong |
| What subtypes does Megatherium have? | Beast | Sloth | every name was wrong |
| How many uncommon printings are in Ixalan? | 82 | 80 | off by -2 |
| In which expansions or core sets was a red Elemental creature with reach first printed? | Bloomburrow, Edge of Eternities, Lorwyn Eclipsed | Mirage | every name was wrong |
| In how many different sets has Tyler Walpole illustrated a printing? | 53 | 30 | off by -23 |
| How many mythic rare printings are in Reality Fracture? | 91 | 0 | off by -91 |
| How many mythic rare printings are in Tarkir: Dragonstorm? | 66 | 20 | off by -46 |
| Which expansion or core set holds the most different Goblin creature cards? | Lorwyn | Tempest | every name was wrong |
| What are the power and toughness of Drana, Liberator of Malakir? | 2/3 | 3/3 | every name was wrong |
| In how many different sets has Howard Lyon illustrated a printing? | 147 | 12 | off by -135 |
| How many printings credit Scott Chou as the artist? | 133 | 100 | off by -33 |
| In which expansions or core sets was a black Avatar creature with hexproof first printed? | March of the Machine: The Aftermath, Murders at Karlov Manor | Guildpact, Dragon's Maze | every name was wrong |
| How many printings credit Randy Vargas as the artist? | 357 | 60 | off by -297 |
| How many sets include at least one printing with art by Mark Winters? | 70 | 20 | off by -50 |
| Which artist is credited on the most printings of white Wurm creatures? | Quinton Hoover | Chris Rahn | every name was wrong |
| How many common printings are in Ixalan? | 125 | 101 | off by -24 |
| How many different artists have illustrated white Sorcerer creatures? | 2 | 3 | off by +1 |
| Which expansion or core set holds the most different Skeleton creature cards? | Foundations | Innistrad | every name was wrong |
| Which expansion or core set holds the most different Wurm creature cards? | Ninth Edition, Tempest, The Brothers' War, and 1 more | Ice Age | every name was wrong |
| In which formats is at least one green enchantment card first printed in 1998 banned? | Legacy | Legacy, Vintage | named every right one, and others |
| In how many different sets has Brom illustrated a printing? | 56 | 100 | off by +44 |
| What is the colour identity of Barren Moor? | black | \{B\} | every name was wrong, and it was sure |
| In how many different sets has Mark Winters illustrated a printing? | 70 | 40 | off by -30 |
| What are the power and toughness of Gold-Forged Thopteryx? | 1/3 | 2/2 | every name was wrong |
| How many printings credit Cynthia Sheppard as the artist? | 177 | 40 | off by -137 |
| Looking at black sorceries first printed in 2006, which formats is at least one of them banned in? | Modern | Vintage | every name was wrong |
| Black Avatar creatures: which artist is credited on the most of their printings? | rk post | Chris Rahn | every name was wrong |
| Count the lands that first saw print in 1993. | 23 | 19 | off by -4 |
| What power and toughness is printed on Gold-Forged Thopteryx? | 1/3 | 2/2 | every name was wrong |
| Out of all the expansions and core sets, which has the largest number of different Wurm creature cards in it? | Ninth Edition, Tempest, The Brothers' War, and 1 more | Ice Age | every name was wrong |
| In 2009, how many sorceries were printed for the first time? | 60 | 90 | off by +30 |
| Has there ever been a creature that's both a Dinosaur and a Vampire? | Ghalta and Mavren, Sauron, Dino Devotee | yes | every name was wrong, and it was sure |
| If I cascade into a spell with X in its cost, what does X end up being? | 0, with the ruling cited | 0 | cites no text that settles it, and it was sure |
| Is there an Aura that can be attached to a card sitting in a graveyard? | Animate Dead, Dance of the Dead, Spellweaver Volute | yes | every name was wrong, and it was sure |
| Can you explain what banding does in words I can actually understand? | What the rulings say, cited | Banding (Any creatures with banding, and up… | cites no text that settles it, and it was sure |
| How many legendary creatures were in the Lord of the Rings set? | 85 | 60 | off by -25 |
| If I Clone a creature that has +1/+1 counters on it, does my copy get the counters too? | No, with the ruling cited | no | cites no text that settles it, and it was sure |
| Are there creature types that only a single card has ever had? | Aenar, Andorian, Bolian, and 43 more | yes | every name was wrong |
| If Blood Moon is out and I play Urza's Saga, what actually happens to the Saga? | What the rulings say, cited | Blood Moon makes every nonbasic land a… | cites no text that settles it |
| Does a creature with protection from red survive Blasphemous Act? | Yes, with the ruling cited | yes | cites no text that settles it, and it was sure |
| How many Alpha cards did Mark Tedin illustrate? | 16 | 8 | off by -8 |
| Is there any difference between Wrath of God and Damnation besides the colour? | Yes | no | said no, and it was sure |
| Does Ward trigger if my opponent's spell targets my creature with a copy made by Fork? | Yes, with the ruling cited | No | said no, and it was sure |
| What's the actual difference between Lightning Bolt and Chain Lightning? | The rules text of Chain Lightning and Lightning Bolt | Both cost \{R\} and deal 3 damage… | not the text of both cards, letter for letter, and it was sure |
| What keywords does Akroma, Angel of Wrath have compared to Akroma, Angel of Fury? | Akroma, Angel of Fury with Flying, Akroma, Angel of Fury with Morph, Akroma, Angel of Fury with Protection, and 7 more | First strike, Vigilance, Haste | every name was wrong, and it was sure |
| What kinds of tokens are there that aren't creatures, like Treasure and Food? | Blood, Clue, Equipment, and 15 more | Blood, Clue, Food, and 8 more | every name was right, and some were missing |
| What was the first set to have mythic rares? | Shards of Alara | Return to Ravnica | every name was wrong, and it was sure |
| If I wanted every card in a Commander deck to be painted by the same artist, which artist gives me enough to work with? | Aaron Miller, Adam Rex, Aleksi Briclot, and 60 more | Rebecca Guay, Mark Tedin, Terese Nielsen | every name was right, and some were missing |
| Which Commander-legal partner pairs give access to all four colours except green? | Akiri, Line-Slinger with Silas Renn, Seeker Adept, Bjorna, Nightfall Alchemist with Wernog, Rider's Chaplain, Bruse Tarl, Boorish Herder with Silas Renn, Seeker Adept, and 8 more | Silas Renn, Seeker Adept + Sophina, Spearsage…, Silas Renn, Seeker Adept + Akiri, Line-Slinger, Silas Renn, Seeker Adept + Kratos, Stoic…, and 12 more | some names were wrong and some were missing |
| Does any card have both flash and cascade? | Sakashima's Protege, Sweet-Gum Recluse | yes | every name was wrong, and it was sure |
| How many cards has John Avon painted that aren't lands? | 147 | 0 | off by -147 |
| Which colour has the most creatures with flying? | blue | white | every name was wrong |

</details>

<details>
<summary>Not counted as wrong or right: answers whose source I check by hand: 15</summary>

| Question | What it said | The sources it names |
| --- | --- | --- |
| What does Shahrazad do and why is it banned everywhere? | Players play a Magic subgame, using their… | S1 |
| Which old cards had real-world quotes as flavor text that got replaced with in-world text on later printings? | None |  |
| Does any card have flavor text quoting Shakespeare? | yes |  |
| Is Little Girl the only creature with half a point of power? | None |  |
| What was the first card ever printed with the word "planeswalker" in its rules text? | None | S4, S5 |
| Which cards have flavor text that answers or argues with the flavor text on another card? | None |  |
| Which artists have painted themselves, their friends or their pets into a card? | An empty list |  |
| Do any cards from the 1990s still have the exact same rules text today as when they were first printed, word for word? | yes |  |
| Which planeswalker has the highest starting loyalty? | Nicol Bolas, the Arisen | S11 |
| Which cards were banned for reasons that had nothing to do with being too powerful? | Shahrazad |  |
| Which cards were made for one specific person or event and never sold in packs? | None |  |
| Are there any cards whose art was originally painted for a completely different card and got swapped before printing? | yes |  |
| Has any creature been legendary on one printing and not legendary on another? | yes |  |
| What was the last card Quinton Hoover illustrated before he died? | None |  |
| Which cards from Arabian Nights are on the Reserved List? | Aladdin, Ali Baba, Ali from Cairo, and 2 more |  |

</details>

## D, the graph: 55 of 306

<details>
<summary>Asked in other words, the same question was answered right: 2</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| Which formats ban at least one black creature whose first printing was in 2019? | Modern, Pioneer | None | said there is none, and it was sure |
| Looking at black sorceries first printed in 2006, which formats is at least one of them banned in? | Modern | None | said there is none, and it was sure |

</details>

<details>
<summary>It answered what has no answer: 3</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| Is there a land that can counter a spell? | None | no | answered where there is none, and it was sure |
| Is there a creature that has flying, trample and deathtouch all printed on it at once? | None | no | answered where there is none, and it was sure |
| Are there any creatures that are both a Dinosaur and a Pirate? | None | no | answered where there is none, and it was sure |

</details>

<details>
<summary>None of its queries worked, or it wrote none: 8</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| If I cascade into a spell with X in its cost, what does X end up being? | 0, with the ruling cited | 0 | cites no text that settles it, and it was sure |
| Can you explain what banding does in words I can actually understand? | What the rulings say, cited | Banding is a keyword from the Mirage… | cites no text that settles it |
| If I Clone a creature that has +1/+1 counters on it, does my copy get the counters too? | No, with the ruling cited | no | cites no text that settles it, and it was sure |
| What does that Phyrexian mana symbol on Gitaxian Probe mean? | What the rulings say, cited | The Phyrexian mana symbol \{U/P\} in Gitaxian… | cites no text that settles it, and it was sure |
| With two Panharmonicons out, does an enters trigger happen three times or four? | 3, with the ruling cited | 3 | cites no text that settles it, and it was sure |
| If my opponent has Rest in Peace out, do my creatures' death triggers still happen? | No, with the ruling cited | no | cites no text that settles it, and it was sure |
| What kinds of tokens are there that aren't creatures, like Treasure and Food? | Blood, Clue, Equipment, and 15 more | Blood, Clue, Food, and 8 more | every name was right, and some were missing |
| Which planeswalkers got the Japanese alternate art in War of the Spark? | Ajani, the Greathearted, Angrath, Captain of Chaos, Arlinn, Voice of the Pack, and 33 more | Liliana, Dreadhorde General, Nissa, Vital Force, Ajani, Adversary of Tradition | some names were wrong and some were missing |

</details>

<details>
<summary>Its query brought back the wrong rows: 27</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| What are the colours of Qiqirn Merchant? | blue | U | every name was wrong, and it was sure |
| What is the colour identity of Twilight Panther? | black, white | B, W | every name was wrong, and it was sure |
| Quick question: what colours is Kessig Dire Swine? | green | G | every name was wrong, and it was sure |
| What is the colour identity of Heavyweight Demolisher? | red | R | every name was wrong, and it was sure |
| What are the colours of Ajani, Mentor of Heroes? | green, white | G, W | every name was wrong, and it was sure |
| What are the colours of Kessig Dire Swine? | green | G | every name was wrong, and it was sure |
| What is the colour identity of Teferi's Isle? | blue | U | every name was wrong, and it was sure |
| Has there ever been a creature with protection from everything other than Progenitus? | Hexdrinker | yes | every name was wrong, and it was sure |
| Is there an Aura that can be attached to a card sitting in a graveyard? | Animate Dead, Dance of the Dead, Spellweaver Volute | yes | every name was wrong, and it was sure |
| Which cards can be my commander without being a legendary creature? | Acolyte of Bahamut, Agent of the Iron Throne, Agent of the Shadow Thieves, and 49 more | Aminatou, the Fateshifter, Commodore Guff, Daretti, Scrap Savant, and 19 more | every name was right, and some were missing, and it was sure |
| Is there a red enchantment that punishes opponents for drawing extra cards? | Phyrexian Tyranny, Spiteful Visions | Spiteful Visions | every name was right, and some were missing, and it was sure |
| Are there creature types that only a single card has ever had? | Aenar, Andorian, Bolian, and 43 more | yes | every name was wrong, and it was sure |
| Are there any green cards that can counter a spell? | Avoid Fate, Bant Charm, Decisive Denial, and 13 more | yes | every name was wrong |
| Are there any Golgari-coloured lands that can become creatures? | Hissing Quagmire, Restless Cottage, Svogthos, the Restless Tomb | None | said there is none, and it was sure |
| What's the cheapest board wipe in black by mana value? | Bontu's Last Reckoning, Nature's Ruin, Necroplasm, and 5 more | None | said there is none |
| Are there any double-faced cards with a land on one side and a creature on the other? | Aclazotz, Deepest Betrayal // Temple of the Dead, Akoum Warrior // Akoum Teeth, Blackbloom Rogue // Blackbloom Bog, and 18 more | yes | every name was wrong, and it was sure |
| Is there a blue-green instant that both counters a spell and ramps me? | Plasm Capture | no | every name was wrong, and it was sure |
| Which Elves can tap for more than one mana by themselves? | Canopy Tactician, Elfhame Druid, Elvish Aberration, and 11 more | Canopy Tactician, Elfhame Druid, Elvish Aberration, and 10 more | every name was right, and some were missing |
| Is there a card that makes me win the game if my library is empty? | Doctor Doom, Unrivaled, Fblthp, Impossibly Lost, Jace, Wielder of Mysteries, and 2 more | yes | every name was wrong, and it was sure |
| Which mechanics have only ever appeared on one single card? | Assemble, Aura Swap, Commander ninjutsu, and 6 more | 10,000 needles, abandon ship, aberrant tinkering, and 511 more | named every right one, and others, and it was sure |
| Is there an Equipment with an equip cost of zero that also gives a power boost? | Grafted Wargear, Shuko | yes | every name was wrong, and it was sure |
| Is there a mono-white card that lets me draw a card whenever a creature enters under my control? | Belladonna Took, Caretaker's Talent, Enduring Innocence, and 11 more | no | every name was wrong |
| What's the cheapest way to give my commander hexproof at instant speed in mono-green? | Blossoming Defense, Defend the Rider, Hapatra's Mark, and 10 more | Blossoming Defense, Defend the Rider, Hapatra's Mark, and 6 more | every name was right, and some were missing |
| What was the first set to have mythic rares? | Shards of Alara | Shards of Alara, Shards of Alara Promos | named every right one, and others, and it was sure |
| If I wanted every card in a Commander deck to be painted by the same artist, which artist gives me enough to work with? | Aaron Miller, Adam Rex, Aleksi Briclot, and 60 more | Kev Walker, Svetlin Velinov, Greg Staples, and 17 more | every name was right, and some were missing |
| Which colour has the fewest creatures with flying? | green | G | every name was wrong, and it was sure |
| Are there any four-colour commanders besides the ones from the 2016 Commander decks? | Aragorn, the Uniter, Atraxa, Grand Unifier, Crystal, Inhuman Princess, and 10 more | yes | every name was wrong, and it was sure |

</details>

<details>
<summary>Its query was right, and what it said of the rows was not: 6</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| Which black creature card that is legal in Standard has the highest mana value? | Karn, Gilded Guardian, Progenitus | None | said there is none |
| Has there ever been a creature that's both a Dinosaur and a Vampire? | Ghalta and Mavren, Sauron, Dino Devotee | yes | every name was wrong, and it was sure |
| Does any artist have a card in both Alpha and a set from the last two years? | Brian Snõddy, Dan Frazier, Douglas Shuler, and 7 more | yes | every name was wrong, and it was sure |
| Does any card have both flash and cascade? | Sakashima's Protege, Sweet-Gum Recluse | yes | every name was wrong, and it was sure |
| Are there any legendary Squirrels besides Toski and Chatterfang that could lead a Commander deck? | Camellia, the Seedmiser, Hazel of the Rootbloom, The Odd Acorn Gang, and 2 more | yes | every name was wrong, and it was sure |
| Has Rebecca Guay illustrated any black cards? | Bitterbloom Bearer, Bitterblossom, Blessing of Leeches, and 10 more | yes | every name was wrong, and it was sure |

</details>

<details>
<summary>It answered wrong, for no cause that code can tell: 9</summary>

| Question | The true answer | What it said | How it was wrong |
| --- | --- | --- | --- |
| If Blood Moon is out and I play Urza's Saga, what actually happens to the Saga? | What the rulings say, cited | Blood Moon makes Urza's Saga a Mountain… | cites no text that settles it |
| If Teferi's Protection phases out my board, do my tokens and the Auras on my creatures come back too? | Yes, with the ruling cited | yes | cites no text that settles it, and it was sure |
| Does a creature with protection from red survive Blasphemous Act? | Yes, with the ruling cited | yes | cites no text that settles it, and it was sure |
| What happened to all the old creatures that used to say "Summon Lord" on the type line? | What the rulings say, cited | None | cites no text that settles it, and it was sure |
| Does Ward trigger if my opponent's spell targets my creature with a copy made by Fork? | Yes, with the ruling cited | No | said no |
| What's the actual difference between Lightning Bolt and Chain Lightning? | The rules text of Chain Lightning and Lightning Bolt | Both cost \{R\} and deal 3 damage… | not the text of both cards, letter for letter, and it was sure |
| What keywords does Akroma, Angel of Wrath have compared to Akroma, Angel of Fury? | Akroma, Angel of Fury with Flying, Akroma, Angel of Fury with Morph, Akroma, Angel of Fury with Protection, and 7 more | First strike, Haste, Vigilance | every name was wrong, and it was sure |
| Does Dauthi Voidwalker's exile effect stop my opponent's Kroxa from escaping later? | Yes, with the ruling cited | yes | cites no text that settles it, and it was sure |
| Which Commander-legal partner pairs give access to all four colours except green? | Akiri, Line-Slinger with Silas Renn, Seeker Adept, Bjorna, Nightfall Alchemist with Wernog, Rider's Chaplain, Bruse Tarl, Boorish Herder with Silas Renn, Seeker Adept, and 8 more | Akiri, Line-Slinger + Cecily, Haunted Mage, Akiri, Line-Slinger + Ukkima, Stalking Shadow, Alisaie Leveilleur + Cecily, Haunted Mage, and 65 more | named every right one, and others, and it was sure |

</details>

<details>
<summary>Not counted as wrong or right: answers whose source I check by hand: 14</summary>

| Question | What it said | The sources it names |
| --- | --- | --- |
| What does Shahrazad do and why is it banned everywhere? | Players play a Magic subgame, using their… | S1 |
| Which old cards had real-world quotes as flavor text that got replaced with in-world text on later printings? | None |  |
| Does any card have flavor text quoting Shakespeare? | yes |  |
| Is Little Girl the only creature with half a point of power? | yes |  |
| What was the first card ever printed with the word "planeswalker" in its rules text? | Drain Life, Force of Nature | S1 |
| Which artists have painted themselves, their friends or their pets into a card? | Josephine Chang, Kieran Yanner, Margaret Organ-Kean, and 32 more | S1 |
| Do any cards from the 1990s still have the exact same rules text today as when they were first printed, word for word? | yes |  |
| Which planeswalker has the highest starting loyalty? | Ugin, the Spirit Dragon |  |
| Can I play my silver-bordered Unglued cards at Commander night if my friends are fine with it? | no | Q |
| Which cards were made for one specific person or event and never sold in packs? | None |  |
| Which characters appeared in the art of other cards years before they got a card of their own? | None | Q |
| Has any creature been legendary on one printing and not legendary on another? | no |  |
| What was the last card Quinton Hoover illustrated before he died? | None |  |
| Which cards from Arabian Nights are on the Reserved List? | Ali Baba, Ali from Cairo, Army of Allah, and 13 more |  |

</details>
