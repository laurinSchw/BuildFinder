"""Builds for maps: the pack model by itself, the rules in front of it, and a search in the invented game."""
import json
import math
import random
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
from unittest import mock

from buildfinder import guide, improving, jobs, packs
from buildfinder.check import check
from buildfinder.engine import _for, to_facts
from buildfinder.engine.reach import reach_of
from buildfinder.evaluator import Evaluator
from buildfinder.gamedata import Support
from buildfinder.model import Build, Goal, Group, Item
from buildfinder.packs import Blow, Reach, clear, reached
from buildfinder.realism import Facts, Source, judge, with_breaks
from buildfinder.search.finder import Effort, Finder
from buildfinder.search.improve import improve

from . import world

LIFE = 30_000
MAPS = Goal(enemy="None", purpose="maps")
ONE, WIDE = Reach(), Reach(3.0)
BARE = dict(radius=0, radius2=0, projectiles=0, pierce=0, chain=0, fork=0, swing=0, strikes=0, wider=1, afterChain=1, afterFork=1, afterPierce=1)


def useful(dps, reach=ONE, uses=2.0, after=0.0, **more):
    return clear([Blow(dps, uses, reach, after)], LIFE, **more).dps


class Model(unittest.TestCase):
    def test_a_wide_skill_beats_one_for_a_single_target(self):
        for dps in (1_000, 30_000, 300_000, 30_000_000):
            self.assertGreater(useful(dps, WIDE), 1.3 * useful(dps))
        self.assertGreater(useful(30_000, WIDE), 3 * useful(30_000), "while there is something left to kill")

    def test_neither_a_huge_area_nor_huge_damage_wins_alone(self):
        good = useful(150_000, WIDE)
        self.assertLess(useful(150, Reach(1000.0)), 0.01 * good)
        self.assertLess(useful(150_000_000), good, "a thousand times the life, one monster at a time")
        self.assertLess(useful(150_000_000, WIDE), 2 * good)
        self.assertEqual(reached(Reach(1000.0, places=1000, strikes=1000)), packs.MONSTERS)

    def test_more_of_anything_is_never_worse(self):
        dice = random.Random(1)
        for _ in range(3000):
            dps, uses = 10 ** dice.uniform(2, 8), dice.uniform(0.1, 20)
            reach = Reach(dice.uniform(0, 5), dice.uniform(1, 9), dice.choice(("round", "front", "line")))
            set_up = dict(pace=uses * dice.choice((1, 1, 3)), free=dice.uniform(0.3, 1), paid=dice.uniform(0.1, 1), speed=dice.uniform(0.7, 2),
                          walking=dice.uniform(0, 1), ready=dice.choice((0, 1.0)))
            now = useful(dps, reach, uses, **set_up)
            self.assertTrue(math.isfinite(now) and now > 0)
            self.assertLessEqual(now, 20 * LIFE / (packs.GAP / packs.SPEED / set_up["speed"]), "nobody is at the next pack before he walked there")
            better = [useful(1.3 * dps, reach, uses, **set_up), useful(dps, replace(reach, radius=reach.radius + 0.5), uses, **set_up),
                      useful(dps, replace(reach, places=reach.places + 1), uses, **set_up)]
            better += [useful(dps, reach, uses, **{**set_up, name: min(most, set_up[name] * 1.2)})
                       for name, most in (("free", 1), ("paid", 1), ("speed", 9), ("walking", 1))]
            for number, after in enumerate(better):
                self.assertGreaterEqual(after, now * (1 - 1e-9), (number, dps, uses, reach, set_up))

    def test_what_is_reached(self):
        self.assertEqual(reached(None), 1)
        self.assertAlmostEqual(reached(ONE), 1)
        self.assertEqual(reached(Reach(packs.PACK)), packs.MONSTERS)
        self.assertAlmostEqual(reached(Reach(packs.PACK / 2)), packs.MONSTERS / 4)
        self.assertAlmostEqual(reached(Reach(packs.PACK, shape="front")), packs.MONSTERS / 2)
        self.assertAlmostEqual(reached(Reach(places=2)), 2 - 1 / packs.MONSTERS, msg="the second one may find the same monster")
        self.assertEqual(reached(Reach(places=10 ** 6, others=True)), packs.MONSTERS - 1, "all but the one it came from")

    def test_damage_beyond_the_life_of_a_monster_is_lost_but_speed_is_not(self):
        enough = 4 * LIFE * 2                           # two uses a second, each four times the life
        self.assertLess(useful(2 * enough, WIDE) / useful(enough, WIDE), 1.05)
        self.assertGreater(useful(enough, WIDE, uses=4.0) / useful(enough, WIDE), 1.08, "the same damage in twice as many uses")

    def test_a_rare_monster_asks_for_damage_to_one(self):
        """Beams that only reach the others clear the pack, but the rare one in the middle stays."""
        arrow, beams = Blow(5_000, 2, ONE), Blow(200_000, 2, Reach(places=12, others=True))
        weak, strong = clear([arrow, beams], LIFE), clear([replace(arrow, dps=50_000), beams], LIFE)
        self.assertEqual((weak.single, strong.single), (5_000, 50_000), "the beams do not hit what the arrow hit")
        self.assertGreater(strong.dps, 2 * weak.dps)
        self.assertEqual(clear([beams], LIFE).dps, 0, "nobody would ever kill the rare one")

    def test_parts_with_another_reach(self):
        """A strong core and a weak wave: as good as the wave everywhere, and a bit better."""
        core, wave = Blow(200_000, 2, Reach(1.0)), Blow(20_000, 2, WIDE)
        both = clear([core, wave], LIFE)
        self.assertGreater(both.dps, max(clear([b], LIFE).dps for b in (core, wave)))
        self.assertLess(both.dps, useful(220_000, WIDE))
        self.assertAlmostEqual(both.reached, reached(WIDE))

    def test_cooldowns_and_mana_come_back_on_the_way(self):
        ready = clear([Blow(100_000, 2, WIDE)], LIFE, pace=2)
        short = clear([Blow(50_000, 1, WIDE)], LIFE, pace=2)            # the same skill with a cooldown of a second
        long = clear([Blow(5_000, 0.1, WIDE)], LIFE, pace=2)            # and with one of ten
        self.assertAlmostEqual(short.dps, ready.dps, delta=0.15 * ready.dps)
        self.assertLess(long.dps, 0.35 * ready.dps)
        self.assertGreater(long.wait, 5)
        self.assertAlmostEqual(clear([Blow(100_000, 2, WIDE)], LIFE, paid=0.5).dps, ready.dps, msg="the walk is longer than the fight")
        self.assertLess(clear([Blow(100_000, 2, WIDE)], LIFE, paid=0.05).dps, 0.5 * ready.dps)

    def test_speed_and_using_a_skill_on_the_run_are_worth_something(self):
        now = useful(300_000, WIDE)
        self.assertTrue(1.02 < useful(300_000, WIDE, speed=1.1) / now < 1.1)
        self.assertTrue(1.02 < useful(300_000, WIDE, walking=0.3) / now < 1.3)
        self.assertLess(useful(1_000, speed=2.0) / useful(1_000), 1.02, "who needs minutes for a pack should not buy boots")

    def test_every_minion_hits_a_monster_of_its_own(self):
        one = Blow(20_000, 1, ONE, by="Imp")
        self.assertGreater(clear([Blow(200_000, 10, ONE, by="Imp")], LIFE).dps, 5 * clear([one], LIFE).dps)
        self.assertGreater(clear([one, Blow(20_000, 1, ONE, by="Wolf")], LIFE).dps, 1.8 * clear([one], LIFE).dps)


class Rules(unittest.TestCase):
    """What realism.py does before the model sees it."""

    def maps(self, *sources, **facts):
        return judge(Facts(sources, **{"ehp": 10_000, "monster": LIFE, **facts}), MAPS)

    def test_the_score_is_the_useful_damage(self):
        verdict = self.maps(Source("hit", 100_000, reach=WIDE, uses=2))
        self.assertAlmostEqual(verdict.dps, useful(100_000, WIDE))
        self.assertAlmostEqual(verdict.score, verdict.dps * 100)
        self.assertEqual(verdict.clear.reached, reached(WIDE))
        self.assertIsNone(judge(verdict.facts, Goal()).clear)
        self.assertEqual(judge(verdict.facts, Goal()).dps, 100_000, "for a boss nothing of this counts")
        self.assertEqual(judge(verdict.facts, Goal(enemy="None")).dps, 100_000, "normal monsters alone do not make it a build for maps")

    def test_bolts_are_spread_over_the_pack(self):
        """A monster is smaller than a boss, so fewer bolts hit it. But they come down on all of them."""
        rain = Source("rain", 400_000, area_radius=3.0, bolt_radius=0.5, reach=WIDE, uses=2)
        self.assertAlmostEqual(self.maps(rain).clear.single, 400_000 * (1 / 3) ** 2)
        self.assertGreater(self.maps(rain).dps, self.maps(Source("hit", 400_000 / 9, uses=2)).dps)
        each = replace(rain, reach=replace(WIDE, shape="each"))
        self.assertAlmostEqual(self.maps(each).clear.single, 400_000)

    def test_an_ignite_goes_on_while_the_player_walks_on(self):
        ignite = Source("ignite", 20_000, kind="ailment", chance=1, hits_per_second=1, duration=6, roll=(1, 0.9), uses=1, reach=WIDE)
        self.assertGreater(self.maps(ignite).dps, useful(20_000, WIDE, 1.0) * 1.15)
        self.assertLess(self.maps(ignite).dps, useful(40_001, WIDE, 1.0), "not longer than two seconds")

    def test_poison_has_no_time_to_pile_up(self):
        poison = Source("poison", 90_000, kind="ailment", chance=1, hits_per_second=3, duration=6, uses=3)
        verdict = self.maps(poison)
        self.assertAlmostEqual(verdict.clear.single, 30_000)
        self.assertEqual([(c.rule, round(c.factor, 2)) for c in verdict.corrections], [("wait", 0.33)])
        self.assertEqual(judge(verdict.facts, Goal()).dps, 90_000)

    def test_dodging_and_curses_take_time_but_not_from_minions(self):
        hit = Source("hit", 60_000, reach=WIDE, uses=2)
        calm = self.maps(hit)
        self.assertAlmostEqual(self.maps(hit, busy=0.5).clear.fight, 2 * calm.clear.fight)
        self.assertLess(with_breaks(calm.facts, MAPS).dps, calm.dps)
        imps = self.maps(replace(hit, by="Imp", by_minion=True), minions=5)
        self.assertEqual(with_breaks(imps.facts, MAPS).dps, imps.dps)

    def test_kills_work_in_maps_but_not_by_themselves(self):
        burst = Source("burst", 60_000, needs=("kill",), reach=WIDE, uses=2)
        self.assertGreater(self.maps(burst).dps, 0)
        self.assertEqual(self.maps(replace(burst, needs=("detonator",))).dps, 0)

    def test_broken_numbers_count_nothing(self):
        for bad in (math.inf, math.nan, -5.0):
            self.assertEqual(self.maps(Source("bug", bad, uses=1)).dps, 0)
        self.assertEqual(self.maps().dps, 0)


class Shapes(unittest.TestCase):
    """What the numbers of Path of Building mean for each skill."""

    def test_a_radius_is_not_always_an_explosion(self):
        self.assertEqual(reach_of({**BARE, "radius": 3.2}, "Ice Nova").radius, 3.2)
        arrow = reach_of({**BARE, "radius": 3.2, "projectiles": 1}, "Lightning Arrow", "Projectile")
        beams = reach_of({**BARE, "radius": 3.2, "projectiles": 1, "chain": 2}, "Lightning Arrow", "Beam")
        self.assertEqual((arrow.radius, arrow.places, arrow.others), (0, 1, False))
        self.assertEqual((beams.radius, beams.places, beams.others), (0, 12, True))
        self.assertEqual(reach_of({**BARE, "radius": 8, "radius2": 2}, "Storm Wave"), Reach(2, shape="line"))
        self.assertEqual(reach_of({**BARE, "radius": 12, "radius2": 1.4, "projectiles": 1}, "Dark Effigy").radius, 1.4)
        self.assertEqual(reach_of({**BARE, "wider": 1.5}, "Flameblast").radius, 9, "a larger area counts although nobody shows it")
        self.assertIsNone(reach_of(None, "Ice Nova"), "the enemy is a boss")

    def test_projectiles_and_strikes(self):
        spark = reach_of({**BARE, "projectiles": 9}, "Spark", "Base")
        self.assertEqual(spark.places, 1 + packs.STRAY * 8)
        self.assertEqual(reach_of({**BARE, "projectiles": 1, "chain": 3, "fork": 1}, "Firebolt").places, 5)
        once, often = (reach_of({**BARE, "projectiles": 1, "pierce": p}, "Firebolt").places for p in (1, 100))
        self.assertEqual((once, often), (2, 1 + packs.DEPTH), "the pack is not deeper than that")
        weaker = reach_of({**BARE, "projectiles": 1, "chain": 2, "afterChain": 0.6}, "Firebolt")
        self.assertAlmostEqual(weaker.places, 2.2, msg="what comes after the first target is weaker with Chain III")
        strike = reach_of({**BARE, "swing": 1.9, "strikes": 2}, "Viper Strike")
        self.assertEqual((strike.radius, strike.shape, strike.strikes), (1.9, "front", 1))
        self.assertEqual(reach_of({**BARE, "swing": 1.9, "strikes": 1}, "Cyclone").shape, "round")
        self.assertEqual(reach_of({**BARE, "swing": 1.7, "strikes": 1, "radius": 2}, "Boneshatter", "Shockwave").shape, "round")
        self.assertEqual(reach_of({**BARE, "radius": 4, "radius2": 0.4}, "Siege Cascade", rain=True), Reach(4, shape="each"))


def raw(**more):
    """An answer of bridge.lua, as far as to_facts looks at it."""
    hit = {"name": "hit", "dps": 50_000, "uses": 2.0, "average": False, "duration": None, "lasting": False, "reach": {**BARE, "radius": 3}}
    return {"area": 3, "area2": 0, "speed": 2.0, "hitSpeed": 0, "cooldown": 0, "busy": 0, "sources": [hit], "minions": None, "allies": [], "problems": [],
            "helpers": [], "ehp": 9_000, "maxHits": [], "life": 1, "mana": 1, "energyShield": 0, "manaCost": 0, "lifeCost": 0, "wardCost": 0, "manaGain": 0,
            "flaskMana": 0, "flaskLife": 0, "lifeGain": 0, "wardGain": 0, "spirit": 0, "spiritUsed": 0, "curses": 0, "marks": 0, "markLimit": 1, "curseLimit": 1,
            "resists": [75, 75, 75], "chaosResist": 0, "chaosImmune": False, "missingAttributes": 0, "charges": {}, "hitChance": 100, "movement": 1.3, "earned": 0,
            "chargeRates": {}, "flaskCharges": 1, "pack": {"life": LIFE, "rate": 2.0, "walking": 0.3}, **more}


class FromTheCalculator(unittest.TestCase):
    def facts(self, **more):
        return to_facts(raw(**more), Build("", "", 90, (Group("Nova"),)), world.make_data())

    def test_everything_arrives(self):
        facts = self.facts()
        self.assertEqual((facts.monster, facts.pace, facts.movement, facts.walking), (LIFE, 2.0, 1.3, 0.3))
        self.assertEqual((facts.sources[0].reach, facts.sources[0].uses), (Reach(3), 2.0))
        self.assertAlmostEqual(judge(facts, MAPS).dps, useful(50_000, WIDE, speed=1.3, walking=0.3))

    def test_a_boss_sees_nothing_of_it(self):
        """Two builds that differ in nothing that counts have to be equal, or improving a build takes back what the player chose."""
        slow, fast = (to_facts(_for(Goal(enemy=enemy), raw(movement=speed, pack=pack)), Build("", "", 90, (Group("Nova"),)), world.make_data())
                      for enemy, speed, pack in (("None", 1.0, {"life": LIFE, "rate": 2.0, "walking": 0.3}), ("Pinnacle", 1.3, None)))
        self.assertEqual(replace(slow, extra={}), replace(fast, extra={}))
        self.assertEqual((slow.movement, slow.monster, slow.pace, slow.sources[0].reach, slow.sources[0].uses), (1.0, 0.0, 0.0, None, 0.0))

    def test_a_cooldown_is_a_wait_and_not_a_slow_hand(self):
        slow = self.facts(speed=0.25, cooldown=4)
        self.assertEqual((slow.pace, slow.sources[0].uses), (2.0, 0.25))
        self.assertGreater(judge(slow, MAPS).clear.wait, 0)

    def test_totems_have_to_be_placed_at_every_pack(self):
        totems = self.facts(totems={"count": 3, "limit": 3, "lasts": 8, "place": 0.5, "name": "Spell Totem"})
        self.assertEqual((totems.sources[0].uses, totems.ready), (6.0, 1.0))

    def test_a_gem_that_needs_energy_gets_it_from_many_weak_monsters(self):
        trigger = {"used": "Nova", "works": True, "source": "Ice Nova", "mana": 0, "life": 0, "reach": {**BARE, "radius": 3.5}}
        facts = self.facts(trigger=trigger)
        self.assertAlmostEqual(facts.sources[0].dps, 50_000 * packs.MONSTERS / 20)
        self.assertAlmostEqual(facts.sources[0].uses, 2 * packs.MONSTERS / 20)
        facts = self.facts(trigger={**trigger, "reach": None}, pack=None)
        self.assertEqual(facts.sources[0].dps, 50_000, "a boss has a Power of 20")


class WideGame(world.ToyEngine):
    """The invented game with one more skill. Nova is Bolt in every number, but it hits everybody around."""

    def __init__(self, data):
        super().__init__(data)
        self.data = data

    def measure(self, build, goal):
        facts = super().measure(build.with_main(replace(build.main, supports=tuple(s for s in build.main.supports if s != "Spread"))), goal)
        reach = Reach(2.0) if build.main.skill == "Nova" else ONE
        if "Spread" in build.main.supports:
            reach = replace(reach, places=4)
        return replace(facts, monster=800.0, sources=tuple(replace(s, reach=reach, uses=2.0) for s in facts.sources))


def wide_data():
    data = world.make_data()
    data.skills["Nova"] = replace(data.skills["Bolt"], name="Nova")
    data.supports["Spread"] = Support("Spread")             # more targets and no damage
    data.fits["Nova"] = data.fits["Bolt"] = (*data.fits["Bolt"], "Spread")
    return data


class Search(unittest.TestCase):
    def find(self, skill, goal, seed=1):
        data = wide_data()
        evaluate = Evaluator([WideGame(data)], goal)
        result = Finder(data, evaluate, skill, 60, ascendancies=["Seer"], effort=Effort(200, 200, 1200, 1), seed=seed).run()
        return data, evaluate, result

    def test_the_wide_skill_wins_in_maps_and_nowhere_else(self):
        same = world.fit_by_hand()
        for goal, more in ((Goal(), 1.0), (MAPS, 1.5)):
            data = wide_data()
            bolt, nova = (judge(WideGame(data).measure(same.with_main(replace(same.main, skill=skill)), goal), goal) for skill in ("Bolt", "Nova"))
            self.assertEqual(bolt.raw_dps, nova.raw_dps)
            self.assertGreaterEqual(nova.score, more * bolt.score)
            self.assertEqual(nova.score == bolt.score, goal.purpose == "boss")

    def test_a_search_for_maps_finds_other_things(self):
        found = {}
        for goal in (Goal(), MAPS):
            data, evaluate, result = self.find("Bolt", goal)
            self.assertEqual(check(data, result.best.build, goal), [])
            found[goal.purpose] = result.best
        self.assertNotIn("Spread", found["boss"].build.main.supports)
        self.assertIn("Spread", found["maps"].build.main.supports)
        on_maps = Evaluator([WideGame(wide_data())], MAPS)
        self.assertGreater(found["maps"].score, on_maps(found["boss"].build).score)

    def test_the_guide_says_what_the_number_means(self):
        data, evaluate, result = self.find("Nova", MAPS)
        text = guide.write(data, evaluate, result)
        clearing = result.best.verdict.clear
        for line in ("against packs of normal monsters, for maps", "**Useful DPS in maps** is the life that monsters in packs really lose",
                     f"| Useful DPS in maps | {guide.short(result.best.verdict.dps)} |", f"| Time for a pack | {clearing.seconds:.1f} seconds",
                     f"| Monsters that one use hits | {clearing.reached:.1f} of 12 |", f"| DPS to one monster | {guide.short(clearing.single)} |"):
            self.assertIn(line, text)
        self.assertNotIn("DPS before our corrections", text)
        data, evaluate, result = self.find("Nova", Goal())
        self.assertNotIn("maps", guide.write(data, evaluate, result))


    def test_an_improved_build_is_told_in_the_same_words(self):
        data = wide_data()
        evaluate = Evaluator([WideGame(data)], MAPS)
        start = replace(world.fit_by_hand(), groups=(Group("Nova", ("Plain A",)),))
        result = improve(data, evaluate, start, effort=400)
        self.assertTrue(result.steps)
        text = guide.write_improvement(data, MAPS, result)
        old, new = result.start.verdict, result.best.verdict
        self.assertIn(f"| Useful DPS in maps | {guide.short(old.dps)} | {guide.short(new.dps)} |", text)
        self.assertIn(f"| Monsters that one use hits | {old.clear.reached:.1f} of 12 | {new.clear.reached:.1f} of 12 | |", text)
        self.assertIn("against packs of normal monsters, for maps", text)


class Options(unittest.TestCase):
    def test_the_request(self):
        usual = jobs.Request.parse({"skill": "Bolt"})
        self.assertEqual((usual.purpose, usual.goal().purpose, usual.goal().enemy), ("boss", "boss", "Pinnacle"))
        maps = jobs.Request.parse({"skill": "Bolt", "purpose": "maps", "enemy": "Uber"}).goal()
        self.assertEqual((maps.purpose, maps.enemy), ("maps", "None"), "an uber boss does not come in packs")
        self.assertEqual(improving.options({"purpose": "maps"}).purpose, "maps")
        for bad in ("both", None, 1, ["maps"]):
            with self.assertRaises(ValueError):
                jobs.Request.parse({"skill": "Bolt", "purpose": bad})

    def test_from_the_request_to_the_guide(self):
        """The whole program on the invented game, which says nothing about reach: one monster at a time."""
        with tempfile.TemporaryDirectory() as folder:
            job = jobs.create(Path(folder), jobs.Request("Bolt", 60, ("Seer",), "quick", purpose="maps"))
            with mock.patch.object(jobs, "load", lambda: world.backend(1)), redirect_stdout(StringIO()), \
                    mock.patch.object(Effort, "named", lambda name: Effort(60, 60, 150, 1)):
                self.assertEqual(jobs.run(Path(folder) / job), "done")
            info = jobs.read(Path(folder), job)
            self.assertEqual((info["request"]["purpose"], info["problems"]), ("maps", []))
            text = (Path(folder) / job / "guide.md").read_text(encoding="utf-8")
            self.assertIn(f"| Useful DPS in maps | {guide.short(info['dps'])} |", text)
            self.assertIn("| Monsters that one use hits | 1.0 of 12 |", text)
            json.dumps(info)


if __name__ == "__main__":
    unittest.main()
