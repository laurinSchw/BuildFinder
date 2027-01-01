"""Independent rule check of a finished build.

Written on purpose without using the search's own helpers: if the search breaks
a rule because of a mistake in its code, this check must not share the mistake.
Returns a list of broken rules in plain words, empty means legal.

``own`` is the player's build an improvement started from. Players have things
our rules do not know, so whatever is in there is allowed as it is. Everything
that is new has to obey every rule.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import replace

from .gamedata import GameData
from .model import BODY_RUNES, Build, Item, MORE_SLOTS, SLOTS


def check(data: GameData, build: Build, goal=None, own: Build | None = None) -> list[str]:
    return [*_player(build, own), *_tree(data, build, own), *_gems(data, build, goal, own),
            *_items(data, build, goal, own), *_whole(data, build, goal, own)]


def _bare(item: Item) -> Item:
    """The item without what can be exchanged on it."""
    return replace(item, runes=(), anoint="")


def _player(build: Build, own: Build | None):
    """Is it still the same character, and is everything called the player's own really that?"""
    kept = Counter(g for g in build.groups if g.role == "kept" or g.raw)
    worn = Counter(_bare(i) for _, i in build.all_items() if i.raw)
    if own is not None:
        for what, now, before in (
            ("class", build.character, own.character), ("ascendancy", build.ascendancy, own.ascendancy),
            ("level", build.level, own.level), ("main skill", build.main.skill, own.main.skill),
            ("minion of the main skill", build.main.monster, own.main.monster),
        ):
            if now != before:
                yield f"the {what} is {now or 'gone'}, the player has {before or 'none'}"
        had = Counter(g for g in own.groups if g.role == "kept" or g.raw)
        for group in had - kept:
            yield f"the player's {group.skill or 'group of gems'} is gone or changed"
        kept -= had
        worn -= Counter(_bare(i) for _, i in own.all_items() if i.raw)
        for slot, item in own.items:
            if slot not in SLOTS + MORE_SLOTS and build.item(slot) != item:
                yield f"the player's {slot} is gone or changed"
    for group in kept:
        yield f"{group.skill or 'a group of gems'} is not the player's own"
    for item in worn:
        yield f"{item.title} is not the player's own"


def _flood(links, owned, start):
    seen, todo = set(), [start]
    while todo:
        for other in links[todo.pop()]:
            if other in owned and other not in seen:
                seen.add(other)
                todo.append(other)
    return seen


def _loose(links, owned, start) -> set[int]:
    return owned - {start} - (_flood(links, owned, start) if start is not None else set())


def _without_path(data: GameData, build: Build) -> set[int]:
    """Passives that From Nothing and Controlled Metamorphosis allow, if their socket is taken."""
    found: set[int] = set()
    for socket, item in build.jewels:
        if item.raw or socket not in build.nodes or not item.choices:
            continue
        if item.unique == "From Nothing":
            found |= data.near[item.choices[0]]
        elif item.unique == "Controlled Metamorphosis":
            found |= data.rings[socket, item.choices[0]]
    if any("Radius of allocated Keystone" in line for n in build.nodes if n in data.tree.nodes for line in data.tree.nodes[n].stats):
        found |= {k for n in build.nodes for k in data.wide.get(n, ())}
    return found


def _tree(data: GameData, build: Build, own: Build | None):
    nodes = data.tree.nodes
    same = own is not None and (own.character, own.ascendancy) == (build.character, build.ascendancy)
    if data.classes.get(build.ascendancy) != build.character and not same:
        yield f"{build.ascendancy} is not an ascendancy of {build.character}"
        return
    before = own.nodes if own else frozenset()
    unknown = [n for n in build.nodes - before if n not in nodes]
    if unknown:
        yield f"unknown passives {unknown[:3]}"
        return
    have, had = ({n for n in some if n in nodes} for some in (build.nodes, before))
    asc_points = sum(2 for at in (22, 38, 60, 75) if build.level >= at)
    quests = (10, 12, 21, 28, 34, 44, 47, 51, 56, 59, 63, 65)          # each gives two points
    points = build.level - 1 + sum(2 for at in quests if build.level >= at)
    says = "\n".join(line for n in have for line in nodes[n].stats)
    points += sum(int(n) for n in re.findall(r"Grants (\d+) Passive Skill Point", says))
    elsewhere = [data.starts.get(name) for name in re.findall(r"Passive Skills from the (\w+)'s starting point", says)]
    # Some jewels let their owner take passives that hang on nothing.
    jewel_gone = own is not None and any(i.unique and dict(build.jewels).get(n) != i for n, i in own.jewels)
    for name, world, limit, start in (
        ("passive", "", points, data.starts.get(build.character)),
        ("ascendancy", data.worlds.get(build.ascendancy, build.ascendancy) or "none", asc_points,
         data.starts.get(build.ascendancy)),
    ):
        owned, earlier = ({n for n in some if bool(nodes[n].ascendancy) == bool(world)} for some in (have, had))
        if any(nodes[n].ascendancy != world for n in owned - earlier):
            yield "passives of a foreign ascendancy"
        if any(nodes[n].kind == "start" and n != start for n in owned - earlier):
            yield "walks through the start of another class"
        used, paid = (sum(1 for n in some if not nodes[n].free and nodes[n].kind != "start")
                      for some in (owned, earlier))
        if used > max(limit, paid):
            yield f"{used} {name} points, only {max(limit, paid)} exist at level {build.level}"
        parents, others = (Counter(nodes[n].parent for n in some if nodes[n].parent) for some in (owned, earlier))
        if any(count > max(1, others[parent]) for parent, count in parents.items()):
            yield "two answers to the same choice"
        for other in elsewhere if not world else ():
            owned = owned - _flood(data.tree.links, owned, other)
        loose = _loose(data.tree.links, owned, start) - (_without_path(data, build) if not world else set())
        if loose - _loose(data.tree.links, earlier, start) or (loose and jewel_gone):
            yield f"{name} tree is not connected"
    for node in have - had:
        if any(other not in have for other in nodes[node].needs):
            yield f"{nodes[node].name} stays closed without {' and '.join(nodes[n].name for n in nodes[node].needs if n in nodes)}"
    options, attributes = (set(own.options), set(own.attributes)) if own else (set(), set())
    for node, choice in build.options:
        if node not in before and (node, choice) in options:
            continue                    # the player's choice of a campaign reward, no passive of the build
        if choice in data.rewards.get(node, {}):
            continue
        if node not in build.nodes or ((node, choice) not in options and choice not in nodes[node].options):
            yield f"impossible choice {choice} on an ascendancy passive"
    open_before = had - {node for node, _ in options}
    for node in have - {node for node, _ in build.options} - open_before:
        if nodes[node].options and nodes[node].kind != "attribute":
            yield f"no choice made on {nodes[node].name}"
    for node, choice in build.attributes:
        if node not in build.nodes or ((node, choice) not in attributes and (
                nodes[node].kind != "attribute" or choice not in ("Strength", "Dexterity", "Intelligence")
                and data.attribute_openers.get(choice) not in build.nodes)):
            yield "attribute chosen on a passive that offers none"


def _gems(data: GameData, build: Build, goal, own: Build | None):
    theirs = own.groups if own else ()
    before = Counter(g.skill for g in theirs)
    bought = {s for g in theirs for s in g.supports}
    for name, count in Counter(g.skill for g in build.groups).items():
        if count > max(1, before[name]) and any(g.role == "buff" and g.skill == name for g in build.groups):
            yield f"{name} is used twice"
    worn, had = ({i.unique or i.base for _, i in b.items} if b else set() for b in (build, own))
    for group in build.groups:
        skill = data.skills.get(group.skill)
        if skill and skill.granted_by and worn.isdisjoint(skill.granted_by) \
                and (group not in theirs or not had.isdisjoint(skill.granted_by)):
            if not any(n in build.nodes and dict(build.options).get(n, "") == option for n, option in skill.granted_at):
                yield f"{group.skill} only comes from {' or '.join(skill.granted_by)}, which is not worn"
        if skill and skill.granted_at and not skill.granted_by and group not in theirs and not any(
                n in build.nodes and dict(build.options).get(n, "") == option for n, option in skill.granted_at):
            yield f"no passive grants {group.skill}"
        if group not in theirs:
            old = next((g for g in theirs if g.skill == group.skill), None)
            yield from _group(data, build.level, goal, group, old, bought)
    gems = [sum(not re.match(r"[^>]*source=", g.raw) for g in groups) for groups in (build.groups, theirs)]
    if gems[0] > max(9, gems[1]):
        yield f"{gems[0]} skill gems, a character has nine places"
    sources = [g.skill for g in build.groups if g.role == "source"]
    if sum(g.trigger == "Blasphemy" for g in build.groups) > 1:
        yield "two Blasphemy gems"
    if sum(g.skill.endswith(" Banner") and g not in theirs for g in build.groups) > 1:
        yield "only one banner can stand"
    totem = build.main.trigger in ("Spell Totem", "Ancestral Warrior Totem")
    if len(sources) != (totem or build.main.trigger.startswith(("Cast on", "Elemental Invocation"))) \
            or any(not (data.skills[s].charges or totem and data.skills[s].fuels) for s in sources):
        yield "nobody knows what triggers the main skill"
    lineage, twice = (Counter(s for g in groups for s in g.supports if s in data.supports and data.supports[s].lineage)
                      for groups in (build.groups, theirs))
    lineage.update(g.trigger for g in build.groups if g.trigger in data.supports and data.supports[g.trigger].lineage)
    for name, count in lineage.items():
        if count > max(1, twice[name]):
            yield f"{name} is one of a kind but used {count} times"


def _group(data: GameData, level: int, goal, group, old, bought):
    """One group of gems. ``old`` is what the player had around the same skill."""
    skill = data.skills.get(group.skill)
    if skill is None and old is None:
        yield f"unknown skill {group.skill}"
        return
    if old is None and skill.level_req > level:
        yield f"{group.skill} needs level {skill.level_req}"
    usual = old is None or group.level > old.level
    if usual and data.gem_levels and 1 <= group.level <= 20 and data.gem_levels[group.level - 1] > level:
        yield f"{group.skill} of level {group.level} needs character level {data.gem_levels[group.level - 1]}"
    if usual and group.trigger in data.skills and data.skills[group.trigger].level_req > level:
        yield f"{group.trigger} needs level {data.skills[group.trigger].level_req}"
    if not 1 <= group.level <= max(20, old.level if old else 0) \
            or not 0 <= group.quality <= max(20, old.quality if old else 0):
        yield f"{group.skill} has an impossible gem level or quality"
    if old and skill and group.part != old.part and group.part not in skill.usable:
        yield f"{group.skill} is counted with a part that does not hit in normal use"
    before = old.supports if old else ()
    if group.trigger and (group.role != ("buff" if group.trigger == "Blasphemy" else "main") or not skill or group.trigger not in (*skill.triggers, skill.inside)):
        yield f"{group.trigger} cannot trigger {group.skill}"
    if skill and skill.inside and group.trigger != skill.inside:
        yield f"{group.skill} needs {skill.inside}"
    if len(group.supports) > max(4 if group.trigger else 5, len(before)):
        yield f"{group.skill} has {len(group.supports)} supports"
    for name in group.supports:
        support = data.supports.get(name)
        if name not in before and (support is None or not any(name in data.fits.get(s, ()) for s in (group.skill, group.trigger))):
            yield f"{name} cannot support {group.skill}"
            continue
        if support is None:
            continue
        for other in group.supports:
            if other in support.conflicts and not (name in before and other in before):
                yield f"{name} refuses a skill with {other}"
        if name in bought:
            continue
        if support.level_req > level:
            yield f"{name} needs level {support.level_req}"
        if support.lineage and _too_expensive(support.price, goal):
            yield f"{name} is too expensive"
    families, earlier = (Counter(data.supports[n].family or n for n in names if n in data.supports)
                         for names in (group.supports, before))
    for name, count in families.items():
        if count > max(1, earlier[name]):
            yield f"{count} supports of the kind {name} on {group.skill}"


# budget -> most divine orbs for one thing, most affixes of a good tier on a rare item
ALLOWED = {"cheap": (1, 1), "medium": (10, 2), "high": (100, 3), "none": (10, 2)}


def _allowed(goal) -> tuple[float, int] | None:
    """The budget, or what somebody chose instead. None: everything goes."""
    price, good = ALLOWED.get(goal.budget, (float("inf"), 5)) if goal else (float("inf"), 5)
    if goal is None or goal.budget not in ALLOWED and goal.price is None and goal.good is None and goal.total is None:
        return None
    price = price if goal.price is None else goal.price
    return price if goal.total is None else min(price, goal.total), good if goal.good is None else goal.good


def _too_expensive(price, goal) -> bool:
    most = _allowed(goal)
    return most is not None and (price is None or price > most[0])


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


def _sockets(base, item: Item, old: Item | None) -> int:
    """How many runes fit. The player's item can have more sockets than its base usually has."""
    found = re.search(r"^\s*Sockets:(.*)$", item.raw, re.M)
    real = found[1].split().count("S") if found else 0
    fixed = real and re.search(r"^\s*(Twice )?Corrupted\s*$", item.raw, re.M)
    return max(real if fixed else max(base.sockets, real), len(old.runes) if old else 0)


def _items(data: GameData, build: Build, goal, own: Build | None):
    kinds = {"Weapon 1": ("Weapon",), "Weapon 2": ("Offhand", "Weapon"), "Ring 1": ("Ring",),
             "Ring 2": ("Ring",), "Ring 3": ("Ring",), **{slot: ("Rune",) for slot in BODY_RUNES}}
    says = "\n".join(line for n in build.nodes if n in data.tree.nodes for line in data.tree.nodes[n].stats)
    there = {*SLOTS, *(("Ring 3",) if "+1 Ring Slot" in says else ()), *(BODY_RUNES if "tattoo Runes onto your body" in says else ())}
    body = build.item("Body Armour")
    if "Can only use a Normal Body Armour" in says and body and body.rarity != "NORMAL" and (own is None or body != own.item("Body Armour")):
        yield f"Body Armour: only a normal one can be worn, not {body.title}"
    had = dict(own.all_items()) if own else {}
    for where, item in build.all_items():
        # What the player had of it: the same item, preferably from the same place.
        mine = [i for i in (had.get(where), *had.values()) if i and item.raw and _bare(i) == _bare(item)]
        old = mine[0] if mine else None
        moved = old is None or where not in had or _bare(had[where]) != _bare(item)
        base = data.bases.get(item.base)
        if base is None:
            if item != old:
                yield f"{where}: unknown base {item.base}"
            continue
        if moved:
            jewel = where.startswith("Jewel")
            if not jewel and where not in there:
                yield f"there is no slot {where}"
            if base.slot not in (("Jewel",) if jewel else kinds.get(where, (where,))):
                yield f"{where}: {item.base} does not go there"
            if base.level_req > build.level:
                yield f"{where}: {item.base} needs level {base.level_req}"
            if base.forged_from and not item.raw and not (goal and goal.exotic):
                yield f"{where}: {item.base} is too hard to get"
        if where in BODY_RUNES and not item.raw:
            kinds_there = [r for kind in data.body_runes.get(where, ()) for r in kind]
            if item.base not in kinds_there or item.runes or item.affixes:
                yield f"{where}: {item.base} cannot be tattooed there"
            if _too_expensive(data.rune_prices.get(item.base), goal):
                yield f"{where}: {item.base} is too expensive"
            continue
        if item.rarity == "NORMAL" and item.affixes:
            yield f"{where}: affixes on a normal item"
        if item.anoint and (old is None or item.anoint != old.anoint):
            if base.slot != "Amulet" or item.anoint not in data.anoints:
                yield f"{where}: impossible anoint {item.anoint}"
            if _too_expensive(data.anoint_prices.get(item.anoint), goal):
                yield f"{where}: the anoint {item.anoint} is too expensive"
        if len(item.runes) > _sockets(base, item, old):
            yield f"{where}: more runes than sockets"
        for rune in (Counter(item.runes) - Counter(old.runes if old else ())).elements():
            if not any(rune in kind for kind in data.rune_kinds(item.base)):
                yield f"{where}: {rune} does not fit"
            if data.rune_levels.get(rune, 0) > build.level:
                yield f"{where}: {rune} needs level {data.rune_levels[rune]}"
            if _too_expensive(data.rune_prices.get(rune), goal):
                yield f"{where}: {rune} is too expensive"
        if not item.raw:                # one with a text is the player's, or _player has reported it
            yield from _made(data, where, item, base, build.level, goal)
    yield from _together(data, build, own)


def _made(data: GameData, where, item: Item, base, level, goal):
    """An item the search came up with."""
    if item.rarity != "UNIQUE":
        if not base.craftable:
            yield f"{where}: {item.base} exists only as a unique"
        elif item.base.startswith("Time-Lost") and _allowed(goal) and _allowed(goal)[0] <= 1:
            yield f"{where}: {item.base} is too expensive"
        else:
            yield from _affixes(data, where, item, base, level, goal)
        return
    unique = data.uniques.get(item.unique)
    if unique is None or item.base not in (unique.base, *(f.base for f in unique.forged)):
        yield f"{where}: there is no {item.unique} on {item.base}"
        return
    if unique.level_req > level:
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
    if goal and (goal.budget == "none" or not goal.uniques):
        yield f"{where}: {unique.name} is a unique"
    if _allowed(goal) and goal.listed and _hard_to_find(unique, item):
        yield f"{where}: hardly anyone sells {unique.name} like this"
    prices = {f.base: f.price for f in unique.forged} | {unique.base: unique.price}
    if _too_expensive(prices[item.base], goal):
        yield f"{where}: {unique.name} is too expensive"


def _limited_runes(data: GameData, build: Build | None) -> dict[str, list[str]]:
    together: dict[str, list[str]] = {}
    for where, item in build.all_items() if build else ():
        for rune in item.runes + ((item.base,) if where in BODY_RUNES else ()):
            if rune in data.rune_limits:
                together.setdefault(data.rune_limits[rune][0], []).append(rune)
    return together


def _in_the_air(data: GameData, build: Build | None) -> set[int]:
    """Jewels without an allocated socket."""
    nodes = data.tree.nodes
    return {n for n, _ in build.jewels if n not in build.nodes or n not in nodes or nodes[n].kind != "socket"} \
        if build else set()


def _together(data: GameData, build: Build, own: Build | None):
    """What counts for all items at once."""
    before = _limited_runes(data, own)
    for kind, used in _limited_runes(data, build).items():
        limit = data.rune_limits[used[0]][1]
        if len(used) > max(limit, len(before.get(kind, ()))):
            yield f"only {limit} of these runes per character: {', '.join(used)}"
    uniques, earlier = (Counter(i.unique for _, i in b.all_items() if i.unique) if b else Counter()
                        for b in (build, own))
    for name, count in uniques.items():
        if name in data.uniques and count > max(data.uniques[name].limit, earlier[name]):
            yield f"{name} is worn {count} times"
    if _in_the_air(data, build) - _in_the_air(data, own):
        yield "jewel without an allocated socket"
    if own is None or not _settled(data, build, own):
        yield from _weapons(data, build)


def _settled(data: GameData, build: Build, own: Build) -> bool:
    """The same kinds of weapons as before, and still every keystone that may allow them."""
    keystones = {n for n in own.nodes if n in data.tree.nodes and data.tree.nodes[n].kind == "keystone"}
    return keystones <= build.nodes and all(
        (build.item(hand) and build.item(hand).base) == (own.item(hand) and own.item(hand).base)
        for hand in ("Weapon 1", "Weapon 2"))


def _hold(right, left, passives: str) -> bool:
    """What two hands can hold, written down once more on its own."""
    big = ("Two Hand Axe", "Two Hand Mace", "Two Hand Sword")
    giant = "Two-Handed Axes, Maces and Swords in one hand" in passives
    if re.search(rf"equip an? (non-Unique )?{left.weapon} while wielding an? {right.weapon}\b", passives):
        return True
    if right.weapon == "Bow" or left.weapon == "Quiver":
        return right.weapon == "Bow" and left.weapon == "Quiver"
    if any(b.two_handed and not (giant and b.weapon in big) for b in (right, left)):
        return False
    if left.slot == "Offhand":
        return True
    if "Sceptre" in (left.weapon, right.weapon):
        return right.weapon != "Sceptre"
    kinds = {b.weapon.replace("One Hand ", "").replace("Two Hand ", "") for b in (right, left)}
    return len(kinds) == 1 and not kinds & {"Wand", "Spear"}


def _weapons(data: GameData, build: Build):
    main, other = build.item("Weapon 1"), build.item("Weapon 2")
    if main and main.base in data.bases:
        weapon = data.bases[main.base]
        for group in build.groups:
            wanted = data.skills[group.skill].weapons if group.role in ("main", "source", "buff") and group.skill in data.skills else ()
            if wanted and weapon.weapon not in wanted:
                yield f"{group.skill} does not work with a {weapon.weapon}"
        if other and other.base in data.bases:
            if not _hold(weapon, data.bases[other.base], "\n".join(
                    line for n in build.nodes if n in data.tree.nodes for line in data.tree.nodes[n].stats)):
                yield f"{other.base} cannot be held beside {main.base}"
    elif data.skills.get(build.main.skill) and data.skills[build.main.skill].weapons - {"None"}:
        yield f"{build.main.skill} needs a weapon"


def _affixes(data: GameData, where, item, base, level, goal):
    rules, good = data.rules, 0
    known = [data.mods[a.mod] for a in item.affixes if a.mod in data.mods]
    grown = data.born.get(item.base, {}) if goal and goal.exotic else {}
    if len(known) < len(item.affixes) or any(m.id not in data.base_mods.get(item.base, ()) and m.id not in grown for m in known):
        yield f"{where}: an affix that cannot roll on {item.base}"
    if len({grown[m.id] for m in known if m.id in grown}) > 1:
        yield f"{where}: affixes from two branches of the Genesis tree"
    if len({m.group for m in known}) < len(known):
        yield f"{where}: the same affix twice"
    for first in known:
        if any(first is not m and first.brings & m.barred and m.brings & first.barred for m in known):
            yield f"{where}: affixes that exclude each other"
            break
    total, side = (3, 2) if base.slot == "Jewel" else (rules.max_affixes, rules.per_side)
    before = sum(1 for m in known if m.prefix)
    if len(known) > total or before > side or len(known) - before > side:
        yield f"{where}: too many affixes"
    for slot, group in rules.must_have:
        if base.slot == slot and group not in {m.group for m in known} \
                and any(data.mods[i].group == group and int(data.mods[i].level * 0.8) <= level for i in data.base_mods.get(item.base, ())):
            yield f"{where}: without {group}"
    for affix, mod in zip(item.affixes, known):
        if affix.roll != rules.roll:
            yield f"{where}: a roll that is not the middle"
        if mod.level > rules.item_level:
            yield f"{where}: affix needs item level {mod.level}"
        if int(mod.level * 0.8) > level:
            yield f"{where}: affix needs level {int(mod.level * 0.8)}"
        tiers = [data.mods[i].level for i in (*data.base_mods.get(item.base, ()), *grown)
                 if data.mods[i].family == mod.family]
        if len(tiers) >= rules.skip_best_tier_from and mod.level == max(tiers):
            yield f"{where}: best tier affix"
        above = sum(1 for tier in tiers if tier > mod.level)
        good += above < (3 if len(tiers) >= 6 else 2 if len(tiers) >= 3 else len(tiers) - 1)
    if _allowed(goal) and good > _allowed(goal)[1]:
        yield f"{where}: {good} affixes of a good tier"


# The estimates for rare items once more, see the table in docs/PROBLEMS.md.
WANTED = ("GemLevel", "BaseSpirit", "AttackSpeed", "CastSpeed", "CriticalStrikeMultiplier", "AdditionalArrow")


def _worth(data: GameData, item: Item) -> float:
    """What a rare item costs, by estimate."""
    base, mods = data.bases[item.base], [data.mods[a.mod] for a in item.affixes if a.mod in data.mods]
    if not mods:
        return 0.0
    if base.slot == "Jewel":
        return {1: 0.05, 2: 0.3}.get(len(mods), 1.0) + (3.0 if item.base.startswith("Time-Lost") else 0.0)
    strong = []
    for mod in mods:
        tiers = [data.mods[i].level for i in data.base_mods.get(item.base, ()) if data.mods[i].family == mod.family]
        above = sum(1 for tier in tiers if tier > mod.level)
        if above < (3 if len(tiers) >= 6 else 2 if len(tiers) >= 3 else len(tiers) - 1):
            strong.append(mod.group)
    price = {0: 0.05, 1: 0.3, 2: 3.0, 3: 30.0, 4: 150.0}.get(len(strong), 500.0)
    return 3 * price if any(word in group for word in WANTED for group in strong) else price


def _whole(data: GameData, build: Build, goal, own: Build | None):
    """Everything the player has to buy, together."""
    if goal is None or goal.total is None:
        return
    had, prices = dict(own.all_items()) if own else {}, []
    for where, item in build.all_items():
        old = next((i for i in (had.get(where), *had.values()) if i and item.raw and _bare(i) == _bare(item)), None)
        if item.base not in data.bases or where in BODY_RUNES:
            prices += [] if item.raw else [data.rune_prices.get(item.base)]
            continue
        prices += [data.rune_prices.get(r) for r in (Counter(item.runes) - Counter(old.runes if old else ())).elements()]
        if item.anoint and not (old and old.anoint == item.anoint):
            prices.append(data.anoint_prices.get(item.anoint))
        if not item.raw:
            unique = data.uniques.get(item.unique)
            on_base = {f.base: f.price for f in unique.forged} if unique else {}
            prices.append(on_base.get(item.base, unique.price) if unique else _worth(data, item))
    there = {name for g in own.groups for name in (*g.supports, g.trigger)} if own else set()
    prices += [data.supports[name].price for g in build.groups for name in (*g.supports, g.trigger)
               if name in data.supports and data.supports[name].lineage and name not in there]
    spent = sum(p or 0.0 for p in prices)           # that something has no price at all is reported where it is worn
    if spent > goal.total + 0.005:
        yield f"{'everything new' if own else 'the whole build'} costs about {spent:.2f} divine, allowed are {goal.total:g}"
