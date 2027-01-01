"""One search = one folder. The folder is the only truth, so a restart of the
page or of the PC never loses a finished guide."""
from __future__ import annotations

import json
import re
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from functools import partial
from pathlib import Path

from . import guide, levelling, money
from .backend import load
from .check import check
from .evaluator import Evaluator
from .files import patient, swap_in
from .gamedata import CHEAP, limits
from .model import Goal
from .realism import judge, misses, with_breaks
from .search import gear, skills
from .search.core import Search, Stop
from .search.finder import Effort, Finder

JOB_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,80}$")
STATES = ("waiting", "running", "done", "stopped", "failed", "interrupted")


FOCUS = {"damage": 0.25, "balanced": 0.5, "survival": 1.0}        # how much effective HP counts beside damage
PURPOSES = ("boss", "maps")
# What a search asks for beside skill, level and class. The same for a new build and for improving one.
SHARED = ("effort", "enemy", "budget", "seed", "price", "good", "uniques", "listed", "exotic", "min_resist", "min_chaos", "min_ehp", "focus", "purpose", "total", "league")


def usual_ehp(level: int) -> int:
    """20,000 from level 90, less before. Ten of fifteen high characters we looked at had more, none of them by design."""
    return round(20_000 * min(1.0, level / 90) ** 3, -2)


@dataclass(frozen=True)
class Request:
    skill: str
    level: int = 90
    ascendancies: tuple[str, ...] = ()
    effort: str = "normal"
    enemy: str = "Pinnacle"
    purpose: str = "boss"               # boss | maps. For maps the enemies are ordinary monsters, whatever enemy says
    budget: str = "medium"
    banned: tuple[str, ...] = ()
    seed: int = 0
    price: float | None = None          # divine orbs, instead of the budget's own number
    good: int | None = None             # good affixes on a rare item, the same
    uniques: bool = True
    listed: bool = True                 # only uniques that enough people sell
    exotic: bool = False                # Runeforged and Runemastered bases, affixes from the Genesis tree
    min_resist: int = 75                # fire, cold and lightning. 75 is the most a character has without special gear
    min_chaos: int = 0
    min_ehp: int | None = None          # None: what fits the level
    focus: str = "balanced"
    dodging: int = 30                   # percent of a fight, for the cautious value
    total: float | None = None          # most divine orbs for the whole build
    league: str = ""                    # whose prices count, "" = the current softcore one

    @classmethod
    def parse(cls, raw: dict, skills=None, ascendancies=None) -> "Request":
        """Checks everything that comes from outside. Raises ValueError. ``skills`` can also say from which level
        each of them can be used."""
        if not isinstance(raw, dict):
            raise ValueError("not a request")

        def names(key):
            value = raw.get(key) or []
            if not isinstance(value, list) or not all(isinstance(v, str) and len(v) < 80 for v in value):
                raise ValueError(f"{key} has to be a list of names")
            return tuple(v.strip() for v in value if v.strip())

        def name(key):
            value = raw.get(key) or ""
            if not isinstance(value, str) or len(value) > 80:
                raise ValueError(f"{key} has to be a name")
            return value.strip()

        def one_of(key, options, default):
            value = raw.get(key, default)
            if value not in options:
                raise ValueError(f"{key} has to be one of {', '.join(options)}")
            return value

        def switch(key, default=True):
            value = raw.get(key, default)
            if not isinstance(value, bool):
                raise ValueError(f"{key} has to be true or false")
            return value

        def number(key, low, high, default, kind=int):
            value = raw.get(key, default)
            if value is None and default is None:
                return None
            if kind is float and isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high:
                return float(value)
            if kind is float:
                raise ValueError(f"{key} has to be a number from {low} to {high}")
            if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
                raise ValueError(f"{key} has to be a whole number from {low} to {high}")
            return value

        request = cls(
            skill=raw.get("skill") if isinstance(raw.get("skill"), str) else "",
            level=number("level", 20, 100, 90), ascendancies=names("ascendancies"),
            effort=one_of("effort", ("quick", "normal", "deep"), "normal"),
            enemy=one_of("enemy", ("Pinnacle", "Uber", "None"), "Pinnacle"),
            purpose=one_of("purpose", PURPOSES, "boss"),
            budget=one_of("budget", ("cheap", "medium", "high", "any", "none"), "medium"),
            banned=names("banned"), seed=number("seed", 0, 10 ** 6, 0),
            price=number("price", 0, 1_000_000, None, float), good=number("good", 0, 5, None),
            uniques=switch("uniques"), listed=switch("listed"), exotic=switch("exotic", False),
            min_resist=number("min_resist", 0, 75, 75), min_chaos=number("min_chaos", -60, 75, 0),
            min_ehp=number("min_ehp", 0, 200_000, None), focus=one_of("focus", tuple(FOCUS), "balanced"),
            dodging=number("dodging", 0, 90, 30), total=number("total", 0, 1_000_000, None, float), league=name("league"),
        )
        if skills is not None and not request.skill and not request.ascendancies:
            raise ValueError("please pick a skill, or the class that you want the best skill for")
        if skills is not None and request.skill and request.skill not in skills:
            raise ValueError("please pick a skill from the list")
        if isinstance(skills, dict) and request.skill and skills[request.skill] > request.level:
            raise ValueError(f"{request.skill} can only be used from level {skills[request.skill]} on. Please choose that level or a higher one.")
        if ascendancies is not None and set(request.ascendancies) - set(ascendancies):
            raise ValueError("unknown class")
        return request

    def goal(self) -> Goal:
        return Goal(enemy="None" if self.purpose == "maps" else self.enemy, purpose=self.purpose, budget=self.budget, banned=frozenset(self.banned), price=self.price, good=self.good,
                    uniques=self.uniques, listed=self.listed, exotic=self.exotic, min_resist=self.min_resist, must_resist=self.min_resist,
                    min_chaos_resist=self.min_chaos, weight=FOCUS[self.focus], total=self.total,
                    min_ehp=usual_ehp(self.level) if self.min_ehp is None else self.min_ehp)


def write_json(path: Path, value) -> None:
    swap_in(path, json.dumps(value, indent=1))


def read_json(path: Path):
    return json.loads(patient(lambda: path.read_text(encoding="utf-8")))


def create(root: Path, request: Request) -> str:
    return new_folder(root, f"{slug(request.skill or 'best skill ' + ' '.join(request.ascendancies))}-{request.level}", asdict(request))


def slug(skill: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", skill.lower()).strip("-")[:40].strip("-") or "skill"


def new_folder(root: Path, name: str, asked: dict, files=()) -> str:
    """The state comes last: from then on the page may start the job, so everything else has to be there."""
    for number in range(1, 10_000):
        job = f"{name}-{number}"
        try:
            (root / job).mkdir(parents=True)
        except FileExistsError:
            continue
        for file, content in files:
            (root / job / file).write_bytes(content)
        write_json(root / job / "request.json", asked)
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
    info["saved"] = (folder / "saved").is_file()
    return info


def save(root: Path, job: str, wanted: bool) -> bool:
    """Keep a build in the list of the good ones, or take it out again."""
    if not JOB_ID.match(job) or not (root / job / "guide.md").is_file():
        return False
    if wanted:
        (root / job / "saved").touch()
    else:
        (root / job / "saved").unlink(missing_ok=True)
    return True


def view(folder: Path, picture) -> str:
    """The finished build for the page. Made once, then kept beside the guide."""
    file = folder / "view.json"
    if not file.is_file():
        code = re.search(r"^```\n(\S+)\n```", (folder / "guide.md").read_text(encoding="utf-8"), re.M)
        if not code:
            raise RuntimeError("this guide has no import code")
        swap_in(file, picture(code[1]))
    return patient(lambda: file.read_text(encoding="utf-8"))


def cheaper(data, evaluate: Evaluator, best) -> list:
    """What to wear instead of the uniques that are not cheap."""
    if not frugal_goal(data, evaluate.goal) or not evaluate.goal.uniques or evaluate.goal.budget == "none":
        return []
    aim = Evaluator(evaluate.engines, frugal_goal(data, evaluate.goal), cost=evaluate.cost)
    try:
        return gear.cheaper(best, Search(data, aim))
    finally:
        aim.release()


def frugal_goal(data, goal: Goal) -> Goal | None:
    """The same aim with cheap things only. None if the search was that frugal itself, or nobody knows a price."""
    most = limits(replace(goal, total=None))
    if not data.prices_from or most and most.price <= CHEAP:
        return None
    return replace(goal, budget="cheap", price=None, good=None, exotic=False, uniques=goal.uniques and goal.budget != "none")


def cautious(data, evaluate: Evaluator, best, request: "Request", stopped):
    """The best build again with cheap items, and its damage if the player has to dodge. Nothing if that is no build."""
    if not frugal_goal(data, evaluate.goal):
        return None
    aim = Evaluator(evaluate.engines, frugal_goal(data, evaluate.goal), cost=evaluate.cost)
    try:
        finder = Finder(data, aim, request.skill, request.level, ascendancies=[best.build.ascendancy],
                        effort=Effort.named(request.effort), seed=request.seed, stopped=stopped)
        state = finder.frugal(best.build)
        if state is None or check(data, state.build, aim.goal):
            return None
        return state, with_breaks(state.verdict.facts, aim.goal, request.dodging / 100)
    except Stop:            # the finished build is not lost because of that
        return None
    finally:
        aim.release()


def way_there(backend, evaluate: Evaluator, best, stopped, say):
    """What to play until the build works, as (way, import code of each stage, and the same with the main skill where that is
    still the weaker one). None if there is nothing to say. The finished build is worth more than this, so no mistake here may cost it."""
    try:
        found = levelling.way(backend.data, evaluate, best.build, stopped, say)
        goals = [levelling.aim(evaluate.goal, s.level) for s in found.stages] if found else []
        return found and (found, [backend.export(s.build, g) for s, g in zip(found.stages, goals)],
                          [backend.export(s.early, g) if s.early else "" for s, g in zip(found.stages, goals)])
    except Stop:
        say("the way there is left out, because the search was stopped")
    except Exception as error:
        say(f"the way there is left out: {error or type(error).__name__}")
    return None


@contextmanager
def progress(folder: Path):
    """What the page and the window show while a job runs."""
    with open(folder / "progress.log", "a", encoding="utf-8", buffering=1) as log:
        def say(text):
            log.write(f"{time.strftime('%H:%M:%S')}  {text}\n")
            print(text, flush=True)

        yield say


def need_prices(data, league: str = "") -> None:
    if not data.prices_from and league:
        raise RuntimeError(f"There are no prices for the league {league}. Either poe.ninja has none because hardly anybody trades there, "
                           "or they could not be fetched. Go online and try again, or choose another league.")
    if not data.prices_from:
        raise RuntimeError("There are no prices yet. Go online once so that they can be fetched from poe.ninja.")


def verify(backend, evaluate: Evaluator, best, code: str) -> list[str]:
    """Measured again, and loaded from its own import code, a build has to give the same numbers."""
    problems, verdict = [], best.verdict
    again = evaluate.fresh(best.build)
    if abs(again.score - best.score) > 1e-6 * max(1.0, best.score):
        problems.append(f"measured again it scores {again.score:,.0f} instead of {best.score:,.0f}")
    if backend.reimport:
        army = (best.build.army,) if best.build.army else ()
        after = judge(backend.reimport(code, evaluate.goal, best.build.main.skill, *army), evaluate.goal)
        if abs(after.dps - verdict.dps) > 1e-3 * verdict.dps or abs(after.ehp - verdict.ehp) > 1e-3 * verdict.ehp:
            problems.append(f"the import code gives {after.dps:,.0f} DPS and {after.ehp:,.0f} EHP instead")
    return problems


def draw(folder: Path, backend, say) -> None:
    if backend.picture:
        try:
            view(folder, backend.picture)
        except (RuntimeError, OSError) as error:        # the page tries again when it is opened
            say(f"no picture of the build yet: {error}")


def run(folder: Path) -> str:
    """Do the search of one folder, from start to guide."""
    request = Request.parse(read_json(folder / "request.json"))
    set_state(folder, "running")
    backend = load(league=request.league) if request.league else load()
    evaluate = Evaluator(backend.engines, request.goal(), cost=partial(money.total, backend.data))
    try:
        need_prices(backend.data, request.league)
        with progress(folder) as say:
            how = dict(ascendancies=list(request.ascendancies) or None,
                       effort=Effort.named(request.effort), seed=request.seed, log=say,
                       stopped=(folder / "stop").exists,
                       keep=lambda state: write_json(folder / "best.json", state.build.to_json()))
            ranking = []
            if request.skill:
                result = Finder(backend.data, evaluate, request.skill, request.level, **how).run()
            else:
                result, ranking = skills.search(backend.data, evaluate, request.level, **how)
                request = replace(request, skill=result.best.build.main.skill)
                write_json(folder / "skills.json", [asdict(place) for place in ranking])
            best = result.best
            problems = check(backend.data, best.build, evaluate.goal)
            problems += [m for m in misses(best.verdict.facts, best.verdict.ehp, evaluate.goal)
                         if "chaos" not in m and "resistance" in m]
            say("writing the guide")
            rows = guide.ablation(backend.data, evaluate, best.build)
            code = backend.export(best.build, evaluate.goal)
            problems += verify(backend, evaluate, best, code)
            say("the same build with cheap items")
            modest = cautious(backend.data, evaluate, best, request, (folder / "stop").exists) if result.complete else None
            say("the way from level 1 to this build")
            there = way_there(backend, evaluate, best, (folder / "stop").exists, say) if result.complete else None
            text = guide.write(backend.data, evaluate, result, code=code, problems=problems, rows=rows, there=there,
                               instead=cheaper(backend.data, evaluate, best),
                               modest=modest and (*modest, backend.export(modest[0].build, evaluate.goal), request.dodging),
                               ranking=ranking)
            (folder / "guide.md").write_text(text, encoding="utf-8", newline="\n")
            write_json(folder / "build.json", best.build.to_json())
            draw(folder, backend, say)
        state = "done" if result.complete else "stopped"
        set_state(folder, state, dps=best.verdict.dps, ehp=best.verdict.ehp, problems=problems,
                  ascendancy=best.build.ascendancy, measured=result.measured,
                  **({"skill": request.skill, "others": [asdict(p) for p in ranking if p.skill != request.skill][:guide.OTHERS]} if ranking else {}),
                  **({"cautious": {"dps": modest[1].dps, "ehp": modest[1].ehp}} if modest else {}))
        return state
    except Stop:
        raise ValueError("It was stopped before there was a first build") from None
    finally:
        evaluate.close()
