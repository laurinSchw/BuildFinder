"""Choosing auras, curses and other skills beside the main one.

Spirit is a hard limit, so a new buff may have to replace an old one. Buffs are
only ever part of a new build, a rejected one cannot stay behind. Other gems of a
player (role "kept", or loaded from raw text) are never touched and take no place.
"""
from __future__ import annotations

from dataclasses import replace

from ..model import MAX_SUPPORTS, Build, Group
from . import tree
from .core import Search, State
from .home import loose

MAX_BUFFS = 4


def group(search: Search, name: str) -> Group:
    """The buff as the player has it, otherwise a new one."""
    yours = search.home.buffs if search.home else {}
    return yours.get(name) or Group(name, role="buff", level=search.home.gem_level if search.home else 20)


def offered(search: Search, build: Build) -> list[str]:
    taken = {g.skill for g in build.groups}
    held = build.item("Weapon 1")
    names = search.data.buffs(build.level, taken, search.data.bases[held.base].weapon if held and held.base in search.data.bases else "")
    yours = search.home.buffs if search.home else ()
    return names + [n for n in yours if n not in taken and n not in names]


def with_only(build: Build, names, new=()) -> Build:
    """Of the exchangeable buffs just these, and new ones behind them."""
    mine = loose(build)
    return build.with_buffs(tuple(g for g in build.buffs if g not in mine or g.skill in names) + tuple(new))


def as_aura(search: Search, build: Build, one: Group) -> list[Group]:
    """The same curse from Blasphemy instead of by hand, or the other way round."""
    skill = search.data.skills.get(one.skill)
    if one.trigger:
        return [replace(one, trigger="")]
    if one.raw or not skill or not skill.curse or not skill.triggers or any(g.trigger in skill.triggers for g in build.buffs) \
            or search.data.usable_from(skill.triggers[0]) > build.level:
        return []
    return [replace(one, trigger=skill.triggers[0], supports=one.supports[:MAX_SUPPORTS - 1])]


def optimise(search: Search, state: State) -> State:
    while True:
        build = state.build
        new = [group(search, n) for n in offered(search, build)]
        new += [aura for g in new for aura in as_aura(search, build, g)]
        ideas = []
        if len(loose(build)) < MAX_BUFFS:
            ideas += [build.with_buffs(build.buffs + (g,)) for g in new]
        for old in loose(build):
            if old.skill in search.locks.skills:
                continue
            rest = tuple(g for g in build.buffs if g is not old)
            ideas.append(build.with_buffs(rest))
            ideas += [build.with_buffs(tuple(aura if g is old else g for g in build.buffs)) for aura in as_aura(search, build, old)]
            ideas += [build.with_buffs(rest + (g,)) for g in new]
        if search.home:
            ideas = [b for b in ideas if search.home.allows(b)]
        better = tree.best_worn(search, state, ideas)
        if better is state:
            return state
        state = better
