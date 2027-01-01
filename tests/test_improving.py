"""Improving a build the player has: request, folder, command and the written result."""
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict, replace
from io import StringIO
from pathlib import Path
from unittest import mock

from buildfinder import __main__ as program
from buildfinder import guide, improving, jobs, pobcode
from buildfinder.evaluator import Evaluator
from buildfinder.model import Affix, Build, Goal, Group, Item
from buildfinder.realism import Facts, Source, judge
from buildfinder.search.core import State
from buildfinder.search.finder import Effort
from buildfinder.search.improve import Improvement, Step

from . import player, world


class Requests(unittest.TestCase):
    def setUp(self):
        self.xml = player.saved(player.build())

    def test_code_and_saved_build(self):
        for code in (self.xml, pobcode.encode(self.xml), f"\n {pobcode.encode(self.xml)}\n", "\ufeff" + self.xml):
            request = improving.Request.parse({"code": code})
            self.assertEqual((request.skill, request.level), ("Bolt", 60))
            self.assertEqual((request.effort, request.budget, request.enemy, request.seed),
                             ("normal", "medium", "Pinnacle", 0))

    def test_bad_requests_are_refused(self):
        good = {"code": self.xml}
        for bad in ([], {}, {"code": " "}, {"code": 5}, {"code": "hello"}, {"code": "<html/>"},
                    {"code": "A" * 200_001}, {"code": "<PathOfBuilding2>" + os.urandom(250_000).hex()},
                    {"code": '<!DOCTYPE x><PathOfBuilding2/>'}, {**good, "effort": "max"}, {**good, "budget": "free"}, {**good, "min_ehp": -5},
                    {**good, "enemy": "me"}, {**good, "seed": -1}):
            with self.subTest(str(bad)[:60]), self.assertRaises(ValueError):
                improving.Request.parse(bad)

    def test_odd_files_still_get_a_name(self):
        for inside, expected in (("", ("", 1)), ('<Build level="x" mainSocketGroup="7"/>', ("", 1)),
                                 ('<Build level="999"/><Skills><Skill/></Skills>', ("", 100))):
            request = improving.Request.parse({"code": f"<PathOfBuilding2>{inside}</PathOfBuilding2>"})
            self.assertEqual((request.skill, request.level), expected)

    def test_folder(self):
        with tempfile.TemporaryDirectory() as root:
            for code, file in ((self.xml, "build.xml"), (pobcode.encode(self.xml), "code.txt")):
                job = improving.create(Path(root), improving.Request.parse({"code": code, "budget": "high"}))
                self.assertRegex(job, jobs.JOB_ID)
                self.assertEqual((Path(root) / job / file).read_text(encoding="utf-8"), code)
                asked = jobs.read(Path(root), job)["request"]
                usual = json.loads(json.dumps(asdict(jobs.Request("Bolt", 60, budget="high"))))
                self.assertEqual(asked, {"kind": "improve", **usual})

    def test_what_somebody_chose_counts_here_too(self):
        request = improving.Request.parse({"code": self.xml, "price": 3, "focus": "survival", "min_ehp": 31_000, "uniques": False})
        goal = request.goal()
        self.assertEqual((goal.price, goal.weight, goal.min_ehp, goal.uniques), (3.0, 1.0, 31_000, False))


class Jobs(unittest.TestCase):
    """The whole way from the command to the folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "guides"
        self.file = Path(folder.name) / "build.txt"
        self.file.write_text(pobcode.encode(player.saved(player.build())))
        self.backend = player.backend()

    def improve(self, *more, steps=player.better, drift=(1.0, 1.0)):
        """Exit code, what jobs.read() says, and the folder."""
        with player.stand_ins(steps, drift), mock.patch.object(improving, "load", lambda: self.backend), \
                redirect_stdout(StringIO()), redirect_stderr(StringIO()) as self.errors:
            code = program.main(["improve", str(self.file), "--folder", str(self.root), *more])
        made = sorted(self.root.iterdir()) if self.root.is_dir() else []
        return code, jobs.read(self.root, made[-1].name) if made else None, made[-1] if made else None

    def test_everything_the_page_needs(self):
        code, info, folder = self.improve("--effort", "deep")
        self.assertEqual((code, info["state"], info["problems"]), (0, "done", []))
        self.assertIn("improving with effort deep", " ".join(info["log"]))
        self.assertEqual((info["request"]["skill"], info["ascendancy"]), ("Bolt", "Seer"))
        self.assertGreater(info["dps"], info["start_dps"])
        self.assertGreater(info["ehp"], info["start_ehp"])
        start, best = (Build.from_json(jobs.read_json(folder / f"{name}.json")) for name in ("start", "build"))
        self.assertEqual((start, best), (player.build(), player.better(self.backend.data, start)[-1][-1]))
        steps = jobs.read_json(folder / "steps.json")
        self.assertEqual([s["kind"] for s in steps], [k for k, *_ in player.better(self.backend.data, start)])
        for step, following in zip(steps, steps[1:]):
            self.assertEqual(set(step), {"kind", "where", "title", "out", "in", "details", "before", "after"})
            self.assertEqual(step["before"]["resists"], {"fire": 75, "cold": 75, "lightning": 75, "chaos": 0})
            self.assertEqual(step["after"], following["before"])
            self.assertTrue(step["title"] and "\n" not in step["title"])
        self.assertEqual((steps[0]["before"]["dps"], steps[-1]["after"]["dps"]), (info["start_dps"], info["dps"]))
        self.assertEqual(steps[0]["out"], ["Strong I", "Plain E", "Plain F"])
        self.assertEqual(steps[0]["in"], ["Plain B", "Plain C"])
        self.assertIn("nodes", jobs.read_json(folder / "view.json"))
        self.assertNotIn(b"\r", (folder / "guide.md").read_bytes(), "the page reads the guide line by line")

    def test_level_and_skill_come_from_the_real_reading(self):
        text = player.saved(player.build()).replace('level="60"', 'level="7"')
        self.file.write_text(text.replace('nameSpec="Bolt"', 'nameSpec="X"'))
        _, info, _ = self.improve()
        self.assertEqual((info["id"], info["request"]["skill"], info["request"]["level"], info["request"]["kind"]),
                         ("x-7-improved-1", "Bolt", 60, "improve"))

    def test_auras_that_are_off_in_the_game(self):
        """Files from the game list every aura, also those the Spirit is too low for."""
        engine = self.backend.engines[0]
        plain = type(engine).measure
        used = {"spirit": 150}

        def measure(engine, build, goal):
            extra = 40 if any(g.skill == "Doom" for g in build.groups) and used["worse"] else 0
            return replace(plain(engine, build, goal), spirit=100, spirit_used=used["spirit"] + extra)

        with mock.patch.object(type(engine), "measure", measure):
            used["worse"] = False
            _, info, folder = self.improve()
            self.assertEqual(info["problems"], [])
            self.assertGreater(info["start_dps"], 0)
            self.assertIn("50 more Spirit than your character has", (folder / "guide.md").read_text(encoding="utf-8"))
            used["worse"] = True
            _, info, _ = self.improve()
            self.assertIn("reserves 190 Spirit", " ".join(info["problems"]), "no more than before")

    def test_more_curses_than_an_enemy_can_have(self):
        engine = self.backend.engines[0]
        plain, more = type(engine).measure, [0]

        def measure(engine, build, goal):
            return replace(plain(engine, build, goal), curses=3 + more[0] * any(g.skill == "Doom" for g in build.groups), curse_limit=1)

        with mock.patch.object(type(engine), "measure", measure):
            _, info, folder = self.improve()
            self.assertEqual(info["problems"], [])
            self.assertGreater(info["start_dps"], 0)
            self.assertIn("2 more curses than an enemy", (folder / "guide.md").read_text(encoding="utf-8"))
            more[0] = 1
            _, info, _ = self.improve()
            self.assertIn("4 curses", " ".join(info["problems"]), "no more than before")

    def test_nothing_to_improve(self):
        code, info, folder = self.improve(steps=None)
        self.assertEqual((code, info["state"], info["problems"], info["dps"]), (0, "done", [], info["start_dps"]))
        text = (folder / "guide.md").read_text(encoding="utf-8")
        self.assertIn("Nothing. We found no change", text)
        for part in ("new parts cost", "improved", "Before"):
            self.assertNotIn(part, text)
        self.assertEqual(jobs.read_json(folder / "steps.json"), [])

    def test_the_page_can_draw_the_build_later(self):
        for steps in (player.better, None):
            self.backend.picture = mock.Mock(side_effect=RuntimeError("no pen"))
            code, info, folder = self.improve(steps=steps)
            self.assertEqual((code, info["state"], (folder / "view.json").exists()), (0, "done", False))
            wanted = self.backend.export(Build.from_json(jobs.read_json(folder / "build.json")), Goal())
            self.assertEqual(jobs.view(folder, lambda code: code), wanted)

    def test_a_copy_that_does_not_fit_is_noticed(self):
        for drift, noticed, written in (((1.0, 1.0), False, False), ((0.985, 1.0), False, True),
                                        ((1.0, 0.97), True, True), ((float("nan"), 1.0), True, True)):
            _, info, folder = self.improve(drift=drift)
            self.assertEqual((bool(info["notice"]), info["problems"]), (noticed, []), drift)
            text = (folder / "guide.md").read_text(encoding="utf-8")
            self.assertEqual("ur copy of your build" in text, written, drift)

    def test_broken_rules_are_reported(self):
        def cheat(_, build):
            return [("item", "Belt", build.with_item("Belt", Item("Sash", affixes=(Affix("Life4"),))))]

        _, info, folder = self.improve(steps=cheat)
        self.assertEqual(info["problems"], ["Belt: best tier affix"])
        self.assertIn("Do not use the improved build", (folder / "guide.md").read_text(encoding="utf-8"))

    def test_lost_resistance_is_a_problem_but_not_an_old_gap(self):
        bare = {s: None for s in ("Body Armour", "Gloves", "Helmet")}
        for gone, expected in ((bare, 3), ({}, 0)):
            def steps(_, build, gone=gone):
                for slot in gone:
                    build = build.with_item(slot, None)
                return [("item", "", build.with_main(replace(build.main, level=20)))]

            _, info, _ = self.improve(steps=steps)
            self.assertEqual(len([p for p in info["problems"] if "resistance falls" in p]), expected, info["problems"])

    def test_attributes_that_go_missing_are_a_problem(self):
        """Path of Building counts items and gems in full that the character cannot use."""
        def verdict(missing):
            return judge(Facts((Source("hit", 100),), ehp=100, max_hits=(100,), missing_attributes=missing), Goal())

        for before, after, words in ((0, 12, "12 attribute points are missing instead of 0"), (12, 12, ""), (30, 12, "")):
            self.assertEqual(" ".join(improving._worse(verdict(before), verdict(after), Goal()))[:len(words) or None], words)

    def test_a_code_that_gives_other_numbers_is_reported(self):
        engine = self.backend.engines[0]
        self.backend.reimport = lambda code, goal, skill: engine.measure(player.build(), goal)
        _, info, _ = self.improve()
        self.assertTrue(any("import code gives" in p for p in info["problems"]), info["problems"])

    def test_stopped_early(self):
        make = improving.create

        def stopped(root, request):
            job = make(root, request)
            (root / job / "stop").touch()
            return job

        with mock.patch.object(improving, "create", stopped):
            _, info, folder = self.improve()
        self.assertEqual(info["state"], "stopped")
        self.assertIn("stopped early", (folder / "guide.md").read_text(encoding="utf-8"))

    def test_a_build_that_cannot_be_read(self):
        self.file.write_text('<PathOfBuilding2><Build level="60"/></PathOfBuilding2>')
        code, info, _ = self.improve()
        self.assertEqual((code, info["state"], info["error"]), (1, "failed", "this build has no main skill"))
        self.assertIn("no main skill", self.errors.getvalue())

    def test_a_file_that_is_no_build(self):
        for content in (b"hello", b"\xff\xfe\x00", b""):
            self.file.write_bytes(content)
            code, _, folder = self.improve()
            self.assertEqual((code, folder), (1, None))
            self.assertTrue(self.errors.getvalue().strip())
            self.assertNotIn("Traceback", self.errors.getvalue())

    def test_work_runs_both_kinds(self):
        small = Effort(60, 60, 150, 1)
        wanted = (jobs.create(self.root, jobs.Request("Bolt", 60, ("Seer",), "quick")),
                  improving.create(self.root, improving.Request.parse({"code": self.file.read_text()})))
        for job, headline in zip(wanted, ("# Bolt: Seer", "# Your Bolt build, improved: Seer")):
            with player.stand_ins(), mock.patch.object(improving, "load", lambda: self.backend), \
                    mock.patch.object(jobs, "load", lambda: world.backend(1)), \
                    mock.patch.object(Effort, "named", lambda name: small), redirect_stdout(StringIO()):
                self.assertEqual(program.main(["work", str(self.root / job)]), 0)
            self.assertIn(headline, (self.root / job / "guide.md").read_text(encoding="utf-8"))


class Written(unittest.TestCase):
    def setUp(self):
        self.data, self.own, self.goal = player.data(), player.build(), Goal(budget="medium")
        self.engine = player.Engine(self.data)

    def state(self, build):
        return State(build, judge(self.engine.measure(build, self.goal), self.goal))

    def result(self, *steps):
        """steps: (kind, where, build)"""
        done, state = Improvement(self.state(self.own)), self.state(self.own)
        for kind, where, build in steps:
            after = self.state(build)
            done.steps.append(Step(kind, where, state, after))
            state = after
        return done

    def text(self, *steps, **more):
        return guide.write_improvement(self.data, self.goal, self.result(*steps), **more)

    def test_a_file_without_numbers_shows_none(self):
        """Our own import codes carry next to no damage until Path of Building has opened them."""
        self.assertIn("shows other numbers:**", self.text(shown={"TotalDPS": 0.3}))

    def test_the_steps_in_plain_words(self):
        text = self.text(*player.better(self.data, self.own), code="eNabc", shown={"CombinedDPS": 5e6, "FullDPS": 0.0})
        for line in (
            "**1. Bolt: replace Strong I, Plain E and Plain F by Plain B and Plain C**",
            "**2. Helmet: wear a rare Cap instead of your Grim Shell**",
            "- Look for Life 100; Mana 140; Fire 35; Cold 35; Light 35; Rune: Mind",
            "**3. Buffs: use Doom instead of Hex with Plain A**",
            "**4. Weapon 1: socket Iron**",
            "**5. Amulet: replace Dull by Honed**",
            "- Spend 1 point: a jewel socket",
            "**7. Jewel socket near Notable 5: put in a rare Gem**",
            "**8. Ascendancy: choose Ice instead of Fire on Seer 2**",
            "| Anoint Honed | 3.0 divine |", "eNabc",
        ):
            self.assertIn(line, text.split("\n"))
        self.assertIn("(5M DPS)", text)
        self.assertNotIn("Do not", text)
        self.assertNotIn("does not match", text)
        self.assertNotIn("| Rich Belt |", text, "the player has it already")

    def test_passives_that_go_and_come(self):
        nodes = self.data.tree.nodes
        gone = {203, 204, 205}
        free = self.data.tree.connect(1, [208])
        new = self.own.with_nodes(self.own.nodes - gone | free).with_choice("attributes", 104, "Strength")
        change, = guide.changes(self.data, self.own, new)
        self.assertEqual(change.title, f"Passives: take {nodes[208].name} instead of {nodes[205].name}")
        self.assertEqual(change.sentences, (f"Take back 3 points: {nodes[205].name} and 2 small passives",
                                            f"Spend 3 points: {nodes[208].name} and 2 small passives"))
        self.assertEqual(change.details, ("Choose Strength instead of nothing on 1 attribute passive",))
        step, = guide.steps_json(self.data, self.result(("tree", "", new)))
        self.assertEqual(step["details"], list(change.details))
        self.assertEqual(step["title"], change.title)
        # as many points as before are moved, and small passives alone have no names
        swap = self.own.with_nodes(self.own.nodes - {203, 204, 205, 209, 210, 211} | free | {212, 213, 214})
        self.assertRegex(guide.changes(self.data, self.own, swap)[0].title,
                         r"^Passives: take Notable \d and Notable \d instead of Notable \d and Notable \d$")
        small = self.own.with_nodes(self.own.nodes - {203, 204, 205} | {206})
        self.assertEqual(guide.changes(self.data, self.own, small)[0].title,
                         f"Passives: give back {nodes[205].name} for 1 small passive")
        self.assertIn(f"- {change.details[0]}\n", self.text(("tree", "", new)))

    def test_no_difference_is_left_out(self):
        b, main = self.own, self.own.main
        staff = b.item("Weapon 1")
        other = {
            "nothing worn": b.with_item("Belt", None), "new item": b.with_item("Weapon 2", Item("Orb")),
            "same base": b.with_item("Belt", Item("Sash")), "runes": b.with_item("Weapon 1", replace(staff, runes=())),
            "anoint gone": b.with_item("Amulet", replace(b.item("Amulet"), anoint="")),
            "level": b.with_main(replace(main, level=20)), "part": b.with_main(replace(main, part=2)),
            "count": b.with_main(replace(main, count=2)), "monster": b.with_main(replace(main, monster="Bear")),
            "exact": b.with_main(replace(main, exact=False)), "skill": b.with_main(replace(main, skill="Smash")),
            "buff gone": b.with_buffs(b.buffs[1:]), "one of two": b.with_buffs(b.buffs[:-1]),
            "buff added": b.with_buffs((*b.buffs, Group("Doom", role="buff"))),
            "supports of a buff": b.with_group(2, replace(b.groups[2], supports=())),
            "passive gone": b.with_nodes(b.nodes - {131}), "unknown passive": b.with_nodes(b.nodes | {99999}),
            "option": b.with_choice("options", 406, "Ice"), "attribute": b.with_choice("attributes", 104, "Dexterity"),
            "jewel": b.with_jewel(302, Item("Gem")),
        }
        for name, build in other.items():
            with self.subTest(name):
                for old, new in ((b, build), (build, b)):
                    found = guide.changes(self.data, old, new)
                    self.assertEqual(len(found), 1, found)
                    self.assertTrue(found[0].title)
        self.assertEqual(guide.changes(self.data, b, b), [])

    def test_what_changed_on_the_side_is_named(self):
        new = self.own.with_item("Weapon 1", Item("Ash Wand", affixes=(Affix("Inc3"),))).with_item("Belt", None)
        step = "item", "Weapon 1", new.with_main(self.own.main.with_supports(("Plain A",)))
        text = self.text(step)
        for line in ("**1. Weapon 1: wear a rare Ash Wand instead of your Storm Song; "
                     "Belt: take off your Rich Belt, nothing takes its place, with 1 more change**",
                     "- Look for Inc 50", "- Bolt: take out Strong I, Strong II, Plain E and Plain F"):
            self.assertIn(line, text.split("\n"))
        self.assertEqual(guide.steps_json(self.data, self.result(step))[0]["details"],
                         ["Bolt: take out Strong I, Strong II, Plain E and Plain F"])

    def test_a_big_step_has_a_short_title(self):
        nodes, gem = self.data.tree.nodes, player.own("Odd Gem", "Gem")
        self.own = self.own.with_nodes(self.own.nodes - {131} | self.data.tree.connect(1, [302])).with_jewel(302, gem)
        nodes[139] = replace(nodes[139], kind="socket")
        ring = {n for n in range(100, 140)}
        gone = {n for n in self.own.nodes if 200 <= n < 300}
        come = {n for n in nodes if 200 <= n < 300} - gone
        new = self.own.with_nodes(self.own.nodes - gone - {302} | come | ring).with_jewel(139, gem)
        step, = guide.steps_json(self.data, self.result(("tree", "", new)))
        self.assertRegex(step["title"], r"^Passives: put \d+ points into (Notable \d+, ){2}Notable \d+ and \d+ more$")
        self.assertIn("Move your Odd Gem from the jewel socket near Notable 5 to the one near Notable 0",
                      step["details"])
        self.assertTrue(set(step["in"]) > {nodes[n].name for n in come if nodes[n].kind == "notable"})
        # without the move the jewel is new, and a socket alone is there for its jewel
        socket = self.data.tree.connect(1, [302])
        self.own = self.own.with_nodes(self.own.nodes - {302})
        new = self.own.with_nodes(self.own.nodes | socket).with_jewel(302, gem)
        step, = guide.steps_json(self.data, self.result(("tree", "", new)))
        self.assertEqual(step["title"], "Jewel socket near Notable 5: put in your Odd Gem")
        self.assertEqual((step["details"], step["in"]), ([], ["Odd Gem (your own)", "a jewel socket"]))

    def test_titles_of_supports_stay_short_too(self):
        new = self.own.with_main(self.own.main.with_supports(("Plain B", "Plain C", "Plain D", "Spark", "Tinder")))
        text = self.text(("supports", "Bolt", new))
        self.assertIn("by Plain B, Plain C, Plain D and 2 more**", text)
        self.assertIn("by Plain B, Plain C, Plain D, Spark and Tinder\n", text)

    def test_what_a_costly_step_is_for(self):
        wand = Item("Ash Wand", affixes=(Affix("Life3"),))
        for new, expected in (
            (self.own.with_item("Helmet", None).with_item("Weapon 1", wand), "- Costs damage and effective HP."),
            (self.own.with_main(self.own.main.with_supports(())).with_item("Helmet", Item("Cap", affixes=(
                Affix("Life3"), Affix("Mana3")))), "- Costs damage, but brings effective HP from 12.7k to 13.5k."),
        ):
            self.assertIn(expected, self.text(("item", "", new)))
        self.assertNotIn("Costs", self.text(*player.better(self.data, self.own)))

    def test_a_build_that_was_not_allowed(self):
        a, b = self.state(self.own), self.state(self.own)
        a = State(a.build, replace(a.verdict, problems=("two curses",)))
        self.assertIn("Repairs this: two curses.", guide._gain(a, b, self.goal))

    def test_what_we_could_not_measure(self):
        nodes, ring = self.data.tree.nodes, self.own.item("Ring 1")
        dull = player.own("Odd Sash", "Sash", rarity="UNIQUE", unique="Odd Sash")
        nodes[205] = replace(nodes[205], stats=("Does nothing", "Really"))
        world.EFFECTS[205] = {}
        self.own = self.own.with_item("Belt", dull)
        without = self.own.with_nodes(self.own.nodes - {205, 211})
        steps = [("tree", "", without), ("item", "Belt", without.with_item("Belt", None)),
                 ("item", "Ring 1", without.with_item("Belt", None).with_item("Ring 1", None))]
        result = self.result(*steps)
        evaluate = Evaluator([self.engine], self.goal)
        found = guide.unmeasured(self.data, evaluate, self.own, result)
        self.assertEqual(found, [
            (f"We could not measure {nodes[205].name} (Does nothing; Really). Keep it if you rely on it",),
            ("We could not measure your Odd Sash. Keep it if you rely on it",), ()], (nodes[211].name, ring.title))
        self.assertEqual(guide.steps_json(self.data, result, found)[1]["details"], list(found[1]))
        self.assertIn(f"- {found[0][0]}.\n", self.text(*steps, unseen=found))
        # what comes back in the end is not lost
        result = self.result(*steps, ("tree", "", self.own))
        self.assertEqual(guide.unmeasured(self.data, evaluate, self.own, result), [()] * 4)

    def test_warnings(self):
        text = self.text(notes=("Two\nlines.",), drift=(0.93, 1.02))
        self.assertIn("- Two lines.", text)
        self.assertIn("93% of the DPS and 102% of the effective HP", text)
        self.assertNotIn("does not match", self.text(drift=(1.004, 0.996)))
        for drift in ((0.0, 1.0), (float("inf"), 1.0), (float("nan"), 1.0)):
            self.assertIn("could not compare", self.text(drift=drift))
        self.goal = replace(self.goal, min_ehp=10 ** 9)
        self.assertIn("**Still below our minimum:**", self.text())
        self.assertNotIn("Below our minimum", self.text())

    def test_repaired_resistances_are_the_reason_for_a_step(self):
        self.own = self.own.with_item("Body Armour", None).with_item("Gloves", None)
        better = self.own.with_item("Belt", Item("Sash", affixes=tuple(Affix(m) for m in ("Fire2", "Cold2"))))
        self.assertIn("brings fire resistance from", self.text(("item", "Belt", better)))
        worse, self.own = self.own, better
        self.assertIn("Gets worse: fire resistance from", self.text(("item", "Belt", worse)))

    def test_names_of_strangers_are_only_names(self):
        for name, expected in (("Grim|Shell**`x`<b>", "GrimShellxb"), ("Größe O'Neill", "Größe O'Neill"),
                               ("x" * 500, "x" * 60)):
            self.assertEqual(guide.own_name(player.own(name, "Cap")), expected)
        self.assertEqual(guide.own_name(Item("Cap", raw="Rarity: RARE")), "Cap")
        self.assertEqual(guide.own_name(player.own("Build Finder", "Cap")), "Cap", "one of our own builds, improved again")

    def test_without_prices(self):
        self.data = replace(self.data, prices_from="")
        self.assertNotIn("new parts cost", self.text(*player.better(self.data, self.own)))


if __name__ == "__main__":
    unittest.main()
