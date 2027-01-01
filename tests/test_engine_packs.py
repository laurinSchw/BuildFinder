"""Builds for maps with the real Path of Building: what each skill reaches, and who clears faster.

Skipped when Path of Building is not there.
"""
import unittest
from dataclasses import replace

from buildfinder import packs
from buildfinder.backend import BackendMissing
from buildfinder.engine import backend, reach
from buildfinder.model import Build, Goal, Group, Item
from buildfinder.packs import reached
from buildfinder.realism import judge

BACKEND = None
BOSS, MAPS = Goal(), Goal(enemy="None", purpose="maps")


def setUpModule():
    global BACKEND
    try:
        BACKEND = backend(1)
    except BackendMissing as error:
        raise unittest.SkipTest(str(error))


def tearDownModule():
    if BACKEND:
        BACKEND.engines[0].close()


class Packs(unittest.TestCase):
    def setUp(self):
        self.data, self.engine = BACKEND.data, BACKEND.engines[0]

    def user(self, skill, *supports, ascendancy="Titan", **more) -> Build:
        """A bare character with a weapon for the skill."""
        info = self.data.skills[skill]
        build = Build(self.data.classes[ascendancy], ascendancy, 90, (Group(skill, supports, part=info.usable[0], **more),))
        for kind in sorted(info.weapons - {"None"})[-1:]:
            base = max((b for b in self.data.bases.values() if b.weapon == kind and b.craftable and b.level_req <= 90),
                       key=lambda b: (b.level_req, b.name))
            build = build.with_item("Weapon 1", Item(base.name))
        return build

    def judge(self, build, goal=MAPS):
        return judge(self.engine.measure(build, goal), goal)

    def test_every_named_skill_and_part_exists(self):
        """A skill that is called another name after a patch would silently count as an ordinary one."""
        skills = self.data.skills
        for name in {*reach.POINT, *reach.SECOND, *reach.LINE, *reach.UNSEEN, *reach.FRONT, *reach.AROUND, *reach.FOR_EACH}:
            self.assertIn(name, skills)
            self.assertTrue(skills[name].shown, name)
        for name, part in {*reach.OTHERS.items(), *reach.LINE_PARTS}:
            self.assertIn(part, skills[name].parts, name)
            self.assertEqual(part in (skills[name].parts[i - 1] for i in skills[name].usable), (name, part) in reach.LINE_PARTS and
                             skills[name].usable[0] == skills[name].parts.index(part) + 1, "what only hits others is nothing for a boss")

    def test_wide_skills_gain_more_in_maps_than_strikes(self):
        """The same bare character. Against a boss the five are within a factor of two."""
        boss, maps = ({name: self.judge(self.user(name), goal) for name in ("Ice Nova", "Lightning Arrow", "Spark", "Viper Strike", "Boneshatter")}
                      for goal in (BOSS, MAPS))
        self.assertLess(max(v.dps for v in boss.values()), 2 * min(v.dps for v in boss.values()))
        for wide in ("Ice Nova", "Lightning Arrow", "Spark"):
            for narrow in ("Viper Strike", "Boneshatter"):
                self.assertGreater(maps[wide].dps, 2 * maps[narrow].dps, (wide, narrow))
        order = sorted(maps, key=lambda name: -maps[name].clear.reached)
        self.assertEqual(order[:3], ["Ice Nova", "Lightning Arrow", "Spark"])

    def test_every_skill_reaches_something(self):
        """Nothing crashes, nobody gets more than the pack, and a boss does not see any of it."""
        for skill in self.data.skills.values():
            if not skill.shown or skill.monsters or skill.inside:
                continue
            with self.subTest(skill.name):
                verdict = self.judge(self.user(skill.name, count=0 if skill.minion else 1))
                if verdict.raw_dps:
                    self.assertTrue(verdict.facts.monster > 30_000 and verdict.facts.movement > 0.5)
                    for source in verdict.facts.sources:
                        self.assertIsNotNone(source.reach, source.name)
                        self.assertTrue(1 <= reached(source.reach) <= packs.MONSTERS or source.reach.others, source)
                        self.assertGreater(source.uses, 0, source)
        facts = self.engine.measure(self.user("Ice Nova"), BOSS)
        self.assertEqual((facts.sources[0].reach, facts.monster, facts.extra.get("pack")), (None, 0.0, None))

    def test_beams_of_lightning_arrow_only_count_for_packs(self):
        arrow = self.user("Lightning Arrow")
        boss, maps = self.engine.measure(arrow, BOSS), self.engine.measure(arrow, MAPS)
        self.assertEqual([s.name for s in boss.sources], ["hit"])
        self.assertEqual([(s.name, s.reach.others) for s in maps.sources], [("Projectile: hit", False), ("Beam: hit", True)])
        self.assertAlmostEqual(judge(maps, MAPS).clear.single, maps.sources[0].dps)

    def test_supports_that_reach_further_pay_off(self):
        for skill, support in (("Ice Nova", "Magnified Area I"), ("Spark", "Multishot II"), ("Comet", "Magnified Area II")):
            plain, wide = self.judge(self.user(skill)), self.judge(self.user(skill, support))
            self.assertGreater(wide.clear.reached, 1.05 * plain.clear.reached, skill)

    def test_a_long_cooldown_is_fine_for_a_boss_and_bad_for_maps(self):
        """Hourglass: much stronger, once in ten seconds. A Tornado lasts that long, but not at the next pack."""
        plain, slow = self.user("Tornado", ascendancy="Shaman"), self.user("Tornado", "Hourglass", ascendancy="Shaman")
        self.assertGreater(self.judge(slow, BOSS).dps, self.judge(plain, BOSS).dps)
        self.assertGreater(self.judge(slow).clear.wait, self.judge(plain).clear.wait)

    def test_monsters_do_not_get_used_to_being_stunned(self):
        """The shockwave of Boneshatter needs a stun. Each one makes the next harder, but only for the same enemy."""
        build = self.user("Boneshatter", "Stun II")
        facts = self.engine.measure(build, MAPS)
        wave = next(s for s in facts.sources if s.name.startswith("Shockwave"))
        self.assertGreater(wave.max_uses_per_second, 1.1 * facts.extra["stuns"])
        self.assertLessEqual(wave.max_uses_per_second, facts.extra["speed"])

    def test_minions_bring_their_own_reach(self):
        facts = self.engine.measure(self.user("Skeletal Sniper", count=3, ascendancy="Infernalist"), MAPS)
        hit = next(s for s in facts.sources if s.by_minion)
        self.assertIn("Skeletal Sniper", hit.by)
        self.assertGreater(hit.uses, 1, "three of them, each on its own")

    def test_the_import_code_gives_the_same(self):
        build = self.user("Lightning Arrow", "Multishot II", ascendancy="Deadeye")
        again = judge(BACKEND.reimport(BACKEND.export(build, MAPS), MAPS, "Lightning Arrow"), MAPS)
        mine = self.judge(build)
        self.assertAlmostEqual(again.dps / mine.dps, 1, places=4)
        self.assertEqual(again.clear.reached, mine.clear.reached)


if __name__ == "__main__":
    unittest.main()
