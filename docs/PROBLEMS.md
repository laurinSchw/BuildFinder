# Problems and caveats

## True today

- **No build was tried in the game.** All numbers come from Path of Building 2 (version 0.28.0), our corrections and our own rules.
- **"Best" means the best that was found.** The search does not try everything. In the made-up test game one of 32 seeds got stuck at about half of the best score. In the real game the same Flameblast search ended a third lower with another seed. For a skill that matters it pays to search more than once (`--seed 1`, `--seed 2`).
- **The new numbers cannot be compared with the old guides.** Those used rings from the Genesis tree and Runeforged weapons, which are not allowed here without the option for them.
- **Surprising winners have to be checked by hand.** The search also finds the mistakes of Path of Building. That is why the table below keeps growing. This is most of all true for a request without a skill: it compares all of them, and the one that is counted too high has the best chance to win.
- **The comparison with real players is small.** Eight skills, one search each ([VALIDATION.md](VALIDATION.md)).
- **Very high values are not proven.** Flameblast (7.9M DPS) comes mostly from one ignite and Viper Strike (2.8M) from poison. No mistake was found in the calculation, but nobody has tried them.
- **Prices are only a hint.** For uniques with random properties the price is that of the cheapest one. Rare items have no price at all. What we say about them is an estimate from their good affixes, see the table below.
- **poe.ninja asks programs for a contact address and a cache of their own.** This program asks once a day at most and names no contact. Whoever gives it to many people should change that.

## Assumptions that move the result

| Assumption | Value | What follows |
|---|---|---|
| Radius of a boss | 1 m | At 0.5 m, skills that rain down lose about half |
| Rolls on items | Middle | Perfect gear of real players stays stronger |
| Affixes on an item | 5, of these 1 to 3 good ones depending on the budget, never the best tier if there are 3 or more, boots always with movement speed | Estimated. Path of Building knows no chances for affixes |
| Price of a rare item | 0.05, 0.3, 3, 30, 150 or 500 divine for 0 to 5 affixes of a good tier, three times as much if one of them is sought after (skill levels, Spirit, attack and cast speed, critical damage, more arrows). Jewels 0.05, 0.3 or 1 for 1 to 3 affixes, Time-Lost jewels 3 more | Estimated, nobody can look it up. Chosen so that an item that a budget allows never costs more than this budget. It decides what a limit for the whole build leaves, and it does not know the base, the other affixes or how old the league is |
| Limit for the whole build | A build above it has half the score at once, and less the dearer it is | Every winner so far was below it. The rule check adds everything up once more on its own |
| Runeforged bases and properties from the Genesis tree | Not allowed, an option allows them (`--exotic`) | Whoever has such items can reach more |
| The same with the option | Every ring or belt, whatever its base, can get caster or minion affixes of the Genesis tree, never both. The 35 affixes that single passives of that tree can give with a chance of 5 % stay out, and so do rare weapons with a Runeforged base | Path of Building puts both branches on all rings and belts. No source says whether they go together or how many of the 35 fit on one item. All but two of the Runeforged weapons belong to a unique |
| Prices of Runeforged and Runemastered uniques | Those of poe.ninja for that base. Nobody has to sell 50 of them, only of the ordinary unique | If there is no price, a budget leaves them out. Forging one yourself can be cheaper |
| Uniques with random properties | At least 10 matching offers, all properties equally likely | poe.ninja counts 10,000 offers at most, so for very common ones the limit is a bit strict |
| Skills that need a Frenzy Charge (Eviscerate, Wind Serpent's Fury) | One charge every 4 seconds from parrying (Frenzied Riposte), three hits per charge for Eviscerate. Bleeding runs out between two uses | Estimated. If the weapon cannot parry, one that can goes into the second weapon set, the guide says so |
| The strongest ignite and the strongest bleeding go on while the player curses or collects infusions | They lose no time, there are only fewer hits to choose from | Estimated. Before, the lost time counted for all damage, which was too little for Comet with ignite |
| Glory and combo | One use every 8 or 4 seconds | Estimated, not measured |
| Living Bomb, Arohongui's Bloodmoon, Flame Breath | Fixed upper limits | Estimated from the text of the gem |
| Collecting infusions | 2 seconds of walking for three of them, without damage in that time | Estimated. They lie under the boss |
| Effective HP above 40,000 | Brings hardly any more points | Or the search collects evasion instead of damage |
| Effective HP | 6 times the average survived hit at most | Catches an old mistake with 372,000 EHP |
| Barrage | Repeats one shot per cooldown | Path of Building doubles every shot. With a high attack speed Barrage is not worth it without Frenzy Charges |
| Freezing Mark and Voltaic Mark | 10 seconds after each time the main skill freezes or electrocutes | A bit strict if a second skill does it |
| Perfect timing (Perfect Strike, Snipe, Gathering Storm) | Works in 75 % of all cases | Estimated |
| Several things that help for a part of the time | Their shares are multiplied | As if they came independently |
| Minion Pact | Never counts | Every use costs a minion 150 % of its own life, nobody can keep that up against a boss. None of 35 characters we looked at uses it |
| Pain Offering | 70 % of the time | Estimated, a boss sometimes destroys the spike |
| Life flask | Half of it pays for skills that cost life | Estimated, the other half has to heal |
| Spells from triggers | As often as Path of Building calculates for a boss with a Power of 20 | For maps see below |
| Mana | Has to last for about 30 seconds of constant fire with an ordinary mana flask | Everybody gets the same flask. The time is estimated |
| Skills from items and passives | Count if they are always on. Sigil of Power, Demon Form and those that passives trigger have rules of their own | All others, which somebody would have to cast, do not count |
| Flasks and charms in an imported build | Stay in the build, their effect does not count | Path of Building shows more if they are switched on there |
| Modifiers typed in by hand and buffs of other players in an imported build | Do not count | The guide says so |
| Rewards of the campaign | Every character has those of the areas up to its level, even if they are missing in an imported build. From level 58 on that is all of them | For new builds the search picks where there is a choice. Who walks ahead of the own level has more |
| Resistances below level 65 | Each finished act takes 10 %, by the level where the next act starts (16, 33, 46, 54, 61), 60 % from level 65 on | The same levels as in Path of Building |
| Items below level 65 | The best tier that the level allows is not counted as a good affix if three better ones exist | Five such affixes on an item are rather lucky for a low level |
| Level of soul cores and idols | None, that is what Path of Building says | A character of level 20 can get some of them, although they drop much later |
| Passive points from the campaign | Two for each of twelve quests, from the level of the area where the quest is | The quests are from a guide on maxroll, the levels from Path of Building. Its own table counts the same four points per act |
| Runic Ward as a cost of the main skill (Scouring Flame, Runic Extraction) | Only as many uses as grow back. Powered by Verisium gets what is left. This ward protects nobody | The full ward at the start of the fight does not count, which is a bit strict |
| Number of minions | As many as the Spirit pays for, packs by the gem, summoned ones by duration and cast time | The number typed into the build only counts for minions that cost Spirit one by one |
| Commands to minions | One per second for all together, each reaches one minion | Estimated |
| Skill of a spectre or companion | Only the one chosen in the build. If it is not its first one and has no known cooldown, every 4 seconds at most | What it really uses is up to the game. The 4 seconds are estimated |
| Bonebreaker of the Skeletal Brutes | Every 8 seconds | Estimated, needs an enemy that is almost stunned |
| Raging Spirits | Two per second if the build has a fire spell, otherwise none | Estimated |
| Dead minions, offerings, buffs of spectres | Minions never die, buffs are always on | Too generous if minions die often |
| Minions whose number nobody knows | Count 0: zombies and Bone Constructs against a boss (need corpses), Wardbound Minions, Azmerian Swarms, Corpse Beetles, Ancestral Spirits. Minions from items and passives only when a build is improved | Too strict, for example for zombies from Power Charges |
| Several kinds of minions | All together. Pain Offering helps every kind as much as that of the main skill | Exact to a few percent, halves the time |
| Spectres and companions in a file from the game | Vaal Guard, like the two strong characters we looked at. For companions the strongest monster for the build. The file names none | The guide says so. Whoever has another one picks it in Path of Building and exports again |
| Number of minions in a file from the game | Always one of each kind, that is what the file says | Whoever has more still sees the filling up as a change. The guide says so |
| More reserved Spirit than the character has | All auras in the file count, also those that are switched off in the game | The damage before is too high then. No change makes it worse |
| More curses in the file than can work at a time | Allowed, but not more than before | The file does not say which ones are used |
| The best skill for a class: who goes on | All skills for three rounds, then 60, 12 and 3 of them | Estimated from a try with 22 skills. Comet came 13th of them for a Gemling Legionnaire, so it would fall out there. Nobody knows whether that is right |
| The same: effective HP in the comparison | Half of what was asked for is enough | Nobody has all of it after so little work. The search for the winner aims for all of it |
| The same: how a skill is used | By the player, never by a trigger | A skill that is only strong when it is triggered can fall out |
| Rigwald's Ferocity in the second weapon set | Counts like in the first | The damage differs from the file, the guide says so |

### The way from level 1

Measured with the same calculator, but for a character that nobody has played. The level from which a skill can be used is a rule of the game. The rest of the table is estimated.

| Assumption | Value | What follows |
|---|---|---|
| Skill gems | An uncut gem has to be at least of the level of the skill's tier. Spectres and tamed beasts have no tier in the data, they count like Tame Beast (22) | A search below that level is refused |
| Support gems | From level 1, 16, 33, 45 and 55 on, the levels of the areas where uncut support gems of level 1 to 5 drop, taken from the wiki. Those without a tier, mostly lineage supports, from 65 on | The game itself has no such limit, a friend or the market can be faster |
| Quality of gems | None up to level 65, then one point for every level up to 20 | Also for new builds below level 85 |
| Sockets for supports | 2, from level 25 on 3, from 55 on 4, from 90 on 5 | The first Jeweller's Orbs drop from 25 and 45 on, and nobody has one for every gem at once |
| Gear of a stage | Rare items with 2 affixes, from level 30 on 3, from 65 on 4. Of what can drop at that level the second best tier, never a good one. No uniques, runes or jewels | Luck with a drop is worth more than most passives |
| What a stage aims for | Resistances from 0 at level 15 up to those of the search at 65, half of the usual effective HP | Decides which affixes come first |
| Enemy of a stage | Path of Building's standard boss | How well a skill clears packs does not count. Look at that before you choose a skill for 40 levels |
| Another skill on the way | Only if it is 25 % better than the last one. The main skill takes over when it has 90 % of the other one | Fewer changes |

### Passives of ascendancies

The rules are taken from the game's own texts, see [ASCENDANCIES.md](ASCENDANCIES.md). What those texts do not say is estimated:

| Assumption | Value | What follows |
|---|---|---|
| A boss hits somebody who dodges | Every 5 seconds | Decides how much Tailwind is there |
| A boss stays heavily stunned | 4 seconds | For Crushing Impacts |
| Open weakness, missing concentration | Averages over the life of the boss | At the start of a fight there is less, at the end more |
| The first and the last blow | Decimating Strike takes 17.5 % of all life, culling the last 5 % | As if the boss had that much less life |
| Whispers of the Flesh | 15 % of the boss's life is reserved | No text leaves bosses out, but we have not seen it in the game |
| Skills that passives trigger | One trigger for each critical hit, no supports, with their mana | Elemental Expression was worth four times the main skill for one real character, by the game's data |
| Eldritch Empowerment | The energy shield recharges half of the time | Estimated |
| Apocalypse | Meteor, hail and lightning come equally often, and the boss stays where they fall | The text only says "one of three". Ailments from them do not count |
| Temper Weapon | 4.5 seconds at the anvil for twelve attacks, and nobody has to move meanwhile | The time is that of Path of Building. A boss that attacks makes it longer |
| Elemental Surge | One surge of each element for an attack, and one of its projectiles hits the boss | The text does not say how many surges one attack takes. Probably too strict for many projectiles |
| Dart Traps | One dart of four hits the boss | They fly in a cross from a hazard that is next to the boss |
| Time Snap | Used right after the last use of the skill | Otherwise a part of the waiting time is lost |
| Mirage Deadeye | The mirage pays the mana for its attacks, which is half as much again | No text says so or denies it. Players write that it needs a second gem of the same skill, and that this works |
| Valour | 40 at most | So says the game's text, Path of Building has 50 |

### Packs of monsters, for builds for maps

Only with the option **What the build is for** on **Maps**, or `--for maps`. Nobody can look these numbers up, they are all estimated, except for the life of a monster and the speed of a character. They are at the top of `packs.py`, the shapes of the skills in `engine/reach.py`.

| Assumption | Value | What follows |
|---|---|---|
| A pack | 12 equal monsters within 3.5 m | An area of more than 3.5 m brings nothing more. At 2 m it hits 4 of them |
| Life of a monster | What Path of Building lists for the level of the character, 85 at most. 36,012 there | Real monsters have more or less, depending on their kind and on the map |
| Rare monsters | One in 4 packs, with 6 times the life | Damage to a single enemy stays worth something. Magic monsters do not exist here |
| Damage beyond the life of a monster | Is lost. Half of the last hit is lost on average, and nothing dies from less than one hit | Attack speed, area and movement speed become worth more than damage once one hit is enough |
| The way to the next pack | 8 m with 3.7 m per second, more with movement speed | Nobody needs less than 2.2 seconds for a pack, or 1.6 with 35 % movement speed. Chosen short, so that movement speed does not decide everything |
| Skills that can be used while walking | What Path of Building says, 30 % of the speed for most. 50 % while minions fight | A bit better than standing still |
| Cooldowns, Glory, mana and life | Come back on the way to the next pack | Hourglass is good for a boss and bad for maps |
| Further projectiles | Half of them find a monster. Several can find the same one | The guide says how many one use hits on average |
| Pierce, chain and fork | 1.2 more monsters behind the first one at most, one for each chain, one for each fork. What the supports take off for later targets counts | Path of Building knows none of these drawbacks |
| A strike | Half of the circle with the range of the weapon | Hits one or two monsters |
| Waves, cones, beams, walls | A list with the shape of about 40 skills, from the texts of the gems | For all others the radius is that of a circle |
| Parts that only hit other monsters | Lightning Arrow (4 beams with 2 chains), Lightning Spear, Ice Shot, Molten Blast, Cluster Grenade, Ember Fusillade | They count in maps and not for a boss |
| Ailments | Work for 2 seconds after the last hit | Poison and bleeding that need longer count for less, an ignite goes on while the player walks on |
| Bolts that rain down | A monster has a radius of 0.5 m, a boss 1 m | Fewer of them hit one monster, but they come down on the whole pack |
| Cast on Critical and the like | One Power for each monster that is hit, instead of 20 | Only half as often as against a boss, even with a skill that hits everybody |
| Shockwave of Boneshatter, explosion of Tasalio's Charge | As often as hits stun or freeze a monster that it has not happened to yet | A boss gets used to it |
| Totems | New ones at every pack | The time until half of them stand is lost |

What does not count although it would help in maps: explosions of heralds and of killed monsters, charges for kills, the 21 supports that need kills or corpses, projectiles that return, skills that move the character (Leap Slam, Flicker Strike), and that stages need not be gathered to the end (Flameblast). Detonate Dead counts as if there was a corpse from the start. Glory and combo come as slowly as against a boss.

## Mistakes of Path of Building and what stops them

| Mistake | Protection |
|---|---|
| Supports that exclude each other count together (Zarokh's Refrain with Zarokh's Revolt) | Forbidden in the search and in the rule check |
| Beams and bolts that only hit other enemies count for a boss (Lightning Arrow) | List of the damage parts that hit a single enemy |
| Bonuses like "if you haven't dealt a critical hit recently" always count (Moment of Truth) | Both cases are calculated, the weaker one counts |
| Damage that needs kills, corpses or a trigger that is not there | Rule `needs` |
| A storm counted as always there, every bolt as a hit | Rules `uptime` and `rain` |
| Every spell counts as an impact although only one comes (Arohongui's Bloodmoon) | Rule `uses` |
| Stacks and states that the build never has (Demon Form, Dark Whispers, weakened enemy) | All settings off, with a test |
| Arc paid only 4 % of its mana, the Blood Mage did not pay life | Rule `sustain` |
| Rare bleeding counted as permanent | Rule `luck` |
| Hammer of the Gods without enough Glory | Rule `uses` |
| Eviscerate counts without a pause although every use needs a Frenzy Charge | Rule `uses` |
| Barrage doubles every shot although it only helps the next one | Rule `empowered` |
| Marks always work, even if the boss is never frozen | Rule `helper`, share of the time from the build-up |
| Without its trigger a triggered skill counts as if somebody used it | A mistake, score 0 |
| Thunderstorm hits once in 500 seconds instead of every 0.5 seconds | Converted |
| Totems count one by one and without their duration | Number and costs come from the skill that places them |
| Drawbacks of supports that Path of Building does not know | Nine have rules of their own, 60 supports stay out |
| "Full DPS" of minions is damage times the number typed in, even if the Spirit is not enough | The number is calculated from the build |
| A spectre always costs 50 Spirit and a companion nothing as long as its gem was not shown | The costs of the monster are set, with a test |
| Supports are checked against the gem and not against what the monster does (Controlled Destruction made the bite of a wolf 41 % stronger) | Only supports that fit the used skill count |
| "If you have hit recently" for minions (Emboldening Lead) is true as soon as the minion hits | Only counts if the build has a damage skill of its own |
| Four spectres without an attack time attack 30 times per second (Firebreather, Riptide, Krell Throatgnasher, Blackbark Demolisher) | One attack every 1.5 seconds at most, estimated |
| Explosions of dying minions count without a pause (Minion Instability, Explosive Demise) | Rule `needs` |
| Items and gems count fully even if the character lacks the attributes for them | Costs score, and the guide says so. If an improvement causes it, the page shows it as an error |
| An item needs at least the level of its runes, nobody checks that | Only runes the character can use, in the search and in the rule check |
| Kurgal's Leash counts as if somebody gave commands without a pause | Stays out of the search |
| With the passive Grasping Wounds (Blood Mage) a character lives on after a deadly hit, the EHP was up to ten times too high. The Blood Mage won nearly every search | The hit is deadly again, with a test |
| Traps fly as fast as the hand can throw, their cooldown does not count (3 to 10 times too much damage) | One throw per cooldown at most, and each costs mana |
| For ailments the best of many hits counts, even if the skill can rarely be used | Rule `roll`: only as many hits as there really are |
| Two sceptres at a time and mixed pairs of weapons are allowed | Allowed is only what one of 248,356 characters on poe.ninja wears, the whole list is in the test |
| A normal body armour is not enforced for the Smith of Kitava | Enforced in the search and in the rule check |
| Axes, claws and flails are in the data but not in the game yet | Not offered |

## Our own mistakes and what stops them

| Mistake | Protection |
|---|---|
| Charges that the main skill spends still counted as there | Test with a skill that spends them |
| At first there was no mana flask, no second weapon and only the first damage part of each skill. That only came out in the comparison with strong characters | List of mechanics in MECHANICS.md, a test for every skill that is offered |
| A long search needed 9 GB of memory | Only what is needed stays of each measurement |
| Buffs that were tried stayed in the build | Builds cannot be changed |
| A skill from a passive did not count in the first measurement | A test measures in another order and with a new process |
| After a foreign build was measured the next one wore its gear | Everything is emptied afterwards, with a test |
| A support that only works alone blocked five normal ones | Several sets of supports side by side, compared with a complete search |
| A unique that needs two passives at a time was never found | Passives are also tried in pairs, test in the made-up game |
| Every rare item had five affixes of the second best tier, and Megalomaniac exactly the two best passives | Limits for good affixes and for offers, in the search and in the rule check |
| Two or three "Legacy of" runes in one build, the game allows one | Runes with a common limit count together, in the search and in the rule check |
| Two programs wrote the same file at the first start and one stopped | The swap is repeated, test with three processes |
| Three different Two-Stone Rings have the same name, the program only knew one of them by chance | Each kind is a base of its own, also for seven other names, with a test |
| For Spark and Ember Fusillade chance decided whether the gem or an item's skill of the same name was meant | The name always means the ordinary gem, game data read three times must be equal |
| Import codes lost the choice on passives like Projectile Proximity Specialisation, Path of Building then counted all versions | Test for every choice, and every search loads its own code to check it |
| The result depended on how many processes calculate | Fixed step size, test with one and seven processes |
| Each process needed more than 1 GB, with 16 the memory was full | Old items are thrown away regularly, with a test |
| Summon Spectre was taken for an aura and offered as a buff | Minions are marked as such, with a test |
| A second curse that the game does not allow | Hard rule, score 0 |
| The search hung for classes with many branches | Fixed budget of measurements for each step |
| A good skill or class was thrown out too early | Halved step by step instead of a fixed choice at the start |
| Skills that gather stages counted with one stage (Flameblast with 1 of 10) | All stages, plus the time after letting go, with a test |
| The import code lacked Rage, Withered, charges and infusions, so Path of Building showed much less than we did | They are settings in the code, with a test |
| A gem that lacked attributes was thrown out at once. One build ended with a single gem and 213 idle Spirit | Attributes are moved before the gem is judged, with a test |
| Every build below level 65 took the Rune of the Prism (more resistances, but a lower maximum) and then never reached 75 % | Not offered below level 90 if the aim is above what it allows, with a test |
| A staff had +4 to fire and +4 to cold spells. Spell affixes of two elements exclude each other in the game | Rule in the search and in the rule check, with a test |
| The search ended in the middle of a change, single places were not at their best. An orderly round brought 33 to 96 % more score for four finished builds | Every search ends with this round now |
| Armour that hits break never counted for attacks, because their damage is in another place | With a test |
| The search put affixes on the normal armour of the Smith of Kitava | The rule check refused the build, now the search does not do it any more, with a test |
| Supercharged Slam counted twice: Path of Building has the impact and three aftershocks in the number of each of its two parts, and we added both | One part counts, with a test. The comparison of all skills brought it to light |
| The guide did not name the effects of the ascendancy although they counted | A test follows them from the measurement to the guide |
| For skills that spend charges the import code lacked Rage and everything else we found out, and the guide the effects of the ascendancy | With a test |
