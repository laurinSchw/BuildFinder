"""Spending passive and ascendancy points.

``grow`` always buys the path with the most score per point. Measuring every
path again after every step would be far too slow, so old measurements are
kept as an estimate and only the most promising ones are refreshed (lazy
greedy). ``rebuild`` tears out a part and grows it again, which finds what one
step at a time cannot.
"""
from __future__ import annotations

import math
import re
from itertools import combinations

from ..model import Build
from .core import BATCH, FULL_LOOK, Locks, Search, State, better, gain

BEAM = 8             # ascendancies in the making that grow on, after every pair was looked at
REACH = 9                    # longest path that is considered in one step
SILENT = 0.002
PAIR_POOL = 24               # 276 pairs
DULL = {"with", "your", "have", "from", "that", "increased", "reduced", "more", "less", "maximum",
        "chance", "skills", "skill", "damage", "rating", "gain", "level"}
HOPE = 2.0
HOPE_OF_ZERO = 0.0005        # worth a look once everything better is used up
TARGETS = ("notable", "keystone", "socket")


def spent(search: Search, build: Build, ascendancy: bool) -> int:
    return search.data.tree.cost(search.data.split(build)[ascendancy])


def free_points(search: Search, build: Build, ascendancy: bool) -> int:
    return search.points(build, ascendancy) - spent(search, build, ascendancy)


def _rooted(search: Search, build: Build, ascendancy: bool) -> tuple[frozenset[int], frozenset[int]]:
    """The passives that hang on the start, and all others. Some jewels allow passives
    without a connection. Those of a player stay, and nothing grows from them."""
    data = search.data
    owned = data.tree.connected(data.split(build)[ascendancy], data.start_of(build, ascendancy))
    return owned, build.nodes - owned


def legal(search: Search, build: Build) -> bool:
    """Some measurements are only a look at what could be, with passives that hang on nothing."""
    allowed = search.home.stray(search.home.build) if search.home else search.data.freed(build)
    loose = frozenset().union(*(search.data.split(build)[a] - _rooted(search, build, a)[0] for a in (False, True)))
    return loose <= allowed and all(free_points(search, build, a) >= 0 for a in (False, True))


def _paths(search: Search, build: Build, ascendancy: bool, limit: int):
    data = search.data
    owned, _ = _rooted(search, build, ascendancy)
    return data.tree.reach(owned, data.start_of(build, ascendancy),
                           ascendancy=data.world(build.ascendancy) if ascendancy else "", limit=limit,
                           blocked=data.locked(build.nodes))


def _ideas(search: Search, build: Build, ascendancy: bool, limit: int):
    """{target: path} worth a look: big nodes far away, small nodes next door."""
    tree = search.data.tree
    result = {}
    for node, path in _paths(search, build, ascendancy, limit).items():
        kind = tree.nodes[node].kind
        if kind in TARGETS or (len(path) <= 2 and tree.nodes[node].stats):
            result[node] = path
    if limit and not ascendancy and not search.home:
        for node in sorted(search.data.freed(build) - build.nodes):       # these need no path
            if tree.nodes[node].stats:
                result[node] = (node,)
    return result


def with_path(search: Search, build: Build, path) -> list[Build]:
    """The build plus a path; one version per choice if a node offers choices."""
    versions = [build.with_nodes(build.nodes | set(path))]
    for node in path:
        info = search.data.tree.nodes[node]
        if info.options:
            versions = [v.with_choice("options", node, o) for v in versions for o in info.options]
        if info.kind == "attribute":
            versions = [v.with_choice("attributes", node, _attribute(search, v, node)) for v in versions]
        if info.kind == "socket":
            jewels = search.home.spare(build, node) if search.home else []
            if search.memo.get("jewel"):
                jewels = [*jewels, search.memo["jewel"]]
            filled = [v.with_jewel(node, j) for v in versions for j in jewels]
            versions = [v for v in filled if not search.home or search.home.allows(v)] or versions
        if node in search.data.attribute_openers.values():          # worth nothing before attributes are given up for it
            versions += [_given_up(v, share) for v in versions for share in (0.4, 0.7, 1)]
        for slot, item in search.memo.get("extras", {}).get(node, ()):         # a slot that it opens is empty
            versions = [v if v.item(slot) or not _fits(search, v, item) else v.with_item(slot, item) for v in versions]
    return versions


def _given_up(build: Build, share: float) -> Build:
    """Damage instead of attributes, on a part of each."""
    for name in ("Strength", "Dexterity", "Intelligence"):
        nodes = [n for n, a in build.attributes if a == name]
        for node in nodes[:round(share * len(nodes))]:
            build = build.with_choice("attributes", node, "Damage")
    return build


def extras(search: Search, state: State) -> None:
    from . import gear
    search.memo["extras"] = gear.sample_extras(search, state)


def ascend(search: Search, state: State) -> State:
    """All big passives of the ascendancy chosen anew. Many pay off only in pairs, so every pair is measured,
    and the best ones grow on."""
    data, build = search.data, state.build
    owned, other = _rooted(search, build, True)
    keep = owned & search.locks.nodes
    base = build.with_nodes(other)
    if keep:
        base = force(search, base, sorted(keep))
        if base is None:
            return grow(search, state, ascendancy=True)
        for node, option in build.options:
            if node in base.nodes:
                base = base.with_choice("options", node, option)
    extras(search, state)
    best, beam, wide = state, [search.state(base)], True
    while True:
        ideas = {}
        for now in beam:
            free = free_points(search, now.build, True)
            # the answers to a choice cost nothing, so one step more than there are points
            for node, path in _paths(search, now.build, True, free + 1).items() if free >= 0 else ():
                if (data.tree.nodes[node].kind in TARGETS or data.tree.nodes[node].parent) and data.tree.cost(path) <= free:
                    ideas |= {b.key: b for b in with_path(search, now.build, path)}
        if not ideas:
            break
        ranked = sorted(search.states(ideas.values()), key=lambda s: (-s.score, s.build.key))
        top = ranked[0]
        if better(top, best) and not legal(search, top.build):
            top = search.state(_settled(search, top.build))
        if better(top, best) and legal(search, top.build):
            best = top
        beam, wide = ranked if wide else ranked[:BEAM], False
    return grow(search, best, ascendancy=True)


def _fits(search: Search, build: Build, item) -> bool:
    return search.data.bases[item.base].slot != "Rune" or search.data.rune_free(item.base, build)


def _attribute(search: Search, build: Build, node: int) -> str:
    """What the player chose there, or what most nodes have; ``fix_attributes`` tunes it."""
    if search.home and node in search.home.choices:
        return search.home.choices[node]
    chosen = [a for _, a in build.attributes]
    if search.data.attribute_openers.get("Damage") in build.nodes:
        return "Damage"
    return max(("Strength", "Dexterity", "Intelligence"), key=chosen.count) if chosen else "Intelligence"


def grow(search: Search, state: State, *, ascendancy: bool = False) -> State:
    # target -> last seen gain per point. What an earlier round saw is only a hint,
    # so it counts double: a passive that got better still gets its turn. One that did
    # nothing does not (mana before there is a buff that uses it). A search that starts
    # from a player's build has no other classes to make up for that, so now and then
    # it forgets all of it.
    worth = search.memo.setdefault("worth", {})
    if search.home and search.rng.random() < FULL_LOOK:
        worth.clear()
    known = {n: HOPE * v if v > 0 else HOPE_OF_ZERO for n, v in worth.items()}
    if not ascendancy and "jewel" not in search.memo:
        from . import gear                  # an empty socket is worth nothing
        search.memo["jewel"] = gear.sample_jewel(search, state)
    if ascendancy:
        extras(search, state)
    while True:
        free = free_points(search, state.build, ascendancy)
        if free <= 0:
            return state
        ideas = _ideas(search, state.build, ascendancy, min(free, REACH))
        ideas = {n: p for n, p in ideas.items() if search.data.tree.cost(p) <= free}
        state, moved = _step(search, state, ideas, known, worth)
        if not moved:
            return state


def _step(search: Search, state: State, ideas, known, worth) -> tuple[State, bool]:
    fresh: dict[int, tuple[float, State]] = {}

    def guess(node):
        return known.get(node, math.inf)

    while True:
        waiting = sorted((n for n in ideas if n not in fresh), key=lambda n: (-guess(n), n))
        best = max(fresh, key=lambda n: (fresh[n][0], -n), default=None)
        if best is not None and (not waiting or fresh[best][0] >= guess(waiting[0])):
            if fresh[best][0] > 0 and better(fresh[best][1], state):
                known.pop(best, None)
                return fresh[best][1], True
            return state, False
        if not waiting:
            return state, False
        # first round measures everything, later rounds only the front runners
        new = sum(1 for n in waiting if guess(n) == math.inf)
        size = max(new, BATCH)
        chosen = [n for n in waiting[:size] if guess(n) > 0]
        if not chosen:
            if best is not None and better(fresh[best][1], state):
                return fresh[best][1], True
            return state, False
        versions = [(n, b) for n in chosen for b in with_path(search, state.build, ideas[n])]
        for (node, _), new in zip(versions, search.states([b for _, b in versions])):
            points = max(1, search.data.tree.cost(ideas[node]))
            value = gain(new, state) / points
            if node not in fresh or value > fresh[node][0]:
                fresh[node] = (value, new)
        for node in chosen:
            known[node] = worth[node] = fresh[node][0]


def prune(search: Search, state: State, *, ascendancy: bool = False) -> State:
    """Give back what costs more than it brings: whatever hurts goes at once."""
    while True:
        builds = [b for _, b in _cuts(search, state.build, ascendancy)]
        new = search.best(state, builds)
        if new is state:
            return state
        state = new


def _cuts(search: Search, build: Build, ascendancy: bool):
    data = search.data
    owned, other = _rooted(search, build, ascendancy)
    start = data.start_of(build, ascendancy)
    result = []
    for node in sorted(owned - search.locks.nodes):
        if data.tree.nodes[node].kind in TARGETS or data.tree.nodes[node].stats:
            rest = data.tree.without(owned, start, node)
            if search.locks.nodes & owned <= rest:
                result.append((node, _settled(search, build.with_nodes(rest | other))))
    if not ascendancy and not search.home:
        loose = other & data.split(build)[0] - search.locks.nodes
        result += [(node, build.with_nodes(build.nodes - {node})) for node in sorted(loose)]
    return result


def _settled(search: Search, build: Build) -> Build:
    """Without what hangs on nothing, and with no more passives than points: one that brought some can be gone."""
    if search.home:
        return build
    data = search.data
    build = data.settled(build)
    while free_points(search, build, False) < 0:
        owned = data.split(build)[0]
        ends = [n for n in sorted(owned - search.locks.nodes) if sum(o in owned for o in data.tree.links[n]) <= 1]
        if not ends:
            break
        build = data.settled(build.with_nodes(build.nodes - {min(ends, key=lambda n: (data.tree.nodes[n].kind in TARGETS, n))}))
    return build


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", text.lower())} - DULL


def pair_up(search: Search, state: State, hint: str) -> State:
    """Two passives can both do nothing alone and a lot together, for example when
    an item asks for enough cold damage. Tries silent passives in twos, first
    those that speak of the same things as the item or keystone in ``hint``."""
    tree = search.data.tree
    free = free_points(search, state.build, False)
    ideas = _ideas(search, state.build, False, min(free, REACH)) if free > 1 else {}
    names = [n for n in ideas if tree.nodes[n].kind in TARGETS]
    states = search.states([with_path(search, state.build, ideas[n])[0] for n in names])
    silent = [n for n, s in zip(names, states) if abs(gain(s, state)) < SILENT]
    wanted = _words(hint)
    search.rng.shuffle(silent)
    silent.sort(key=lambda n: (-len(wanted & _words(" ".join(tree.nodes[n].stats))), len(ideas[n])))
    builds = []
    for a, b in combinations(silent[:PAIR_POOL], 2):
        path = tuple(dict.fromkeys(ideas[a] + ideas[b]))
        if tree.cost(path) <= free:
            builds.append(with_path(search, state.build, path)[0])
    return search.best(state, builds)


def rebuild(search: Search, state: State, share: float, *, ascendancy: bool = False,
            hint: str = "") -> State:
    """Tear out the weakest and some random parts, then grow again."""
    build = state.build
    if ascendancy:
        extras(search, state)
    cuts = _cuts(search, build, ascendancy)
    if not cuts:
        return grow(search, state, ascendancy=ascendancy)
    states = search.states([b for _, b in cuts])
    points = spent(search, build, ascendancy)
    worth = []
    for (node, cut), new in zip(cuts, states):
        saved = max(1, points - spent(search, cut, ascendancy))
        loss = -gain(new, state)
        worth.append((loss / saved * search.rng.uniform(0.3, 1.7), node))
    worth.sort()
    target = max(1, round(points * share))
    data = search.data
    owned, other = _rooted(search, build, ascendancy)
    start = data.start_of(build, ascendancy)
    loose = other & data.split(build)[0] if not ascendancy and not search.home else frozenset()
    keep = data.tree.cost(owned | loose) - target
    for _, node in worth:
        if data.tree.cost(owned | loose) <= keep:
            break
        if node in loose:
            loose, other = loose - {node}, other - {node}
        elif node in owned:
            rest = data.tree.without(owned, start, node)
            if search.locks.nodes & owned <= rest:
                owned = rest
    torn = search.state(_settled(search, build.with_nodes(owned | other)))
    if hint and not ascendancy:
        torn = pair_up(search, torn, hint)
    return grow(search, torn, ascendancy=ascendancy)


def force(search: Search, build: Build, targets) -> Build | None:
    """Add targets with the shortest paths; give back other points if needed."""
    data = search.data
    for ascendancy in (False, True):
        wanted = [t for t in targets if bool(data.tree.nodes[t].ascendancy) == ascendancy]
        if not wanted:
            continue
        owned, stray = _rooted(search, build, ascendancy)
        stray &= data.split(build)[ascendancy]
        start = data.start_of(build, ascendancy)
        world = data.world(build.ascendancy) if ascendancy else ""
        for target in wanted:
            if target in owned:
                continue
            path = data.tree.reach(owned, start, ascendancy=world, blocked=data.locked(build.nodes)).get(target)
            if path is None:
                return None
            for version in with_path(search, build, path)[:1]:
                build = version
            owned = owned | set(path)
        stray -= owned
        limit = search.points(build, ascendancy) - data.tree.cost(stray)
        keep = frozenset(wanted) | (search.locks.nodes & owned)
        while data.tree.cost(owned) > limit:
            loose = [data.tree.without(owned, start, n) for n in sorted(owned - keep)]
            loose = [r for r in loose if keep <= r]
            if not loose:
                return None
            owned = max(loose, key=len)
        other = build.nodes - data.split(build)[ascendancy]
        build = _settled(search, build.with_nodes(owned | other | stray))
    return build


def fix_attributes(search: Search, state: State) -> State:
    """Move the free attribute choices to where gems and items need them."""
    names = ("Strength", "Dexterity", "Intelligence", *(n for n, by in search.data.attribute_openers.items() if by in state.build.nodes))
    size = max(1, len(state.build.attributes) // 2)
    while size:
        ideas = []
        for source in names:
            nodes = [n for n, a in state.build.attributes if a == source][:size]
            for target in names:
                if nodes and target != source:
                    build = state.build
                    for node in nodes:
                        build = build.with_choice("attributes", node, target)
                    ideas.append(build)
        new = search.best(state, ideas)
        if new is state:
            size //= 2
        state = new
    return state


def best_worn(search: Search, state: State, builds, keep: int = 3) -> State:
    """The best of the ideas. A new gem can need more Intelligence than a build has that never needed any: such an idea
    looks bad until the attributes are moved, so the most promising ones get that chance if nothing else helps."""
    found = search.states(builds)
    new = state
    for one in found:
        if better(one, new):
            new = one
    if new is not state:
        return new
    hopes = [(s.score / 0.97 ** s.verdict.facts.missing_attributes, i) for i, s in enumerate(found)
             if s.score > 0 and s.verdict.facts and s.verdict.facts.missing_attributes >= 0.5]
    for hope, i in sorted(hopes, key=lambda h: (-h[0], h[1]))[:keep]:
        if hope <= state.score:
            break
        fixed = fix_attributes(search, found[i])
        if better(fixed, state):
            return fixed
    return state


def choose_rewards(search: Search, state: State) -> State:
    """Some rewards of the campaign have a choice, and every character has them."""
    if search.home:
        return state
    while True:
        have = dict(state.build.options)
        new = search.best(state, [state.build.with_choice("options", node, choice)
                                  for node, choices in search.data.rewards.items()
                                  for choice in choices if have.get(node) != choice])
        if new is state:
            return state
        state = new


def keystone_locks(search: Search, targets) -> Locks:
    return Locks(nodes=frozenset(targets) | search.locks.nodes, slots=search.locks.slots,
                 skills=search.locks.skills, supports=search.locks.supports)
