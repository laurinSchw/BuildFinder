"""The best skill for a class, for a player who has none in mind.

There are more than 240 skills. A search for each of them would take days, so they are screened:

1. Every skill gets the same short look: a fitting weapon and the supports that help it most. All of them wear
   the same clothes, made once, so what counts is what the skill itself can do.
2. The better ones get more: passives, auras, gear of their own. After every look only the best go on, and those
   that are left get several times as much work.
3. The winner gets the ordinary search, exactly as if somebody had asked for it by name.

Skills of one kind learn from each other. What was useless for ten bow skills is not measured again for the eleventh,
and a skill may try on everything that was made for another one. That is why a look can be this short.
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field, replace

from ..evaluator import Evaluator
from ..gamedata import GameData, Plan
from ..model import SLOTS
from . import buffs, gear, supports, tree
from .core import Locks, Search, State, Stop, better, gain
from .finder import Arm, Effort, Finder, Result, describe
from .home import loose

FREE = Plan("free")
HANDS = ("Weapon 1", "Weapon 2")
ELEMENTS = frozenset({"fire", "cold", "lightning", "physical", "chaos"})
ROW = re.compile(r" (I|II|III|IV|V)$")          # supports that come in a weaker and a stronger version
TRIES = 3               # supports or auras that are measured for each free place, the most promising first
DULL = 0.03             # what brought less than that for every skill of a kind is not measured for the next one
LENDERS = 5             # so many others of its kind a skill may try on everything from
CLOSE = 0.5             # of the winner's score: a runner-up with more than that gets a real search too, if there is effort for it
FIRST = 250             # builds the first look takes for one skill, about
LOOKS = ((60, 0), (20, 600), (6, 1500), (1, 3000))         # so many go on after a look, and the builds one skill gets in it


@dataclass
class Kin:
    """What skills that work with the same weapons have found out."""

    hands: list[tuple] = field(default_factory=list)            # finished weapons, with what the other hand holds
    memos: dict[str, dict] = field(default_factory=dict)        # shortlists, for each kind of damage its own


@dataclass
class Candidate:
    """One skill on its way through the looks."""

    skill: str
    ascendancies: list[str]         # those that can have it
    finder: Finder
    kin: Kin
    arm: Arm | None = None          # None: it does nothing that counts
    looks: int = 0
    measured: int = 0               # builds that were spent on it

    @property
    def score(self) -> float:
        return self.arm.state.score if self.arm else 0.0


def everyones(data: GameData, skill: str) -> bool:
    """What every weapon of a kind can do by itself is no skill that somebody picks."""
    info = data.skills[skill]
    kinds = {data.bases[g].weapon for g in info.granted_by if g in data.bases and data.bases[g].weapon}
    return any(all(b.name in info.granted_by for b in data.bases.values() if b.weapon == kind and b.craftable) for kind in kinds)


def offered(data: GameData, ascendancies, level: int) -> dict[str, list[str]]:
    """Skill -> those of the classes that can have it."""
    found = {}
    for name, skill in sorted(data.skills.items()):
        if not skill.shown or skill.buff or skill.level_req > level or everyones(data, name):
            continue
        places = {data.tree.nodes[n].ascendancy for n, _ in skill.granted_at} if not skill.granted_by else {""}
        can = [a for a in ascendancies if not places or "" in places or data.world(a) in places]
        if can:
            found[name] = can
    return found


class _OnlyDamage(Search):
    """In the first look nobody has passives yet. What is missing in attributes and effective HP says nothing about the skill."""

    def states(self, builds) -> list[State]:
        return [replace(s, worth=s.verdict.dps if s.verdict.valid else 0.0) for s in super().states(builds)]


class Screening:
    def __init__(self, data: GameData, evaluate: Evaluator, level: int, ascendancies, *, effort: Effort | None = None,
                 seed: int = 0, log=None, stopped=None, only=None, looks=None):
        self.data, self.evaluate, self.level = data, evaluate, level
        self.stopped, self.log, self.looks = stopped, log or (lambda text: None), looks or LOOKS
        self.rng = random.Random(seed)
        self.complete = True
        self.suit: tuple = ()
        kin: dict = {}
        self.candidates = []
        for name, can in offered(data, sorted(ascendancies), level).items():
            if only is None or name in only:
                finder = Finder(data, evaluate, name, level, ascendancies=can, effort=effort, seed=seed, stopped=stopped)
                info = data.skills[name]
                family = kin.setdefault("minion" if info.minion else info.weapons, Kin())
                self.candidates.append(Candidate(name, can, finder, family))

    def run(self) -> list[Candidate]:
        """All skills, the strongest first. Those that got further come before those that were left behind."""
        running = self.candidates
        try:
            for number, (most, builds) in enumerate(self.looks, 1):
                for place, one in enumerate(running, 1):
                    self._look(one, number, builds)
                    if one.arm:
                        self.log(f"round {number} of {len(self.looks)}, skill {place} of {len(running)}  {one.skill}: {describe(one.arm.state)}")
                running = sorted((c for c in running if c.score > 0), key=lambda c: -c.score)[:most]
        except Stop:
            self.complete = False
        return sorted(self.candidates, key=lambda c: (-c.looks, -c.score))

    def _look(self, one: Candidate, number: int, builds: int) -> None:
        before = self.evaluate.measured
        if number == 1:
            self._first(one)
        else:
            one.arm.state = self._borrowed(one, one.finder.search.state(one.arm.state.build))
            steps = {2: self._second, 3: self._third}.get(number)
            if steps:
                one.arm.state = one.finder._within(one.finder._for(one.arm, builds), one.arm.state, steps)
            else:
                one.finder.improve(one.arm, builds)
        one.looks = number
        one.measured += self.evaluate.measured - before

    # -- the first look --------------------------------------------------------
    def _first(self, one: Candidate) -> None:
        """A weapon and supports. Everything else is the same for all skills."""
        made = one.finder.start(one.ascendancies[0], FREE)
        if made is None:
            return
        build, locks = made
        info = self.data.skills[one.skill]
        memo = one.kin.memos.setdefault(" ".join(sorted(ELEMENTS & info.tags)), {})
        arm = Arm(one.ascendancies[0], FREE, None, locks, memo)
        search = _OnlyDamage(self.data, self.evaluate, self.rng, stopped=self.stopped, locks=locks, memo=memo)
        for slot, item in self.suit:
            build = build.with_item(slot, item)
        state = self._armed(one, search, build)
        if state.score <= 0:
            return
        if not self.suit:
            self.suit = self._tailored(one, state)
            return self._first(one)
        arm.state = self._supported(search, state)
        one.arm = arm

    def _tailored(self, one: Candidate, state: State) -> tuple:
        """Clothes for everybody, made to keep somebody alive and not for one skill."""
        aim = Evaluator(self.evaluate.engines, replace(self.evaluate.goal, weight=1.0))
        try:
            search = Search(self.data, aim, self.rng, stopped=self.stopped)
            now = search.state(state.build)
            for slot in self.data.slots(now.build):
                if slot not in HANDS and slot != self.data.skills[one.skill].granted_slot:
                    now = gear.craft(search, now, slot)
        finally:
            aim.release()
            self.evaluate.measured += aim.measured
        return tuple((slot, item) for slot, item in now.build.items if slot not in HANDS and item != state.build.item(slot))

    def _armed(self, one: Candidate, search: Search, build) -> State:
        """With the best weapon that somebody of its kind has, or with the first one of them."""
        info, main = self.data.skills[one.skill], build.main
        own = info.monsters or info.granted_slot
        if one.kin.hands and not own:
            state = search.state(build)
            state = search.best(state, [self._holding(search, build.with_main(replace(main, part=part)), pair)
                                        for part in info.usable for pair in one.kin.hands])
            if state.score > 0:
                weapon = state.build.item("Weapon 1")
                return gear.craft(search, state, "Weapon 1", {weapon.base}) if weapon else state
        state = one.finder._armed(search, build)
        if state.score <= 0 or info.granted_slot in HANDS:
            return state
        starts = [state] + [start for _, start in gear.weapon_kinds(search, state)[:2]]
        made = [self._forged(search, start) for start in starts]
        if not own:
            one.kin.hands += [tuple(s.build.item(slot) for slot in HANDS) for s in made]
        return max(made, key=lambda s: s.score)

    @staticmethod
    def _holding(search: Search, build, pair):
        for slot, item in zip(HANDS, pair):
            build = gear.place(search, build, slot, item)
        return build

    @staticmethod
    def _forged(search: Search, state: State) -> State:
        weapon = state.build.item("Weapon 1")
        if weapon:
            state = gear.craft(search, state, "Weapon 1", {weapon.base})
        return gear.craft(search, state, "Weapon 2")

    def _supported(self, search: Search, state: State) -> State:
        """Every support alone, then the best ones together. Much cheaper than trying all pairs, and close enough to compare skills."""
        build = state.build
        names = supports.offered(search, build, 0)
        rows = {}
        for name in names:                          # of weaker and stronger versions only the strongest
            row = ROW.sub("", name)
            if row not in rows or len(name) >= len(rows[row]):
                rows[row] = name
        return self._together(search, state, sorted(rows.values()), lambda now, name: (
            now.build.with_main(now.build.main.with_supports((*now.build.main.supports, name)))
            if supports.allowed(search, now.build, 0, (*now.build.main.supports, name)) else None))

    def _together(self, search: Search, state: State, names, add) -> State:
        """Add what brings most, one after the other."""
        known = search.memo.setdefault("gains", {})
        names = [n for n in names if known.get(n, 1) > DULL]
        ideas = [(n, b) for n in names if (b := add(state, n)) is not None]
        rated = [(gain(new, state), name) for new, (name, _) in zip(search.states([b for _, b in ideas]), ideas)]
        for value, name in rated:
            known[name] = max(value, known.get(name, value))
        left = [name for value, name in sorted(rated, key=lambda r: (-r[0], r[1])) if value > 0]
        while left:
            ideas = []
            for name in left:
                build = add(state, name)
                if build is not None:
                    ideas.append((name, build))
                if len(ideas) == TRIES:
                    break
            new = search.best(state, [b for _, b in ideas])
            if new is state:
                break
            left.remove(next(name for name, b in ideas if search.data.fitting(b) == new.build))
            state = new
        return state

    # -- the looks after it ----------------------------------------------------
    def _borrowed(self, one: Candidate, state: State) -> State:
        """What others of its kind wear, know and have on."""
        search = one.finder._for(one.arm, 10 ** 9)
        others = [c for c in self.candidates if c.kin is one.kin and c is not one and c.score > 0 and c.arm.ascendancy == one.arm.ascendancy]
        others.sort(key=lambda c: (-c.looks, -c.score))
        giver, ideas = self.data.skills[one.skill].granted_slot, []
        for other in others[:LENDERS]:
            theirs, mine = other.arm.state.build, state.build
            dressed = mine
            for slot in SLOTS:
                if slot != giver and not (slot in HANDS and giver in HANDS):
                    dressed = dressed.with_item(slot, theirs.item(slot))
            trees = [mine, dressed]
            if one.arm.locks.nodes <= theirs.nodes:
                trees += [replace(b, nodes=theirs.nodes, attributes=theirs.attributes, options=theirs.options, jewels=theirs.jewels)
                          for b in (mine, dressed)]
            lent = [g for g in loose(theirs) if g.skill != one.skill]
            ideas += [b for t in trees for b in (t, t.with_buffs(lent)) if b != mine]
        return search.best(state, [b for b in ideas if tree.legal(search, self.data.fitting(b))])

    def _taught(self, search: Search, state: State) -> State:
        """The first passive with a free attribute gets the one that is needed, those after it follow its example."""
        build, nodes = state.build, self.data.tree.nodes
        if build.attributes:
            return state
        ways = [p for n, p in tree._paths(search, build, False, tree.REACH).items() if nodes[n].kind == "attribute"]
        if not ways:
            return state
        way, ideas = min(ways, key=lambda p: (len(p), p)), []
        for attribute in ("Strength", "Dexterity", "Intelligence"):
            new = build.with_nodes(build.nodes | set(way))
            for node in way:
                if nodes[node].kind == "attribute":
                    new = new.with_choice("attributes", node, attribute)
            ideas.append(new)
        return max(search.states(ideas), key=lambda s: s.score)

    def _second(self, search: Search, state: State) -> State:
        """Auras, passives and then the supports again."""
        state = self._taught(search, state)
        state = self._together(search, state, buffs.offered(search, state.build), lambda now, name: (
            now.build.with_buffs((*now.build.buffs, buffs.group(search, name)))
            if len(loose(now.build)) < buffs.MAX_BUFFS else None))
        state = tree.fix_attributes(search, tree.grow(search, state))
        bare = search.state(state.build.with_main(state.build.main.with_supports(())))
        return max(state, self._supported(search, bare), key=lambda s: s.score)

    def _third(self, search: Search, state: State) -> State:
        state = tree.ascend(search, state)
        for where in gear.places(search, state.build):
            if not isinstance(where, int) or where in state.build.nodes:
                state = gear.fit(search, state, where)
        return tree.grow(search, state)


@dataclass(frozen=True)
class Place:
    """One line of the ranking, as the skill stood when it got its last look."""

    skill: str
    ascendancy: str
    dps: float
    ehp: float
    score: float
    measured: int                   # builds that were spent on it
    looks: int
    searched: bool = False          # it got a search of its own after that


def work(count: int, looks=None) -> list[int]:
    """About how many builds all skills together get in each look."""
    found = []
    for most, builds in looks or LOOKS:
        found.append(count * (builds or FIRST))
        count = min(count, most)
    return found


def search(data: GameData, evaluate: Evaluator, level: int, *, ascendancies, effort: Effort, seed: int = 0, log=None,
           stopped=None, keep=None, looks=None) -> tuple[Result, list[Place]]:
    """The best build of the best skill, and how the others did. The search at the end measures with an evaluator
    that has seen nothing yet, so it ends like one for the same skill by name."""
    if not ascendancies:
        raise ValueError("please pick the class that you want the best skill for")
    say = log or (lambda text: None)
    scout = Evaluator(evaluate.engines, evaluate.goal)
    try:
        screening = Screening(data, scout, level, ascendancies, effort=effort, seed=seed, log=log, stopped=stopped, looks=looks)
        ranked = [c for c in screening.run() if c.score > 0]
    finally:
        scout.release()
    if not ranked:
        raise ValueError("the search was stopped before anything was found" if not screening.complete else "no skill deals damage that counts")
    first = ranked[0]
    close = [c for c in ranked[:effort.finalists] if c.score >= CLOSE * first.score] if screening.complete else []
    found: list[Result] = []
    try:
        for number, one in enumerate(close, 1):
            say(f"search {number} of {len(close)}: {one.skill}")
            found.append(Finder(data, evaluate, one.skill, level, ascendancies=one.ascendancies, effort=effort, seed=seed, log=log,
                                stopped=stopped, keep=keep).run())
    except Stop:
        pass                        # stopped before this one had anything
    if found:
        best = max(found, key=lambda r: r.best.score)
    else:
        best = Result(State(first.arm.state.build, first.arm.state.verdict), [first.arm])
    best.measured, best.complete = scout.measured + evaluate.measured, bool(close) and len(found) == len(close) and all(r.complete for r in found)
    return best, _places(ranked, {one.skill for one in close[:len(found)]})


def _places(ranked, searched=()) -> list[Place]:
    found = []
    for one in ranked:
        v = one.arm.state.verdict
        found.append(Place(one.skill, one.arm.ascendancy, v.dps, v.ehp, v.score, one.measured, one.looks, one.skill in searched))
    return found
