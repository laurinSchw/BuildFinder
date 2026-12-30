"""The view in the terminal that shows how far searches are."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from buildfinder import watch
from buildfinder.search.finder import Effort


class Watch(unittest.TestCase):
    def setUp(self):
        place = tempfile.TemporaryDirectory()
        self.addCleanup(place.cleanup)
        self.root = Path(place.name)

    def job(self, name="Comet", state="running", log=(), classes=2):
        folder = self.root / name
        folder.mkdir(exist_ok=True)
        (folder / "request.json").write_text(json.dumps({"skill": name, "effort": "quick", "ascendancies": ["A", "B"][:classes]}))
        (folder / "state.json").write_text(json.dumps({"state": state}))
        (folder / "progress.log").write_text("\n".join(f"10:{i:02}:00  {line}" for i, line in enumerate(log)))
        return folder

    LOOKS = [f"first look  {c} / {p}: 10 DPS, 5 EHP, score {s}" for s, (c, p) in enumerate((c, p) for c in "AB" for p in ("free", "mana"))]

    def test_the_share_only_grows(self):
        rest = len(watch.rounds(4, 2, Effort.named("quick")))
        log = [*self.LOOKS, *["second look  B / free: 90 DPS, 5 EHP, score 1,900"] * rest]
        shares = [watch.read(self.job(log=log[:n])).share for n in range(3, len(log) + 1)]      # from the second class on the plans are known
        self.assertEqual(shares, sorted(shares))
        self.assertLess(shares[-1], 1)

    def test_the_rounds_add_up_like_the_search_plans_them(self):
        effort = Effort.named("quick")
        for classes, plans in ((27, 4), (6, 7), (1, 1)):
            arms = classes * plans
            total = arms * effort.first + plans * watch.TEMPLATES + sum(watch.rounds(arms, classes, effort)) + effort.finalists * effort.final
            self.assertEqual(total, effort.measures(classes, plans))

    def test_the_best_build_and_the_end(self):
        status = watch.read(self.job(state="done", log=[*self.LOOKS, "finished  A / mana: 900 DPS, 50 EHP, score 9,000"]))
        self.assertEqual((status.share, status.best), (1.0, "A: 900 DPS, 50 EHP"))

    def test_one_folder_or_many(self):
        folder = self.job()
        self.assertEqual(watch.find([self.root]), [folder])
        self.assertEqual(watch.find([folder, self.root]), [folder])

    def test_the_picture_fits(self):
        jobs = [watch.read(self.job(log=self.LOOKS))]
        text = watch.picture(jobs, ["Spark"], 60)
        self.assertIn("waiting: Spark", text)
        self.assertLessEqual(max(map(len, text.splitlines())), 60)


if __name__ == "__main__":
    unittest.main()
