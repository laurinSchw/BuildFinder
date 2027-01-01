"""From which level gems are there, and the way to a build that a real search has found, with Path of Building."""
import json
import unittest
from pathlib import Path
from unittest import mock

from buildfinder import jobs, levelling
from buildfinder.backend import BackendMissing
from buildfinder.check import check
from buildfinder.engine import backend
from buildfinder.evaluator import Evaluator
from buildfinder.model import Build, Goal, Group, Item
from buildfinder.realism import judge

FINISHED = Path(__file__).with_name("finished_comet.json")       # Comet with an Infernalist of level 96, found by a quick search
BACKEND = None


def setUpModule():
    global BACKEND
    try:
        BACKEND = backend(1)
    except BackendMissing as error:
        raise unittest.SkipTest(str(error))


def tearDownModule():
    if BACKEND:
        BACKEND.engines[0].close()


class Gems(unittest.TestCase):
    def test_from_which_level_they_are_there(self):
        """Seen in the game: an uncut gem has to be at least of the level of the skill's tier."""
        data = BACKEND.data
        for name, level in (("Comet", 41), ("Flameblast", 52), ("Shattering Palm", 41), ("Tornado", 41), ("Viper Strike", 1), ("Ice Nova", 1),
                            ("Boneshatter", 1), ("Lightning Arrow", 1), ("Fireball", 6), ("Arc", 14), ("Cast on Critical", 58)):
            self.assertEqual(data.usable_from(name), level, name)
        self.assertEqual(data.gem_levels[:5] + data.gem_levels[-2:], (0, 3, 6, 10, 14, 84, 90))
        self.assertEqual({data.supports[n].level_req for n in ("Rapid Attacks I", "Rage II")}, {1, 45})
        self.assertLessEqual(max(s.level_req for s in data.supports.values()), 65, "searches for high levels know no limit")
        self.assertLessEqual(max(s.level_req for s in data.skills.values()), 65)

    def test_a_low_gem_is_weaker(self):
        goal = Goal()
        build = Build("Sorceress", "Stormweaver", 60, (Group("Spark", level=14, quality=0),), items=(("Weapon 1", Item("Withered Wand")),))
        weak, strong = (judge(BACKEND.engines[0].measure(build.with_main(Group("Spark", level=n, quality=0)), goal), goal).dps for n in (14, 20))
        self.assertLess(1.3 * weak, strong)
        self.assertEqual(check(BACKEND.data, build), [])
        self.assertEqual(check(BACKEND.data, build.with_main(Group("Spark", level=20, quality=0))), ["Spark of level 20 needs character level 90"])


class Way(unittest.TestCase):
    def test_the_way_to_a_real_build(self):
        data, final = BACKEND.data, Build.from_json(json.loads(FINISHED.read_text(encoding="utf-8")))
        evaluate = Evaluator(BACKEND.engines, jobs.Request("Comet", 96).goal())
        with mock.patch.object(levelling, "LEVELS", (2, 24, 60)):
            way = levelling.way(data, evaluate, final)
        self.assertEqual(way.usable, 41)
        self.assertLess(way.measured, 3000)
        self.assertEqual([s.level for s in way.stages if s.level < 41], [2, 24])
        before = frozenset()
        for stage in way.stages:
            with self.subTest(stage.level):
                build, goal = stage.build, levelling.aim(evaluate.goal, stage.level)
                self.assertEqual(check(data, build, goal), [])
                self.assertLess(before, build.nodes)
                self.assertLess(build.nodes, final.nodes)
                self.assertGreater(stage.dps, 0)
                self.assertLess(stage.missing, 0.5)
                self.assertEqual(stage.free, 0)
                self.assertLessEqual(data.gem_levels[build.main.level - 1], stage.level)
                self.assertEqual(build.main.skill == "Comet", bool(way.switch) and stage.level >= way.switch)
                for group in build.groups:
                    self.assertTrue(1 <= data.usable_from(group.skill) <= stage.level, group.skill)
                before = build.nodes
        last = way.stages[-1]
        goal = levelling.aim(evaluate.goal, last.level)
        again = judge(BACKEND.reimport(BACKEND.export(last.build, goal), goal, last.build.main.skill), goal)
        self.assertAlmostEqual(again.dps / last.dps, 1, places=2)
        self.assertAlmostEqual(again.ehp / last.ehp, 1, places=2)


if __name__ == "__main__":
    unittest.main()
