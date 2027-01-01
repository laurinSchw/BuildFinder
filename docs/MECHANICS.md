# Game mechanics: what the search can use and what is missing

Made by going through all 581 skill gems, 658 supports and 507 uniques of Path of Building 2 (0.28.0) and by
taking strong characters from poe.ninja apart.

A mechanic counts as done when the search can pick it, the independent rule check knows it, and it has a test.

## Done

| Mechanic | How it counts |
|---|---|
| Two weapons at once, Giant's Blood, sceptre or shield in the other hand | Skills that need a shield or a second weapon get one |
| Bow with a wand, staff with a focus, talisman with a sceptre | With the passive that allows it. Allowed pairs are exactly those that players on poe.ninja hold |
| Traps | Seven trap skills with a trap in hand, one throw per cooldown |
| Mana flask | Everybody has a plain one, for about 30 seconds of constant fire |
| Life flask for skills that cost life | Half of a plain one, the other half has to heal |
| Skills with several damage parts | 23 skills count all parts that hit a lone boss, for example Earthquake with its aftershock or Ice Strike with every third strike. 11 skills had shown no damage at all, among them Sandblast, Rolling Slam and Tempest Bell |
| Glory and combo | A lasting effect like the Sand Disk stays as long as its duration says, with one use every 8 seconds |
| Barrage | Path of Building repeats every shot. Here it repeats one per cooldown, and using it takes time |
| Freezing Mark, Voltaic Mark | Work for 10 seconds each time the boss is frozen or electrocuted. Path of Building's own build-up says how often that is |
| Eviscerate and Wind Serpent's Fury | Cannot be used without a Frenzy Charge. One charge every 4 seconds is assumed, for a parry and the support Frenzied Riposte in another attack, or more if the build makes more. The guide says when a weapon that can parry has to go into the second weapon set |
| Frost Bomb beside another skill | Exposure, and a cold infusion every 6 seconds, for Spark and Ice Nova. With Elemental Equilibrium it is a fire infusion for Comet and Ball Lightning. It takes time and mana |
| Powered by Verisium | Four infusions of any kind, as often as the Runic Ward pays for them. That ward then protects nobody |
| Runic Ward as a cost of the main skill | Scouring Flame, Runic Extraction and skills that cost Ward by themselves can only be used as often as the Ward regenerates. They pay first, Powered by Verisium gets what is left. Ward that is spent protects nobody |
| Siphon Elements | 7 % chance of an infusion for each freeze, shock and ignite |
| Skills that use infusions | Comet, Spark, Ice Nova, Ball Lightning, Arc, Frost Darts, Ember Fusillade and Firestorm. A storm needs only one of each kind. Passives that keep or add infusions count |
| Living Bomb beside Comet or Ball Lightning | A fire infusion each time it goes off. For that the boss must take twice its ailment threshold in hits first |
| Collecting infusions | Two seconds of walking for three of them, estimated. Those from Runic Ward need none |
| Skills that spend a charge for a stronger version | Rain of Arrows, Spiral Volley, Explosive Spear, Storm Lance, Glacial Lance, Bloodied Blade, Gladiator's Prowess, Sand Scour, Flicker Strike, Falling Thunder and Oil Barrage. Only as many uses are stronger as the build makes charges |
| Sniper's Mark | Not offered. It helps one critical hit, Path of Building counts all of them |
| Derange | Not offered. It makes the skill cost Energy Shield, and nothing here asks whether that comes back |
| Supports for buffs, curses and heralds | Chosen like those of the main skill. The same bonus from two buffs counts once |
| Triggers: Cast on Critical, Cast on Elemental Ailment, Elemental Invocation | For 34 spells. Another skill fills the gem, the player pays for that one. Four supports instead of five |
| Heralds | They are there with their supports. Their explosions need kills |
| Infernal Cry | With the time it takes to shout |
| Charges | As many as critical hits, stuns or Combat Frenzy really bring, and none that something spends |
| Engage beside Eviscerate | Three Frenzy Charges for every parry, one chance every 4 seconds. Eviscerate takes all charges at once and strikes three times for each, more than the maximum are lost, additional ones from passives and supports as well. Bleeding and ignite end in the pause between two uses |
| Skills from items | 38 of them can be the main skill, for example Fangs of Agnar, Blazing Vortex or Chaos Bolt. The item stays on, whatever else the search changes |
| Time-Lost Jewels | With the affixes that strengthen passives in a radius. Not with the smallest budget |
| From Nothing and Controlled Metamorphosis | They allow passives around a keystone or in a ring without a path to them. The search looks where several good ones lie together |
| Uniques on a base of their own | 28 of them, like Sable Edge or Liminal Coil. That wand knows no limit for curses, and each curse costs time |
| Runeforged and Runemastered items, rings and belts from the Genesis tree | Only if somebody allows them, they are hard to get. Armour, shields and foci can be Runeforged and get affixes, 294 uniques have other bases, and the guide marks each of them |
| Supports with a price | Rageforged takes 10 Rage for every use. Extraction, Medved's Felling, Sacrificial Offering, Guatelitzi's Ablation and Atziri's Impatience take life. Who has none, like with Chaos Inoculation, cannot use them |
| Skills from ascendancies | The five concoctions of the Pathfinder, with as many throws as the charges of a mana flask allow, the Infernal Hound, the Wild Protector and Manifest Weapon |
| Dark Consequences from the support Doedre's Undoing | Toads from two cursed areas, eight explosions a second. The enemy stands in both 75 % of the time, estimated |
| Totems and ballistas | Shockwave Totem, Siege Ballista, Artillery Ballista, Dark Effigy, and Mortar Cannon for grenades. As many as a player can keep up |
| Minions | 9 minion skills, spectres and companions, as many as the Spirit pays for. Monsters are those Path of Building recommends |
| Pain Offering, Soul Offering | 70 % of the time, and only with skeletons. Those that a sceptre brings are enough. Casting them again takes time |
| Spell Totem and Ancestral Warrior Totem | Three charges for every totem. Another skill of the player makes them, with critical hits, stuns or good timing. Without such a skill there are no totems. Spirit warriors rest after their strike, Path of Building does not know that |
| Supports for charges | Enduring Impact, Perfected Endurance, Charge Profusion and Perpetual Charge |
| Siphoning Strike beside a quarterstaff skill | A Power Charge every 4 seconds, if the main skill shocks the enemy |
| Charged Staff | Takes all Power Charges and works as long as they last |
| Rage | Comes with melee hits from passives, items and supports, or regenerates. 10 are lost per second, but only 2 seconds after the last hit |
| Withered | 5 % more damage over time for each one, 10 at most. From Withering Presence, Withering Touch and items, as many as last at the same time. With Blackflame or Cospri's Will they stay |
| Mana Remnants, Life Remnants | As many as the character needs and as critical hits on an enemy with an elemental ailment, or hits, bring. Fetching four of them takes two seconds, less with more reach and none in close combat |
| Skills that Path of Building marks as "average only" | Ordinary attacks, and skills that are held and released, have the speed it knows. Explosions that something else has to cause come once in two seconds at most |
| Flameblast, Supercharged Slam, Bonestorm, Incinerate | Held until all stages are gathered. The end of Flameblast (0.6 seconds) and Supercharged Slam (1 second) takes time too, Path of Building leaves it out |
| Burning, chilled, shocked, poisoned and bleeding enemies, recent critical hits | If the hits of the main skill cause it at least 95 % of the time. Shock also makes all damage stronger |
| Infernal Step | Three Sacrificial Flames, one more with every use |
| Exposure from Fire, Cold and Lightning Exposure | 8 seconds for every ignite, freeze or shock of the main skill |
| Berserk | Stronger Rage, and the life it costs has to come back |
| War Banner, Defiance Banner, Dread Banner | Stand as long as the Glory from attacks pays for the next one, 10 per hit on a boss and twice a second at most. Only one at a time |
| Trinity | 100 points for every element that is the strongest one in at least 3 of 16 hits |
| Wind Dancer | Two of three stages, because hits take them away |
| Passives of ascendancies | 55 big ones have a rule of their own, because Path of Building gives them no number. Passives are chosen in pairs, since many pay off only together. All 259 are listed in [ASCENDANCIES.md](ASCENDANCIES.md) |
| Skills that passives trigger | Hollow Focus, Hollow Resonance, Elemental Expression, Elemental Storm, Blades of the Blackguard, Sand of the Dunes, Waves of Justice, Elemental Surge, Dart Traps, Apocalypse and the explosions of Temper Weapon hit beside the main skill, as often as it sets them off |
| Skills of passives that take time | Apocalypse, Temper Weapon and Time Snap cost the time and mana for using them, like curses |
| Third ring, runes in the body, normal body armour | The Ritualist, the Martial Artist and the Smith of Kitava have them. The search fills the slots, the rule check knows who may |
| Passives that another one opens | 192 for the Oracle and a few others, and attribute passives of the Pathfinder that give damage |
| Broken armour | From skills with a fixed number like Armour Breaker, and as a part of the damage from passives, 15 seconds each time. Armour Breaker also works beside another mace skill |
| Scavenged Plating, Jagged Edge | As often as armour breaks and impales are pulled out |
| Sigil of Power from a staff | Stages for the mana that is spent in it |
| Demon Form | Until half of the life is burnt, then 16 seconds without. Only if that is worth it |
| Into the Breach | Two purple flames on average |
| Mana Tempest | With all the mana it eats, and a new one every 5 seconds |
| Curses by hand | They cost time and mana, again each time they run out |
| Blasphemy | One curse as an aura, for Spirit instead of time |
| Rewards of the campaign with a choice | The better choice for the build |
| Packs of monsters, for builds for maps | Area, projectiles, chains, pierce, forks and strikes decide how many monsters a use hits. Damage beyond their life is lost, and the way to the next pack takes time. See [PROBLEMS.md](PROBLEMS.md) |

## Still missing

| Order | Mechanic | Why it matters |
|---|---|---|
| 1 | Damage that a support adds to the main skill | For example Living Lightning or Volcanic Eruption. On finished builds it was 15 % at most, less than any ordinary support brings in its place |
| 2 | Frenzy Charges from Sniper's Mark | How many charges a boss gives is nowhere written |
| 3 | Marks and curses from Hand of Chayula, Pounce and the Ezomyte Standard, Exposure from other skills | They cost no time of their own. Marks last for one critical hit |
| 4 | Other warcries, offerings and Invocations | Path of Building calculates only a part of them, or nothing |

## Stays out, and why

- **60 supports.** 21 need kills or corpses. The others have an effect that Path of Building does not calculate, for example Combo Finisher or
  Spectral Volley. Their number would be too good.
- **More than one stage of Worldcutter.** How long a stage takes is nowhere written.
- **What a charge adds to Lightning Spear, Whirlwind Lance, Bonestorm and Flame Breath.** The first three only hit
  more enemies or a larger area with it, and Path of Building does not calculate it for Flame Breath.
- **Infusions from Orb of Storms and Snap.** An orb brings one every 12 seconds and costs more time than it gives
  back, Snap needs an ailment that it takes away.
- **Hollow Form and Fire Spell on Hit as ways to use the main skill.** The numbers for both are in
  [ASCENDANCIES.md](ASCENDANCIES.md). Attacking and casting by hand is stronger.
- **Impales.** Path of Building calculates them as in the first game, with a number of stacks that somebody types in.
- **Everything that needs corpses or kills** when the enemy is a lone boss, like Detonate Dead.
- **Eight skills from items** that need a minion to give up, a dying enemy or another skill first, like Power Siphon.
- **Frenzied Riposte with the sword Greentusk.** It brings even more charges than Engage, but nobody knows how many
  hits fit into the time that an enemy is parried.
- **Timeless Jewels.** What they turn the passives into depends on a number between 1 and 8000 on the jewel, and
  nobody finds one with a wanted number.
- **Cast on Dodge.** Path of Building counts as if somebody rolled without a pause.
- **Charms and unique flasks.** They work for a moment when something happens, not all the time.
- **The second weapon set.** It does not make one skill stronger, because both sets share the same passive points.
- **24 uniques** with a drawback that Path of Building ignores, for example Hateforge or Indigon.
- **Rare weapons with a Runeforged base.** Path of Building has such bases, but nearly all of them belong to a unique. Uniques can have them.
- **Affixes that a single passive of the Genesis tree gives**, like more Archon effect. Nobody says how many fit on one item.

## Minions

If the main skill summons, the damage of all minions of the character counts together, and free Spirit goes to more
minions or another kind. They share one command per second and the place around the boss, and of the same ailment only
the strongest counts. This holds for new builds and for
improving one.
