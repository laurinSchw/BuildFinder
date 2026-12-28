"""Independent rule check of a finished build.

Written on purpose without using the search's own helpers: if the search breaks
a rule because of a mistake in its code, this check must not share the mistake.
Returns a list of broken rules in plain words, empty means legal.
"""
from __future__ import annotations

from collections import Counter

from .gamedata import GameData
from .model import Build, SLOTS


def check(data: GameData, build: Build, goal=None) -> list[str]:
    return [*_tree(data, build), *_gems(data, build, goal), *_items(data, build, goal)]


def _flood(links, owned, start):
    seen, todo = set(), [start]
    while todo:
        for other in links[todo.pop()]:
            if other in owned and other not in seen:
                seen.add(other)
                todo.append(other)
    return seen


def _tree(data: GameData, build: Build):
    nodes = data.tree.nodes
    if data.classes.get(build.ascendancy) != build.character:
        yield f"{build.ascendancy} is not an ascendancy of {build.character}"
        return
    unknown = [n for n in build.nodes if n not in nodes]
    if unknown:
        yield f"unknown passives {unknown[:3]}"
        return
    asc_points = sum(2 for at in (22, 38, 60, 75) if build.level >= at)
    points = build.level - 1 + (24 if build.level >= 65 else round(24 * build.level / 65))
    for name, world, limit, start in (
        ("passive", "", points, data.starts[build.character]),
        ("ascendancy", data.worlds.get(build.ascendancy, build.ascendancy), asc_points,
         data.starts[build.ascendancy]),
    ):
        owned = {n for n in build.nodes if bool(nodes[n].ascendancy) == bool(world)}
        if any(nodes[n].ascendancy != world for n in owned):
            yield "passives of a foreign ascendancy"
        if any(nodes[n].kind == "start" and n != start for n in owned):
            yield "walks through the start of another class"
        used = sum(1 for n in owned if not nodes[n].free and nodes[n].kind != "start")
        if used > limit:
            yield f"{used} {name} points, only {limit} exist at level {build.level}"
        parents = [nodes[n].parent for n in owned if nodes[n].parent]
        if len(set(parents)) < len(parents):
            yield "two answers to the same choice"
        if owned - {start} - _flood(data.tree.links, owned, start):
            yield f"{name} tree is not connected"
    for node, choice in build.options:
        if node not in build.nodes or choice not in nodes[node].options:
            yield f"impossible choice {choice} on an ascendancy passive"
    made = {node for node, _ in build.options}
    for node in build.nodes - made:
        if nodes[node].options and nodes[node].kind != "attribute":
            yield f"no choice made on {nodes[node].name}"
    for node, choice in build.attributes:
        if node not in build.nodes or nodes[node].kind != "attribute" \
                or choice not in ("Strength", "Dexterity", "Intelligence"):
            yield "attribute chosen on a passive that offers none"


def _gems(data: GameData, build: Build, goal):
    seen = Counter(g.skill for g in build.groups)
    for name, count in seen.items():
        if count > 1 and any(g.role == "buff" and g.skill == name for g in build.groups):
            yield f"{name} is used twice"
    lineage = Counter()
    for group in build.groups:
        skill = data.skills.get(group.skill)
        if skill is None:
            yield f"unknown skill {group.skill}"
            continue
        if skill.level_req > build.level:
            yield f"{group.skill} needs level {skill.level_req}"
        if skill.granted_by and skill.granted_by not in {i.unique for _, i in build.items}:
            yield f"{group.skill} only comes from {skill.granted_by}, which is not worn"
        if not 1 <= group.level <= 20 or not 0 <= group.quality <= 20:
            yield f"{group.skill} has an impossible gem level or quality"
        if len(group.supports) > 5:
            yield f"{group.skill} has {len(group.supports)} supports"
        families = Counter()
        for name in group.supports:
            support = data.supports.get(name)
            if support is None or name not in data.fits.get(group.skill, ()):
                yield f"{name} cannot support {group.skill}"
                continue
            if support.level_req > build.level:
                yield f"{name} needs level {support.level_req}"
            for other in group.supports:
                if other in support.conflicts:
                    yield f"{name} refuses a skill with {other}"
            if support.lineage and _too_expensive(support.price, goal):
                yield f"{name} is too expensive"
            families[support.family or name] += 1
            lineage[name] += support.lineage
        for name, count in families.items():
            if count > 1:
                yield f"{count} supports of the kind {name} on {group.skill}"
    for name, count in lineage.items():
        if count > 1:
            yield f"{name} is one of a kind but used {count} times"


# budget -> most divine orbs for one thing, most affixes of a good tier on a rare item
ALLOWED = {"cheap": (1, 1), "medium": (10, 2), "high": (100, 3), "none": (10, 2)}


def _too_expensive(price, goal) -> bool:
    if goal is None or goal.budget not in ALLOWED:
        return False
    return price is None or price > ALLOWED[goal.budget][0]


def _hard_to_find(unique, item) -> bool:
    """Fewer than 50 for sale, or fewer than 10 with these properties."""
    if unique.listings is None or unique.listings < 50:
        return True
    left = float(unique.listings)
    if unique.slots:
        for i, choice in enumerate(item.choices):
            group = next((g for g in unique.groups if choice in g), None)
            left *= 1 / len(group) if group else (unique.slots - i) / (len(unique.pool) - i)
    return left < 9.999


def _items(data: GameData, build: Build, goal):
    kinds = {"Weapon 1": ("Weapon",), "Weapon 2": ("Offhand", "Weapon"), "Ring 1": ("Ring",),
             "Ring 2": ("Ring",)}
    uniques = Counter()
    for where, item in build.all_items():
        base = data.bases.get(item.base)
        if base is None:
            yield f"{where}: unknown base {item.base}"
            continue
        jewel = where.startswith("Jewel")
        if not jewel and where not in SLOTS:
            yield f"there is no slot {where}"
        if base.slot not in (("Jewel",) if jewel else kinds.get(where, (where,))):
            yield f"{where}: {item.base} does not go there"
        if base.level_req > build.level:
            yield f"{where}: {item.base} needs level {base.level_req}"
        if item.anoint and (base.slot != "Amulet" or item.anoint not in data.anoints):
            yield f"{where}: impossible anoint {item.anoint}"
        if item.anoint and _too_expensive(data.anoint_prices.get(item.anoint), goal):
            yield f"{where}: the anoint {item.anoint} is too expensive"
        if len(item.runes) > base.sockets:
            yield f"{where}: more runes than sockets"
        for rune in item.runes:
            if not any(rune in kind for kind in data.rune_kinds(item.base)):
                yield f"{where}: {rune} does not fit"
            if _too_expensive(data.rune_prices.get(rune), goal):
                yield f"{where}: {rune} is too expensive"
        if item.rarity == "UNIQUE":
            unique = data.uniques.get(item.unique)
            if unique is None or unique.base != item.base:
                yield f"{where}: there is no {item.unique} on {item.base}"
                continue
            uniques[unique.name] += 1
            if unique.level_req > build.level:
                yield f"{where}: {unique.name} needs level {unique.level_req}"
            if item.affixes:
                yield f"{where}: extra affixes on a unique"
            if unique.slots:
                if len(item.choices) > max(1, unique.slots - 1) or set(item.choices) - set(unique.pool):
                    yield f"{where}: impossible properties on {unique.name}"
                if any(not unique.fits(item.choices[:i], c) for i, c in enumerate(item.choices)):
                    yield f"{where}: the same property twice on {unique.name}"
            elif item.choices not in unique.choices:
                yield f"{where}: {unique.name} does not exist in this version"
            if goal and unique.name in goal.banned:
                yield f"{where}: {unique.name} is on the ban list"
            if goal and goal.budget == "none":
                yield f"{where}: {unique.name} is a unique"
            if goal and goal.budget in ALLOWED and _hard_to_find(unique, item):
                yield f"{where}: hardly anyone sells {unique.name} like this"
            if _too_expensive(unique.price, goal):
                yield f"{where}: {unique.name} is too expensive"
        elif not base.craftable:
            yield f"{where}: {item.base} exists only as a unique"
        else:
            yield from _affixes(data, where, item, base, build.level, goal)
    together: dict[str, list[str]] = {}
    for _, item in build.all_items():
        for rune in item.runes:
            if rune in data.rune_limits:
                together.setdefault(data.rune_limits[rune][0], []).append(rune)
    for used in together.values():
        limit = data.rune_limits[used[0]][1]
        if len(used) > limit:
            yield f"only {limit} of these runes per character: {', '.join(used)}"
    for name, count in uniques.items():
        if count > data.uniques[name].limit:
            yield f"{name} is worn {count} times"
    sockets = {n for n in build.nodes if n in data.tree.nodes and data.tree.nodes[n].kind == "socket"}
    if any(node not in sockets for node, _ in build.jewels):
        yield "jewel without an allocated socket"
    main, other = build.item("Weapon 1"), build.item("Weapon 2")
    if main and main.base in data.bases:
        weapon = data.bases[main.base]
        wanted = data.skills[build.main.skill].weapons if build.main.skill in data.skills else ()
        if wanted and weapon.weapon not in wanted:
            yield f"{build.main.skill} does not work with a {weapon.weapon}"
        if other and other.base in data.bases:
            quiver = data.bases[other.base].weapon == "Quiver"
            if quiver != (weapon.weapon == "Bow") or (weapon.two_handed and not quiver):
                yield f"{other.base} cannot be held beside {main.base}"
    elif data.skills.get(build.main.skill) and data.skills[build.main.skill].weapons:
        yield f"{build.main.skill} needs a weapon"


def _affixes(data: GameData, where, item, base, level, goal):
    rules, good = data.rules, 0
    known = [data.mods[a.mod] for a in item.affixes if a.mod in data.mods]
    if len(known) < len(item.affixes) or any(m.id not in data.base_mods.get(item.base, ()) for m in known):
        yield f"{where}: an affix that cannot roll on {item.base}"
    if len({m.group for m in known}) < len(known):
        yield f"{where}: the same affix twice"
    total, side = (3, 2) if base.slot == "Jewel" else (rules.max_affixes, rules.per_side)
    before = sum(1 for m in known if m.prefix)
    if len(known) > total or before > side or len(known) - before > side:
        yield f"{where}: too many affixes"
    for slot, group in rules.must_have:
        if base.slot == slot and group not in {m.group for m in known} \
                and any(data.mods[i].group == group for i in data.base_mods.get(item.base, ())):
            yield f"{where}: without {group}"
    for affix, mod in zip(item.affixes, known):
        if affix.roll != rules.roll:
            yield f"{where}: a roll that is not the middle"
        if mod.level > rules.item_level:
            yield f"{where}: affix needs item level {mod.level}"
        if int(mod.level * 0.8) > level:
            yield f"{where}: affix needs level {int(mod.level * 0.8)}"
        tiers = [data.mods[i].level for i in data.base_mods.get(item.base, ())
                 if data.mods[i].family == mod.family]
        if len(tiers) >= rules.skip_best_tier_from and mod.level == max(tiers):
            yield f"{where}: best tier affix"
        above = sum(1 for tier in tiers if tier > mod.level)
        good += above < (3 if len(tiers) >= 6 else 2 if len(tiers) >= 3 else len(tiers) - 1)
    if goal and goal.budget in ALLOWED and good > ALLOWED[goal.budget][1]:
        yield f"{where}: {good} affixes of a good tier"
