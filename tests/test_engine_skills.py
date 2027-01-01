"""The first rounds of the comparison of skills with the real Path of Building, for a handful of them.

Skipped when Path of Building is not there.
"""
import unittest

from buildfinder import jobs
from buildfinder.backend import BackendMissing
from buildfinder.check import check
from buildfinder.engine import backend
from buildfinder.evaluator import Evaluator
from buildfinder.search import skills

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


class Order(unittest.TestCase):
    def test_strong_and_weak_skills_are_told_apart(self):
        """Full searches ended at 7.9M damage per second for Flameblast, 2 to 3M for Viper Strike, 273k for Ice Nova and
        165k for Tornado, each with its own class. Viper Strike is weak until it has passives for poison."""
        goal = jobs.Request("", 90).goal()
        evaluate = Evaluator(BACKEND.engines, goal)
        screening = skills.Screening(BACKEND.data, evaluate, 90, ["Gemling Legionnaire"], looks=skills.Looks(600, (0, 0), (0, 0), (0, 0)),
                                     only=("Flameblast", "Viper Strike", "Ice Nova", "Tornado"))
        ranked = screening.run()
        scores = {c.skill: c.score for c in ranked}
        self.assertEqual({c.skill for c in ranked[:2]}, {"Flameblast", "Viper Strike"}, scores)
        self.assertGreater(ranked[1].score, 2 * ranked[2].score, scores)
        for one in ranked:
            with self.subTest(one.skill):
                facts = one.arm.state.verdict.facts
                self.assertEqual(check(BACKEND.data, one.arm.state.build, goal), [])
                self.assertEqual([round(r) for r in facts.resists], [75, 75, 75], "the common clothes see to that")

    def test_what_every_spear_can_do_is_no_skill(self):
        names = skills.offered(BACKEND.data, ["Lich"], 90)
        self.assertNotIn("Spear Throw", names)
        self.assertNotIn("Explosive Concoction", names)
        self.assertIn("Explosive Concoction", skills.offered(BACKEND.data, ["Pathfinder"], 90))
        self.assertLessEqual({"Firebolt", "Summon Spectre", "Comet"}, names.keys())


if __name__ == "__main__":
    unittest.main()
