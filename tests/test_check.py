"""The independent rule check has to catch every kind of manipulated build."""
import unittest
from dataclasses import replace

from buildfinder import guide, jobs
from buildfinder.check import check
from buildfinder.gamedata import limits
from buildfinder.evaluator import Evaluator
from buildfinder.model import Affix, Goal, Group, Item
from buildfinder.search.core import State
from buildfinder.search.finder import Effort, Finder, Result

from . import player, world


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
        self.data.skills["Bolt"] = replace(self.data.skills["Bolt"], granted_by=("Twin Band",))
        self.assertTrue(any("Twin Band" in p for p in check(self.data, self.build)))

    def test_budget_and_ban_list(self):
        for goal in (Goal(budget="medium"), Goal(budget="none"), Goal(banned=frozenset({"Rich Belt"}))):
            self.assertNotEqual(check(self.data, self.build, goal), [])

    def test_own_limits_replace_the_budget(self):
        """The search asks gamedata, the check has its own copy. Both have to mean the same."""
        belt = self.data.uniques["Rich Belt"]
        goals = [Goal(budget=b, price=p, good=g, uniques=u, listed=l) for b in ("any", "cheap", "high", "none") for p in (None, 0.0, belt.price, 5000.0)
                 for g in (None, 0, 5) for u in (True, False) for l in (True, False)]
        for goal in goals:
            for listings in (10, 5000):
                self.data.uniques["Rich Belt"] = replace(belt, listings=listings)
                offered = any(i.unique == "Rich Belt" for i in self.data.uniques_for("Belt", self.build, goal))
                found = [p for p in check(self.data, self.build, goal) if "Rich Belt" in p]
                with self.subTest(goal=goal, listings=listings):
                    self.assertEqual(offered, not found, found)
            ring = self.build.item("Ring 1")
            count = sum(self.data.is_good(ring.base, self.data.mods[a.mod]) for a in ring.affixes)
            most = limits(goal).good if limits(goal) else 99
            self.assertEqual(any("of a good tier" in p and "Ring 1" in p for p in check(self.data, self.build, goal)), count > most)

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


class PlayersBuild(unittest.TestCase):
    """An improved build may keep what the player has. What is new gets no extra rights."""

    def setUp(self):
        self.data = player.data()
        self.own = player.build()
        self.goal = Goal(budget="medium")

    def check(self, build):
        return check(self.data, build, self.goal, self.own)

    def test_what_the_player_has_is_allowed_only_for_the_player(self):
        self.assertEqual(self.check(self.own), [])
        found = " ".join(check(self.data, self.own, self.goal))
        for word in ("Raise Thing is not", "impossible gem level", "refuses", "Strong", "Amulet", "Charm 1", "2 times"):
            self.assertIn(word, found)

    def test_legal_steps_pass(self):
        for kind, _, build in player.better(self.data, self.own):
            with self.subTest(kind):
                self.assertEqual(self.check(build), [])

    def test_more_passives_than_we_know_of(self):
        many = {n for n in self.data.tree.nodes if 100 <= n < 260}
        self.own = self.own.with_nodes(self.own.nodes | many | {401, 402, 403, 404, 405, 407})
        self.assertEqual(self.check(self.own), [])
        found = self.check(self.own.with_nodes(self.own.nodes | {302}))
        self.assertTrue(any("passive points" in p for p in found), found)

    def test_a_character_without_ascendancy(self):
        nodes = {n for n in self.own.nodes if n < 400}
        self.own = replace(self.own.with_nodes(nodes), ascendancy="")
        self.assertEqual(self.check(self.own), [])
        self.assertTrue(self.check(self.own.with_nodes(nodes | {400, 401})))

    def test_loose_passives_need_the_jewel_that_allows_them(self):
        gem = player.own("Odd Gem", "Gem", rarity="UNIQUE", unique="Odd Gem")
        self.own = self.own.with_nodes(self.own.nodes | self.data.tree.connect(1, [302])).with_jewel(302, gem)
        self.assertEqual(self.check(self.own), [])
        self.assertIn("passive tree is not connected", self.check(self.own.with_jewel(302, Item("Gem"))))

    def test_every_manipulation_is_caught(self):
        b, main, ring, staff = self.own, self.own.main, self.own.item("Ring 1"), self.own.item("Weapon 1")
        kept = b.groups[1:]
        hoop = player.own("Hoop", "Band", "Life4")
        cheats = {
            "made item says it is own": b.with_item("Ring 1", hoop),
            "own item with another text": b.with_item("Ring 1", replace(ring, raw=ring.raw + "\nMod: Life4")),
            "own item with affixes on top": b.with_item("Ring 1", replace(ring, affixes=(Affix("Life3"),))),
            "own item worn twice": b.with_item("Body Armour", None).with_item("Boots", b.item("Gloves")),
            "own item elsewhere": b.with_item("Boots", None).with_item("Belt", b.item("Boots")),
            "own charm gone": b.with_item("Charm 1", None),
            "own charm changed": b.with_item("Charm 1", replace(b.item("Charm 1"), runes=("Iron",))),
            "a second charm": b.with_item("Charm 2", b.item("Charm 1")),
            "more runes than sockets": b.with_item("Weapon 1", replace(staff, runes=("Iron",) * 4)),
            "unknown rune": b.with_item("Weapon 1", replace(staff, runes=("Iron", "Mind"))),
            "rune on an unknown base": b.with_item("Helmet", replace(b.item("Helmet"), runes=("Old Rune", "Iron"))),
            "unknown anoint": b.with_item("Amulet", replace(b.item("Amulet"), anoint="Thing")),
            "anoint on a ring": b.with_item("Ring 1", replace(ring, anoint="Honed")),
            "kept group gone": b.with_buffs(g for g in kept if g.role != "kept"),
            "one of two kept groups gone": b.with_buffs(kept[:-1]),
            "kept group changed": b.with_buffs((*kept[:-1], replace(kept[-1], count=9))),
            "kept group with another text": b.with_buffs((*kept[:-1], replace(kept[-1], raw="<Skill/>"))),
            "new group says it is kept": b.with_buffs((*kept, Group("Doom", role="kept"))),
            "new group with a text": b.with_buffs((*kept, Group("Doom", role="buff", raw="<Skill/>"))),
            "other class": replace(b, character="Fighter", ascendancy="Brute"),
            "other ascendancy": replace(b, ascendancy="Hexer"),
            "higher level": replace(b, level=61),
            "other main skill": b.with_main(replace(main, skill="Smash")),
            "other minion": b.with_main(replace(main, monster="Bear")),
            "higher gem level": b.with_main(replace(main, level=24)),
            "higher quality": b.with_main(replace(main, quality=24)),
            "new buff with a high level": b.with_buffs((*kept, Group("Doom", role="buff", level=21, exact=True))),
            "part that never hits": b.with_main(replace(main, part=2)),
            "six supports": b.with_main(main.with_supports((*main.supports, "Plain B"))),
            "new support that cannot be used": b.with_group(2, replace(b.groups[2], supports=("Plain A", "Plain B"))),
            "one of a kind twice": b.with_main(main.with_supports(("Lonely Star",))).with_group(
                2, replace(b.groups[2], supports=("Lonely Star",))),
            "one more hanging loose": b.with_nodes(b.nodes | {132}),
            "other ascendancy's passive": b.with_nodes(b.nodes | {421}),
            "unknown passive": b.with_nodes(b.nodes | {99999}),
            "choice taken out": b.with_choice("options", 406, None),
            "jewel in the air": b.with_jewel(302, Item("Gem")),
            "weapon of another kind": b.with_item("Weapon 1", Item("Club")),
            "offhand beside a staff": b.with_item("Weapon 2", Item("Orb")),
            "best tier on a new item": b.with_item("Ring 1", Item("Band", affixes=(Affix("Life4"),))),
            "dear unique": b.with_item("Belt", Item("Sash", "UNIQUE", "Rich Belt")),
            "third of a unique with limit": b.with_item("Ring 1", Item("Band", "UNIQUE", "Twin Band", choices=("a",)))
            .with_item("Ring 2", Item("Band", "UNIQUE", "Twin Band", choices=("b",))).with_item("Belt", ring),
        }
        for name, cheat in cheats.items():
            with self.subTest(name):
                self.assertNotEqual(self.check(cheat), [])

    def test_new_support_that_an_old_one_refuses(self):
        self.own = self.own.with_main(self.own.main.with_supports(("Plain F",)))
        found = self.check(self.own.with_main(self.own.main.with_supports(("Plain F", "Plain E"))))
        self.assertEqual(found, ["Plain E refuses a skill with Plain F"])

    def test_things_the_game_data_lacks(self):
        helmet = self.own.item("Helmet")
        self.own = self.own.with_buffs((*self.own.buffs, Group("Odd Song", ("Odd Support",), "buff")))
        self.own = self.own.with_nodes(self.own.nodes | {99999})
        del self.data.bases["Odd Cap"], self.data.uniques["Rich Belt"]
        self.assertEqual(self.check(self.own), [])
        self.assertEqual(self.check(self.own.with_item("Helmet", replace(helmet, runes=()))),
                         ["Helmet: unknown base Odd Cap"])

    def test_skill_of_an_own_unique_goes_with_it(self):
        self.data.skills["Raise Thing"] = replace(self.data.skills["Raise Thing"], granted_by=("Rich Belt",))
        self.assertEqual(self.check(self.own), [])
        self.assertTrue(any("not worn" in p for p in self.check(self.own.with_item("Belt", None))))

    def test_an_offhand_that_only_a_keystone_allows(self):
        self.own = self.own.with_item("Weapon 2", player.own("Ball", "Orb"))
        self.assertEqual(self.check(self.own), [])
        self.assertTrue(self.check(self.own.with_nodes(self.own.nodes - {300})))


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
        for name, text in (("ascended", [{"from": "No Mercy", "says": "34% more Damage"}]), ("triggers", [{"name": "Hollow Focus", "dps": 8100}])):
            result.best.verdict.facts.extra[name] = text
        told = guide.write(data, evaluate, result)
        self.assertIn("No Mercy: 34% more Damage", told)
        self.assertIn("Hollow Focus: 8.1k DPS", told)
        self.assertIn("Do not use", guide.write(data, evaluate, result, problems=["broken"]))
        self.assertNotIn("Below our minimum", text)
        evaluate.goal = replace(evaluate.goal, min_ehp=10 ** 9)
        self.assertIn("Below our minimum", guide.write(data, evaluate, result))

    def test_own_items_and_unknown_gems_are_no_problem(self):
        data, own = player.data(), player.build()
        evaluate = Evaluator([player.Engine(data)], Goal())
        state = State(own, evaluate(own))
        text = guide.write(data, evaluate, Result(state), rows=guide.ablation(data, evaluate, own))
        self.assertIn("**Grim Shell** (your own Odd Cap). Rune: Old Rune", text)
        self.assertNotIn("Rich Belt | 300", text, "the player has it already")
        self.assertEqual(guide.costs(data, own), [])
        self.assertEqual(guide.costs(data, player.better(data, own)[-1][-1], own),
                         [("Anoint Honed", 3.0), ("Iron", 0.0), ("Mind", 0.0)])

    def test_what_costs_next_to_nothing(self):
        self.assertEqual([guide.about(p) for p in (0.0, 0.05, 3, 250)],
                         ["under 0.1 divine", "under 0.1 divine", "about 3.0 divine", "about 250 divine"])
        data = player.data()
        evaluate = Evaluator([player.Engine(data)], Goal())
        build = world.fit_by_hand().with_item("Belt", None)
        self.assertIn("Together they cost under 0.1 divine.",
                      guide.write(data, evaluate, Result(State(build, evaluate(build)))))

    def test_short_numbers(self):
        self.assertEqual([guide.short(v) for v in (950, 31_600, 3_430_000)], ["950", "31.6k", "3.43M"])


if __name__ == "__main__":
    unittest.main()
