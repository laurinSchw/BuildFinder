"""How many minions of each kind, and which other ones for the Spirit that is left.

Only for a character whose main skill summons. In a new build the main skill always
takes the Spirit that is left, so only the other kinds have a number there. Files from the game always say one
minion of each kind, so most of the Spirit looks free there.
"""
from __future__ import annotations

from dataclasses import replace

from ..model import Build, Group
from . import tree
from .core import Search, State
from .home import PLACES, gems, minions

MORE = (1, 2, 4, 8)      # so that sixteen spectres do not need sixteen rounds


def offered(search: Search, build: Build) -> list[str]:
    """Kinds of minions whose number is known and that anybody can have."""
    have = {g.skill for g in build.groups}
    return sorted(n for n, s in search.data.skills.items() if s.minion and s.shown and not (s.monsters or s.granted_by or s.granted_at)
                  and s.level_req <= build.level and n not in have)


def countable(group: Group) -> bool:
    return group.role in ("main", "minion") and not group.raw


def _numbers(build: Build):
    """The same minions in other numbers: more of one, or some of one kind for some of another."""
    army = [i for i, g in enumerate(build.groups) if countable(g) and g.count]
    for i in army:
        group = build.groups[i]
        for more in MORE:
            yield build.with_group(i, replace(group, count=group.count + more))
        for other in army:
            if other != i and group.count > 1:
                less = build.with_group(i, replace(group, count=group.count - 1))
                for more in MORE[:2]:
                    yield less.with_group(other, replace(build.groups[other], count=build.groups[other].count + more))


def optimise(search: Search, state: State) -> State:
    if not state.build.army and not _summons(search, state.build):
        return state
    home = search.home
    while True:
        build = state.build
        ideas = list(_numbers(build))
        if gems(build) < (home.places if home else PLACES):
            ideas += [build.with_buffs((*build.buffs, new(search, name, count)))
                      for name in offered(search, build) for count in (1, 2, 4)]
        # Minions somebody added can go again, those of the player stay.
        ideas += [build.with_buffs(g for g in build.buffs if g is not build.groups[i])
                  for kind, i in minions(build).items() if i and not (home and kind in home.minions)]
        better = tree.best_worn(search, state, [b for b in ideas if not home or home.allows(b)])
        if better is state:
            return state
        state = better


def new(search: Search, name: str, count: int = 1) -> Group:
    return Group(name, role="minion", count=count, level=search.home.gem_level if search.home else 20)


def _summons(search: Search, build: Build) -> bool:
    skill = search.data.skills.get(build.main.skill)
    return bool(skill and skill.minion and not build.main.raw)
