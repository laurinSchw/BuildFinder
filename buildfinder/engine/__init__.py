"""The only layer that knows Path of Building.

``host`` runs it in worker processes, ``bridge.lua`` sets builds up and reads
the numbers, ``game`` prepares its data, and this file turns a measurement into
the facts that ``realism`` judges.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
from contextlib import suppress
from pathlib import Path

from .. import pobcode, prices
from ..backend import Backend, BackendMissing
from ..files import patient, swap_in
from ..gamedata import GameData
from ..model import Build, Goal
from ..realism import Facts, Source
from .game import CAMPAIGN, game_data
from . import view
from .text import build_table

HOME = Path(__file__).resolve().parent.parent.parent
LOW = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
RESTART_AFTER = 40_000                     # builds; every new item stays in Lua's memory
FOREIGN_LIMIT = 90                         # seconds; a build of a stranger must not hang the program

# How often skills that must be earned can be used against one boss, per second.
# Path of Building does not limit them at all, these are cautious estimates.
USES = {"glory": 1 / 8, "combo": 1 / 4}
NEEDS_CORPSE = {"Detonate Dead", "Bitter Dead", "Profane Ritual", "Devour", "Soul Extraction"}
# Skills whose projectiles land anywhere in an area.
RAIN = {"Firestorm", "Rain of Arrows", "Thunderstorm", "Siege Cascade", "Rain of Steel",
        "Freezing Salvo", "Stormblast Bolts", "Hailstorm Rounds", "Volcano"}
# One effect that many casts feed, or that has to go off first. Path of Building
# counts a full hit for every cast.
# Flame Breath is channelled with 9.6 hits a second, but has a cooldown of 6 seconds
# that PoB shows and ignores: about 2 seconds of breath in 6.
SLOW = {"Arohongui's Bloodmoon": 0.25, "Living Bomb": 0.5, "Flame Breath": 3.2}
ONLY_AVERAGE = 0.5                         # PoB itself gives no damage per second here


class EngineError(RuntimeError):
    pass


def pob_folder() -> Path:
    folder = Path(os.environ.get("BUILDFINDER_POB") or HOME / "pob")
    if not (folder / "src" / "HeadlessWrapper.lua").is_file():
        raise BackendMissing(f"Path of Building 2 was not found in {folder}.")
    return folder


class Worker:
    """One Path of Building process. Starts by itself and again after a crash."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.process: subprocess.Popen | None = None
        self.used = 0
        self.lock = threading.Lock()

    def _start(self) -> None:
        self.process = subprocess.Popen(
            [sys.executable, "-m", "buildfinder.engine.host", str(self.folder)], cwd=HOME,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=LOW)
        self.used = 0
        self._answer()

    def _answer(self) -> str:
        head = self.process.stdout.readline().split()
        if not head:
            self.process = None
            raise EngineError("Path of Building stopped unexpectedly")
        text = self.process.stdout.read(int(head[1])).decode("utf-8")
        if head[0] != b"ok":
            raise EngineError(text)
        return text

    def ask(self, command: str, text: str = "", limit: float | None = None) -> str:
        with self.lock:
            for attempt in (1, 2):
                late = threading.Event()
                watch = None
                try:
                    if self.process is None or self.used >= RESTART_AFTER:
                        self._stop()
                        self._start()
                    if limit:
                        watch = threading.Timer(limit, lambda p=self.process: (late.set(), p.kill()))
                        watch.daemon = True
                        watch.start()
                    raw = text.encode("utf-8", "replace")
                    self.process.stdin.write(f"{command} {len(raw)}\n".encode() + raw)
                    self.process.stdin.flush()
                    self.used += 1
                    return self._answer()
                except (OSError, EngineError):
                    if late.is_set():
                        self._stop()
                        raise EngineError(f"Path of Building needed more than {limit:.0f} seconds for this") from None
                    if self.process is not None and self.process.poll() is None:
                        raise                      # an answer, not a crash
                    self._stop()
                    if attempt == 2:
                        raise
                finally:
                    if watch:
                        watch.cancel()
        raise AssertionError

    def _stop(self) -> None:
        process, self.process = self.process, None
        if process is None:
            return
        try:
            process.stdin.close()
            process.wait(5)
        except (OSError, subprocess.TimeoutExpired):
            process.kill()
            process.wait(5)
        process.stdout.close()

    def close(self) -> None:
        with self.lock:
            self._stop()


def to_facts(raw: dict, build: Build, data: GameData) -> Facts:
    skill = data.skills.get(build.main.skill)
    needs = []
    limit = None
    rain = None
    if build.main.skill in RAIN and raw["area"] and raw["area2"]:
        rain = max(raw["area"], raw["area2"]), min(raw["area"], raw["area2"])
    if skill:
        if skill.name in NEEDS_CORPSE:
            needs.append("corpse")
        limits = [USES[n] for n in skill.needs if n in USES]
        if skill.name in SLOW:
            limits.append(SLOW[skill.name])
        if raw["onlyAverage"]:
            limits.append(ONLY_AVERAGE)
        limit = min(limits) if limits else None
    sources = []
    for s in raw["sources"]:
        sources.append(Source(
            s["name"], s["dps"], kind=s.get("kind", "hit"), needs=tuple(needs),
            duration=s.get("duration"), interval=s.get("interval"),
            counted_as_lasting=bool(s.get("lasting")),
            area_radius=rain[0] if rain else None, bolt_radius=rain[1] if rain else None,
            chance=s.get("chance"), hits_per_second=s.get("hits"),
            uses_per_second=raw["speed"] if limit else None, max_uses_per_second=limit))
    return Facts(
        sources=tuple(sources), ehp=raw["ehp"], max_hits=tuple(raw["maxHits"]), life=raw["life"],
        mana=raw["mana"], energy_shield=raw["energyShield"], mana_cost=raw["manaCost"],
        mana_gain=raw["manaGain"], life_cost=raw["lifeCost"], life_gain=raw["lifeGain"],
        spirit=raw["spirit"], spirit_used=raw["spiritUsed"],
        curses=max(raw["curses"], raw["marks"] - raw["markLimit"] + raw["curseLimit"]),
        curse_limit=raw["curseLimit"], resists=tuple(raw["resists"]), chaos_resist=raw["chaosResist"],
        chaos_immune=raw["chaosImmune"], missing_attributes=raw["missingAttributes"],
        problems=tuple(raw["problems"]), extra=raw)


class Engine:
    def __init__(self, folder: Path, data: GameData):
        self.worker = Worker(folder)
        self.data = data

    def measure(self, build: Build, goal: Goal) -> Facts:
        text = build_table(self.data, build, goal, CAMPAIGN)
        return to_facts(json.loads(self.worker.ask("measure", text)), build, self.data)

    def _foreign(self, command: str, text: str) -> dict:
        try:
            return json.loads(self.worker.ask(command, text, FOREIGN_LIMIT))
        except EngineError:
            self.worker.close()                # half of a broken build may still be there, so start afresh
            raise

    def read_xml(self, xml: str) -> dict:
        """What a foreign build consists of, as Path of Building understands it. See importer.py."""
        return self._foreign("read_xml", xml)

    def measure_xml(self, xml: str, goal: Goal, skill: str, main: str = "") -> Facts:
        """A foreign build with its own items and tree, but our enemy and settings.
        ``main`` is the key of a gem group from ``read_xml``, "" = the one selected in the file."""
        raw = self._foreign("xml", f"{goal.enemy}{f'|{main}' if main else ''}\n{xml}")
        from ..model import Group
        return to_facts(raw, Build("", "", 0, (Group(skill),)), self.data)

    def save(self, build: Build, goal: Goal) -> str:
        return self.worker.ask("save", build_table(self.data, build, goal, CAMPAIGN))

    def close(self) -> None:
        self.worker.close()


def load_data(folder: Path) -> GameData:
    """Game data, read from Path of Building once per version and then kept."""
    here = Path(__file__).parent
    stamp = hashlib.sha256()
    for part in (folder / "src" / "Data" / "Gems.lua", folder / "src" / "Data" / "ModItem.lua",
                 folder / "manifest.xml", here / "bridge.lua"):
        stamp.update(part.read_bytes())
    cache = HOME / "cache" / f"game-{stamp.hexdigest()[:16]}.json"
    if not cache.is_file():
        worker = Worker(folder)
        try:
            text = worker.ask("extract")
        finally:
            worker.close()
        swap_in(cache, text)
        for old in cache.parent.glob("game-*.json"):
            if old != cache:
                with suppress(PermissionError):         # still being read somewhere
                    old.unlink(missing_ok=True)
    return game_data(json.loads(patient(lambda: cache.read_text(encoding="utf-8"))))


def backend(count: int) -> Backend:
    folder = pob_folder()
    data = prices.apply(load_data(folder), prices.load(HOME / "cache" / "prices.json"))
    engines = [Engine(folder, data) for _ in range(count)]
    return Backend(data, engines, lambda build, goal: pobcode.encode(engines[0].save(build, goal)),
                   reimport=lambda code, goal, skill: engines[0].measure_xml(pobcode.decode(code), goal, skill),
                   picture=lambda code: view.picture(folder, code))
