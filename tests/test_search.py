"""The search against an invented game with a known answer and known traps."""
import random
import unittest
from dataclasses import replace

from buildfinder.evaluator import Evaluator
from buildfinder.gamedata import Plan
from buildfinder.model import Affix, Build, Goal, Group, Item
from buildfinder.search import buffs, gear, supports, tree
from buildfinder.search.core import Search
from buildfinder.search.finder import Effort, Finder

from . import world


class Steps(unittest.TestCase):
    def setUp(self):
        self.data = world.make_data()
        self.engine = world.ToyEngine(self.data)
        self.evaluate = Evaluator([self.engine], Goal())
        self.search = Search(self.data, self.evaluate, random.Random(3))
        self.bare = Build("Mage", "Seer", 60, (Group("Bolt"),)).with_item("Weapon 1", Item("Ash Wand"))

    def state(self, build=None):
        return self.search.state(build or self.bare)

    def test_lonely_support_does_not_block_five_good_ones(self):
        trapped = self.bare.with_main(Group("Bolt", ("Lonely Star",)))
        best = supports.optimise(self.search, self.state(trapped))
        self.assertEqual(set(best.build.main.supports),
                         {"Spark", "Tinder", "Plain A", "Plain B", "Plain C"})

    def test_supports_match_a_full_search(self):
        from itertools import combinations
        names = self.data.supports_for("Bolt", 60, Goal())
        everything = [self.bare.with_main(Group("Bolt", c)) for n in range(6)
                      for c in combinations(names, n)
                      if supports.allowed(self.search, self.bare, 0, c)]
        optimum = max(v.score for v in self.evaluate.many(everything))
        self.assertAlmostEqual(supports.optimise(self.search, self.state()).score, optimum)

    def test_family_and_one_of_a_kind(self):
        self.assertFalse(supports.allowed(self.search, self.bare, 0, ("Strong I", "Strong II")))
        self.assertFalse(supports.allowed(self.search, self.bare, 0, ("Plain E", "Plain F")))
        two = self.bare.with_buffs((Group("Hex", ("Lonely Star",), "buff"),))
        self.assertFalse(supports.allowed(self.search, two, 0, ("Lonely Star",)))
        self.assertTrue(supports.allowed(self.search, two, 0, ("Spark",)))

    def test_buffs_respect_spirit_and_curse_limit(self):
        best = buffs.optimise(self.search, self.state())
        skills = {g.skill for g in best.build.buffs}
        self.assertIn("Doom", skills)
        self.assertNotIn("Hex", skills)
        self.assertLessEqual(best.verdict.facts.spirit_used, 100)

    def test_a_rejected_buff_leaves_nothing_behind(self):
        before = self.state()
        self.search.states([before.build.with_buffs((Group("War Song", role="buff"),))])
        self.assertEqual(self.search.evaluate.fresh(before.build).score, before.score)
        self.assertEqual(before.build.buffs, ())

    def test_tree_is_legal_and_spends_its_points(self):
        for level in (20, 45):
            build = Build("Mage", "Seer", level, self.bare.groups, items=self.bare.items)
            state = tree.grow(self.search, self.state(build))
            owned, _ = self.data.split(state.build)
            self.assertTrue(self.data.tree.is_connected(owned, 1))
            self.assertLessEqual(self.data.tree.cost(owned), self.data.points(level)[0])
            self.assertGreater(self.data.tree.cost(owned), self.data.points(level)[0] * 0.8)

    def test_lazy_growth_is_as_good_as_measuring_everything(self):
        lazy = tree.grow(self.search, self.state())
        state, engine = self.state(), world.ToyEngine(self.data)
        search = Search(self.data, Evaluator([engine], Goal()))
        while True:                                  # plain greedy, measures all each time
            free = tree.free_points(search, state.build, False)
            ideas = tree._ideas(search, state.build, False, min(free, tree.REACH)) if free > 0 else {}
            builds = [(len(p), b) for p in ideas.values() for b in tree.with_path(search, state.build, p)]
            rated = [(tree.gain(s, state) / n, s) for (n, _), s in
                     zip(builds, search.states([b for _, b in builds]))]
            best = max(rated, key=lambda r: r[0], default=None)
            if best is None or best[0] <= 0:
                break
            state = best[1]
        self.assertGreaterEqual(lazy.score, 0.97 * state.score)
        self.assertLess(self.engine.calls, 0.6 * engine.calls)

    def test_repair_after_losing_twenty_points(self):
        full = tree.grow(self.search, self.state())
        owned, _ = self.data.split(full.build)
        torn = owned
        for node in sorted(owned):
            if self.data.tree.cost(owned) - self.data.tree.cost(torn) >= 20:
                break
            if node in torn:
                torn = self.data.tree.without(torn, 1, node)
        again = tree.grow(self.search, self.state(full.build.with_nodes(torn)))
        self.assertGreaterEqual(again.score, 0.98 * full.score)

    def test_ascendancy_takes_the_best_option(self):
        state = tree.grow(self.search, self.state(Build("Mage", "Seer", 80, self.bare.groups,
                                                        items=self.bare.items)), ascendancy=True)
        self.assertIn(404, state.build.nodes)
        self.assertEqual(dict(state.build.options).get(406, "Ice"), "Ice")
        self.assertEqual(self.data.tree.cost(self.data.split(state.build)[1]), 8)

    def test_forced_keystone_fits_into_the_points(self):
        full = tree.grow(self.search, self.state())
        build = tree.force(self.search, full.build, [301])
        self.assertIn(301, build.nodes)
        owned, _ = self.data.split(build)
        self.assertTrue(self.data.tree.is_connected(owned, 1))
        self.assertLessEqual(self.data.tree.cost(owned), self.data.points(60)[0])

    def test_made_items_follow_the_rules(self):
        state = gear.fit_all(self.search, self.state())
        self.assertGreater(state.score, 3 * self.state().score)
        for slot, item in state.build.items:
            with self.subTest(slot):
                self.assertTrue(self.data.item_allowed(item))
                self.assertLessEqual(self.data.bases[item.base].level_req, 60)
                self.assertLessEqual(len(item.runes), self.data.bases[item.base].sockets)
                for affix in item.affixes:
                    self.assertFalse(affix.mod.endswith("4"), "best tier is not realistic")
                    self.assertEqual(affix.roll, 0.5)

    def test_illegal_items_are_refused(self):
        for bad in (Item("Band", affixes=(Affix("Life3"), Affix("Life2"))),
                    Item("Band", affixes=tuple(Affix(m) for m in ("Life3", "Mana3", "Inc3", "Flat2"))),
                    Item("Band", affixes=(Affix("Crit2"),)), Item("Band", affixes=(Affix("Nope"),)),
                    Item("Band", "UNIQUE", "Rich Belt")):
            self.assertFalse(self.data.item_allowed(bad))

    def test_budget_and_ban_list(self):
        def names(goal):
            return {i.unique for i in self.data.uniques_for("Belt", self.bare, goal)}
        self.assertEqual(names(Goal()), {"Rich Belt"})
        self.assertEqual(names(Goal(budget="medium")), set())
        self.assertEqual(names(Goal(budget="none")), set())
        self.assertEqual(names(Goal(banned=frozenset({"Rich Belt"}))), set())

    def test_budget_also_counts_for_lineage_supports_and_runes(self):
        self.data.supports["Lonely Star"] = replace(self.data.supports["Lonely Star"], price=5.0)
        self.data.runes["Weapon"] = (("Gold", "Iron"),)
        self.data.rune_prices["Gold"] = 5.0
        for budget, star, rune in (("cheap", False, "Iron"), ("medium", True, "Gold"), ("any", True, "Gold"),
                                   ("none", True, "Gold")):
            with self.subTest(budget):
                goal = Goal(budget=budget)
                self.assertEqual("Lonely Star" in self.data.supports_for("Bolt", 60, goal), star)
                self.assertEqual(self.data.runes_for("Ash Wand", goal), [rune])
        del self.data.rune_prices["Gold"]
        self.assertEqual(self.data.runes_for("Ash Wand", Goal(budget="medium")), ["Iron"], "price unknown")
        self.assertEqual(self.data.runes_for("Ash Wand", Goal()), ["Gold"])

    def test_different_runes_can_share_one_limit(self):
        self.data.rune_limits.update(Iron=("one of these", 1), Mind=("one of these", 1))
        build = self.bare.with_item("Helmet", Item("Cap", runes=("Mind",)))
        self.assertFalse(self.data.rune_free("Iron", build))
        self.assertTrue(self.data.rune_free("Iron", self.bare))
        state = gear.runes(self.search, self.search.state(build.with_item("Body Armour", Item("Robe"))), "Body Armour")
        self.assertEqual(state.build.item("Body Armour").runes, ())

    def test_a_unique_is_worn_only_once(self):
        ring = Item("Band", "UNIQUE", "Twin Band", choices=("a",))
        items = self.data.uniques_for("Ring 2", self.bare.with_item("Ring 1", ring), Goal())
        self.assertNotIn("Twin Band", {i.unique for i in items})

    def test_two_handed_weapon_empties_the_other_hand(self):
        build = self.bare.with_item("Weapon 2", Item("Orb"))
        self.assertIsNone(gear.place(self.search, build, "Weapon 1", Item("Old Staff")).item("Weapon 2"))
        self.assertIsNotNone(gear.place(self.search, build, "Weapon 1", Item("Ash Wand")).item("Weapon 2"))


class WholeSearch(unittest.TestCase):
    def find(self, seed=0, engines=1, effort=None, **options):
        data = world.make_data()
        evaluate = Evaluator([world.ToyEngine(data) for _ in range(engines)], options.pop("goal", Goal()))
        finder = Finder(data, evaluate, options.pop("skill", "Bolt"), 60, seed=seed,
                        effort=effort or Effort(400, 600, 6000, 2), **options)
        return data, evaluate, finder.run()

    def test_beats_the_build_made_by_someone_who_knows_the_formula(self):
        data, evaluate, _ = self.find(effort=Effort(50, 50, 50, 1))
        by_hand = evaluate(world.fit_by_hand()).score
        self.assertGreater(by_hand, 0)
        for seed in range(3):
            with self.subTest(seed=seed):
                _, _, result = self.find(seed)
                self.assertGreater(result.best.score, by_hand)

    def test_different_seeds_end_at_a_similar_strength(self):
        scores = [self.find(seed, effort=Effort(400, 600, 20_000, 2))[2].best.score for seed in range(4)]
        self.assertGreater(min(scores), 0.8 * max(scores), scores)

    def test_finds_what_only_works_together(self):
        """Song, keystone and mana gear: each part alone is weak or harmful."""
        _, _, result = self.find()
        build = result.best.build
        self.assertIn("Mana Song", {g.skill for g in build.buffs})
        mana = sum(a.mod.startswith("Mana") for _, i in build.items for a in i.affixes)
        self.assertGreaterEqual(mana, 5)
        self.assertLessEqual({"Spark", "Tinder"}, set(build.main.supports))

    def test_finds_a_unique_that_needs_two_passives_at_once(self):
        """Frozen Heart halves the damage. With two cold passives, neither of which
        does anything alone, it more than doubles it. Found by 31 of 32 seeds."""
        amulets = [self.find(seed, effort=Effort(400, 600, 20_000, 2))[2].best.build.item("Amulet").unique
                   for seed in range(4)]
        self.assertGreaterEqual(amulets.count("Frozen Heart"), 3, amulets)

    def test_never_falls_for_damage_that_needs_a_kill(self):
        _, _, result = self.find()
        self.assertNotIn("Kill Burst", result.best.build.main.supports)

    def test_same_seed_same_result_with_any_number_of_engines(self):
        first, second = (self.find(5, engines, Effort(200, 200, 1500, 1))[2] for engines in (1, 7))
        again = self.find(5, 1, Effort(200, 200, 1500, 1))[2]
        self.assertEqual(first.best.build, again.best.build)
        self.assertEqual(first.best.build, second.best.build)
        self.assertEqual(first.measured, second.measured)

    def test_result_is_measured_fresh_with_the_same_score(self):
        _, evaluate, result = self.find(effort=Effort(200, 200, 800, 1))
        self.assertEqual(evaluate.fresh(result.best.build).score, result.best.score)

    def test_useless_buffs_are_left_out_in_the_end(self):
        data = world.make_data()
        finder = Finder(data, Evaluator([world.ToyEngine(data)], Goal()), "Bolt", 60)
        data.skills["Idle Song"] = replace(data.skills["War Song"], name="Idle Song", spirit=0)
        best = world.fit_by_hand()
        padded = best.with_buffs((*best.buffs, Group("Idle Song", role="buff")))
        tidied = finder.tidy(finder.search.state(padded))
        self.assertEqual({g.skill for g in tidied.build.buffs}, {"Mana Song", "Doom"})
        self.assertEqual(tidied.build.main.supports, best.main.supports)

    def test_every_class_and_plan_gets_a_look(self):
        _, _, result = self.find(effort=Effort(100, 100, 200, 1))
        self.assertEqual({(a, p) for a, p, *_ in result.first_look},
                         {(a, p) for a in ("Seer", "Hexer", "Brute") for p in ("free", "mana")})

    def test_only_the_chosen_classes_are_searched(self):
        _, _, result = self.find(effort=Effort(100, 100, 200, 1), ascendancies=["Brute"])
        self.assertEqual(result.best.build.ascendancy, "Brute")

    def test_skill_without_damage_says_so(self):
        with self.assertRaisesRegex(ValueError, "deals no damage"):
            data = world.make_data()
            data.bases = {n: b for n, b in data.bases.items() if b.weapon != "Mace"}
            Finder(data, Evaluator([world.ToyEngine(data)], Goal()), "Smash", 60).run()

    def test_stopping_keeps_the_best_so_far(self):
        seen = []
        def stop():
            seen.append(1)
            return len(seen) > 300
        _, _, result = self.find(stopped=stop)
        self.assertFalse(result.complete)
        self.assertGreater(result.best.score, 0)


if __name__ == "__main__":
    unittest.main()
