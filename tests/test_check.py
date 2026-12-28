"""The independent rule check has to catch every kind of manipulated build."""
import unittest
from dataclasses import replace

from buildfinder import guide, jobs
from buildfinder.check import check
from buildfinder.evaluator import Evaluator
from buildfinder.model import Affix, Goal, Group, Item
from buildfinder.search.core import State
from buildfinder.search.finder import Effort, Finder

from . import world


class RuleCheck(unittest.TestCase):
    def setUp(self):
        self.data = world.make_data()
        self.build = world.fit_by_hand()

    def test_the_honest_build_passes(self):
        self.assertEqual(check(self.data, self.build, Goal()), [])

    def test_every_manipulation_is_caught(self):
        b, main = self.build, self.build.main
        ring = b.item("Ring 1")
        cheats = {
            "too many passives": b.with_nodes(b.nodes | {n for n in self.data.tree.nodes if 100 <= n < 260}),
            "hole in the tree": b.with_nodes(b.nodes - {100}),
            "foreign ascendancy": b.with_nodes(b.nodes | {441, 442}),
            "wrong class": replace(b, character="Fighter"),
            "other start": b.with_nodes(b.nodes | {2}),
            "too many ascendancy points": b.with_nodes(b.nodes | {401, 402, 403, 404, 405, 407}),
            "impossible option": replace(b, options=((406, "Thunder"),)),
            "choice left open": replace(b, options=()),
            "six supports": b.with_main(main.with_supports(main.supports + ("Plain D",))),
            "foreign support": b.with_main(Group("Smash", ("Chill Focus",))),
            "two of a family": b.with_main(main.with_supports(("Strong I", "Strong II"))),
            "supports that refuse each other": b.with_main(main.with_supports(("Plain E", "Plain F"))),
            "gem level 30": b.with_main(replace(main, level=30)),
            "same buff twice": b.with_buffs((Group("Doom", role="buff"),) * 2),
            "one of a kind twice": b.with_main(main.with_supports(("Lonely Star",))).with_buffs(
                (Group("Bolt", ("Lonely Star",), "setup"),)),
            "affix twice": b.with_item("Ring 1", replace(ring, affixes=(Affix("Life3"), Affix("Life2")))),
            "four prefixes": b.with_item("Ring 1", replace(ring, affixes=tuple(
                Affix(m) for m in ("Life3", "Mana3", "Inc3", "Flat2")))),
            "perfect roll": b.with_item("Ring 1", replace(ring, affixes=(Affix("Life3", 1.0),))),
            "best tier": b.with_item("Ring 1", replace(ring, affixes=(Affix("Life4"),))),
            "affix from elsewhere": b.with_item("Ring 1", replace(ring, affixes=(Affix("Crit2"),))),
            "level 95 ring": b.with_item("Ring 1", Item("Late Band")),
            "belt on the head": b.with_item("Helmet", Item("Sash")),
            "three runes": b.with_item("Weapon 1", replace(b.item("Weapon 1"), runes=("Iron",) * 3)),
            "same unique twice": b.with_item("Ring 1", Item("Band", "UNIQUE", "Twin Band")).with_item(
                "Ring 2", Item("Band", "UNIQUE", "Twin Band")),
            "invented unique": b.with_item("Belt", Item("Sash", "UNIQUE", "Godbelt")),
            "affix on a unique": b.with_item("Belt", replace(b.item("Belt"), affixes=(Affix("Life3"),))),
            "offhand beside a staff": b.with_item("Weapon 2", Item("Orb")),
            "wrong weapon": b.with_item("Weapon 1", Item("Club")),
            "no weapon": b.with_item("Weapon 1", None),
            "jewel in the air": b.with_jewel(302, Item("Gem")),
        }
        for name, cheat in cheats.items():
            with self.subTest(name):
                self.assertNotEqual(check(self.data, cheat, Goal()), [])

    def test_skill_from_an_item_needs_the_item(self):
        self.data.skills["Bolt"] = replace(self.data.skills["Bolt"], granted_by="Twin Band")
        self.assertTrue(any("Twin Band" in p for p in check(self.data, self.build)))

    def test_budget_and_ban_list(self):
        for goal in (Goal(budget="medium"), Goal(budget="none"), Goal(banned=frozenset({"Rich Belt"}))):
            self.assertNotEqual(check(self.data, self.build, goal), [])

    def test_too_expensive_runes_and_supports(self):
        plain = self.build.with_item("Belt", None).with_item("Amulet", None)
        plain = plain.with_main(plain.main.with_supports(("Lonely Star",)))
        medium = Goal(budget="medium")
        self.assertFalse(any("expensive" in p for p in check(self.data, plain, medium)))
        for price in (11.0, None):
            data = replace(self.data, rune_prices={"Iron": price, "Mind": 0.0}, supports=self.data.supports | {
                "Lonely Star": replace(self.data.supports["Lonely Star"], price=price)})
            found = check(data, plain, medium)
            self.assertTrue(any("Iron is too" in p for p in found) and any("Star is too" in p for p in found), found)
            self.assertFalse(any("expensive" in p for p in check(data, plain, Goal())))

    def test_items_nobody_can_get(self):
        ring = self.build.item("Ring 1")
        four = self.build.with_item("Ring 1", replace(ring, affixes=tuple(
            Affix(m) for m in ("Life3", "Mana3", "Fire3", "Cold3"))))
        for budget, bad in (("cheap", True), ("medium", True), ("high", True), ("any", False)):
            found = check(self.data, four, Goal(budget=budget))
            self.assertEqual(any("Ring 1: 4 affixes of a good tier" in p for p in found), bad, found)
        pool = tuple(f"P{i}" for i in range(40))
        free = replace(self.data.uniques["Twin Band"], choices=(), slots=3, pool=pool)
        for listings, choices, bad in ((49, ("P1",), True), (None, ("P1",), True), (2000, ("P1",), False),
                                       (2000, ("P1", "P2"), True), (9000, ("P1", "P2"), False)):
            self.data.uniques["Twin Band"] = replace(free, listings=listings)
            build = self.build.with_item("Ring 1", Item("Band", "UNIQUE", "Twin Band", choices=choices))
            found = check(self.data, build, Goal(budget="medium"))
            self.assertEqual(any("hardly anyone" in p for p in found), bad, (listings, choices, found))
        self.data.anoints = ("Honed", "Dull")
        self.data.anoint_prices.update(Honed=10.5, Dull=0.1)
        for anoint, bad in (("Honed", True), ("Dull", False)):
            amulet = Item("Pendant", anoint=anoint)
            found = check(self.data, self.build.with_item("Amulet", amulet), Goal(budget="medium"))
            self.assertEqual(any("anoint" in p for p in found), bad, found)

    def test_different_runes_can_share_one_limit(self):
        self.assertFalse(any("of these runes" in p for p in check(self.data, self.build)))
        self.data.rune_limits.update(Iron=("one of these", 1), Mind=("one of these", 1))
        self.assertTrue(any("of these runes" in p for p in check(self.data, self.build)))

    def test_search_results_are_always_legal(self):
        for skill, seed, goal in (("Bolt", 1, Goal()), ("Smash", 2, Goal()),
                                  ("Bolt", 3, Goal(budget="cheap"))):
            evaluate = Evaluator([world.ToyEngine(self.data)], goal)
            result = Finder(self.data, evaluate, skill, 60, effort=Effort(150, 150, 800, 1), seed=seed).run()
            for arm in result.finals:
                with self.subTest(arm.name, skill=skill):
                    self.assertEqual(check(self.data, arm.state.build, goal), [])


class Guide(unittest.TestCase):
    def test_guide_names_prices_and_cheaper_things(self):
        data = world.make_data()
        engine = world.ToyEngine(data)
        evaluate = Evaluator([engine], Goal())
        result = Finder(data, evaluate, "Bolt", 60, effort=Effort(100, 100, 300, 1)).run()
        build = result.best.build.with_item("Belt", Item("Sash", "UNIQUE", "Rich Belt"))
        result.best = State(build, evaluate(build))
        instead = jobs.cheaper(data, evaluate, result.best)
        swapped = {where: state.build for where, state in instead}
        self.assertIn("Belt", swapped)
        self.assertNotIn("Rich Belt", {i.unique for _, i in swapped["Belt"].all_items()})
        self.assertEqual(swapped["Belt"].with_item("Belt", None), build.with_item("Belt", None))
        for where, swap in swapped.items():
            new = swap.item(where)
            self.assertTrue(new.unique == "" or data.uniques[new.unique].price <= 1, new)
        text = guide.write(data, evaluate, result, instead=instead)
        for part in ("| Rich Belt | 300 divine |", "Toy League, 2026-01-01", "### Cheaper alternatives"):
            self.assertIn(part, text)
        self.assertEqual(jobs.cheaper(replace(data, prices_from=""), evaluate, result.best), [])
        self.assertNotIn("What it costs", guide.write(replace(data, prices_from=""), evaluate, result))

    def test_guide_names_everything_and_warns(self):
        data = world.make_data()
        evaluate = Evaluator([world.ToyEngine(data)], Goal())
        result = Finder(data, evaluate, "Bolt", 60, effort=Effort(100, 100, 300, 1)).run()
        rows = guide.ablation(data, evaluate, result.best.build)
        self.assertTrue(rows)
        text = guide.write(data, evaluate, result, code="eNabc", rows=rows)
        for _, item in result.best.build.all_items():
            self.assertIn(item.title, text)
        for name in result.best.build.supports():
            self.assertIn(name, text)
        self.assertIn("eNabc", text)
        self.assertNotIn("Do not use", text)
        self.assertIn("Do not use", guide.write(data, evaluate, result, problems=["broken"]))
        self.assertNotIn("Below our minimum", text)
        evaluate.goal = replace(evaluate.goal, min_ehp=10 ** 9)
        self.assertIn("Below our minimum", guide.write(data, evaluate, result))

    def test_short_numbers(self):
        self.assertEqual([guide.short(v) for v in (950, 31_600, 3_430_000)], ["950", "31.6k", "3.43M"])


if __name__ == "__main__":
    unittest.main()
