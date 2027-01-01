"""Shared state and helpers of all search steps."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from ..evaluator import Evaluator
from ..gamedata import GameData
from ..model import Build
from ..realism import Verdict

MIN_GAIN = 1e-4       # relative, below this a change is noise
BATCH = 2             # measured side by side; fixed, so that a search ends the same on every PC
FULL_LOOK = 0.15      # how often a shortlist is thrown away and everything measured


class Stop(Exception):
    """Raised when the budget is used up or the user stops the search."""

    best = None         # the best state that the interrupted step had found


@dataclass(frozen=True)
class State:
    build: Build
    verdict: Verdict
    worth: float | None = None          # what a search that starts from a player's build sees instead of the score

    @property
    def score(self) -> float:
        return self.verdict.score if self.worth is None else self.worth


@dataclass(frozen=True)
class Locks:
    """Parts a move forced in. Repair steps may not take them out again."""

    nodes: frozenset[int] = frozenset()
    slots: frozenset[str] = frozenset()
    skills: frozenset[str] = frozenset()
    supports: frozenset[str] = frozenset()


@dataclass
class Search:
    data: GameData
    evaluate: Evaluator
    rng: random.Random = field(default_factory=lambda: random.Random(0))
    budget: int = 10 ** 9               # measured builds, not seconds: repeatable
    log: object = None
    stopped: object = None              # callable, True = user wants to stop
    locks: Locks = Locks()
    memo: dict = field(default_factory=dict)   # shortlists, only to save time
    home: object = None                 # home.Home: the player's build this search starts from

    def say(self, text: str) -> None:
        if self.log:
            self.log(text)

    def state(self, build: Build) -> State:
        return self.states([build])[0]

    def states(self, builds) -> list[State]:
        builds = [self.data.fitting(b) for b in builds]
        if self.evaluate.measured >= self.budget or (self.stopped and self.stopped()):
            raise Stop
        worth = self.home.worth if self.home else lambda build, verdict: None
        return [State(b, v, worth(b, v)) for b, v in zip(builds, self.evaluate.many(builds))]

    def best(self, state: State, builds) -> State:
        """The best of the ideas, or the old state if none is really better."""
        for new in self.states(builds):
            if better(new, state):
                state = new
        return state

    def shortlist(self, key, names, keep: int, extra: int) -> list:
        """Mostly what did well for this build before, plus a few others by chance.
        Now and then everything, because a changed build wants different things."""
        names = list(names)
        ranking = self.memo.get(("rank", key))
        if ranking is None or len(names) <= keep + extra or self.rng.random() < FULL_LOOK:
            return names
        there = set(names)
        best = [n for n in ranking if n in there][:keep]
        rest = [n for n in names if n not in set(best)]
        return best + self.rng.sample(rest, min(extra, len(rest)))

    def remember(self, key, ranked) -> None:
        ranked = list(dict.fromkeys(ranked))
        old = self.memo.get(("rank", key), ())
        self.memo["rank", key] = ranked + [n for n in old if n not in set(ranked)]

    def points(self, build: Build, ascendancy: bool) -> int:
        """What there is to spend. Never less than what the player has spent already."""
        usual = self.data.points_of(build)[ascendancy]
        return max(usual, self.home.points[ascendancy]) if self.home else usual

    def item_level(self, build: Build) -> int:
        """The level that runes and the affixes of a plain item may need. Ordinary
        searches do not look at it there yet, see docs/ROADMAP.md."""
        return build.level if self.home else 100

    def with_locks(self, locks: Locks) -> "Search":
        return Search(self.data, self.evaluate, self.rng, self.budget, self.log,
                      self.stopped, locks, self.memo, self.home)

    def with_budget(self, more: int) -> "Search":
        limit = min(self.budget, self.evaluate.measured + more)
        return Search(self.data, self.evaluate, self.rng, limit, self.log,
                      self.stopped, self.locks, self.memo, self.home)


def better(new: State, old: State) -> bool:
    return new.score > old.score * (1 + MIN_GAIN) and new.score > 0


def gain(new: State, old: State) -> float:
    if new.score <= 0:
        return -math.inf
    if old.score <= 0:
        return math.inf
    return math.log(new.score / old.score)
