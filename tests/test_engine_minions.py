"""Minions in the real Path of Building: how many are out, what they do and what they cannot do.

Skipped when Path of Building is not there.
"""
import json
import random
import subprocess
import sys
import unittest
from dataclasses import replace
from pathlib import Path

from buildfinder import pobcode
from buildfinder.backend import BackendMissing
from buildfinder.engine import CAMPAIGN, EngineError, backend
from buildfinder.engine.text import build_table
from buildfinder.evaluator import Evaluator
from buildfinder.model import Build, Goal, Group, Item

ROOT = Path(__file__).resolve().parent.parent
BACKEND = None
MONSTERS = "Metadata/Monsters/"
WOLF = MONSTERS + "Wolves/Wolf1"          # bites, 50 Spirit
NECROMANCER = MONSTERS + "BoneCultists/BoneCultist_Necromancer/BoneCultistNecromancer"     # throws lightning, 57 Spirit
FIREBREATHER = MONSTERS + "LeagueAncestral/StandaloneNgamahu/FirebreatherStandalone"        # has no attack time in PoB
EXCAVATOR = MONSTERS + "TwilightOrder/TwilightOrderExcavators/Orb/ExcavatorOrb"
BLOATER = MONSTERS + "Cenobite/CenobiteBloater/CenobiteBloater"

# Adds a build to Path of Building and asks for its own "Full DPS".
FULL_DPS = '''
import json, os, sys
from pathlib import Path
from buildfinder.engine import pob_folder
from buildfinder.engine.host import boot
out = os.fdopen(os.dup(1), "w")
lua = boot(pob_folder())
for table in json.load(sys.stdin):
    lua.call("bf_measure", table)
    out.write(lua.run("""
        build.skillsTab.socketGroupList[1].includeInFullDPS = true
        wipeGlobalCache()
        return tostring(build.calcsTab.calcs.calcFullDPS(build, "CALCULATOR", {}, nil).combinedDPS)""", "full") + "\\n")
'''


def setUpModule():
    global BACKEND
    try:
        BACKEND = backend(1)
    except BackendMissing as error:
        raise unittest.SkipTest(str(error))


def tearDownModule():
    if BACKEND:
        BACKEND.engines[0].close()


def summoner(*groups, ascendancy="Infernalist", **more) -> Build:
    """200 Spirit: 100 from the campaign, 100 from the sceptre."""
    return Build("Witch", ascendancy, 90, groups, items=(("Weapon 1", Item("Rattling Sceptre")),), **more)


def spectre(monster, *supports, role="main", **more) -> Group:
    return Group("Summon Spectre", supports, role, monster=monster, **more)


class Minions(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.data, self.engine = BACKEND.data, BACKEND.engines[0]
        self.goal = Goal()
        self.evaluate = Evaluator([self.engine], self.goal)

    def raw(self, build):
        return self.engine.measure(build, self.goal).extra

    def dps(self, *groups, **more) -> float:
        return self.evaluate(summoner(*groups, **more)).dps

    def rules(self, *groups, **more) -> dict[str, float]:
        return {c.rule: c.factor for c in self.evaluate(summoner(*groups, **more)).corrections}


class Numbers(Minions):
    def test_same_as_full_dps_where_the_number_of_minions_is_known(self):
        builds = [summoner(Group("Skeletal Arsonist", ("Fire Attunement",), count=2)),
                  summoner(Group("Skeletal Warrior", count=4)),
                  summoner(Group("Skeletal Sniper", ("Rapid Attacks I", "Bleed I"), count=4), ascendancy="Lich"),
                  summoner(spectre(NECROMANCER, "Feeding Frenzy I", count=2), spectre(WOLF, role="kept")),
                  summoner(Group("Tamed Companion", monster=WOLF), spectre(NECROMANCER, role="kept"), ascendancy="Lich")]
        ours = [sum(s.dps for s in self.engine.measure(b, self.goal).sources) for b in builds]
        self.engine.close()                    # one Path of Building at a time
        done = subprocess.run([sys.executable, "-c", FULL_DPS], cwd=ROOT, capture_output=True, text=True, timeout=120,
                              input=json.dumps([build_table(self.data, b, self.goal, CAMPAIGN) for b in builds]))
        full = [float(line) for line in done.stdout.split()]
        self.assertEqual(len(full), len(builds), done.stderr)
        for build, a, b in zip(builds, ours, full):
            self.assertGreater(a, 50, build.main)
            self.assertAlmostEqual(a / b, 1, places=6, msg=build.main)

    def test_a_saved_build_loads_with_the_same_numbers_and_leaves_nothing_behind(self):
        builds = [summoner(Group("Skeletal Sniper", ("Rapid Attacks I",), count=4, part=2), ascendancy="Lich"),
                  summoner(spectre(NECROMANCER, "Feeding Frenzy I", count=2), spectre(WOLF, role="kept")),
                  summoner(spectre(WOLF, "Controlled Destruction"), spectre(NECROMANCER, role="kept")),
                  summoner(spectre(EXCAVATOR, part=3)),
                  summoner(Group("Tamed Companion", monster=WOLF), Group("Skeletal Arsonist", role="kept")),
                  summoner(Group("Raging Spirits"), Group("Fireball", role="kept")),
                  summoner(Group("Wolf Pack")), summoner(Group("Unearth")), summoner(Group("Raise Zombie")),
                  summoner(Group("Skeletal Sniper", count=2), Group("Pain Offering", role="kept")),
                  Build("Sorceress", "Stormweaver", 90, (Group("Comet"),), items=(("Weapon 1", Item("Chiming Staff")),))]
        first = [self.raw(b) for b in builds]
        order = list(range(len(builds)))
        random.Random(5).shuffle(order)
        for i in order:
            with self.subTest(builds[i].main):
                self.assertEqual(self.raw(builds[i]), first[i])
                code = pobcode.encode(self.engine.save(builds[i], self.goal))
                loaded = self.engine.measure_xml(pobcode.decode(code), self.goal, builds[i].main.skill)
                self.assertEqual(loaded.extra, first[i])
                self.assertEqual(loaded, self.engine.measure(builds[i], self.goal))

    def test_the_enemy_is_the_same_for_minions(self):
        for monster in (WOLF, NECROMANCER):
            build = summoner(spectre(monster))
            maps, boss, uber = (sum(s.dps for s in self.engine.measure(build, Goal(enemy=e)).sources)
                                for e in ("None", "Pinnacle", "Uber"))
            self.assertGreater(maps, 1.1 * boss)
            self.assertGreater(boss, 2 * uber)
        cursed = self.dps(spectre(NECROMANCER), Group("Elemental Weakness", role="buff"))
        self.assertGreater(cursed, 1.2 * self.dps(spectre(NECROMANCER)))

    def test_bonuses_for_a_quiet_life_do_not_disturb_minions(self):
        """Such builds are calculated twice, see cautiousFacts."""
        build = summoner(spectre(NECROMANCER))
        quiet, plain = (self.evaluate(build.with_item("Amulet", Item("Bloodstone Amulet", anoint=name)))
                        for name in ("Moment of Truth", ""))
        self.assertGreater(plain.dps, 100)
        self.assertAlmostEqual(quiet.dps, plain.dps)


class HowMany(Minions):
    def test_each_monster_costs_its_own_spirit(self):
        """Path of Building takes 50 for any spectre and nothing for a companion, unless its window was drawn."""
        for groups, spirit in (([spectre(WOLF)], 50), ([spectre(NECROMANCER)], 57), ([spectre(NECROMANCER, count=2)], 114),
                               ([spectre(NECROMANCER), spectre(WOLF, role="kept")], 107),
                               ([Group("Tamed Companion", monster=WOLF)], 55),
                               ([Group("Skeletal Sniper", count=2), spectre(NECROMANCER, role="kept")], 117)):
            self.assertEqual(self.raw(summoner(*groups))["spiritUsed"], spirit, groups)

    def test_no_more_than_spirit_can_pay(self):
        one = self.dps(Group("Skeletal Sniper"))
        self.assertAlmostEqual(self.dps(Group("Skeletal Sniper", count=6)), 6 * one)
        many = self.evaluate(summoner(Group("Skeletal Sniper", count=20)))
        self.assertAlmostEqual(many.dps, 6 * one)
        self.assertTrue(any("Spirit" in p for p in many.problems))
        beside = self.evaluate(summoner(Group("Skeletal Sniper", count=6), spectre(WOLF, role="kept")))
        self.assertAlmostEqual(beside.dps, 5 * one)

    def test_packs_are_as_large_as_the_gem_says(self):
        self.assertEqual(self.raw(summoner(Group("Wolf Pack")))["minions"]["count"], 7)
        self.assertEqual(self.raw(summoner(Group("Wolf Pack", level=1, quality=0)))["minions"]["count"], 3)
        self.assertEqual(self.raw(summoner(Group("Ravenous Swarm", quality=0)))["minions"]["count"], 5)

    def test_only_twelve_fit_around_a_boss(self):
        crowd = summoner(Group("Skeletal Warrior", count=17)).with_item(
            "Body Armour", Item("Pilgrim Vestments", "UNIQUE", "Enfolding Dawn"))
        verdict = self.evaluate(crowd)
        self.assertEqual(verdict.problems, ())
        self.assertAlmostEqual(verdict.dps, verdict.raw_dps * 12 / 17)
        archers = crowd.with_main(Group("Skeletal Sniper", count=10))      # a bow is a "melee" skill in the data
        self.assertFalse(self.engine.measure(archers, self.goal).sources[0].melee_minion)

    def test_raging_spirits_need_fire_spells(self):
        self.assertEqual(self.dps(Group("Raging Spirits")), 0)
        self.assertEqual(self.dps(Group("Raging Spirits"), Group("Spark", role="kept")), 0)
        found = self.raw(summoner(Group("Raging Spirits"), Group("Fireball", role="kept")))["minions"]
        self.assertAlmostEqual(found["count"], 10, delta=0.1)

    def test_minions_from_corpses_only_in_maps(self):
        for skill in ("Raise Zombie", "Unearth"):
            build = summoner(Group(skill))
            boss, maps = self.engine.measure(build, self.goal), self.engine.measure(build, Goal(enemy="None"))
            self.assertIn("corpse", boss.sources[-1].needs)
            self.assertEqual(boss.sources[-1].kind, "minion")
            self.assertGreater(maps.sources[-1].count, 5)
        self.assertEqual(self.dps(Group("Raise Zombie")), 0)
        self.assertGreater(self.dps(Group("Unearth")), 0)                    # its own spikes still hit

    def test_an_unknown_number_counts_nothing(self):
        for goal in (self.goal, Goal(enemy="None")):
            verdict = Evaluator([self.engine], goal)(summoner(Group("Wardbound Minions")))
            self.assertGreater(verdict.raw_dps, 0)
            self.assertEqual(verdict.dps, 0)

    def test_unknown_or_missing_monster(self):
        with self.assertRaises(EngineError):
            self.raw(summoner(spectre("No Such Monster")))
        self.assertEqual(self.dps(Group("Summon Spectre")), 0)
        self.assertGreater(self.dps(spectre(WOLF)), 0)


class WhatTheyDo(Minions):
    def test_part_picks_the_skill_of_the_minion(self):
        parts = self.data.skills["Skeletal Sniper"].parts
        self.assertEqual(parts, ("Basic Attack", "Gas Arrow"))
        for i, name in enumerate(parts, 1):
            self.assertEqual(self.raw(summoner(Group("Skeletal Sniper", part=i)))["minions"]["skill"], name)

    def test_cooldowns_and_orders_limit_a_command(self):
        arrow = self.raw(summoner(Group("Skeletal Sniper", part=2)))["minions"]
        self.assertGreater(arrow["cooldown"], 3.9)
        self.assertLessEqual(arrow["speed"], 1 / arrow["cooldown"] + 1e-6)
        self.assertNotIn("uses", self.rules(Group("Skeletal Sniper", count=2, part=2)))
        self.assertLess(self.rules(Group("Skeletal Sniper", ("Bidding II", "Master's Will"), count=6, part=2))["uses"], 0.5)

    def test_explosions_of_dying_minions(self):
        for groups in ([Group("Skeletal Arsonist", count=2, part=2)],
                       [Group("Skeletal Arsonist", ("Minion Instability",), count=2, part=3)], [spectre(BLOATER, part=2)]):
            verdict = self.evaluate(summoner(*groups))
            self.assertGreater(verdict.raw_dps, 0, groups)
            self.assertEqual(verdict.dps, 0, groups)

    def test_monster_without_an_attack_time(self):
        """Path of Building lets it attack 30 times a second."""
        self.assertGreater(self.raw(summoner(spectre(FIREBREATHER)))["minions"]["speed"], 30)
        self.assertLess(self.dps(spectre(FIREBREATHER)), 3 * self.dps(spectre(WOLF)))

    def test_further_skill_without_a_known_cooldown(self):
        self.assertAlmostEqual(self.rules(spectre(EXCAVATOR, part=3))["uses"], 0.25)
        self.assertNotIn("uses", self.rules(spectre(NECROMANCER)))

    def test_support_has_to_fit_what_this_monster_does(self):
        """The gem of a spectre takes every support, and Path of Building counted this one for a bite."""
        self.assertIn("Controlled Destruction", self.data.fits["Summon Spectre"])
        self.assertAlmostEqual(self.dps(spectre(WOLF, "Controlled Destruction")), self.dps(spectre(WOLF)))
        self.assertGreater(self.dps(spectre(NECROMANCER, "Controlled Destruction")), 1.1 * self.dps(spectre(NECROMANCER)))
        self.assertGreater(self.dps(spectre(WOLF, "Heavy Swing")), 1.1 * self.dps(spectre(WOLF)))

    def test_hits_of_the_minion_are_not_hits_of_the_character(self):
        """Emboldening Lead: "Minions deal 30% increased Damage if you've Hit Recently"."""
        def with_lead(*beside):
            return self.evaluate(summoner(spectre(NECROMANCER), *beside).with_item(
                "Amulet", Item("Bloodstone Amulet", anoint="Emboldening Lead"))).dps
        plain = self.dps(spectre(NECROMANCER))
        self.assertAlmostEqual(with_lead(), plain)
        self.assertGreater(with_lead(Group("Fireball", role="kept")), 1.2 * plain)
        self.assertAlmostEqual(with_lead(), plain)


class Data(Minions):
    def test_only_minions_that_can_be_counted_are_offered(self):
        skills = self.data.skills
        minions = {n for n, s in skills.items() if s.minion}
        self.assertLessEqual({"Summon Spectre", "Tamed Companion", "Skeletal Sniper", "Raging Spirits", "Wolf Pack"}, minions)
        self.assertFalse(minions & {"Comet", "Pain Offering", "Archmage"})
        shown = {n for n in minions if skills[n].shown}
        self.assertLessEqual({"Summon Spectre", "Tamed Companion", "Skeletal Sniper", "Wolf Pack"}, shown)
        self.assertFalse({"Raise Zombie", "Raging Spirits", "Wardbound Minions", "Skeletal Cleric"} & shown)
        self.assertFalse(minions & set(self.data.buffs(90)), "a minion is no aura")
        self.assertEqual({skills[n].usable for n in minions - shown}, {(1,)})

    def test_supports_for_minions(self):
        fits = self.data.fits
        for skill in ("Skeletal Sniper", "Summon Spectre", "Tamed Companion"):
            self.assertLessEqual({"Feeding Frenzy II", "Hulking Minions", "Minion Mastery", "Rapid Attacks II"}, set(fits[skill]))
            self.assertFalse({"Minion Pact I", "Zenith I", "Cooldown Recovery I", "Ancestral Call I"} & set(fits[skill]))
        self.assertIn("Rapid Casting I", fits["Skeletal Storm Mage"])
        self.assertNotIn("Rapid Casting I", fits["Skeletal Sniper"])
        self.assertNotIn("Muster", fits["Tamed Companion"])                 # a beast is not undead
        self.assertNotIn("Kurgal's Leash", self.data.supports)              # works only while orders are given


class Army(Minions):
    """All kinds of minions together, see allyFacts in bridge.lua."""

    def army(self, *more) -> Build:
        return summoner(Group("Skeletal Sniper", ("Rapid Attacks I",), count=2), Group("Skeletal Storm Mage", role="minion", count=2),
                        spectre(NECROMANCER, "Feeding Frenzy I", role="minion"), *more)

    def test_each_kind_deals_as_much_as_alone(self):
        for more in ((), (Group("Pain Offering", role="kept"),)):
            build = self.army(*more)
            together = {s.name: s.dps for s in self.engine.measure(build, self.goal).sources}
            self.assertEqual(len([n for n in together if n.endswith(": hit")]), 3, together)
            for i, group in enumerate(build.groups[:3]):
                rest = [replace(g, role="kept") for j, g in enumerate(build.groups) if j != i]
                alone = self.engine.measure(replace(build, groups=(replace(group, role="main"), *rest)), self.goal)
                for source in alone.sources:
                    if source.by_minion and source.kind == "minion":
                        self.assertAlmostEqual(together[source.name] / source.dps, 1, delta=0.05 if more else 1e-6, msg=source.name)

    def test_more_minions_need_more_spirit(self):
        few, many = (self.evaluate(self.army(*more)) for more in ((), (Group("Skeletal Arsonist", role="minion"),)))
        self.assertEqual((few.problems, bool(few.score)), ((), True))
        self.assertTrue(any("Spirit" in p for p in many.problems), many.problems)

    def test_the_code_gives_the_same_and_the_next_build_is_clean(self):
        plain = summoner(Group("Skeletal Sniper", count=2))
        before, build = self.raw(plain), self.army(Group("Pain Offering", role="kept"))
        direct = self.engine.measure(build, self.goal)
        code = pobcode.encode(self.engine.save(build, self.goal))
        again = BACKEND.reimport(code, self.goal, "Skeletal Sniper", build.army)
        self.assertEqual({s.name: round(s.dps, 4) for s in again.sources}, {s.name: round(s.dps, 4) for s in direct.sources})
        self.assertEqual(direct.allies, (("Skeletal Storm Mage", 2), ("Summon Spectre", 1)))
        self.assertEqual(self.raw(plain), before)
        self.assertEqual(len(BACKEND.reimport(code, self.goal, "Skeletal Sniper").allies), 0)


if __name__ == "__main__":
    unittest.main()
