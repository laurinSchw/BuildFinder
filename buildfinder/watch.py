"""Shows in the terminal how far searches are. It only reads their files, so it can be opened and closed at any time."""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .search import skills
from .search.finder import Effort

TEMPLATES = 5000                            # builds measured for each plan before the first look, about
USUAL_PLANS = 4                             # until the first class is through nobody knows how many there are
LINE = re.compile(r"^(\d\d):(\d\d):(\d\d)  (.*)$")
ROUND = re.compile(r"^round (\d+) of \d+, skill (\d+) of (\d+)  (.+?): (.*)$")       # without a skill, see skills.py
SEARCH = re.compile(r"^search (\d+) of (\d+): ")
SKILLS = 240                                # until the first line tells how many there are
LOOK = re.compile(r"^(first look|second look|finished)  (.+?) / (.+?): (.*)$")


@dataclass(frozen=True)
class Status:
    skill: str
    state: str                              # waiting, running, done, failed, stopped
    share: float = 0.0                      # 0..1, estimated
    phase: str = ""
    best: str = ""
    left: float | None = None               # seconds, estimated


@dataclass(frozen=True)
class Before:
    """What a request without a skill does before the search that is running now."""

    done: float = 0.0                       # builds
    all: float = 0.0
    search: int = 1                         # the first, second ... search of so many
    searches: int = 1
    phase: str = ""
    best: str = ""


def screening(lines) -> tuple[Before, list]:
    """How far the comparison of all skills is, and the lines that belong to the search after it."""
    begun = [(i, m) for i, (*_, text) in enumerate(lines) if (m := SEARCH.match(text))]
    seen = [m.groups() for *_, text in lines if (m := ROUND.match(text))]
    plan = skills.LOOKS.work(int(seen[0][2]) if seen else SKILLS)
    if begun:
        at, last = begun[-1]
        return Before(sum(plan), sum(plan), int(last[1]), int(last[2])), lines[at + 1:]
    if not seen:
        return Before(0.0, sum(plan)), []
    number, place, count = map(int, seen[-1][:3])
    best = max((s for s in seen if int(s[0]) == number), key=lambda s: _score(s[4]))
    return Before(sum(plan[:number - 1]) + plan[number - 1] * place / count, sum(plan), phase=f"round {number}, skill {place} of {count}",
                  best=f"{best[3]}: {best[4].split(', score')[0]}"), []


def rounds(arms: int, classes: int, effort: Effort) -> list[int]:
    """How many builds each second look measures, one entry per look. The same steps as in finder.py."""
    found, rung = [], effort.rung
    while arms > effort.finalists:
        arms = min(max(effort.finalists, math.ceil(arms / 2)), arms - 1, 2 * classes)
        found += [rung] * arms
        rung *= 2
    return found


def read(folder: Path, classes_there_are: int = 27, now: float | None = None) -> Status:
    request = json.loads((folder / "request.json").read_text(encoding="utf-8"))
    unnamed = not request.get("skill") and "kind" not in request and "code" not in request
    skill = request.get("skill") or (f"Best skill, {', '.join(request.get('ascendancies') or ())}" if unnamed else folder.name)
    try:
        state = json.loads((folder / "state.json").read_text(encoding="utf-8")).get("state", "waiting")
    except (OSError, ValueError):           # it is being written right now
        state = "running"
    try:
        log = (folder / "progress.log").read_text(encoding="utf-8").splitlines()
    except OSError:
        log = []
    lines = [m.groups() for m in map(LINE.match, log) if m]
    before, lines = screening(lines) if unnamed else (Before(), lines)
    looks = [m.groups() for *_, text in lines if (m := LOOK.match(text))]
    best = max(looks, key=lambda look: _score(look[3]), default=None)
    shown = f"{best[1]}: {best[3].split(', score')[0]}" if best else before.best
    if state == "done":
        return Status(skill, state, 1.0, "finished", shown)
    if "code" in request:
        return Status(skill, state, 0.0, lines[-1][3][:60] if lines else "", shown)
    effort = Effort.named(request.get("effort", "normal"))
    classes = len(request.get("ascendancies") or ()) or classes_there_are
    first = [look for look in looks if look[0] == "first look"]
    second = sum(look[0] == "second look" for look in looks)
    seen = {look[1] for look in first}
    plans = max((sum(look[1] == name for look in first) for name in seen), default=0)
    if len(seen) < 2 and not second:
        plans = max(plans, USUAL_PLANS)
    arms = len(first) if second else max(classes * plans, len(first))
    later = rounds(arms, classes, effort)
    total = plans * TEMPLATES + arms * effort.first + sum(later) + effort.finalists * effort.last
    measured = (plans * TEMPLATES if first else 0) + len(first) * effort.first + sum(later[:second])
    done, total = before.done + (before.search - 1) * total, before.all + before.searches * total
    ran, since = _times(lines, folder, now)
    last = bool(second) and second >= len(later)
    if last:                                # this part says nothing about how far it is, the time has to do
        speed = (done + measured) / max(ran - since, 1.0)
        measured += min(speed * since, 0.95 * effort.finalists * effort.last)
        phase = "polishing the best build"
    elif second:
        phase = f"second look {second} of {len(later)}"
    else:
        phase = f"first look {len(first)} of {arms}" if first else before.phase or "starting"
    share = min((done + measured) / total, 0.99)
    left = ran * (1 - share) / share if ran > 60 and share > 0.03 else None
    return Status(skill, state, share, phase, shown, left)


def _score(text: str) -> float:
    found = re.search(r"score ([\d,]+)", text)
    return float(found[1].replace(",", "")) if found else 0.0


def _times(lines, folder: Path, now: float | None) -> tuple[float, float]:
    """Seconds since the search began, and since the last second look."""
    now = time.time() if now is None else now
    began = (folder / "request.json").stat().st_mtime
    clock = datetime.fromtimestamp(now)
    seconds = None
    for hour, minute, second, text in lines:
        if text.startswith("second look"):
            seconds = int(hour) * 3600 + int(minute) * 60 + int(second)
    if seconds is None:
        return max(now - began, 0.0), 0.0
    today = clock.hour * 3600 + clock.minute * 60 + clock.second
    return max(now - began, 0.0), float((today - seconds) % 86400)


def bar(share: float, width: int) -> str:
    full = round(max(0.0, min(share, 1.0)) * width)
    return "#" * full + "-" * (width - full)


def span(seconds: float | None) -> str:
    if seconds is None:
        return ""
    minutes = round(seconds / 60)
    return f"about {minutes // 60} h {minutes % 60:02} min left" if minutes >= 60 else f"about {max(minutes, 1)} min left"


def find(folders) -> list[Path]:
    """Folders of single searches, or folders with several of them."""
    found = []
    for folder in folders:
        inside = [folder] if (folder / "request.json").exists() else sorted(p.parent for p in folder.glob("*/request.json"))
        found += [p for p in inside if p not in found]
    return sorted(found, key=lambda p: (p / "request.json").stat().st_mtime)


def picture(jobs: list[Status], waiting: list[str], width: int, rows: int = 100) -> str:
    done = sum(j.state == "done" for j in jobs)
    count = len(jobs) + len(waiting)
    part = (sum(j.share for j in jobs)) / count if count else 0.0
    size = max(10, min(40, width - 40))
    out = [f"Build Finder, {datetime.now():%H:%M:%S}   {done} of {count} searches finished", "",
           f"all          [{bar(part, size)}] {part:4.0%}", ""]
    for job in sorted(jobs, key=lambda j: j.state == "done"):
        note = span(job.left) if job.state == "running" else job.state
        out.append(f"{job.skill[:24]:24} [{bar(job.share, size)}] {job.share:4.0%}")
        out.append(f"   {job.phase}{', ' if job.phase and note else ''}{note}")
        if job.best:
            out.append(f"   best so far  {job.best}")
        out.append("")
    if waiting:
        out.append("waiting: " + ", ".join(waiting))
    out += ["", "The shares are estimates. Ctrl+C closes this view, the searches go on."]
    return "\n".join(line[:width - 1] for line in out[:rows])


def watch(folders: list[Path], waiting: Path | None = None, once: bool = False) -> int:
    os.system("")                           # lets an old Windows console understand the codes below
    try:
        while True:
            jobs = []
            for folder in find(folders):
                try:
                    jobs.append(read(folder))
                except (OSError, ValueError):   # just being created
                    continue
            names = [line.split("|")[0].strip() for line in waiting.read_text(encoding="utf-8").splitlines()] if waiting else []
            begun = {job.skill for job in jobs}
            size = shutil.get_terminal_size((100, 40))
            text = picture(jobs, [n for n in names if n and n not in begun], size.columns, max(size.lines - 1, 10))
            if once:
                print(text)
                return 0
            sys.stdout.write("\x1b[2J\x1b[H" + text)
            sys.stdout.flush()
            if jobs and all(j.state not in ("running", "waiting") for j in jobs) and begun >= set(filter(None, names)):
                print("\n\nAll searches are finished.")
                return 0
            time.sleep(5)
    except KeyboardInterrupt:
        print()
        return 0
