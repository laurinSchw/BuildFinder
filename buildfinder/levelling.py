"""The way from level 1 to the finished build.

A search ends with one build at one level. Somebody who starts there has to know what to play until then, and from
when on the real skill is the better choice. So the finished build is made again at a few lower levels, each time with
what a character has by then:

- passives of the finished tree, in the order that helps most, every stage with all of the one before
- the main skill as soon as it is there and better, until then a bridge: another skill for the same weapon
- plain gear with a few ordinary affixes, to see what is worth looking for

Everything is measured like in the search, against an ordinary boss. Nothing here is rolled back or kept in the
finished build, which stays as it is.
"""
from __future__ import annotations

import math
import random
import re
from dataclasses import dataclass, field, replace

from .check import check
from .evaluator import Evaluator
from .gamedata import GameData, Mod
from .model import Build, Goal, Group, Item
from .search import supports
from .search.core import BATCH, Search, State, better, gain

# Each of them comes right after something new: skills of the next tiers, supports, points of the ascendancy.
LEVELS = (2, 14, 24, 34, 46, 60, 76)
NEAR = 3                # a stage so close to the one where the skill changes says nothing new
AGAIN = 8               # levels until the main skill gets another try after it was too weak
ENOUGH = 0.9            # so close to the bridge the main skill is good enough, it is what the player came for
BIG = ("notable", "keystone", "socket")
NOT_EARLY = ("corpse", "glory", "combo", "kill")        # skills that need this are no fun without the right gear
FAVOURITES = 2          # bridge skills that get supports of their own before one is chosen, beside the last one
REMEMBERED = 6          # bridge skills that are looked at again at the next stage, beside new ones
LOYAL = 1.25            # so much better another bridge skill has to be, every change is work
FRONT = 8               # supports that are measured again after each choice
HURTS = -0.02           # a passive that costs more than this waits, like Chaos Inoculation without energy shield
# Estimated: what somebody has who does not trade. Level -> sockets for supports, affixes on a rare item.
SOCKETS = ((1, 2), (25, 3), (55, 4), (90, 5))
AFFIXES = ((1, 0), (10, 2), (30, 3), (65, 4))
ARMOUR = re.compile(r"(str|dex|int)\w*_armour$")
NEEDED = re.compile(r"Strength|Dexterity|Intelligence|Attributes")      # worth nothing until they are missing


@dataclass(frozen=True)
class Step:
    """A path in the tree, bought at once."""

    target: int
    nodes: tuple[int, ...]
    points: int


@dataclass(frozen=True)
class Wish:
    """An affix to look for, and where."""

    line: str
    slots: tuple[str, ...]


@dataclass(frozen=True)
class Stage:
    level: int
    build: Build
    dps: float
    ehp: float
    steps: tuple[Step, ...] = ()        # since the stage before, in this order
    ascended: tuple[Step, ...] = ()
    wishes: tuple[Wish, ...] = ()       # best first
    free: int = 0                       # points that have no use yet
    waiting: tuple[int, ...] = ()       # big passives in reach that would hurt now
    missing: float = 0.0                # attributes
    instead: tuple[str, float, float] | None = None     # the other skill at this level, its damage and effective HP
    early: Build | None = None          # the same stage with the main skill, if that is still the weaker one


@dataclass(frozen=True)
class Way:
    stages: tuple[Stage, ...]
    usable: int                         # first level at which the main skill can be used
    switch: int                         # first level at which it is the better choice, 0 = at none of the stages
    measured: int = 0


@dataclass
class _Draft:
    """A stage in the making."""

    state: State
    steps: list[Step] = field(default_factory=list)
    ascended: list[Step] = field(default_factory=list)
    wishes: list[tuple[str, Mod]] = field(default_factory=list)
    waiting: tuple[int, ...] = ()


def at(table, level: int) -> int:
    return [value for start, value in table if start <= level][-1]


def aim(goal: Goal, level: int) -> Goal:
    """What a character of this level needs. Resistances grow towards the end of the campaign. Estimated."""
    grown = min(1.0, max(0.0, (level - 15) / 50))
    return replace(goal, enemy="Boss", purpose="boss", min_resist=round(goal.min_resist * grown), must_resist=-200, min_chaos_resist=-60,
                   min_ehp=round(10_000 * min(1.0, level / 90) ** 3), min_life=0,
                   total=None)          # the plain gear on the way costs next to nothing


class Planner:
    def __init__(self, data: GameData, evaluate: Evaluator, final: Build, stopped=None):
        self.data, self.engines, self.final, self.stopped = data, evaluate.engines, final, stopped
        self.goal, self.measured = evaluate.goal, 0
        self.choices = {"options": dict(final.options), "attributes": dict(final.attributes)}
        self.foreign = frozenset(data.tree.nodes) - final.nodes
        self.worth: dict[int, float] = {}           # passive -> gain per point when it was last measured
        self.ranking: dict[str, list[str]] = {}     # skill -> its supports, best first
        self.kin: dict[str, str] = {}               # slot -> the kind of ring and amulet that did best
        self.dull: dict[str, set] = {}              # skill -> affixes that did nothing for it
        self.found: dict[tuple, dict] = {}          # see drops
        self.hopeful: list[tuple[str, int]] = []    # bridge skills that did well at the last stage
        self.looked = 0                             # up to this level every bridge skill had its chance
        self.playing: Group | None = None           # the last bridge skill
        self.matters = self._matters(evaluate)
        self.search = self._search(final.level)

    def _search(self, level: int) -> Search:
        return Search(self.data, Evaluator(self.engines, aim(self.goal, level)), random.Random(0), stopped=self.stopped)

    def _matters(self, evaluate: Evaluator) -> dict[int, float]:
        """How much the finished build loses without each of its big passives. Decides where the stages see no difference."""
        big = [n for n in sorted(self.final.nodes) if self.data.tree.nodes[n].kind in BIG]
        before = evaluate.measured
        full, *others = evaluate.many([self.final, *(self.final.with_nodes(self.final.nodes - {n}) for n in big)])
        self.measured += evaluate.measured - before
        return {n: math.log(full.score / max(v.score, full.score * 1e-3)) if full.score > 0 else 0.0 for n, v in zip(big, others)}

    # -- the skill ----------------------------------------------------------------
    def usable(self) -> int:
        """The first level at which a character can have the main skill, with everything that uses it."""
        main, data = self.final.main, self.data
        need = [1, data.usable_from(main.skill), data.usable_from(main.trigger)]
        if self.final.source:
            need.append(data.usable_from(self.final.source.skill))
        if giver := self._giver():
            need.append(data.uniques[giver.unique].level_req if giver.unique else data.bases[giver.base].level_req)
        elif node := self._granting():
            paths = data.tree.reach(frozenset(), data.start_of(self.final, True), ascendancy=data.world(self.final.ascendancy))
            points = data.tree.cost(paths.get(node, ()))
            need.append(next((n for n in range(1, 101) if data.points(n)[1] >= points), self.final.level))
        return min(self.final.level, max(need))

    def _giver(self) -> Item | None:
        """The item that the main skill comes from."""
        skill = self.data.skills[self.final.main.skill]
        return next((i for _, i in self.final.items if (i.unique or i.base) in skill.granted_by), None)

    def _granting(self) -> int | None:
        """The passive of the ascendancy that it comes from."""
        return next((n for n, _ in self.data.skills[self.final.main.skill].granted_at
                     if n in self.final.nodes and self.data.tree.nodes[n].ascendancy), None)

    def main(self) -> tuple[Group, ...]:
        """The main skill, and what the player uses to trigger it."""
        source = self.final.source
        return replace(self.final.main, supports=(), level=20, quality=20), *((replace(source, supports=()),) if source else ())

    def bridges(self, level: int) -> list[Group]:
        """What somebody with this weapon can play until then, each in all ways that count."""
        kind, own = self.weapon(), self.data.skills[self.final.main.skill]
        found, style = [], {"attack", "spell"} & own.tags
        for name, skill in sorted(self.data.skills.items()):
            if not skill.shown or skill.buff or skill.inside or skill.granted_by or skill.granted_at or skill.monsters \
                    or not 1 <= skill.level_req <= level or skill.minion != own.minion or not {*NOT_EARLY}.isdisjoint(skill.needs):
                continue
            # The passives and the gear of an attack do little for a spell, and the other way round.
            if name == own.name and not self.final.main.trigger or skill.weapons and kind not in skill.weapons or not style <= skill.tags:
                continue
            found += [Group(name, part=part, count=0 if skill.minion else 1) for part in skill.usable
                      if skill.level_req > self.looked or (name, part) in self.hopeful]
        return found

    def weapon(self) -> str:
        held = self.final.item("Weapon 1")
        return self.data.bases[held.base].weapon if held else ""

    # -- gear -----------------------------------------------------------------------
    def bases(self, build: Build, slot: str) -> list[str]:
        """Bases of this level like the one of the finished build, the strongest first."""
        final = self.final.item(slot)
        if final is None or slot not in ("Weapon 1", "Weapon 2") and build.level < 10:
            return []
        wanted, offered = self.data.bases[final.base], self.data.bases_for(slot, build)
        kind = {t for t in wanted.tags if ARMOUR.search(t)}
        same = [b for b in offered if b.weapon == wanted.weapon and kind <= b.tags] or [b for b in offered if b.weapon == wanted.weapon]
        return [b.name for b in sorted(same, key=lambda b: (-b.level_req, b.name))]

    def tier(self, base: str, mod: Mod, level: int) -> Mod | None:
        """An affix as somebody finds it at this level: what can drop there, but not the strongest and none that is dear."""
        every = self.data.tiers(base, mod)
        there = [m for m in every if m.level <= level and self.data.needs_level(m) <= level and not self.data.is_good(base, m)]
        if len(every) >= self.data.rules.skip_best_tier_from:
            there = [m for m in there if m is not every[0]]
        return there[min(1, len(there) - 1)] if there else None

    def drops(self, base: str, level: int) -> dict[tuple[str, str], Mod]:
        """All affixes that somebody finds on this base by now. Looked up once, it takes longer than a measurement."""
        key = self.data.base_mods.get(base, ()), level, self.data.bases[base].slot
        if key not in self.found:
            every = {self.data.mods[i].family: self.data.mods[i] for i in key[0]}
            self.found[key] = {family: m for family, mod in every.items() if (m := self.tier(base, mod, level))}
        return self.found[key]

    def plain(self, base: str, level: int) -> Item:
        """The item with nothing on it but what the rules ask for, like movement speed on boots."""
        wanted = [group for slot, group in self.data.rules.must_have if slot == self.data.bases[base].slot]
        found = [self.data.mods[i] for i in self.data.base_mods.get(base, ()) if self.data.mods[i].group in wanted]
        found = [m for m in found if self.data.needs_level(m) <= level]
        if not found:
            return Item(base, "RARE" if wanted else "NORMAL")
        mod = self.tier(base, found[0], level) or min(found, key=lambda m: m.level)
        return Item(base, affixes=(self.data.affix(mod),))

    def equip(self, state: State) -> State:
        """Bare items in every slot that the finished build uses."""
        level = state.build.level
        giver = self._giver()
        for slot, final in self.final.items:
            if final is giver and state.build.main.skill == self.final.main.skill:
                state = self.search.state(state.build.with_item(slot, replace(final, runes=(), affixes=(), anoint="")))
                continue
            names, kind = self.bases(state.build, slot), self.data.slot_type(slot)
            if kind in ("Ring", "Amulet"):          # the kinds differ, so the best one is found once
                names = [n for n in names if self.data.bases[n].kinship == self.kin.get(kind)][:1] or names
            else:
                names = names[:3 if kind == "Weapon" else 1]
            if names:
                ideas = self.search.states([state.build.with_item(slot, self.plain(b, level)) for b in names])
                state = max(ideas, key=lambda s: s.score)
                self.kin[kind] = self.data.bases[state.build.item(slot).base].kinship
        return state

    def affixes(self, state: State, wishes: list) -> State:
        """A few ordinary affixes on each item, always the one that helps most next. The same affix is worth about
        the same on every item, so it is measured on one of them first."""
        data, level, most = self.data, state.build.level, at(AFFIXES, state.build.level)
        if not most:
            return state
        offers = {}                 # (slot, family) -> mod
        for slot, item in state.build.items:
            if item.rarity != "UNIQUE" and data.bases[item.base].slot != "Rune":
                offers |= {(slot, family): mod for family, mod in self.drops(item.base, level).items()}

        def kind(offer) -> tuple:
            return offer[1], offer[0].startswith("Weapon")

        def more(offer) -> Item | None:
            item, side = state.build.item(offer[0]), max(1, most // 2 + most % 2)
            new = replace(item, rarity="RARE", affixes=(*item.affixes, data.affix(offers[offer])))
            prefixes = sum(data.mods[a.mod].prefix for a in new.affixes)
            fits = len(new.affixes) <= most and max(prefixes, len(new.affixes) - prefixes) <= side and data.item_allowed(new)
            return new if fits else None

        def measured(some) -> list[State]:
            return self.search.states([state.build.with_item(o[0], new[o]) for o in some])

        new = {o: item for o in sorted(offers, key=str) if (item := more(o))}
        value, dull = {}, self.dull.setdefault(state.build.main.skill, set())
        first = {}
        for offer in new:
            if kind(offer) not in dull:
                first.setdefault(kind(offer), offer)
        for name, found in zip(first, measured(first.values())):
            value[name] = gain(found, state)
            if value[name] <= 0 and not NEEDED.search(" ".join(offers[first[name]].lines)):
                dull.add(name)
        while True:
            tops: dict[tuple, tuple] = {}           # the affixes that did most when they were last looked at, and where they fit
            for offer in new:
                if value.get(kind(offer), 0) > 0:
                    tops.setdefault(kind(offer), offer)
            order = sorted(tops, key=lambda k: (-value[k], str(k)))
            if not order:
                return state
            rated = []
            for name, found in zip(order[:BATCH], measured(tops[k] for k in order[:BATCH])):
                value[name] = gain(found, state)
                rated.append((value[name], tops[name], found))
            best = max(rated, key=lambda r: r[0])
            if best[0] >= max((value[k] for k in order[BATCH:]), default=0.0):
                if not better(best[2], state):
                    return state
                slot, state = best[1][0], best[2]
                wishes.append((slot, offers[best[1]]))
                new = {o: item for o in new if (item := more(o) if o[0] == slot else new[o])}

    # -- gems -------------------------------------------------------------------------
    def support(self, state: State) -> State:
        """The supports that do most for the main skill, as many as there are sockets by now."""
        build, group, search = state.build, state.build.main, self.search
        room = min(group.room, at(SOCKETS, build.level))
        names = [n for n in self.data.supports_for(group.skill, build.level, search.evaluate.goal, group.trigger)
                 if not self.data.supports[n].lineage]
        last = {s.family: s.tier for s in sorted((self.data.supports[n] for n in names), key=lambda s: s.tier)}
        names = [n for n in names if not self.data.supports[n].family or self.data.supports[n].tier == last[self.data.supports[n].family]]
        known = [n for n in self.ranking.get(group.skill, ()) if n in names][:FRONT + 4]
        new = [n for n in names if n not in self.ranking.get(group.skill, ())]

        def with_(extra: str, now: State) -> Build | None:
            have = (*now.build.main.supports, extra)
            fits = extra not in have[:-1] and supports.allowed(search, now.build, 0, have)
            return now.build.with_main(now.build.main.with_supports(have)) if fits else None

        def rate(names, now: State) -> list[tuple[float, str, State]]:
            ideas = [(n, b) for n in names if (b := with_(n, now))]
            return sorted(((gain(s, now), n, s) for (n, _), s in zip(ideas, search.states([b for _, b in ideas]))), key=lambda r: (-r[0], r[1]))

        order = [n for _, n, _ in rate(known + new, state)]
        self.ranking[group.skill] = order + [n for n in self.ranking.get(group.skill, ()) if n not in order]
        bare = state
        for _ in range(room):
            rated = rate(order[:FRONT + len(state.build.main.supports)], state)
            if not rated or not better(rated[0][2], state):
                break
            state = rated[0][2]
        if group.skill == self.final.main.skill:        # some of them are only strong together, and the search knew which
            for name in self.final.main.supports:
                if name in names and len(bare.build.main.supports) < room and (build := with_(name, bare)):
                    bare = self.search.state(build)
        return bare if better(bare, state) else state

    def beside(self, state: State) -> State:
        """Auras, curses and other minions of the finished build, as far as they are there and can be paid for."""
        for group in self.final.buffs:
            if group.role == "source" or group.skill == state.build.main.skill or self.data.usable_from(group.skill) > state.build.level or self.data.usable_from(group.trigger) > state.build.level:
                continue
            counts = sorted({group.count, max(1, group.count // 2), 1}) if group.role == "minion" else [group.count]
            there = tuple(s for s in group.supports if s in self.data.supports and not self.data.supports[s].lineage
                          and self.data.supports[s].level_req <= state.build.level)[:at(SOCKETS, state.build.level)]
            state = self.search.best(state, [state.build.with_buffs((*state.build.buffs, replace(group, supports=s, count=n)))
                                             for n in counts for s in {(), there}])
        return state

    # -- passives -----------------------------------------------------------------------
    def taken(self, build: Build, path) -> Build:
        """The build with these passives, and on each the choice of the finished build."""
        build = build.with_nodes(build.nodes | set(path))
        for kind, choices in self.choices.items():
            for node in path:
                if node in choices:
                    build = build.with_choice(kind, node, choices[node])
        return build

    def grow(self, state: State, steps: list[Step], ascendancy: bool, first: int | None = None) -> tuple[State, tuple[int, ...]]:
        """Spend the points on passives of the finished tree, always on the path with the most gain per point. Old
        measurements are only a hint, as in search/tree.py. Returns what would hurt, too."""
        data, tree, known = self.data, self.data.tree, {n: 2 * v for n, v in self.worth.items()}
        world = data.world(state.build.ascendancy) if ascendancy else ""
        while True:
            build = state.build
            owned = data.split(build)[ascendancy]
            free = data.points_of(build)[ascendancy] - tree.cost(owned)
            paths = tree.reach(owned, data.start_of(build, ascendancy), ascendancy=world, blocked=self.foreign | data.locked(build.nodes))
            ideas = {n: p for n, p in paths.items() if tree.cost(p) <= free and (tree.nodes[n].kind in BIG or tree.nodes[n].parent or len(p) <= 2)}
            if first in paths:
                ideas = {n: p for n, p in ideas.items() if n == first}
            elif ascendancy:                    # its points come in pairs, one for the small passive and one for the big one
                ideas = {n: p for n, p in ideas.items() if tree.nodes[n].kind in BIG or tree.nodes[n].parent} or ideas
            if not ideas:                   # without points there may still be the answer to a choice, it costs nothing
                return state, ()
            fresh: dict[int, tuple[float, State]] = {}
            while True:
                waiting = sorted((n for n in ideas if n not in fresh), key=lambda n: (-known.get(n, math.inf), n))
                best = max(fresh, key=lambda n: (fresh[n][0], -n), default=None)
                if not waiting or best is not None and fresh[best][0] > 0 and fresh[best][0] >= known.get(waiting[0], math.inf):
                    break
                unseen = sum(n not in known for n in waiting)
                chosen = waiting[:max(unseen, BATCH)]
                for node, new in zip(chosen, self.search.states([self.taken(build, ideas[n]) for n in chosen])):
                    value = gain(new, state) / max(1, tree.cost(ideas[node]))
                    fresh[node] = value, new
                    known[node] = self.worth[node] = value
            if fresh[best][0] <= 0 or not better(fresh[best][1], state):
                # Nothing helps at this level. What the finished build needs most is taken anyway, unless it hurts now.
                harmless = [n for n in fresh if fresh[n][0] * max(1, tree.cost(ideas[n])) >= HURTS]
                if not harmless:
                    return state, tuple(n for n in sorted(fresh, key=lambda n: -self.matters.get(n, 0)) if tree.nodes[n].kind in BIG)
                best = max(harmless, key=lambda n: (self.matters.get(n, 0) / max(1, tree.cost(ideas[n])), -len(ideas[n]), -n))
            state = fresh[best][1]
            steps.append(Step(best, ideas[best], tree.cost(ideas[best])))

    def attributes(self, state: State) -> State:
        """Attribute passives give what gems and items need. The last ones change first."""
        names = ("Strength", "Dexterity", "Intelligence")
        size = 4
        while state.verdict.facts.missing_attributes >= 0.5 and size:
            ideas = []
            for source in names:
                nodes = [n for n, a in state.build.attributes if a == source][-size:]
                for target in names:
                    build = state.build
                    for node in nodes if target != source else ():
                        build = build.with_choice("attributes", node, target)
                    if build is not state.build:
                        ideas.append(build)
            new = self.search.best(state, ideas)
            size, state = (size // 2, state) if new is state else (size, new)
        return state

    # -- stages -------------------------------------------------------------------------
    def shell(self, level: int, before: Build | None, groups) -> State:
        """A character of this level with the passives of the last stage and bare items."""
        rewards = tuple((n, v) for n, v in self.final.options if n in self.data.rewards)
        build = Build(self.final.character, self.final.ascendancy, level, tuple(groups), options=rewards)
        if before:
            build = replace(build, nodes=before.nodes, attributes=before.attributes, options=before.options)
        return self.equip(self.search.state(build))

    def draft(self, level: int, before: Build | None, groups) -> _Draft:
        """One whole stage for this skill."""
        draft = _Draft(self.shell(level, before, groups))
        state = self.support(draft.state)
        for node in [self._granting()] if state.build.main.skill == self.final.main.skill and self._granting() else []:
            state, _ = self.grow(state, draft.ascended, True, node)
        state, hurt = self.grow(state, draft.ascended, True)
        state, more = self.grow(state, draft.steps, False)
        draft.waiting = hurt + more
        state = self.affixes(self.attributes(state), draft.wishes)
        draft.state = self.attributes(self.beside(state))
        return draft

    def bridge(self, level: int, before: Build | None, now: str) -> Group | None:
        """The skill to play at this level while the main skill is not there or too weak. ``now`` is the one of the last
        stage. Judged with the passives that are taken by then, because those are made for the main skill."""
        if self.playing and level >= self.usable():         # nobody learns another one for the last few levels
            return self.playing
        groups = self.bridges(level)
        if not groups:
            return None
        start = self.shell(level, before, groups[:1])
        if start.score <= 0:
            start = max((self.shell(level, before, [g]) for g in groups[1:]), key=lambda s: s.score, default=start)

        def rated(nodes_of: State) -> list[State]:
            states = self.search.states([nodes_of.build.with_main(replace(g, level=20, quality=20)) for g in groups])
            return sorted((s for s in states if s.score > 0), key=lambda s: -s.score)

        found = rated(start)
        if not found:
            return None
        found = rated(self.grow(found[0], [], False)[0])
        tops, seen = [], set()
        self.hopeful = [(s.build.main.skill, s.build.main.part) for s in found[:REMEMBERED]]
        self.looked = level
        for state in found:
            if state.build.main.skill not in seen and (len(tops) < FAVOURITES or state.build.main.skill == now):
                tops.append(self.support(state))
            seen.add(state.build.main.skill)
        best = max(tops, key=lambda s: s.score)
        stay = next((s for s in tops if s.build.main.skill == now), None)
        if stay and best.score < LOYAL * stay.score:
            best = stay
        self.hopeful.append((best.build.main.skill, best.build.main.part))
        self.playing = replace(best.build.main, supports=(), level=20, quality=20)
        return self.playing

    def stage(self, draft: _Draft, before: Build | None, instead: _Draft | None, early: bool) -> Stage:
        state, data = draft.state, self.data
        wanted: dict[tuple[str, bool], list[str]] = {}
        for slot, mod in draft.wishes:
            for line in mod.lines:
                wanted.setdefault((line, slot == "Weapon 1"), []).append(slot)
        other = instead and instead.state
        return Stage(state.build.level, state.build, state.verdict.dps, state.verdict.ehp, tuple(draft.steps), tuple(draft.ascended),
                     tuple(Wish(line, tuple(slots)) for (line, _), slots in wanted.items()),
                     data.points_of(state.build)[0] - data.tree.cost(data.split(state.build)[0]), draft.waiting,
                     state.verdict.facts.missing_attributes,
                     (other.build.main.skill, other.verdict.dps, other.verdict.ehp) if other else None, other.build if early else None)

    def sooner(self, before: Build, after: int, level: int, main: _Draft, other: _Draft) -> int:
        """The main skill won at ``level`` and had lost at ``after``. Each new level of the gems in between is looked at with
        what the character has by then: gear of the last stage, the passives that the points reach, supports that are there."""
        def then(draft: _Draft, now: int) -> Build:
            build = replace(before, level=now, groups=draft.state.build.groups)
            for steps, ascendancy in ((draft.ascended, True), (draft.steps, False)):
                for step in steps:
                    more = self.taken(build, step.nodes)
                    if self.data.tree.cost(self.data.split(more)[ascendancy]) > self.data.points_of(more)[ascendancy]:
                        break
                    build = more
            fits = [s for s in build.main.supports if self.data.supports[s].level_req <= now][:at(SOCKETS, now)]
            buffs = [g for g in build.buffs if self.data.usable_from(g.skill) <= now]
            return build.with_main(build.main.with_supports(fits)).with_buffs(buffs)

        for now in self.data.gem_levels:
            if after < now < level:
                new, old = self.search.states([then(main, now), then(other, now)])
                if new.score > 0 and new.score >= ENOUGH * old.score:
                    return now
        return level

    def both(self, level: int, before: Build | None, now: str, main: bool, bridge: bool) -> tuple[_Draft | None, _Draft | None]:
        """The stage with the main skill, and with the best other one."""
        mine = self.draft(level, before, self.main()) if main else None
        found = self.bridge(level, before, now) if bridge else None
        return mine, self.draft(level, before, (found,)) if found else None

    def run(self, say=lambda text: None) -> Way | None:
        usable = self.usable()
        levels = sorted({n for n in LEVELS if n < self.final.level} | ({usable} if LEVELS[0] < usable < self.final.level else set()))
        stages, before, now, switch, tried = [], None, "", 0, 0
        while levels:
            level, known = levels.pop(0), switch
            self.search = self._search(level)
            try:
                main, other = self.both(level, before, now, main=bool(switch) or level >= usable and (not tried or level >= tried + AGAIN),
                                        bridge=not switch and usable > LEVELS[0])
                won = main and main.state.score > 0 and (not other or main.state.score >= ENOUGH * other.state.score)
                if won and not switch:
                    switch = self.sooner(before, tried, level, main, other) if tried and before and other else level
            finally:
                self.measured += self.search.evaluate.measured
                self.search.evaluate.release()
            if not known and 0 < switch < level:    # the stage where it changes comes first, then this one again
                levels = [switch, *([level] if level > switch + NEAR else []), *levels]
                continue
            if main and not won:
                tried = level
                if level not in LEVELS:             # it was only a try
                    continue
            chosen = main if won else other
            if chosen is None or chosen.state.score <= 0:
                continue
            broken = check(self.data, chosen.state.build, aim(self.goal, level))
            if broken:
                say(f"no stage for level {level}: {'; '.join(broken)}")
                continue
            stages.append(self.stage(chosen, before, (other if won else main), early=bool(main) and not won))
            before, now = chosen.state.build, "" if won else chosen.state.build.main.skill
            say(f"level {level}: {chosen.state.build.main.skill}, {chosen.state.verdict.dps:,.0f} DPS, {chosen.state.verdict.ehp:,.0f} EHP")
            if switch == level:                     # a stage right after it says nothing new
                levels = [n for n in levels if n > level + NEAR]
        return Way(tuple(stages), usable, switch, self.measured) if stages else None


def way(data: GameData, evaluate: Evaluator, final: Build, stopped=None, say=lambda text: None) -> Way | None:
    """The stages up to a finished build, None if it is for such a low level that there is no way to speak of."""
    return Planner(data, evaluate, final, stopped).run(say) if final.level > 20 else None
