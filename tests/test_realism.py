"""Every mistake Path of Building tempted the first version into, one by one."""
import math
import unittest
from dataclasses import replace

from buildfinder.engine import minion_source
from buildfinder.model import Goal
from buildfinder.realism import Facts, Source, judge, misses, with_breaks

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
        rounded = replace(goal, min_ehp=round(20_000 * 1.0, -2))         # a float, as jobs.Request.goal makes it
        self.assertEqual(misses(good, 19_997, rounded), (), "nobody cares about three points")
        self.assertEqual(misses(good, 19_700, rounded), ("19,700 effective HP instead of 20,000",))
        self.assertIn("12 attribute points too few", misses(replace(good, missing_attributes=12), 25_000, goal)[0])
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

    def test_a_rare_but_sure_bleeding_ends_before_the_next_hit(self):
        """One hit in 8 seconds, bleeding for 5: there 5 of 8 seconds, however sure it is."""
        rare = dps(Source("bleed", 1000, kind="ailment", chance=1.0, hits_per_second=1 / 8, duration=5))
        self.assertAlmostEqual(rare, 1000 * 5 / 8)

    def test_hammer_of_the_gods_has_to_earn_its_glory(self):
        hammer = Source("hammer", 4_600_000, uses_per_second=1.0, max_uses_per_second=0.2)
        self.assertAlmostEqual(dps(hammer), 920_000)

    def test_barrage_repeats_one_shot_per_cooldown(self):
        """Path of Building doubles every shot, a player gets the next one doubled."""
        slow = dps(Source("arrow", 2000, empowered=(2.0, 5.0, 0.5, 1.0)))       # 4.5 shots in 5 seconds, one twice
        self.assertAlmostEqual(slow, 1000 * 5.5 / 5)
        fast = dps(Source("arrow", 2000, empowered=(2.0, 2.0, 0.5, 4.0)))       # costs two shots, brings one
        self.assertAlmostEqual(fast, 1000)

    def test_only_twelve_crag_leapers_reach_the_boss(self):
        self.assertAlmostEqual(dps(Source("leaper", 2700, kind="minion", count=27, melee_minion=True)), 1200)
        self.assertEqual(dps(Source("archer", 2700, kind="minion", count=27)), 2700)

    def test_side_effect_of_a_support_is_not_the_skill(self):
        self.assertEqual(dps(Source("lightning", 5000, from_main=False)), 0)

    def test_broken_numbers_count_nothing(self):
        for bad in (math.inf, math.nan, -5.0):
            self.assertEqual(dps(Source("bug", bad)), 0)


    def test_the_best_of_few_ailments_is_not_as_good_as_the_best_of_many(self):
        """Ten ignites at once: the best has 10/11 of the highest roll. With one it is the middle."""
        many = Source("ignite", 100, kind="ailment", chance=1, hits_per_second=2, duration=5, roll=(0.4, 10 / 11))
        self.assertAlmostEqual(dps(many), 100)
        few = replace(many, hits_per_second=0.2)
        self.assertAlmostEqual(dps(few), 100 * (0.4 + 0.6 * 0.5) / (0.4 + 0.6 * 10 / 11))
        self.assertAlmostEqual(dps(replace(few, roll=(1, 10 / 11))), 100, msg="every roll is the same")
        self.assertAlmostEqual(dps(replace(few, roll=None)), 100, msg="poison adds up, there is no best one")

    def test_critical_ailments_are_as_rare_as_the_hits_that_really_happen(self):
        """10 % critical hits, ten times as strong. Among 20 hits there is almost always one, among 2 there is not."""
        sure = 1 - 0.9 ** 20
        many = Source("bleed", 100, kind="ailment", chance=1, hits_per_second=4, duration=5, roll=(1, 20 / 21), crit=(0.1, sure, 10))
        self.assertAlmostEqual(dps(many), 100)
        few = replace(many, hits_per_second=0.4)
        self.assertAlmostEqual(dps(few), 100 * (1 + 0.19 * 9) / (1 + sure * 9))
        self.assertAlmostEqual(dps(replace(many, hits_per_second=40)), 100, msg="never more than Path of Building says")

    def test_everybody_decides_how_much_defence_counts(self):
        hit = Source("hit", 100)
        for weight, more in ((0.25, 2 ** 0.25), (0.5, 2 ** 0.5), (1.0, 2)):
            thin, thick = (judge(Facts((hit,), ehp=ehp), replace(BOSS, weight=weight)).score for ehp in (10_000, 20_000))
            self.assertAlmostEqual(thick / thin, more)

    def test_dodging_costs_time_but_not_for_minions(self):
        hit = Source("hit", 100)
        self.assertAlmostEqual(with_breaks(Facts((hit,), ehp=10_000), BOSS).dps, 70)
        self.assertAlmostEqual(with_breaks(Facts((hit,), ehp=10_000, busy=0.5), BOSS).dps, 35)
        self.assertAlmostEqual(with_breaks(Facts((hit,), ehp=10_000, minions=3), BOSS).dps, 100)

    def test_the_strongest_ailment_goes_on_while_the_player_is_busy(self):
        ignite = Source("ignite", 100, kind="ailment", chance=1, hits_per_second=1, duration=8, roll=(1, 0.9))
        poison, hit = replace(ignite, name="poison", roll=None), Source("hit", 100)
        self.assertAlmostEqual(dps(ignite, busy=0.4), 100)
        self.assertAlmostEqual(dps(replace(ignite, duration=1), busy=0.4), 60, msg="until it is over")
        verdict = judge(Facts((ignite, poison, hit), ehp=10_000, busy=0.4), BOSS)
        self.assertAlmostEqual(verdict.dps, 100 + 60 + 60)
        self.assertIn("everything but ailments", [c.target for c in verdict.corrections])

    def test_an_ailment_ends_in_the_pause_between_two_bursts(self):
        """Three strikes at once every 4 seconds: a bleed of 2 seconds is there half of the time, not always."""
        steady = Source("bleed", 100, kind="ailment", chance=1, hits_per_second=0.75, duration=2)
        self.assertAlmostEqual(dps(steady), 100)
        self.assertAlmostEqual(dps(replace(steady, burst=3)), 50)
        self.assertAlmostEqual(dps(replace(steady, burst=3, spread=1)), 75, msg="the last strike comes a second later")
        self.assertAlmostEqual(dps(replace(steady, burst=3, chance=0.5)), 50 * 0.875)
        self.assertAlmostEqual(dps(replace(steady, burst=3, duration=8)), 100)


class MinionDamage(unittest.TestCase):
    """What Path of Building says about minions, before the rules see it."""

    def source(self, kind=None, **more):
        minions = {"name": "Imp", "skill": "Bite", "id": "Bite", "count": 4, "need": "", "speed": 1.0, "cooldown": 0,
                   "range": 9, "melee": True, "onlyAverage": False, "commanded": False, "later": False, "noAttackTime": False}
        part = {"name": "hit", "dps": 1000, "count": more.get("count", 4)} if kind is None else kind
        return minion_source(part, {**minions, **more})

    def test_ordinary_minions_count_fully(self):
        for goal in (BOSS, MAPS):
            self.assertEqual(dps(self.source(), goal), 1000)
        self.assertEqual(self.source().kind, "minion")

    def test_crowd_only_of_those_that_fight_nearby(self):
        self.assertAlmostEqual(dps(self.source(count=24)), 500)
        self.assertEqual(dps(self.source(count=24, range=80)), 1000)
        self.assertEqual(dps(self.source(count=24, melee=False)), 1000)

    def test_nobody_knows_how_many(self):
        for goal in (BOSS, MAPS):
            self.assertEqual(dps(self.source(need="uncounted", count=0), goal), 0)
        self.assertEqual(dps(self.source(need="corpse", count=2), MAPS), 1000)
        self.assertEqual(dps(self.source(need="corpse", count=2)), 0)

    def test_one_order_per_second_for_all_together(self):
        self.assertAlmostEqual(dps(self.source(commanded=True, speed=0.5, cooldown=2, count=8)), 250)
        self.assertEqual(dps(self.source(commanded=True, speed=0.25, cooldown=4, count=2)), 1000)

    def test_a_further_skill_is_used_now_and_then(self):
        self.assertAlmostEqual(dps(self.source(later=True)), 250)
        self.assertEqual(dps(self.source(later=True, cooldown=5, speed=0.2)), 1000)
        self.assertEqual(dps(self.source(later=True, skill="Basic Attack")), 1000)

    def test_thirty_bites_per_second(self):
        self.assertAlmostEqual(dps(self.source(speed=30, noAttackTime=True)), 1000 / 1.5 / 30)

    def test_fewer_uses_make_ailments_and_ground_less_sure(self):
        ignite = {"name": "ignite", "kind": "ailment", "dps": 100, "chance": 0.2, "hits": 4.0, "duration": 5}
        self.assertAlmostEqual(dps(self.source(ignite)), 100 * (1 - 0.8 ** 20))
        self.assertAlmostEqual(dps(self.source(ignite, later=True)), 100 * (1 - 0.8 ** 5))
        ground = {"name": "damage over time", "kind": "dot", "dps": 100, "duration": 3, "interval": 1.0, "lasting": True}
        self.assertEqual(dps(self.source(ground)), 100)
        self.assertAlmostEqual(dps(self.source(ground, later=True)), 75)

    def test_explosion_of_a_dying_minion(self):
        self.assertEqual(dps(self.source(id="GSCenobiteBloaterOnDeath")), 0)


class Costs(unittest.TestCase):
    def test_arc_that_pays_for_four_percent_of_its_mana(self):
        self.assertAlmostEqual(dps(Source("arc", 1000), mana_cost=100, mana_gain=4), 40)

    def test_blood_mage_that_pays_with_its_life(self):
        self.assertAlmostEqual(dps(Source("comet", 1000), life_cost=900, life_gain=600), 1000 * 2 / 3)

    def test_the_worse_of_both_costs_decides(self):
        self.assertAlmostEqual(dps(Source("x", 1000), mana_cost=10, mana_gain=5,
                                   life_cost=10, life_gain=9), 500)

    def test_runic_ward_has_to_come_back(self):
        """Scouring Flame took 100 a second from a Comet that got back 20."""
        self.assertAlmostEqual(dps(Source("comet", 1000), ward_cost=100, ward_gain=20, flask_mana=310 / 3), 200)
        self.assertEqual(dps(Source("comet", 1000), ward_cost=20, ward_gain=20), 1000)

    def test_covered_costs_are_free(self):
        self.assertEqual(dps(Source("x", 1000), mana_cost=10, mana_gain=10), 1000)

    def test_a_mana_flask_helps_everybody_the_same(self):
        """Real Lightning Arrow players pay for a fifth of their arrows without one."""
        without = dps(Source("x", 1000), mana_cost=392, mana_gain=65)
        with_one = dps(Source("x", 1000), mana_cost=392, mana_gain=65, flask_mana=310 / 3)
        self.assertAlmostEqual(without, 1000 * 65 / 392)
        self.assertAlmostEqual(with_one, 1000 * (65 + 310 / 3 * 1.2 * 1.4) / 392)
        self.assertEqual(dps(Source("x", 1000), mana_cost=170, flask_mana=310 / 3), 1000)
        life = dps(Source("x", 1000), life_cost=10, life_gain=5, flask_mana=310 / 3)
        self.assertAlmostEqual(life, 500, msg="a mana flask gives no life")

    def test_half_of_a_life_flask_pays_for_skills(self):
        """The other half has to heal."""
        paid = dps(Source("x", 1000), life_cost=300, life_gain=66, flask_life=100)
        self.assertAlmostEqual(paid, 1000 * (66 + 0.5 * 100 * 1.2 * 1.4) / 300)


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
