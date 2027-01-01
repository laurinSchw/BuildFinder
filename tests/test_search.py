"""The search against an invented game with a known answer and known traps."""
import hashlib
import random
import unittest
from dataclasses import replace
from unittest import mock

from buildfinder.check import check
from buildfinder.evaluator import Evaluator
from buildfinder.gamedata import Plan
from buildfinder.model import Affix, Build, Goal, Group, Item
from buildfinder.search import buffs, gear, supports, tree
from buildfinder.search.core import Search
from buildfinder.search.finder import Effort, Finder
from buildfinder.search.home import Home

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

    def test_points_from_the_quests_so_far(self):
        """Two quests in every act give two points each. Path of Building's own table has the same sums at the end of each act."""
        for level, quests in ((1, 0), (9, 0), (10, 2), (16, 4), (33, 8), (40, 10), (46, 12), (54, 16), (61, 20), (64, 22), (65, 24), (90, 24), (100, 24)):
            self.assertEqual(self.data.points(level)[0], level - 1 + quests, level)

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

    def test_a_passive_that_did_nothing_before_gets_another_chance(self):
        """Mana does nothing without Mana Song. The first look at the tree is remembered,
        and what was worth nothing then was never measured again."""
        self.search.home = Home(self.data, Goal(), self.bare)
        without = tree.grow(self.search, self.state())
        self.assertFalse(any("mana" in world.EFFECTS[n] for n in without.build.nodes))
        song = self.state(self.bare.with_buffs((Group("Mana Song", role="buff"),)))
        fresh = tree.grow(Search(self.data, self.evaluate, random.Random(0)), song)
        again = max(tree.grow(self.search, song).verdict.score for _ in range(30))
        self.assertGreaterEqual(again, 0.99 * fresh.score)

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

    def test_only_some_affixes_of_a_rare_item_are_good(self):
        tiers = [m.id for m in self.data.tiers("Band", self.data.mods["Life2"])]
        self.assertEqual(tiers, ["Life4", "Life3", "Life2", "Life1"])
        self.assertEqual([self.data.is_good("Band", self.data.mods[t]) for t in tiers], [True, True, False, False])
        self.assertEqual(self.data.ordinary("Band", self.data.mods["Life3"], 60).id, "Life2")
        for budget, good in (("cheap", 1), ("medium", 2), ("high", 3), ("none", 2)):
            goal = Goal(budget=budget)
            search = Search(self.data, Evaluator([world.ToyEngine(self.data)], goal), random.Random(1))
            state = gear.craft(search, search.state(self.bare), "Ring 1")
            item = state.build.item("Ring 1")
            with self.subTest(budget):
                self.assertGreater(len(item.affixes), good, "the others are ordinary, not missing")
                self.assertEqual(sum(self.data.is_good("Band", self.data.mods[a.mod]) for a in item.affixes), good)
                self.assertEqual([p for p in check(self.data, state.build, goal) if "Ring" in p], [])

    def test_the_most_useful_affix_is_the_good_one(self):
        """Compared with every other way to spread the good tiers."""
        goal = Goal(budget="cheap")
        search = Search(self.data, Evaluator([world.ToyEngine(self.data)], goal), random.Random(1))
        state = gear.craft(search, search.state(self.bare), "Ring 1")
        item = state.build.item("Ring 1")
        families = [self.data.mods[a.mod] for a in item.affixes]
        best = {m.family: m for m in self.data.rollable("Band", 60).values()}
        for chosen in families:
            mods = [best[m.family] if m is chosen else self.data.ordinary("Band", best[m.family], 60) for m in families]
            other = state.build.with_item("Ring 1", replace(item, affixes=tuple(self.data.affix(m) for m in mods)))
            self.assertLessEqual(search.state(other).score, state.score * 1.0001)

    def test_nothing_that_hardly_anyone_sells(self):
        band = replace(self.data.uniques["Twin Band"], listings=49)
        for listings, there in ((49, False), (50, True), (None, False)):
            self.data.uniques["Twin Band"] = replace(band, listings=listings)
            items = self.data.uniques_for("Ring 1", self.bare, Goal(budget="medium"))
            self.assertEqual("Twin Band" in {i.unique for i in items}, there, listings)

    def test_wanted_properties_have_to_be_for_sale(self):
        pool = tuple(f"P{i}" for i in range(40))
        free = replace(self.data.uniques["Twin Band"], choices=(), slots=3, pool=pool, listings=2000)
        # one of 40 on 3 slots: 3/40. Two of them: 3*2 / (40*39)
        self.assertAlmostEqual(free.offers(("P1",)), 150)
        self.assertAlmostEqual(free.offers(("P1", "P2")), 2000 * 6 / 1560)
        grouped = replace(free, groups=(pool[:10], pool[10:]), slots=2)
        self.assertAlmostEqual(grouped.offers(("P1", "P12")), 2000 / 300)
        self.data.uniques["Twin Band"] = free
        for budget, most in (("medium", 1), ("any", 2)):
            goal = Goal(budget=budget)
            search = Search(self.data, Evaluator([world.ToyEngine(self.data)], goal), random.Random(1))
            picked = [i for _, i in gear._pick_variants(search, search.state(self.bare), "Ring 1")]
            self.assertEqual([len(i.choices) for i in picked], [most], budget)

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

    def test_a_player_gets_no_rune_above_the_own_level(self):
        """An item needs at least the level of its runes, that is how Path of Building shows it, too."""
        self.data.runes["Weapon"], self.data.rune_levels = (("Gold", "Iron"),), {"Gold": 65, "Iron": 15}
        self.assertEqual([self.data.runes_for("Ash Wand", Goal(), level) for level in (65, 64, 14)], [["Gold"], ["Iron"], []])
        self.search.home = Home(self.data, Goal(), self.bare)
        found = gear.runes(self.search, self.state(), "Weapon 1").build
        self.assertEqual(found.item("Weapon 1").runes, ("Iron",) * self.data.bases["Ash Wand"].sockets)
        self.assertEqual([p for p in check(self.data, found, Goal(), self.bare) if "level" in p], [])
        gold = self.bare.with_item("Weapon 1", Item("Ash Wand", runes=("Gold",)))
        self.assertIn("Weapon 1: Gold needs level 65", check(self.data, gold, Goal(), self.bare))
        yours = self.bare.with_item("Weapon 1", Item("Ash Wand", runes=("Gold",), raw="Rarity: RARE\nOld Song\nAsh Wand\nSockets: S"))
        self.assertFalse([p for p in check(self.data, yours, Goal(), yours) if "level" in p], "the player has it already")

    def test_no_rune_that_puts_the_wanted_resistance_out_of_reach(self):
        self.data.runes["Weapon"], self.data.capping = (("Prism",), ("Iron",)), {"Prism": 10}
        for level, wanted, offered in ((40, 75, ["Iron"]), (40, 65, ["Iron", "Prism"]), (89, 75, ["Iron"]), (90, 75, ["Iron", "Prism"])):
            self.assertEqual(self.data.runes_for("Ash Wand", Goal(min_resist=wanted), level), offered, (level, wanted))

    def test_boots_of_a_low_level_player_get_an_affix_that_can_be_worn(self):
        self.data.rules = replace(self.data.rules, must_have=(("Boots", "Life"),))
        low = Build("Mage", "Seer", 40, self.bare.groups, items=self.bare.items)
        self.search.home = Home(self.data, Goal(), low)
        for made in (gear.craft(self.search, self.state(low), "Boots").build,
                     gear.stripped(self.search, low.with_item("Boots", self.data.plain("Shoes")), "Boots")):
            self.assertIn("Life2", [a.mod for a in made.item("Boots").affixes])
            self.assertEqual(check(self.data, made, Goal(), low), [])

    def test_different_runes_can_share_one_limit(self):
        self.data.rune_limits.update(Iron=("one of these", 1), Mind=("one of these", 1))
        build = self.bare.with_item("Helmet", Item("Cap", runes=("Mind",)))
        self.assertFalse(self.data.rune_free("Iron", build))
        self.assertTrue(self.data.rune_free("Iron", self.bare))
        state = gear.runes(self.search, self.search.state(build.with_item("Body Armour", Item("Robe"))), "Body Armour")
        self.assertEqual(state.build.item("Body Armour").runes, ())

    def test_kinds_of_weapons_are_judged_with_an_affix(self):
        """A plain wand is nothing special, and the resistances of the old weapon are not its fault."""
        state = self.search.state(self.bare)
        ranked = gear.weapon_kinds(self.search, state)
        worn = self.data.bases[self.bare.item("Weapon 1").base].weapon
        kinds = {b.weapon for b in self.data.bases_for("Weapon 1", self.bare)}
        self.assertEqual({kind for kind, _ in ranked}, kinds - {worn})
        for kind, start in ranked:
            new = gear.switch_weapon(self.search, start)
            self.assertEqual(self.data.bases[new.build.item("Weapon 1").base].weapon, kind)
            self.assertGreaterEqual(new.score, start.score)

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

    def test_the_same_builds_as_before_there_was_an_optimizer(self):
        """What was added to improve a player's build must not change an ordinary search. These are
        the builds of commit c1fb76a. Who changes the search on purpose puts in new ones: both
        are new since another kind of weapon gets a fair look, since passives of the ascendancy are
        chosen in pairs, and since a character of level 60 has the 20 points from the quests up to there
        instead of 22, a share of all 24."""
        for budget, seed, score, digest in (("any", 2, 16_274_246, "a2112f75fca68402"),
                                            ("medium", 1, 12_739_686, "d214fe2dd868ad32")):
            with self.subTest(budget=budget):
                _, _, result = self.find(seed, effort=Effort(300, 300, 1500, 1), goal=Goal(budget=budget))
                build = result.best.build
                worn = [(slot, i.base, i.unique, [a.mod for a in i.affixes], i.runes, i.choices, i.anoint)
                        for slot, i in build.items]
                text = repr((build.ascendancy, sorted(build.nodes), build.attributes, build.options, sorted(build.main.supports),
                             [g.skill for g in build.buffs], worn, [n for n, _ in build.jewels]))
                self.assertEqual((round(result.best.score), hashlib.sha256(text.encode()).hexdigest()[:16]), (score, digest))

    def test_different_seeds_end_at_a_similar_strength(self):
        """About one in twenty misses the Frozen Heart, that is half of the score. The others are close together."""
        scores = sorted(self.find(seed, effort=Effort(400, 600, 20_000, 2))[2].best.score for seed in range(6))
        self.assertGreater(scores[1], 0.8 * scores[-1], scores)
        self.assertGreater(scores[0], 0.4 * scores[-1], scores)

    def test_a_new_character_of_any_level_can_wear_what_is_found(self):
        """Runes need a level, and so does the affix that no boots go without. Both are in reach at level 60."""
        for level, rune, speed in ((29, "Clay", "Life1"), (40, "Iron", "Life2"), (60, "Gold", "Life3")):
            with self.subTest(level=level):
                data = world.make_data()
                data.rules = replace(data.rules, must_have=(("Boots", "Life"),))
                kinds = {slot: (("Gold", "Iron", "Clay"),) for slot in data.runes}
                data.runes, data.rune_levels = kinds, {"Gold": 50, "Iron": 30, "Clay": 0}
                data.rune_prices = dict.fromkeys(data.rune_levels, 0.0)
                engine = world.ToyEngine(data)
                measure = engine.measure
                # the better rune gives more, so the search wants it at every level
                worth = {"Gold": 3, "Iron": 2, "Clay": 1}
                engine.measure = lambda build, goal: (lambda f: replace(f, sources=tuple(
                    replace(s, dps=s.dps * (1 + sum(worth[r] for r in build.runes()) / 10)) for s in f.sources)))(measure(build, goal))
                goal = Goal(budget="medium")
                best = Finder(data, Evaluator([engine], goal), "Bolt", level, effort=Effort(100, 100, 800, 1)).run().best.build
                self.assertEqual(check(data, best, goal), [])
                self.assertEqual(set(best.runes()), {rune})
                self.assertEqual([a.mod for a in best.item("Boots").affixes if a.mod.startswith("Life")], [speed])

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

    def test_a_mere_look_is_never_the_result(self):
        """What a socket is worth is measured without the way to it. Out of budget right then,
        that build must not be what is kept."""
        data = world.make_data()
        for budget in range(1, 20):
            finder = Finder(data, Evaluator([world.ToyEngine(data)], Goal()), "Bolt", 60)
            state = finder.search.state(world.fit_by_hand().with_nodes(range(100, 104)))
            kept = finder._within(finder.search.with_budget(budget), state, tree.grow)
            self.assertTrue(data.tree.is_connected(data.split(kept.build)[0], 1), budget)

    def test_result_is_measured_fresh_with_the_same_score(self):
        _, evaluate, result = self.find(effort=Effort(200, 200, 800, 1))
        self.assertEqual(evaluate.fresh(result.best.build).score, result.best.score)

    def test_every_new_best_build_can_be_saved(self):
        """So that a PC that is switched off loses only the last minutes."""
        kept = []
        _, _, result = self.find(1, effort=Effort(200, 200, 3000, 1), keep=kept.append)
        scores = [state.score for state in kept]
        self.assertGreater(len(scores), 1)
        self.assertEqual(scores, sorted(scores))
        self.assertGreaterEqual(result.best.score, 0.99 * scores[-1])       # tidying up may give a hair back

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
            return len(seen) > 1500
        _, _, result = self.find(stopped=stop)
        self.assertFalse(result.complete)
        self.assertGreater(result.best.score, 0)


class Attributes(unittest.TestCase):
    """One build had a single gem and 213 idle Spirit, because every other gem needed 36 more Intelligence."""

    def test_a_good_gem_may_move_attributes_first(self):
        def state(name, score, missing=0.0):
            verdict = mock.Mock(score=score, facts=mock.Mock(missing_attributes=missing))
            return mock.Mock(build=name, score=score, verdict=verdict)

        now = state("now", 100.0)
        useful, useless = state("useful", 130 * 0.97 ** 36, 36.0), state("useless", 90 * 0.97 ** 36, 36.0)
        fixed = {"useful": state("useful, fixed", 129.0), "useless": state("useless, fixed", 90.0)}
        search = mock.Mock(states=lambda builds: list(builds))
        with mock.patch.object(tree, "better", lambda new, old: new.score > old.score), \
                mock.patch.object(tree, "fix_attributes", side_effect=lambda s, st: fixed[st.build]) as fix:
            self.assertEqual(tree.best_worn(search, now, [useless, useful]).build, "useful, fixed")
            self.assertIs(tree.best_worn(search, now, [useless]), now)
            self.assertEqual(fix.call_count, 1, "nobody tries what cannot help")
            easy = state("easy", 110.0)
            self.assertIs(tree.best_worn(search, now, [useful, easy]), easy)
            self.assertEqual(fix.call_count, 1)


if __name__ == "__main__":
    unittest.main()
