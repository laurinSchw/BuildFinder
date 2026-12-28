"""The second way into the page: improve a build that somebody brings along."""
import http.client
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from buildfinder import jobs, pobcode, server

TOY = {"BUILDFINDER_BACKEND": "tests.world:backend", "BUILDFINDER_WORKERS": "1"}
STEPS = [{"kind": "item", "where": "Belt", "title": "Belt: wear Rich Belt", "out": ["Sash"], "in": ["Rich Belt"],
          "before": {"dps": 100, "ehp": 900, "score": 3000}, "after": {"dps": 150, "ehp": 900, "score": 4500}}]

CODE = pobcode.encode('<PathOfBuilding2><Build level="60"/><Skills><SkillSet><Skill><Gem nameSpec="Bolt"/></Skill>'
                      "</SkillSet></Skills></PathOfBuilding2>")


class Improve(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.dict(os.environ, TOY)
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
        asked = {"effort": "quick", "budget": "cheap", "enemy": "Uber"}
        status, made = self.call("POST", "/api/improve", {"code": CODE, **asked})
        self.assertEqual(status, 201)
        job = made["id"]
        info = self.call("GET", "/api/jobs")[1][0]
        self.assertEqual((info["id"], info["state"]), (job, "waiting"))
        self.assertLessEqual({"kind": "improve", "skill": "Bolt", "level": 60, **asked}.items(), info["request"].items())
        self.assertNotIn("code", info["request"], "the page asks for this list every two seconds")
        self.assertEqual(self.call("GET", f"/api/jobs/{job}/steps")[0], 404, "not finished yet")
        for name, value in (("steps", STEPS), ("start", {"nodes": [1, 2, 3]}), ("build", {"nodes": [2, 3, 4, 5]})):
            jobs.write_json(self.root / job / f"{name}.json", value)
        (self.root / job / "guide.md").write_text("# Bolt\n", encoding="utf-8")
        jobs.set_state(self.root / job, "done", dps=150, ehp=900, start_dps=100, start_ehp=900)
        self.assertEqual(self.call("GET", f"/api/jobs/{job}/steps"), (200, {
            "steps": STEPS, "come": [4, 5], "go": [1],
            "wanted": {"fire": 75, "cold": 75, "lightning": 75, "chaos": 0}}), "level 60 needs no chaos resistance")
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
        body = {"code": CODE}
        for headers in ({"Origin": "http://evil.example"}, {"Host": "evil.example"}, {"X_Build_Finder": "0"}):
            self.assertEqual(self.call("POST", "/api/improve", body, **headers)[0], 403, headers)
        self.assertEqual(self.call("GET", "/api/jobs"), (200, []))
        for path in ("/api/jobs/nope/steps", "/api/jobs/../steps", "/api/jobs/..%2f../steps"):
            self.assertEqual(self.call("GET", path)[0], 404, path)


if __name__ == "__main__":
    unittest.main()
