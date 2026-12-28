"""One search = one folder. The folder is the only truth, so a restart of the
page or of the PC never loses a finished guide."""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from . import guide
from .backend import load
from .check import check
from .evaluator import Evaluator
from .model import Goal
from .search.finder import Effort, Finder

JOB_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,80}$")
STATES = ("waiting", "running", "done", "stopped", "failed", "interrupted")


@dataclass(frozen=True)
class Request:
    skill: str
    level: int = 90
    ascendancies: tuple[str, ...] = ()
    effort: str = "normal"
    enemy: str = "Pinnacle"
    budget: str = "any"
    banned: tuple[str, ...] = ()
    seed: int = 0

    @classmethod
    def parse(cls, raw: dict, skills=None, ascendancies=None) -> "Request":
        """Checks everything that comes from outside. Raises ValueError."""
        if not isinstance(raw, dict):
            raise ValueError("not a request")

        def names(key):
            value = raw.get(key) or []
            if not isinstance(value, list) or not all(isinstance(v, str) and len(v) < 80 for v in value):
                raise ValueError(f"{key} has to be a list of names")
            return tuple(v.strip() for v in value if v.strip())

        def one_of(key, options, default):
            value = raw.get(key, default)
            if value not in options:
                raise ValueError(f"{key} has to be one of {', '.join(options)}")
            return value

        def number(key, low, high, default):
            value = raw.get(key, default)
            if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
                raise ValueError(f"{key} has to be a whole number from {low} to {high}")
            return value

        request = cls(
            skill=raw.get("skill") if isinstance(raw.get("skill"), str) else "",
            level=number("level", 20, 100, 90), ascendancies=names("ascendancies"),
            effort=one_of("effort", ("quick", "normal", "deep"), "normal"),
            enemy=one_of("enemy", ("Pinnacle", "Uber", "None"), "Pinnacle"),
            budget=one_of("budget", ("none", "any"), "any"),
            banned=names("banned"), seed=number("seed", 0, 10 ** 6, 0),
        )
        if skills is not None and request.skill not in skills:
            raise ValueError("please pick a skill from the list")
        if ascendancies is not None and set(request.ascendancies) - set(ascendancies):
            raise ValueError("unknown class")
        return request

    def goal(self) -> Goal:
        return Goal(enemy=self.enemy, budget=self.budget, banned=frozenset(self.banned))


def _patient(action):
    """Windows refuses a file for a moment while another process swaps it."""
    for _ in range(40):
        try:
            return action()
        except PermissionError:
            time.sleep(0.05)
    return action()


def write_json(path: Path, value) -> None:
    """Never leaves a half-written file behind."""
    temporary = path.with_suffix(f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, indent=1), encoding="utf-8")
    _patient(lambda: os.replace(temporary, path))


def read_json(path: Path):
    return json.loads(_patient(lambda: path.read_text(encoding="utf-8")))


def create(root: Path, request: Request) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", request.skill.lower()).strip("-")[:40] or "skill"
    for number in range(1, 10_000):
        job = f"{slug}-{request.level}-{number}"
        try:
            (root / job).mkdir(parents=True)
        except FileExistsError:
            continue
        write_json(root / job / "request.json", asdict(request))
        set_state(root / job, "waiting")
        return job
    raise RuntimeError("too many searches in this folder")


def set_state(folder: Path, state: str, **more) -> None:
    write_json(folder / "state.json", {"state": state, "time": time.time(), **more})


def read(root: Path, job: str) -> dict | None:
    folder = root / job
    if not JOB_ID.match(job) or not (folder / "state.json").is_file():
        return None
    info = read_json(folder / "state.json")
    info["id"] = job
    info["request"] = read_json(folder / "request.json")
    log = folder / "progress.log"
    info["log"] = log.read_text(encoding="utf-8").splitlines()[-200:] if log.is_file() else []
    info["guide"] = (folder / "guide.md").is_file()
    return info


def run(folder: Path) -> str:
    """Do the search of one folder, from start to guide."""
    request = Request.parse(read_json(folder / "request.json"))
    set_state(folder, "running")
    backend = load()
    evaluate = Evaluator(backend.engines, request.goal())
    try:
        with open(folder / "progress.log", "a", encoding="utf-8", buffering=1) as log:
            def say(text):
                log.write(f"{time.strftime('%H:%M:%S')}  {text}\n")
                print(text, flush=True)

            finder = Finder(backend.data, evaluate, request.skill, request.level,
                            ascendancies=list(request.ascendancies) or None,
                            effort=Effort.named(request.effort), seed=request.seed, log=say,
                            stopped=(folder / "stop").exists)
            result = finder.run()
            best = result.best
            problems = check(backend.data, best.build, evaluate.goal)
            again = evaluate.fresh(best.build)
            if abs(again.score - best.score) > 1e-6 * max(1.0, best.score):
                problems.append(f"measured again it scores {again.score:,.0f} instead of {best.score:,.0f}")
            say("writing the guide")
            rows = guide.ablation(backend.data, evaluate, best.build)
            code = backend.export(best.build, evaluate.goal)
            text = guide.write(backend.data, evaluate, result, code=code, problems=problems, rows=rows)
            (folder / "guide.md").write_text(text, encoding="utf-8", newline="\n")
            write_json(folder / "build.json", best.build.to_json())
        state = "done" if result.complete else "stopped"
        set_state(folder, state, dps=best.verdict.dps, ehp=best.verdict.ehp, problems=problems,
                  ascendancy=best.build.ascendancy, measured=result.measured)
        return state
    finally:
        evaluate.close()
