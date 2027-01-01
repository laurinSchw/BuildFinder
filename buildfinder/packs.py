"""How fast a character clears packs of ordinary monsters, for builds that are meant for maps.

Path of Building knows what a build does to one monster. Here that becomes the time for a whole pack and for the way
to the next one. The model is simple on purpose: a round pack of equal monsters, now and then with a rare one in it,
and damage beyond the life of a monster is lost. It is made of plain numbers, so it can be tested without a calculator.
What is estimated stands in docs/PROBLEMS.md.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

MONSTERS = 12           # in one pack
LIFE = 36_012.0         # of an ordinary monster of level 85, for a calculator that does not say it
PACK = 3.5              # metres from its middle to its edge
SIZE = 0.5              # metres from the middle of a monster to its edge
GAP = 8.0               # metres to walk to the next pack
SPEED = 3.7             # metres per second of a character without any bonus, from the game data
RARE_EVERY = 4          # so many packs for each one with a rare monster
RARE_LIFE = 6.0         # times the life of an ordinary one
STRAY = 0.5             # of all projectiles after the first find a monster, the others fly past
WAIT = 2.0              # seconds that somebody lets a monster burn or stand in a storm before it has to be dead
BESIDE = 0.5            # of the normal speed while minions do the fighting


@dataclass(frozen=True)
class Reach:
    """What one use touches, as far as it can be told without the pack."""

    radius: float = 0.0         # metres around each place it strikes, 0 = only what it is aimed at
    places: float = 1.0         # projectiles, and the targets they pierce, chain or fork to. A weaker hit is a part of one
    # round | front: a cone or a swing, half of the circle | line: a wave, radius is half its width | each: round, and something
    # comes down beside every monster in it
    shape: str = "round"
    strikes: float = 0.0        # further targets that an item or a passive allows
    others: bool = False        # never the monster it is aimed at, like the beams of Lightning Arrow


@dataclass(frozen=True)
class Blow:
    """One part of the damage, with everything that cannot be kept up taken off already."""

    dps: float                  # against one monster that it reaches
    uses: float                 # per second, of everybody who deals it together
    reach: Reach = Reach()
    after: float = 0.0          # damage that still comes after the last use
    by: str = ""                # "" = the player, otherwise a kind of minion


@dataclass(frozen=True)
class Clear:
    """What the guide says about it. Times are averages for one pack."""

    dps: float                  # life that monsters really lose per second, walking included
    reached: float              # monsters that one use hits
    fight: float                # seconds
    walk: float
    wait: float                 # seconds in which nothing is ready or paid for
    single: float               # damage per second to one monster, if it lived long enough
    life: float                 # of one ordinary monster

    @property
    def seconds(self) -> float:
        return self.fight + self.walk + self.wait


def along(half: float) -> float:
    """Monsters in a line through the middle of the pack."""
    return MONSTERS * min(1.0, 4 * half / (math.pi * PACK))


DEPTH = along(SIZE) - 1     # further monsters behind the first one that a projectile can pierce


def reached(reach: Reach | None) -> float:
    """Monsters of the pack that one use hits. Several projectiles find the same ones again, so it never gets beyond the pack."""
    if reach is None:
        return 1.0
    if reach.shape == "line":
        each = along(reach.radius)
    else:
        each = MONSTERS * min(1.0, reach.radius / PACK) ** 2 * (0.5 if reach.shape == "front" else 1.0)
    if not reach.others or not reach.radius:
        each = max(1.0, each)
    each = min(each + reach.strikes, MONSTERS)
    places = max(reach.places, 1.0)
    found = MONSTERS * (1 - (1 - each / MONSTERS) ** places) if each < MONSTERS else float(MONSTERS)
    return min(found, MONSTERS - 1.0) if reach.others else max(1.0, found)


def needed(life: float, blow: float, after: float = 0.0) -> float:
    """Uses until a monster is dead. The last one is half wasted on average, and nothing kills with less than one."""
    return max(1.0, (life - after) / blow + 0.5) if blow > 0 else math.inf


def _far(blow: Blow) -> float:
    """So many monsters take part of it, counted from the one it is aimed at."""
    return reached(blow.reach) + blow.reach.others


def _kills(blows: list[Blow], uses: float, life: float) -> float:
    """Monsters that one use of a skill kills. Some of its parts reach further than others."""
    ends = [(_far(b), b) for b in blows]
    total, begin = 0.0, 0.0
    for end in sorted({1.0, *(far for far, _ in ends)}):
        here = [b for far, b in ends if far >= end and (end > 1 or not b.reach.others)]
        total += (end - begin) / needed(life, sum(b.dps for b in here) / uses, sum(b.after for b in here))
        begin = end
    return total


def clear(blows, life: float, *, pace: float = 0.0, free: float = 1.0, paid: float = 1.0, speed: float = 1.0,
          walking: float = 0.0, ready: float = 0.0) -> Clear:
    """``pace``: uses per second if nothing had to be waited for, 0 = it never has to. ``free``: share of the time that is not
    spent on curses and the like. ``paid``: share of the uses that mana, life and so on pay for without a break.
    ``speed``: movement speed, 1 = no bonus. ``walking``: the part of it that is left while the skill is used.
    ``ready``: seconds before the fight can begin at each pack, for placing totems."""
    blows = [b for b in blows if b.dps > 0 and b.uses > 0]
    single = sum(b.dps for b in blows if not b.reach.others)
    groups: dict[str, list[Blow]] = {}
    for blow in blows:
        groups.setdefault(blow.by, []).append(blow)
    uses = {by: max(b.uses for b in group) for by, group in groups.items()}
    rate = sum(_kills(group, uses[by], life) * uses[by] for by, group in groups.items())
    way = GAP / (SPEED * max(speed, 0.1))
    if rate <= 0 or life <= 0:
        return Clear(0.0, 0.0, math.inf, way, 0.0, single, life)
    hits = sum(uses[by] * max(map(_far, group)) for by, group in groups.items()) / sum(uses.values())
    once = 1 / sum(uses.values())
    pack = max(MONSTERS / rate, once)
    rare = RARE_LIFE * life / single + once / 2 if single > 0 else math.inf
    # Who has to wait for the next use walks in the meantime. Of several kinds of attackers only the player waits.
    quick = min(1.0, uses[""] / pace) if pace > 0 and "" in uses and len(uses) == 1 else 1.0
    fight = walk = wait = 0.0
    for share, time in ((1 - 1 / RARE_EVERY, pack), (1 / RARE_EVERY, max(rare, pack + rare / hits))):
        acts = time * quick / max(free, 0.01) + ready
        goes = max(0.0, way - acts * walking)
        fight, walk = fight + share * acts, walk + share * goes
        wait += share * max(0.0, max(time / max(free, 0.01), acts / max(paid, 1e-6)) - acts - goes)
    seconds = fight + walk + wait
    full = (MONSTERS + RARE_LIFE / RARE_EVERY) * life
    return Clear(full / seconds if math.isfinite(seconds) else 0.0, hits, fight, walk, wait, single, life)
