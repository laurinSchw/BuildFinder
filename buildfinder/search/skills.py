"""The best skill for a class, for a player who has none in mind.

There are more than 240 skills, and a search for each of them would take days. So they are compared first:

1. Every skill gets the same short look: the best weapon for it and the supports that help it most. Only damage counts.
   All of them wear the same kind of clothes, made for nobody, so what is compared is what the skill itself can do.
2. Of the skills that use the same weapons the strongest one is a pioneer, and if many of them deal the same kind of
   damage the strongest of those, too. Pioneers get auras and passives.
3. Every skill tries on what the pioneers have. Many skills are weak alone and strong in a finished build, like those
   that live from poison. That is why nobody is sent home before this.
4. The better ones get auras and passives of their own, the best of these also an ascendancy and gear, and the best
   of those the same moves as in every other search. After each round fewer are left, and they get more work.
5. The winner gets the ordinary search, exactly as if somebody had asked for it by name.

Skills that use the same weapons learn from each other: what was useless for ten bow skills is not measured again for the
eleventh, unless it deals another kind of damage.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field, replace

from ..evaluator import Evaluator
from ..gamedata import GameData, Plan
from ..model import SLOTS
from ..realism import defence_factor
from . import buffs, gear, supports, tree
from .core import Search, State, Stop, better, gain
from .finder import Arm, Effort, Finder, Result, describe
from .home import loose

FREE = Plan("free")
HANDS = ("Weapon 1", "Weapon 2")
ELEMENTS = frozenset({"fire", "cold", "lightning", "physical", "chaos"})
ATTRIBUTES = ("dexterity", "intelligence", "strength")      # as tags of a skill, they say what its gem needs
VERSIONS = ("I", "II", "III", "IV", "V")        # of a support, the last one is the strongest
TRIES = 3               # supports or auras that are measured for each free place, the most promising first
DULL = 0.1              # what brought less than that for every similar skill is not measured for the next one
MANY = 4                # so many skills with the same weapons and the same kind of damage have a pioneer of their own
LENDERS = 6             # so many pioneers a skill tries the passives and clothes of
CLOSE = 0.5             # of the winner's score: a runner-up with more than that gets a search too, if there is effort for it
HALF_DONE = 0.5         # of the effective HP that was asked for. Nobody has all of it so early, and who has less is not a worse skill
FIRST, TRYING, KINDS = 240, 16, 33      # about: builds for one skill in round 1 and in round 3, and how many pioneers there are
WHERE = ("Weapon 1", "Weapon 2", "Amulet", "Ring 1", "Ring 2", "Gloves", "Belt", "Helmet", "Body Armour", "Boots")     # damage first
PLENTY = 10 ** 9


@dataclass(frozen=True)
class Looks:
    """How much work the comparison is."""

    pioneer: int = 1000                         # builds for each pioneer
    follower: tuple[int, int] = (60, 500)       # so many go on after that, and the builds each of them gets
    gear: tuple[int, int] = (12, 2500)
    moves: tuple[int, int] = (3, 3000)
    rounds = 6

    def work(self, count: int) -> list[int]:
        """About how many builds all skills together get in each round."""
        return [count * FIRST, min(count, KINDS) * self.pioneer, count * TRYING,
                *(min(count, most) * builds for most, builds in (self.follower, self.gear, self.moves))]


LOOKS = Looks()


@dataclass
class Kin:
    """What skills that work with the same weapons have found out."""

    hands: list[tuple] = field(default_factory=list)            # finished weapons, with what the other hand holds
    made_for: set[str] = field(default_factory=set)             # kinds of damage that one of them was made for
    memos: dict[str, dict] = field(default_factory=dict)        # shortlists, for each kind of damage its own


@dataclass
class Candidate:
    """One skill on its way through the rounds."""

    skill: str
    ascendancies: list[str]         # those that can have it
    finder: Finder
    kin: Kin
    kind: str                       # of damage
    arm: Arm | None = None          # None: it does nothing that counts
    looks: int = 0                  # the last round it was in
    measured: int = 0               # builds that were spent on it

    @property
    def score(self) -> float:
        return self.arm.state.score if self.arm else 0.0


class _OnlyDamage(Search):
    """In the first round nobody has passives yet. What is missing in attributes and effective HP says nothing about the skill."""

    def states(self, builds) -> list[State]:
        return [replace(s, worth=s.verdict.dps if s.verdict.valid else 0.0) for s in super().states(builds)]


class _OnlyDefence(Search):
    """For the clothes that everybody gets. Affixes for spells would be unfair to those who swing an axe."""

    def states(self, builds) -> list[State]:
        return [replace(s, worth=defence_factor(s.verdict.facts, self.evaluate.goal) * s.verdict.ehp if s.verdict.valid else 0.0)
                for s in super().states(builds)]


def everyones(data: GameData, skill: str) -> bool:
    """What every weapon of a kind can do by itself is no skill that somebody picks."""
    info = data.skills[skill]
    kinds = {data.bases[g].weapon for g in info.granted_by if g in data.bases and data.bases[g].weapon}
    return any(all(b.name in info.granted_by for b in data.bases.values() if b.weapon == kind and b.craftable and not b.forged_from) for kind in kinds)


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


class Screening:
    def __init__(self, data: GameData, evaluate: Evaluator, level: int, ascendancies, *, effort: Effort | None = None,
                 seed: int = 0, log=None, stopped=None, only=None, looks: Looks | None = None):
        self.data, self.evaluate = data, evaluate
        self.stopped, self.log, self.looks = stopped, log or (lambda text: None), looks or LOOKS
        self.rng = random.Random(seed)
        self.complete = True
        self.suits: dict[str, tuple] = {}           # one for each attribute that gems can need
        kin: dict = {}
        self.candidates = []
        for name, can in offered(data, sorted(ascendancies), level).items():
            if only is None or name in only:
                finder = Finder(data, evaluate, name, level, ascendancies=can, effort=effort, seed=seed, stopped=stopped)
                info = data.skills[name]
                family = kin.setdefault("minion" if info.minion else info.weapons, Kin())
                self.candidates.append(Candidate(name, can, finder, family, " ".join(sorted(ELEMENTS & info.tags))))

    def run(self) -> list[Candidate]:
        """All skills, the strongest first. Those that got further come before those that were left behind."""
        try:
            self._round(1, self.candidates, self._first)
            there = [c for c in self.candidates if c.arm]
            pioneers = self._pioneers(there)
            self._round(2, pioneers, lambda one: self._worked(one, self.looks.pioneer, self._lead))
            self._round(3, there, lambda one: self._follow(one, pioneers))
            there = self._best(there, self.looks.follower[0])
            self._round(4, there, lambda one: self._worked(one, self.looks.follower[1], self._lead) if one not in pioneers else None)
            there = self._best(there, self.looks.gear[0])
            self._round(5, there, lambda one: self._worked(one, self.looks.gear[1], self._own))
            there = self._best(there, self.looks.moves[0])
            self._round(6, there, lambda one: one.finder.improve(one.arm, self.looks.moves[1]))
        except Stop:
            self.complete = False
        return sorted(self.candidates, key=lambda c: (-c.looks, -c.score))

    def _round(self, number: int, there: list[Candidate], look) -> None:
        for place, one in enumerate(there, 1):
            before = self.evaluate.measured
            look(one)
            one.looks = number
            one.measured += self.evaluate.measured - before
            if one.arm:
                one.arm.ascendancy = one.arm.state.build.ascendancy
                self.log(f"round {number} of {self.looks.rounds}, skill {place} of {len(there)}  {one.skill}: {describe(one.arm.state)}")

    @staticmethod
    def _best(there: list[Candidate], most: int) -> list[Candidate]:
        return sorted(there, key=lambda c: -c.score)[:most]

    @staticmethod
    def _pioneers(there: list[Candidate]) -> list[Candidate]:
        found: dict[str, Candidate] = {}
        ranked = sorted(there, key=lambda c: -c.score)
        for one in ranked:
            same = [c for c in ranked if c.kin is one.kin]
            alike = [c for c in same if c.kind == one.kind]
            if one is same[0] or len(alike) >= MANY and one is alike[0]:
                found[one.skill] = one
        return list(found.values())

    @staticmethod
    def _worked(one: Candidate, builds: int, step) -> None:
        search = one.finder._for(one.arm, builds)
        one.arm.state = one.finder._within(search, one.arm.state, lambda s, state: step(one, s, state))

    # -- round 1 -----------------------------------------------------------------
    def _first(self, one: Candidate) -> None:
        """A weapon and supports. Everything else is the same for all skills."""
        made = one.finder.start(one.ascendancies[0], FREE)
        if made is None:
            return
        build, locks = made
        attribute = next((a for a in ATTRIBUTES if a in self.data.skills[one.skill].tags), "")
        memo = one.kin.memos.setdefault(one.kind, {})
        search = _OnlyDamage(self.data, self.evaluate, self.rng, stopped=self.stopped, locks=locks, memo=memo)
        state = self._armed(one, search, build)
        if state.score <= 0:
            return
        if attribute not in self.suits and (attribute or not self.suits):
            self.suits[attribute] = self._tailored(one, state)
        worn = one.finder.search.states([self._dressed(one, state.build, suit) for suit in self.suits.values()])
        state = search.state(max(worn, key=lambda s: s.score).build)
        one.arm = Arm(one.ascendancies[0], FREE, self._supported(search, state), locks, memo)

    def _dressed(self, one: Candidate, build, items):
        """In these clothes, but the item that brings the skill stays."""
        giver = self.data.skills[one.skill].granted_slot
        for slot, item in items:
            if slot != giver:
                build = build.with_item(slot, item)
        return build

    def _tailored(self, one: Candidate, state: State) -> tuple:
        """Clothes for everybody, made to keep somebody alive and not for one skill. Without runes: some bring
        resistances and lower their maximum, and nobody gets rid of those again."""
        giver = self.data.skills[one.skill].granted_slot
        search = _OnlyDefence(self.data, self.evaluate, self.rng, stopped=self.stopped)
        now = search.state(state.build)
        for _ in range(2):                      # what one item lacks another one can have
            for slot in SLOTS:
                if slot not in HANDS and slot != giver:
                    now = self._crafted(search, now, slot)
                    if item := now.build.item(slot):
                        now = search.state(now.build.with_item(slot, replace(item, runes=())))
        return tuple((slot, item) for slot, item in now.build.items if slot not in HANDS and slot != giver)

    @staticmethod
    def _crafted(search: Search, state: State, slot: str) -> State:
        """Affixes only for the base that is best without any. ``gear.craft`` tries three, which is three times the work."""
        bases = [b for b in search.data.bases_for(slot, state.build, search.evaluate.goal)]
        plain = search.states([gear.place(search, state.build, slot, search.data.plain(b.name, state.build.level)) for b in bases])
        best = max(zip(plain, bases), key=lambda r: (r[0].score, r[1].name), default=None)
        return gear.craft(search, state, slot, {best[1].name}) if best else state

    def _armed(self, one: Candidate, search: Search, build) -> State:
        """With the best weapon that somebody of its kind has. The first one of them, and the first with another kind of
        damage, get one of their own."""
        info, main, kin = self.data.skills[one.skill], build.main, one.kin
        own = bool(info.monsters or info.granted_slot)
        if kin.hands and not own:
            state = search.best(search.state(build), [self._holding(search, build.with_main(replace(main, part=part)), pair)
                                                      for part in info.usable for pair in kin.hands])
            if state.score > 0:
                if one.kind not in kin.made_for and state.build.item("Weapon 1"):
                    kin.made_for.add(one.kind)
                    state = gear.craft(search, state, "Weapon 1", {state.build.item("Weapon 1").base})
                    kin.hands.append(self._hands(state))
                return state
        state = one.finder._armed(search, build)
        if state.score <= 0 or info.granted_slot in HANDS:
            return state
        made = []
        for start in [state] + [start for _, start in gear.weapon_kinds(search, state)[:2]]:
            if start.build.item("Weapon 1"):
                start = gear.craft(search, start, "Weapon 1", {start.build.item("Weapon 1").base})
            made.append(self._crafted(search, start, "Weapon 2"))
        if not own:
            kin.hands += [self._hands(s) for s in made]
            kin.made_for.add(one.kind)
        return max(made, key=lambda s: s.score)

    @staticmethod
    def _hands(state: State) -> tuple:
        return tuple(state.build.item(slot) for slot in HANDS)

    @staticmethod
    def _holding(search: Search, build, pair):
        for slot, item in zip(HANDS, pair):
            build = gear.place(search, build, slot, item)
        return build

    def _supported(self, search: Search, state: State) -> State:
        """Every support alone, then the best ones together. That misses pairs, but it is much cheaper than looking for
        them, and close enough to compare skills."""
        rows: dict[str, tuple[int, str]] = {}
        for name in supports.offered(search, state.build, 0):
            row, _, version = name.rpartition(" ")
            strength, row = (VERSIONS.index(version), row) if version in VERSIONS else (0, name)
            rows[row] = max(rows.get(row, (-1, "")), (strength, name))

        def add(build, name):
            have = (*build.main.supports, name)
            return build.with_main(build.main.with_supports(have)) if supports.allowed(search, build, 0, have) else None

        return self._together(search, state, sorted(name for _, name in rows.values()), add)

    @staticmethod
    def _together(search: Search, state: State, names, add) -> State:
        """Add what brings most, one after the other."""
        known = search.memo.setdefault("gains", {})
        ideas = [(n, b) for n in names if known.get(n, 1) > DULL and (b := add(state.build, n)) is not None]
        rated = [(gain(new, state), name) for new, (name, _) in zip(search.states([b for _, b in ideas]), ideas)]
        known.update((name, max(value, known.get(name, value))) for value, name in rated)
        left = [name for value, name in sorted(rated, key=lambda r: (-r[0], r[1])) if value > 0]
        while left:
            ideas = [(n, b) for n in left if (b := add(state.build, n)) is not None][:TRIES]
            new = max(zip(search.states([b for _, b in ideas]), ideas), key=lambda r: r[0].score, default=None)
            if new is None or not better(new[0], state):
                return state
            state = new[0]
            left.remove(new[1][0])
        return state

    # -- rounds 2 to 4 ---------------------------------------------------------------
    def _lead(self, one: Candidate, search: Search, state: State) -> State:
        """Auras and passives, and the supports that go with them. For a pioneer from nothing, for the others from what
        they took over."""
        search.memo.setdefault("jewel", None)       # to make one is as much work as all the auras
        state = self._taught(search, search.state(state.build))
        state = self._helped(search, state)
        if tree.free_points(search, state.build, False) > 0:
            state = tree.grow(search, state)
        else:
            state = max(state, tree.rebuild(search, state, 0.4), key=lambda s: s.score)
        return self._supported_again(search, tree.fix_attributes(search, state))

    def _supported_again(self, search: Search, state: State) -> State:
        bare = search.state(state.build.with_main(state.build.main.with_supports(())))
        return max(state, self._supported(search, bare), key=lambda s: s.score)

    def _helped(self, search: Search, state: State) -> State:
        """Auras and curses, chosen like supports."""
        def add(build, name):
            if len(loose(build)) >= buffs.MAX_BUFFS or name not in buffs.offered(search, build):       # only one banner can stand
                return None
            return build.with_buffs((*build.buffs, buffs.group(search, name)))

        bare = search.state(buffs.with_only(state.build, ()))
        return max(state, self._together(search, bare, buffs.offered(search, bare.build), add), key=lambda s: s.score)

    def _taught(self, search: Search, state: State) -> State:
        """The first passive with a free attribute gets the one that is needed, those after it follow its example."""
        build, nodes = state.build, self.data.tree.nodes
        ways = [p for n, p in tree._paths(search, build, False, tree.REACH).items() if nodes[n].kind == "attribute"]
        if build.attributes or not ways:
            return state
        way, ideas = min(ways, key=lambda p: (len(p), p)), []
        for attribute in ("Strength", "Dexterity", "Intelligence"):
            new = build.with_nodes(build.nodes | set(way))
            for node in way:
                if nodes[node].kind == "attribute":
                    new = new.with_choice("attributes", node, attribute)
            ideas.append(new)
        return max(search.states(ideas), key=lambda s: s.score)

    def _follow(self, one: Candidate, pioneers: list[Candidate]) -> None:
        """Try on what the pioneers have: first those with the same weapons, then the strongest others."""
        search = one.finder._for(one.arm, PLENTY)
        state = search.state(one.arm.state.build)           # from now on effective HP and the rest counts, too
        lenders = sorted((p for p in pioneers if p is not one), key=lambda p: (p.kin is not one.kin, p.kind != one.kind, -p.score))[:LENDERS]
        mine, ideas = state.build, []
        for lender in lenders:
            theirs = lender.arm.state.build
            near = lender.kin is one.kin
            clothes = [(slot, theirs.item(slot)) for slot in SLOTS if near or slot not in HANDS]
            if self.data.skills[one.skill].granted_slot in HANDS:
                clothes = [(slot, item) for slot, item in clothes if slot not in HANDS]
            trees = [mine] if near else []
            if one.arm.locks.nodes <= theirs.nodes and theirs.ascendancy in one.ascendancies:
                trees.append(replace(mine, character=theirs.character, ascendancy=theirs.ascendancy, nodes=theirs.nodes,
                                     attributes=theirs.attributes, options=theirs.options, jewels=theirs.jewels))
            lent = [g for g in loose(theirs) if g.skill != one.skill]
            for build in trees:
                for dressed in {b.key: b for b in (build, self._dressed(one, build, clothes))}.values():
                    ideas += [dressed.with_buffs(lent)] if not near else [dressed, dressed.with_buffs(lent)]
        one.arm.state = search.best(state, [b for b in ideas if tree.legal(search, self.data.fitting(b))])

    # -- round 5 -----------------------------------------------------------------------
    def _own(self, one: Candidate, search: Search, state: State) -> State:
        """An ascendancy, gear and passives that are made for this skill."""
        if search.memo.get("jewel") is None:
            search.memo.pop("jewel", None)
        state = self._supported_again(search, self._ascended(one, search, state))
        there = gear.places(search, state.build)
        for where in WHERE:
            if where in there and where != self.data.skills[one.skill].granted_slot:
                state = gear.uniques(search, self._crafted(search, state, where), where)[0]
        state = max(state, tree.rebuild(search, state, 0.3), key=lambda s: s.score)
        return self._supported_again(search, tree.fix_attributes(search, state))

    def _ascended(self, one: Candidate, search: Search, state: State) -> State:
        """With the best of the ascendancies that were asked for."""
        found = []
        for name in one.ascendancies:
            build = state.build
            if name != build.ascendancy:
                build = self.data.settled(replace(build.with_nodes(self.data.split(build)[0]), ascendancy=name, character=self.data.classes[name]))
            found.append(tree.ascend(search, search.state(build)))
        best = max(found, key=lambda s: s.score)
        return tree.grow(search, best) if best.build.character != state.build.character else best


@dataclass(frozen=True)
class Place:
    """One line of the ranking, as the skill stood when it got its last look."""

    skill: str
    ascendancy: str
    dps: float
    ehp: float
    score: float
    measured: int                   # builds that were spent on it
    looks: int                      # rounds
    searched: bool = False          # it got a search of its own after that


def search(data: GameData, evaluate: Evaluator, level: int, *, ascendancies, effort: Effort, seed: int = 0, log=None,
           stopped=None, keep=None, looks: Looks | None = None) -> tuple[Result, list[Place]]:
    """The best build of the best skill, and how the others did. The search at the end measures with an evaluator
    that has seen nothing yet, so it ends like one for the same skill by name."""
    if not ascendancies:
        raise ValueError("please pick the class that you want the best skill for")
    say = log or (lambda text: None)
    scout = Evaluator(evaluate.engines, replace(evaluate.goal, min_ehp=round(HALF_DONE * evaluate.goal.min_ehp)), cost=evaluate.cost)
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
    places = _places(ranked, {one.skill for one in close[:len(found)]})
    if found:
        best = max(found, key=lambda r: r.best.score)
    else:
        first.arm.state = Search(data, evaluate).state(first.arm.state.build)          # with the aim that was asked for
        best = Result(first.arm.state, [first.arm])
    best.measured, best.complete = scout.measured + evaluate.measured, bool(close) and len(found) == len(close) and all(r.complete for r in found)
    return best, places


def _places(ranked, searched) -> list[Place]:
    found = []
    for one in ranked:
        v = one.arm.state.verdict
        found.append(Place(one.skill, one.arm.ascendancy, v.dps, v.ehp, one.score, one.measured, one.looks, one.skill in searched))
    return found
