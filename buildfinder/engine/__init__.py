"""The only layer that knows Path of Building.

``host`` runs it in worker processes, ``bridge.lua`` sets builds up and reads
the numbers, ``game`` prepares its data, and this file turns a measurement into
the facts that ``realism`` judges.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
from contextlib import suppress
from dataclasses import replace
from pathlib import Path

from .. import pobcode, prices
from ..backend import Backend, BackendMissing
from ..files import patient, swap_in
from ..gamedata import SPENDS, GameData
from ..model import Build, Goal
from ..packs import reached
from ..realism import Facts, Source
from .game import BY_TOTEM, CAMPAIGN, game_data, rewards_at
from . import view
from .reach import pace_of, part_name, reach_of
from .text import blend_table, build_table

HOME = Path(__file__).resolve().parent.parent.parent
LOW = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
RESTART_AFTER = 15_000                     # builds; Path of Building needs more and more memory
FOREIGN_LIMIT = 90                         # seconds; a build of a stranger must not hang the program

# How often skills that must be earned can be used against one boss, per second.
# Path of Building does not limit them at all, these are cautious estimates.
USES = {"glory": 1 / 8, "combo": 1 / 4}
# Toads jump out of two cursed areas four times a second each, as long as the enemy stands in both. Estimated.
ON_THE_SPOT = {"Dark Consequences": 0.75}
# Charges of the mana flask for one throw.
FLASKS = dict.fromkeys(("Explosive Concoction", "Shattering Concoction", "Fulminating Concoction",
                        "Acidic Concoction", "Bleeding Concoction"), 5)
NEEDS_CORPSE = {"Detonate Dead", "Bitter Dead", "Profane Ritual", "Devour", "Soul Extraction"}
# Skills whose projectiles land anywhere in an area.
RAIN = {"Firestorm", "Rain of Arrows", "Thunderstorm", "Siege Cascade", "Rain of Steel",
        "Freezing Salvo", "Stormblast Bolts", "Hailstorm Rounds", "Volcano", "Icestorm"}
# One effect that many casts feed, or that has to go off first. Path of Building
# counts a full hit for every cast.
# Flame Breath is channelled with 9.6 hits a second, but has a cooldown of 6 seconds
# that PoB shows and ignores: about 2 seconds of breath in 6.
SLOW = {"Arohongui's Bloodmoon": 0.25, "Shard of Winter": 0.25, "Living Bomb": 0.5, "Flame Breath": 3.2,
        # these consume an ailment that somebody has to inflict again
        "Snap": 0.25, "Elemental Sundering": 0.25, "Frostflame Nova": 0.25}
# Path of Building reads the time between two bolts in seconds, but it is in milliseconds.
MILLISECONDS = {"Thunderstorm"}
# Parts that only come when the enemy is stunned, as often as Path of Building's build-up says.
ON_STUN = {("Boneshatter", "Shockwave"): "stuns", ("Tasalio's Charge", "Implosion"): "freezes",
           ("Tasalio's Charge", "Explosion"): "freezes"}
BOSS_POWER = 20
ONLY_AVERAGE = 0.5                         # PoB itself gives no damage per second here

# Minions, uses per second. All of these are cautious estimates.
COMMANDS = 1.0                             # orders a player gives, each reaches one minion
NOW_AND_THEN = 1 / 4                       # a further skill of a monster, PoB knows no cooldown and never lets it stop
USUAL_ATTACK = 1 / 1.5                     # monsters without an attack time, PoB lets them bite 30 times a second
PRIMED = 1 / 8                             # needs an enemy that is primed for stun
MINION_NEEDS = (("minion_death", re.compile(r"OnDeath|DeathMortar|DestructiveLink|MinionInstability|DeathStorm")),
                ("corpse", re.compile(r"DetonateDead")))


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


def army(kinds: list[tuple[dict, list[dict]]]) -> list[Source]:
    """The damage of all minions, given as (minions, parts of their damage) for each kind.

    The player's orders go where they do the most, short-range minions share the place
    around the enemy, and of the same ailment an enemy only suffers from the strongest."""
    left, orders = COMMANDS, {}
    for i, (m, parts) in sorted(enumerate(kinds), key=lambda k: -_per_use(*k[1])):
        if m["commanded"]:
            orders[i] = min(left, m["speed"] * m["count"])
            left -= orders[i]
    crowd = sum(m["count"] for m, _ in kinds if _short_range(m) and not m["need"])
    found, strongest = [], {}
    for i, (m, parts) in enumerate(kinds):
        for s in parts:
            if s["dps"] <= 0:
                continue
            source = replace(minion_source(s, m, orders.get(i, 0.0)), crowd=crowd, by_minion=True, by=f"{m['name']}: {m['skill']}")
            if s.get("kind") not in ("ailment", "dot"):
                found.append(source)
            elif s["name"] not in strongest or source.dps > strongest[s["name"]].dps:
                strongest[s["name"]] = source
    return found + list(strongest.values())


def _per_use(m: dict, parts: list[dict]) -> float:
    uses = m["speed"] * m["count"]
    return sum(s["dps"] for s in parts) / uses if uses else 0.0


def _short_range(m: dict) -> bool:
    return m["melee"] and m["range"] < 40


def minion_source(s: dict, m: dict, orders: float = COMMANDS) -> Source:
    """One part of the damage of all minions of one kind together."""
    needs = tuple(filter(None, (m["need"], *(name for name, pattern in MINION_NEEDS if pattern.search(m["id"])))))
    each = [m["speed"]]                                         # uses of one minion per second
    if m["later"] and not m["cooldown"] and not m["commanded"] and not m["skill"].startswith("Basic"):
        each.append(NOW_AND_THEN)
    if m["noAttackTime"] and not m["cooldown"]:
        each.append(USUAL_ATTACK)
    if m["id"] == "BoneshatterBruteMinion":
        each.append(PRIMED)
    if m["onlyAverage"]:
        each.append(ONLY_AVERAGE)
    count = max(m["count"], 1) if m["need"] else m["count"]
    all_uses = m["speed"] * count
    most = min(each) * count
    if m["commanded"]:
        most = min(most, orders)
    share = most / all_uses if all_uses else 1.0
    name, kind = f"{m['name']}: {s['name']}", s.get("kind", "minion")
    packs = {"reach": reach_of(s["reach"], m["skill"]), "uses": min(most, all_uses)} if s.get("reach") else {}
    if kind == "ailment":                                       # fewer hits only make it less sure
        return Source(name, s["dps"], kind=kind, needs=needs, duration=s["duration"], chance=s["chance"],
                      hits_per_second=s["hits"] * share, **packs)
    limited = share < 1 and kind == "minion"
    interval = s["interval"] / share if s.get("interval") else None
    return Source(name, s["dps"], kind=kind, needs=needs, duration=s.get("duration"), interval=interval,
                  counted_as_lasting=bool(s.get("lasting")), count=s.get("count", 1),
                  melee_minion=_short_range(m) and "count" in s,
                  uses_per_second=all_uses if limited else None, max_uses_per_second=most if limited else None, **packs)


def _empowered(raw: dict, s: dict) -> tuple[float, float, float, float] | None:
    e = raw.get("empower")
    return (e["more"], e["wait"], e["cast"], s["uses"]) if e and s["uses"] and s.get("kind", "hit") == "hit" else None


def _for(goal: Goal, raw: dict) -> dict:
    """Without what only matters for packs, like movement speed. When a build is improved, two equal measurements mean that a
    part of it does nothing we can see, and then the player keeps it."""
    if goal.purpose == "maps":
        return raw
    for s in [*raw["sources"], *(s for a in raw.get("allies") or () for s in a["sources"]), raw.get("trigger") or {}]:
        s.pop("reach", None)
    return {**raw, "pack": None}


def _with_less_energy(raw: dict) -> dict:
    """What fills a gem like Cast on Critical is the Power of the monsters that were hit. Path of Building always takes the
    20 of a boss, ordinary monsters have one each, but there are more of them."""
    trigger = raw.get("trigger")
    if not raw.get("pack") or not trigger or not trigger.get("reach"):
        return raw
    share = min(1.0, reached(reach_of(trigger["reach"], trigger["source"])) / BOSS_POWER)

    def less(s: dict) -> dict:
        if s.get("lasting"):
            return {**s, "interval": s["interval"] / share} if s.get("interval") else s
        return {**s, "hits": s["hits"] * share} if "hits" in s else {**s, "dps": s["dps"] * share, "uses": s["uses"] * share}

    return {**raw, "speed": raw["speed"] * share, "sources": [s if s.get("minion") else less(s) for s in raw["sources"]]}


def to_facts(raw: dict, build: Build, data: GameData) -> Facts:
    raw = _with_less_energy(raw)
    skill = data.skills.get(build.main.skill)
    needs = []
    limits = []
    rain = None
    if build.main.skill in RAIN and raw["area"] and raw["area2"]:
        rain = max(raw["area"], raw["area2"]), min(raw["area"], raw["area2"])
    pack = raw.get("pack") or {}                # only if the enemy is no boss
    if skill:
        if skill.name in NEEDS_CORPSE:
            needs.append("corpse")
        limits = [USES[n] for n in skill.needs if n in USES]
        if skill.name in SLOW:
            limits.append(SLOW[skill.name])
        if skill.name in FLASKS:                # the charges of the mana flask have to last for the whole fight
            limits.append(raw["flaskCharges"] / FLASKS[skill.name])
        if skill.name in ON_THE_SPOT:
            limits.append(ON_THE_SPOT[skill.name] * raw["speed"])
        if raw.get("trapCooldown"):             # PoB throws traps as fast as the hands allow
            limits.append(1 / raw["trapCooldown"])
        if skill.name in SPENDS:
            kind, hits = SPENDS[skill.name]     # "earned": how many there are if PoB sees no way to make them
            limits.append(hits * (raw.get("paid") or max(raw["earned"], raw["chargeRates"].get(kind, 0))) * raw.get("kept", 1))
        # Whoever has to wait for the next use can do something else in the meantime.
        limits = [limit / (1 - raw["busy"]) for limit in limits]
    # What is held and released has an end that takes time too, and costs nothing.
    held = raw["holds"] / (raw["holds"] + raw["release"]) if raw.get("holds") else 1.0
    pace = [1 / (raw["holds"] + raw["release"])] if raw.get("holds") else []
    allies = [a for a in raw.get("allies") or () if a.get("minions") and not a["problem"]]
    kinds = [(raw["minions"], [s for s in raw["sources"] if s.get("minion")])] if raw.get("minions") else []
    sources = []
    totems = (raw.get("totems") or {}).get("count", 1)
    acts, uses = pace_of(raw), 0.0              # while the skill is ready, and as often as that is really the case
    for s in raw["sources"]:
        if s.get("minion"):
            continue
        most = [*limits, *pace, *([ONLY_AVERAGE] if skill and s["average"] and s.get("kind") != "dot" else [])]
        if skill and s.get("part") and (skill.name, skill.parts[s["part"] - 1]) in ON_STUN:
            what = ON_STUN[skill.name, skill.parts[s["part"] - 1]]
            # A boss gets used to it, but in maps there is always a monster that it has not happened to yet.
            most.append(raw["speed"] * min(1.0, pack[what]) if pack else raw[what])
        limit = min(most) if most else None
        uses = totems * min([raw["speed"], acts, *limits, *([ONLY_AVERAGE] if skill and s["average"] else [])]) if pack else 0.0
        if skill and skill.name in MILLISECONDS and s.get("lasting") and 0 < raw["hitSpeed"] < 0.1:
            s = {**s, "dps": 1000 * s["dps"]}
        interval, lasting = s.get("interval"), bool(s.get("lasting"))
        if limit and lasting:                   # used rarely, but it stays for a while
            interval, limit = max(interval or 0, 1 / limit), None
        hits = s.get("hits")
        if limit is not None and hits is not None:          # an ailment stays as strong, it only comes less often
            hits, limit = hits * min(1.0, limit / s["uses"]) if s["uses"] else hits, None
        sources.append(Source(
            s["name"], s["dps"], kind=s.get("kind", "hit"), needs=tuple(needs),
            duration=s.get("duration"), interval=interval, counted_as_lasting=lasting,
            area_radius=rain[0] if rain else None, bolt_radius=rain[1] if rain else None,
            chance=s.get("chance"), hits_per_second=hits, roll=(s["least"], s["roll"]) if s.get("roll") else None,
            crit=(s["crit"], s["critShare"], s["critWorth"]) if s.get("roll") and s.get("critShare") else None,
            burst=max(1.0, raw.get("burst", 0) * raw["hitChance"] / 100, s.get("together") or 1), spread=raw.get("spread", 0.0),
            uses_per_second=s["uses"] if limit is not None else None, max_uses_per_second=limit,
            empowered=_empowered(raw, s), uses=uses,
            reach=reach_of(s.get("reach"), build.main.skill, part_name(data, build.main.skill, s.get("part")), bool(rain))))
    sources += army(kinds + [(a["minions"], a["sources"]) for a in allies])
    if build.character and not data.granted(build):            # a foreign build is loaded as it is
        raw = {**raw, "problems": [*raw["problems"], f"nothing grants {skill.name}"]}
    problems, helpers = list(raw["problems"]), tuple((h["name"], h["share"]) for h in raw["helpers"])
    # Path of Building's costs are for using the skill without a pause.
    used = min(1.0, min(limits) / raw["speed"]) if limits and raw["speed"] else held
    sources += [Source(t["name"], t["dps"] * used, area_radius=t.get("area"), bolt_radius=t.get("area2"), uses=uses)        # the main skill sets them off
                for t in raw.get("triggers") or ()]
    beside = min(raw.get("besideMana", 0), raw["manaCost"])             # goes on while the main skill waits
    mana, life, trigger = used * (raw["manaCost"] - beside) + beside, used * raw["lifeCost"], raw.get("trigger")
    if trigger:                                 # somebody uses another skill all the time and pays for it
        mana, life = mana + trigger["mana"], life + trigger["life"]
    if skill and skill.inside:
        pass                                    # the damage of a support, nothing has to trigger it
    elif build.main.trigger in BY_TOTEM:
        if not (raw.get("totems") or {}).get("count"):
            problems.append(f"{build.main.trigger} does not use {build.main.skill}")
    elif build.main.trigger and not (trigger and trigger["works"] and trigger["used"] == build.main.skill):
        problems.append(f"{build.main.trigger} does not trigger {build.main.skill}")
    if trigger and not trigger["works"]:
        sources = [replace(s, needs=(*s.needs, "no_trigger")) for s in sources]
    return Facts(
        sources=tuple(sources), ehp=raw["ehp"], max_hits=tuple(raw["maxHits"]), life=raw["life"],
        mana=raw["mana"], energy_shield=raw["energyShield"], mana_cost=mana,
        mana_gain=raw["manaGain"], flask_mana=raw["flaskMana"], flask_life=raw["flaskLife"], life_cost=life, life_gain=raw["lifeGain"],
        ward_cost=used * raw["wardCost"], ward_gain=raw["wardGain"],
        spirit=raw["spirit"], spirit_used=raw["spiritUsed"],
        curses=max(raw["curses"], raw["marks"] - raw["markLimit"] + raw["curseLimit"]),
        curse_limit=raw["curseLimit"], resists=tuple(raw["resists"]), chaos_resist=raw["chaosResist"],
        chaos_immune=raw["chaosImmune"], missing_attributes=raw["missingAttributes"],
        problems=tuple(problems), helpers=helpers,
        minions=(raw.get("minions") or {}).get("count", 0),
        allies=tuple((a["minions"]["gem"], a["minions"]["count"]) for a in allies), infused=raw.get("infused", 0.0),
        **({"monster": pack["life"], "pace": totems * acts, "movement": raw["movement"], "walking": pack["walking"],
            "ready": raw["totems"]["place"] * (1 + totems) / 2 if totems and raw.get("totems") else 0.0} if pack else {}),
        charged=raw.get("charged", 0.0), busy=raw["busy"], charges=tuple(sorted((raw["charges"] or {}).items())), extra=raw)


class Engine:
    def __init__(self, folder: Path, data: GameData):
        self.worker = Worker(folder)
        self.data = data

    def measure(self, build: Build, goal: Goal, campaign=None) -> Facts:
        """``campaign`` are the rewards the character has, normally all that its level allows."""
        text = build_table(self.data, build, goal, rewards_at(build.level) if campaign is None else campaign)
        return to_facts(_for(goal, json.loads(self.worker.ask("measure", text))), build, self.data)

    def _foreign(self, command: str, text: str) -> dict:
        try:
            return json.loads(self.worker.ask(command, text, FOREIGN_LIMIT))
        except EngineError:
            self.worker.close()                # half of a broken build may still be there, so start afresh
            raise

    def read_xml(self, xml: str) -> dict:
        """What a foreign build consists of, as Path of Building understands it. See importer.py."""
        return self._foreign("read_xml", xml)

    def measure_xml(self, xml: str, goal: Goal, skill: str, main: str = "", army=()) -> Facts:
        """A foreign build with its own items and tree, but our enemy and settings.
        ``main`` is the key of a gem group from ``read_xml``, "" = the one selected in the file.
        ``army`` are the skills whose minions count, too."""
        how = f"{goal.enemy}|{','.join(army)}|{blend_table(self.data, skill, goal)}|{main}"
        raw = self._foreign("xml", f"{how}\n{xml}")
        from ..model import Group
        return to_facts(_for(goal, raw), Build("", "", 0, (Group(skill),)), self.data)

    def save(self, build: Build, goal: Goal) -> str:
        return self.worker.ask("save", build_table(self.data, build, goal, rewards_at(build.level)))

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


def backend(count: int, league: str = "") -> Backend:
    folder, kept = pob_folder(), HOME / "cache" / "prices.json"
    data = prices.apply(load_data(folder), prices.load(kept, league=league))
    engines = [Engine(folder, data) for _ in range(count)]
    return Backend(data, engines, lambda build, goal: pobcode.encode(engines[0].save(build, goal)),
                   reimport=lambda code, goal, skill, army=(): engines[0].measure_xml(
                       pobcode.decode(code), goal, skill, army=army),
                   picture=lambda code: view.picture(folder, code), leagues=lambda: prices.leagues(kept))
