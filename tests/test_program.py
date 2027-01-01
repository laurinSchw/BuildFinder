"""Command line, job folders and the local page, on the invented game."""
import http.client
import json
import multiprocessing
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

from buildfinder import jobs, server
from buildfinder.files import patient, swap_in
from buildfinder.search.finder import Effort
from tests import world

HOME = Path(__file__).resolve().parent.parent
TOY = {"BUILDFINDER_BACKEND": "tests.world:backend", "BUILDFINDER_WORKERS": "1"}


def write_often(path):
    for i in range(150):
        swap_in(Path(path), str(i) * 5000)


class Files(unittest.TestCase):
    def test_several_processes_write_the_same_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "shared.json"
            swap_in(path, "0" * 5000)
            writers = [multiprocessing.get_context("spawn").Process(target=write_often, args=(str(path),))
                       for _ in range(3)]
            for w in writers:
                w.start()
            while any(w.is_alive() for w in writers):
                text = patient(lambda: path.read_text(encoding="utf-8"))
                self.assertEqual(text, text[:len(text) // 5000] * 5000, "half a file")
            for w in writers:
                w.join()
                self.assertEqual(w.exitcode, 0)
            self.assertEqual([p.name for p in Path(folder).iterdir()], ["shared.json"])


class ImportCode(unittest.TestCase):
    def test_a_code_that_gives_other_numbers_is_reported(self):
        for lost, expected in ((False, 0), (True, 1)):
            with self.subTest(lost=lost), tempfile.TemporaryDirectory() as folder:
                backend = world.backend(1)
                kept = {}

                def export(build, goal):
                    kept["code"] = build.with_item("Weapon 2", None).with_item("Helmet", None) if lost else build
                    return "code"

                backend.export = export
                backend.reimport = lambda code, goal, skill: backend.engines[0].measure(kept[code], goal)
                job = jobs.create(Path(folder), jobs.Request("Bolt", 60, ("Seer",), "quick"))
                small = Effort(60, 60, 150, 1)
                with mock.patch.object(jobs, "load", lambda: backend), redirect_stdout(StringIO()), \
                        mock.patch.object(Effort, "named", lambda name: small):
                    jobs.run(Path(folder) / job)
                problems = jobs.read(Path(folder), job)["problems"]
                self.assertEqual(len([p for p in problems if "import code" in p]), expected, problems)


class Requests(unittest.TestCase):
    def test_bad_requests_are_refused(self):
        good = {"skill": "Bolt"}
        self.assertEqual(jobs.Request.parse(good, {"Bolt"}, {"Seer"}).level, 90)
        for bad in ({}, {"skill": "Nope"}, {"skill": ["Bolt"]}, {**good, "level": 101}, {**good, "level": "90"},
                    {**good, "level": True}, {**good, "effort": "max"}, {**good, "ascendancies": ["X"]},
                    {**good, "ascendancies": "Seer"}, {**good, "banned": [1]}, {**good, "enemy": "me"}, [],
                    {**good, "price": -1}, {**good, "price": "3"}, {**good, "price": True}, {**good, "price": float("nan")},
                    {**good, "good": 6}, {**good, "uniques": 1}, {**good, "min_resist": 76}, {**good, "min_ehp": 1.5},
                    {**good, "min_ehp": True}, {**good, "focus": "luck"}, {**good, "dodging": None}):
            with self.subTest(bad), self.assertRaises(ValueError):
                jobs.Request.parse(bad, {"Bolt"}, {"Seer"})

    def test_the_usual_aim_and_what_somebody_chose(self):
        """Nobody's taste is built in: resistances at their normal maximum, effective HP by level, the rest is a choice."""
        usual = jobs.Request.parse({"skill": "Bolt"}).goal()
        self.assertEqual((usual.min_resist, usual.must_resist, usual.min_chaos_resist, usual.min_ehp, usual.weight, usual.uniques),
                         (75, 75, 0, 20_000, 0.5, True))
        self.assertLess(jobs.Request.parse({"skill": "Bolt", "level": 45}).goal().min_ehp, 3_000)
        own = jobs.Request.parse({"skill": "Bolt", "price": 2.5, "good": 0, "uniques": False, "listed": False, "min_resist": 60,
                                  "min_chaos": 20, "min_ehp": 0, "focus": "damage"}).goal()
        self.assertEqual((own.price, own.good, own.uniques, own.listed, own.must_resist, own.min_chaos_resist, own.min_ehp, own.weight),
                         (2.5, 0, False, False, 60, 20, 0, 0.25))

    def test_old_searches_can_still_be_read(self):
        old = {"skill": "Bolt", "level": 90, "ascendancies": [], "effort": "quick", "enemy": "Pinnacle", "budget": "none", "banned": [], "seed": 0}
        self.assertEqual(jobs.Request.parse(old).budget, "none")


class CommandLine(unittest.TestCase):
    def call(self, *arguments):
        return subprocess.run([sys.executable, "-m", "buildfinder", *arguments], cwd=HOME, text=True,
                              capture_output=True, env={**os.environ, **TOY}, timeout=100)

    def test_search_writes_a_guide(self):
        with tempfile.TemporaryDirectory() as folder:
            done = self.call("search", "Bolt", "--level", "60", "--effort", "quick", "--classes", "Seer",
                             "--without", "Rich Belt", "--folder", folder)
            self.assertEqual(done.returncode, 0, done.stderr)
            info = jobs.read(Path(folder), "bolt-60-1")
            self.assertEqual((info["state"], info["problems"], info["ascendancy"]), ("done", [], "Seer"))
            raw = (Path(folder) / "bolt-60-1" / "guide.md").read_bytes()
            self.assertNotIn(b"\r", raw, "the page reads the guide line by line")
            text = raw.decode()
            self.assertIn("# Bolt: Seer", text)
            self.assertNotIn("Rich Belt", text)
            self.assertIn("## With cheap items", text)
            self.assertGreater(info["dps"], info["cautious"]["dps"])
            self.assertGreater(info["cautious"]["dps"], 0)
            self.assertEqual(len(re.findall(r"^```\n(\S+)\n```", text.split("\n## On the way there\n")[0], re.M)), 2, "the best build comes first, the page takes that one")

    def test_failure_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            done = self.call("search", "Hex", "--level", "60", "--effort", "quick", "--folder", folder)
            self.assertEqual(done.returncode, 1)
            self.assertEqual(jobs.read(Path(folder), "hex-60-1")["state"], "failed")

    def test_missing_calculator_is_said_plainly(self):
        done = subprocess.run([sys.executable, "-c", "import sys; from unittest import mock; "
                               "from buildfinder import __main__ as m; from buildfinder.backend import BackendMissing; "
                               "m.load = mock.Mock(side_effect=BackendMissing('no calculator')); "
                               "sys.exit(m.main(['skills']))"], cwd=HOME, text=True, capture_output=True)
        self.assertEqual((done.returncode, done.stderr.strip()), (2, "no calculator"))

    def test_skill_list(self):
        self.assertEqual(self.call("skills").stdout.split(), ["Bolt", "Smash"])


class Page(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.dict(os.environ, TOY)
        patch.start()
        self.addCleanup(patch.stop)
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.server, self.queue = server.make(self.root, 0)
        self.port = self.server.server_address[1]
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.queue.close)

    def call(self, method, path, body=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        if method == "POST":
            headers = {"X-Build-Finder": "1", **headers}
        connection.request(method, path, None if body is None else json.dumps(body),
                           {k.replace("_", "-"): v for k, v in headers.items()} if headers else {})
        reply = connection.getresponse()
        text = reply.read().decode()
        connection.close()
        return reply.status, text

    def wait(self, job, *states):
        end = time.time() + 60
        while time.time() < end:
            info = json.loads(self.call("GET", f"/api/jobs/{job}")[1])
            if info["state"] in states:
                return info
            time.sleep(0.1)
        self.fail(f"{job} stays {info['state']}")

    def test_search_from_click_to_guide_and_queue(self):
        self.assertIn("Build finder", self.call("GET", "/")[1])
        options = json.loads(self.call("GET", "/api/options")[1])
        self.assertEqual([s["name"] for s in options["skills"]], ["Bolt", "Smash"])
        for times in options["minutes"].values():
            self.assertEqual(times, sorted(times))
            self.assertEqual(len(times), 3)
        request = {"skill": "Bolt", "level": 60, "effort": "quick", "ascendancies": ["Seer"]}
        first, second, third = (json.loads(self.call("POST", "/api/jobs", request)[1])["id"] for _ in range(3))
        self.assertEqual(self.call("POST", f"/api/jobs/{third}/stop", {})[0], 200)
        self.assertEqual(self.wait(third, "stopped")["state"], "stopped")
        info = self.wait(first, "done")
        self.assertGreater(info["dps"], 0)
        self.assertIn("# Bolt: Seer", self.call("GET", f"/api/jobs/{first}/guide")[1])
        # what the page draws, and the list of good builds
        view = json.loads(self.call("GET", f"/api/jobs/{first}/view")[1])
        tree = {n["id"]: n for n in json.loads(self.call("GET", "/api/tree")[1])["nodes"]}
        self.assertLessEqual(set(view["nodes"]), set(tree))
        self.assertEqual(view["items"][0]["slot"], "Belt")
        self.assertFalse(info["saved"])
        for wanted in (True, True, False):
            self.assertEqual(self.call("POST", f"/api/jobs/{first}/save", {"saved": wanted})[0], 200)
            self.assertEqual(json.loads(self.call("GET", f"/api/jobs/{first}")[1])["saved"], wanted)
        self.assertEqual(self.call("POST", f"/api/jobs/{first}/save", {"saved": "yes"})[0], 400)
        self.assertEqual(self.call("POST", f"/api/jobs/{third}/save", {"saved": True})[0], 404, "nothing was found")
        self.assertEqual(self.call("GET", f"/api/jobs/{third}/view")[0], 404)
        self.wait(second, "running", "done")
        self.call("POST", f"/api/jobs/{second}/stop", {})
        self.wait(second, "stopped", "done", "failed")

    def test_a_build_that_cannot_be_drawn_says_why(self):
        job = jobs.create(self.root, jobs.Request("Bolt"))
        self.call("POST", f"/api/jobs/{job}/stop", {})
        (self.root / job / "guide.md").write_text("# Bolt\n", encoding="utf-8")
        status, text = self.call("GET", f"/api/jobs/{job}/view")
        self.assertEqual((status, json.loads(text)["error"]), (500, "this guide has no import code"))

    def test_other_websites_are_locked_out(self):
        body = {"skill": "Bolt"}
        self.assertEqual(self.call("GET", "/api/jobs", Host="evil.example")[0], 403)
        self.assertEqual(self.call("POST", "/api/jobs", body, Origin="http://evil.example")[0], 403)
        self.assertEqual(self.call("POST", "/api/jobs", body, X_Build_Finder="0")[0], 403)
        self.assertEqual(self.call("POST", "/api/jobs", {"skill": "x" * 30_000})[0], 400)
        for path in ("/api/jobs/..%2f..", "/api/jobs/../../README.md", "/api/jobs/nope", "/etc"):
            self.assertEqual(self.call("GET", path)[0], 404, path)
        self.assertEqual(json.loads(self.call("GET", "/api/jobs")[1]), [])

    def test_search_cut_off_by_a_restart_is_marked(self):
        job = jobs.create(self.root, jobs.Request("Bolt"))
        self.queue.closing = True
        jobs.set_state(self.root / job, "running")
        again = server.Queue(self.root)
        self.addCleanup(again.close)
        self.assertEqual(jobs.read(self.root, job)["state"], "interrupted")


if __name__ == "__main__":
    unittest.main()
