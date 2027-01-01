"""build -> verdict, remembered, and optionally spread over several processes."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import Protocol

from .gamedata import SPENDS
from .model import Build, Goal
from .realism import Facts, Verdict, judge

FOR_THE_GUIDE = ("earned", "parries", "chargeRates")      # of a skill that spends charges


class Engine(Protocol):
    """Whatever can measure a build. Must be a pure function of the build."""

    def measure(self, build: Build, goal: Goal) -> Facts: ...

    def close(self) -> None: ...


class Evaluator:
    """Judges builds and remembers the verdicts.

    Results never depend on how many engines work side by side, because every
    engine measures from a clean state and answers come back in input order.
    """

    def __init__(self, engines, goal: Goal, *, on_measure=None):
        self.engines = list(engines)
        self.goal = goal
        self.known: dict[str, Verdict] = {}
        self.measured = 0
        self.on_measure = on_measure
        self._free = list(self.engines)
        self._lock = threading.Condition()
        self._pool = (ThreadPoolExecutor(len(self.engines)) if len(self.engines) > 1 else None)

    def _measure(self, build: Build) -> Verdict:
        with self._lock:
            while not self._free:
                self._lock.wait()
            engine = self._free.pop()
        try:
            facts = engine.measure(build, self.goal)
        finally:
            with self._lock:
                self._free.append(engine)
                self._lock.notify()
        # A million verdicts are remembered. With all the raw numbers they would need 8 GB.
        kept = {name: facts.extra[name] for name in FOR_THE_GUIDE if name in facts.extra} if build.main.skill in SPENDS else {}
        kept |= {name: tuple((one.get("from") or one["name"], one.get("says") or one["dps"]) for one in facts.extra[name])
                 for name in ("ascended", "triggers") if facts.extra.get(name)}
        return judge(replace(facts, extra=kept), self.goal)

    def __call__(self, build: Build) -> Verdict:
        return self.many([build])[0]

    def many(self, builds) -> list[Verdict]:
        builds = list(builds)
        todo: dict[str, Build] = {}
        for build in builds:
            if build.key not in self.known:
                todo.setdefault(build.key, build)
        if self._pool and len(todo) > 1:
            verdicts = list(self._pool.map(self._measure, todo.values()))
        else:
            verdicts = [self._measure(b) for b in todo.values()]
        self.known.update(zip(todo, verdicts))
        self.measured += len(todo)
        if self.on_measure and todo:
            self.on_measure(self.measured)
        return [self.known[b.key] for b in builds]

    def fresh(self, build: Build) -> Verdict:
        """Measure again without looking at the memory (used for the final check)."""
        return self._measure(build)

    def release(self) -> None:
        """Done with judging, the engines stay open for others."""
        if self._pool:
            self._pool.shutdown()

    def close(self) -> None:
        self.release()
        for engine in self.engines:
            engine.close()
