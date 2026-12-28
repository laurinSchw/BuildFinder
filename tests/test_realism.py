"""Every mistake Path of Building tempted the first version into, one by one."""
import math
import unittest
from dataclasses import replace

from buildfinder.model import Goal
from buildfinder.realism import Facts, Source, judge, misses

BOSS, MAPS = Goal(), Goal(enemy="None")


def dps(source, goal=BOSS, **facts):
    return judge(Facts((source,), ehp=10_000, **facts), goal).dps


class Damage(unittest.TestCase):
    def test_plain_hits_are_left_alone(self):
        verdict = judge(Facts((Source("hit", 1000.0),), ehp=10_000), BOSS)
        self.assertEqual(verdict.dps, 1000)
        self.assertEqual(verdict.corrections, ())
        self.assertAlmostEqual(verdict.score, 1000 * math.sqrt(10_000))

    def test_minimum_values(self):
        goal = Goal(must_resist=70, min_chaos_resist=30, min_ehp=20_000)
        good = Facts((Source("hit", 1000),), ehp=25_000, max_hits=(5000,) * 5, resists=(75, 75, 75), chaos_resist=30)
        self.assertEqual(misses(good, 25_000, goal), ())
        full = judge(good, goal).score
        last = full
        for resist in (74, 70, 69, 60, 0, -60):          # always worse, but never flat
            score = judge(replace(good, resists=(75, 75, resist)), goal).score
            self.assertLess(score, last)
            self.assertGreater(score, 0)
            last = score
        self.assertGreater(judge(replace(good, resists=(70, 70, 70)), goal).score, 0.75 * full)
        self.assertLess(judge(replace(good, resists=(75, 75, 60)), goal).score, 0.4 * full)
        self.assertEqual(misses(replace(good, resists=(75, 69, 75)), 25_000, goal),
                         ("69% cold resistance instead of 70%",))
        self.assertEqual(len(misses(replace(good, chaos_resist=10), 9_000, goal)), 2)
        self.assertEqual(misses(replace(good, chaos_resist=-60, chaos_immune=True), 25_000, goal), ())
        self.assertLess(judge(replace(good, ehp=10_000), goal).score, 0.3 * full)
        self.assertLess(judge(replace(good, chaos_resist=0), goal).score, 0.6 * full)

    def test_bone_shrapnel_needs_a_kill(self):
        self.assertEqual(dps(Source("shrapnel", 755_000, needs=("kill",))), 0)
        self.assertEqual(dps(Source("shrapnel", 755_000, needs=("kill",)), MAPS), 755_000)

    def test_essence_drain_bomb_that_nothing_sets_off(self):
        for goal in (BOSS, MAPS):
            self.assertEqual(dps(Source("bomb", 4e6, needs=("detonator",)), goal), 0)

    def test_spell_that_is_never_triggered(self):
        self.assertEqual(dps(Source("spell", 1e6, kind="trigger", needs=("no_trigger",)), MAPS), 0)

    def test_storm_of_one_and_a_half_seconds_every_ten(self):
        storm = Source("icestorm", 1000, duration=1.5, interval=10, counted_as_lasting=True)
        self.assertAlmostEqual(dps(storm), 150)

    def test_storm_that_overlaps_counts_fully(self):
        storm = Source("storm", 1000, duration=6, interval=2, counted_as_lasting=True)
        self.assertEqual(dps(storm), 1000)

    def test_raining_bolts_mostly_miss_one_boss(self):
        rain = Source("rain", 1000, area_radius=3.0, bolt_radius=0.5)
        self.assertAlmostEqual(dps(rain), 250)
        self.assertLess(dps(rain, Goal(boss_radius=0.5)), dps(rain))
        self.assertEqual(dps(Source("rain", 1000, area_radius=1.0, bolt_radius=0.5)), 1000)

    def test_rare_bleeding_is_not_permanent(self):
        rare = dps(Source("bleed", 1000, kind="ailment", chance=0.08, hits_per_second=1, duration=5))
        self.assertAlmostEqual(rare, 1000 * (1 - 0.92 ** 5))
        sure = dps(Source("bleed", 1000, kind="ailment", chance=1.0, hits_per_second=1, duration=5))
        self.assertEqual(sure, 1000)

    def test_hammer_of_the_gods_has_to_earn_its_glory(self):
        hammer = Source("hammer", 4_600_000, uses_per_second=1.0, max_uses_per_second=0.2)
        self.assertAlmostEqual(dps(hammer), 920_000)

    def test_only_twelve_crag_leapers_reach_the_boss(self):
        self.assertAlmostEqual(dps(Source("leaper", 2700, kind="minion", count=27, melee_minion=True)), 1200)
        self.assertEqual(dps(Source("archer", 2700, kind="minion", count=27)), 2700)

    def test_side_effect_of_a_support_is_not_the_skill(self):
        self.assertEqual(dps(Source("lightning", 5000, from_main=False)), 0)

    def test_broken_numbers_count_nothing(self):
        for bad in (math.inf, math.nan, -5.0):
            self.assertEqual(dps(Source("bug", bad)), 0)


class Costs(unittest.TestCase):
    def test_arc_that_pays_for_four_percent_of_its_mana(self):
        self.assertAlmostEqual(dps(Source("arc", 1000), mana_cost=100, mana_gain=4), 40)

    def test_blood_mage_that_pays_with_its_life(self):
        self.assertAlmostEqual(dps(Source("comet", 1000), life_cost=900, life_gain=600), 1000 * 2 / 3)

    def test_the_worse_of_both_costs_decides(self):
        self.assertAlmostEqual(dps(Source("x", 1000), mana_cost=10, mana_gain=5,
                                   life_cost=10, life_gain=9), 500)

    def test_covered_costs_are_free(self):
        self.assertEqual(dps(Source("x", 1000), mana_cost=10, mana_gain=10), 1000)


class Defence(unittest.TestCase):
    def test_grasping_wounds_cannot_fake_372k(self):
        verdict = judge(Facts((Source("x", 1),), ehp=372_000, max_hits=(5000,) * 5), BOSS)
        self.assertAlmostEqual(verdict.ehp, 30_000)

    def test_immunity_to_one_type_does_not_switch_the_limit_off(self):
        verdict = judge(Facts((Source("x", 1),), ehp=372_000, max_hits=(5000, 5000, 5000, 5000, math.inf)), BOSS)
        self.assertAlmostEqual(verdict.ehp, 30_000)

    def test_more_than_enough_life_hardly_counts(self):
        def score(ehp):
            return judge(Facts((Source("x", 1),), ehp=ehp), BOSS).score
        self.assertAlmostEqual(score(40_000) / score(10_000), 2)
        self.assertGreater(score(160_000), score(40_000))
        self.assertLess(score(160_000), 1.3 * score(40_000))

    def test_real_builds_are_not_touched(self):
        # numbers of the old Comet guide
        facts = Facts((Source("x", 1),), ehp=22_289, max_hits=(6104, 20967, 19521, 19521, 13479))
        self.assertEqual(judge(facts, BOSS).ehp, 22_289)

    def test_missing_resistance_costs_score_step_by_step(self):
        scores = [judge(Facts((Source("x", 100),), ehp=10_000, resists=(r, 75, 75)), BOSS).score
                  for r in (75, 60, 30, -60)]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertGreater(scores[-1], 0)
        self.assertLess(scores[2], scores[0] * 0.6)


class HardRules(unittest.TestCase):
    def broken(self, **facts):
        verdict = judge(Facts((Source("x", 100),), ehp=10_000, **facts), BOSS)
        return verdict.score == 0 and not verdict.valid

    def test_too_much_spirit(self):
        self.assertTrue(self.broken(spirit=100, spirit_used=130))
        self.assertFalse(self.broken(spirit=100, spirit_used=100))

    def test_second_curse_the_game_does_not_allow(self):
        self.assertTrue(self.broken(curses=2, curse_limit=1))
        self.assertFalse(self.broken(curses=2, curse_limit=2))

    def test_errors_of_the_engine_count(self):
        self.assertTrue(self.broken(problems=("boots that trigger the skill are missing",)))


if __name__ == "__main__":
    unittest.main()
