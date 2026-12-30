"""Choosing the supports of a gem.

Adding the best support one at a time gets stuck: a rare support that only
works alone can block the way to five ordinary ones, and a pair may only pay
off together. So several support sets are kept alive side by side (beam
search), and one more start always avoids what won so far.
"""
from __future__ import annotations

from itertools import combinations, islice

from .core import Search, State, better, gain
from .home import minions

WIDTH = 4
SHORTLIST = 14
SILENT = 0.005       # a support that changes less than this alone does "nothing"
MOST_PAIRS = 400


def allowed(search: Search, build, index: int, names) -> bool:
    data = search.data
    if len(set(names)) != len(names) or len(names) > build.groups[index].room:
        return False
    families = [data.supports[n].family for n in names if data.supports[n].family]
    if len(set(families)) != len(families):
        return False
    if any(data.supports[n].conflicts.intersection(names) for n in names):
        return False
    if index and any(data.supports[s].family in families for i, g in enumerate(build.groups[1:], 1)
                     if i != index and g.role == "buff" for s in g.supports if s in data.supports):
        return False                    # the same bonus from two buffs counts once
    elsewhere = {s for i, g in enumerate(build.groups) if i != index for s in g.supports} | {g.trigger for g in build.groups}
    return not any(data.supports[n].lineage and n in elsewhere for n in names)


class _Rater:
    """Turns support sets into judged states, for one gem of one build."""

    def __init__(self, search: Search, state: State, index: int):
        self.search, self.build, self.index = search, state.build, index
        self.group = state.build.groups[index]

    def __call__(self, sets) -> list[tuple[float, tuple[str, ...], State]]:
        sets = [s for s in sets if allowed(self.search, self.build, self.index, s)]
        builds = [self.build.with_group(self.index, self.group.with_supports(s)) for s in sets]
        rated = [(state.score, s, state) for s, state in zip(sets, self.search.states(builds))]
        return sorted(rated, key=lambda r: -r[0])      # stable, so repeatable


def offered(search: Search, build, index: int) -> list[str]:
    """What anybody can get, and what the player has in this gem already."""
    group = build.groups[index]
    names = search.data.supports_for(group.skill, build.level, search.evaluate.goal, group.trigger)
    yours = ()
    if search.home and group.role in ("main", "minion"):
        kinds = {i: kind for kind, i in minions(build).items()}
        own = search.home.build.main if index == 0 else search.home.minions.get(kinds[index])
        yours = own.supports if own else ()
    return names + [n for n in yours if n not in names]


def optimise(search: Search, state: State, index: int = 0, *, quick: bool = False) -> State:
    group = state.build.groups[index]
    if group.raw:                       # loaded as it is, its supports are not ours to choose
        return state
    locked = tuple(s for s in group.supports if s in search.locks.supports)
    names = [n for n in offered(search, state.build, index) if n not in locked]
    if not names:
        return state
    if not quick:
        rate = _Rater(search, state, index)
        first = _beam(rate, locked, names, state)
        state = _take(state, first)
        if first and len(first[1]) > len(locked):
            blocker = next(n for n in first[1] if n not in locked)
            state = _take(state, _beam(rate, locked,
                                        [n for n in names if n != blocker], state))
    return _swap(search, state, index, locked)


def for_source(search: Search, state: State, *, quick: bool = True) -> State:
    """Supports of the skill that the player uses to trigger the main one."""
    for index, group in enumerate(state.build.groups):
        if group.role == "source":
            state = optimise(search, state, index, quick=quick)
    return state


def for_minions(search: Search, state: State, *, quick: bool = True) -> State:
    """Supports of the minions beside the main skill."""
    for index, group in enumerate(state.build.groups):
        if index and group.role == "minion":
            state = optimise(search, state, index, quick=quick)
    return state


def for_buffs(search: Search, state: State, only: str = "") -> State:
    """Supports of auras, curses and marks. Most do nothing here, so one at a time is enough.
    What a player has on them already stays as it is."""
    if search.home:
        return state
    for index, group in enumerate(state.build.groups):
        if index and group.role == "buff" and not group.raw and only in ("", group.skill):
            state = _swap(search, state, index, ())
    return state


def _take(state: State, rated) -> State:
    return rated[2] if rated and better(rated[2], state) else state


def _beam(rate: _Rater, locked, names, now: State):
    """Best (score, set, state) that growing sets from the best singles finds."""
    level = rate([locked + (n,) for n in names])
    if not level:
        return None
    order = [s[-1] for _, s, _ in level]
    best, beam = level[0], level[:WIDTH]
    # Two supports can both do nothing alone and a lot together. Growing from the
    # best singles never gets there, so the silent ones are tried in pairs.
    bare = now.build.with_group(rate.index, rate.group.with_supports(locked))
    zero = rate.search.state(bare)
    silent = [s[-1] for _, s, state in level if abs(gain(state, zero)) < SILENT]
    pairs = [locked + p for p in islice(combinations(silent, 2), MOST_PAIRS)]
    loud = [r for r in rate(pairs) if gain(r[2], zero) > 2 * SILENT]
    beam = beam + loud[:WIDTH]
    for depth in range(rate.group.room - len(locked) - 1):
        # The first pairs look at everything: that is where a support shows up
        # that is useless alone and strong beside another one.
        pool = order if depth == 0 else order[:SHORTLIST]
        ideas = {}
        for _, have, _ in beam:
            for name in pool:
                if name not in have:
                    ideas.setdefault(frozenset(have + (name,)), have + (name,))
        level = rate(ideas.values())
        if not level:
            break
        beam = level[:WIDTH]
        if level[0][0] > best[0]:
            best = level[0]
        reach = {}
        for score, names_, _ in level:
            reach[names_[-1]] = max(reach.get(names_[-1], 0.0), score)
        order.sort(key=lambda n: -reach.get(n, 0.0))
    return best


def _swap(search: Search, state: State, index: int, locked) -> State:
    """Exchange, add or drop single supports until nothing helps any more."""
    while True:
        build, group = state.build, state.build.groups[index]
        have = group.supports
        names = [n for n in offered(search, build, index) if n not in have]
        names = search.shortlist(("supports", group.skill), names, 30, 10)
        ideas = [have + (n,) for n in names]
        for old in have:
            if old not in locked:
                rest = tuple(s for s in have if s != old)
                ideas += [rest] + [rest + (n,) for n in names]
        ideas = [i for i in ideas if allowed(search, build, index, i)]
        states = search.states([build.with_group(index, group.with_supports(i)) for i in ideas])
        rated = sorted(zip(states, ideas), key=lambda r: -r[0].score)
        search.remember(("supports", group.skill),
                        [i[-1] for _, i in rated if i and i[-1] not in have])
        if not rated or not better(rated[0][0], state):
            return state
        state = rated[0][0]
