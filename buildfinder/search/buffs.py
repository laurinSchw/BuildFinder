"""Choosing auras, curses and other skills beside the main one.

Spirit is a hard limit, so a new buff may have to replace an old one. Buffs are
only ever part of a new build, a rejected one cannot stay behind.
"""
from __future__ import annotations

from ..model import Group
from .core import Search, State

MAX_BUFFS = 4


def optimise(search: Search, state: State) -> State:
    while True:
        build = state.build
        taken = {g.skill for g in build.groups}
        new = [Group(n, role="buff") for n in search.data.buffs(build.level, taken)]
        loose = [g for g in build.buffs if g.role == "buff" and g.skill not in search.locks.skills]
        ideas = []
        if len(build.buffs) < MAX_BUFFS:
            ideas += [build.with_buffs(build.buffs + (g,)) for g in new]
        for old in loose:
            rest = tuple(g for g in build.buffs if g is not old)
            ideas.append(build.with_buffs(rest))
            ideas += [build.with_buffs(rest + (g,)) for g in new]
        better = search.best(state, ideas)
        if better is state:
            return state
        state = better
