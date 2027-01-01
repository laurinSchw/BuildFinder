"""The whole search: many cheap starts, few expensive finishes.

1. Every ascendancy is tried with every starting plan, cheaply.
2. Successive halving: the better half gets twice the effort, again and again.
   A class is not judged by its first impression only.
3. The finalists are improved by large neighbourhood search: tear out a part,
   force something in, repair everything around it, keep it only if the whole
   build got better. The moves that pay off are tried more often.

The score of the best build can never fall, and the same seed gives the same
result.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field, replace

from ..evaluator import Evaluator
from ..gamedata import MAKE_CHARGES, NEED_CHARGES, RADIUS, GameData, Plan
from ..model import Build, Group
from . import army, buffs, changes, frugal, gear, supports, tree
from .core import MIN_GAIN, Locks, Search, State, Stop, better, gain
from .home import loose


HOPELESS = 0.02      # of the best starting plan
FAR_OFF = 0.5        # of the score, another way to use the skill below that is not worth the work
PAIR = 0.03          # how much more two things have to be worth together
POLISH = 0.4         # more on top of the last effort, to go through every slot again: chance alone leaves some out
WANDER = 0.06        # how much weaker a build may be to go on from it, at the start


def needed(data: GameData, plan: Plan, ascendancy: str) -> list[int]:
    """Passives a plan starts with, as far as this class can have them."""
    return [n.id for n in data.tree.nodes.values() if n.name in plan.keystones
            and (n.kind == "keystone" and not n.ascendancy or n.ascendancy == ascendancy)]


@dataclass
class Arm:
    """One ascendancy with one starting plan."""

    ascendancy: str
    plan: Plan
    state: State
    locks: Locks
    memo: dict = field(default_factory=dict)    # its own shortlists, no class sees another's

    @property
    def name(self) -> str:
        return f"{self.ascendancy} / {self.plan.name}"


@dataclass
class Effort:
    """Measured builds per phase."""

    first: int = 2500
    rung: int = 3000
    final: int = 120_000
    finalists: int = 2

    @classmethod
    def named(cls, name: str) -> "Effort":
        return {
            "quick": cls(1500, 2000, 40_000, 1),
            "normal": cls(),
            "deep": cls(4000, 8000, 400_000, 3),
        }[name]

    @property
    def last(self) -> int:
        """What one finalist gets: the free search, and the orderly round after it."""
        return self.final + round(self.final * POLISH)

    def measures(self, classes: int, plans: int) -> int:
        """About how many builds a search will measure, to tell people how long it takes."""
        arms = classes * plans
        total, rung = arms * self.first + plans * 5000, self.rung
        while arms > self.finalists:
            arms = min(max(self.finalists, math.ceil(arms / 2)), arms - 1, 2 * classes)
            total += arms * rung
            rung *= 2
        return total + min(arms, self.finalists) * self.last


@dataclass
class Result:
    best: State
    finals: list[Arm] = field(default_factory=list)
    first_look: list[tuple[str, str, float, float, float]] = field(default_factory=list)
    measured: int = 0
    complete: bool = True


class Finder:
    def __init__(self, data: GameData, evaluate: Evaluator, skill: str, level: int, *,
                 ascendancies=None, effort: Effort | None = None, seed: int = 0,
                 log=None, stopped=None, keep=None):
        self.data, self.evaluate = data, evaluate
        self.skill, self.level = skill, level
        self.ascendancies = sorted(ascendancies or data.classes)
        self.effort = effort or Effort()
        self.search = Search(data, evaluate, random.Random(seed), log=log, stopped=stopped)
        self.templates: dict[str, Build] = {}
        self.promise: dict[str, float] = {}         # score of each template
        self.keep = keep or (lambda state: None)    # gets every new best build, in case the PC is switched off
        self.kept = 0.0

    def _for(self, arm: Arm, effort: int) -> Search:
        search = self.search.with_locks(arm.locks).with_budget(effort)
        search.memo = arm.memo
        return search

    def _secure(self, state: State) -> None:
        if state.score > self.kept:
            self.kept = state.score
            self.keep(state)

    # -- phase 1 --------------------------------------------------------------
    def start(self, ascendancy: str, plan: Plan) -> tuple[Build, Locks] | None:
        """The bare build of a plan, or None if this class cannot have it."""
        data = self.data
        build = Build(data.classes[ascendancy], ascendancy, self.level,
                      (Group(self.skill, trigger=plan.trigger or data.skills[self.skill].inside, count=0 if data.skills[self.skill].minion else 1),) + tuple(Group(b, role="buff") for b in plan.buffs))
        keystones, granting = needed(data, plan, ascendancy), []
        if len(keystones) < len(plan.keystones):
            return None
        inside = data.supports.get(data.skills[self.skill].inside)
        if inside and inside.lineage and not data.affordable(inside.price, self.evaluate.goal):
            return None
        if data.skills[self.skill].granted_at and not data.skills[self.skill].granted_by:
            granting = [(n, o) for n, o in data.skills[self.skill].granted_at
                        if data.tree.nodes[n].ascendancy in ("", data.world(ascendancy))][:1]
            if not granting:                # only another class has this skill
                return None
            keystones = [*keystones, granting[0][0]]
        if keystones:
            build = tree.force(self.search, build, keystones)
            if build is None:
                return None
        for node, option in granting:
            if option:
                build = build.with_choice("options", node, option)
        return build, Locks(nodes=frozenset(keystones), skills=frozenset(plan.buffs))

    def dress(self, build: Build, plan: Plan) -> Build:
        """Gear and supports of the plan's template, found once per plan so that
        every class starts with exactly the same things."""
        template = self.templates[plan.name]
        build = build.with_main(template.main)
        have = {g.skill for g in build.groups}
        build = build.with_buffs((*(g for g in template.buffs if g.role == "source"), *build.buffs,
                                  *(g for g in template.buffs if g.role != "source" and g.skill not in have)))
        for node, choice in template.options:
            if node in self.data.rewards:
                build = build.with_choice("options", node, choice)
        for slot, item in template.items:
            build = build.with_item(slot, item)
        return build

    def template(self, ascendancy: str, plan: Plan) -> None:
        made = self.start(ascendancy, plan)
        if made is None or plan.name in self.templates:
            return
        build, locks = made
        search = self.search.with_locks(locks)
        state = self._armed(search, build, plan)
        if state.score <= 0:
            return
        state = supports.for_source(search, supports.optimise(search, state, quick=bool(plan.trigger)))
        for where in gear.places(search, state.build):
            state = gear.craft(search, state, where)
        for _, other in gear.weapon_kinds(search, state)[:1]:
            state = max(state, gear.switch_weapon(search, other), key=lambda s: s.score)
        state = supports.for_source(search, supports.optimise(search, state, quick=True))
        # Cheap, and good for every class: else many classes run out of budget before they get here.
        state = tree.choose_rewards(search, supports.for_buffs(search, buffs.optimise(search, state)))
        self.templates[plan.name] = state.build
        self.promise[plan.name] = state.score

    def _armed(self, search: Search, build: Build, plan: Plan = Plan("free")) -> State:
        """A weapon the skill can be used with, or the skill does nothing at all."""
        state = search.state(build)
        skill = self.data.skills[self.skill]
        ideas = []
        for giver in self._given(search, build):
            for kind, part in skill.monsters or [("", part) for part in skill.usable]:
                main = giver.with_main(replace(build.main, part=part, monster=kind))
                for used in self._sourced(main) if plan.needs_source else [main]:
                    ideas.append(used)
                    if not skill.monsters and skill.granted_slot != "Weapon 1":
                        ideas += [gear.place(search, used, "Weapon 1", self.data.plain(b.name, self.level))
                                  for b in self.data.bases_for("Weapon 1", used, self.evaluate.goal)]
        state = search.best(state, ideas)
        if state.score > 0:
            return state
        # Some skills need a shield or a second weapon as well.
        pairs = [gear.place(search, i, "Weapon 2", self.data.plain(b.name, self.level))
                 for i in ideas for b in self.data.bases_for("Weapon 2", i, self.evaluate.goal)]
        return search.best(state, pairs)

    def _given(self, search: Search, build: Build) -> list[Build]:
        """The build with each of the items that grant the main skill, or just the build."""
        slot = self.data.skills[build.main.skill].granted_slot
        if not slot:
            return [build]
        items = [self.data.plain(b.name, self.level) for b in self.data.bases_for(slot, build, self.evaluate.goal)]
        return [gear.place(search, build, slot, i) for i in items + self.data.uniques_for(slot, build, self.evaluate.goal)
                + self.data.free_uniques_for(slot, build, self.evaluate.goal)]

    def _sourced(self, build: Build) -> list[Build]:
        """The build with every skill that can trigger the main one, or pay for its totems."""
        found = []
        for name in self.data.sources(build):
            starts = [()]
            if build.main.trigger in NEED_CHARGES:
                there = self.data.supports_for(name, build.level, self.evaluate.goal)
                starts += [(s,) for s in MAKE_CHARGES if s in there]
            found += [with_source(build, name, supported) for supported in starts]
        return found

    def first(self, ascendancy: str, plan: Plan) -> Arm | None:
        made = self.start(ascendancy, plan)
        if made is None or plan.name not in self.templates:
            return None
        build, locks = made
        state = self.search.state(self.dress(build, plan))
        arm = Arm(ascendancy, plan, state, locks)
        search = self._for(arm, self.effort.first)
        for step in (tree.ascend, tree.grow):
            state = self._within(search, state, step)
        arm.state = state
        return arm if state.score > 0 else None

    @staticmethod
    def _within(search: Search, state: State, step, walk: bool = False) -> State:
        """Run a step; if its budget runs out, keep what is already proven."""
        best = [state]
        watched = _Watched(search, best)
        try:
            new = step(watched, state)
            return new if better(new, state) or walk else state
        except Stop as stop:
            if search.stopped and search.stopped():
                stop.best = best[0]
                raise
            return best[0]

    # -- phase 2 and 3 ----------------------------------------------------------
    def run(self) -> Result:
        arms: list[Arm] = []
        result = None
        try:
            self._first_look(arms)
            result = self._ranking(arms)
            self._finish(arms)
        except Stop:
            if not arms:
                raise
            result = result or self._ranking(arms)
            result.complete = False
        arms.sort(key=lambda a: -a.state.score)
        result.finals, result.best = arms, arms[0].state
        result.measured = self.evaluate.measured
        return result

    def _first_look(self, arms: list[Arm]) -> None:
        if self.data.usable_from(self.skill) > self.level:
            raise ValueError(f"{self.skill} needs level {self.data.usable_from(self.skill)}, no gem for it drops before that. "
                             "Search at that level or higher")
        for plan in self.data.plans_for(self.skill, self.level):
            for ascendancy in self.ascendancies:
                self.template(ascendancy, plan)
                if plan.name in self.templates:
                    break
        if not self.templates:
            corpses = "corpse" in self.data.skills[self.skill].needs
            givers = self.data.skills[self.skill].granted_by
            if givers and not any(g in self.data.bases for g in givers):
                raise ValueError(f"{self.skill} only comes from {' or '.join(givers)}. That is above the budget, hardly "
                                 "for sale, or needs a higher level")
            raise ValueError(f"{self.skill} deals no damage that counts, with any weapon"
                             + (". It needs corpses, and a lone boss leaves none" if corpses else ""))
        # Triggers double the number of starts for a spell. Those that are hopeless with the
        # same equipment for everybody get no look with every class.
        best = max(self.promise.values())
        for plan in self.data.plans_for(self.skill, self.level):
            if plan.trigger and plan.name in self.templates and self.promise[plan.name] < HOPELESS * best:
                del self.templates[plan.name]
                self.search.say(f"left out  {plan.name}: too weak against this enemy")
        for ascendancy in self.ascendancies:
            for plan in self.data.plans_for(self.skill, self.level):
                arm = self.first(ascendancy, plan)
                if arm:
                    arms.append(arm)
                    self.search.say(f"first look  {arm.name}: {describe(arm.state)}")
        if not arms:
            raise ValueError(f"no class can use {self.skill}")

    @staticmethod
    def _ranking(arms: list[Arm]) -> Result:
        arms.sort(key=lambda a: -a.state.score)
        result = Result(arms[0].state)
        for arm in arms:
            v = arm.state.verdict
            result.first_look.append((arm.ascendancy, arm.plan.name, v.dps, v.ehp, v.score))
        return result

    def _finish(self, arms: list[Arm]) -> None:
        rung = self.effort.rung
        while len(arms) > self.effort.finalists:
            arms[:] = self._survivors(arms)
            for arm in arms:
                search = self._for(arm, rung)
                arm.state = self._within(search, arm.state, self.settle)
                self.improve(arm, max(0, search.budget - self.evaluate.measured))
                self.search.say(f"second look  {arm.name}: {describe(arm.state)}")
                self._secure(arm.state)
            arms.sort(key=lambda a: -a.state.score)
            rung *= 2
        for arm in arms:
            arm.locks = Locks()            # a plan is a start, not a duty
            self.improve(arm, self.effort.final)
            search = self._for(arm, round(self.effort.final * POLISH))
            arm.state = self._within(search, arm.state, lambda s, st: self.settle(s, st, 0.01))
            self.search.say(f"{arm.name}: last round -> {describe(arm.state)}")
            arm.state = self.tidy(arm.state)
            self._secure(arm.state)
            self.search.say(f"finished  {arm.name}: {describe(arm.state)}")

    def settle(self, search: Search, state: State, little: float = 0.05) -> State:
        """Go through everything in a fixed order until a round brings little."""
        for _ in range(6):
            before = state
            for where in gear.places(search, state.build):
                if not isinstance(where, int) or where in state.build.nodes:
                    state = gear.fit(search, state, where)
            state = supports.for_source(search, supports.optimise(search, state, quick=True))
            state = army.optimise(search, supports.for_minions(search, state))
            state = supports.for_buffs(search, buffs.optimise(search, state))
            search.memo.pop("jewel", None)
            search.memo.pop("extras", None)
            state = tree.rebuild(search, state, 0.3) if better(state, before) else state
            state = max(before, state, key=lambda s: s.score)
            state = tree.ascend(search, state)
            state = tree.choose_rewards(search, gear.anoint(search, state))
            if gain(state, before) < little:
                break
        return state

    def frugal(self, best: Build) -> State | None:
        """The same build for the budget of this finder, which is a smaller one. None if nothing is left of it."""
        search = self.search.with_budget(round(self.effort.final * frugal.SHARE))
        start = search.state(frugal.reduced(search, best))

        def both(search: Search, state: State) -> State:
            held = Locks(slots=frugal.carriers(search, state))
            return self.settle(search, self.settle(search.with_locks(held), state), 0.01)

        state = self._within(search, start, both)
        return state if state.score > 0 and tree.legal(search, state.build) else None

    def tidy(self, state: State) -> State:
        """Leave out buffs and supports that stopped doing anything on the way."""
        main = state.build.main
        for part in [g.skill for g in loose(state.build)] + ([] if main.raw else list(main.supports)):
            build = state.build
            less = buffs.with_only(build, {g.skill for g in loose(build)} - {part}).with_main(
                build.main.with_supports(s for s in build.main.supports if s != part))
            new = State(less, self.evaluate(less))
            if new.score >= state.score * (1 - MIN_GAIN):
                state = new
        for index, group in enumerate(state.build.groups):
            for support in group.supports if index and group.role in ("buff", "source") and not group.raw else ():
                rest = state.build.groups[index].supports
                less = state.build.with_group(index, group.with_supports(s for s in rest if s != support))
                new = State(less, self.evaluate(less))
                if new.score >= state.score * (1 - MIN_GAIN):
                    state = new
        return state

    def _survivors(self, arms: list[Arm]) -> list[Arm]:
        """The better half, but no more than two plans of one ascendancy."""
        keep, per_class = [], {}
        size = max(self.effort.finalists, math.ceil(len(arms) / 2))
        size = min(size, len(arms) - 1)
        for arm in sorted(arms, key=lambda a: -a.state.score):
            if per_class.get(arm.ascendancy, 0) < 2 and len(keep) < size:
                keep.append(arm)
                per_class[arm.ascendancy] = per_class.get(arm.ascendancy, 0) + 1
        return keep

    def improve(self, arm: Arm, effort: int) -> None:
        """Large neighbourhood search. The walk may continue from a slightly weaker
        build, less and less so towards the end; the best one is always kept."""
        search = self._for(arm, effort)
        moves = Moves(self.data, search, self.skill, arm.state.build.source is not None)
        begin, current, idle = self.evaluate.measured, arm.state, 0
        while self.evaluate.measured < search.budget and idle < 12 * len(moves.all):
            left = 1 - (self.evaluate.measured - begin) / max(1, effort)
            name, step = moves.pick()
            used, before = self.evaluate.measured, current
            new = self._within(search, before, step, walk=True)
            moves.learn(name, gain(new, before), self.evaluate.measured - used)
            if better(new, arm.state):
                arm.state = current = new
                idle = 0
                self.search.say(f"{arm.name}: {name} -> {describe(arm.state)}")
                self._secure(arm.state)
                continue
            idle += 1
            if new.score > current.score * (1 - WANDER * left):
                current = new
            if idle % (2 * len(moves.all)) == 0:
                current = arm.state             # wandered off without luck, back to the best


class _Watched(Search):
    """Remembers the best proven state, so running out of budget loses nothing."""

    def __init__(self, search: Search, best: list[State]):
        super().__init__(search.data, search.evaluate, search.rng, search.budget,
                         search.log, search.stopped, search.locks, search.memo, search.home)
        self._best = best

    def states(self, builds):
        states = super().states(builds)
        for state in states:
            if better(state, self._best[0]) and self._keeps_locks(state.build) and tree.legal(self, state.build):
                self._best[0] = state
        return states

    def _keeps_locks(self, build: Build) -> bool:
        return (self.locks.nodes <= build.nodes
                and self.locks.skills <= {g.skill for g in build.groups})

    def with_locks(self, locks):
        return _Watched(super().with_locks(locks), self._best)


class Moves:
    """The moves of the neighbourhood search and how well each one has paid."""

    def __init__(self, data: GameData, search: Search, skill: str = "", triggered: bool = False):
        self.data, self.rng = data, search.rng
        # A player keeps the monster that was caught.
        self.kinds = data.skills[skill].monsters if skill in data.skills and not search.home else ()
        self.all = {
            "supports": lambda s, st: supports.optimise(s, st),
            "gear": self.gear,
            "anoint": gear.anoint,
            "gear, several slots": self.gear_together,
            "other weapon": self.other_weapon,
            "tree": lambda s, st: tree.rebuild(s, tree.prune(s, st), 0.12),
            "tree, big part": lambda s, st: self.repair(s, tree.rebuild(s, st, 0.35)),
            "ascendancy": self.ascend,
            "force ascendancy": self.force_passive,
            "buffs": lambda s, st: buffs.optimise(s, st),
            "attributes": tree.fix_attributes,
            "force unique": self.force_unique,
            "force keystone": self.force_keystone,
            "force buff": self.force_buff,
            "force plan": self.force_plan,
        }
        if search.home:
            self.all["back to your own"] = changes.back
        else:
            self.all["supports of buffs"] = supports.for_buffs
            if data.rewards:
                self.all["campaign rewards"] = tree.choose_rewards
            self.all["buff for its support"] = self.buff_for_support
            if any(RADIUS in b.tags for b in data.bases.values()):
                self.all["jewel with a radius"] = self.radius_jewel
            if data.near:
                self.all["passives without a path"] = self.free_passives
            self.all["unique and ascendancy"] = self.pair
            if self._uses(skill):
                self.all["another way to use it"] = self.other_use
        if search.evaluate.goal.total is not None:
            self.all["money for something else"] = self.other_spending
        if skill in data.skills and data.skills[skill].minion:
            self.all["minions"] = self.minions
        if self.kinds:
            self.all["other monster"] = self.other_monster
        if triggered:
            self.all["supports of the source"] = lambda s, st: supports.for_source(s, st, quick=False)
            self.all["other source"] = self.other_source
        self.paid = {name: 0.0 for name in self.all}
        self.cost = {name: 1.0 for name in self.all}
        self.tries = {name: 0 for name in self.all}
        self.tried: set = set()

    def pick(self):
        new = [n for n in self.all if not self.tries[n]]
        if new:
            return new[0], self.all[new[0]]
        total = sum(self.paid.values()) / sum(self.cost.values()) + 1e-9
        weights = [0.3 + min(2.0, self.paid[n] / self.cost[n] / total) for n in self.all]
        name = self.rng.choices(list(self.all), weights)[0]
        return name, self.all[name]

    def learn(self, name: str, won: float, used: int) -> None:
        self.tries[name] += 1
        won = 5.0 if won == math.inf else max(0.0, won)
        self.paid[name] = 0.7 * self.paid[name] + won
        self.cost[name] = 0.7 * self.cost[name] + max(1, used)

    # -- moves ---------------------------------------------------------------
    def gear(self, search: Search, state: State) -> State:
        where = self.rng.choice(gear.places(search, state.build))
        return gear.fit(search, state, where)

    def gear_together(self, search: Search, state: State) -> State:
        """Resistances are shared between slots: moving one from the ring to the
        boots only works if both change at once."""
        spots = [p for p in gear.places(search, state.build)
                 if not isinstance(p, int) and p not in search.locks.slots and state.build.item(p)]
        spots = self.rng.sample(spots, min(3, len(spots)))
        build = state.build
        for where in spots:
            build = gear.stripped(search, build, where)
        now = search.state(build)
        for where in spots * 2:
            now = gear.fit(search, now, where)
        return now

    def other_spending(self, search: Search, state: State) -> State:
        """Below the limit for the whole build nobody saves. What was bought first can hold money that
        would bring more elsewhere."""
        state = gear.save(search, state, self.rng.uniform(0.3, 0.8) * search.evaluate.goal.total)
        spots = [p for p in gear.places(search, state.build) if p not in search.locks.slots]
        for where in self.rng.sample(spots, min(5, len(spots))):
            state = gear.fit(search, state, where)
        return state

    def other_weapon(self, search: Search, state: State) -> State:
        """A staff instead of wand and focus means giving up two items at once."""
        if "Weapon 1" in search.locks.slots:
            return state
        starts = dict(gear.weapon_kinds(search, state))
        kind = self._next("weapon", starts)
        if kind is None or starts[kind].score <= 0:
            return state
        best = gear.switch_weapon(search, starts[kind])
        locks = frozenset({"Weapon 1"})
        return self.repair(self._with(search, slots=locks), best)

    def ascend(self, search: Search, state: State) -> State:
        rebuilt = tree.ascend(search, state) if self.rng.random() < 0.5 else tree.rebuild(search, state, 0.5, ascendancy=True)
        return rebuilt if better(rebuilt, state) else self.repair(search, rebuilt)

    def repair(self, search: Search, state: State, hint: str = "") -> State:
        """Fit the rest of the build to something that was forced in."""
        state = gear.save(search, state)
        if hint:
            state = tree.rebuild(search, state, 0.3, hint=hint)
        state = tree.fix_attributes(search, state)
        state = supports.for_source(search, supports.optimise(search, state, quick=True))
        spots = [p for p in gear.places(search, state.build) if p not in search.locks.slots]
        for where in self.rng.sample(spots, min(3, len(spots))):
            state = gear.fit(search, state, where)
        return tree.grow(search, tree.prune(search, state))

    def _with(self, search: Search, **more) -> Search:
        old = search.locks
        return search.with_locks(Locks(
            nodes=old.nodes | more.get("nodes", frozenset()),
            slots=old.slots | more.get("slots", frozenset()),
            skills=old.skills | more.get("skills", frozenset()),
            supports=old.supports | more.get("supports", frozenset())))

    def _next(self, kind: str, options):
        """Go through all options before one comes a second time."""
        options = list(options)
        fresh = [o for o in options if (kind, o) not in self.tried]
        if not fresh:
            self.tried = {t for t in self.tried if t[0] != kind}
            fresh = options
        if not fresh:
            return None
        self.tried.add((kind, fresh[0]))
        return fresh[0]

    def force_unique(self, search: Search, state: State) -> State:
        """A unique can be worthless alone and carry a build made around it."""
        spots = [p for p in gear.places(search, state.build) if p not in search.locks.slots]
        where = self._next("unique slot", self.rng.sample(spots, len(spots)))
        if where is None:
            return state
        _, ranked = gear.uniques(search, state, where)
        item = self._next(f"unique {where}", [i for value, i in ranked if value > -3])
        if item is None:
            return state
        forced = search.state(gear.place(search, state.build, where, item))
        if forced.score <= 0:
            return state
        text = search.data.uniques[item.unique].text or item.unique
        return self.repair(self._with(search, slots=frozenset({where})), forced, text)

    def force_keystone(self, search: Search, state: State) -> State:
        names = [n.id for n in search.data.tree.nodes.values()
                 if n.kind == "keystone" and not n.ascendancy and n.id not in state.build.nodes]
        node = self._next("keystone", self.rng.sample(names, len(names)))
        build = tree.force(search, state.build, [node]) if node is not None else None
        if build is None:
            return state
        return self._forced(search, build, state, " ".join(search.data.tree.nodes[node].stats),
                            nodes=frozenset({node}))

    def force_passive(self, search: Search, state: State) -> State:
        """A passive of the ascendancy that the rest of the build is not made for: one that costs resistances,
        or one that allows only a normal body armour."""
        data, world = search.data, search.data.world(state.build.ascendancy)
        names = [n.id for n in data.tree.nodes.values() if (n.kind == "notable" or n.parent) and n.ascendancy and n.ascendancy == world
                 and n.id not in state.build.nodes]
        node = self._next("passive", self.rng.sample(names, len(names)))
        tree.extras(search, state)
        build = tree.force(search, state.build, [node]) if node is not None else None
        forced = search.state(build) if build else state
        if forced is state or forced.score <= 0:
            return state
        kept = self._with(search, nodes=frozenset({node}))
        if node in data.more_points or node in data.leaping or node in data.attribute_openers.values() or data.locked(frozenset()) - data.locked(frozenset({node})):
            forced = tree.rebuild(kept, forced, 0.35)       # it changes what the rest of the tree can be
        forced = max(forced, tree.ascend(kept, forced), key=lambda s: s.score)
        if better(forced, state):
            return forced
        return self.repair(kept, self.gear_together(kept, forced))

    def force_buff(self, search: Search, state: State) -> State:
        names = buffs.offered(search, state.build)
        name = self._next("buff", self.rng.sample(names, len(names)))
        if name is None:
            return state
        new = buffs.group(search, name)
        ideas = [state.build.with_buffs(state.build.buffs + (new,)), buffs.with_only(state.build, (), (new,))]
        forced = max(search.states(ideas), key=lambda s: s.score)
        return self._forced(search, forced.build, state, search.data.skills[name].text,
                            skills=frozenset({name}))

    @staticmethod
    def minions(search: Search, state: State) -> State:
        """Numbers, new kinds and their supports. A kind without supports looks weak."""
        now = army.optimise(search, supports.for_minions(search, state, quick=False))
        return army.optimise(search, supports.for_minions(search, now))

    def other_monster(self, search: Search, state: State) -> State:
        main = state.build.main
        kinds = search.shortlist("monster", [k for k in self.kinds if k != (main.monster, main.part)], 12, 6)
        ideas = [state.build.with_main(replace(main, monster=kind, part=part)) for kind, part in kinds]
        rated = sorted(zip(search.states(ideas), kinds), key=lambda r: -r[0].score)
        search.remember("monster", [kind for _, kind in rated])
        best = rated[0][0]
        if best.score <= 0:
            return state
        return best if better(best, state) else self.repair(search, best)

    def other_source(self, search: Search, state: State) -> State:
        """Trigger the main skill with something else, and fit the rest to it."""
        build = state.build
        if build.source is None:                # the player uses it by now
            return state
        names = [s for s in self.data.sources(build) if s != build.source.skill]
        name = self._next("source", self.rng.sample(names, len(names)))
        if name is None:
            return state
        ideas = [with_source(build, name, kept) for kept in ((), build.source.supports)]
        now = max(search.states(ideas), key=lambda s: s.score)
        if now.score <= 0:                      # it may need another weapon
            plain = [gear.place(search, i, "Weapon 1", self.data.plain(b.name, build.level))
                     for i in ideas[:1] for b in self.data.bases_for("Weapon 1", i, search.evaluate.goal)]
            now = max([now, *search.states(plain)], key=lambda s: s.score)
        if now.score <= 0:
            return state
        return self.repair(search, supports.for_source(search, now, quick=False))

    def _uses(self, skill: str, level: int = 100) -> list[str]:
        """The gems that can use this skill for the player."""
        if skill not in self.data.skills or self.data.skills[skill].inside:
            return []
        return sorted({p.trigger for p in self.data.plans_for(skill, level) if p.trigger})

    def other_use(self, search: Search, state: State) -> State:
        """A trigger is where a search started, not a duty: the player can use the skill
        as well, or another gem. What was made for one way often helps the other too."""
        build = state.build
        kinds = [k for k in ["", *self._uses(build.main.skill, build.level)] if k != build.main.trigger]
        kind = self._next("use", kinds)
        if kind is None:
            return state
        plain = build.with_main(replace(build.main, trigger=kind)).with_buffs(g for g in build.buffs if g.role != "source")
        ideas = [plain]
        if kind and Plan("", trigger=kind).needs_source:
            ideas = [with_source(plain, name) for name in self.data.sources(plain)]
        now = max(search.states(ideas), key=lambda s: s.score, default=state)
        if now.score > 0:
            now = supports.for_source(search, supports.optimise(search, now, quick=True))
        if now.score < FAR_OFF * state.score or now.score <= 0:     # to fit everything else to it costs a lot
            return state
        return now if better(now, state) else self.repair(search, now)

    def pair(self, search: Search, state: State) -> State:
        """Some uniques only pay off with one passive of the ascendancy, and the other way
        round. So look at every two of them together, and force in those that are worth
        more than both alone."""
        data, build = search.data, state.build
        nodes = [n for n in data.tree.nodes.values() if n.kind == "notable" and n.id not in build.nodes
                 and n.ascendancy and n.ascendancy == data.world(build.ascendancy)]
        if not nodes:
            return state
        if "pairs" not in search.memo:
            search.memo["pairs"] = self._pairs(search, state, nodes)
        there, left = {n.id for n in nodes}, search.memo["pairs"]
        choice = next((p for p in left if p[2] in there and p[0] not in search.locks.slots), None)
        if choice is None:
            return state
        left.remove(choice)             # each gets one chance, there are other moves
        where, item, node = choice
        forced = tree.force(search, gear.place(search, build, where, item), [node])
        if forced is None:
            return state
        text = " ".join([data.uniques[item.unique].text or item.unique, *data.tree.nodes[node].stats])
        return self._forced(search, forced, state, text, nodes=frozenset({node}), slots=frozenset({where}))

    @staticmethod
    def _pairs(search: Search, state: State, nodes) -> list[tuple]:
        data, build = search.data, state.build
        worn = {i.unique for _, i in build.all_items()}
        items = [(where, i) for where in gear.places(search, build) if not isinstance(where, int)
                 for i in data.uniques_for(where, build, search.evaluate.goal) if i.unique not in worn]

        def looks(build: Build) -> list[Build]:
            return [tree.with_path(search, build, (n.id,))[0] for n in nodes]

        alone = [gain(s, state) for s in search.states(looks(build))]
        found = []
        for where, item in items:
            base = gear.place(search, build, where, item)
            first, *both = search.states([base, *looks(base)])
            for node, one, two in zip(nodes, alone, both):
                extra = gain(two, state) - max(gain(first, state), -9.0) - max(one, -9.0) if two.score > 0 else 0.0
                if extra > PAIR:
                    found.append((extra + gain(two, state), where, item.unique, node.id, item))
        found.sort(key=lambda f: (-f[0], *f[1:4]))
        return [(where, item, node) for _, where, _, node, item in found[:12]]

    def buff_for_support(self, search: Search, state: State) -> State:
        """Some supports help the whole character as long as any aura is on."""
        names = [n for n in buffs.offered(search, state.build) if search.data.skills[n].spirit]
        name = self._next("buff for its support", self.rng.sample(names, len(names)))
        if name is None:
            return state
        new = buffs.group(search, name)
        ideas = [state.build.with_buffs(state.build.buffs + (new,)), buffs.with_only(state.build, (), (new,))]
        for forced in sorted(search.states(ideas), key=lambda s: -s.score):
            if forced.score > 0:
                return supports.for_buffs(search, forced, name)
        return state

    def radius_jewel(self, search: Search, state: State) -> State:
        """Worth most in a socket with many passives around it."""
        sockets = [n for n in sorted(state.build.nodes) if search.data.tree.nodes[n].kind == "socket"]
        return gear.with_radius(search, state, self.rng.choice(sockets)) if sockets else state

    def free_passives(self, search: Search, state: State) -> State:
        """Some jewels allow passives without a path to them. That pays where several good ones lie together."""
        data, build = search.data, state.build
        jewels = [(node, item, data.freed(build.with_jewel(node, item)) - build.nodes) for node, item in gear.freeing(search, build)]
        nodes = data.tree.nodes
        big = sorted({n for *_, free in jewels for n in free if nodes[n].kind in ("notable", "keystone")})
        if not big:
            return state
        value = {n: gain(s, state) for n, s in zip(big, search.states([build.with_nodes(build.nodes | {n}) for n in big]))}

        def promise(free) -> float:
            return sum(sorted((max(0.0, value.get(n, 0.0)) for n in free), reverse=True)[:6])

        ranked = sorted(jewels, key=lambda j: (-promise(j[2]), j[0], j[1].choices))[:8]
        choice = self._next("freeing", [(node, item) for node, item, _ in ranked])
        node, item = choice
        now = search.state(gear.place(search, build, node, item))
        if now.score <= 0:
            return state
        worth = search.memo.setdefault("worth", {})
        worth.update((n, value[n]) for n in data.freed(now.build) if value.get(n, 0) > 0)
        kept = self._with(search, nodes=frozenset({node}), slots=frozenset({node}))
        return self.repair(kept, tree.rebuild(kept, now, 0.2))

    def force_plan(self, search: Search, state: State) -> State:
        plan = self._next("plan", [p for p in search.data.plans_for(state.build.main.skill, state.build.level) if p.keystones or p.buffs])
        if plan is None:
            return state
        nodes = needed(search.data, plan, state.build.ascendancy)
        if len(nodes) < len(plan.keystones):
            return state
        build = tree.force(search, state.build, nodes) if nodes else state.build
        if build is None:
            return state
        have = {g.skill for g in build.groups}
        rest = [g.skill for g in loose(build) if g.skill not in plan.buffs]
        wanted = [buffs.group(search, b) for b in plan.buffs if b not in have]
        ideas = [buffs.with_only(build, {*plan.buffs, *rest[:n]}, wanted) for n in range(len(rest) + 1)]
        forced = max(search.states(ideas), key=lambda s: s.score)
        return self._forced(search, forced.build, state, "", nodes=frozenset(nodes),
                            skills=frozenset(plan.buffs))

    def _forced(self, search: Search, build: Build, state: State, hint: str, **locks) -> State:
        forced = search.state(build)
        if forced.score <= 0:
            return state
        return self.repair(self._with(search, **locks), forced, hint)


def with_source(build: Build, skill: str, supported=()) -> Build:
    """The player triggers the main skill with this one."""
    rest = tuple(g for g in build.buffs if g.role != "source")
    return build.with_buffs((Group(skill, tuple(supported), role="source"), *rest))


def describe(state: State) -> str:
    v = state.verdict
    return f"{v.dps:,.0f} DPS, {v.ehp:,.0f} EHP, score {v.score:,.0f}"
