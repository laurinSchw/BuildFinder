"""The player's build that a search starts from, and what follows from having one.

The search was made for builds it puts together itself. A player's build brings
things it may not touch, things nobody else is offered but the player already
has, and a reason not to change what is good enough: every change is work.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import asdict, is_dataclass, replace

from ..gamedata import GameData
from ..model import ALL_SLOTS, Build, Goal, Item
from ..realism import Verdict, defence_factor, defence_value
from .core import Locks

WORTH = 0.01            # a change has to bring at least this much more score
REFUND = 0.1            # one passive given back counts as this part of a change
PLACES = 9              # for skill gems
MENDING = 1e-6          # a build that breaks a rule is weaker than any that does not
WIELD = re.compile(r"\bwield|\bin one hand\b", re.I)
LOOSE = re.compile(r"without being connected", re.I)
GRANTS = re.compile(r"grants skill:(.*)", re.I)


def corrupted(item: Item) -> bool:
    """Keeps its sockets and its anoint. Its runes can still be replaced."""
    return bool(re.search(r"^(Twice )?Corrupted\s*$", item.raw, re.M))


def mirrored(item: Item) -> bool:
    """Nothing about a copy can be changed."""
    return bool(re.search(r"^Mirrored\s*$", item.raw, re.M))


def same_item(one: Item | None, other: Item | None) -> bool:
    """The same item, maybe with other runes or another anoint."""
    if one is None or other is None:
        return one is other
    return (one.raw, one.base, one.rarity, one.unique, one.affixes, one.choices) \
        == (other.raw, other.base, other.rarity, other.unique, other.affixes, other.choices)


def _same(one, other) -> bool:
    """The same measurement in every number, whatever the order it was added up in."""
    if is_dataclass(one):
        one, other = asdict(one), asdict(other)
    if isinstance(one, dict):
        return one.keys() == other.keys() and all(_same(v, other[k]) for k, v in one.items())
    if isinstance(one, (list, tuple)):
        return len(one) == len(other) and all(map(_same, one, other))
    if isinstance(one, float) or isinstance(other, float):
        return one == other or math.isclose(one, other, rel_tol=1e-9, abs_tol=1e-9)
    return one == other


def loose(build: Build) -> list:
    """The buffs a search may exchange. Everything else the player has stays."""
    return [g for g in build.buffs if g.role == "buff" and not g.raw]


def gems(build: Build) -> int:
    """Skill gems in use, without what items and passives bring."""
    return sum(not g.granted for g in build.groups)


def minions(build: Build) -> dict[tuple, int]:
    """Which minions are in which group. Two gems can call the same ones: (skill, monster, first
    or second of them) -> number of the group."""
    found, seen = {}, Counter()
    for i, group in enumerate(build.groups):
        if group.role in ("main", "minion"):
            kind = group.skill, group.monster
            found[(*kind, seen[kind])] = i
            seen[kind] += 1
    return found


class Home:
    def __init__(self, data: GameData, goal: Goal, build: Build):
        self.data, self.goal, self.build = data, goal, build
        self.mending = False                    # True: the build breaks a rule, show the way out
        self.orders: dict = {}                  # see changes.py, only to save time
        self.items = dict(build.items)
        self.jewels = dict(build.jewels)
        self.choices = dict((*build.attributes, *build.options))
        self.buffs = {g.skill: g for g in loose(build)}
        self.places = max(PLACES, gems(build))
        self.minions = {kind: build.groups[i] for kind, i in minions(build).items()}
        # A new gem is no better than those the player has levelled.
        self.gem_level = min(20, max((g.level for g in build.groups if g.exact), default=20))
        self.points = tuple(data.tree.cost(part) for part in data.split(build))
        self.locks = self._locks()
        self.rules = self.broken(build)

    # -- what a change costs ------------------------------------------------------
    def changes(self, build: Build) -> float:
        """How much a player has to do to get from the own build to this one."""
        items = dict(build.items)
        count = 0.0
        for slot in ALL_SLOTS:
            old, new = self.items.get(slot), items.get(slot)
            if old is new or old == new:
                continue
            count += (old.runes != new.runes) + (old.anoint != new.anoint) if same_item(old, new) else 1
        yours = [i.raw or i for i in self.jewels.values()]
        count += sum((i.raw or i) not in yours for _, i in build.jewels)
        count += len(set(build.main.supports) ^ set(self.build.main.supports)) / 4
        count += len({g.skill for g in loose(build)} ^ set(self.buffs)) / 2
        out = minions(build)
        for kind, i in out.items():
            old, group = self.minions.get(kind), build.groups[i]
            if i:
                count += len(set(group.supports) ^ set(old.supports)) / 4 if old else 0.5
        count += any(build.groups[i].count != self.minions[kind].count for kind, i in out.items() if kind in self.minions) / 2
        refunds = len(self.build.nodes - build.nodes)
        refunds += sum(self.choices.get(n, c) != c for n, c in (*build.attributes, *build.options))
        return count + REFUND * refunds

    def worth(self, build: Build, verdict: Verdict) -> float:
        """The score, less what the changes have to bring to be worth it."""
        if verdict.score <= 0 and not self.mending or gems(build) > self.places:
            return 0.0
        return self.hope(verdict) * (1 - WORTH) ** self.changes(build)

    def hope(self, verdict: Verdict) -> float:
        """The score, and one for a build that breaks a rule too, higher the less it does.
        Without that every way out that takes two steps looks like none."""
        if verdict.score > 0:
            return verdict.score
        facts = verdict.facts
        broken = (max(0.0, facts.spirit_used - facts.spirit - self.goal.spirit_debt) / 3
                  + 10 * max(0, facts.curses - facts.curse_limit - self.goal.curse_debt) + 20 * len(facts.problems))
        return (MENDING * max(verdict.dps, 1e-3) * max(1.0, defence_value(verdict.ehp, self.goal.weight))
                * defence_factor(facts, self.goal, verdict.ehp) * 0.8 ** broken)

    # -- what the player has --------------------------------------------------------
    def spare(self, build: Build, where) -> list[Item]:
        """Own things for this place that the build does not use at the moment."""
        if isinstance(where, int):
            used = [i.raw or i for _, i in build.jewels]
            return [i for i in self.jewels.values() if (i.raw or i) not in used]
        item = self.items.get(where)
        return [item] if item and item != build.item(where) else []

    def broken(self, build: Build) -> frozenset:
        """Rules of the game that no calculation notices when parts of two builds are mixed."""
        data, found = self.data, set()
        if not data.hands_fit(build.item("Weapon 1"), build.item("Weapon 2")):
            found.add("hands")
        items = [i for _, i in build.all_items()]
        limited = [data.rune_limits[r] for r in build.runes() if r in data.rune_limits]
        limits = {
            "unique": ((i.unique, data.uniques[i.unique].limit) for i in items if i.unique in data.uniques),
            "runes": limited,
            "support": ((s, 1) for s in build.supports() if s in data.supports and data.supports[s].lineage),
        }
        for kind, used in limits.items():
            found |= {(kind, name, count) for (name, limit), count in Counter(used).items() if count > limit}
        yours = Counter(i.raw for _, i in self.build.all_items())
        worn = Counter(i.raw for i in items if i.raw)
        found |= {("own", raw, count) for raw, count in worn.items() if count > yours[raw]}
        return frozenset(found)

    def allows(self, build: Build) -> bool:
        """Something of the player's that comes back must not clash with what took its place."""
        return self.broken(build) <= self.rules

    def _locks(self) -> Locks:
        """What has to stay because something else in the build hangs on it."""
        build, tree = self.build, self.data.tree
        skills = {g.skill for g in build.groups} - {""}
        givers = {name for s in skills if s in self.data.skills for name in self.data.skills[s].granted_by}

        def grants(text: str) -> bool:
            return any(s in line for line in GRANTS.findall(text) for s in skills)

        slots = {where for where, item in (*build.items, *build.jewels)
                 if (item.unique or item.base) in givers or grants(item.raw)}
        nodes = {n for n in build.nodes if grants("\n".join(tree.nodes[n].stats))}
        if not self.data.hands_fit(build.item("Weapon 1"), build.item("Weapon 2")):
            # a passive allows it, like a two-handed mace in one hand
            slots |= {"Weapon 1", "Weapon 2"}
            nodes |= {n for n in build.nodes if tree.nodes[n].kind == "keystone"
                      or WIELD.search("\n".join(tree.nodes[n].stats))}
        # a jewel allows passives without a connection, and we do not know which one
        slots |= {n for n, i in build.jewels if self.stray(build) or LOOSE.search(i.raw)}
        return Locks(nodes=frozenset(nodes | {s for s in slots if isinstance(s, int)}), slots=frozenset(slots))

    def lock_unseen(self, evaluate) -> list[str]:
        """Locks what the calculator does not count, and names it. An ascendancy notable, a
        keystone or an own unique that changes nothing at all when it is taken out does
        something in the game that we do not see, so giving it up only looks free."""
        build, tree, without = self.build, self.data.tree, {}
        for node in sorted(build.nodes - self.locks.nodes):
            info = tree.nodes[node]
            if info.kind == "keystone" or (info.ascendancy and info.kind == "notable"):
                without[node, info.name] = build.with_nodes(build.nodes - {node})
        for where, item in (*build.items, *build.jewels):
            jewel = where in self.jewels
            if item.own and item.unique and where not in self.locks.slots and (jewel or where in ALL_SLOTS):
                take_off = build.with_jewel if jewel else build.with_item
                without[where, item.unique] = take_off(where, None)
        now, *others = evaluate.many([build, *without.values()])
        unseen = [what for what, verdict in zip(without, others) if _same(now.facts, verdict.facts)]
        places = {where for where, _ in unseen}
        self.locks = replace(self.locks, nodes=self.locks.nodes | {p for p in places if isinstance(p, int)},
                             slots=self.locks.slots | {p for p in places if p in ALL_SLOTS or p in self.jewels})
        return [name for _, name in unseen]

    def stray(self, build: Build) -> frozenset[int]:
        """Passives that do not hang on the start."""
        tree = self.data.tree
        return frozenset().union(*(
            part - tree.connected(part, self.data.start_of(build, ascendancy))
            for ascendancy, part in enumerate(self.data.split(build))))
