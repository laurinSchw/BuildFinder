"""The same build for a small purse, as an honest lower number beside the best one.

The best build of a search has the right affix on every item. Here everything above one
divine goes, a rare item keeps one good affix at most, and the rest is fitted again."""
from __future__ import annotations

from dataclasses import replace

from ..model import Build, Item
from .core import Search, State

SHARE = 0.2              # of the effort for the best build
CARRIES = 0.15           # of the damage: a slot that loses so much when it is empty is fitted last


def _ordinary(data, item: Item) -> Item:
    """The same item on an ordinary base, without affixes from the Genesis tree."""
    born = data.born.get(item.base, {})
    base = data.uniques[item.unique].base if item.unique else data.bases[item.base].forged_from or item.base
    return replace(item, base=base, affixes=tuple(a for a in item.affixes if a.mod not in born))


def _plainer(search: Search, item: Item, level: int) -> Item | None:
    """What is left of an item for that money."""
    data, goal = search.data, search.evaluate.goal
    if data.bases[item.base].slot == "Rune":
        return item if data.affordable(data.rune_prices.get(item.base), goal) else None
    if not goal.exotic:                     # it would not be cheap, whatever it costs
        item = _ordinary(data, item)
    item = replace(item, runes=tuple(r for r in item.runes if data.affordable(data.rune_prices.get(r), goal)),
                   anoint=item.anoint if data.affordable(data.anoint_prices.get(item.anoint), goal) else "")
    if item.unique:
        if data.affordable(data.price_of(item), goal):
            return item
        return data.plain(item.base, level) if data.bases[item.base].craftable else None
    affixes = [data.ordinary(item.base, mod, level) if data.is_good(item.base, mod) else mod
               for mod in (data.mods[a.mod] for a in item.affixes)]
    return replace(item, affixes=tuple(data.affix(m) for m in affixes))


def reduced(search: Search, build: Build) -> Build:
    """The build without anything that costs more than the budget."""
    data, goal = search.data, search.evaluate.goal
    for slot, item in build.items:
        build = build.with_item(slot, _plainer(search, item, build.level))
    for node, item in build.jewels:
        build = build.with_jewel(node, _plainer(search, item, build.level))
    groups = tuple(replace(g, supports=tuple(s for s in g.supports if s not in data.supports or not data.supports[s].lineage
                                             or data.affordable(data.supports[s].price, goal))) for g in build.groups)
    return replace(build, groups=groups)


def carriers(search: Search, state: State) -> frozenset[str]:
    """The slots that bring the damage. If all are fitted in order, resistances move into the weapon first."""
    slots = [slot for slot, _ in state.build.items]
    bare = search.states([state.build.with_item(slot, None) for slot in slots])
    return frozenset(slot for slot, without in zip(slots, bare) if without.verdict.dps < (1 - CARRIES) * state.verdict.dps)
