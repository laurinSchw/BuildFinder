"""What a whole build costs, in divine orbs.

Uniques, lineage supports, runes and anointments have a price on poe.ninja. Rare items
have none, so theirs is estimated from what can be known: how many affixes are of a good
tier, and whether one of them is among those that everybody looks for. The numbers are
guesses (docs/PROBLEMS.md), but they fit to the budgets: an item that the budget "medium"
allows is never estimated above 10 divine.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import replace

from .gamedata import RADIUS, GameData
from .model import BODY_RUNES, Build, Item

RARE = (0.05, 0.3, 3.0, 30.0, 150.0, 500.0)         # by number of affixes of a good tier
SOUGHT = re.compile("GemLevel|BaseSpirit|AttackSpeed|CastSpeed|CriticalStrikeMultiplier|AdditionalArrow")
SOUGHT_TIMES = 3.0                                  # dearer if one of the good ones is such an affix
JEWEL = (0.05, 0.05, 0.3, 1.0)                      # by number of affixes, each of them has one tier only
TIME_LOST = 3.0                                     # on top for jewels with a radius


def bare(item: Item) -> Item:
    """The item without what can be exchanged on it."""
    return replace(item, runes=(), anoint="")


def rare(data: GameData, item: Item) -> float:
    """Estimated price of an item without a price of its own. A plain base costs nothing."""
    base = data.bases[item.base]
    if not item.affixes:
        return 0.0
    if base.slot == "Jewel":
        return JEWEL[min(len(item.affixes), len(JEWEL) - 1)] + TIME_LOST * (RADIUS in base.tags)
    good = [m for m in (data.mods[a.mod] for a in item.affixes) if data.is_good(item.base, m)]
    return RARE[min(len(good), len(RARE) - 1)] * (SOUGHT_TIMES if any(SOUGHT.search(m.group) for m in good) else 1.0)


def rares(data: GameData, build: Build) -> list[float]:
    """The estimates for all items that the search made up. What the player has already is free."""
    return [rare(data, i) for where, i in build.all_items() if not (i.own or i.unique or where in BODY_RUNES)]


def costs(data: GameData, build: Build, start: Build | None = None) -> list[tuple[str, float | None]]:
    """Everything in a build that has a price of its own and that the player does not have yet.
    ``start`` is what the player has, for a build that was improved."""
    parts, had = [], {bare(i): i for _, i in start.all_items()} if start else {}
    there = dict(start.all_items()) if start else {}
    for where, item in build.all_items():
        old = had.get(bare(item), item) if item.own else None
        if old and where in there and bare(there[where]) == bare(item):        # of two that are alike the one from this place
            old = there[where]
        if where in BODY_RUNES:
            parts += [(item.base, data.rune_prices.get(item.base))] if not item.own else []
            continue
        if item.unique and not old:
            base = data.bases[item.base]
            parts.append((item.unique + (f" ({base.called or base.name})" if base.forged_from else ""), data.price_of(item)))
        new = Counter(item.runes) - Counter(old.runes if old else ())
        parts += [(rune, data.rune_prices.get(rune)) for rune in new.elements()]
        if item.anoint and not (old and old.anoint == item.anoint):
            parts.append((f"Anoint {item.anoint}", data.anoint_prices.get(item.anoint)))
    have = {s for g in start.groups for s in (*g.supports, g.trigger)} if start else set()
    parts += [(s, data.supports[s].price) for g in build.groups for s in (*g.supports, g.trigger)
              if s in data.supports and data.supports[s].lineage and s not in have]
    return sorted(parts, key=lambda p: (-(p[1] if p[1] is not None else float("inf")), p[0]))


def total(data: GameData, build: Build, start: Build | None = None) -> float:
    """About what somebody pays for the whole build. What has no known price is not in it."""
    return math.fsum([p for _, p in costs(data, build, start) if p is not None] + rares(data, build))
