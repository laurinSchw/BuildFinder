"""Makes a given build better and says which changes are worth it, best first.

The same steps as for a new build, only that the search starts from the player's
and sees every change at a price (home.py). What comes out is then split into
changes, and those are put in the order in which they pay off.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..evaluator import Evaluator
from ..gamedata import GameData, Plan
from ..model import Build, Goal
from ..realism import Verdict
from . import buffs, changes
from .core import Search, State, Stop
from .finder import Arm, Finder, describe
from .home import WORTH, Home, gems

EFFORTS = {"quick": 60_000, "normal": 200_000, "deep": 600_000}      # measured builds
WALK = 100_000      # of them for one walk
FALL = 0.05         # a step after which damage or effective HP is lower by more trades one for the other
PART = 0.03         # a part of the passives that brings less is no step of its own, all of them together are


@dataclass(frozen=True)
class Step:
    """One change a player can make, on top of all steps before it."""

    kind: str                   # item | jewel | runes | anoint | supports | gem | buffs | tree | ascendancy
    where: str                  # slot, socket or skill it is about, "" for the tree
    before: State
    after: State
    also: tuple[tuple[str, str], ...] = ()      # (kind, where) of what has to change at the same time


@dataclass
class Improvement:
    start: State
    steps: list[Step] = field(default_factory=list)     # steps[i].before is steps[i - 1].after
    measured: int = 0
    complete: bool = True       # False: stopped early by the user

    @property
    def best(self) -> State:
        return self.steps[-1].after if self.steps else self.start


def improve(data: GameData, evaluate: Evaluator, build: Build, *, effort: str | int = "normal", seed: int = 0,
            log=None, stopped=None) -> Improvement:
    """Class, ascendancy, level and main skill stay. ``effort`` is one of EFFORTS or a number of builds."""
    began = evaluate.measured
    start = State(build, evaluate(build))
    home = Home(data, evaluate.goal, build)
    finder = Finder(data, evaluate, build.main.skill, build.level, ascendancies=[build.ascendancy],
                    seed=seed, log=log, stopped=stopped)
    finder.search.home = home
    if unseen := home.lock_unseen(evaluate):
        finder.search.say(f"not counted by Path of Building, so it stays: {', '.join(unseen)}")
    aim, complete = _search(finder, home, start, EFFORTS.get(effort, effort))
    finder.search.say(f"found {describe(aim)}, looking for the best order")
    steps = _Route(evaluate, home, aim.build).steps(start)
    return Improvement(start, steps, evaluate.measured - began, complete)


def _search(finder: Finder, home: Home, start: State, effort: int) -> tuple[State, bool]:
    """Several walks, each from the player's build and with other luck: one alone can end
    at a build that no single step makes better. Over when two in a row found nothing new."""
    best, end, idle = start, finder.evaluate.measured + effort, 0
    planned = max(1, round(effort / WALK))
    while idle < 2 and (left := end - finder.evaluate.measured) > effort / 20:
        arm = Arm(start.build.ascendancy, Plan("your build"), start, home.locks)
        try:
            _walk(finder, home, arm, left // planned)
        except Stop as stop:
            return max((s for s in (best, arm.state, stop.best) if s), key=lambda s: s.score), False
        planned = max(1, planned - 1)
        idle = 0 if arm.state.score > best.score * (1 + WORTH) else idle + 1
        best = max(best, arm.state, key=lambda s: s.score)
    return best, True


def _walk(finder: Finder, home: Home, arm: Arm, effort: int) -> None:
    end = finder.evaluate.measured + effort

    def run(step, budget: int) -> None:
        arm.state = finder._within(finder._for(arm, budget), arm.state, step)
        home.mending = arm.state.verdict.score <= 0

    home.mending = arm.state.verdict.score <= 0
    arm.state = finder.search.state(arm.state.build)
    if home.mending:
        run(buffs.optimise, effort // 4)
    run(finder.settle, effort // 2)
    finder.improve(arm, max(0, end - finder.evaluate.measured))
    run(changes.back, effort // 4)


class _Route:
    """Puts the changes between two builds in order."""

    def __init__(self, evaluate: Evaluator, home: Home, aim: Build):
        self.evaluate, self.home, self.aim = evaluate, home, aim
        self.missing = evaluate(aim).facts.missing_attributes

    def steps(self, now: State) -> list[Step]:
        found = []
        while after := self._next(now):
            (kind, where), *also = changes.parts(self.home, now.build, after.build)
            found.append(Step(kind, where, now, after, tuple(also)))
            now = after
        return found

    def _measure(self, builds) -> list[State]:
        builds = list(builds)
        return [State(b, v) for b, v in zip(builds, self.evaluate.many(builds))]

    def _ways(self, build: Build) -> list[changes.Change]:
        return changes.between(self.home, self._measure, build, self.aim)

    def _pays(self, now: State, after: State | None) -> bool:
        """Clearly better, and nothing in it that the player cannot use for want of attributes or places."""
        if after is None or gems(after.build) > self.home.places or after.score <= 0 or after.score < now.score * (1 + WORTH) or not self._shows(now, after):
            return False
        have = now.verdict.facts.missing_attributes
        return after.verdict.facts.missing_attributes <= max(have, self.missing) + 0.5

    def _shows(self, now: State, after: State) -> bool:
        """More damage or effective HP, or something repaired. One more percent of a
        resistance that was high enough is more score, but nobody would pay for it."""
        old, new = now.verdict, after.verdict
        return (now.score <= 0 or new.dps >= old.dps * (1 + WORTH) or new.ehp >= old.ehp * (1 + WORTH)
                or bool(_too_low(old, self.home.goal) - _too_low(new, self.home.goal)))

    def _rated(self, now: State, ways) -> list[tuple[State, changes.Change]]:
        """Those that pay off, the best first."""
        rated = [(s, w) for s, w in zip(self._measure(w.build for w in ways), ways) if self._pays(now, s)]
        return sorted(rated, key=lambda r: -r[0].score)

    def _next(self, now: State) -> State | None:
        ways = self._ways(now.build)
        rated = self._rated(now, ways)
        split = {w.kind for w in ways if w.whole}
        for group in ([r for r in rated if not _trades(now, r[0])], rated):     # first what costs nothing
            strong = {w.kind for s, w in group if not w.whole and s.score >= now.score * (1 + PART)}
            for state, way in group:
                if way.kind not in split or way.whole != (way.kind in strong):
                    return state
        return rated[0][0] if rated else self._together(now)

    def _together(self, now: State) -> State | None:
        """No single change pays off. One after the other, even if it gets worse on the
        way, until they do. Those that turn out to have no part in it are left out again."""
        build = now.build
        while ways := self._ways(build):
            after = max(self._measure(w.build for w in ways), key=lambda s: self.home.hope(s.verdict))
            if self._pays(now, after) and (needed := self._needed(now, after)):
                return needed
            build = after.build
        return None

    def _needed(self, now: State, after: State) -> State | None:
        """Without the changes that have no part in it, or nothing if none is worth it."""
        search = Search(self.home.data, self.evaluate, home=Home(self.home.data, self.home.goal, now.build))
        less = changes.back(search, search.state(after.build))
        less = State(less.build, less.verdict)
        return less if self._pays(now, less) else None


def _trades(now: State, after: State) -> bool:
    """Gives up damage for effective HP or the other way round. The numbers of a build
    that breaks a rule are not real, so there is nothing to give up."""
    old, new = now.verdict, after.verdict
    return now.score > 0 and (new.dps < old.dps * (1 - FALL) or new.ehp < old.ehp * (1 - FALL))


def _too_low(verdict: Verdict, goal: Goal) -> set[str]:
    """Which minimum values a build misses. Items and gems without their attributes do not work at all."""
    facts = verdict.facts
    low = {name for name, r in zip(("fire", "cold", "lightning"), facts.resists) if r < goal.must_resist}
    return low | {name for name, missed in (
        ("chaos", not facts.chaos_immune and facts.chaos_resist < goal.min_chaos_resist),
        ("ehp", verdict.ehp < goal.min_ehp), ("attributes", facts.missing_attributes > 0)) if missed}
