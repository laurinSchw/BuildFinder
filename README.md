# Build Finder for Path of Exile 2

[Deutsche Version](README.de.md)

Pick a skill and a class, and the Build Finder searches for the strongest support gems, auras, passive tree and gear for them. The finished build opens in your browser the way Path of Building 2 shows it, with the tree, items, skills and all values. You can save it or copy it into Path of Building with an import code.

![The page with a finished build: search on the left, values and passive tree on the right](docs/screenshot.png)

It searches 244 skills with all 27 ascendancies: spells, attacks, totems and minions. Spells can also be triggered by gems like Cast on Critical. It can also [improve a build you already have](#improve-your-own-build), including minion builds.

**Please keep in mind:** no build has been tested in the game. All numbers come from Path of Building 2, minus deductions for things a player cannot keep up. "Best" means the best one the search found, not the best one possible.

## Set up on Windows

You need Windows 10 or 11 (64-bit), about 1 GB of free disk space and an internet connection. Path of Building does not have to be installed, step 3 downloads the copy that the Build Finder uses.

### 1. Install Python and Git

Open PowerShell: press the Windows key, type `powershell` and press Enter. Then run these two commands, one after the other. Windows may ask for permission. Skip what you already have (Python has to be 3.12 or newer).

```powershell
winget install -e --id Python.Python.3.14
```

```powershell
winget install -e --id Git.Git
```

**Close PowerShell and open it again**, otherwise it does not find the new programs. This should now print a version number for each:

```powershell
py -3 --version; git --version
```

### 2. Download the Build Finder

This puts it into a folder named `BuildFinder` in your user folder:

```powershell
cd $HOME; git clone https://github.com/laurinSchw/BuildFinder.git; cd BuildFinder
```

### 3. Download Path of Building 2

The Build Finder calculates with the real Path of Building 2, which is not part of this repository. Stay in the same window. This gets version 0.28.0 and puts it into the folder `pob`, where the Build Finder looks for it. It is the largest download and can take a few minutes.

```powershell
git clone --depth 1 --branch v0.28.0 https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2.git pob
```

Git prints a note about a "detached HEAD" at the end. That is normal.

### 4. Start it

Open the folder with this command and double-click `Build finder.cmd`. Windows may show it as just `Build finder`.

```powershell
explorer .
```

A black window opens, and a little later the page opens in your browser. The first start takes about half a minute, because it reads the game data and fetches current prices from poe.ninja. **Leave the black window open while you use the page.** Closing it stops the Build Finder and any search that is running.

The page only works on your own PC, nobody else on the network can open it.

## Find your first build

1. Type a skill, for example `Comet`, pick it from the list, and choose a class. **Any Sorceress** compares the ascendancies of one class, **All classes** compares everybody and takes much longer.
2. Press **Find a build**. Below the button you see about how long it takes. For a first try, open **Options** and set **How thorough** to **Quick**.
3. When the search is done, the build opens by itself. **Tree**, **Items** and **Skills** show it like Path of Building, **Notes** explains it and lists the prices.
4. Next to the DPS stands a **Cautious DPS**: the same build with parts of at most 1 divine and one good affix per rare item, and with 30 % of the fight spent dodging. Expect something closer to this one. **Copy cheap version** copies that build.
5. **Save** keeps it on the left under "Saved builds".
6. **Copy import code** copies it for Path of Building 2. There, open **Import/Export Build**, paste the code under "Build Sharing", choose **Import to a new build** and press **Import**.

If you have to level a character first, open the **Levelling** tab. It says from which level the skill can be used at all, what to play until then and when to switch. For about eight levels on the way it lists the gems, the passives in the order to take them, and what to look for on gear, each with an import code of its own. The same is in the guide under "On the way there".

Every search also gets its own folder in `guides`, with the whole guide as `guide.md`.

You can look at finished guides for eight skills in [docs/guides](docs/guides). How they compare with real characters is in [docs/VALIDATION.md](docs/VALIDATION.md).

## Find the best skill for a class

You know which class you want to play, but not with which skill? Tick **Any skill: find a strong one for this class** instead of typing one, and choose one ascendancy or all of a class. Every skill that the class can have gets a short look, the better ones get more, and the winner gets the same search as if you had typed its name. With **Quick** the whole thing takes a little longer than two quick searches.

The result names the next best skills, too. They got far less work than the winner, so their numbers are much too low. If you like one of them better, search for it by name. Two things to keep in mind:

- The comparison only looks at how a player uses a skill directly. A skill that is only strong when something else triggers it can be missed.
- Whatever Path of Building counts too high wins more easily here than in a search for one skill. Look at a surprising winner twice.

## Improve your own build

1. In Path of Building 2, open your character, then **Import/Export Build**, press **Generate** and **Copy**.
2. On the page, choose **Improve mine**, paste the code and press **Improve my build**. With 5 worker processes the Quick setting took about 4 minutes here, Normal with 6 of them 10 to 12.
3. You get a short list of changes, the best first, each with what it does for damage and effective HP. Each one builds on those above it, so you can stop anywhere. The passive tree shows which passives come and which go.

Class, ascendancy, level and main skill stay the same. Your own items count with their real values, new ones have to keep the [budget and gear limits](#budget-and-gear-limits). What the Build Finder does not understand stays as it is, and the notes say so.

If your main skill summons minions, the damage of all your minions counts together, and free Spirit goes to more of them. Files from the game always say one minion of each kind and do not name the monster of your spectres. You can enter both in Path of Building before you export.

A change can cost damage. That happens if your build is below one of the [minimum values](#how-it-searches), for example 20,000 effective HP at level 90. The list says what such a change is for.

The numbers differ from those in your own Path of Building, because the Build Finder always calculates against a boss, with a plain mana flask but no other flasks, without charms and buffs that are only there for a while.

### Options

Everybody plays differently, so nothing about taste is fixed. Your browser remembers what you choose, **Back to the usual options** brings back the defaults. All of them but the last four also count for **Improve mine**.

| Option | What it does | Default |
|---|---|---|
| Budget for each item | The most a unique, lineage support, rune or anointment may cost, see [below](#budget-and-gear-limits) | 10 divine |
| Most the whole build may cost | Everything together, rare items by [estimate](#budget-and-gear-limits). When you improve a build, only what is new | No limit |
| Prices of this league | The list has all leagues that poe.ninja has prices for | The current softcore league |
| Use unique items | Off: only rare items | On |
| Only uniques that are easy to buy | Off: also those that hardly anybody sells | On |
| Also Runeforged items and rings and belts from the Genesis tree | On: also Runeforged and Runemastered bases, and affixes that only the Genesis tree gives. The guide marks each of these items as hard to get, see [below](#budget-and-gear-limits) | Off |
| How thorough | Quick, Normal or Deep. Deeper takes longer and usually finds more | Normal |
| What the build is for | Bosses, or [maps](#builds-for-maps): then how fast it clears packs of monsters counts | Bosses |
| Enemy | Pinnacle boss, Uber boss or normal monsters. For maps always normal monsters | Pinnacle boss |
| What matters more | Damage, survival, or both balanced | Balanced |
| Effective HP | A build below this loses many points | 20,000 at level 90, less before |
| Fire, cold and lightning resistance | The same for resistances | 75 %, the normal maximum |
| Chaos resistance | The same | 0 % |
| Good affixes on each rare item | How lucky you are with rare items, 0 to 5 | What fits the budget |
| Level | Character level, 20 to 100. Some skills need a higher one, Comet for example 41 | 90 |
| Time spent dodging | For the cautious DPS | 30 % |
| Uniques you do not want | Names, separated by commas | None |
| Class | One ascendancy, all of a class, or all classes | Your choice |

### Builds for maps

Against a boss only the damage to one enemy counts. With **What the build is for** on **Maps** the search looks for builds that clear packs quickly, so area, projectiles, chaining, attack speed and movement speed are worth something too. The number is then called **Useful DPS in maps**: the life that monsters in packs really lose per second, with the way to the next pack. Damage beyond the life of a monster is lost, so it is much smaller than DPS to a boss and cannot be compared with it. The guide also says how many seconds a pack takes, how many monsters one use hits and what a single monster suffers.

The packs are simple and estimated: 12 equal monsters, now and then a rare one. Loot, map modifiers and explosions of heralds or dying monsters do not count. On the command line it is `--for maps`.

## If something does not work

| What you see | What to do |
|---|---|
| `winget` is not recognized | Install "App Installer" from the Microsoft Store, or download [Python](https://www.python.org/downloads/windows/) and [Git](https://git-scm.com/downloads/win) yourself |
| `py` or `git` is not recognized | Close PowerShell and open it again. If that does not help, repeat step 1 |
| "Path of Building 2 was not found in ..." | Repeat step 3 inside the `BuildFinder` folder. The file `pob\src\HeadlessWrapper.lua` has to exist |
| "There are no prices yet" | Go online and start the search again. Prices are fetched at most once a day, without internet the last ones stay in use |
| The browser does not open | Open <http://127.0.0.1:8765> yourself while the black window is open |
| A search is slow | It uses a quarter of your processor, so that you can keep playing. See the next section |

### Use more of your processor

Each worker process needs up to 1 GB of memory. This starts the Build Finder with 8 of them, from the `BuildFinder` folder:

```powershell
$env:BUILDFINDER_WORKERS = "8"; & ".\Build finder.cmd"
```

## Update

Close the black window, then run this in the `BuildFinder` folder. Your builds in `guides` stay.

```powershell
git pull
```

If step 3 above names a newer Path of Building version by then, delete the folder `pob` and repeat step 3.

## Budget and gear limits

| Budget | Most a unique, lineage support, rune or anointment may cost | Good affixes per rare item |
|---|---|---|
| Cheap (`cheap`) | 1 divine | 1 |
| Medium (`medium`, the default) | 10 divine | 2 |
| High (`high`) | 100 divine | 3 |
| No limit (`any`) | Anything, also without a known price | 5 |
| My own limit (`--price 25`) | What you type in | 2, or what you choose |

These limits apply on top, the first only as long as **Only uniques that are easy to buy** is on:

- **Too rare:** a unique needs at least 50 listings on poe.ninja. If it has random properties, at least 10 of those have to have exactly the wanted ones, by estimate. So a Megalomaniac with one particular passive is fine, with two particular ones it is not.
- **Rare items:** at most five useful affixes with average rolls, never the best tier. The second and third best tiers count as good, all others are fourth best or lower. If an affix has fewer than six tiers, only the second best counts as good.
- **Hard to get:** Runeforged and Runemastered bases and the affixes of the Genesis tree are left out, unless you allow them (`--exotic`). Then a unique with such a base needs a price of its own on poe.ninja, and a ring or belt gets either caster or minion affixes of the Genesis tree, not both. The cheap version of a build never has any of this.
- **No price:** with a budget, anything without a price on poe.ninja is left out.

Prices are those of the current softcore league, or of the league you choose. The guide lists them with their date and names a cheaper alternative for every unique above 1 divine.

**The whole build:** with **Most the whole build may cost** (`--total 50`) everything together has to stay below your limit: uniques, lineage supports, runes, anointments and rare items. Nobody knows the price of a rare item, so that part is our estimate. It counts how many affixes are good ones, and whether one of them is an affix that everybody looks for, such as skill levels, Spirit, attack or cast speed, critical damage or more arrows:

| Good affixes | 0 | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|---|
| Divine orbs | 0.05 | 0.3 | 3 | 30 | 150 | 500 |
| With an affix that everybody looks for | 0.05 | 0.9 | 9 | 90 | 450 | 1,500 |

Jewels count as 0.05, 0.3 or 1 divine for one, two or three affixes, Time-Lost jewels as 3 more. The guide always names the estimated total, also without a limit. Real prices can be far off, above all at the start of a league.

## Without the page

Run these in the `BuildFinder` folder.

Search for a skill:

```powershell
py -3 -m buildfinder search "Comet" --level 90 --effort quick --budget medium
```

`--total 50` is the most the whole build may cost, and `--league "Standard"` takes the prices of another league. `py -3 -m buildfinder leagues` lists them.

`--classes "Titan,Lich"` searches only these classes. Leave the skill out to find a strong one for them: `py -3 -m buildfinder search --classes "Titan" --effort quick`. `--without "Mageblood"` leaves out a unique. Every option of the page has a switch of its own, `py -3 -m buildfinder search --help` lists them. For skills that matter to you, search more than once with `--seed 1`, `--seed 2` and so on, because the results differ.

List all skills it can search:

```powershell
py -3 -m buildfinder skills
```

Measure any other build under the same rules, from a text file with its import code or from a saved build (`.xml`):

```powershell
py -3 -m buildfinder measure build.txt
```

## How it searches

1. The class you chose is tried briefly with every starting plan. If you chose several, each of them is.
2. The better half gets twice the time, again and again, until only a few are left.
3. For these, it tears out a part or forces something in (a unique, a keystone, a buff, another weapon) and fits the rest around it again. The best build so far is always kept.
4. At the end it goes through every slot, support, aura and passive of the best build in order, until nothing gets better.

Without a skill, all skills are compared first. Each of them gets a weapon and supports. The best ones of every kind of weapon and damage also get auras and passives, and all others try those on. The best 60 get auras and passives of their own, the best 12 of these an ascendancy and gear, and the best 3 the moves of step 3. The winner gets the whole search above. Those numbers are in `Looks` in `search/skills.py`.

A build scores its damage, or for maps its useful DPS, times the square root of its effective HP. If damage or survival matters more to you, effective HP counts less or more. Missing attributes cost points, and so does every point below the minimum values from the [options](#options). A build that misses one of them says so at the top.

## For developers

It is plain Python without any packages to install. Path of Building runs unchanged in its own processes.

```powershell
py -3 run_tests.py
```

```powershell
py -3 run_tests.py engine
```

The first command checks everything against a small made-up game whose best solution is known. The second one checks against the real Path of Building.

| File in `buildfinder` | Task |
|---|---|
| `model.py` | A build as an immutable value |
| `treegraph.py` | Paths and connections in the passive tree |
| `realism.py` | Rules against numbers that cannot be reached in the game |
| `packs.py` | How fast a build clears packs of monsters, for maps |
| `evaluator.py` | Scores builds, remembers results, uses several processes |
| `prices.py` | Fetches the prices from poe.ninja, for each league |
| `money.py` | What a whole build costs, with the estimate for rare items |
| `watch.py` | Shows in the terminal how far searches are: `python -m buildfinder watch` |
| `gamedata.py` | What the search has to know about gems, items and passives |
| `search/` | The search: supports, buffs, tree, gear and the overall course |
| `check.py` | Independent rule check that shares no code with the search on purpose |
| `guide.py` | Writes the guide |
| `levelling.py` | The way from level 1 to the finished build |
| `jobs.py`, `server.py`, `page.html` | Searches and the page in the browser |
| `engine/` | The only connection to Path of Building |

Which game mechanics the search can use and which are still missing is in [docs/MECHANICS.md](docs/MECHANICS.md), and what every ascendancy brings in [docs/ASCENDANCIES.md](docs/ASCENDANCIES.md). Known problems are in [docs/PROBLEMS.md](docs/PROBLEMS.md), planned work in [docs/ROADMAP.md](docs/ROADMAP.md). `reference/` holds four guides of the old version for comparison.

## Path of Building

All calculations are done by [Path of Building 2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2) by the Path of Building Community (MIT license, Copyright (c) 2016 David Gowor). Its code is not part of this repository. One small function in `view.lua`, which calculates the arcs in the passive tree, follows the formula in its `PassiveTree.lua`.

This is a fan project. It is not affiliated with Grinding Gear Games, the Path of Building Community or poe.ninja.
