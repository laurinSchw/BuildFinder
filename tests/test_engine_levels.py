"""New builds for characters that are not at the end of the game yet.

Skipped when Path of Building is not there.
"""
import unittest
from dataclasses import replace

from buildfinder import jobs
from buildfinder.backend import BackendMissing
from buildfinder.check import check
from buildfinder.engine import CAMPAIGN, backend
from buildfinder.engine.game import REWARD_LEVELS
from buildfinder.evaluator import Evaluator
from buildfinder.model import Build, Goal, Group, Item
from buildfinder.realism import judge
from buildfinder.search.finder import Effort, Finder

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


class LowLevels(unittest.TestCase):
    def setUp(self):
        self.data, self.engine = BACKEND.data, BACKEND.engines[0]

    def bare(self, level: int) -> Build:
        return Build("Sorceress", "Stormweaver", level, (Group("Ice Nova"),), items=(("Weapon 1", Item("Attuned Wand")),))

    def test_a_character_only_has_what_the_campaign_gave_so_far(self):
        """Every act takes 10 % of the resistances, and some bosses give 10 % back."""
        self.assertEqual(set(REWARD_LEVELS), set(CAMPAIGN))
        for level, spirit, resists in ((20, 30, (-10, 0, -10)), (36, 30, (-20, -10, -10)), (40, 60, (-10, -10, -10)),
                                       (60, 100, (-30, -30, -30)), (64, 100, (-40, -40, -40)), (65, 100, (-50, -50, -50)), (90, 100, (-50, -50, -50))):
            with self.subTest(level=level):
                facts = self.engine.measure(self.bare(level), Goal())
                self.assertEqual((facts.spirit, facts.resists), (spirit, resists))

    def test_the_import_code_knows_the_act(self):
        build = self.bare(40)
        ours = judge(self.engine.measure(build, Goal()), Goal())
        code = judge(BACKEND.reimport(BACKEND.export(build, Goal()), Goal(), "Ice Nova"), Goal())
        self.assertEqual((ours.facts.resists, ours.facts.spirit), (code.facts.resists, code.facts.spirit))
        self.assertAlmostEqual(ours.ehp, code.ehp, delta=1)

    def test_a_search_at_level_40_keeps_all_rules(self):
        """Before, it put on runes for level 50 and boots for level 52."""
        request = jobs.Request.parse({"skill": "Ice Nova", "level": 40}, {name: skill.level_req for name, skill in self.data.skills.items()})
        evaluate = Evaluator([self.engine], request.goal())
        data = replace(self.data, plans=self.data.plans[:1])
        best = Finder(data, evaluate, "Ice Nova", 40, ascendancies=["Stormweaver"], effort=Effort(300, 300, 1500, 1)).run().best
        self.assertGreater(best.verdict.dps, 0)
        self.assertEqual(check(self.data, best.build, evaluate.goal), [])
        self.assertTrue(list(best.build.runes()))
        self.assertEqual(self.data.capping, {"Rune of the Prism": 10}, "with it nobody gets beyond 65 %")
        self.assertNotIn("Rune of the Prism", list(best.build.runes()))
        self.assertTrue(any("MovementVelocity" in a.mod for a in best.build.item("Boots").affixes))


if __name__ == "__main__":
    unittest.main()
