"""The way from level 1 to a finished build, and from which level a gem is there, in the invented game."""
import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
from unittest import mock

from buildfinder import guide, jobs, levelling, server
from buildfinder.check import check
from buildfinder.evaluator import Evaluator
from buildfinder.gamedata import Skill
from buildfinder.model import Build, Goal, Group, Item
from buildfinder.realism import Source
from buildfinder.search.core import Stop
from buildfinder.search.finder import Effort, Finder
from buildfinder.treegraph import TreeGraph
from tests import world

GEMS = (1, 5, 10, 15, 20, 25, 30, 40, 50, 55)


def made_up(bolt_from=30, bolt=lambda level: level / 18, dart=3.0):
    """Bolt is a late gem that grows with the character, Dart is there from the start and as strong all the time.
    Smash needs another weapon, and nobody knows from when on there is a Riddle."""
    data = world.make_data()
    spell = frozenset({"spell"})
    data.skills["Bolt"] = replace(data.skills["Bolt"], level_req=bolt_from, tags=spell)
    data.skills["Smash"] = replace(data.skills["Smash"], level_req=1, tags=spell)
    data.skills["Dart"] = Skill("Dart", spell, data.skills["Bolt"].weapons, level_req=1)
    data.skills["Thorn"] = Skill("Thorn", spell, data.skills["Bolt"].weapons, level_req=10)
    data.skills["Riddle"] = Skill("Riddle", spell, data.skills["Bolt"].weapons)
    data.fits |= {name: data.fits["Bolt"] for name in ("Dart", "Thorn", "Riddle")}
    data.supports["Plain A"] = replace(data.supports["Plain A"], level_req=16)
    data.gem_levels = GEMS
    strength = {"Bolt": bolt, "Dart": lambda level: dart, "Thorn": lambda level: dart * 1.1, "Smash": lambda level: 99, "Riddle": lambda level: 99}

    class Engine(world.ToyEngine):
        def measure(self, build, goal):
            facts = super().measure(build, goal)
            factor = strength[build.main.skill](build.level)
            return replace(facts, sources=tuple(replace(s, dps=s.dps * factor) for s in facts.sources))

    return data, Engine(data)


class Way(unittest.TestCase):
    def way(self, final=None, **more):
        self.data, engine = made_up(**more)
        self.final = final or world.fit_by_hand()
        self.evaluate = Evaluator([engine], Goal(budget="medium"))
        return levelling.way(self.data, self.evaluate, self.final)

    def test_a_limit_for_the_whole_build_is_not_for_the_way(self):
        """The evaluator of a search with such a limit needs to know prices, that of the stages does not."""
        data, engine = made_up()
        plain = levelling.way(data, Evaluator([engine], Goal(budget="medium")), world.fit_by_hand())
        limited = levelling.way(data, Evaluator([engine], Goal(budget="medium", total=30.0), cost=lambda build: 99.0), world.fit_by_hand())
        self.assertEqual([s.build for s in limited.stages], [s.build for s in plain.stages])

    def test_every_stage_is_legal_and_contains_the_one_before(self):
        way = self.way()
        self.assertGreaterEqual(len(way.stages), 5)
        self.assertEqual(way.stages[0].level, 2)
        before = frozenset()
        for stage in way.stages:
            with self.subTest(stage.level):
                build = stage.build
                self.assertEqual(check(self.data, build, levelling.aim(self.evaluate.goal, stage.level)), [])
                self.assertLessEqual(before, build.nodes)
                self.assertLessEqual(build.nodes, self.final.nodes)
                taken = [n for step in (*stage.steps, *stage.ascended) for n in step.nodes]
                self.assertEqual(sorted(taken), sorted(build.nodes - before), "the list says exactly what is new")
                have = set(before)
                for step in (*stage.ascended, *stage.steps):            # and it can be bought in this order
                    have |= set(step.nodes)
                    for part, start in zip(self.data.split(build.with_nodes(have)), (1, 400)):
                        self.assertTrue(self.data.tree.is_connected(part, start))
                self.assertEqual(stage.free + self.data.tree.cost(self.data.split(build)[0]), self.data.points_of(build)[0])
                self.assertFalse([i for _, i in build.all_items() if i.unique or i.runes])
                self.assertEqual(build.main.level, max(i for i, need in enumerate(GEMS, 1) if need <= stage.level))
                before = build.nodes

    def test_another_skill_until_the_main_one_is_better(self):
        """Bolt is there from level 30 on, but only good enough from 40 on. A gem gets better at some levels only."""
        way = self.way()
        played = {s.level: s.build.main.skill for s in way.stages}
        self.assertEqual((way.usable, way.switch), (30, 40))
        self.assertEqual(played[2], "Dart")
        self.assertEqual({skill for level, skill in played.items() if level < 40}, {"Dart"}, "a tenth more is not worth another gem")
        self.assertEqual({skill for level, skill in played.items() if level >= 40}, {"Bolt"})
        self.assertIn(40, played)
        late = self.way(bolt=lambda level: 9.0)
        self.assertEqual((late.usable, late.switch), (30, 30))
        self.assertEqual(next(s for s in late.stages if s.level == 30).instead[0], "Dart")

    def test_a_skill_that_is_there_from_the_start(self):
        way = self.way(bolt_from=1, bolt=lambda level: 0.5)
        self.assertEqual({s.build.main.skill for s in way.stages}, {"Bolt"}, "the player came for this one")
        self.assertEqual((way.usable, way.switch), (1, 2))

    def test_a_skill_that_plain_gear_does_not_carry(self):
        way = self.way(bolt=lambda level: 0.1)
        self.assertEqual(way.switch, 0)
        last = way.stages[-1]
        self.assertEqual((last.build.main.skill, last.instead[0], last.early.main.skill), ("Dart", "Bolt", "Bolt"))
        text = "\n".join(guide.on_the_way(self.data, self.final, way, ["code"] * len(way.stages), ["early" * bool(s.early) for s in way.stages]))
        self.assertIn("Switch to Bolt when you have the gear of the finished build", text)
        self.assertEqual(len(re.findall("^early$", text, re.M)), sum(s.early is not None for s in way.stages))
        self.assertIn("still weaker", text)

    def test_a_passive_that_another_one_opens_waits_for_it(self):
        final = world.fit_by_hand()
        big = [n for n in sorted(final.nodes) if 200 <= n < 300 and world.make_data().tree.nodes[n].kind == "notable"]
        real = made_up

        def closed(**more):
            data, engine = real(**more)
            nodes = dict(data.tree.nodes)
            nodes[big[0]] = replace(nodes[big[0]], needs=(big[-1],))
            data.tree = TreeGraph(nodes)
            return data, engine

        with mock.patch(f"{__name__}.made_up", closed):
            way = self.way(final)
        order = [n for s in way.stages for step in s.steps for n in step.nodes]
        self.assertIn(big[0], order)
        self.assertLess(order.index(big[-1]), order.index(big[0]))

    def test_it_stays_cheap_and_can_be_stopped(self):
        self.assertLess(self.way().measured, 3000)
        with self.assertRaises(Stop):
            levelling.way(self.data, self.evaluate, self.final, stopped=lambda: True)
        self.assertIsNone(levelling.way(self.data, self.evaluate, replace(self.final, level=20)))

    def test_the_guide_tells_it(self):
        way = self.way()
        text = "\n".join(guide.on_the_way(self.data, self.final, way, [f"code{s.level}" for s in way.stages], [""] * len(way.stages)))
        self.assertIn("**Bolt can be used from level 30 on.**", text)
        self.assertIn("**Switch to Bolt at level 40.**", text)
        for stage in way.stages:
            self.assertIn(f"### Level {stage.level}: {stage.build.main.skill}", text)
            self.assertIn(f"```\ncode{stage.level}\n```", text)
            for name in (self.data.tree.nodes[s.target].name for s in stage.steps if self.data.tree.nodes[s.target].kind == "notable"):
                self.assertIn(f"**{name}**", text)


class Affixes(unittest.TestCase):
    def test_without_numbers(self):
        for line, expected in (("+(20-29) to maximum Life", "maximum Life"), ("+(11-15)% to Fire Resistance", "Fire Resistance"),
                               ("(40-49)% increased Physical Damage", "increased Physical Damage"), ("+1 to Level of all Spell Skills", "Level of all Spell Skills"),
                               ("Adds (2-3) to (4-6) Cold Damage", "added Cold Damage"), ("Adds 1 to (6-10) Lightning Damage", "added Lightning Damage")):
            self.assertEqual(guide._affix(line), expected)


class Gems(unittest.TestCase):
    def setUp(self):
        self.data, self.engine = made_up()

    def test_no_better_than_the_level_allows(self):
        mine = Group("Bolt", level=20, quality=20, exact=True)
        build = Build("Mage", "Seer", 24, (Group("Dart"), mine))
        fitted = self.data.fitting(build)
        self.assertEqual((fitted.main.level, fitted.main.quality), (5, 0))
        self.assertEqual(fitted.groups[1], mine, "the player has it")
        self.assertEqual(self.data.grown(Group("Dart"), 96), Group("Dart", level=len(GEMS)))

    def test_the_check_sees_it_without_help_from_the_search(self):
        wand = (("Weapon 1", Item("Ash Wand")),)
        ok = Build("Mage", "Seer", 24, (Group("Dart", level=5),), items=wand)
        self.assertEqual(check(self.data, ok), [])
        self.assertIn("Dart of level 6 needs character level 25", check(self.data, ok.with_main(Group("Dart", level=6))))
        self.assertIn("Bolt needs level 30", check(self.data, ok.with_main(Group("Bolt", level=5))))

    def test_a_search_below_the_level_of_the_skill_says_so(self):
        finder = Finder(self.data, Evaluator([self.engine], Goal()), "Bolt", 24, effort=Effort(50, 50, 50, 1))
        with self.assertRaisesRegex(ValueError, "Bolt needs level 30"):
            finder.run()
        levels = {"Bolt": 30, "Dart": 1}
        with self.assertRaisesRegex(ValueError, "from level 30 on"):
            jobs.Request.parse({"skill": "Bolt", "level": 24}, levels)
        self.assertEqual(jobs.Request.parse({"skill": "Dart", "level": 24}, levels).level, 24)


class Job(unittest.TestCase):
    def run_job(self, **patches):
        backend = world.backend(1)
        with tempfile.TemporaryDirectory() as folder:
            job = jobs.create(Path(folder), jobs.Request("Bolt", 60, ("Seer",), "quick"))
            small = Effort(60, 60, 150, 1)
            with mock.patch.object(jobs, "load", lambda: backend), redirect_stdout(StringIO()), \
                    mock.patch.object(Effort, "named", lambda name: small), mock.patch.multiple(levelling, LEVELS=(2, 24, 46), **patches):
                jobs.run(Path(folder) / job)
            return jobs.read(Path(folder), job), (Path(folder) / job / "guide.md").read_text(encoding="utf-8")

    def test_the_guide_of_a_search_has_a_code_for_every_stage(self):
        info, text = self.run_job()
        self.assertEqual((info["state"], info["problems"]), ("done", []))
        about, there = text.split(f"\n{guide.THE_WAY}\n")
        self.assertEqual(len(re.findall(r"^```\n\S+\n```", about, re.M)), 2, "the best build and the cheap one come first, the page counts on it")
        self.assertEqual(len(re.findall(r"^```\n\S+\n```", there, re.M)), len(re.findall(r"^### Level", there, re.M)) - 1)

    def test_the_page_finds_it_and_knows_the_levels(self):
        page = server.PAGE.read_text(encoding="utf-8")
        self.assertIn(f'text.split("\\n{guide.THE_WAY}\\n")', page)
        self.assertIn('wayPane: "Levelling"', page)
        backend = world.backend(1)
        backend.data.skills["Bolt"] = replace(backend.data.skills["Bolt"], level_req=41)
        self.assertEqual({s["name"]: s["level"] for s in server.choices(backend)["skills"]}, {"Bolt": 41, "Smash": 0})

    def test_a_mistake_here_never_costs_the_finished_build(self):
        for error in (RuntimeError("broken"), Stop()):
            info, text = self.run_job(way=mock.Mock(side_effect=error))
            self.assertEqual(info["state"], "done")
            self.assertIn("# Bolt: Seer", text)
            self.assertNotIn(guide.THE_WAY, text)
            self.assertTrue(any("left out" in line for line in info["log"]), info["log"])

    def test_a_stop_while_the_cheap_version_is_made_neither(self):
        with mock.patch.object(Finder, "frugal", side_effect=Stop()):
            info, text = self.run_job()
        self.assertEqual(info["state"], "done")
        self.assertIn("# Bolt: Seer", text)
        self.assertNotIn("cheap items", text)

    def test_a_stop_before_the_first_build_says_so(self):
        with mock.patch.object(Finder, "run", side_effect=Stop()), self.assertRaisesRegex(ValueError, "before there was a first build"):
            self.run_job()


if __name__ == "__main__":
    unittest.main()
