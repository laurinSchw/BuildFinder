"""Makes a given build better and says which changes are worth it, best first."""
from __future__ import annotations

from dataclasses import dataclass, field

from .core import State


@dataclass(frozen=True)
class Step:
    """One change a player can make, on top of all steps before it."""

    kind: str                   # item | jewel | runes | anoint | supports | gem | buffs | tree | ascendancy
    where: str                  # slot, socket or skill it is about, "" for the tree
    before: State
    after: State


@dataclass
class Improvement:
    start: State
    steps: list[Step] = field(default_factory=list)     # steps[i].before is steps[i - 1].after
    measured: int = 0
    complete: bool = True       # False: stopped early by the user

    @property
    def best(self) -> State:
        return self.steps[-1].after if self.steps else self.start
