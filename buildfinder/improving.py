"""Improves a build the player has already. One job = one folder beside those of the searches."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from . import guide, jobs, money, pobcode
from .backend import load
from .check import check
from .evaluator import Evaluator
from .search import improve as search

MOST_CODE = 200_000                         # bytes of the import code, a real one has about 15,000
KIND = "improve"
NOTICE = 0.02                               # from this difference on the page shows how well our copy fits


@dataclass(frozen=True)
class Request(jobs.Request):
    """What a search is asked for, and the build. Skill and level are only what the file
    says, until Path of Building has read it."""

    kind: str = KIND
    code: str = field(default="", repr=False)       # import code or saved build, kept in a file of its own

    @classmethod
    def parse(cls, raw: dict) -> "Request":
        """Checks everything that comes from outside. Raises ValueError."""
        asked = options(raw)
        code = raw.get("code")
        if not isinstance(code, str) or not code.strip():
            raise ValueError("please paste the import code of your build")
        code = code.strip().removeprefix("\ufeff")
        xml = code.startswith("<")
        if len(code) > (pobcode.MAX_XML if xml else MOST_CODE) or (xml and len(pobcode.encode(code)) > MOST_CODE):
            raise ValueError("this is far too large for a build")
        skill, level = _first_look(pobcode.parse(code if xml else pobcode.decode(code)))
        return cls(**{**asdict(asked), "skill": skill, "level": level}, code=code)


def options(raw: dict) -> jobs.Request:
    """The part that a search has too, with the same limits and defaults."""
    if not isinstance(raw, dict):
        raise ValueError("not a request")
    return jobs.Request.parse({k: raw[k] for k in jobs.SHARED if k in raw})


def _first_look(root) -> tuple[str, int]:
    """Main skill and level as the file names them, so that the list has something to show."""
    about = root.find("Build")
    if about is None:
        return "", 1

    def number(key: str) -> int:
        value = about.get(key) or ""
        return int(value) if value.isdecimal() and len(value) < 4 else 1

    groups = root.findall("Skills/SkillSet/Skill") or root.findall("Skills/Skill")
    main = groups[number("mainSocketGroup") - 1:][:1]
    gem = main[0].find("Gem") if main else None
    return (gem.get("nameSpec") or "")[:80] if gem is not None else "", min(100, max(1, number("level")))


def create(root: Path, request: Request) -> str:
    asked = asdict(request)
    code = asked.pop("code")
    file = "build.xml" if code.startswith("<") else "code.txt"
    return jobs.new_folder(root, f"{jobs.slug(request.skill)}-{request.level}-improved", asked,
                           [(file, code.encode("utf-8"))])


def _code(folder: Path) -> str:
    file = folder / "build.xml"
    return (file if file.is_file() else folder / "code.txt").read_bytes().decode("utf-8")


def _worse(before, after, goal) -> list[str]:
    """What the player had and lost. What was too low before is only mentioned in the guide."""
    found = [f"{name} resistance falls from {old:.0f}% to {new:.0f}%, below {goal.must_resist}%"
             for name, old, new in zip(("fire", "cold", "lightning"), before.facts.resists, after.facts.resists)
             if new < goal.must_resist and new < old - 0.5]
    old, new = before.facts.missing_attributes, after.facts.missing_attributes
    if new >= old + 0.5:
        found.append(f"{new:.0f} attribute points are missing instead of {old:.0f}, not all gems and items can be used")
    return found


def _debts(engine, own, goal) -> tuple[float, int]:
    """Files from the game list every gem, also auras that are switched off and curses
    that are never used together: Spirit and curses above what the character can have."""
    facts = engine.measure(own, goal)
    missing = facts.spirit_used - facts.spirit
    return missing if missing > 0.5 else 0.0, max(0, facts.curses - facts.curse_limit)


def run(folder: Path) -> str:
    """Improve the build of one folder, from its code to the guide."""
    from .importer import read              # only here, a search does not need it

    raw = jobs.read_json(folder / "request.json")
    asked = options(raw)
    jobs.set_state(folder, "running")
    backend = load(league=asked.league) if asked.league else load()
    try:
        jobs.need_prices(backend.data, asked.league)
        with jobs.progress(folder) as say:
            say("reading your build")
            imported = read(backend, _code(folder))
            own = imported.build
            asked = replace(asked, skill=own.main.skill, level=own.level)
            jobs.write_json(folder / "request.json", {**raw, "skill": asked.skill, "level": asked.level})
            jobs.write_json(folder / "start.json", own.to_json())
            goal, notes = asked.goal(), imported.notes
            debt, curses = _debts(backend.engines[0], own, goal)
            goal = replace(goal, spirit_debt=debt, curse_debt=curses)
            if curses:
                notes = (*notes, f"The file has {curses} more curse{'s' * (curses > 1)} than an enemy can suffer from at once. "
                                 "The file does not say which ones you use. No change makes this worse.")
            if debt:
                notes = (*notes, f"The file reserves {debt:.0f} more Spirit than your character has, so some of these skills are "
                                 "switched off in the game. The file does not say which, so all of them count. "
                                 "No change makes this worse.")
            evaluate = Evaluator(backend.engines, goal, cost=lambda build: money.total(backend.data, build, own))
            try:
                result = search.improve(backend.data, evaluate, own, effort=asked.effort, seed=asked.seed, log=say,
                                        stopped=(folder / "stop").exists)
                best = result.best
                say("writing the guide")
                unseen = guide.unmeasured(backend.data, evaluate, own, result)
                code = backend.export(best.build, evaluate.goal)
                problems = [*check(backend.data, best.build, evaluate.goal, own),
                            *(best.verdict.problems if result.steps else ()),
                            *_worse(result.start.verdict, best.verdict, evaluate.goal),
                            *jobs.verify(backend, evaluate, best, code)]
            finally:
                evaluate.release()
            text = guide.write_improvement(backend.data, evaluate.goal, result, notes=notes,
                                           shown=imported.shown, drift=imported.drift, code=code, problems=problems,
                                           unseen=unseen)
            (folder / "guide.md").write_text(text, encoding="utf-8", newline="\n")
            jobs.write_json(folder / "build.json", best.build.to_json())
            jobs.write_json(folder / "steps.json", guide.steps_json(backend.data, result, unseen))
            jobs.draw(folder, backend, say)
        state = "done" if result.complete else "stopped"
        start = result.start.verdict
        jobs.set_state(folder, state, dps=best.verdict.dps, ehp=best.verdict.ehp, start_dps=start.dps,
                       start_ehp=start.ehp, problems=problems, notice=guide.match(imported.drift, NOTICE),
                       ascendancy=own.ascendancy, measured=result.measured)
        return state
    finally:
        for engine in backend.engines:
            engine.close()
