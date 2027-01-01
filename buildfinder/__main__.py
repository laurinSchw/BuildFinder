"""Command line: python -m buildfinder serve | search | improve | measure | watch | skills | leagues | work"""
from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path

from . import improving, jobs
from .backend import BackendMissing, load

HOME = Path(__file__).resolve().parent.parent
GUIDES = HOME / "guides"


def main(argv=None) -> int:
    try:
        return run(argv)
    except BackendMissing as error:
        print(error, file=sys.stderr)
        return 2


def run(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="buildfinder", description="Finds strong PoE2 builds for a skill.")
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="open the page in the browser")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--no-browser", action="store_true")

    search = commands.add_parser("search", help="search for one skill, or for the best one of a class, and write a guide")
    search.add_argument("skill", nargs="?", default="", help="leave it out to find the best skill for the classes")
    search.add_argument("--level", type=int, default=90)
    search.add_argument("--classes", default="", help="ascendancies, separated by commas (default: all)")
    search.add_argument("--dodging", type=int, default=30, help="percent of a fight without attacking, for the cautious value")
    search.add_argument("--without", action="append", default=[], help="unique you do not want, repeatable")
    improve = commands.add_parser("improve", help="say what makes a build you have better, best first")
    improve.add_argument("file", type=Path, help="text file with an import code, or a saved build (.xml)")
    for command in (search, improve):
        command.add_argument("--effort", default="normal", choices=("quick", "normal", "deep"))
        command.add_argument("--enemy", default="Pinnacle", choices=("Pinnacle", "Uber", "None"))
        command.add_argument("--for", dest="purpose", default="boss", choices=jobs.PURPOSES,
                             help="maps: how fast it clears packs of ordinary monsters counts, and --enemy does not")
        command.add_argument("--budget", default="medium", choices=("cheap", "medium", "high", "any", "none"),
                             help="most a single item may cost: cheap 1, medium 10, high 100 divine, any = no limit; none = no uniques")
        command.add_argument("--price", type=float, help="your own limit for a single item in divine orbs")
        command.add_argument("--total", type=float, help="most the whole build may cost in divine orbs, rare items by estimate (default: no limit)")
        command.add_argument("--league", default="", help="whose prices count, see the command leagues (default: the current softcore league)")
        command.add_argument("--good", type=int, help="good affixes on each rare item, 0 to 5 (default: what fits the budget)")
        command.add_argument("--no-uniques", dest="uniques", action="store_false")
        command.add_argument("--hard-to-buy", dest="listed", action="store_false", help="also uniques that hardly anybody sells")
        command.add_argument("--exotic", action="store_true",
                             help="also what is hard to get: Runeforged and Runemastered bases, rings and belts from the Genesis tree")
        command.add_argument("--focus", default="balanced", choices=tuple(jobs.FOCUS), help="what matters more")
        command.add_argument("--min-ehp", type=int, help="effective HP a build has to have (default: 20000 at level 90, less before)")
        command.add_argument("--min-resist", type=int, default=75, help="fire, cold and lightning resistance it has to have")
        command.add_argument("--min-chaos", type=int, default=0, help="chaos resistance it has to have")
        command.add_argument("--seed", type=int, default=0)

    view = commands.add_parser("watch", help="show in the terminal how far searches are")
    view.add_argument("folders", type=Path, nargs="*", help="searches, or folders with searches (default: guides)")
    view.add_argument("--waiting", type=Path, help="text file with one skill per line that comes later")
    view.add_argument("--once", action="store_true", help="print it once and stop")
    commands.add_parser("skills", help="list the skills that can be searched")
    commands.add_parser("leagues", help="list the leagues that have prices of their own")
    measure = commands.add_parser("measure", help="measure any build under the same rules as ours")
    measure.add_argument("file", type=Path, help="text file with an import code, or a saved build (.xml)")
    measure.add_argument("--enemy", default="Pinnacle", choices=("Pinnacle", "Uber", "None"))
    measure.add_argument("--for", dest="purpose", default="boss", choices=jobs.PURPOSES, help="maps: how fast it clears packs")
    work = commands.add_parser("work", help=argparse.SUPPRESS)
    work.add_argument("folder", type=Path)
    for command in (serve, search, improve):
        command.add_argument("--folder", type=Path, default=GUIDES)

    options = parser.parse_args(argv)
    if options.command == "serve":
        from .server import serve as start
        return start(options.folder, options.port, not options.no_browser)
    if options.command == "watch":
        from .watch import watch
        return watch(options.folders or [GUIDES], options.waiting, options.once)
    if options.command == "skills":
        backend = load(1)
        for name in sorted(n for n, s in backend.data.skills.items() if s.shown and not s.buff):
            print(name)
        for engine in backend.engines:
            engine.close()
        return 0
    if options.command == "leagues":
        backend = load(1)
        for engine in backend.engines:
            engine.close()
        print(*backend.leagues(), sep="\n")
        return 0
    if options.command == "measure":
        return measure_file(options.file, options.enemy, options.purpose)
    if options.command == "work":
        return work_on(options.folder)
    if options.command == "improve":
        return improve_file(options)
    try:
        request = jobs.Request.parse({
            **{key: getattr(options, key) for key in jobs.SHARED}, "skill": options.skill, "level": options.level,
            "dodging": options.dodging,
            "ascendancies": [c.strip() for c in options.classes.split(",") if c.strip()],
            "banned": options.without})
        if not request.skill and not request.ascendancies:
            raise ValueError("please name a skill, or --classes to find the best skill for them")
    except ValueError as error:
        parser.error(str(error))
    return work_out(options.folder / jobs.create(options.folder, request))


def improve_file(options) -> int:
    try:
        request = improving.Request.parse({
            **{key: getattr(options, key) for key in jobs.SHARED},
            "code": options.file.read_bytes().decode("utf-8-sig", "replace")})
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    return work_out(options.folder / improving.create(options.folder, request))


def work_out(folder: Path) -> int:
    code = work_on(folder)
    if not code:
        print(f"\nGuide: {folder / 'guide.md'}")
    return code


def measure_file(file: Path, enemy: str, purpose: str = "boss") -> int:
    from . import pobcode
    from .guide import dps_name, pack_rows, short
    from .model import Goal
    from .realism import judge

    text = file.read_text(encoding="utf-8")
    try:
        xml = text if text.lstrip().startswith("<") else pobcode.decode(text)
        root = pobcode.parse(xml)
    except pobcode.BadCode as error:
        print(error, file=sys.stderr)
        return 1
    groups = root.findall(".//Skills/SkillSet/Skill")
    number = int(root.find("Build").get("mainSocketGroup") or 1)
    gem = groups[number - 1].find("Gem") if 0 < number <= len(groups) else None
    skill = gem.get("nameSpec") if gem is not None else ""
    backend = load(1)
    goal = Goal(enemy="None" if purpose == "maps" else enemy, purpose=purpose)
    try:
        verdict = judge(backend.engines[0].measure_xml(xml, goal, skill), goal)
    finally:
        backend.engines[0].close()
    print(f"{skill}: {short(verdict.dps)} {dps_name(goal)}, {short(verdict.ehp)} EHP, score {short(verdict.score)}")
    if verdict.clear:
        for name, value in pack_rows(verdict.clear):
            print(f"  {name}: {value}")
    elif verdict.raw_dps > verdict.dps * 1.005:
        print(f"  before our corrections: {short(verdict.raw_dps)} DPS")
    for c in verdict.corrections:
        print(f"  {c.target} counts {c.factor:.0%}: {c.why}")
    for problem in verdict.problems:
        print(f"  not allowed: {problem}")
    return 0


def work_on(folder: Path) -> int:
    try:
        kind = jobs.read_json(folder / "request.json").get("kind")
        (improving if kind == improving.KIND else jobs).run(folder)
        return 0
    except Exception as error:                      # the page shows this to the user
        jobs.set_state(folder, "failed", error=str(error) or type(error).__name__)
        with open(folder / "error.log", "w", encoding="utf-8") as file:
            traceback.print_exc(file=file)
        print(f"failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
