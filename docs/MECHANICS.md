# Game mechanics: what the search can use and what is missing

Made by going through all 581 skill gems, 658 supports and 507 uniques of Path of Building 2 (0.28.0) and by
taking four strong characters from poe.ninja apart. "Order" is the order in which they are built in. It follows
how many players use a mechanic and how much damage it brings.

A mechanic counts as done when the search can pick it, the independent rule check knows it, and it has a test.

| Order | Mechanic | What was missing | State |
|---|---|---|---|
| 1 | Two weapons at once, Giant's Blood, sceptre in the other hand | Used by most sword players | done |
| 2 | Mana flask | Without it the strongest Lightning Arrow players could pay for 17 % of their shots | done |
| 3 | Skills whose damage is in a later part, or that have to be earned | 12 of 183 skills showed no damage at all, among them Sandblast (Glory), Rolling Slam, Spearfield and Tempest Bell | open |
| 4 | Skills that prepare the next attack, like Barrage | Barrage and 15 other buffs left out. Path of Building counts Barrage for every shot although it only helps the next one, so this also needs a correction | open |
| 5 | Marks | 4 skills left out. Voltaic Mark is worth 15 to 34 % for Lightning Arrow | open |
| 6 | Curses and exposure on a boss with their own supports, supports for buffs | Buffs and curses are used, but always without supports | open |
| 7 | Triggers: Cast on Elemental Ailment, on Critical, on Dodge, Invocations and so on | 8 gems left out. 87 % of all Comet players use one | open |
| 8 | Heralds and warcries | 5 and 8 skills left out | open |
| 9 | Charges (Power, Frenzy, Endurance) | Never counted, because nobody checked if a build can make them | open |
| 10 | Totems and ballistas | 7 skills left out | open |
| 11 | Minions, spectres and companions as the skill to search for, offerings | An existing minion build can be measured and improved, but not found from nothing | open |
| 12 | Life flask for skills that cost life, charms, unique flasks | Only the plain mana flask counts | open |
| 13 | Jewels with a radius, Time-Lost and Timeless Jewels | Only plain jewels and some uniques | open |
| 14 | Rewards of the campaign with a choice | 7 passives that every character has | open |
| 15 | Second weapon set with its own passives | | open |
| 16 | Skills from items and supports as main skill | For example Doedre's Undoing | open |

## Stays out for now, and why

- **69 supports** with an effect that Path of Building does not calculate, for example Rageforged, Combo Finisher or
  Spectral Volley. Their number would be too good.
- **Everything that needs corpses or kills** when the enemy is a lone boss.
- **Runeforged bases and properties from the Genesis tree.** Too hard to get, this was decided on purpose.

Two gaps belong to the mode that improves an existing build: it counts the damage of only one minion skill, and it
does not use free Spirit.
