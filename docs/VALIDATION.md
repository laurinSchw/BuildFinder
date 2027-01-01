# Test with unknown characters

Written on 2026-12-30, before any of these characters was opened. The rules are frozen at commit `ad24a9d`: until the
results are written down here, nobody changes `bridge.lua`, `realism.py`, `check.py` or the measuring part of
`engine/__init__.py`. Errors that turn up go on the list at the end and are fixed afterwards.

## Why

The rules were written while looking at ten strong characters. A comparison with the same ones cannot show whether the
rules only fit them. And both sides of the comparison were calculated with our own rules, so a mistake in them stays hidden.

## Which skills

Drawn with `random.Random(20261230)` from the main skills that poe.ninja lists in Conquerors of Wraeclast and that the
Build Finder offers, eight of the 61 with at least 1 % of all characters and seven of the 81 with 0.2 to 0.9 %. Left out
before the draw because they were used to write or try the rules: Comet, Lightning Arrow, Eviscerate, Summon Spectre,
Leap Slam, Boneshatter, Shockchain Arrow, Sandblast, Dark Consequences, Earthquake, Chaos Bolt, Chayula's Grasp.

- **Often used:** Incendiary Shot, Blazing Vortex, Thunderstorm, Blade Conduit, Blade of Night, Flameblast, Tornado, Charged Slash
- **Rarely used:** Falling Thunder, Galvanic Rounds, Glacial Lance, Soulrend, Summon Infernal Hound, Wave of Frost, Molten Forge
- **In reserve, in this order:** Viper Strike, Oil Grenade, Ice Nova, Tear Through Reality, Contagion / Rain of Arrows,
  Skeletal Arsonist, Shattering Palm, Oil Barrage, Grim Pillars

## Which characters

One for each skill, level 96, in the order of the website. It is the first one whose strongest skill is the drawn one,
by the damage that poe.ninja shows. If none of the first five fits, the next skill in reserve takes its place. Names and files stay
out of this repository.

*How the pages were opened:* one after the other in a normal browser, with a few seconds between them, about 95 characters in all three rounds.
Small scripts did the clicking. poe.ninja offers other programs only its prices, so this should not become a habit.

*Changed while choosing, before anything was measured:* the drawn skill has to deal at least 50k damage per second on
poe.ninja. Without that the first five were almost always characters that use it only beside their main skill.

## What is measured

1. **Is the character possible?** Our rule check has to accept every real character. Files list auras that the player
   has switched off, so the Spirit that Path of Building itself shows as missing is allowed.
2. **Damage and effective HP, three times:** the numbers in the exported file (calculated by Path of Building without us), Path of
   Building against our enemy without our rules, and our own numbers. Wherever ours are less than half or more than twice
   as high as those in the file, the rule or setting that causes it is named.
3. **The search:** it only gets the name of the skill, with level 96, medium budget, effort "quick" and all classes. Both builds
   are judged by the same rules. The score counts, damage and effective HP are shown too.
4. **Do people play it like that?** The class that the search picks is compared with the classes that players of this skill pick.

## What we expect if the program works

| Question | Passed if |
| --- | --- |
| Possible | all 15 characters are accepted |
| Damage | at most 3 of 15 differ by more than a factor of 2 without a good reason |
| Search | at least 10 of 15 found builds reach the score of the character |
| Class | in at least 8 of 15 the class is one of the five that players of the skill pick most |

A search that beats a real character by far is not a success by itself. Every found build with more than three times the score is
checked by hand for mistakes in the rules.

## Which skills it became

Blazing Vortex, Thunderstorm, Blade Conduit, Soulrend, Wave of Frost, Molten Forge and Skeletal Arsonist were nobody's strongest
skill. Viper Strike, Oil Grenade, Ice Nova, Rain of Arrows, Shattering Palm and Oil Barrage took their places in the order of the
reserve, so there are still eight common and seven rare skills.

## Results 1 and 2: the characters, with the frozen rules

"File" is what poe.ninja calculated with Path of Building, against a pinnacle boss too. "Without rules" is Path of Building with
our settings, "ours" is after our rules. All in damage per second, then effective HP. Our copy of every character gives exactly the same
numbers as the untouched file with the same settings, so nothing gets lost on import.

| Skill | Class | File | Without rules | Ours | Ours / file | HP file | HP ours |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Galvanic Rounds | Tactician | 449k | 540k | 514k | 1.14 | 1.3k | 3.1k |
| Glacial Lance | Tactician | 345k | 472k | 328k | 0.95 | 21.9k | 10.5k |
| Summon Infernal Hound, the hound alone | Infernalist | 53k | 47k | 47k | 0.89 | 26.4k | 26.4k |
| Oil Grenade | Gemling Legionnaire | 128k | 100k | 98k | 0.77 | 32.1k | 34.1k |
| Viper Strike | Assassin | 252k | 178k | 170k | 0.67 | 55.3k | 55.3k |
| Incendiary Shot | Gemling Legionnaire | 62k | 39k | 39k | 0.62 | 29.6k | 26.4k |
| Oil Barrage | Martial Artist | 376k | 229k | 215k | 0.57 | 66.8k | 60.8k |
| Falling Thunder | Martial Artist | 163k | 86k | 83k | 0.51 | 22.3k | 24.0k |
| Tornado | Shaman | 251k | 128k | 101k | **0.40** | 43.6k | 42.2k |
| Blade of Night | Acolyte of Chayula | 132k | 46k | 42k | **0.32** | 40.8k | 38.4k |
| Flameblast | Gemling Legionnaire | 305k | 217k | 80k | **0.26** | 14.8k | 13.0k |
| Rain of Arrows | Assassin | 716k | 642k | 134k | **0.19** | 13.6k | 12.8k |
| Shattering Palm | Martial Artist | 405k | 391k | 69k | **0.17** | 92.0k | 84.0k |
| Charged Slash | Knight | 189k | 87k | 14k | **0.07** | 40.2k | 31.0k |
| Ice Nova | Disciple of Varashta | 198k | 270k | 11k | **0.06** | 16.0k | 16.1k |

**Possible: not passed.** 14 of 15 were accepted. The Falling Thunder character can place two curses with a limit of one. That is
useless, but allowed in the game.

**Damage: not passed.** Seven differ by more than a factor of two, three were allowed without a good reason. Good reasons:

- **Rain of Arrows:** the arrows land anywhere in an area, less than a third of them hits one boss.
- **Blade of Night:** poe.ninja counts ten purple flames all the time, we count what falls on average during a boss fight.

Mistakes on our side:

- **Charged Slash, Shattering Palm, Flameblast:** Path of Building marks them as "average damage only". We took that as "at most
  one use in two seconds", even for ordinary attacks with a known speed.
- **Ice Nova:** the version with a cold infusion carries the same mark, and it spread to all casts. On top of that the
  character paid for only 27 % of the casts, because mana from the gem Mana Remnants did not count.
- **Tornado:** Withered did not count at all, although the character has Withering Presence. Path of Building only knows a number that
  the player types in. Rage was too low too.

On average poe.ninja shows more, because it fills in the maximum of Rage, charges and Withered whether a character can make them or not.
Without those entries its numbers would be lower by up to 82 % (Glacial Lance), only the hound stays the same.

## What was corrected afterwards

| Skill | Ours before | Ours after | After / file |
| --- | ---: | ---: | ---: |
| Shattering Palm | 69k | 391k | 0.97 |
| Flameblast | 80k | 249k | 0.82 |
| Incendiary Shot | 39k | 51k | 0.82 |
| Tornado | 101k | 185k | 0.73 |
| Charged Slash | 14k | 98k | 0.52 |
| Ice Nova | 11k | 74k | 0.37 |

- **Average only:** an ordinary attack, or a skill that is held and released, now has the speed that Path of Building knows.
- **Withered** counts, as many as really last at the same time, and Rage regeneration includes everything that increases it.
- **Mana and Life Remnants** count as far as the character needs them, and fetching them takes time.
- **The boss is an enemy nearby.** Passives like Lead the Crusade of the Knight, with 15 % more damage and 15 % less damage taken
  while a single unique enemy is there, had never counted.
- **Exposure** from the supports for it counts as long as the main skill ignites, freezes or shocks.
- **Two curses with a limit of one** stay forbidden for builds that we make, there is no reason to do that.

Charged Slash stays lower because its exposure comes from other skills, which do not count yet, and because poe.ninja assumes that
the character moves all the time. Ice Nova stays lower because Mana Tempest eats more mana than the character makes, and curses, Frost Bomb and the way
to the remnants take 42 % of the time.

These 15 characters are no proof for the corrected rules, because the corrections were made for them. That needs new ones.

## Second round

The corrected rules are frozen again at commit `f05a65d`. The next five skills in reserve are Tear Through Reality and
Contagion from the common ones, and Grim Pillars, Stormcaller Arrow and Frostbolt from the rare ones, after them Gladiator's Prowess,
Ethereal Knives and Frost Wall. Everything else stays as above: level 96, at least 50k damage per second, the first one whose strongest skill it is.
Passed if all five are possible and at most one differs from poe.ninja by more than a factor of two without a good reason.

*Changed before anything was measured:* the first characters with these five skills all used them only beside another one. So the second
round draws classes instead of skills, with `random.Random(20261231)`: Amazon, Pathfinder, Disciple of Varashta, Smith of
Kitava, Oracle (next Lich, Knight). For each it takes the first character
of level 96, in the order of the website, whose strongest skill is one that the Build Finder offers and that has not been used in this test
or for the rules, out of the first five at most.

### Result of the second round

| Skill | Class | File | Without rules | Ours | Ours / file | HP file | HP ours |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Thrashing Vines | Oracle | 237k | 206k | 172k | 0.72 | 13.2k | 12.9k |
| Infernal Step | Smith of Kitava | 171k | 43k | 36k | **0.21** | 30.3k | 30.3k |
| Explosive Concoction | Pathfinder | 280k | 155k | 51k | **0.18** | 41.2k | 28.0k |
| Lightning Spear | Amazon | 985k | 274k | 135k | **0.14** | 37.0k | 33.4k |
| Snap | Disciple of Varashta | 3.27M | 3.00M | 245k | **0.07** | 9.5k | 9.5k |

**Not passed.** One more character with two curses was called impossible, and four of five differ by more than a factor of two. For three of
them there are reasons that we stand by:

- **Snap** takes away the freeze, shock or ignite that it needs, so somebody has to cause a new one every time. We count one use in 4 seconds.
- **Explosive Concoction** takes five charges of the mana flask for every throw. We count what a full flask and its regeneration give in 30 seconds.
- **Lightning Spear**: poe.ninja counts three Frenzy Charges all the time, although the skill spends them, and an Open Weakness
  all the time. It also lets Barrage repeat every attack, not only the next one.

Infernal Step was our mistake: its Sacrificial Flames did not count. The other four show a mistake that all had: what a character
surely causes with its own hits did not count at all, like burning, chilled and shocked enemies or a recent critical hit.

After correcting both: Thrashing Vines 265k (1.12), Infernal Step 108k (0.63), Lightning Spear 183k (0.19), Explosive Concoction 60k (0.22),
Snap 270k (0.08). Of the first 15 only Rain of Arrows and Blade of Night are still off by more than a factor of two, both for the reasons above.

## Third round

The rules are frozen for the third time at commit `2a5bddf`. The same again with the next five classes: Lich, Knight, Invoker, Assassin, Infiltrator (after them Shaman, Chronomancer). Passed if all five are possible,
apart from curses above the limit, and at most one differs by more than a factor of two without a good reason. Whatever comes out, the searches
(results 3 and 4) start with these rules, for the first 15 skills. The characters are measured again for that.

### Result of the third round

| Skill | Class | File | Without rules | Ours | Ours / file | HP file | HP ours |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Essence Drain | Lich | 337k | 559k | 358k | 1.06 | 31.5k | 30.9k |
| Shred | Invoker | 171k | 84k | 84k | **0.49** | 51.2k | 45.4k |
| Spiral Volley | Assassin | 1.48M | 591k | 396k | **0.27** | 14.0k | 11.6k |
| Null Trap | Infiltrator | 201k | 144k | 26k | **0.13** | 59.0k | 46.0k |
| Tempest Bell | Knight | 60k | 47k | 6k | **0.10** | 27.8k | 27.1k |

**Possible: not passed.** Path of Building says that Shred comes from one amulet. This character has it as a gem.

**Damage: passed, but only just.** One of four large differences is a mistake of ours, for the other three there are reasons:

- **Tempest Bell** was wrong. We counted only the fall of the bell, not the ten times it rings.
- **Null Trap** has a cooldown of five seconds. poe.ninja counts 2.4 throws a second.
- **Spiral Volley** gets most of its damage from three Frenzy Charges for each volley. poe.ninja has them all the time, we count
  what Engage and the like bring.
- **Shred** gets 73 % from Sniper's Mark there. It counts for every critical hit, in the game it helps one and is gone.

All three are corrected now, and the support Rearm counts. Tempest Bell rises to 24k (0.40), Null Trap to 28k (0.14).

After these rounds another mistake came up: with two part-time helpers, like Voltaic Mark and Pain Offering, the penalty of the first one was
lost. All 25 characters were measured again with the correction (commit `21bb179`). Only Snap changed, by 2 %. The builds that a search
finds changed much more, up to 39 %, because it had found out about the mistake. All searches before that commit are void,
results 3 and 4 use `21bb179`.

*Changed before the first search was finished:* to save time each skill is only searched with up to six classes, mostly those that players of it pick most,
for some skills chosen by judgement. Lightning Arrow alone runs with all 27. So result 4, whether the search picks the class that people play,
can only be read from Lightning Arrow.

## What we learn from it

- Of 25 characters from outside, 10 were within a factor of two of poe.ninja before any correction for them. The other 15 were lower,
  none was higher.
- Of those 15, seven were our mistakes or missing mechanics. In the other eight poe.ninja assumes something that a player cannot keep up, like
  full charges that the skill spends, a trap without its cooldown or a storm that hits one boss with every arrow.
- Charms and flasks do not matter for this. Switching all of them off changes the damage of 23 of the 25 characters by less than 2 %.
- So a number from the Build Finder is more often too low than too high. It is good for comparing builds of one skill. Comparing
  different skills with each other is less certain, because every special mechanic that is missing lowers only that skill.
- The rules still do not cover every skill. In the last round one number and one "impossible" out of five were still wrong.
- What we know to be missing: marks and curses that Hand of Chayula, Pounce or the Ezomyte Standard of the Knight put on the enemy without
  casting them, exposure from other skills than the main one, and how long Open Weaknesses of the Amazon last.

*Changed after a first round of searches (commit `e8ae3c5`):* Tornado ended with a score of 7.5M, a fifth of the real character. Starting from
that character, `improve` got to 92M within the same limits, so the search was at fault and not the rules. It compared plain weapons, where a
sceptre beats a wand, and went through the kinds of weapons by alphabet. Now each kind is judged with its best affix, and all other slots make
up for what the old weapon gave. A unique and a passive of the ascendancy are also tried together, and a search that started with a trigger may
end without one. Tornado then reached 36M. All 20 searches are repeated with this version. Tornado itself proves nothing any more for result 3,
because it was used to correct the search. The first round used `bd50a0c`, except Lightning Arrow and Eviscerate (`21bb179`).

## Result 3: the search against the characters

*Changed again (commit `3ce1779`):* the repeated searches were stopped after twelve of the 20 skills, because they showed three more mistakes.
Flameblast was counted with one of ten stages. A gem that needs more attributes than the build has was thrown away, so one build ended with a
single gem and 213 idle Spirit. And a new build could only have one kind of minion. Trying every skill with up to six classes also took too long.

What is compared now is smaller than what was planned: eight skills, each only with the class of the real character, one quick search each
(level 96, medium budget). Both sides are measured with the same rules. Result 4, whether the search picks the class that people play, is given up.

| Skill | Class | DPS found | DPS character | EHP found | EHP character | Score found | Score character |
|---|---|---|---|---|---|---|---|
| Flameblast | Gemling Legionnaire | 7.50M | 1.94M | 21.6k | 13.0k | 1,102M | not valid, 188 of 100 Spirit |
| Comet | Infernalist | 1.68M | 3.16M | 20.2k | 30.7k | 239M | 115M |
| Viper Strike | Assassin | 1.92M | 178k | 19.0k | 55.3k | 213M | 37M |
| Summon Spectre | Infernalist | 526k | not comparable | 34.2k | 32.2k | 97M | not comparable |
| Summon Infernal Hound | Infernalist | 222k | 364k | 50.1k | 26.4k | **46M** | 59M |
| Ice Nova | Disciple of Varashta | 272k | 129k | 20.9k | 16.1k | 32M | 0.4M |
| Tornado | Shaman | 186k | 185k | 22.1k | 42.2k | **28M** | 37M |
| Shattering Palm | Martial Artist | 72k | 420k | 21.5k | 84.0k | **10M** | 94M |

- **Of six skills with two valid scores the search was better in three.** Tornado and Infernal Hound reach about three quarters. Both were used to
  correct the search, so they prove little.
- **Shattering Palm is far behind.** The character wears Mageblood, Kalandra's Touch and two uniques for 34 and 112 divine, more than
  the budget allows. How much of the gap that explains was not measured.
- **Files with spectres say one spectre**, a real character has about ten, so the damage cannot be compared.
- **No build was tried in the game.** The very high numbers of Flameblast and Viper Strike come from one ignite and from poison. No mistake was found
  in them, but they are the first that should be tried.
- One class at a time also searches better: Tornado reached 28M with one class and 10M with four, although the version is not the same.

## Are the numbers realistic?

*Changed after result 3 (commits `8b7a29d` and the one after it):* a staff with +4 to Fire and +4 to Cold Spell Skills turned up, which the game
data rules out. And every search now ends with an orderly round through all slots, which was worth 33 to 96 % on four finished builds.
The same eight skills were searched again, and each winner was also fitted with cheap items: at most one divine for a part, one good affix on a
rare item. The last column takes off 30 % of the time for dodging, which is an estimate. Minions and damage that already burns go on.

| Skill | Class | Best DPS | EHP | With cheap items | And dodging | Character |
|---|---|---|---|---|---|---|
| Flameblast | Gemling Legionnaire | 7.93M | 21.7k | 4.67M | 4.14M | 1.94M |
| Comet | Infernalist | 3.34M | 21.0k | 1.56M | 1.27M | 3.16M |
| Viper Strike | Assassin | 2.17M | 20.5k | 1.24M | 866k | 178k |
| Summon Spectre | Infernalist | 596k | 38.5k | 485k | 485k | not comparable |
| Summon Infernal Hound | Infernalist | 408k | 41.1k | 309k | 309k | 364k |
| Ice Nova | Disciple of Varashta | 273k | 20.9k | 115k | 81k | 129k |
| Tornado | Shaman | 165k | 28.1k | 96k | 67k | 185k |
| Shattering Palm | Martial Artist | 90k | 20.3k | 53k | 37k | 420k |

- **Flameblast and Viper Strike** were compared factor by factor with the characters. No mistake was found. The difference comes from gem levels,
  critical hits, Rage, and from spending less on defence: the Assassin of the player has 55k effective HP, ours 20k.
- **Shattering Palm** is behind because of the items. In the gear of the player our build deals 414k, the player 420k. The quarterstaff alone is a
  mirrored item with the best tier of nearly every affix. Before the last round existed, the high budget (100 divine) brought our build from 72k to 125k.
- **Chance still decides much.** From the same Flameblast build the last round led to 7.9M once and to 11.2M another time.
- **No build was tried in the game.**

## After every ascendancy was checked

*New on 2027-01-01 (commits `659ddad` and the three after it):* 47 big passives have a rule of ours, third rings, runes in the body and hidden passives can be
used, see [ASCENDANCIES.md](ASCENDANCIES.md). Before that went out, 26 real characters were measured with the old and the new rules. 21 did not change.
Two gained a lot, both from skills that passives trigger:

| Character | Before | After | From |
|---|---|---|---|
| Shred, Invoker | 84k | 419k | Elemental Expression with every critical hit, 2.3 to 3 times the base damage by the game's data, for a lot of mana |
| Shattering Palm, Martial Artist | 420k | 759k | Hollow Resonance and Hollow Focus |
| Lightning Spear, Amazon | 183k | 226k | An open weakness |
| Oil Barrage, Martial Artist | 235k | 246k | Way of the Mountain |
| Thrashing Vines, Oracle | 265k | 271k | Align Fate |

Quick searches with the same settings as above, except that every elemental resistance now has to be 75 % and not 70 %:

| Skill | Class | Before | After | With cheap items and dodging |
|---|---|---|---|---|
| Shattering Palm | Martial Artist | 90k | 288k, 147k of it from the bells | 129k |
| Shattering Palm | Deadeye | not searched | 159k | 77.8k |
| Viper Strike | Assassin | 2.17M | 2.83M | 1.18M |
| Viper Strike | Pathfinder | not searched | 3.37M | 1.49M |
| Viper Strike | Ritualist | not searched | 3.34M, with a third ring | 1.21M |
| Comet | Infernalist | 3.34M | 2.53M | 1.28M |

- **Comet got weaker.** The rules did not change for that build, so it is most likely the luck of the search, which is the next thing on the [roadmap](ROADMAP.md).
- **The build of the Smith of Kitava was refused.** The search had put affixes on the normal body armour, and the rule check, which shares no code with
  the search, found it. That is corrected and has a test.
- **The old winners measured with the new rules** have the same damage as before. What the others gained is something the search could not use until now.

## Builds for maps

The option **Maps** counts how fast a build clears packs, see [PROBLEMS.md](PROBLEMS.md) for the packs. The finished builds of the guides, all of
them made for a boss, measured both ways:

| Build | DPS to a boss | Seconds for a pack | Monsters that one use hits, of 12 |
|---|---|---|---|
| Infernal Hound with a swarm and archers | 408k | 2.5 | 1 by each of 25 attacks per second |
| Vaal Guards | 596k | 2.6 | 1.7 |
| Lightning Arrow | 121k | 2.7 | 8.8 |
| Flameblast | 7.9M | 3.3 | 12 |
| Ice Nova | 273k | 4.3 | 10 |
| Viper Strike | 2.2M | 5.1 | 2.2 |
| Comet | 3.3M | 9.6 | 5.2 |
| Boneshatter | 29k | 11.1 | 1.9 |
| Tornado with Hourglass | 165k | 14.7, most of it waiting | 8.8 |

The order looks plausible, apart from two: Flameblast is held until it is full although a tenth of it would do, and
Boneshatter is an old and weak build. Nobody has measured a real map with a clock.

Two short searches for Lightning Arrow, Deadeye, equally long: the one for maps needs 2.1 seconds for a pack and deals 32k to a boss, the one for
a boss needs 2.7 seconds and deals 108k.

## Does the comparison of skills find the strong ones?

*New on 2027-01-01.* A request without a skill compares all skills with little work and searches only for the winner. So the comparison has to put them
in roughly the order that full searches found. Tried with 22 skills, all for the Gemling Legionnaire at level 90. Full searches had other classes for most of them, so
only the large differences say something. "Alone" is round 1, with a weapon and supports. "Whole build" is round 3, with passives, auras and clothes
that a pioneer lent. "Own passives" is round 4, "own gear" round 5.

| Skill | Full search | Alone | Whole build | Own passives | Own gear |
|---|---|---|---|---|---|
| Flameblast | 7.9M | 37k | 233k | 233k | 1.74M |
| Viper Strike | 2 to 3M, Assassin | 10k | 178k | 178k | 692k |
| Comet | 2.5 to 3.3M, Infernalist | 15k | 30k | 53k | not reached |
| Summon Spectre | 596k, Infernalist | 32k | 90k | 90k | 433k |
| Ice Nova | 273k, Disciple of Varashta | 5k | 11k | 17k | not reached |
| Shattering Palm | 90 to 288k, Martial Artist | 5k | 17k | 20k | not reached |
| Tornado | 165k, Shaman | 8k | 8k | 10k | not reached |
| Earthquake | never searched | 44k | 694k | 694k | 1.07M |

- **The order fits except for Comet.** It lives from an ignite, and its passives came from a pioneer with other damage.
- **Nobody may be sent home after round 1.** Viper Strike was behind Earthquake, Spectres and Essence Drain there, and third after the whole build.
- **Three banners at a time** were on Viper Strike and some others in this try. Only one can stand, so their numbers are a bit too high. That is corrected and has a test.

Then once with every skill, for the Infernalist at level 96: 235 skills, of which 230 dealt damage. Rounds 1 to 4 measured about 95,000 builds and took 30 minutes with
one process, beside other work on the PC. It was stopped in round 5, so it does not say which skill is the best one. In front were Supercharged Slam (2.16M after
round 5), Bonestorm (1.71M) and Earthquake (1.15M). The build of Supercharged Slam passed the rule check, and its import code gave the same numbers. Checked afterwards:
Supercharged Slam counted twice, because Path of Building has the impact and all aftershocks in the number of each part and we added both parts. So it is half as strong
as the tables here say. Bonestorm is right: 20 spikes, each hits once.

That run also showed a mistake: one physical spell was the pioneer for all 50 spells. Comet came 81st, Viper Strike 54th and Flameblast 48th, and only 50 went on. Now
every large group with the same kind of damage has a pioneer of its own. The same class with 18 of the skills, after round 3:

| Skill | One pioneer for each weapon | Also one for each kind of damage |
|---|---|---|
| Supercharged Slam | 1.47M | 1.23M |
| Bonestorm | 937k | 340k |
| Flameblast | 73k | 404k |
| Comet | 45k | 249k |
| Viper Strike | 72k | 189k |
| Ice Nova | 15k | 41k |
| Tornado | 14k | 12k |

Level 96 on the left and 90 on the right, and a pioneer has fewer builds now, so the first two are lower. How that version did with all skills is further down.
Its plan is about 160,000 builds for the comparison. A quick search for one class is planned with 120,000, so both together cost a little more than two of them.

**The first complete run** (commit `33f5674`, Infernalist, level 96, quick): 230 skills in 25 minutes with twelve processes, 286,008 builds, no rule broken.

| Place | Skill | DPS in the comparison | EHP |
|---|---|---|---|
| 1 | Bonestorm | 1.73M | 15.9k |
| 2 | Perfect Strike | 1.50M | 11.2k |
| 3 | Earthquake | 1.24M | 12.4k |
| 4 | Supercharged Slam | 894k | 13.0k |
| 5 | Flameblast | 887k | 11.6k |
| 12 | Comet | 468k | 13.1k |

- **It finds a strong skill, not surely the best one.** Bonestorm ended at 1.50M with 25k effective HP. Three searches for Comet by name, for the same class, reached 2.2 to
  2.5M. Comet lives from one big ignite, and that only pays off after a long search. So the page says "a strong one" now.
- **The first three were checked against the game's data.** Bonestorm: 20 spikes, each hits once. Perfect Strike: one perfect strike every two seconds, and three of four
  succeed. Earthquake: 1.5 aftershocks a second at most, as the number of patches allows. No mistake was found.
