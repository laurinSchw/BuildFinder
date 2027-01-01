"""The page. Runs only on this PC, one search at a time, the others wait."""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import improving, jobs, pobcode
from .backend import Backend, load, workers
from .search import skills
from .search.finder import Effort

PAGE = Path(__file__).with_name("page.html")
HOME = Path(__file__).resolve().parent.parent
LOW = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
MOST_BODY = 20_000
MOST_CODE = 220_000                        # an import code can have 200 kB
SPEED = 150                                # builds per second and process, measured on this PC


class Queue:
    """Starts waiting searches one after the other, each in its own process."""

    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.child: subprocess.Popen | None = None
        self.current = ""
        self.closing = False
        self.wake = threading.Condition()
        for job in self.ids():
            info = jobs.read(root, job)
            if info and info["state"] == "running":      # the PC was switched off
                jobs.set_state(root / job, "interrupted")
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def ids(self) -> list[str]:
        found = [d for d in self.root.iterdir() if d.is_dir() and (d / "state.json").is_file()]
        return [d.name for d in sorted(found, key=lambda d: -d.stat().st_ctime)]

    def add(self, request, create=jobs.create) -> str:
        job = create(self.root, request)
        with self.wake:
            self.wake.notify()
        return job

    def stop(self, job: str) -> bool:
        with self.wake:
            info = jobs.read(self.root, job)
            if not info or info["state"] not in ("waiting", "running"):
                return False
            (self.root / job / "stop").touch()
            if info["state"] == "waiting" and job != self.current:
                jobs.set_state(self.root / job, "stopped")
            return True

    def _next(self) -> str | None:
        waiting = [j for j in self.ids() if jobs.read(self.root, j)["state"] == "waiting"]
        return waiting[-1] if waiting else None

    def _loop(self) -> None:
        while not self.closing:
            with self.wake:
                job = self._next()
                if job is None:
                    self.wake.wait(5)
                    continue
                self.current = job
            folder = self.root / job
            with open(folder / "output.log", "w", encoding="utf-8") as output:
                self.child = subprocess.Popen(
                    [sys.executable, "-m", "buildfinder", "work", str(folder)], cwd=HOME,
                    stdout=output, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=LOW)
                self.child.wait()
            self.child, self.current = None, ""
            if jobs.read(self.root, job)["state"] in ("waiting", "running"):
                jobs.set_state(folder, "interrupted")

    def close(self) -> None:
        self.closing = True
        with self.wake:
            self.wake.notify()
        child = self.child
        if child and child.poll() is None:
            child.terminate()
            child.wait(10)
        self.thread.join(10)


def choices(backend: Backend) -> dict:
    """What can be picked on the page."""
    data = backend.data
    classes: dict[str, list[str]] = {}
    for ascendancy, character in sorted(data.classes.items()):
        classes.setdefault(character, []).append(ascendancy)
    return {
        "skills": sorted(({"name": n, "tags": sorted(s.tags), "level": s.level_req} for n, s in data.skills.items()
                          if s.shown and not s.buff), key=lambda s: s["name"]),
        "classes": classes,
        "leagues": backend.leagues(),
        # how much longer it takes without a skill
        "comparing": round(sum(skills.LOOKS.work(len(skills.offered(data, data.classes, 100)))) / (SPEED * workers()) / 60, 1),
        # minutes for 1, 2, 3 ... classes
        "minutes": {name: [round(Effort.named(name).measures(n, sum(not (p.weapons or p.single) for p in data.plans)) / (SPEED * workers()) / 60, 1)
                           for n in range(1, len(data.classes) + 1)] for name in ("quick", "normal", "deep")},
    }


def changes(folder: Path) -> dict:
    """An improvement for the page: its steps, the passives that come and go, and the values it aimed for."""
    asked = jobs.read_json(folder / "request.json")
    goal = jobs.Request(asked["skill"], asked["level"]).goal()
    old, new = (set(jobs.read_json(folder / name)["nodes"]) for name in ("start.json", "build.json"))
    return {"steps": jobs.read_json(folder / "steps.json"), "come": sorted(new - old), "go": sorted(old - new),
            "wanted": {**dict.fromkeys(("fire", "cold", "lightning"), goal.min_resist), "chaos": goal.min_chaos_resist}}


class Pictures:
    """What the page draws. Each one is made only once."""

    def __init__(self, picture):
        self.picture = picture
        self.lock = threading.Lock()
        self.drawn = ""

    def _need(self):
        if self.picture is None:
            raise RuntimeError("there is nothing that could draw a build")
        return self.picture

    def tree(self) -> str:
        with self.lock:
            self.drawn = self.drawn or self._need()(None)
            return self.drawn

    def build(self, folder: Path) -> str:
        with self.lock:
            return jobs.view(folder, self._need())


class Handler(BaseHTTPRequestHandler):
    server_version = "BuildFinder"
    queue: Queue
    options: dict
    pictures: Pictures

    def _local(self) -> bool:
        """Only this PC's own page may talk to us, no other website can."""
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in hosts and (
            origin is None or origin in {f"http://{h}" for h in hosts})

    def _send(self, status: int, body, kind: str = "application/json") -> None:
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                         "frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if not self._local():
            return self._send(403, {"error": "only for this PC"})
        path = self.path.split("?")[0]
        if path == "/":
            return self._send(200, PAGE.read_bytes(), "text/html")
        if path == "/api/options":
            return self._send(200, self.options)
        if path == "/api/tree":
            return self._picture(self.pictures.tree)
        if path == "/api/jobs":
            infos = [jobs.read(self.queue.root, j) for j in self.queue.ids()]
            for info in infos:
                info["log"] = info["log"][-1:]
            return self._send(200, infos)
        parts = path.strip("/").split("/")
        if len(parts) in (3, 4) and parts[:2] == ["api", "jobs"]:
            info = jobs.read(self.queue.root, parts[2])
            if info and len(parts) == 3:
                return self._send(200, info)
            if info and parts[3] == "guide" and info["guide"]:
                return self._send(200, (self.queue.root / parts[2] / "guide.md").read_bytes(), "text/plain")
            if info and parts[3] == "steps" and (self.queue.root / parts[2] / "steps.json").is_file():
                return self._send(200, changes(self.queue.root / parts[2]))
            if info and parts[3] == "view" and info["guide"]:
                return self._picture(lambda: self.pictures.build(self.queue.root / parts[2]))
        self._send(404, {"error": "not found"})

    def _picture(self, make):
        try:
            return self._send(200, make().encode())
        except (RuntimeError, OSError, subprocess.SubprocessError) as error:
            return self._send(500, {"error": str(error)})

    def do_POST(self):
        if not self._local() or self.headers.get("X-Build-Finder") != "1":
            length = self.headers.get("Content-Length") or ""
            if length.isdecimal():      # or the sender sees a cut connection only
                self.rfile.read(min(int(length), MOST_BODY))
            return self._send(403, {"error": "only for this PC"})
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 <= size <= (MOST_CODE if self.path == "/api/improve" else MOST_BODY):
                self.rfile.read(max(0, min(size, 20 * MOST_CODE)))      # or the browser sees a cut connection only
                raise ValueError("This is too long for an import code." if self.path == "/api/improve"
                                 else "request too large")
            raw = json.loads(self.rfile.read(size) or b"{}")
            if isinstance(raw, dict) and raw.get("league") and raw["league"] not in self.options["leagues"]:
                raise ValueError("there is no league of that name, please pick one from the list")
            if self.path == "/api/jobs":
                request = jobs.Request.parse(
                    raw, {s["name"]: s["level"] for s in self.options["skills"]},
                    {a for names in self.options["classes"].values() for a in names})
                return self._send(201, {"id": self.queue.add(request)})
            if self.path == "/api/improve":
                return self._send(201, {"id": self.queue.add(improving.Request.parse(raw), improving.create)})
            parts = self.path.strip("/").split("/")
            if len(parts) == 4 and parts[:2] == ["api", "jobs"] and parts[3] == "save":
                if not isinstance(raw, dict) or not isinstance(raw.get("saved"), bool):
                    raise ValueError("saved has to be true or false")
                done = jobs.save(self.queue.root, parts[2], raw["saved"])
                return self._send(200 if done else 404, {"saved": done and raw["saved"]})
            if len(parts) == 4 and parts[:2] == ["api", "jobs"] and parts[3] == "stop":
                done = self.queue.stop(parts[2])
                return self._send(200 if done else 409, {"stopped": done})
        except pobcode.BadCode:
            return self._send(400, {"error": "This is not an import code from Path of Building 2, or a part of it "
                                             "is missing. Please copy it again."})
        except (ValueError, UnicodeDecodeError) as error:
            return self._send(400, {"error": str(error)})
        self._send(404, {"error": "not found"})

    def log_message(self, *_):
        pass


def make(root: Path, port: int):
    backend = load(1)
    for engine in backend.engines:
        engine.close()
    queue = Queue(root)
    handler = type("BoundHandler", (Handler,), {
        "queue": queue, "options": choices(backend), "pictures": Pictures(backend.picture)})
    return ThreadingHTTPServer(("127.0.0.1", port), handler), queue


def serve(root: Path, port: int, browser: bool = True) -> int:
    server, queue = make(root, port)
    address = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Build finder: {address}\nClose this window to stop it.", flush=True)
    if browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        queue.close()
        server.server_close()
    return 0
