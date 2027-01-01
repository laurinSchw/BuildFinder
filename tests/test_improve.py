"""Improving a build the player has, in the invented game."""
import random
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from buildfinder import __main__ as program
from buildfinder import improving, jobs
from buildfinder.check import check
from buildfinder.evaluator import Evaluator
from buildfinder.gamedata import Base, Skill
from buildfinder.model import Affix, Build, Goal, Group, Item
from buildfinder.search import buffs, changes, gear, supports, tree
from buildfinder.search.core import Search, State
from buildfinder.search.finder import Finder, Moves
from buildfinder.search.home import Home, same_item
from buildfinder.search.improve import EFFORTS, _Route, improve

from . import player, world

KEPT = Group("Totem", ("Plain A",), "kept", raw="<Skill>a totem</Skill>")


def weak() -> Build:
    return Build("Mage", "Seer", 60, (Group("Bolt", ("Lonely Star",)),)).with_item("Weapon 1", Item("Ash Wand"))


class Case(unittest.TestCase):
    def setUp(self):
        self.data = player.data()
        self.data.skills["Totem"] = Skill("Totem", spirit=30, shown=False)
        self.goal = Goal()

    def improve(self, build, effort=2500, engines=1, **options):
        self.evaluate = Evaluator([player.Engine(self.data) for _ in range(engines)], self.goal)
        result = improve(self.data, self.evaluate, build, effort=effort, **options)
        self.consistent(build, result)
        return result

    def consistent(self, build, result):
        """What has to be true of every result, whatever was asked."""
        self.assertEqual(result.start.build, build)
        self.assertEqual(result.measured, self.evaluate.measured)
        now = result.start
        for step in result.steps:
            self.assertIs(step.before, now)
            self.assertGreater(step.after.score, step.before.score * 1.0099)
            old, new = step.before.verdict, step.after.verdict
            self.assertTrue(not old.score or new.dps > 1.0099 * old.dps or new.ehp > 1.0099 * old.ehp, "nobody sees it")
            self.assertEqual(step.after.score, self.evaluate.fresh(step.after.build).score, "not the real score")
            self.assertEqual(check(self.data, step.after.build, self.goal, build), [])
            self.assertEqual([(step.kind, step.where), *step.also],
                             changes.parts(Home(self.data, self.goal, build), now.build, step.after.build))
            now = step.after
        self.assertIs(result.best, now)

    def search(self, build, seed=0) -> Search:
        evaluate = Evaluator([player.Engine(self.data)], self.goal)
        home = Home(self.data, self.goal, build)
        return Search(self.data, evaluate, random.Random(seed), locks=home.locks, home=home)


class Whole(Case):
    def test_a_weak_build_becomes_strong(self):
        scores = [self.improve(weak(), 8000, seed=seed).best.score for seed in range(3)]
        best = self.evaluate(world.best_known()).score
        self.assertGreater(min(scores), 0.4 * best, scores)     # all but a unique that needs a build around it

    def test_a_good_build_becomes_the_best(self):
        found = self.improve(replace(world.fit_by_hand(), level=world.best_known().level), 20_000).best.score
        self.assertGreater(found, 0.98 * self.evaluate(world.best_known()).score)

    def test_what_is_the_best_already_stays(self):
        best = world.best_known()
        for seed in range(2):
            result = self.improve(best, 4000, seed=seed)
            self.assertEqual((result.steps, result.best.build, result.complete), ([], best, True))

    def test_a_build_with_everything_we_do_not_know(self):
        own = player.build()
        for budget in ("cheap", "any"):
            self.goal = Goal(budget=budget)
            result = self.improve(own)
            self.assertGreater(result.best.score, 8 * result.start.score)
            build = result.best.build
            self.assertEqual([g for g in build.groups if g.role == "kept"], [player.RAISE] * 2)
            self.assertEqual(build.item("Charm 1"), own.item("Charm 1"))
            self.assertIn(131, build.nodes)

    def test_same_seed_same_result_with_any_number_of_engines(self):
        one, again, many = (self.improve(player.build(), 1500, engines, seed=3) for engines in (1, 1, 5))
        for other in (again, many):
            self.assertEqual([(s.kind, s.where, s.after) for s in one.steps],
                             [(s.kind, s.where, s.after) for s in other.steps])
            self.assertEqual(one.measured, other.measured)

    def test_stopping_at_any_time(self):
        for after in (0, 1, 30, 400):
            seen = []

            def stop():
                seen.append(1)
                return len(seen) > after
            with self.subTest(after):
                result = self.improve(player.build(), stopped=stop)
                self.assertFalse(result.complete)
                if after == 400:
                    self.assertGreater(result.best.score, 2 * result.start.score)

    def test_what_a_long_step_found_is_not_lost_by_stopping(self):
        """The first step goes through everything and takes minutes in the real game."""
        seen = []
        self.improve(player.build(), 1500, stopped=lambda: seen.append(1))
        half = len(seen) // 8
        seen.clear()
        result = self.improve(player.build(), 1500, stopped=lambda: seen.append(1) or len(seen) > half)
        self.assertGreater(len(result.steps), 1)

    def test_names_of_efforts(self):
        self.assertEqual(list(EFFORTS), ["quick", "normal", "deep"])
        self.assertEqual(sorted(EFFORTS.values()), list(EFFORTS.values()))


class Repair(Case):
    def broken(self, *skills, kept=()):
        groups = [Group(s, role="buff") for s in skills]
        return world.fit_by_hand().with_buffs((*groups, *kept))

    def test_rules_that_are_broken_come_first(self):
        for build in (self.broken("Mana Song", "War Song"), self.broken("Hex", "Doom"),
                      self.broken("Mana Song", "War Song", "Hex", "Doom"), self.broken("Mana Song", "War Song", kept=(KEPT,)),
                      self.broken("Mana Song", "Doom").with_item("Weapon 1", Item("Club"))):
            with self.subTest([g.skill for g in build.buffs]):
                result = self.improve(build, 1500)
                self.assertEqual(result.start.score, 0)
                self.assertGreater(result.steps[0].after.score, 0)
                self.assertGreater(result.best.score, self.evaluate(world.fit_by_hand()).score)
                self.assertEqual([g for g in result.best.build.buffs if g.role == "kept"],
                                 [g for g in build.buffs if g.role == "kept"])

    def test_the_repair_changes_as_little_as_possible(self):
        first = self.improve(self.broken("Mana Song", "War Song", "Hex", "Doom"), 1500).steps[0]
        self.assertEqual({kind for kind, _ in ((first.kind, first.where), *first.also)}, {"buffs"})
        self.assertEqual({g.skill for g in first.after.build.buffs}, {"Mana Song", "Doom"})

    def test_a_way_out_of_several_steps(self):
        """Dropping one buff is not enough, so without a hint no idea looks better than another."""
        build = self.broken("Mana Song", "War Song", "Hex", "Doom")
        search = self.search(build)
        self.assertEqual(buffs.optimise(search, search.state(build)).build, build)
        search.home.mending = True
        self.assertEqual({g.skill for g in buffs.optimise(search, search.state(build)).build.buffs}, {"Mana Song", "Doom"})
        self.assertGreater(self.improve(build, 100).best.score, 0, "it is the first thing to do")

    def test_what_cannot_be_repaired_is_left_alone(self):
        self.data.skills["Totem"] = Skill("Totem", spirit=130, shown=False)
        build = self.broken("Doom", kept=(KEPT,))
        result = self.improve(build, 1500)
        self.assertEqual((result.steps, result.best.build, result.best.score), ([], build, 0))


class OwnItems(Case):
    def ring(self, *mods):
        return player.own("Old Loop", "Band", *mods)

    def test_better_than_the_budget_stays_and_worse_goes(self):
        self.goal = Goal(budget="cheap")
        best = self.improve(weak(), 4000).best.build
        strong = self.ring("Inc4", "Flat2", "Mana4", "Life4", "Fire4", "Cold4", "Light4")
        for ring, stays in ((strong, True), (self.ring("Life1"), False)):
            result = self.improve(best.with_item("Ring 1", ring), 2500)
            self.assertEqual(result.best.build.item("Ring 1") == ring, stays)

    def test_an_own_item_comes_back(self):
        """Given up on the way, and nobody offers it. The same for supports and buffs."""
        self.goal = Goal(budget="none")
        ring = player.own("Old Loop", "Band", "Inc4", "Flat2", "Mana4", "Life4")
        own = player.build().with_item("Ring 1", ring)
        search = self.search(own)
        now = search.state(own.with_item("Ring 1", None))
        self.assertEqual(gear.fit(search, now, "Ring 1").build.item("Ring 1"), ring)
        self.assertIn(own.groups[2], [buffs.group(search, n) for n in buffs.offered(search, own.with_buffs(()))])
        self.data.fits["Bolt"] = ("Plain B",)
        self.assertIn("Strong I", supports.offered(search, own.with_main(Group("Bolt")), 0))

    def test_an_own_item_only_comes_back_if_nothing_took_its_place(self):
        """A unique that may be worn once, a rune with a limit, a jewel."""
        ring = player.own("Twin Band", "Band", "Inc4", "Flat2", rarity="UNIQUE", unique="Twin Band")
        cap = player.own("Lid", "Cap", "Life4", "Mana4", runes=("Iron",))
        self.data.rune_limits["Iron"] = ("one", 1)
        own = weak().with_item("Ring 1", ring).with_item("Helmet", cap)
        search = self.search(own)
        for slot, taken in (("Ring 1", own.with_item("Ring 1", None).with_item("Ring 2", Item("Band", "UNIQUE", "Twin Band", choices=("a",)))),
                            ("Helmet", own.with_item("Helmet", None).with_item("Weapon 1", Item("Ash Wand", runes=("Iron",))))):
            free = own.with_item(slot, None)
            self.assertEqual(gear._own(search, search.state(free), slot).build, own)
            self.assertEqual(gear._own(search, search.state(taken), slot).build, taken)
        jewel = player.own("Pebble", "Gem", "JewelInc2")
        nodes = self.data.tree.connect(1, [302])
        search = self.search(own.with_nodes(nodes).with_jewel(302, jewel))
        self.assertEqual(tree.with_path(search, own, sorted(nodes))[0].jewels, ((302, jewel),))

    def test_runes_of_an_own_item(self):
        self.data.runes["Helmet"] = (("Iron",), ("Mind",))
        for more, before, after in (
                ("", (), ("Iron",)), ("Sockets: S S S", ("Iron",), ("Iron",) * 3), ("", ("Old Rune",), ("Iron",)),
                ("Corrupted", (), ()), ("Corrupted|Sockets: S S", (), ("Iron",) * 2), ("Corrupted", ("Old Rune",), ("Iron",)),
                ("Mirrored", ("Old Rune",), ("Old Rune",))):
            with self.subTest(more, before=before):
                cap = player.own("Lid", "Cap", "Life4", more=more, runes=before)
                build = Build("Mage", "Seer", 60, (Group("Bolt"),)).with_item("Weapon 1", Item("Ash Wand"))
                search = self.search(build.with_item("Helmet", cap))
                state = gear.runes(search, search.state(search.home.build), "Helmet")
                self.assertEqual(state.build.item("Helmet"), replace(cap, runes=after))

    def test_a_rune_nobody_offers_stays_if_it_is_better(self):
        cap = player.own("Lid", "Cap", more="Sockets: S S", runes=("Iron",))
        self.data.runes["Helmet"] = (("Mind",),)
        search = self.search(world.fit_by_hand().with_item("Helmet", cap))
        self.assertEqual(gear.runes(search, search.state(search.home.build), "Helmet").build.item("Helmet").runes, ("Iron", "Mind"))

    def test_starting_over_from_an_own_item(self):
        """Its base may be one that nobody can make. A new amulet gets the anoint again, if it can be bought."""
        own = player.build()
        for budget, name, anoint in (("medium", "Honed", "Honed"), ("medium", "Dull", ""), ("any", "Dull", "Dull")):
            self.goal = Goal(budget=budget)
            build = own.with_item("Amulet", replace(own.item("Amulet"), anoint=name))
            search = self.search(build)
            self.assertEqual(gear.stripped(search, build, "Amulet").item("Amulet"), Item("Pendant", anoint=anoint))
            self.assertEqual(gear.stripped(search, build, "Helmet").item("Helmet"), Item("Cap"))

    def test_only_a_corrupted_amulet_keeps_its_anoint(self):
        class Engine(player.Engine):
            def measure(self, build, goal):
                facts = super().measure(build, goal)
                factor = 2 if build.item("Amulet") and build.item("Amulet").anoint == "Honed" else 1
                return replace(facts, sources=tuple(replace(s, dps=s.dps * factor) for s in facts.sources))

        for more, after in (("", "Honed"), ("Corrupted", "Dull"), ("Twice Corrupted", "Dull")):
            amulet = player.own("Drop", "Pendant", "Inc3", more=more, anoint="Dull")
            search = self.search(world.fit_by_hand().with_item("Amulet", amulet))
            search.evaluate.engines[0].__class__ = Engine
            state = gear.anoint(search, search.state(search.home.build))
            self.assertEqual(state.build.item("Amulet"), replace(amulet, anoint=after), more)
        # a new amulet takes over the anoint, if it can be bought
        for name, budget, after in (("Honed", "medium", "Honed"), ("Honed", "cheap", "")):
            search.evaluate.goal = Goal(budget=budget)
            old = replace(amulet, anoint=name)
            search = self.search(world.fit_by_hand().with_item("Amulet", old))
            search.evaluate.engines[0].__class__, search.evaluate.goal = Engine, Goal(budget=budget)
            made = gear.craft(search, State(search.home.build, search.evaluate(world.fit_by_hand().with_item("Amulet", None))), "Amulet")
            self.assertEqual((made.build.item("Amulet").raw, made.build.item("Amulet").anoint), ("", after))

    def test_no_cheap_replacement_for_what_is_there_already(self):
        self.goal = Goal(budget="cheap")
        search = self.search(player.build())
        self.assertEqual(gear.cheaper(search.state(player.build()), search), [])


class Untouched(Case):
    def test_no_move_breaks_what_the_player_has(self):
        """Every move of the search on its own, on a build full of things we do not know."""
        own = player.build()
        raw_main = own.with_main(replace(own.main, raw="<Skill>as it is</Skill>"))
        for build in (own, raw_main):
            for seed in range(2):
                search = self.search(build, seed)
                moves = Moves(self.data, search)
                finder = Finder(self.data, search.evaluate, "Bolt", 60)
                for name, move in (*moves.all.items(), ("settle", finder.settle), ("tidy", lambda _, s: finder.tidy(s))):
                    with self.subTest(name, seed=seed, raw=bool(build.main.raw)):
                        after = move(search, search.state(build)).build
                        self.assertEqual(check(self.data, after, self.goal, build), [])
                        if build.main.raw:
                            self.assertEqual(after.main, build.main)

    def test_kept_groups_take_no_place(self):
        """Neither their number nor a name that is there already."""
        kept = tuple(replace(KEPT, count=n) for n in range(5)) + (Group("Doom", role="kept"),)
        self.data.skills["Totem"] = Skill("Totem", shown=False)
        search = self.search(world.fit_by_hand().with_buffs(kept))
        best = buffs.optimise(search, search.state(search.home.build)).build
        self.assertEqual(best.buffs[:6], kept)
        self.assertEqual([g.skill for g in best.buffs[6:]], ["Mana Song"])

    def test_more_points_than_our_formula_allows(self):
        own = world.fit_by_hand()
        search = self.search(own)
        owned, _ = self.data.split(own)
        everything = own.with_nodes(own.nodes | set(range(100, 140)) | {n for n in range(200, 260)})
        spent = self.data.tree.cost(self.data.split(everything)[0])
        self.assertGreater(spent, self.data.points(60)[0])
        search = self.search(everything)
        self.assertEqual((search.points(everything, False), search.points(everything, True)), (spent, 8 - 2))
        forced = tree.force(search, everything, [302])
        self.assertEqual(self.data.tree.cost(self.data.split(forced)[0]), spent)
        after = tree.rebuild(search, search.state(everything), 0.3).build
        self.assertGreater(self.data.tree.cost(self.data.split(after)[0]), self.data.points(60)[0])
        self.assertEqual(check(self.data, after, self.goal, everything), [])

    def test_unspent_points_are_spent(self):
        own = world.fit_by_hand()
        kinds = {(s.kind, len(s.before.build.nodes - s.after.build.nodes) > 0) for s in self.improve(own, 1500).steps}
        self.assertIn(("tree", False), kinds)

    def test_what_other_things_hang_on_stays(self):
        own = world.fit_by_hand()
        staff = player.own("Bolt Giver", "Old Staff", more="Grants Skill: Level 12 Bolt")
        locks = self.search(own.with_item("Weapon 1", staff)).locks
        self.assertEqual((locks.slots, locks.nodes), ({"Weapon 1"}, frozenset()))
        seven = player.own("Leap", "Gem", more="Passives in Radius can be Allocated without being connected to your tree")
        jewel = own.with_nodes(own.nodes | self.data.tree.connect(1, [302])).with_jewel(302, seven)
        locks = self.search(jewel).locks
        self.assertEqual((locks.slots, locks.nodes), ({302}, {302}))
        # Two-handed weapon and offhand: only a passive we do not know can allow that.
        both = own.with_item("Weapon 2", Item("Orb"))
        locks = self.search(both).locks
        self.assertEqual((locks.slots, locks.nodes), ({"Weapon 1", "Weapon 2"}, {300}))
        for build in (own.with_item("Weapon 1", staff), jewel, both):
            result = self.improve(build, 1500).best.build
            for slot in self.search(build).locks.slots:
                where = dict((*build.items, *build.jewels)), dict((*result.items, *result.jewels))
                self.assertTrue(same_item(where[0][slot], where[1][slot]))

    def test_what_the_calculator_does_not_count_stays(self):
        """Taking it out looks free, and what comes instead looks better. In the game it is not."""
        ring = player.own("Quiet Ring", "Band", rarity="UNIQUE", unique="Twin Band")
        own = world.fit_by_hand().with_item("Ring 1", ring).with_item("Ring 2", player.own("Old Loop", "Band"))
        for blind in (False, True):
            for node in (300, 408, 220):            # keystone, ascendancy notable, ordinary notable
                world.EFFECTS[node] = {} if blind else world.EFFECTS[node]
            self.assertIn(220, own.nodes)
            home = Home(self.data, self.goal, own)
            names = home.lock_unseen(Evaluator([player.Engine(self.data)], self.goal))
            self.assertEqual(names, ["Mind Well", "Seer 3", "Twin Band"] if blind else ["Twin Band"])
            self.assertEqual((home.locks.nodes, home.locks.slots), ({300, 408} if blind else set(), {"Ring 1"}))
        said = []
        result = self.improve(own, log=said.append).best.build
        self.assertLessEqual({300, 408}, result.nodes)
        self.assertNotIn(220, result.nodes, "an ordinary one has to be worth its points")
        self.assertEqual(result.item("Ring 1"), ring)
        self.assertNotEqual(result.item("Ring 2"), own.item("Ring 2"))
        self.assertIn("not counted by Path of Building, so it stays: Mind Well, Seer 3, Twin Band", said)

    def test_a_jewel_the_calculator_does_not_count(self):
        jewel = player.own("Quiet Stone", "Gem", rarity="UNIQUE", unique="Quiet Stone")
        nodes = world.fit_by_hand().nodes | self.data.tree.connect(1, [302])
        for item, stays in ((jewel, True), (player.own("Pebble", "Gem"), False)):
            own = world.fit_by_hand().with_nodes(nodes).with_jewel(302, item)
            self.assertEqual(dict(self.improve(own, 1500).best.build.jewels).get(302) == item, stays)

    def test_two_weapons(self):
        self.data.bases["Rod"] = Base("Rod", "Weapon", "Sceptre", craftable=False)
        self.data.bases["Reed"] = Base("Reed", "Offhand", "Quiver")
        for main, other, fits in (("Ash Wand", "Rod", True), ("Club", "Club", True), ("Ash Wand", "Club", False),
                                  ("Old Staff", "Rod", False), ("Ash Wand", "Orb", True), ("Old Staff", "Orb", False),
                                  ("Ash Wand", "Reed", False)):
            self.assertEqual(self.data.hands_fit(Item(main), Item(other)), fits, (main, other))
        self.assertTrue(self.data.hands_fit(Item("Ash Wand"), None))
        self.assertFalse(self.data.hands_fit(None, Item("Rod")))
        wand = weak().with_item("Weapon 2", player.own("Stick", "Rod"))
        search = self.search(wand)
        self.assertIsNotNone(gear.place(search, wand, "Weapon 1", self.data.plain("Ash Wand")).item("Weapon 2"))
        self.assertIsNone(gear.place(search, wand, "Weapon 1", self.data.plain("Old Staff")).item("Weapon 2"))


class Steps(Case):
    """From one given build to another, without a search."""

    def route(self, start: Build, aim: Build):
        self.evaluate = Evaluator([player.Engine(self.data)], self.goal)
        begin = State(start, self.evaluate(start))
        steps = _Route(self.evaluate, Home(self.data, self.goal, start), aim).steps(begin)
        now = begin
        for step in steps:
            self.assertIs(step.before, now)
            self.assertGreater(step.after.score, now.score * 1.0099)
            self.assertEqual(check(self.data, step.after.build, self.goal, start), [])
            now = step.after
        return steps

    def branch(self, build, *notables):
        """The build with more passives, for as many points as they take."""
        return build.with_nodes(build.nodes | self.data.tree.connect(1, notables))

    def heart(self, build):
        return build.with_item("Amulet", Item("Pendant", "UNIQUE", "Frozen Heart"))

    def test_what_only_pays_off_together_is_one_step(self):
        """Frozen Heart halves the damage without two cold passives, which do nothing alone."""
        start = replace(world.fit_by_hand(), level=80)
        start = start.with_nodes(start.nodes - {212, 213, 214, 227, 228, 229, 242, 243, 244, 257, 258, 259})
        aim = self.heart(self.branch(start, 214, 259))
        self.assertLess(self.data.tree.cost(self.data.split(aim)[0]), self.data.points(80)[0])
        ring = {n for n in aim.nodes - start.nodes if n < 200}
        steps = self.route(start.with_nodes(start.nodes | ring), aim)
        self.assertEqual([(s.kind, s.where, s.also) for s in steps], [("item", "Amulet", (("tree", ""),))])
        self.assertEqual(steps[-1].after.build, aim)

    def test_a_pair_takes_nothing_else_along(self):
        start = replace(world.fit_by_hand(), level=80)
        start = start.with_nodes(start.nodes | set(range(100, 140)))
        start = start.with_nodes(start.nodes - {212, 213, 214, 227, 228, 229, 242, 243, 244, 257, 258, 259})
        aim = self.heart(self.branch(start, 214, 259))
        # worth less than one percent, so it is in no step at all
        aim = aim.with_item("Boots", replace(aim.item("Boots"), affixes=(Affix("Mana3"), Affix("Life2"), Affix("Light3"))))
        aim = aim.with_item("Helmet", replace(aim.item("Helmet"), affixes=aim.item("Helmet").affixes[::-1]))
        steps = self.route(start, aim)
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0].after.build.item("Boots"), start.item("Boots"))
        self.assertEqual(steps[0].after.build.item("Helmet"), start.item("Helmet"))

    def test_the_best_comes_first(self):
        start = world.fit_by_hand()
        aim = start
        start = start.with_main(Group("Bolt")).with_item("Ring 1", Item("Band")).with_buffs(())
        steps = self.route(start, aim)
        self.assertEqual([(s.kind, s.where) for s in steps],
                         [("supports", "Bolt"), ("buffs", "Mana Song"), ("item", "Ring 1"), ("buffs", "Doom")])
        self.assertEqual(steps[-1].after.build, aim)

    def test_what_costs_nothing_comes_before_a_trade(self):
        """The amulet brings the most score, but for a quarter of the damage."""
        aim = world.fit_by_hand()
        aim = aim.with_item("Amulet", Item("Pendant", affixes=tuple(Affix(m) for m in ("Life3", "Fire3", "Cold3", "Light3"))))
        plain = {"Helmet": ("Mana3", "Life3"), "Body Armour": ("Mana3", "Life3", "Light3")}
        for slot, mods in plain.items():
            aim = aim.with_item(slot, replace(aim.item(slot), affixes=tuple(Affix(m) for m in mods)))
        start = aim.with_buffs(aim.buffs[:1]).with_item("Amulet", world.fit_by_hand().item("Amulet")) \
            .with_item("Boots", Item("Shoes", affixes=(Affix("Light3"),)))
        steps = self.route(start, aim)
        changed = [(s.after.verdict.dps / s.before.verdict.dps, s.after.verdict.ehp / s.before.verdict.ehp) for s in steps]
        self.assertEqual([s.where for s in steps], ["Doom", "Boots", "Amulet"])
        self.assertLess(changed[-1][0], 0.95)
        self.assertGreater(min(min(c) for c in changed[:-1]), 0.95)
        alone = self.evaluate(start.with_item("Amulet", aim.item("Amulet"))).score
        self.assertGreater(alone, steps[0].after.score, "by score alone it would be the first")

    def test_a_step_has_to_show(self):
        """More score, but neither damage nor effective HP: only if a minimum is reached that was missed."""
        class Engine(player.Engine):
            def measure(self, build, goal):
                return replace(super().measure(build, goal), **now[len(build.item("Helmet").runes)])

        start = world.fit_by_hand()
        start = start.with_item("Helmet", replace(start.item("Helmet"), runes=()))
        aim = start.with_item("Helmet", replace(start.item("Helmet"), runes=("Odd Rune",)))
        fire, chaos, ehp = [{"resists": (r, 75, 75)} for r in (74, 75)], [{"chaos_resist": r} for r in (28, 30)], \
            [{"ehp": e} for e in (19_850, 20_040)]
        for now, goal, there in ((fire, Goal(must_resist=70), False), (fire, Goal(must_resist=75), True),
                                 (chaos, Goal(min_chaos_resist=31), False), (chaos, Goal(min_chaos_resist=30), True),
                                 (ehp, Goal(min_ehp=21_000), False), (ehp, Goal(min_ehp=20_000), True),
                                 ([{"missing_attributes": 2}, {}], Goal(), True)):
            with self.subTest(now, goal=goal):
                evaluate = Evaluator([Engine(self.data)], goal)
                self.assertGreater(evaluate(aim).score, 1.01 * evaluate(start).score)
                steps = _Route(evaluate, Home(self.data, goal, start), aim).steps(State(start, evaluate(start)))
                self.assertEqual([s.kind for s in steps], ["runes"] * there)

    def test_the_tree_in_independent_parts(self):
        start = world.fit_by_hand()
        start = start.with_nodes(start.nodes | set(range(100, 126)))
        aim = self.branch(start, 202, 208, 217)
        steps = self.route(start, aim)
        self.assertEqual({s.kind for s in steps}, {"tree"})
        self.assertGreater(len(steps), 1)
        self.assertEqual(steps[-1].after.build.nodes, aim.nodes)

    def test_weak_parts_of_the_tree_are_one_step(self):
        start = world.fit_by_hand().with_nodes(range(100, 112))
        small = {200, 203, 206, 209, 215}
        steps = self.route(start, start.with_nodes(start.nodes | small))
        self.assertEqual([len(s.after.build.nodes - s.before.build.nodes) for s in steps], [5])

    def test_nothing_impossible_on_the_way(self):
        """Wand and focus to staff, and a rune that may be worn once moves to another item."""
        start = world.fit_by_hand()
        wand = start.with_item("Weapon 1", Item("Ash Wand")).with_item("Weapon 2", Item("Orb", affixes=(Affix("Life2"),)))
        first = self.route(wand, start)[0]
        self.assertEqual((first.kind, first.where, first.also), ("item", "Weapon 1", (("item", "Weapon 2"),)))
        self.data.rune_limits["Iron"] = ("one", 1)
        aim = start.with_item("Weapon 1", replace(start.item("Weapon 1"), runes=("Iron",)))
        start = start.with_item("Weapon 1", replace(start.item("Weapon 1"), runes=())) \
            .with_item("Helmet", replace(start.item("Helmet"), runes=("Iron",)))
        self.assertEqual([(s.kind, s.where, s.also) for s in self.route(start, aim)],
                         [("runes", "Weapon 1", (("runes", "Helmet"),))])

    def test_three_changes_that_need_each_other(self):
        """Too much Spirit and a curse too many, only all three together make it a legal build."""
        self.data.skills["Loud Song"] = replace(self.data.skills["War Song"], name="Loud Song")
        aim = world.fit_by_hand()
        start = aim.with_buffs((*aim.buffs, *(Group(s, role="buff") for s in ("War Song", "Loud Song", "Hex"))))
        # and one that has nothing to do with it
        start = start.with_item("Boots", Item("Shoes"))
        steps = self.route(start, aim)
        self.assertEqual([s.kind for s in steps], ["buffs", "item"])
        self.assertEqual(steps[0].also, (("buffs", "Loud Song"), ("buffs", "Hex")))

    def test_no_step_leaves_attributes_missing(self):
        """The wand needs what only the new ring gives. Alone it would be the best step."""
        class Engine(player.Engine):
            def measure(self, build, goal):
                needs = 5 if "Inc3" in str(build.item("Weapon 1")) else 0
                have = 5 if "Attr" in str(build.item("Ring 1")) else 0
                return replace(super().measure(build, goal), missing_attributes=max(0, needs - have))

        start = weak().with_item("Ring 1", Item("Band"))
        aim = start.with_item("Weapon 1", Item("Old Staff", affixes=(Affix("Inc3"), Affix("Crit2")))) \
            .with_item("Ring 1", Item("Band", affixes=(Affix("Attr1"), Affix("Life1"))))
        evaluate = Evaluator([Engine(self.data)], self.goal)
        steps = _Route(evaluate, Home(self.data, self.goal, start), aim).steps(State(start, evaluate(start)))
        self.assertGreater(evaluate(start.with_item("Weapon 1", aim.item("Weapon 1"))).score, 1.5 * steps[0].after.score)
        self.assertEqual([s.where for s in steps], ["Ring 1", "Weapon 1"])


class Prices(Case):
    def test_an_attribute_passive_that_comes_back(self):
        own = world.fit_by_hand().with_choice("attributes", 104, "Strength").with_choice("attributes", 108, "Dexterity") \
            .with_choice("attributes", 112, "Dexterity")
        less = own.with_nodes(own.nodes - {104})
        self.assertEqual(dict(tree.with_path(self.search(own), less, (104,))[0].attributes)[104], "Strength")

    def test_every_change_costs(self):
        own = player.build()
        home = Home(self.data, self.goal, own)
        self.assertEqual(home.changes(own), 0)
        amulet = own.item("Amulet")
        for build, count in (
                (own.with_item("Boots", Item("Shoes")), 1), (own.with_item("Amulet", replace(amulet, anoint="Honed")), 1),
                (own.with_item("Amulet", replace(amulet, runes=("Iron",), anoint="")), 2), (own.with_jewel(302, Item("Gem")), 1),
                (own.with_nodes(own.nodes - {131}), 0.1), (own.with_nodes(own.nodes | {302}), 0),
                (own.with_choice("options", 406, "Ice"), 0.1), (own.with_buffs(own.buffs[1:]), 0.5)):
            self.assertAlmostEqual(home.changes(build), count)

    def test_of_two_equal_trees_the_one_the_player_has(self):
        """Two branches do the same, and there are points for one."""
        own = world.fit_by_hand()
        for node in (200, 201, 202):
            world.EFFECTS[node + 3] = world.EFFECTS[node]
        search = self.search(own)
        less = own.nodes - {200, 201, 202, 203, 204, 205}
        spent = self.data.tree.cost(self.data.split(own.with_nodes(less))[0]) + 3
        self.data.points = lambda level: (spent, 8)
        one, two = (own.with_nodes(less | {200, 201, 202}), own.with_nodes(less | {203, 204, 205}))
        for mine, other in ((one, two), (two, one)):
            search = self.search(mine)
            self.assertGreater(search.state(mine).score, search.state(other).score)
            self.assertEqual(changes.back(search, search.state(other)).build.nodes, mine.nodes)


class Program(Case):
    def test_the_whole_way_with_the_real_search(self):
        with tempfile.TemporaryDirectory() as folder:
            file, root = Path(folder) / "build.txt", Path(folder) / "guides"
            file.write_text(player.saved(player.build()))
            with mock.patch.dict(sys.modules, {"buildfinder.importer": SimpleNamespace(read=player.read)}), \
                    mock.patch.dict(EFFORTS, quick=1500), mock.patch.object(improving, "load", player.backend), \
                    redirect_stdout(StringIO()):
                code = program.main(["improve", str(file), "--folder", str(root), "--effort", "quick"])
            info = jobs.read(root, "bolt-60-improved-1")
            steps = jobs.read_json(root / "bolt-60-improved-1" / "steps.json")
        self.assertEqual((code, info["state"], info["problems"]), (0, "done", []))
        self.assertGreater(len(steps), 5)
        self.assertGreater(info["dps"], 5 * info["start_dps"])


if __name__ == "__main__":
    unittest.main()
