"""Making gear for a build, from what can really drop.

Nothing here knows a real player's item. Every item is put together from the
affixes its base can roll, under limits that are the same for every build, or
it is a unique with middle rolls.
"""
from __future__ import annotations

import re
from dataclasses import replace

from ..gamedata import CHEAP, FREEING, OFFERS, RADIUS, for_sale, limits
from ..model import BODY_RUNES, Item
from ..realism import price_factor
from .core import Search, State, better, gain
from .home import corrupted, mirrored

BASES = 3            # bases per slot that get a full set of affixes
FRONT = 8            # affixes that are measured again after each choice


def place(search: Search, build, where, item: Item | None):
    """Put an item on; takes off what cannot be worn together with it."""
    if isinstance(where, int):
        old, build = worn(build, where), build.with_jewel(where, item)
        return search.data.settled(build) if old and old.unique in FREEING and not search.home else build
    build = build.with_item(where, item)
    if where == "Weapon 1" and not search.data.hands_fit(item, build.item("Weapon 2"), build.nodes):
        build = build.with_item("Weapon 2", None)
    return build


def slot_name(where) -> str:
    return f"Jewel {where}" if isinstance(where, int) else where


def worn(build, where) -> Item | None:
    return dict(build.jewels).get(where) if isinstance(where, int) else build.item(where)


def places(search: Search, build) -> list:
    sockets = [n for n in sorted(build.nodes) if search.data.tree.nodes[n].kind == "socket"]
    return [s for s in search.data.slots(build)
            if s in BODY_RUNES or search.data.bases_for(s, build, search.evaluate.goal) or search.data.givers(s, build)] + sockets


def fit(search: Search, state: State, where) -> State:
    """Best self-made or unique item for one place, or what the player has for it."""
    item = worn(state.build, where)
    if item is not None and item.own and where not in BODY_RUNES:
        state = runes(search, state, where)
    if where in search.locks.slots:
        return state
    state = craft(search, _own(search, state, where), where)
    return uniques(search, state, where)[0]


def _own(search: Search, state: State, where) -> State:
    """Back to an item of the player that was given up on the way."""
    if not search.home:
        return state
    ideas = [place(search, state.build, where, i) for i in search.home.spare(state.build, where)]
    return search.best(state, [b for b in ideas if search.home.allows(b)])


def _anoint_of(search: Search, old: Item | None) -> str:
    """The anoint of the player's amulet that a new one can get as well."""
    data, name = search.data, old.anoint if old and search.home else ""
    there = name in data.anoints and data.affordable(data.anoint_prices.get(name), search.evaluate.goal)
    return name if there else ""


def _same_anoint(search: Search, state: State, where, old: Item | None) -> State:
    name = _anoint_of(search, old)
    if not name:
        return state
    item = replace(worn(state.build, where), anoint=name)
    return search.best(state, [place(search, state.build, where, item)])


def stripped(search: Search, build, where):
    """A plain item in place of the one that is worn, to start over from there. It is of
    a base that can be made, an own item or a unique may be of another."""
    if not search.home:
        base = search.data.bases[build.item(where).base]
        # A base that only uniques have is no start for a rare item. For the ordinary ones that is as it always was.
        name = base.forged_from if base.forged_from and not base.craftable else base.name
        return build.with_item(where, search.data.plain(name, build.level))
    old, bases = build.item(where), [b.name for b in search.data.bases_for(where, build, search.evaluate.goal)]
    if old is None or not bases:
        return build
    new = search.data.plain(old.base if old.base in bases else bases[0], build.level)
    return place(search, build, where, replace(new, anoint=_anoint_of(search, old)))


def body_rune(search: Search, state: State, where) -> State:
    """The best rune for one place in the body."""
    data = search.data
    choices = data.runes_for(where, search.evaluate.goal, state.build.level)
    bare = state.build.with_item(where, None)
    return search.best(state, [bare.with_item(where, Item(r, "NORMAL")) for r in choices if data.rune_free(r, bare)])


def sample_extras(search: Search, state: State) -> dict[int, tuple[tuple[str, Item], ...]]:
    """Passive that opens slots -> something good for them. Without it such a passive looks worthless."""
    data, found = search.data, dict(search.memo.get("extras", {}))
    world = data.world(state.build.ascendancy)
    for node in sorted(set(data.openers.values())):
        slots = [s for s, opener in data.openers.items() if opener == node]
        if node in state.build.nodes:
            found[node] = tuple((s, state.build.item(s)) for s in slots if state.build.item(s))
        if node in found or data.tree.nodes[node].ascendancy != world:
            continue
        new = search.state(state.build.with_nodes(state.build.nodes | {node}))
        for slot in slots:
            new = craft(search, new, slot)
        found[node] = tuple((s, new.build.item(s)) for s in slots if new.build.item(s))
    return found


def craft(search: Search, state: State, where, only=None) -> State:
    data = search.data
    if where in BODY_RUNES:
        return body_rune(search, state, where)
    bases = [b for b in data.bases_for(slot_name(where), state.build, search.evaluate.goal) if not only or b.name in only]
    if not only:                # jewels with a radius have a move of their own, but one that is there gets its chance
        now = worn(state.build, where)
        bases = [b for b in bases if RADIUS not in b.tags or now and now.base == b.name]
    if not bases:
        return state
    level = state.build.level
    plain = [(b, place(search, state.build, where, data.plain(b.name, level))) for b in bases]
    rated = sorted(zip(search.states([b for _, b in plain]), plain),
                   key=lambda r: (-r[0].score, r[1][0].name))
    best = state
    pools: dict[tuple, list[str]] = {}
    for start, (base, _) in rated[:BASES] + [r for r in rated[BASES:] if RADIUS in r[1][0].tags]:
        mods = data.rollable(base.name, level, search.evaluate.goal)
        pool = pools.get(tuple(sorted(mods)))
        new, order = _affixes(search, start, where, mods, pool)
        pools[tuple(sorted(mods))] = order
        new = _same_anoint(search, runes(search, new, where), where, worn(state.build, where))
        if better(new, best):
            best = new
    return best


def weapon_kinds(search: Search, state: State) -> list[tuple[str, State]]:
    """Every other kind of weapon with its best plain base, the most promising first. A plain
    wand is worth nothing and a plain sceptre brings Spirit and resistances, so each is judged
    by the damage with the one affix that helps most. Other items can make up for resistances."""
    data, now = search.data, state.build.item("Weapon 1")
    worn_kind = data.bases[now.base].weapon if now else ""
    kinds: dict[str, list[State]] = {}
    bases = [b for b in data.bases_for("Weapon 1", state.build, search.evaluate.goal) if b.weapon != worn_kind]
    for base, new in zip(bases, search.states([place(search, state.build, "Weapon 1", data.plain(b.name, state.build.level)) for b in bases])):
        if new.verdict.dps > 0:
            kinds.setdefault(base.weapon, []).append(new)
    ranked = []
    for kind in sorted(kinds):
        start = max(kinds[kind], key=lambda s: (s.verdict.dps, s.score))
        item = start.build.item("Weapon 1")
        made = [_with_affix(search, item, mod, state.build.level) for _, mod in sorted(data.rollable(item.base, state.build.level).items())]
        looks = search.states([place(search, start.build, "Weapon 1", i) for i in made if data.item_allowed(i, search.evaluate.goal)])
        ranked.append((max([start, *looks], key=lambda s: s.verdict.dps).verdict.dps, kind, start))
    ranked.sort(key=lambda r: (-r[0], r[1]))
    return [(kind, start) for _, kind, start in ranked]


def switch_weapon(search: Search, start: State) -> State:
    """Finish the plain weapon of ``start``, and let everything else make up for what the old one gave."""
    now = craft(search, start, "Weapon 1", {start.build.item("Weapon 1").base})
    for where in places(search, now.build):
        if where != "Weapon 1" and where not in search.locks.slots and not isinstance(where, int):
            now = fit(search, now, where)
    return now


def _affixes(search: Search, state: State, where, mods, order):
    """Add the affix with the best gain until the item is full, then exchange."""
    data = search.data
    item = worn(state.build, where)
    total, _ = data.affix_room(item.base)

    def add(current: State, group: str):
        return _one_more(search, current.build, where, worn(current.build, where), mods[group])

    key = "affixes", slot_name(where) if not isinstance(where, int) else RADIUS if RADIUS in data.bases[item.base].tags else "Jewel"
    if order is None:
        groups = search.shortlist(key, sorted(mods), 12, 4)
        ideas = [(g, b) for g in groups if (b := add(state, g)) is not None]
        rated = zip(search.states([b for _, b in ideas]), ideas)
        order = [g for _, (g, _) in sorted(rated, key=lambda r: (-r[0].score, r[1][0]))]
        search.remember(key, order)
    queue = list(order)
    for _ in range(total - len(item.affixes)):
        ideas = []
        for group in queue:
            build = add(state, group)
            if build is not None:
                ideas.append((group, build))
            if len(ideas) == FRONT:
                break
        if not ideas:
            break
        states = search.states([b for _, b in ideas])
        rated = sorted(zip(states, ideas), key=lambda r: (-r[0].score, r[1][0]))
        if not better(rated[0][0], state):
            break
        state = rated[0][0]
        used = rated[0][1][0]
        front = [g for _, (g, _) in rated if g != used]
        queue = front + [g for g in queue if g not in front and g != used]
    return _exchange(search, state, where, mods, queue[:FRONT]), order


def _with_affix(search: Search, item: Item, mod, level: int) -> Item:
    """One affix more, of a good tier only as long as the item may have one."""
    data = search.data
    if data.is_good(item.base, mod) and not data.good_left(item, search.evaluate.goal):
        mod = data.ordinary(item.base, mod, level)
    return replace(item, affixes=item.affixes + (data.affix(mod),))


def _one_more(search: Search, build, where, item: Item, mod):
    """The build with one affix more on this item, or None if the item cannot have it. Once the money for the
    whole build is gone it is an affix of an ordinary tier."""
    data = search.data
    new = _with_affix(search, item, mod, build.level)
    if not data.item_allowed(new, search.evaluate.goal):
        return None
    made = place(search, build, where, new)
    if search.evaluate.too_dear(made):
        plain = data.affix(data.ordinary(item.base, mod, build.level))
        made = place(search, build, where, replace(item, affixes=item.affixes + (plain,)))
    return made


def _other_tiers(search: Search, item: Item, mods, fixed, level: int) -> list[Item]:
    """The same affixes, but others of them are the good ones."""
    data, found = search.data, []
    best = {m.family: m for m in mods.values()}
    now = [(a, data.mods[a.mod]) for a in item.affixes if a not in fixed]
    weak = [(a, best[m.family]) for a, m in now if m.family in best and best[m.family] is not m]
    room = data.good_left(item, search.evaluate.goal)
    for affix, better_mod in weak:
        if room or not data.is_good(item.base, better_mod):
            found.append({affix: data.affix(better_mod)})
            continue
        found += [{affix: data.affix(better_mod), strong: data.affix(data.ordinary(item.base, m, level))}
                  for strong, m in now if data.is_good(item.base, m)]
    return [replace(item, affixes=tuple(swap.get(a, a) for a in item.affixes)) for swap in found]


def _exchange(search: Search, state: State, where, mods, queue) -> State:
    data = search.data
    while True:
        item = worn(state.build, where)
        ideas = []
        fixed = data.plain(item.base, state.build.level).affixes
        ideas += [place(search, state.build, where, i)
                  for i in _other_tiers(search, item, mods, fixed, state.build.level)]
        for old in item.affixes:
            if old in fixed:
                continue
            rest = replace(item, affixes=tuple(a for a in item.affixes if a is not old))
            ideas += [b for group in queue if (b := _one_more(search, state.build, where, rest, mods[group])) is not None]
        new_state = search.best(state, ideas)
        if new_state is state:
            return state
        state = new_state


def _sockets(search: Search, item: Item) -> int:
    """An own item may have more sockets than its base usually gets, and a corrupted
    one gets no others than it has."""
    line = re.search(r"^Sockets:(.*)", item.raw, re.M)
    there = max(len(item.runes), line[1].count("S") if line else 0)
    return there if corrupted(item) else max(there, search.data.bases[item.base].sockets)


def _exchange_runes(search: Search, state: State, where, choices, sockets: int) -> State:
    """Fill empty sockets and replace single runes, the others stay."""
    while True:
        item, ideas = worn(state.build, where), []
        for i in range(min(len(item.runes) + 1, sockets)):
            rest = item.runes[:i] + item.runes[i + 1:]
            bare = place(search, state.build, where, replace(item, runes=rest))
            ideas += [place(search, bare, where, replace(item, runes=rest[:i] + (r,) + rest[i:]))
                      for r in choices if r not in item.runes[i:i + 1] and search.data.rune_free(r, bare)]
        new = search.best(state, ideas)
        if new is state:
            return state
        state = new


def runes(search: Search, state: State, where) -> State:
    item = worn(state.build, where)
    data = search.data
    if item is None or mirrored(item):
        return state
    choices = data.runes_for(item.base, search.evaluate.goal, state.build.level)
    sockets = _sockets(search, item)
    if not choices or not sockets:
        return state
    if item.own:                        # its runes may be ones that nobody is offered
        state = _exchange_runes(search, state, where, choices, sockets)
        item = worn(state.build, where)
    current = place(search, state.build, where, replace(item, runes=()))
    now = search.state(current)
    for _ in range(sockets):
        have = worn(now.build, where)
        ideas = [place(search, now.build, where, replace(have, runes=have.runes + (r,)))
                 for r in choices if data.rune_free(r, now.build)]
        new = search.best(now, ideas)
        if new is now:
            break
        now = new
    return now if better(now, state) else state


def sample_jewel(search: Search, state: State) -> Item | None:
    """A good ordinary jewel for this build, to know what a socket is worth."""
    tree = search.data.tree
    owned, _ = search.data.split(state.build)
    paths = tree.reach(owned, search.data.start_of(state.build), blocked=search.data.locked(state.build.nodes))
    sockets = [(len(p), n) for n, p in paths.items() if tree.nodes[n].kind == "socket"]
    if not sockets:
        return None
    node = min(sockets)[1]
    with_socket = search.state(state.build.with_nodes(state.build.nodes | {node}))
    made = craft(search, with_socket, node)
    return dict(made.build.jewels).get(node)


def anoint(search: Search, state: State) -> State:
    """Oils let the amulet give one more notable passive."""
    item = state.build.item("Amulet")
    if item is None or not search.data.anoints or corrupted(item) or mirrored(item):
        return state
    owned = {search.data.tree.nodes[n].name for n in state.build.nodes}
    ideas = search.shortlist("anoints", [
        n for n in search.data.anoints
        if n not in owned and search.data.affordable(search.data.anoint_prices.get(n), search.evaluate.goal)], 30, 10)
    states = search.states([place(search, state.build, "Amulet", replace(item, anoint=n)) for n in ideas])
    ranked = sorted(zip(states, ideas), key=lambda r: (-r[0].score, r[1]))
    search.remember("anoints", [n for _, n in ranked])
    return ranked[0][0] if ranked and better(ranked[0][0], state) else state


def _pick_variants(search: Search, state: State, where) -> list[tuple[State, Item]]:
    """Uniques with freely rolled properties: pick one property after the other."""
    data, goal, found = search.data, search.evaluate.goal, []
    for item in data.free_uniques_for(slot_name(where), state.build, goal):
        unique = data.uniques[item.unique]
        pool = search.shortlist(("pool", unique.name), unique.pool, 25, 10)
        best = None
        for _ in range(unique.chosen):
            have = best[1].choices if best else ()
            ideas = [replace(item, choices=have + (p,)) for p in pool if unique.fits(have, p)
                     and (not for_sale(goal) or unique.offers(have + (p,)) >= OFFERS)]
            states = search.states([place(search, state.build, where, i) for i in ideas])
            if not states:
                break
            ranked = sorted(zip(states, ideas), key=lambda r: (-r[0].score, r[1].choices))
            search.remember(("pool", unique.name), [i.choices[-1] for _, i in ranked])
            best = ranked[0]
        if best:
            found.append(best)
    return found


def uniques(search: Search, state: State, where) -> tuple[State, list[tuple[float, Item]]]:
    """Best unique as the build stands, and all of them ranked for bigger moves."""
    data = search.data
    key = "uniques", slot_name(where) if not isinstance(where, int) else "Jewel"
    items = data.uniques_for(slot_name(where), state.build, search.evaluate.goal)
    names = search.shortlist(key, sorted({i.unique for i in items}), 12, 6)
    items = [i for i in items if i.unique in names]
    states = search.states([place(search, state.build, where, i) for i in items])
    for picked, item in _pick_variants(search, state, where):
        states.append(picked)
        items.append(item)
    ranked = sorted(((gain(s, state), i) for s, i in zip(states, items)),
                    key=lambda r: (-r[0], r[1].unique, r[1].choices))
    search.remember(key, [i.unique for _, i in ranked])
    best = state
    for new in states:
        if better(new, best):
            best = new
    if best is not state:
        best = _same_anoint(search, runes(search, best, where), where, worn(state.build, where))
    return best, ranked


def _savings(search: Search, build) -> list[tuple[object, object]]:
    """(what it is about, a way to change a build) for everything that could be had for less."""
    data, home, found = search.data, search.home, []

    def put(where, new):                # what was changed before can have taken the item away
        found.append((where, lambda b: b if worn(b, where) is None else place(search, b, where, new(worn(b, where)))))

    for where, item in (*build.items, *build.jewels):
        if where in search.locks.slots:
            continue
        spare = home.spare(build, where) if home else []
        if spare:
            put(where, lambda _, i=spare[0]: i)
        if item.anoint:
            put(where, lambda i: replace(i, anoint=""))
        if item.runes:
            put(where, lambda i: replace(i, runes=()))
        if item.own:
            continue
        if item.unique or isinstance(where, int) or where in BODY_RUNES:
            base = data.bases[item.base]
            new = data.plain(item.base, build.level) if base.craftable and not isinstance(where, int) and where not in BODY_RUNES else None
            put(where, lambda _, new=new: new)
            continue
        fixed = data.plain(item.base, build.level).affixes
        for affix in item.affixes:
            mod = data.mods[affix.mod]
            if affix not in fixed and data.is_good(item.base, mod):
                plain = data.affix(data.ordinary(item.base, mod, build.level))
                put(where, lambda i, old=affix, new=plain: replace(i, affixes=tuple(new if a == old else a for a in i.affixes)))
    for index, group in enumerate(build.groups):
        for name in group.supports if not group.raw else ():
            if name in data.supports and data.supports[name].lineage and name not in search.locks.supports:
                found.append((group.skill, lambda b, n=index, s=name: b.with_group(
                    n, b.groups[n].with_supports(o for o in b.groups[n].supports if o != s))))
    return found


def save(search: Search, state: State, limit: float | None = None) -> State:
    """Down to what the whole build may cost, or to less. What brings least for its money goes first."""
    evaluate = search.evaluate
    limit = evaluate.goal.total if limit is None else limit
    while limit is not None and (now := evaluate.cost(state.build)) > limit:
        ways = [(where, way, new) for where, way in _savings(search, state.build) if evaluate.cost(new := way(state.build)) < now
                and (search.home is None or search.home.allows(new))]
        worth = state.score / price_factor(now, evaluate.goal)
        rated = []
        for (where, way, new), after in zip(ways, search.states([new for *_, new in ways])):
            if after.score > 0 and worth > 0:
                cost = evaluate.cost(new)
                loss = 1 - after.score / price_factor(cost, evaluate.goal) / worth
                rated.append((loss / (now - cost), str(where), where, way))
        if not rated:
            break
        build, done = state.build, set()
        for *_, where, way in sorted(rated, key=lambda r: r[:2]):
            if where not in done and evaluate.cost(build) > limit:      # two things on one item do not save twice as much
                done.add(where)
                build = way(build)
        state = search.state(build)
    return state


def with_radius(search: Search, state: State, node: int) -> State:
    """A jewel that makes the passives around it stronger. Nobody finds one for a few exalted orbs."""
    names = {b.name for b in search.data.bases_for(slot_name(node), state.build, search.evaluate.goal) if RADIUS in b.tags}
    budget = limits(search.evaluate.goal)
    return craft(search, state, node, names) if names and (budget is None or budget.price > CHEAP) else state


def freeing(search: Search, build) -> list[tuple[int, Item]]:
    """Jewels that allow passives without a path, with the socket they would go into."""
    data, goal = search.data, search.evaluate.goal
    sockets = [n for n in sorted(build.nodes) if data.tree.nodes[n].kind == "socket"]
    found = []
    for node in sockets:
        for item in data.uniques_for(slot_name(node), build, goal):
            if item.unique == FREEING[1]:
                found.append((node, item))
    if sockets:
        weakest = search.rng.choice(sockets)
        found += [(weakest, replace(item, choices=(name,))) for item in data.free_uniques_for(slot_name(weakest), build, goal)
                  if item.unique == FREEING[0] for name in data.uniques[item.unique].pool if name in data.near]
    return found


def cheaper(state: State, search: Search) -> list[tuple[object, State]]:
    """For every unique that is not cheap the best cheap thing in its place, with
    everything else unchanged. ``search`` has to aim for the budget "cheap"."""
    found = []
    for where in places(search, state.build):
        item = worn(state.build, where)
        if item is None or not item.unique or item.own:
            continue
        if search.data.affordable(search.data.price_of(item), search.evaluate.goal):
            continue
        bare = search.state(place(search, state.build, where, None))
        new = fit(search, bare, where)
        if worn(new.build, where):
            found.append((where, new))
    return found


def fit_all(search: Search, state: State) -> State:
    for where in places(search, state.build):
        if not isinstance(where, int) or where in state.build.nodes:
            state = fit(search, state, where)
    return state
