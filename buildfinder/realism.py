"""Turns Path of Building's numbers into numbers a player can reach.

A search for the highest number also finds every place where the calculator is
too generous. Every rule below stands for one such place that really happened.
Rules are plain functions of measured facts, so each one is testable without
Path of Building, and every correction is listed in the finished guide.

The same rules apply to our builds and to real ones. That is what makes the
comparison fair.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

from .model import Goal
from .packs import BESIDE, LIFE, SIZE, WAIT, Blow, Clear, Reach, clear

# Things a lone boss never delivers, however good the build is.
NEVER_ON_BOSS = {
    "kill": "needs a kill",
    "corpse": "needs a corpse",
    "culling": "needs a dying enemy",
    "minion_death": "needs dying minions",
    "detonator": "nothing in the build sets it off",
    "no_trigger": "nothing in the build triggers it",
    "uncounted": "nobody knows how many minions are out",
}
MELEE_MINIONS_AROUND_BOSS = 12
MIN_SUSTAIN = 0.05
# Everybody carries a mana flask: 20 % quality and an ordinary affix with 40 % more
# recovery. With an affix for more charges it works nine times for 3 seconds, which
# is as long as one keeps firing at a boss without a pause.
FLASK_BOOST = 1.2 * 1.4
# A life flask has to heal as well, so only a part of it pays for skills that cost life.
LIFE_FLASK_FOR_SKILLS = 0.5
ENOUGH_EHP = 40_000
# A build above the price limit loses this at once, so that no winner is a little too dear, and more the dearer
# it is, so that a search finds its way down.
TOO_DEAR = 0.5


@dataclass(frozen=True)
class Source:
    """One part of the damage, measured against the goal's enemy."""

    name: str
    dps: float
    from_main: bool = True            # belongs to the chosen skill
    kind: str = "hit"                 # hit | dot | ailment | minion | trigger
    needs: tuple[str, ...] = ()
    # lasting effects (storms, clouds, ground)
    duration: float | None = None
    interval: float | None = None     # seconds between two casts
    counted_as_lasting: bool = False  # PoB assumed it is always there
    # raining skills: PoB lets every bolt hit the same enemy
    area_radius: float | None = None
    bolt_radius: float | None = None
    # ailments that need luck
    chance: float | None = None       # chance per hit, 0..1
    hits_per_second: float | None = None
    roll: tuple[float, float] | None = None     # lowest roll as part of the highest, and the roll PoB assumes, 0..1
    crit: tuple[float, float, float] | None = None      # chance per hit, share of critical ones PoB assumes, how much stronger
    burst: float = 1.0                # so many hits come together, then there is a pause
    spread: float = 0.0               # seconds from the first to the last of them
    # limited uses: glory, combo, consumed charges
    uses_per_second: float | None = None
    max_uses_per_second: float | None = None
    # another skill makes one use much stronger, Path of Building counts all of them like that:
    # (how much stronger, seconds until the next time, seconds it takes, uses per second)
    empowered: tuple[float, float, float, float] | None = None
    # minions
    by_minion: bool = False
    count: int = 1
    melee_minion: bool = False
    crowd: int = 0                    # short-range minions of all kinds together
    # only for packs, see packs.py
    reach: Reach | None = None        # None: nothing is known, so it hits one monster
    uses: float = 0.0                 # per second, as often as it really can be used. Of all minions together
    by: str = ""                      # the kind of minion


@dataclass(frozen=True)
class Facts:
    """Everything the calculator measured for one build."""

    sources: tuple[Source, ...] = ()
    ehp: float = 0.0
    max_hits: tuple[float, ...] = ()       # largest survivable hit per damage type
    life: float = 0.0
    mana: float = 0.0
    energy_shield: float = 0.0
    mana_cost: float = 0.0                 # per second
    mana_gain: float = 0.0
    flask_mana: float = 0.0                # per second while a plain mana flask works
    flask_life: float = 0.0                # the same for a life flask
    life_cost: float = 0.0
    life_gain: float = 0.0
    ward_cost: float = 0.0                 # Runic Ward for the main skill itself
    ward_gain: float = 0.0
    spirit: float = 0.0
    spirit_used: float = 0.0
    curses: int = 0
    curse_limit: int = 1
    resists: tuple[float, float, float] = (75, 75, 75)
    chaos_resist: float = 0.0
    chaos_immune: bool = False
    missing_attributes: float = 0.0
    problems: tuple[str, ...] = ()         # hard errors seen by the engine
    helpers: tuple[tuple[str, float], ...] = ()    # skills that only work for this share of the time
    charges: tuple[tuple[str, int], ...] = ()      # (Power, 3): what the character has on average
    minions: float = 0.0                   # how many are out, if they are the main skill
    allies: tuple[tuple[str, float], ...] = ()     # (Skeletal Sniper, 2): the other minions that count
    infused: float = 0.0                   # share of the casts that find an infusion
    charged: float = 0.0                   # share of the uses that find a charge to spend
    busy: float = 0.0                      # share of the time that goes into warcries and the like
    cost: float = 0.0                      # divine orbs for everything the player does not have yet, only if there is a limit
    # only for packs, see packs.py
    monster: float = 0.0                   # life of an ordinary monster
    pace: float = 0.0                      # uses per second while the skill is ready
    movement: float = 1.0                  # speed, 1 = no bonus
    walking: float = 0.0                   # part of it that is left while the skill is used
    ready: float = 0.0                     # seconds until the first totems stand
    extra: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Correction:
    rule: str
    target: str
    factor: float
    why: str


@dataclass(frozen=True)
class Verdict:
    dps: float
    ehp: float
    score: float
    raw_dps: float
    corrections: tuple[Correction, ...] = ()
    problems: tuple[str, ...] = ()
    facts: Facts | None = None
    clear: Clear | None = None      # packs, if the build is for maps. Then dps is what it says

    @property
    def valid(self) -> bool:
        return not self.problems


# -- rules for one damage source --------------------------------------------
def rule_needs(s: Source, goal: Goal):
    for need in s.needs:
        if need in NEVER_ON_BOSS and (goal.enemy != "None" or need in ("detonator", "no_trigger", "uncounted")):
            return 0.0, NEVER_ON_BOSS[need]


def rule_uptime(s: Source, goal: Goal):
    """A storm of 1.5 s cast every 10 s is there 15 % of the time, not always."""
    if s.counted_as_lasting and s.duration is not None and s.interval:
        share = min(1.0, s.duration / s.interval)
        if share < 1:
            return share, f"active {share:.0%} of the time"


def rule_rain(s: Source, goal: Goal):
    """Bolts land anywhere in the area, only some of them touch the boss. An ordinary monster is smaller."""
    if s.area_radius and s.bolt_radius is not None:
        packs = goal.purpose == "maps"
        if packs and s.reach and s.reach.shape == "each":
            return None
        touch = (SIZE if packs else goal.boss_radius) + s.bolt_radius
        share = min(1.0, (touch / s.area_radius) ** 2)
        if share < 1:
            return share, f"{share:.0%} of the bolts hit one {'monster' if packs else 'boss'}"


def rule_luck(s: Source, goal: Goal):
    """An ailment with a small chance is not always there."""
    if s.chance is None or s.hits_per_second is None or s.duration is None:
        return None
    chance = 1 - (1 - min(1.0, max(0.0, s.chance))) ** s.burst
    tries = max(0.0, s.hits_per_second * (s.duration + s.spread)) / s.burst
    share = chance * tries if tries < 1 else 1 - (1 - chance) ** tries
    if share < 0.995:
        return share, f"active {share:.0%} of the time"


def rule_roll(s: Source, goal: Goal):
    """The enemy suffers from the strongest of many ailments. With fewer hits there is less to choose from."""
    if s.roll and s.hits_per_second and s.duration:
        (least, assumed), many = s.roll, max(s.hits_per_second * s.duration, s.burst) * min(1.0, s.chance or 0)
        real, share = max(0.5, many / (many + 1)), 1.0
        if s.crit:
            chance, crits, worth = s.crit
            share = min(1.0, (1 + (1 - (1 - chance) ** max(many, 1)) * (worth - 1)) / (1 + crits * (worth - 1)))
        if real < assumed - 0.01 or share < 0.99:
            share *= min(1.0, (least + (1 - least) * real) / (least + (1 - least) * assumed))
            return share, f"best of {max(1, many):.1f} hits, not of more"


def rule_uses(s: Source, goal: Goal):
    """Glory, combo and consumed charges limit how often a skill can be used."""
    if s.uses_per_second and s.max_uses_per_second is not None:
        share = min(1.0, s.max_uses_per_second / s.uses_per_second)
        if share < 1:
            return share, f"only {s.max_uses_per_second:.2f} uses per second are possible"


def rule_empowered(s: Source, goal: Goal):
    """Barrage repeats the next shot, not every one, and it takes time to use."""
    if s.empowered:
        more, wait, takes, speed = s.empowered
        wait = max(wait, takes + 1 / speed)
        shots = (wait - takes) * speed
        with_it = (shots - 1 + more) / (wait * speed)
        if with_it < 1:
            return 1 / more, "Barrage takes more time than it brings at this attack speed"
        return with_it / more, f"Barrage helps 1 of {shots:.0f} shots and takes time to use"


def rule_crowd(s: Source, goal: Goal):
    """Only so many short-range minions fit around one enemy."""
    crowd = max(s.count, s.crowd)
    if s.melee_minion and crowd > MELEE_MINIONS_AROUND_BOSS and goal.enemy != "None":
        return MELEE_MINIONS_AROUND_BOSS / crowd, f"only {MELEE_MINIONS_AROUND_BOSS} fit around a boss"


def rule_side_effect(s: Source, goal: Goal):
    """A build for a skill has to deal damage with that skill."""
    if not s.from_main:
        return 0.0, "does not come from the chosen skill"


SOURCE_RULES = (rule_side_effect, rule_needs, rule_uptime, rule_rain, rule_luck, rule_roll,
                rule_uses, rule_empowered, rule_crowd)


# -- rules for the whole build ------------------------------------------------
def sustain(facts: Facts) -> tuple[float, str]:
    """Share of the casts that costs can really be paid for while a boss fight lasts."""
    share, why = 1.0, ""
    for name, cost, gain in (("mana", facts.mana_cost, facts.mana_gain + FLASK_BOOST * facts.flask_mana),
                             ("life", facts.life_cost,
                              facts.life_gain + LIFE_FLASK_FOR_SKILLS * FLASK_BOOST * facts.flask_life),
                             ("Runic Ward", facts.ward_cost, facts.ward_gain)):
        if cost > 0 and gain < cost:
            part = max(MIN_SUSTAIN / 10, gain / cost)
            if part < share:
                share, why = part, f"{name} pays for {gain / cost:.0%} of the casts"
    return share, why


def plausible_ehp(facts: Facts) -> float:
    """One passive once faked 372k effective HP on a character that could take
    a 5k hit. Avoidance and recovery help, but not without limit."""
    hits = [max(1.0, h) for h in facts.max_hits if math.isfinite(h)]   # immune = no limit
    if not hits:
        return facts.ehp
    mean = math.exp(sum(math.log(h) for h in hits) / len(hits))
    return min(facts.ehp, 6 * mean)


def defence_value(ehp: float, weight: float = 0.5) -> float:
    """Square root of effective HP unless somebody wants more damage or more defence, and much flatter above what
    strong real builds have. Otherwise the search stacks avoidance to 120k while damage falls behind."""
    ehp = max(ehp, 0.0)
    if ehp <= ENOUGH_EHP:
        return ehp ** weight
    return ENOUGH_EHP ** weight * (ehp / ENOUGH_EHP) ** (0.3 * weight)


def problems(facts: Facts, goal: Goal) -> tuple[str, ...]:
    found = list(facts.problems)
    if facts.spirit_used > facts.spirit + goal.spirit_debt + 0.5:
        found.append(f"reserves {facts.spirit_used:.0f} Spirit but has {facts.spirit:.0f}")
    if facts.curses > facts.curse_limit + goal.curse_debt:
        found.append(f"{facts.curses} curses, allowed are {facts.curse_limit}")
    return tuple(found)


def misses(facts: Facts, ehp: float, goal: Goal) -> tuple[str, ...]:
    """The minimum values a build does not reach."""
    found = [f"{r:.0f}% {name} resistance instead of {goal.must_resist}%"
             for name, r in zip(("fire", "cold", "lightning"), facts.resists) if r < goal.must_resist]
    if not facts.chaos_immune and facts.chaos_resist < goal.min_chaos_resist:
        found.append(f"{facts.chaos_resist:.0f}% chaos resistance instead of {goal.min_chaos_resist}%")
    if ehp < 0.99 * goal.min_ehp:           # a few points less are no reason to complain
        found.append(f"{ehp:,.0f} effective HP instead of {goal.min_ehp:,.0f}")
    if facts.missing_attributes >= 0.5:     # the numbers above count everything as if it worked
        found.append(f"{facts.missing_attributes:.0f} attribute points too few, so not all gems and items can be used")
    return tuple(found)


def price_factor(cost: float, goal: Goal) -> float:
    """Score of a build that is above the limit for everything together."""
    if goal.total is None or cost <= goal.total:
        return 1.0
    return TOO_DEAR * ((1 + goal.total) / (1 + cost)) ** 2


def defence_factor(facts: Facts, goal: Goal, ehp: float = math.inf) -> float:
    """Every missing point costs score, so that the search is pulled towards
    capped resistances and met requirements instead of running into a wall.
    Every divine orb above the limit for the whole build does as well."""
    missing = sum(max(0.0, goal.min_resist - r) for r in facts.resists)
    factor = 0.985 ** missing * 0.97 ** facts.missing_attributes
    factor *= 0.92 ** sum(max(0.0, goal.must_resist - r) for r in facts.resists)
    if not facts.chaos_immune:
        factor *= 0.98 ** max(0.0, goal.min_chaos_resist - facts.chaos_resist)
    if ehp < goal.min_ehp:
        factor *= (max(ehp, 1.0) / goal.min_ehp) ** 1.5
    if goal.min_life and facts.life + facts.energy_shield < goal.min_life:
        factor *= (facts.life + facts.energy_shield) / goal.min_life
    factor *= price_factor(facts.cost, goal)
    return max(factor, 1e-60)       # never zero, so that the first steps still show a direction


DODGING = 0.3           # of a fight nobody attacks, estimated


def with_breaks(facts: Facts, goal: Goal, share: float = DODGING) -> Verdict:
    """The same build in a fight where the player has to dodge. Minions go on, and so does what already burns."""
    return judge(replace(facts, busy=1 - (1 - facts.busy) * (1 - share)), goal)


def _known(facts: Facts) -> list[Correction]:
    """Already part of the numbers, but a player should know it."""
    found = []
    if facts.infused:
        found.append(Correction("infused", "the infused version", facts.infused, "casts that find an infusion"))
    if facts.charged:
        found.append(Correction("charged", "the version that spends charges", facts.charged, "uses that find a charge"))
    return found + [Correction("helper", name, share, "works that share of the time")
                    for name, share in facts.helpers if share < 0.995]


def one_enemy(facts: Facts, goal: Goal) -> tuple[float, list[Correction]]:
    """Damage per second to an enemy that stays alive, a boss."""
    total, corrections = 0.0, []
    free = 1.0 if facts.minions else 1 - facts.busy         # minions do not wait for the player
    waiting = 0.0
    for source in facts.sources:
        # The strongest ignite goes on while the player does something else, there are only fewer to choose from.
        goes_on = source.roll and source.hits_per_second and source.duration
        if goes_on:
            source = replace(source, hits_per_second=source.hits_per_second * free)
        dps = _after_rules(source, goal, corrections)
        if not goes_on:
            waiting += dps * (1 - free)
        total += dps
    corrections += _known(facts)
    if free < 1:
        corrections.append(Correction("busy", "all damage" if waiting >= 0.999 * (1 - free) * total else "everything but ailments", free,
                                      "the rest of the time goes into curses, warcries, collecting infusions and the like"))
        total -= waiting

    share, why = sustain(facts)
    if share < 1:
        corrections.append(Correction("sustain", "all damage", share, why))
        total *= share
    return total, corrections


def _after_rules(source: Source, goal: Goal, corrections: list[Correction]) -> float:
    """What is left of one source. Everything that was taken off goes on the list."""
    dps = source.dps
    if not math.isfinite(dps) or dps < 0:
        corrections.append(Correction("broken number", source.name, 0.0, "not a finite number"))
        return 0.0
    for rule in SOURCE_RULES:
        result = rule(source, goal)
        if result is None or dps == 0:
            continue
        factor, why = result
        corrections.append(Correction(rule.__name__[5:], source.name, factor, why))
        dps *= factor
    return dps


def packs(facts: Facts, goal: Goal) -> tuple[Clear, list[Correction]]:
    """Time for a pack and for the way to the next one. The rules are the same, but monsters do not live long enough for
    ailments to pile up, what burns goes on while the player walks on, and the way is a break for mana and cooldowns."""
    blows, corrections = [], []
    for source in facts.sources:
        uses, lasts, after = source.uses or 1.0, source.duration or 0.0, 0.0
        strongest = source.kind == "ailment" and source.roll        # of many on one monster only one counts
        dps = _after_rules(replace(source, duration=min(lasts, WAIT)) if strongest else source, goal, corrections)
        if strongest or source.counted_as_lasting:
            after = dps * max(0.0, min(lasts, WAIT) - 1 / uses)
        elif source.kind == "ailment" and lasts > WAIT and dps:     # these add up, and each needs its time
            corrections.append(Correction("wait", source.name, WAIT / lasts, f"nobody waits longer than {WAIT:g} seconds for it"))
            dps *= WAIT / lasts
        blows.append(Blow(dps, uses, source.reach or Reach(), after, source.by))
    corrections += _known(facts)
    share, why = sustain(facts)
    alone = bool(facts.minions)                 # they fight, the player does something else
    result = clear(blows, facts.monster or LIFE, pace=facts.pace, free=1.0 if alone else 1 - facts.busy, paid=share,
                   speed=facts.movement, walking=BESIDE if alone else facts.walking, ready=facts.ready)
    if facts.busy and not alone:
        corrections.append(Correction("busy", "the time for fighting", 1 - facts.busy,
                                      "the rest of it goes into curses, warcries, collecting infusions and the like"))
    if result.wait > 0.005 * result.seconds:
        corrections.append(Correction("sustain", "all damage", 1 - result.wait / result.seconds,
                                      why or "the skill is not ready again at the next pack"))
    return result, corrections


def judge(facts: Facts, goal: Goal) -> Verdict:
    raw, clearing = sum(s.dps for s in facts.sources), None
    if goal.purpose == "maps":
        clearing, corrections = packs(facts, goal)
        total = clearing.dps
    else:
        total, corrections = one_enemy(facts, goal)
    ehp = plausible_ehp(facts)
    if ehp < facts.ehp:
        corrections.append(Correction("ehp", "effective HP", ehp / facts.ehp,
                                      "far above every hit it survives"))
    found = problems(facts, goal)
    score = 0.0 if found else total * defence_value(ehp, goal.weight) * defence_factor(facts, goal, ehp)
    return Verdict(total, ehp, score, raw, tuple(corrections), found, facts, clearing)
