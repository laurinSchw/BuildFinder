"""What the search needs to know about the game, independent of its origin.

``engine.extract`` fills this from Path of Building's own data. The tests fill
it with a tiny invented game whose best build is known.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace

from .model import Affix, BODY_RUNES, Build, Group, Item, MORE_SLOTS, SLOTS
from .treegraph import TreeGraph



@dataclass(frozen=True)
class Budget:
    price: float                            # most divine orbs for one unique, support, rune or anoint
    good: int                               # affixes of a good tier on one rare item


# What a player can get. Without a budget ("any") nothing here counts, that is
# only for tests and for measuring builds of others.
BUDGETS = {"cheap": Budget(1.0, 1), "medium": Budget(10.0, 2), "high": Budget(100.0, 3),
           "none": Budget(10.0, 2)}         # none = no uniques
CHEAP = BUDGETS["cheap"].price


def limits(goal) -> Budget | None:
    """What one thing may cost and how good a rare item may be. None = no limit."""
    preset = BUDGETS.get(goal.budget)
    if goal.price is None and goal.good is None and goal.total is None:
        return preset
    price = goal.price if goal.price is not None else preset.price if preset else math.inf
    if goal.total is not None:              # one thing cannot cost more than all of them
        price = min(price, goal.total)
    return Budget(price, goal.good if goal.good is not None else preset.good if preset else GearRules.max_affixes)


def for_sale(goal) -> bool:
    """Only uniques that enough people sell?"""
    return goal.listed and limits(goal) is not None


RADIUS = "radius_jewel"                     # tag of jewels that make the passives around them stronger
FREEING = ("From Nothing", "Controlled Metamorphosis")      # jewels that allow passives without a path to them
BY_THE_WAY = frozenset({"Sceptre", "Wand"})      # held beside another weapon although the skill does not use them
GRIPPED = frozenset({"Two Hand Axe", "Two Hand Mace", "Two Hand Sword"})
NEED_A_SOURCE = ("Cast on", "Elemental Invocation", "Spell Totem", "Ancestral Warrior Totem")     # gems that do something when another skill does something
SPENDS = {"Eviscerate": ("Frenzy", 3), "Wind Serpent's Fury": ("Frenzy", 1)}      # not without a charge, hits for each
NEED_CHARGES = ("Spell Totem", "Ancestral Warrior Totem")       # for these the other skill makes charges
BANNERS = ("War Banner", "Defiance Banner", "Dread Banner")     # only one can stand at a time
MAKE_CHARGES = ("Perfected Endurance", "Enduring Impact II", "Enduring Impact I")      # supports the other skill starts with
CAP = 75                                    # the normal maximum of a resistance
LISTINGS = 50                               # a unique that fewer people sell is out of reach
OFFERS = 10                                 # the same for one with exactly the wanted properties
# Levels of the areas whose quests give two passive points each, two in every act and for the end of the campaign.
QUESTS = (10, 12, 21, 28, 34, 44, 47, 51, 56, 59, 63, 65)


@dataclass(frozen=True)
class Skill:
    name: str
    tags: frozenset[str] = frozenset()
    weapons: frozenset[str] = frozenset()   # weapon classes it works with, empty = any
    spirit: float = 0.0
    buff: bool = False
    curse: bool = False
    needs: tuple[str, ...] = ()
    level_req: int = 0                      # from here on a character can have the gem, 0 = nobody knows
    granted_by: tuple[str, ...] = ()        # uniques or bases that grant it, () = ordinary gem
    granted_slot: str = ""                  # where such an item is worn
    granted_at: tuple[tuple[int, str], ...] = ()    # passives that grant it, with the option to choose there
    shown: bool = True                      # can be searched as main skill
    inside: str = ""                        # support that does it, on another gem
    parts: tuple[str, ...] = ("",)          # damage parts Path of Building tells apart
    text: str = ""
    usable: tuple[int, ...] = (1,)          # parts that really hit in normal use
    minion: bool = False                    # its damage is dealt by minions
    monsters: tuple[tuple[str, int], ...] = ()  # (monster, part of its damage) for spectres and companions
    blend: tuple[tuple[int, float], ...] = ()   # parts that hit the same enemy, and how often per use
    in_turn: bool = False                   # ... or how often in a row of uses, like every third strike
    triggers: tuple[str, ...] = ()          # gems like Cast on Critical that can use it, or totems
    charges: bool = False                   # good enough to fill such a gem with energy
    fuels: bool = False                     # makes charges, for totems that cost some
    beside: bool = False                    # a damage skill that also helps others when it is cast beside them
    helper: bool = False                    # a buff that somebody has to use, or that does more than its numbers say


@dataclass(frozen=True)
class Support:
    name: str
    family: str = ""                        # only one support of a family per skill
    lineage: bool = False                   # one of a kind, once per character
    needs: tuple[str, ...] = ()
    level_req: int = 0
    tier: int = 0
    conflicts: frozenset[str] = frozenset()  # supports that turn the skill into something this one refuses
    price: float | None = None              # in divine orbs, None = unknown. Only matters for lineage supports


@dataclass(frozen=True)
class Base:
    name: str
    slot: str                               # item type as in SLOTS, "Weapon", "Offhand", "Ring", "Jewel"
    weapon: str = ""                        # weapon class
    two_handed: bool = False
    level_req: int = 0
    sockets: int = 0
    tags: frozenset[str] = frozenset()
    kinship: str = ""                       # bases that differ only in strength share this
    implicit: str = ""
    craftable: bool = True                  # False: exists only as a unique
    called: str = ""                        # name in the game, if several bases share it
    type_id: str = ""                       # tells bases with the same name apart
    forged_from: str = ""                   # Runeforged and Runemastered: the base it was before. Only for Goal.exotic


@dataclass(frozen=True)
class Mod:
    id: str
    group: str
    prefix: bool
    level: int
    lines: tuple[str, ...] = ()
    brings: frozenset[str] = frozenset()    # an item with this affix has these tags too
    barred: frozenset[str] = frozenset()    # and with one of these it cannot get this affix

    def clashes(self, other: "Mod") -> bool:
        """Spell affixes of two elements never meet on one item, whichever comes first."""
        return not self.brings.isdisjoint(other.barred) and not other.brings.isdisjoint(self.barred)

    @property
    def family(self) -> tuple[str, str]:
        """Tiers of the same affix differ only in their numbers."""
        return self.group, re.sub(r"\(?\d[\d.]*(-\d[\d.]*)?\)?", "#", "|".join(self.lines))


@dataclass(frozen=True)
class Forged:
    """Another base that a unique can be given."""

    base: str
    number: int                             # of this base in the text of the unique
    price: float | None = None              # of the unique with this base


@dataclass(frozen=True)
class Unique:
    name: str
    base: str
    level_req: int = 0
    limit: int = 1
    choices: tuple[tuple[str, ...], ...] = ((),)   # possible variant sets
    price: float | None = None              # in divine orbs, None = unknown
    grants: str = ""
    text: str = ""
    raw: str = ""
    variants: tuple[str, ...] = ()
    slots: int = 0                          # freely chosen variants, 0 = one fixed choice
    pool: tuple[str, ...] = ()              # what can be chosen for each slot
    ignored: tuple[str, ...] = ()           # lines Path of Building does not count
    repeats: bool = False                   # the same variant twice counts twice
    groups: tuple[tuple[str, ...], ...] = ()    # from each of these lists only one
    listings: int | None = None             # how many are for sale
    forged: tuple[Forged, ...] = ()         # Runeforged and Runemastered bases, only for Goal.exotic

    def on(self, base: str) -> Forged | None:
        """The version on this base. None for the ordinary one, and if there is no such version."""
        return next((f for f in self.forged if f.base == base), None)

    @property
    def chosen(self) -> int:
        """How many of the free variants a build may pick. The last one of a random
        item stays unpicked, nobody finds one where everything fits."""
        return max(1, self.slots - 1) if self.slots else 0

    def offers(self, wanted: tuple[str, ...]) -> float:
        """How many of those for sale have these properties, if all are equally likely."""
        if self.listings is None:
            return 0.0
        if self.groups:
            share = math.prod(1 / len(g) for g in self.groups for w in wanted if w in g)
        else:
            others = len(self.pool) - len(wanted)
            share = math.comb(others, self.slots - len(wanted)) / math.comb(len(self.pool), self.slots)
        return self.listings * share

    def fits(self, have: tuple[str, ...], new: str) -> bool:
        """May ``new`` be picked beside what is picked already?"""
        if self.groups:
            return not any(new in g and h in g for g in self.groups for h in have)
        return self.repeats or new not in have


@dataclass(frozen=True)
class GearRules:
    """The same limits for every build, so nobody wins with better luck."""

    max_affixes: int = 5
    per_side: int = 3
    jewel_affixes: int = 3
    roll: float = 0.5
    item_level: int = 82
    skip_best_tier_from: int = 3            # no best tier if a mod has this many
    good_tiers: int = 3                     # so many of the best tiers are good ones, two if there are fewer than six
    must_have: tuple[tuple[str, str], ...] = (("Boots", "MovementVelocity"),)   # nobody plays without


@dataclass(frozen=True)
class Plan:
    """A starting idea whose parts may only pay off together."""

    name: str
    keystones: tuple[str, ...] = ()
    buffs: tuple[str, ...] = ()
    mods: tuple[str, ...] = ()              # mod groups every fitting item starts with
    weapons: frozenset[str] = frozenset()   # only for skills that work with one of these, empty = all
    trigger: str = ""                       # gem that uses the skill, see needs_source
    single: bool = False                    # with passives that only one ascendancy has

    @property
    def needs_source(self) -> bool:
        """The player has to use another skill all the time to make it work."""
        return self.trigger.startswith(NEED_A_SOURCE)


@dataclass
class GameData:
    tree: TreeGraph
    skills: dict[str, Skill]
    supports: dict[str, Support]
    fits: dict[str, tuple[str, ...]]        # skill -> supports that may be socketed
    bases: dict[str, Base]
    mods: dict[str, Mod]
    base_mods: dict[str, tuple[str, ...]]   # base -> mods that can roll on it
    uniques: dict[str, Unique]
    runes: dict[str, tuple[tuple[str, ...], ...]]   # base or item type -> kinds of runes, strongest first
    classes: dict[str, str]                 # ascendancy -> class
    starts: dict[str, int]                  # class or ascendancy -> start node
    plans: tuple[Plan, ...] = (Plan("free"),)
    rewards: dict[int, dict[str, str]] = field(default_factory=dict)   # campaign reward -> choice -> what it says
    answers: dict[str, str] = field(default_factory=dict)  # choice on a passive of an ascendancy -> its name
    monsters: dict[str, str] = field(default_factory=dict)  # id -> name in the game
    # base -> mods that it only gets on the Genesis tree -> the branch they come from. Only for Goal.exotic
    born: dict[str, dict[str, str]] = field(default_factory=dict)
    grip: frozenset[int] = frozenset()      # passives that let one hand hold a two-handed weapon
    pairs: tuple[tuple[frozenset[int], str, str], ...] = ()     # passives, weapon and what they allow beside it
    near: dict[str, frozenset[int]] = field(default_factory=dict)      # keystone -> passives around it
    rings: dict[tuple[int, str], frozenset[int]] = field(default_factory=dict)     # socket, size -> passives in that ring
    rules: GearRules = field(default_factory=GearRules)
    anoints: tuple[str, ...] = ()
    recipes: dict[str, tuple[str, ...]] = field(default_factory=dict)      # anoint -> what it takes
    anoint_prices: dict[str, float] = field(default_factory=dict)
    # Runes a character may carry only so often: name -> (what counts together, how many)
    rune_limits: dict[str, tuple[str, int]] = field(default_factory=dict)
    rune_prices: dict[str, float] = field(default_factory=dict)
    rune_levels: dict[str, int] = field(default_factory=dict)      # an item with this rune needs that level
    capping: dict[str, int] = field(default_factory=dict)          # rune -> what it takes from the maximum of a resistance
    body_runes: dict[str, tuple[tuple[str, ...], ...]] = field(default_factory=dict)   # slot in the body -> kinds of runes
    openers: dict[str, int] = field(default_factory=dict)          # slot that not everybody has -> passive that opens it
    wide: dict[int, frozenset[int]] = field(default_factory=dict)  # keystone -> passives in a very large radius
    leaping: frozenset[int] = frozenset()                          # passives that let those be taken without a path
    attribute_openers: dict[str, int] = field(default_factory=dict)        # more choices for attribute passives -> what allows them
    more_points: dict[int, int] = field(default_factory=dict)      # passives of an ascendancy that bring points for the tree
    more_starts: dict[int, int] = field(default_factory=dict)      # and those that let it begin at another class, too
    plain_only: frozenset[int] = frozenset()                       # passives that allow only a normal body armour
    gem_levels: tuple[int, ...] = ()        # character level that a gem of level 1, 2, 3 ... needs, () = none
    prices_from: str = ""                   # league and day, empty = no prices
    worlds: dict[str, str] = field(default_factory=dict)   # ascendancy -> name its passives carry
    _opens: dict | None = field(default=None, repr=False)
    _locked: dict = field(default_factory=dict, repr=False)
    texts: dict = field(default_factory=dict, repr=False)      # items the engine has written out
    _rollable: dict = field(default_factory=dict, repr=False)
    _good: dict = field(default_factory=dict, repr=False)
    _ordinary: dict = field(default_factory=dict, repr=False)

    def plans_for(self, skill: str, level: int = 100) -> list[Plan]:
        info = self.skills.get(skill) or Skill(skill)
        return [p for p in self.plans if (not p.weapons or p.weapons & info.weapons)
                and not (info.minion and p.buffs)
                and (not p.trigger or p.trigger in info.triggers)
                and all(self.usable_from(gem) <= level for gem in (p.trigger, *p.buffs) if gem)]

    def usable_from(self, skill: str) -> int:
        """The level from which a character can have this gem."""
        return self.skills[skill].level_req if skill in self.skills else 0

    def gem_level(self, level: int) -> int:
        """The best gem that a character of this level can use, without corruption."""
        return max(1, sum(need <= level for need in self.gem_levels)) if self.gem_levels else 20

    def gem_quality(self, level: int) -> int:
        """The quality somebody has by then. No rule of the game: Gemcutter's Prisms are rare during the campaign. Estimated."""
        return min(20, max(0, level - 65)) if self.gem_levels else 20

    def grown(self, group: Group, level: int) -> Group:
        """The gem as it is at this level. A player's own stays what it is."""
        if group.exact or group.raw:
            return group
        most, quality = self.gem_level(level), self.gem_quality(level)
        return group if group.level <= most and group.quality <= quality else \
            replace(group, level=min(group.level, most), quality=min(group.quality, quality))

    def weapons_for(self, build: Build) -> frozenset[str]:
        """Weapons that all used skills work with, empty = any or none."""
        kinds = [self.skills[g.skill].weapons for g in (build.main, build.source) if g and g.skill in self.skills]
        kinds = [k for k in kinds if k]
        return frozenset.intersection(*kinds) if kinds else frozenset()

    def world(self, ascendancy: str) -> str:
        return self.worlds.get(ascendancy, ascendancy)

    def rune_free(self, rune: str, build: Build) -> bool:
        if rune not in self.rune_limits:
            return True
        together, limit = self.rune_limits[rune]
        used = [r for r in build.runes() if r in self.rune_limits]
        return sum(self.rune_limits[r][0] == together for r in used) < limit

    def rune_kinds(self, base: str) -> tuple[tuple[str, ...], ...]:
        """Runes with an effect on this base, listed per base or per item type. Also for a slot in the body."""
        return self.body_runes.get(base) or self.runes.get(base) or self.runes.get(self.bases[base].slot, ())

    def runes_for(self, base: str, goal, level: int = 100) -> list[str]:
        """The strongest rune of every kind that the budget and the level allow. If the whole build may
        only cost so much, weaker ones too as long as they are cheaper."""
        # A rune that lowers the maximum looks good as long as resistances are low, and later nothing reaches the
        # wanted value any more. From level 90 on a search has enough of them to see that by itself.
        most = CAP - goal.min_resist if level < 90 else CAP
        found = set()
        for kind in self.rune_kinds(base):
            there = [r for r in kind if self.affordable(self.rune_prices.get(r), goal) and self.rune_levels.get(r, 0) <= level
                     and self.capping.get(r, 0) <= most]
            found.update(there[:1])
            if goal.total is not None:
                found.update(r for i, r in enumerate(there) if all(self.rune_prices[r] < self.rune_prices[o] for o in there[:i]))
        return sorted(found)

    @staticmethod
    def affordable(price: float | None, goal) -> bool:
        """With a budget only what has a known price, nobody can plan with the rest."""
        budget = limits(goal)
        return budget is None or (price is not None and price <= budget.price)

    # -- points ---------------------------------------------------------------
    @staticmethod
    def points(level: int) -> tuple[int, int]:
        """Passive points (levels plus up to 24 from the campaign) and ascendancy points."""
        ascendancy = 2 * sum(level >= at for at in (22, 38, 60, 75))
        return level - 1 + 2 * sum(level >= at for at in QUESTS), ascendancy

    def points_of(self, build: Build) -> tuple[int, int]:
        """What this character has to spend."""
        passive, ascendancy = self.points(build.level)
        return passive + sum(self.more_points[n] for n in build.nodes & self.more_points.keys()), ascendancy

    def start_of(self, build: Build, ascendancy: bool = False) -> int | frozenset[int]:
        """Where the tree begins, for a few characters in two places."""
        start = self.starts[build.ascendancy if ascendancy else build.character]
        more = build.nodes & self.more_starts.keys() if not ascendancy else ()
        return frozenset((start, *(self.more_starts[n] for n in more))) if more else start

    def split(self, build: Build) -> tuple[frozenset[int], frozenset[int]]:
        asc = frozenset(n for n in build.nodes if self.tree.nodes[n].ascendancy)
        return build.nodes - asc, asc

    def freed(self, build: Build) -> frozenset[int]:
        """Passives that need no path, because of a jewel or of a passive that allows it."""
        found = frozenset()
        if not self.leaping.isdisjoint(build.nodes):
            found = found.union(*(self.wide[n] for n in build.nodes if n in self.wide))
        for node, item in build.jewels:
            for choice in item.choices if item.unique in FREEING else ():
                found |= self.near.get(choice, frozenset()) if item.unique == FREEING[0] else self.rings.get((node, choice), frozenset())
        return found

    def locked(self, nodes: frozenset[int]) -> frozenset[int]:
        """Passives that nobody with these can take, because another one has to open them."""
        if self._opens is None:
            opens: dict[int, set[int]] = {}
            for node in self.tree.nodes.values():
                for other in node.needs:
                    opens.setdefault(other, set()).add(node.id)
            self._opens = {n: frozenset(found) for n, found in opens.items()}
        key = frozenset(nodes & self._opens.keys())
        if key not in self._locked:
            self._locked[key] = frozenset().union(*(found for n, found in self._opens.items() if n not in key))
        return self._locked[key]

    def slots(self, build: Build) -> tuple[str, ...]:
        """The places for items and runes that this character has."""
        more = tuple(s for s in MORE_SLOTS if self.openers.get(s) in build.nodes)
        return SLOTS + more if more else SLOTS

    def fitting(self, build: Build) -> Build:
        """The build with only what its passives allow: no others that stay closed, no choice that is not there,
        nothing in a slot that is not there, and a normal body armour if it has to be one."""
        while lost := build.nodes & self.locked(build.nodes):
            build = self.settled(build.with_nodes(build.nodes - lost))
            asc = self.split(build)[1]
            build = build.with_nodes(build.nodes - asc | self.tree.connected(asc, self.start_of(build, True)))
        if self.attribute_openers:
            for node, choice in build.attributes:
                if self.attribute_openers.get(choice, node) not in build.nodes:
                    build = build.with_choice("attributes", node, "Strength")
        for slot, _ in build.items:
            if slot in MORE_SLOTS and self.openers.get(slot) not in build.nodes:
                build = build.with_item(slot, None)
        groups = tuple(self.grown(g, build.level) for g in build.groups)
        if groups != build.groups:
            build = replace(build, groups=groups)
        body = build.item("Body Armour")
        if body is None:
            return build
        plain = not self.plain_only.isdisjoint(build.nodes)
        if plain and (body.rarity != "NORMAL" or body.affixes):         # an affix put on it would make it another item
            base = self.bases[body.base]
            if not base.craftable:
                base = max(self.bases_for("Body Armour", build), key=lambda b: (b.level_req, b.name), default=None)
            return build.with_item("Body Armour", base and Item(base.name, "NORMAL", runes=body.runes[:base.sockets]))
        if not plain and body.rarity == "NORMAL" and not body.own:
            return build.with_item("Body Armour", replace(body, rarity="RARE"))
        return build

    def settled(self, build: Build) -> Build:
        """The build without passives that hang on nothing, after a jewel that allowed them is gone."""
        ordinary = self.split(build)[0]
        loose = ordinary - self.tree.connected(ordinary, self.start_of(build))
        lost = loose - self.freed(build) if loose else loose
        return build.with_nodes(build.nodes - lost) if lost else build

    # -- gems -------------------------------------------------------------------
    def supports_for(self, skill: str, level: int, goal, trigger: str = "") -> list[str]:
        """``trigger`` is the gem that uses the skill, supports for it work in there too."""
        names = dict.fromkeys((*self.fits.get(skill, ()), *(self.fits.get(trigger, ()) if trigger else ())))
        found = [self.supports[s] for s in names]
        return [s.name for s in found if s.level_req <= level
                and (not s.lineage or self.affordable(s.price, goal))]

    def buffs(self, level: int, taken=(), weapon: str = "") -> list[str]:
        """What can be used beside the main skill, with this kind of weapon if one is given."""
        banner = any(n in BANNERS for n in taken)
        return sorted(n for n, s in self.skills.items()
                      if (s.buff or s.beside) and s.level_req <= level and n not in taken and not (s.granted_by or s.granted_at)
                      and not (banner and n in BANNERS)
                      and (not weapon or not s.weapons or weapon in s.weapons))

    def sources(self, build: Build) -> list[str]:
        """Skills a player can use to trigger the main skill of the build, or to pay for its totems."""
        main, totem = self.skills[build.main.skill].weapons, build.main.trigger in NEED_CHARGES
        return sorted(n for n, s in self.skills.items() if (s.charges or totem and s.fuels) and not (s.granted_by or s.granted_at) and n != build.main.skill
                      and s.level_req <= build.level and (not main or not s.weapons or main & s.weapons))

    # -- items ----------------------------------------------------------------
    @staticmethod
    def slot_type(slot: str) -> str:
        if slot.startswith("Ring"):
            return "Ring"
        if slot.startswith("Jewel"):
            return "Jewel"
        return {"Weapon 1": "Weapon", "Weapon 2": "Offhand"}.get(slot, slot)

    def bases_for(self, slot: str, build: Build, goal=None, *, every: bool = False) -> list[Base]:
        """Without a goal nothing that is hard to get."""
        exotic = goal is not None and goal.exotic
        kind = self.slot_type(slot)
        wanted, givers = self.weapons_for(build), self.givers(slot, build)
        main_hand = build.item("Weapon 1")
        result = []
        for base in self.bases.values():
            # the other hand also takes a second weapon that works with the skill, or a sceptre
            second = kind == "Offhand" and base.slot == "Weapon" and (base.weapon in wanted or base.weapon in BY_THE_WAY)
            if (base.slot != kind and not second) or base.level_req > build.level or base.forged_from and not exotic:
                continue
            if kind == "Weapon" and wanted and base.weapon not in wanted:
                continue
            if givers and not every and base.name not in givers:
                continue
            if kind == "Offhand" and not self._offhand_ok(main_hand, base, build.nodes):
                continue
            result.append(base)
        return result if every else self._strongest([b for b in result if b.craftable])

    def granted(self, build: Build) -> bool:
        """Is the main skill there? Items and passives can grant it."""
        skill, options = self.skills.get(build.main.skill), dict(build.options)
        if not skill or not (skill.granted_by or skill.granted_at):
            return True
        return any((i.unique or i.base) in skill.granted_by or i.own and skill.name in i.raw for _, i in build.items) \
            or any(node in build.nodes and options.get(node, "") == option for node, option in skill.granted_at)

    def givers(self, slot: str, build: Build) -> tuple[str, ...]:
        """The items of which one has to be worn there, or the main skill is gone."""
        skill = self.skills.get(build.main.skill)
        return skill.granted_by if skill and slot == skill.granted_slot else ()

    @staticmethod
    def _strongest(bases: list[Base], keep: int = 2) -> list[Base]:
        """Of bases that differ only in strength the last ones a level allows."""
        kin: dict[str, list[Base]] = {}
        for base in bases:
            kin.setdefault(base.kinship or base.name, []).append(base)
        chosen = {b.name for group in kin.values()
                  for b in sorted(group, key=lambda b: (-b.level_req, b.name))[:keep]}
        return [b for b in bases if b.name in chosen]

    def hands_fit(self, main: Item | None, other: Item | None, nodes=frozenset()) -> bool:
        """Can both be held at once? ``nodes`` are the passives, some of them allow more."""
        return other is None or self._offhand_ok(main, self.bases[other.base], nodes)

    def _offhand_ok(self, main_hand: Item | None, base: Base, nodes) -> bool:
        weapon, grip = self.bases.get(main_hand.base) if main_hand else None, not self.grip.isdisjoint(nodes)
        if weapon is None:
            return base.slot == "Offhand" and base.weapon != "Quiver"
        if any(pair == [weapon.weapon, base.weapon] and not allowed.isdisjoint(nodes) for allowed, *pair in self.pairs):
            return True
        if weapon.weapon == "Bow":
            return base.weapon == "Quiver"
        if weapon.two_handed and not (grip and weapon.weapon in GRIPPED):
            return False
        if base.slot == "Offhand":
            return base.weapon != "Quiver"
        if base.weapon == "Sceptre":
            return weapon.weapon != "Sceptre"
        # Two weapons are of the same kind. Nobody has two sceptres, wands or spears or a mixed pair,
        # see docs/PROBLEMS.md. Path of Building allows some of that.
        if weapon.weapon in ("Wand", "Spear") or weapon.weapon[-5:] != base.weapon[-5:]:
            return False
        return not base.two_handed or (grip and base.weapon in GRIPPED)

    def rollable(self, base: str, level: int, goal=None) -> dict[str, Mod]:
        """The strongest allowed tier of every affix on a base. Without a goal nothing that is hard to get."""
        born = self.born.get(base, {}) if goal is not None and goal.exotic else {}
        key = (base, level, bool(born))
        if key not in self._rollable:
            tiers: dict[tuple, list[Mod]] = {}
            for mod_id in (*self.base_mods.get(base, ()), *born):
                tiers.setdefault((mod_id in born, *self.mods[mod_id].family), []).append(self.mods[mod_id])
            best = {}
            for family in tiers.values():
                family.sort(key=lambda m: (-m.level, m.id))
                if len(family) >= self.rules.skip_best_tier_from:
                    family = family[1:]
                for mod in family:
                    if mod.level <= self.rules.item_level and self.needs_level(mod) <= level:
                        best[mod.id] = mod
                        break
            self._rollable[key] = best
        return self._rollable[key]

    def tiers(self, base: str, mod: Mod) -> list[Mod]:
        """All tiers of an affix on a base, best first."""
        born = self.born.get(base, {})
        there = born if mod.id in born else self.base_mods.get(base, ())
        return sorted((self.mods[i] for i in there if self.mods[i].family == mod.family),
                      key=lambda m: (-m.level, m.id))

    def is_good(self, base: str, mod: Mod) -> bool:
        """One of the tiers that make an item expensive."""
        key = (base, mod.id)
        if key not in self._good:
            tiers = self.tiers(base, mod)
            few = 2 if len(tiers) >= 3 else len(tiers) - 1
            self._good[key] = mod in tiers[:self.rules.good_tiers if len(tiers) >= 6 else few]
        return self._good[key]

    def ordinary(self, base: str, mod: Mod, level: int) -> Mod:
        """The strongest version of an affix that is not a good one."""
        key = (base, mod.id, level)
        if key not in self._ordinary:
            self._ordinary[key] = next((
                m for m in self.tiers(base, mod) if not self.is_good(base, m) and m.level <= mod.level
                and m.level <= self.rules.item_level and self.needs_level(m) <= level), mod)
        return self._ordinary[key]

    def good_left(self, item: Item, goal) -> bool:
        """May the item get one more affix of a good tier?"""
        budget = limits(goal)
        return budget is None or sum(self.is_good(item.base, self.mods[a.mod]) for a in item.affixes) < budget.good

    @staticmethod
    def needs_level(mod: Mod) -> int:
        return int(mod.level * 0.8)

    def affix_room(self, base: str) -> tuple[int, int]:
        """(affixes in total, affixes per side)"""
        if self.bases[base].slot == "Jewel":
            return self.rules.jewel_affixes, 2
        return self.rules.max_affixes, self.rules.per_side

    def item_allowed(self, item: Item, goal=None) -> bool:
        """Affix rules, used while building. Without a goal nothing that is hard to get."""
        exotic = goal is not None and goal.exotic
        if item.rarity == "UNIQUE":
            unique = self.uniques.get(item.unique)
            return unique is not None and (unique.base == item.base or exotic and unique.on(item.base) is not None)
        if self.bases[item.base].forged_from and not exotic:
            return False
        mods, born = [self.mods.get(a.mod) for a in item.affixes], self.born.get(item.base, {}) if exotic else {}
        if any(m is None or m.id not in self.base_mods.get(item.base, ()) and m.id not in born for m in mods):
            return False
        if len({born[m.id] for m in mods if m.id in born}) > 1:     # nobody knows whether both branches go together
            return False
        total, side = self.affix_room(item.base)
        prefixes = sum(m.prefix for m in mods)
        return (len({m.group for m in mods}) == len(mods) and len(mods) <= total
                and prefixes <= side and len(mods) - prefixes <= side
                and not any(m.clashes(other) for i, m in enumerate(mods) for other in mods[:i]))

    def uniques_for(self, slot: str, build: Build, goal) -> list[Item]:
        """Uniques that may be worn there, once per fixed variant."""
        return [Item(base, "UNIQUE", u.name, choices=choice)
                for u, base in self._wearable(slot, build, goal) for choice in u.choices]

    def free_uniques_for(self, slot: str, build: Build, goal) -> list[Item]:
        """Uniques whose properties still have to be picked."""
        return [Item(base, "UNIQUE", u.name) for u, base in self._wearable(slot, build, goal) if u.slots]

    def price_of(self, item: Item) -> float | None:
        """Of a unique, on the base that it has."""
        unique = self.uniques[item.unique]
        other = unique.on(item.base)
        return other.price if other else unique.price

    def _wearable(self, slot: str, build: Build, goal) -> list[tuple[Unique, str]]:
        """Uniques and the base they have."""
        bases, givers = {b.name for b in self.bases_for(slot, build, goal, every=True)}, self.givers(slot, build)
        worn: dict[str, int] = {}
        for where, item in build.all_items():
            if item.unique and where != slot:
                worn[item.unique] = worn.get(item.unique, 0) + 1
        if goal.budget == "none" or not goal.uniques:
            return []
        result = []
        for unique in self.uniques.values():
            if unique.level_req > build.level or givers and unique.name not in givers:
                continue
            if unique.name in goal.banned or worn.get(unique.name, 0) >= unique.limit:
                continue
            if for_sale(goal) and (unique.listings or 0) < LISTINGS:
                continue
            # A player can have the unique forged, so only the ordinary one has to be easy to buy.
            result += [(unique, base) for base, price in ((unique.base, unique.price), *((f.base, f.price) for f in unique.forged))
                       if base in bases and self.affordable(price, goal)]
        return result

    def plain(self, base: str, level: int = 100) -> Item:
        """An item before the search picks its affixes, with those nobody goes without."""
        wanted = [group for slot, group in self.rules.must_have if slot == self.bases[base].slot]
        mods = [m for m in self.rollable(base, level).values() if m.group in wanted]
        return Item(base, affixes=tuple(self.affix(m) for m in mods[:1]))

    def affix(self, mod: Mod) -> Affix:
        return Affix(mod.id, self.rules.roll)


__all__ = ["GameData", "GearRules", "Plan", "Skill", "Support", "Base", "Mod", "Unique", "SLOTS"]
