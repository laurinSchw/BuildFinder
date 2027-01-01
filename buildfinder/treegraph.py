"""Graph algorithms on the passive tree. Knows nothing about what a node does."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Node:
    id: int
    name: str
    kind: str                    # normal | attribute | notable | keystone | socket | start
    links: tuple[int, ...]
    ascendancy: str = ""
    stats: tuple[str, ...] = ()
    options: tuple[str, ...] = ()  # versions of a node, exactly one is chosen
    parent: int = 0              # of the nodes behind one parent only one may be taken
    free: bool = False           # costs no point
    needs: tuple[int, ...] = ()  # passives somewhere else that have to be there first


def _all(start) -> frozenset[int]:
    """A few characters may begin in two places, then ``start`` is a set."""
    return start if isinstance(start, frozenset) else frozenset((start,))


class TreeGraph:
    def __init__(self, nodes: dict[int, Node]):
        self.nodes = nodes
        links: dict[int, set[int]] = {n: set() for n in nodes}
        for node in nodes.values():
            for other in node.links:
                if other in nodes:        # links count in both directions
                    links[node.id].add(other)
                    links[other].add(node.id)
        self.links = {n: tuple(sorted(l)) for n, l in links.items()}
        self.rivals: dict[int, frozenset[int]] = {}
        for node in nodes.values():
            if node.parent:
                self.rivals[node.id] = frozenset(
                    n.id for n in nodes.values() if n.parent == node.parent and n.id != node.id)

    # -- movement ----------------------------------------------------------
    def reach(self, owned: frozenset[int], start: int, *, ascendancy: str = "",
              limit: int = 99, blocked: frozenset[int] = frozenset()):
        """Cheapest path from the owned area to every node within ``limit``.

        Returns {node: path}, the path without owned nodes. Class starts are
        never crossed, and the ascendancy is its own world.
        """
        rivals = {r for n in owned if n in self.rivals for r in self.rivals[n]}
        blocked = blocked | rivals if rivals else blocked
        starts = _all(start)
        sources = [n for n in sorted(owned | starts) if self._inside(n, starts, ascendancy)]
        paths = {n: () for n in sources}
        queue = deque(sources)
        while queue:                       # free nodes are rare, plain BFS is enough
            here = queue.popleft()
            path = paths[here]
            if len(path) >= limit:
                continue
            for other in self.links[here]:
                if other in paths or other in blocked:
                    continue
                if not self._inside(other, starts, ascendancy):
                    continue
                paths[other] = path + (other,)
                queue.append(other)
        return {n: p for n, p in paths.items() if p}

    def _inside(self, node: int, starts: frozenset[int], ascendancy: str) -> bool:
        n = self.nodes[node]
        if n.ascendancy != ascendancy:
            return False
        return n.kind != "start" or node in starts

    def connected(self, owned: frozenset[int], start: int) -> frozenset[int]:
        """The part of ``owned`` that hangs together with ``start``."""
        starts = _all(start)
        seen, queue = set(starts), deque(sorted(starts))
        while queue:
            for other in self.links[queue.popleft()]:
                if other in owned and other not in seen:
                    seen.add(other)
                    queue.append(other)
        return frozenset(seen & (owned | starts)) - (starts - owned)

    def is_connected(self, owned: frozenset[int], start: int) -> bool:
        return self.connected(owned, start) == owned

    def cost(self, owned) -> int:
        return sum(1 for n in owned if not self.nodes[n].free and self.nodes[n].kind != "start")

    # -- pruning -------------------------------------------------------------
    def without(self, owned: frozenset[int], start: int, target: int) -> frozenset[int]:
        """Remove ``target`` and everything that only led to it or hung on it."""
        rest = self.connected(owned - {target}, start)
        edge = [o for gone in owned - rest for o in self.links[gone] if o in rest]
        return self.trim(rest, start, begin=edge)

    def trim(self, owned: frozenset[int], start: int, keep=frozenset(),
             begin=None) -> frozenset[int]:
        """Drop dead ends that are plain path nodes, everywhere or from ``begin`` on."""
        rest, starts = set(owned), _all(start)
        queue = deque(sorted(rest) if begin is None else begin)
        while queue:
            node = queue.popleft()
            if node not in rest or node in starts or node in keep:
                continue
            if self.nodes[node].kind not in ("normal", "attribute"):
                continue
            around = [o for o in self.links[node] if o in rest or o in starts]
            if len(around) <= 1:
                rest.discard(node)
                queue.extend(around)
        return frozenset(rest)

    def connect(self, start: int, targets, *, ascendancy: str = "") -> frozenset[int]:
        """Small tree holding all targets: always attach the nearest one next,
        then see whether dropping a path node still keeps everything together."""
        targets = [t for t in targets if t in self.nodes]
        owned: frozenset[int] = frozenset()
        open_targets = set(targets)
        while open_targets:
            paths = self.reach(owned, start, ascendancy=ascendancy)
            near = [(len(paths[t]), t) for t in open_targets if t in paths]
            if not near:
                break
            _, target = min(near)
            owned = owned | set(paths[target])
            open_targets -= owned
        keep = frozenset(targets) & owned
        for node in sorted(owned - keep):
            rest = self.connected(owned - {node}, start)
            if keep <= rest:
                owned = rest
        return self.trim(owned, start, keep)
