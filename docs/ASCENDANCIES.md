# What the big passives of every ascendancy count

All 259 of them, measured one by one on 18 finished builds where the search can take them, and read in Path of Building's own text of the game's rules.
Path of Building reads most lines but gives many of them no number, because they depend on the fight. For those the search
now has rules of its own, in `buildfinder/engine/ascended.lua`. A test makes sure that the game still says every line that has a rule.

| Mark | Meaning |
|---|---|
| ok | Path of Building counts it |
| rule | counted by a rule of ours, the note says how |
| fits some | counts in builds that use it, like totems, minions or charges |
| no | not counted, the note says why. *Open* means it could be done |

| | ok | rule | fits some | no |
|---|---|---|---|---|
| Passives | 86 | 55 | 36 | 82 |

## Acolyte of Chayula

| Passive | | How |
|---|---|---|
| Archon of Chayula | rule | 10 of 30 seconds. It takes a quest, so the search does not offer it, but a player's build can have it |
| Chayula's Gift | ok |  |
| Grasp of the Void | no | Shades explode when an enemy hits them |
| Herald of the Dreamer | no | Explosions of what was killed |
| Lucid Dreaming | ok |  |
| Order of the Keepers | rule | Together with Shared Teachings. The Keeper's own damage is not counted |
| Sap of Nightmares | no | Life leech is not counted |
| Shared Teachings | rule | Four stacks of Flame Training with a Keeper of the Flame, 16 % extra chaos damage for melee attacks |
| Threads of Chaos | ok |  |
| Waking Dream | rule | Two purple flames at a time |

## Amazon

| Passive | | How |
|---|---|---|
| Azmeri Brew | no | Flasks for the other resource |
| Critical Strike | ok |  |
| Elemental Surge | rule | One blast of each element for every charge that an attack with projectiles spends. Needs such a skill and something that makes the charges |
| In for the Kill | rule | 40 % skill speed for the time the weakness is open |
| Mystic Harvest | no | Life leech is not counted |
| Penetrate | ok |  |
| Predatory Instinct | rule | 45 % of the life lies in an open weakness, where the boss takes 20 % and 25 % more: 18 % on average |
| Stalking Panther | ok |  |
| Surging Avatar | rule | A second blast of each element for every charge, in the next attack |

## Assassin

| Passive | | How |
|---|---|---|
| Dark Fortune | no | Only Darkness |
| First Blood | no | Kills |
| Into the Shadows | no | Stealth |
| Lethal Venom | ok |  |
| Marked for Death | rule | Critical weakness for 8 seconds each time the boss is stunned, frozen or electrocuted |
| Prospero's Blade | no | Loot |
| Reaper's Touch | ok |  |
| Soul Collector | no | Kills |

## Blood Mage

| Passive | | How |
|---|---|---|
| Blood Barbs | fits some | Exsanguinate is not offered as a main skill yet |
| Crimson Power | ok |  |
| Dominion of Blood | no | Kills |
| Grasping Wounds | ok |  |
| Sanguimancy | ok |  |
| Sanguine Tides | no | Open: needs life leech |
| Sunder the Flesh | ok |  |
| Vitality Siphon | ok |  |
| Whispers of the Flesh | rule | A cursed boss has 15 % of its life less to lose: 18 % more damage. Nobody writes that bosses are left out, but we have not seen it in the game |

## Chronomancer

| Passive | | How |
|---|---|---|
| Apex of the Moment | no | The slow is not part of effective HP |
| Footprints in the Sand | no | A way back to an earlier place |
| Inevitability | rule | Inevitable Agony brings a quarter of all hits a second time. 16 % after the time it takes to cast |
| Now and Again | rule | 20 % echoes with half of the damage, 20 % repeats that take 5 % longer |
| Phased Form | ok |  |
| Quicksand Hourglass | rule | Sands of Time: 30 % skill speed and 30 % area on average |
| Ultimate Command | no | Three seconds without an enemy that moves, every 55 seconds |
| Unbound Encore | rule | All uses of a skill that has to wait come back every 32 seconds. Nothing for skills that stay until the next time anyway |

## Deadeye

| Passive | | How |
|---|---|---|
| Avidity | fits some | With a source of Frenzy Charges |
| Bullseye | rule | Together with Called Shots, see there |
| Called Shots | rule | A critical hit uses the mark up and brings 10 critical weakness for 8 seconds, the mark is back after 5. Needs Bullseye |
| Endless Munitions | fits some | One projectile more. Helps skills that hit one target with several |
| Gathering Winds | rule | One stack for each use, ten at most, all gone when something hits, which is every 5 seconds |
| Mirage Deadeye | rule | The main skill once more in its gem, with four of its supports: half of the damage for five of ten seconds, 17 to 23 % more on finished builds. It costs mana. The guide names the supports |
| Projectile Proximity Specialisation | ok |  |
| Thrilling Chase | fits some | With skills that spend Frenzy Charges. Eviscerate gets half as many strikes more, that had not counted |

## Disciple of Varashta

| Passive | | How |
|---|---|---|
| Barya of Kelari | no | Acts only on command |
| Barya of Navira | no | Healing on command |
| Barya of Ruzhan | rule | Exposure from his strikes. His own damage is not counted |
| Baryanic Leylines | ok |  |
| Instruments of Power | fits some | A staff with a focus, there is a starting plan for it |
| Kelari's Deception | no | On command |
| Kelari's Judgement | no | On command |
| Kelari's Malediction | no | Corpses |
| Navira's Fracturing | no | On command |
| Navira's Oasis | no | On command |
| Navira's Well | no | On command |
| Ruzhan's Fury | no | On command |
| Ruzhan's Gambit | no | On command |
| Ruzhan's Reckoning | no | On command |
| Sacred Rituals | ok |  |
| The Fourth Teaching | fits some | Recharge of energy shield is not part of effective HP |
| Varashta's Intuition | ok |  |

## Gemling Legionnaire

| Passive | | How |
|---|---|---|
| Adaptive Capability | fits some | When attributes are missing |
| Advanced Thaumaturgy | ok |  |
| Enhanced Effectiveness | ok |  |
| Essence of Virtue | fits some |  |
| Gem Studded | ok |  |
| Implanted Gems | ok |  |
| Integrated Efficiency | ok |  |
| Thaumaturgical Infusion | ok |  |

## Infernalist

| Passive | | How |
|---|---|---|
| Altered Flesh | ok |  |
| Beidat's Gaze | ok |  |
| Beidat's Hand | ok |  |
| Beidat's Will | ok |  |
| Demonic Possession | rule | Demon Form for as long as the life lasts, and only if it is worth half of the life |
| Infernal Covenant | rule | Beidat 10 of 30 seconds, Ghorr 10 of 15. K'Tash helps minions and is not counted |
| Loyal Hellhound | fits some | The hound is a main skill of its own |
| Loyal Pack | fits some | More hounds |
| Mastered Darkness | rule | Demonflame without a limit, in Demon Form |
| Pyromantic Pact | ok |  |
| Vassal of K'Tash | fits some | With minion builds |

## Infiltrator

| Passive | | How |
|---|---|---|
| Expert Planning | ok |  |
| Leave No Trace | no | Helps what a detonator sets off, like gas and oil. The search counts none of these explosions, because they take a second skill |
| Perfect Crime | no | A decoy takes damage, not counted |
| Stolen Sight | rule | When the build blinds often enough |
| Target: Cadigan's Forge | ok |  |
| Target: Maligaro's Workshop | no | Open: pulling out an impale would explode for 60 % of what it stored. But Path of Building calculates impales as in the first game, and no build here has damage from them |
| Target: The Lord's Labyrinth | rule | One dart of four hits the boss for every hazard that goes off. Only for hazards as the main skill |
| The Grand Heist | no | Random runic modifiers, or a totem for hazards |

## Invoker

| Passive | | How |
|---|---|---|
| ...and I Shall Rage | rule | Fury from every chill, shock, ignite, freeze and electrocution. Unbound for 9.9 seconds each time it is full |
| ...and Protect me from Harm | ok |  |
| ...and Scatter Them to the Winds | rule | With every critical melee hit, four times a second at most, and it costs mana each time. The attributes decide which of the three it is |
| Faith is a Choice | no | Recharge of energy shield is not part of effective HP |
| I am the Blizzard... | ok |  |
| I am the Thunder... | ok |  |
| Lead me through Grace... | ok |  |
| Sunder my Enemies... | ok |  |
| The Soul Springs Eternal | fits some | With gems that trigger the main skill, and for Spirit |

## Knight

| Passive | | How |
|---|---|---|
| Bannerlord | no | Kalguuran runes would bring about 5 % by their area and duration, the others need walking through whirlwinds, a warcry, or spells that bring no Glory. Where all of it appears is not described |
| Esteemed Mentor | no | Open: the Squire needs equipment of its own |
| Glorious Entrance | no | Open: 1168 % weapon damage for 100 Glory and about a second. It places a banner of its own, so it replaces the one a build has |
| Honourbound | rule | Collects Valour from the boss and from the Glory of banners, then eight strikes send a wave. Not together with Rage, they take each other away. Valour also gives armour and evasion |
| Lead the Crusade | ok |  |
| Oathsworn | no | Random shrines |
| Righteous Bastion | no | Guard from blocking is not counted |

## Lich

| Passive | | How |
|---|---|---|
| Blackened Heart | ok |  |
| Crystalline Phylactery | ok |  |
| Eldritch Empowerment | rule | 30 % more spell damage for as many casts as the recharging energy shield pays for |
| Eternal Life | ok |  |
| Incessant Cacophony | fits some | One curse more, when the search adds it |
| Necromantic Conduit | ok |  |
| Price of Power | rule | 40 % more for as many spells as there are Power Charges |
| Rupture the Soul | no | Kills |
| Soulless Form | ok |  |

## Martial Artist

| Passive | | How |
|---|---|---|
| Hollow Focus Technique | rule | A bell every 2 seconds |
| Hollow Form Technique | no | The images attack 30 % slower with 15 % less damage, so they only pay off when Power Charges bring three at a time, and none can be gained meanwhile. By the numbers of the skill that is about a tenth more with one charge a second, for more than twice the mana |
| Hollow Resonance Technique | rule | Rings with critical hits, twice a second at most |
| Martial Adept | fits some | Combo for skills that use it is assumed already |
| Martial Master | fits some | Combo for skills that use it is assumed already |
| Runic Meridians | rule | Five runes in the body that the search picks |
| Way of the Mountain | rule | 20 stacks for each time the boss is stunned, frozen or electrocuted, one is lost with every attack |
| Way of the Stonefist | no | Open: which affix of the gloves turns into which is not in the data |

## Master at Arms

| Passive | | How |
|---|---|---|
| Avalanche | no | Behind Lessons in War |
| Deadly Current | no | Behind Lessons in War |
| Defensive Styles | ok |  |
| Forged in Pain | no | Behind Lessons in War |
| Formative Years | rule | Blades of the Blackguard with every slam, or a disk of sand with every heavy stun. Blood of the Arena only brings life leech, which is not counted |
| From the Ashes | no | Behind Lessons in War |
| Heat Mirage | no | Behind Lessons in War |
| Lessons in War | no | Open: nobody can attack with the thrown weapon until it is called back, so it takes a second set of weapons |
| Lightning Strikes | no | Behind Lessons in War |
| Manifold Master | rule | One weapon mastery for the one set of weapons we use. Weapon set points are open |
| Molten Offering | no | Behind Lessons in War |
| Mountain's Favour | no | Behind Lessons in War |
| Myriad Flurry | no | Behind Lessons in War |
| One with Winter | no | Behind Lessons in War |
| The Storm Lord | no | Behind Lessons in War |
| Traditions of Combat | no | Path of Building does not know the cultures |
| Tsoatha's Blessing | no | Behind Lessons in War |
| Warband: Fighting | no | Behind Lessons in War |
| Warband: Introduction | no | Behind Lessons in War |
| Warband: Mastery | no | Behind Lessons in War |
| Warband: Training | no | Behind Lessons in War |
| Weapon Mastery: Bombardment | fits some | One of them comes with Manifold Master |
| Weapon Mastery: Consideration | fits some | One of them comes with Manifold Master |
| Weapon Mastery: Conviction | fits some | One of them comes with Manifold Master |
| Weapon Mastery: Determination | fits some | One of them comes with Manifold Master |
| Weapon Mastery: Malice | fits some | One of them comes with Manifold Master |
| Weapon Mastery: Pinpoint | fits some | One of them comes with Manifold Master |
| Weapon Mastery: Ruin | fits some | One of them comes with Manifold Master |

## Oracle

| Passive | | How |
|---|---|---|
| Converging Paths | no | Open: how the visage stands beside the boss is not described, so nobody knows which hits reach both |
| Entwined Realities | rule | Passives around every keystone without a path |
| Fateful Vision | rule | One cast every 9 seconds deals 30 % more damage |
| Forced Outcome | ok |  |
| Harmony Within | ok |  |
| The Lesser Harm | ok |  |
| The Unseen Path | rule | 192 passives that nobody else can take are open to the search |
| Unnamed Heartwood | fits some | With totems |

## Pathfinder

| Passive | | How |
|---|---|---|
| Brew Concoction | fits some | The concoctions are main skills of their own |
| Enduring Elixirs | no | Flasks are only counted for skills that cost life |
| Overwhelming Toxicity | ok |  |
| Path Seeker | no | Only leads to others |
| Relentless Pursuit | no | Nobody slows in our fight |
| Running Assault | no | Moving |
| Sustainable Practices | ok |  |
| Traveller's Wisdom | rule | Attribute passives can give damage, defences or cost efficiency |

## Ritualist

| Passive | | How |
|---|---|---|
| As the Whispers Demand | no | A random modifier of a monster |
| Corrupted Lifeforce | no | Blood Boil does not work on unique enemies |
| Devotion to the King | no | Takes a quest, so the search does not offer it |
| Intricate Sigils | no | Charms are not counted |
| Mind Phylacteries | no | Charms are not counted |
| Mystic Attunement | ok |  |
| Unfurled Finger | rule | A third ring that the search fills |
| Wildwood Persistence | ok |  |

## Shaman

| Passive | | How |
|---|---|---|
| Avatar of Evolution | ok |  |
| Bringer of the Apocalypse | rule | Twelve seconds with a meteor, hail or lightning every 0.75 seconds. The next one takes five hits with elemental damage, and a second to cast |
| Druidic Champion | ok |  |
| Furious Wellspring | ok |  |
| Reactive Growth | ok |  |
| Sacred Flow | ok |  |
| Turning of the Seasons | ok |  |
| Wisdom of the Maji | ok |  |

## Smith of Kitava

| Passive | | How |
|---|---|---|
| Against the Anvil | rule | Four blows on the anvil take 4.5 seconds, then twelve melee attacks set off an explosion each. Pays off for weak and slow hits only |
| Coal Stoker | ok |  |
| Dedication to Kitava | ok |  |
| Flowing Metal | ok |  |
| Forged in Flame | ok |  |
| Heat of the Forge | no | Measured: a fire spell in the gem brings 500 to 3,200 DPS on three finished melee builds, 4 % at most. As a way to use the main skill it goes off 0.4 times a second, casting is faster |
| Heatproofing | ok |  |
| Internal Layer | ok |  |
| Kitavan Engraving | ok |  |
| Kitavan Imprint | ok |  |
| Leather Bindings | ok |  |
| Living Weapon | fits some | Manifest Weapon is a main skill of its own |
| Molten Symbol | ok |  |
| Smith's Masterwork | rule | Forces a normal body armour, the search and the rule check keep to that |
| Spiked Plates | ok |  |
| Support Straps | ok |  |
| Tantalum Alloy | ok |  |
| Tribute to Utula | ok |  |

## Spirit Walker

| Passive | | How |
|---|---|---|
| Idolatry | ok |  |
| Primal Bounty | no | Two more projectiles for one shot every 4 seconds, and each time somebody has to dodge. That helps only skills that hit one target with several |
| Sacred Unity | no | Together with the three spirits |
| The Catha's Guidance | no | Moving |
| The Mhacha's Gift | no | Dodging |
| The Mórrigan's Balance | fits some | With companions |
| The Natural Order | fits some | Unique beasts are not in the list of monsters |
| Vivid Stampede | no | Takes ten metres of walking for each stag |
| Wild Protector | fits some | The bear is a main skill of its own |

## Stormweaver

| Passive | | How |
|---|---|---|
| Constant Gale | ok |  |
| Force of Will | ok |  |
| Heavy Snows | fits some | The slow is not part of effective HP |
| Multiplying Squalls | fits some | With skills that have a limit |
| Refracted Infusion | fits some | With skills that use infusions |
| Shaper of Storms | ok |  |
| Storm's Recollection | fits some | With skills that use infusions |
| Strike Twice | rule | Two shocks at once, when the boss is shocked at all |
| Tempest Caller | rule | A storm with a critical spell, every 3 seconds at most, for some mana |

## Tactician

| Passive | | How |
|---|---|---|
| A Solid Plan | fits some | Spirit, when the search finds something to spend it on |
| Cannons, Ready! | fits some | With totems |
| Polish That Gear | ok |  |
| Right Where We Want Them | no | Pinning a boss is not counted |
| Stay Light, Use Cover | ok |  |
| Strategic Embankments | no | Auras of totems are not counted |
| Suppressing Fire | ok |  |
| Unleash Hell! | no | On command |
| Watch How I Do It | fits some | With minions that attack |
| Whoever Pays Best | rule | 5 Glory more per second for banners |

## Titan

| Passive | | How |
|---|---|---|
| Ancestral Empowerment | rule | Every second slam deals 30 % more damage |
| Colossal Capacity | no | Loot |
| Crushing Impacts | rule | 25 % more damage for the 4 seconds that a boss stays stunned. Crushing Blows stun at 70 % of the build-up |
| Earthbreaker | ok |  |
| Hulking Form | ok |  |
| Mountain Splitter | no | The aftershocks are ahead and to each side. Neither the data nor players say whether they reach the boss in the middle |
| Mysterious Lineage | ok |  |
| Stone Skin | ok |  |

## Warbringer

| Passive | | How |
|---|---|---|
| Answered Call | fits some | One totem more. The spirits are not counted |
| Anvil's Weight | rule | Hits break armour by 10 % of their damage. This had never counted for attacks |
| Imploding Impacts | rule | With armour that is broken, for as long as it is |
| Jade Heritage | rule | Ten stacks of jade |
| Renly's Training | ok |  |
| Turtle Charm | ok |  |
| Warcaller's Bellow | no | Corpses |
| Wooden Wall | no | A totem takes damage, not counted |

## Witchhunter

| Passive | | How |
|---|---|---|
| Ceremonial Ablution | ok |  |
| Judge, Jury, and Executioner | rule | The first hit takes 5 to 30 % of all life, 17.5 % on average: 21 % more damage |
| No Mercy | rule | Concentration falls as fast as the boss dies, so 34 % more damage on average. Needs Witchbane, which breaks it |
| Obsessive Rituals | ok |  |
| Pitiless Killer | rule | The last 5 % of a boss are culled: 5 % more damage |
| Weapon Master | no | Open: points for a second set of weapons |
| Witchbane | rule | Breaks concentration. Brings something together with No Mercy |
| Zealous Inquisition | no | Kills |
