"""Characters with several kinds of minions, in the invented game."""
import random
import unittest
from dataclasses import replace
from unittest import mock

from buildfinder import guide, importer
from buildfinder.check import check
from buildfinder.engine import army as damage_of
from buildfinder.evaluator import Evaluator
from buildfinder.gamedata import Skill
from buildfinder.model import Build, Goal, Group, Item
from buildfinder.realism import Facts, Source, judge, rule_crowd
from buildfinder.search import army, changes
from buildfinder.search.core import Search, State
from buildfinder.search.home import Home
from buildfinder.search.improve import _Route, improve

from . import world
from .test_importer import description, gems

EACH = {"Bears": (30, 25), "Wolves": (30, 40), "Bees": (10, 5), "Snakes": (0, 60)}      # Spirit and damage of one
RAW = '<Skill source="Item:3:Horn"><Gem/></Skill>'


class Engine(world.ToyEngine):
    """Minions deal their own damage, and more with supports."""

    def measure(self, build, goal):
        facts = super().measure(replace(build, groups=(Group("Bolt"), *(g for g in build.buffs if g.role == "buff"))), goal)
        out = [g for g in build.groups if g.role in ("main", "minion")]
        sources = [Source(f"{g.skill}: hit", EACH[g.skill][1] * g.count * (1 + g.level / 20) * (1 + len(g.supports)),
                          by_minion=True) for g in out]
        used = sum(EACH[g.skill][0] * g.count for g in build.groups if g.skill in EACH)
        return replace(facts, sources=tuple(sources), spirit_used=facts.spirit_used + used)


class Case(unittest.TestCase):
    def setUp(self):
        self.data = world.make_data()
        for name, (spirit, _) in EACH.items():
            self.data.skills[name] = Skill(name, spirit=spirit, shown=name != "Snakes", minion=True)
            self.data.fits[name] = ("Plain A", "Plain B")
        self.engine = Engine(self.data)
        self.goal = Goal()

    def summoner(self, *others, **main) -> Build:
        groups = Group("Bears", role="main", level=15, exact=True, **main), *others
        return Build("Mage", "Seer", 60, groups).with_item("Weapon 1", Item("Ash Wand"))

    def search(self, build) -> Search:
        home = Home(self.data, self.goal, build)
        return Search(self.data, Evaluator([self.engine], self.goal), random.Random(0), home=home, locks=home.locks)

    def filled(self, build) -> State:
        search = self.search(build)
        return army.optimise(search, search.state(build))


class Spirit(Case):
    def test_free_spirit_goes_to_the_best_minions(self):
        state = self.filled(self.summoner())
        facts = state.verdict.facts
        self.assertLessEqual(facts.spirit_used, facts.spirit)
        self.assertGreater(facts.spirit_used, facts.spirit - 30, "there was room for one more")
        self.assertIn("Wolves", {g.skill for g in state.build.groups}, "the stronger ones, though the player has none")
        self.assertEqual(check(self.data, state.build, self.goal, self.summoner()), [])

    def test_new_gems_are_no_better_than_those_of_the_player(self):
        new = [g for g in self.filled(self.summoner()).build.buffs]
        self.assertTrue(new)
        self.assertEqual({g.level for g in new}, {15})

    def test_minions_that_only_passives_or_items_give_are_not_offered(self):
        for given in ({"granted_at": ((1, ""),)}, {"granted_by": ("Horn",)}):
            with self.subTest(given=given):
                self.data.skills["Wolves"] = replace(self.data.skills["Wolves"], **given)
                self.assertNotIn("Wolves", {g.skill for g in self.filled(self.summoner()).build.groups})

    def test_what_the_player_has_stays(self):
        horn = Group("Snakes", role="minion", raw=RAW)
        totem = Group("Bees", role="kept")
        build = self.filled(self.summoner(horn, totem)).build
        self.assertIn(horn, build.groups)
        self.assertIn(totem, build.groups)

    def test_a_character_has_nine_places_for_gems(self):
        kept = [Group("War Song", role="kept")] * 8
        full = self.summoner(*kept)
        self.assertEqual(len(self.filled(full).build.groups), 9)
        self.assertGreater(len(self.filled(self.summoner(*kept[1:])).build.groups), 8)
        self.assertGreater(len(self.filled(self.summoner(*kept[1:], replace(kept[0], raw=RAW))).build.groups), 9, "a horn takes no place")
        worse = full.with_buffs((*full.buffs, Group("Wolves", role="minion")))
        self.assertIn("nine places", " ".join(check(self.data, worse, self.goal, full)))

    def test_no_step_of_the_search_forgets_the_places(self):
        """An aura for one that was taken off once made ten gems of nine."""
        full = self.summoner(*[Group("Snakes", role="kept")] * 8)
        result = improve(self.data, Evaluator([self.engine], self.goal), full, effort=1500)
        self.assertEqual(len(result.best.build.groups), 9)
        self.assertEqual(check(self.data, result.best.build, self.goal, full), [])

    def test_nobody_else_gets_minions(self):
        build, self.engine = world.fit_by_hand(), world.ToyEngine(self.data)
        search = self.search(build)
        state = search.state(build)
        self.assertIs(army.optimise(search, state), state)


class Steps(Case):
    def test_numbers_new_kinds_and_supports_are_steps(self):
        mine = self.summoner(Group("Bees", role="minion", level=12, exact=True))
        evaluate = Evaluator([self.engine], self.goal)
        result = improve(self.data, evaluate, mine, effort=2500)
        kinds = [step.kind for step in result.steps]
        self.assertIn("minions", kinds)
        self.assertIn("supports", kinds)
        self.assertEqual(check(self.data, result.best.build, self.goal, mine), [])
        facts = result.best.verdict.facts
        self.assertLessEqual(facts.spirit_used, facts.spirit)
        text = guide.write_improvement(self.data, self.goal, result)
        self.assertRegex(text, r"Minions: add \d x Wolves|Bees: \d instead of 1|Bears: \d instead of 1")

    def test_something_has_to_go_before_the_tenth_gem(self):
        """The useless one brings nothing when it goes, so its step was left out and ten gems of nine remained."""
        self.data.skills["Humming"] = Skill("Humming", buff=True)
        mine = self.summoner(*[Group("Snakes", role="kept")] * 6, Group("Humming", role="buff"))
        aim = mine.with_buffs((*[g for g in mine.buffs if g.skill != "Humming"], Group("Wolves", role="minion"), Group("Bees", role="minion")))
        evaluate = Evaluator([self.engine], self.goal)
        steps = _Route(evaluate, Home(self.data, self.goal, mine), aim).steps(State(mine, evaluate(mine)))
        self.assertEqual({g.skill for g in steps[-1].after.build.groups}, {"Bears", "Snakes", "Wolves", "Bees"})
        self.assertEqual(check(self.data, steps[-1].after.build, self.goal, mine), [])

    def test_two_gems_for_the_same_minions(self):
        one, two = (Group("Bees", (s,), "minion", level=9 + i, exact=True) for i, s in enumerate(("Plain A", "Plain B")))
        now, aim = self.summoner(one, two), self.summoner(one, replace(two, count=3, supports=("Plain A", "Plain B")))
        home = Home(self.data, self.goal, now)
        self.assertEqual({(c.kind, c.where): c.build.groups[1:] for c in changes.between(home, None, now, aim)},
                         {("supports", "Bees"): (one, two.with_supports(("Plain A", "Plain B"))), ("minions", ""): (one, replace(two, count=3))})
        self.assertGreater(home.changes(aim), home.changes(now))
        best = self.filled(now).build
        self.assertEqual([g.level for g in best.groups if g.skill == "Bees"], [9, 10], "one of them got lost")

    def test_all_numbers_change_at_once(self):
        bees = Group("Bees", role="minion")
        now, aim = self.summoner(bees), self.summoner(replace(bees, count=4, supports=("Plain A",)), Group("Wolves", role="minion"))
        found = {(c.kind, c.where): c.build for c in changes.between(Home(self.data, self.goal, now), None, now, aim)}
        self.assertEqual({(g.skill, g.count, g.supports) for g in found["minions", ""].groups},
                         {("Bears", 1, ()), ("Bees", 4, ()), ("Wolves", 1, ())})
        self.assertEqual(found["supports", "Bees"].groups[1].supports, ("Plain A",))
        self.assertEqual(changes.parts(Home(self.data, self.goal, now), now, found["minions", ""]), [("minions", "")])


class Import(Case):
    def file(self, *groups):
        for g in groups:
            g["skill"]["info"]["minion"] = g["skill"]["name"] in EACH or g["skill"]["name"] == "Ghosts"
        test, found = self, description(groups=list(groups), selected="#1")

        class Reader(Engine):
            def read_xml(self, xml):
                return found

            def measure(self, build, goal, campaign=()):
                return super().measure(build, goal)

            def measure_xml(self, xml, goal, skill, main="", army=()):
                test.army = army
                return super().measure(importer.convert(test.data, found)[0], goal)

        return importer.read(type("Backend", (), {"data": self.data, "engines": [Reader(self.data)]}), "<PathOfBuilding2><Build/></PathOfBuilding2>")

    def test_all_minions_get_their_role(self):
        done = self.file(gems("Bears", main=True), gems("Bees", key="#2"), gems("Mana Song", key="#3"),
                         gems("Snakes", key="h", granted=True))
        self.assertEqual([(g.skill, g.role, bool(g.raw)) for g in done.build.groups],
                         [("Bears", "main", False), ("Bees", "minion", False), ("Mana Song", "buff", False), ("Snakes", "minion", True)])
        self.assertEqual(done.drift, (1.0, 1.0))
        self.assertEqual(self.army, ("Bees", "Snakes"))
        self.assertTrue(any("one minion of each kind" in n for n in done.notes), done.notes)
        done = self.file(gems("Bears", main=True, count=2), gems("Bees", key="#2"))
        self.assertFalse(any("one minion of each kind" in n for n in done.notes), done.notes)

    def test_beside_another_main_skill_they_only_stay(self):
        build, _ = importer.convert(self.data, description(groups=[gems("Bolt", main=True), gems("Bees", key="#2")]))
        self.assertEqual([g.role for g in build.groups], ["main", "kept"])

    def test_a_monster_the_file_does_not_name(self):
        EACH["Ghosts"] = (20, 0)
        self.addCleanup(EACH.pop, "Ghosts")
        self.data.skills["Ghosts"] = Skill("Ghosts", minion=True, monsters=(("pale", 1), ("grim", 2), ("old", 1)))
        self.data.monsters.update(pale="Pale Ghost", grim="Grim Ghost")
        plain = Engine.measure

        def measure(engine, build, goal):
            ghost = next((g for g in build.groups if g.skill == "Ghosts"), None)
            EACH["Ghosts"] = (20, {"grim": 500, "pale": 50}.get(ghost.monster if ghost else "", 0))
            return plain(engine, build, goal)

        Engine.measure = measure
        self.addCleanup(setattr, Engine, "measure", plain)
        done = self.file(gems("Bears", main=True), gems("Ghosts", key="#2"))
        self.assertEqual((done.build.main.skill, done.build.main.monster, done.build.main.part), ("Ghosts", "grim", 2))
        self.assertEqual([g.role for g in done.build.groups], ["main", "minion"])
        self.assertTrue(any("Grim Ghost counts, the strongest" in n for n in done.notes), done.notes)
        with mock.patch.object(importer, "USUAL", "pale"):
            done = self.file(gems("Bears", main=True), gems("Ghosts", key="#2"))
        self.assertTrue(any("Pale Ghost counts, as with the strong" in n for n in done.notes), "not the one nobody plays")
        self.assertIn("pale", [g.monster for g in done.build.groups])


def kind(**more) -> dict:
    return {"name": "Bear", "id": "bite", "skill": "Bite", "count": 2, "need": "", "speed": 1.0, "cooldown": 0, "range": 90, "melee": False,
            "onlyAverage": False, "commanded": False, "later": False, "noAttackTime": False, "gem": "Bears", **more}


def hit(dps, **more) -> dict:
    return {"name": "hit", "dps": dps, "count": 2, "minion": True, **more}


class Together(unittest.TestCase):
    """What several kinds of minions have to share."""

    def dps(self, *kinds) -> list[int]:
        return [round(judge(Facts(sources=(s,), mana=1), Goal()).dps) for s in damage_of(list(kinds))]

    def test_one_order_per_second_goes_to_the_best(self):
        weak, strong = (kind(name=n, commanded=True) for n in ("Weak", "Strong"))
        self.assertEqual(self.dps((weak, [hit(100)]), (strong, [hit(400)])), [0, 200])
        slow = kind(commanded=True, speed=0.2)
        self.assertEqual(self.dps((weak, [hit(100)]), (slow, [hit(400)])), [30, 400], "what is left goes to the other")
        self.assertEqual(self.dps((weak, [hit(100)])), [50], "as before with one kind")

    def test_the_place_around_the_boss(self):
        near = kind(melee=True, range=10, count=12)
        found = damage_of([(near, [hit(100, count=12)]), (near, [hit(100, count=12)]), (kind(count=30), [hit(100, count=30)])])
        self.assertEqual([rule_crowd(s, Goal())[0] if rule_crowd(s, Goal()) else 1 for s in found], [0.5, 0.5, 1])
        dead = kind(melee=True, range=10, count=20, need="corpse")
        self.assertIsNone(rule_crowd(damage_of([(near, [hit(100, count=12)]), (dead, [hit(1)])])[0], Goal()), "who is not there takes no place")

    def test_only_the_strongest_ailment(self):
        def poison(dps):
            return hit(dps, name="poison", kind="ailment", duration=2.0, chance=1.0, hits=5.0)

        found = damage_of([(kind(), [hit(10), poison(50)]), (kind(), [hit(10), poison(80)])])
        self.assertEqual(sorted(s.dps for s in found), [10, 10, 80])


if __name__ == "__main__":
    unittest.main()
