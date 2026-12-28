"""The way from one build to another, in changes a player can make one at a time."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace

from ..model import Build, SLOTS
from .core import State
from .home import Home, loose, same_item


KINDS = ("item", "supports", "gem", "buffs", "ascendancy", "tree", "jewel", "anoint", "runes")


@dataclass(frozen=True)
class Change:
    kind: str               # as in improve.Step
    where: str
    build: Build            # with the change made, and nothing else
    whole: bool = False     # all passives at once, although they fall into parts


def between(home: Home, measure, now: Build, aim: Build) -> list[Change]:
    """Every single change that leads from ``now`` towards ``aim``. Each brings the two
    closer together. ``measure`` turns builds into states, to find out which passives
    to give back first."""
    found = [*_items(home, now, aim), *_jewels(now, aim), *_gems(now, aim)]
    for ascendancy in (True, False):
        found += _tree(home, measure, now, aim, ascendancy)
    rules = broken(home, now) | broken(home, aim)
    return [c for c in found if broken(home, c.build) <= rules]


def parts(home: Home, now: Build, after: Build) -> list[tuple[str, str]]:
    """(kind, where) of everything that differs, the most telling first."""
    found = [(c.kind, c.where) for c in (*_items(home, now, after), *_jewels(now, after), *_gems(now, after))]
    found += [("jewel", f"Jewel {n}") for n, _ in after.jewels if n not in now.nodes]
    for ascendancy, kind in enumerate(("tree", "ascendancy")):
        have, want = (home.data.split(b)[ascendancy] for b in (now, after))
        if have != want or _choose(now, after, have) != now:
            found.append((kind, ""))
    return sorted(dict.fromkeys(found), key=lambda part: KINDS.index(part[0]))


def back(search, state: State) -> State:
    """Undo whatever is not worth it, one thing after the other."""
    while True:
        ideas = between(search.home, search.states, state.build, search.home.build)
        new = search.best(state, [c.build for c in ideas])
        if new is state:
            return state
        state = new


def broken(home: Home, build: Build) -> frozenset:
    """Rules of the game that no calculation notices when parts of two builds are mixed."""
    data, found = home.data, set()
    if not data.hands_fit(build.item("Weapon 1"), build.item("Weapon 2")):
        found.add("hands")
    items = [i for _, i in build.all_items()]
    for name, count in Counter(i.unique for i in items if i.unique).items():
        if name in data.uniques and count > data.uniques[name].limit:
            found.add(("unique", name, count))
    for (name, limit), count in Counter(data.rune_limits[r] for i in items for r in i.runes
                                        if r in data.rune_limits).items():
        if count > limit:
            found.add(("runes", name, count))
    for name, count in Counter(build.supports()).items():
        if count > 1 and name in data.supports and data.supports[name].lineage:
            found.add(("support", name, count))
    yours = Counter(i.raw for _, i in home.build.all_items() if i.raw)
    found |= {("own", raw, count) for raw, count in Counter(i.raw for i in items if i.raw).items() if count > yours[raw]}
    return frozenset(found)


def _items(home: Home, now: Build, aim: Build):
    for slot in SLOTS:
        old, new = now.item(slot), aim.item(slot)
        if old == new:
            continue
        if not same_item(old, new):
            build = now.with_item(slot, new)
            if slot == "Weapon 1" and not home.data.hands_fit(new, build.item("Weapon 2")):
                build = build.with_item("Weapon 2", aim.item("Weapon 2"))
            yield Change("item", slot, build)
            continue
        if old.runes != new.runes:
            yield Change("runes", slot, now.with_item(slot, replace(old, runes=new.runes)))
        if old.anoint != new.anoint:
            yield Change("anoint", slot, now.with_item(slot, replace(old, anoint=new.anoint)))


def _jewels(now: Build, aim: Build):
    """In sockets both have. A new socket comes together with its jewel."""
    old, new = dict(now.jewels), dict(aim.jewels)
    for node in sorted(set(old) | set(new)):
        if node in now.nodes and node in aim.nodes and old.get(node) != new.get(node):
            yield Change("jewel", f"Jewel {node}", now.with_jewel(node, new.get(node)))


def _gems(now: Build, aim: Build):
    if not now.main.raw and set(now.main.supports) != set(aim.main.supports):
        yield Change("supports", now.main.skill, now.with_main(now.main.with_supports(aim.main.supports)))
    old, new = loose(now), loose(aim)
    gone, more = [g for g in old if g not in new], [g for g in new if g not in old]
    for add in more:
        yield Change("buffs", add.skill, now.with_buffs(now.buffs + (add,)))
        for drop in gone:
            yield Change("buffs", add.skill, now.with_buffs(add if g == drop else g for g in now.buffs))
    for drop in gone:
        yield Change("buffs", drop.skill, now.with_buffs(g for g in now.buffs if g != drop))


# -- passives --------------------------------------------------------------------
def _tree(home: Home, measure, now: Build, aim: Build, ascendancy: bool) -> list[Change]:
    data, kind = home.data, "ascendancy" if ascendancy else "tree"
    tree, start = data.tree, data.start_of(now, ascendancy)
    have, want = data.split(now)[ascendancy], data.split(aim)[ascendancy]
    same = _choose(now, aim, have & want)
    found = [Change(kind, "", same)] if same != now else []
    if have == want:
        return found

    def with_passives(nodes, base=now) -> Build:
        build, jewels = base.with_nodes((now.nodes - have) | nodes), dict(aim.jewels)
        for node in sorted(nodes - have):
            if node in jewels:
                build = build.with_jewel(node, jewels[node])
        return _choose(build, aim, nodes - have)

    limit = max(data.points(now.level)[ascendancy], home.points[ascendancy])
    stray = frozenset().union(*(part - tree.connected(part, start) for part in (have, want)))

    def without(owned, node):
        """Take a passive out, and what only led to it, as long as all that is wanted stays."""
        rest = tree.connected(owned - {node}, start) | (stray & owned - {node})
        edge = [n for gone in owned - rest for n in tree.links[gone] if n in rest]
        rest = tree.trim(rest, start, keep=want, begin=edge)
        return rest if owned & want <= rest else owned

    fresh, old = want - have, have - want
    key = have, want
    for piece in _pieces(tree, fresh):
        owned = have | piece
        for rival in {r for n in piece for r in tree.rivals.get(n, ())} & old:
            owned = without(owned, rival)
        if tree.cost(owned) > limit and key not in home.orders:
            home.orders[key] = _least_loss(measure, now, sorted(old), lambda n: with_passives(without(have, n)))
        for node in home.orders.get(key, ()):
            if tree.cost(owned) <= limit:
                break
            if node in owned:
                owned = without(owned, node)
        if any(owned & tree.rivals.get(n, frozenset()) for n in piece):
            continue
        if tree.cost(owned) <= limit and tree.connected(owned, start) | (stray & owned) == owned:
            found.append(Change(kind, "", with_passives(owned)))
    everything = with_passives(want, same)
    if everything not in [c.build for c in found]:
        found.append(Change(kind, "", everything, whole=True))
    return found


def _choose(build: Build, aim: Build, nodes) -> Build:
    """Take over the choices made on these passives."""
    for kind in ("attributes", "options"):
        mine = dict(getattr(build, kind))
        for node, value in getattr(aim, kind):
            if node in nodes and mine.get(node) != value:
                build = build.with_choice(kind, node, value)
    return build


def _pieces(tree, nodes: frozenset[int]) -> list[frozenset[int]]:
    """Groups of passives that hang together."""
    found, left = [], set(nodes)
    while left:
        piece, queue = set(), [min(left)]
        while queue:
            node = queue.pop()
            if node in left:
                left.discard(node)
                piece.add(node)
                queue += [n for n in tree.links[node] if n in left]
        found.append(frozenset(piece))
    return found


def _least_loss(measure, now: Build, nodes, cut) -> list[int]:
    """What to give back first: least score lost per point."""
    builds = [cut(n) for n in nodes]
    saved = [max(1, len(now.nodes) - len(b.nodes)) for b in builds]
    states = measure([now, *builds])
    whole = states[0].score or 1.0
    loss = {n: ((1 - s.score / whole) / points, n) for n, s, points in zip(nodes, states[1:], saved)
            if len(s.build.nodes) < len(now.nodes)}
    return sorted(loss, key=loss.get) + [n for n in nodes if n not in loss]
