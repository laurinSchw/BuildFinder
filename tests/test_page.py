"""The second way into the page: improve a build that somebody brings along."""
import http.client
import json
import os
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

import buildfinder
from buildfinder import jobs, pobcode, server

TOY = {"BUILDFINDER_BACKEND": "tests.world:backend", "BUILDFINDER_WORKERS": "1"}
STEPS = [{"kind": "item", "where": "Belt", "title": "Belt: wear Rich Belt", "out": ["Sash"], "in": ["Rich Belt"],
          "before": {"dps": 100, "ehp": 900, "score": 3000}, "after": {"dps": 150, "ehp": 900, "score": 4500}}]


def stand_in():
    """Only what the page needs of buildfinder/improving.py, so that nothing is measured here."""
    class Request:
        @staticmethod
        def parse(raw):
            pobcode.parse(pobcode.decode(raw["code"]))
            return {"kind": "improve", "skill": "Bolt", "level": 60, **raw}

    def create(root, request):
        folder = root / "my-bolt-60-1"
        folder.mkdir()
        jobs.write_json(folder / "request.json", request)
        jobs.set_state(folder, "waiting")
        return folder.name

    module = types.ModuleType("buildfinder.improving")
    module.Request, module.create = Request, create
    return module


class Improve(unittest.TestCase):
    def setUp(self):
        module = stand_in()
        for patch in (mock.patch.dict(os.environ, TOY), mock.patch.dict(sys.modules, {module.__name__: module}),
                      mock.patch.object(buildfinder, "improving", module, create=True)):
            patch.start()
            self.addCleanup(patch.stop)
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.server, self.queue = server.make(self.root, 0)
        self.queue.close()                                  # the jobs only wait here
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, method, path, body=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        if method == "POST":
            headers = {"X-Build-Finder": "1", **headers}
        connection.request(method, path, None if body is None else json.dumps(body),
                           {k.replace("_", "-"): v for k, v in headers.items()})
        reply = connection.getresponse()
        text = reply.read().decode()
        connection.close()
        return reply.status, json.loads(text)

    def test_a_build_goes_in_and_its_steps_come_out(self):
        body = {"code": pobcode.encode("<PathOfBuilding2/>"), "effort": "quick", "budget": "cheap", "enemy": "Uber"}
        status, made = self.call("POST", "/api/improve", body)
        self.assertEqual(status, 201)
        job = made["id"]
        info = self.call("GET", "/api/jobs")[1][0]
        self.assertEqual((info["id"], info["state"], info["request"]), (job, "waiting", {
            "kind": "improve", "skill": "Bolt", "level": 60, **body}))
        self.assertEqual(self.call("GET", f"/api/jobs/{job}/steps")[0], 404, "not finished yet")
        jobs.write_json(self.root / job / "steps.json", STEPS)
        (self.root / job / "guide.md").write_text("# Bolt\n", encoding="utf-8")
        jobs.set_state(self.root / job, "done", dps=150, ehp=900, start_dps=100, start_ehp=900)
        self.assertEqual(self.call("GET", f"/api/jobs/{job}/steps"), (200, STEPS))
        info = self.call("GET", f"/api/jobs/{job}")[1]
        self.assertEqual((info["start_dps"], info["dps"], info["guide"]), (100, 150, True))
        self.assertEqual(self.call("POST", f"/api/jobs/{job}/save", {"saved": True}), (200, {"saved": True}))
        self.assertTrue(self.call("GET", f"/api/jobs/{job}")[1]["saved"])

    def test_a_long_code_is_taken_here_and_only_here(self):
        noise = "".join(f"<!--{os.urandom(60).hex()}-->" for _ in range(1500))
        code = pobcode.encode(f"<PathOfBuilding2>{noise}</PathOfBuilding2>")
        self.assertTrue(100_000 < len(code) < 200_000, len(code))
        self.assertEqual(self.call("POST", "/api/improve", {"code": code})[0], 201)
        self.assertEqual(self.call("POST", "/api/jobs", {"skill": "Bolt", "code": code})[0], 400)
        status, answer = self.call("POST", "/api/improve", {"code": code * 5})
        self.assertEqual((status, answer["error"]), (400, "This is too long for an import code."))

    def test_a_bad_code_gets_an_answer_and_no_job(self):
        status, answer = self.call("POST", "/api/improve", {"code": "https://example.com/build"})
        self.assertEqual(status, 400)
        self.assertIn("Please copy it again", answer["error"])
        self.assertNotIn("padding", answer["error"], "words of the program, not of the player")
        self.assertEqual(self.call("GET", "/api/jobs"), (200, []))

    def test_other_websites_are_locked_out_here_too(self):
        body = {"code": pobcode.encode("<PathOfBuilding2/>")}
        for headers in ({"Origin": "http://evil.example"}, {"Host": "evil.example"}, {"X_Build_Finder": "0"}):
            self.assertEqual(self.call("POST", "/api/improve", body, **headers)[0], 403, headers)
        self.assertEqual(self.call("GET", "/api/jobs"), (200, []))
        for path in ("/api/jobs/nope/steps", "/api/jobs/../steps", "/api/jobs/..%2f../steps"):
            self.assertEqual(self.call("GET", path)[0], 404, path)


if __name__ == "__main__":
    unittest.main()
