"""The best skill for a class, on the invented game with a few more skills."""
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
from unittest import mock

from buildfinder import __main__, guide, jobs, server, watch
from buildfinder.check import check
from buildfinder.evaluator import Evaluator
from buildfinder.gamedata import Skill
from buildfinder.model import Goal
from buildfinder.search import skills
from buildfinder.search.finder import Effort, Finder

from . import world

SMALL = Effort(200, 300, 1500, 1)
LOOKS = skills.Looks(150, (4, 100), (3, 300), (2, 400))
POWER = {"Spray": 0.3, "Lance": 1.6, "Ember": 0.8, "Dud": 0.0}         # the others count as they are
GROWS: dict[str, float] = {}                                           # so much stronger with a whole tree


class Engine(world.ToyEngine):
    def measure(self, build, goal):
        facts = super().measure(build, goal)
        power = POWER.get(build.main.skill, 1.0)
        if build.main.skill == "Lance" and build.item("Weapon 1") and build.item("Weapon 1").base != "Club":
            power = 0.01                        # worth nothing with the weapon that is best for everybody else
        if len(build.nodes) > 25:
            power *= GROWS.get(build.main.skill, 1.0)
        return replace(facts, sources=tuple(replace(s, dps=s.dps * power) for s in facts.sources))


def game():
    """Lance is the strongest, but only with a club. Dud does nothing, and the rest is not for every class."""
    data = world.make_data()
    every = frozenset({"Wand", "Staff", "Mace"})
    data.skills |= {name: Skill(name, weapons=every) for name in ("Spray", "Lance", "Ember", "Dud")}
    data.skills["Flask"] = Skill("Flask", weapons=every, granted_at=((404, ""),))               # a passive of the Seer
    data.skills["Jab"] = Skill("Jab", granted_by=("Club",), granted_slot="Weapon 1")            # every mace has it
    data.skills["Ray"] = Skill("Ray", weapons=every, granted_by=("Rich Belt",), granted_slot="Belt")           # an item anybody can wear
    data.skills["Late"] = Skill("Late", weapons=every, level_req=90)
    data.fits |= {name: data.fits["Bolt"] for name in data.skills}
    return data


class Offered(unittest.TestCase):
    def test_every_class_gets_the_skills_it_can_have(self):
        common = {"Bolt", "Dud", "Ember", "Lance", "Ray", "Smash", "Spray"}
        for classes, more in ((["Seer"], {"Flask"}), (["Brute", "Hexer"], set())):
            self.assertEqual(set(skills.offered(game(), classes, 60)), common | more, "no auras, no Jab, no skill above the level")
        both = skills.offered(game(), ["Hexer", "Seer"], 90)
        self.assertEqual((both["Flask"], both["Bolt"], both["Late"]), (["Seer"], ["Hexer", "Seer"], ["Hexer", "Seer"]))


class Comparing(unittest.TestCase):
    def screen(self, classes=("Brute",), seed=0, goal=Goal(), looks=LOOKS, **more):
        self.data = game()
        self.evaluate = Evaluator([Engine(self.data)], goal)
        return skills.Screening(self.data, self.evaluate, 60, classes, effort=SMALL, seed=seed, looks=looks, **more)

    def test_the_first_look_finds_the_order(self):
        """Also of the one that needs another weapon than all others."""
        ranked = self.screen(looks=skills.Looks(50, (0, 0), (0, 0), (0, 0))).run()
        order = [c.skill for c in ranked if c.skill in POWER and c.score > 0]
        self.assertEqual(order, ["Lance", "Ember", "Spray"])
        self.assertEqual(next(c for c in ranked if c.skill == "Dud").score, 0)
        self.assertEqual(ranked[0].arm.state.build.item("Weapon 1").base, "Club")

    def test_only_the_better_ones_get_more_work(self):
        said = []
        ranked = self.screen(log=said.append).run()
        self.assertEqual([c.looks for c in ranked], [6, 6, 5, 4, 3, 3, 1], "Dud stays behind at once, all others try on a whole build")
        self.assertEqual(ranked[0].skill, "Lance")
        self.assertGreater(ranked[0].measured, 3 * ranked[-1].measured)
        self.assertLess(sum(c.measured for c in ranked), self.evaluate.measured + 1)
        self.assertEqual(sum(line.startswith("round 6 of 6, skill") for line in said), 2, said)

    def test_nobody_is_sent_home_before_trying_a_whole_build(self):
        """Like poison, which is worth little without passives for it."""
        with mock.patch.dict(GROWS, Spray=12.0):
            first = self.screen(looks=skills.Looks(50, (0, 0), (0, 0), (0, 0)))
            first._round(1, first.candidates, first._first)
            self.assertEqual(min((c for c in first.candidates if c.score), key=lambda c: c.score).skill, "Spray")
            self.assertEqual(self.screen().run()[0].skill, "Spray")

    def test_a_large_group_with_its_own_damage_has_its_own_pioneer(self):
        """In a try with all skills a physical spell was the only pioneer for 52 spells, and those with fire fell out."""
        kin = skills.Kin()
        there = [mock.Mock(skill=f"{kind} {score}", kind=kind, kin=kin, score=score)
                 for kind, scores in (("physical", (9, 2)), ("fire", (5, 4, 3, 1)), ("cold", (8, 7, 6))) for score in scores]
        alone = mock.Mock(skill="alone", kind="cold", kin=skills.Kin(), score=0.5)
        self.assertEqual([c.skill for c in skills.Screening._pioneers([*there, alone])], ["physical 9", "fire 5", "alone"])

    def test_the_common_clothes_only_defend(self):
        screening = self.screen(looks=skills.Looks(50, (0, 0), (0, 0), (0, 0)))
        ranked = screening.run()
        (suit,) = screening.suits.values()
        groups = {self.data.mods[a.mod].group for _, item in suit for a in item.affixes}
        self.assertLessEqual({"Life", "Fire", "Cold", "Light"}, groups)
        self.assertFalse(groups & {"Inc", "Flat", "Crit", "Mana"}, "that would help some skills more than others")
        for one in ranked:
            if one.arm and one.looks == 3 and one.skill != "Ray":
                self.assertEqual({s for s, _ in suit} - {s for s, _ in one.arm.state.build.items}, set(), one.skill)

    def test_only_one_banner_stands(self):
        screening = self.screen(only=["Bolt"])
        for name in ("War Banner", "Dread Banner"):
            self.data.skills[name] = replace(self.data.skills["War Song"], name=name, spirit=10)
        engine = self.evaluate.engines[0]
        plain = engine.measure

        def measure(build, goal):
            facts = plain(build, goal)
            more = 1.5 ** sum("Banner" in g.skill for g in build.buffs)
            return replace(facts, sources=tuple(replace(s, dps=s.dps * more) for s in facts.sources))

        engine.measure = measure
        one = screening.run()[0]
        self.assertEqual(sum("Banner" in g.skill for g in one.arm.state.build.buffs), 1)

    def test_what_comes_out_keeps_all_rules(self):
        goal = Goal(budget="medium")
        for one in self.screen(("Hexer", "Seer"), goal=goal).run():
            if one.arm:
                self.assertEqual(check(self.data, one.arm.state.build, goal), [], one.skill)

    def test_a_skill_of_one_passive_keeps_that_passive(self):
        flask = next(c for c in self.screen(("Hexer", "Seer"), looks=skills.Looks(150, (9, 100), (9, 300), (9, 400))).run() if c.skill == "Flask")
        self.assertEqual(flask.arm.ascendancy, "Seer")
        self.assertIn(404, flask.arm.state.build.nodes)

    def test_same_seed_same_ranking(self):
        one, two = ([(c.skill, c.score, c.measured) for c in self.screen(seed=3).run()] for _ in range(2))
        self.assertEqual(one, two)


class Searching(unittest.TestCase):
    def search(self, classes=("Brute",), effort=SMALL, **more):
        data = game()
        self.evaluate = Evaluator([Engine(data)], Goal())
        return data, *skills.search(data, self.evaluate, 60, ascendancies=list(classes), effort=effort, looks=LOOKS, **more)

    def test_the_winner_is_searched_as_if_somebody_had_named_it(self):
        data, result, ranking = self.search()
        named = Finder(data, Evaluator([Engine(data)], Goal()), "Lance", 60, ascendancies=["Brute"], effort=SMALL).run()
        self.assertEqual(result.best.build, named.best.build)
        self.assertGreater(result.measured, named.measured)
        self.assertEqual([(p.skill, p.searched) for p in ranking][:1], [("Lance", True)])
        self.assertNotIn("Dud", {p.skill for p in ranking})

    def test_a_close_second_gets_a_search_too_if_there_is_effort_for_it(self):
        with mock.patch.dict(POWER, Ember=1.5):
            _, _, ranking = self.search(effort=replace(SMALL, finalists=2))
        self.assertEqual({p.skill for p in ranking if p.searched}, {"Lance", "Ember"})
        with mock.patch.dict(POWER, Lance=5.0):
            _, _, ranking = self.search(effort=replace(SMALL, finalists=2))
        self.assertEqual({p.skill for p in ranking if p.searched}, {"Lance"}, "less than half as strong is not close")

    def test_stopping_keeps_the_best_so_far(self):
        for most in (700, 1150, 2500, 5000):
            data, result, ranking = self.search(stopped=lambda: self.calls() > most)
            with self.subTest(most):
                self.assertFalse(result.complete)
                self.assertGreater(result.best.verdict.score, 0)
                self.assertEqual(result.best.score, result.best.verdict.score)
                self.assertEqual(check(data, result.best.build, Goal()), [])
                self.assertEqual(ranking[0].skill, result.best.build.main.skill)
                text = "\n".join(guide._ranking(ranking[0].skill, ranking))
                self.assertIn(f"| **{ranking[0].skill}** | Brute | {guide.short(ranking[0].dps)} | {guide.short(ranking[0].ehp)} | 100% |", text)
                self.assertEqual("stopped before the winner" in text, not any(p.searched for p in ranking))

    def calls(self):
        return self.evaluate.engines[0].calls

    def test_nothing_to_choose_from(self):
        with self.assertRaisesRegex(ValueError, "pick the class"):
            self.search(classes=())


class Jobs(unittest.TestCase):
    def test_who_names_no_skill_has_to_name_a_class(self):
        names, classes = {"Bolt"}, {"Seer"}
        self.assertEqual(jobs.Request.parse({"ascendancies": ["Seer"]}, names, classes).skill, "")
        for bad in ({}, {"skill": ""}, {"skill": "", "ascendancies": []}, {"skill": "Nope", "ascendancies": ["Seer"]}):
            with self.assertRaises(ValueError):
                jobs.Request.parse(bad, names, classes)

    def test_the_command_line_says_what_is_missing(self):
        with redirect_stderr(StringIO()) as said, self.assertRaises(SystemExit):
            __main__.run(["search", "--level", "60"])
        self.assertIn("--classes to find the best skill", said.getvalue())
        with mock.patch.object(jobs, "create", return_value="here") as made, mock.patch.object(__main__, "work_out", return_value=0):
            __main__.run(["search", "--classes", "Seer, Hexer", "--level", "60"])
        self.assertEqual((made.call_args[0][1].skill, made.call_args[0][1].ascendancies), ("", ("Seer", "Hexer")))

    def test_the_page_can_ask_for_it(self):
        """What the page sends with the box ticked, and the time it tells before."""
        options = server.choices(world.backend(1))
        names, classes = {s["name"] for s in options["skills"]}, {a for group in options["classes"].values() for a in group}
        self.assertEqual(jobs.Request.parse({"skill": "", "level": 60, "ascendancies": ["Seer"]}, names, classes).ascendancies, ("Seer",))
        self.assertGreater(options["comparing"], 0)

    def test_from_the_request_to_the_guide(self):
        """The whole way: folder, search, rule check, import code, cheap version, guide, and what the page and the window read."""
        with tempfile.TemporaryDirectory() as place, redirect_stdout(StringIO()), \
                mock.patch.dict(os.environ, {"BUILDFINDER_BACKEND": "tests.test_skills:backend", "BUILDFINDER_WORKERS": "1"}), \
                mock.patch.object(Effort, "named", lambda name: SMALL), mock.patch.object(skills, "LOOKS", LOOKS):
            root = Path(place)
            job = jobs.create(root, jobs.Request("", 60, ("Brute",), "quick"))
            self.assertEqual(job, "best-skill-brute-60-1")
            self.assertEqual(jobs.run(root / job), "done")
            info = jobs.read(root, job)
            self.assertEqual((info["skill"], info["request"]["skill"], info["problems"]), ("Lance", "", []))
            self.assertGreater(info["cautious"]["dps"], 0)
            self.assertNotIn("Lance", {o["skill"] for o in info["others"]})
            ranking = jobs.read_json(root / job / "skills.json")
            self.assertEqual(ranking[0]["skill"], "Lance")
            text = (root / job / "guide.md").read_text(encoding="utf-8")
            self.assertIn("# Lance: Brute", text)
            part = text.split("## The next best skills")[1].split("\n## ")[0]
            for other in info["others"]:
                self.assertIn(f"| {other['skill']} | Brute | {guide.short(other['dps'])} |", part)
            self.assertIn("far less work", part)
            self.assertEqual(watch.read(root / job).state, "done")
            self._watched(root / job)

    def _watched(self, folder):
        """The share that the window shows only grows, from the first round to the last."""
        jobs.set_state(folder, "running")
        lines = (folder / "progress.log").read_text(encoding="utf-8").splitlines()
        shares = []
        for n in range(1, len(lines) + 1):
            (folder / "progress.log").write_text("\n".join(lines[:n]), encoding="utf-8")
            status = watch.read(folder)
            shares.append(status.share)
            if n == 3:
                self.assertRegex(status.phase, r"^round 1, skill \d of 7$")
                self.assertRegex(status.best, r"^\w+: [\d,]+ DPS")
        self.assertEqual(status.skill, "Best skill, Brute")
        steps = [b - a for a, b in zip(shares, shares[1:])]
        self.assertGreaterEqual(min(steps), 0, shares)
        self.assertLess(shares[-1], 1)


def backend(count):
    """The whole program on this game, for BUILDFINDER_BACKEND."""
    made = world.backend(count)
    data = game()
    return replace(made, data=data, engines=[Engine(data) for _ in range(count)])


if __name__ == "__main__":
    unittest.main()
