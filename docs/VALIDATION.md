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
by the damage that poe.ninja shows. If none of the first five fits, the next skill in reserve takes its place. Pages are opened
by hand. Names and files stay out of this repository.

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
