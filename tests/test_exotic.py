"""What is hard to get: Runeforged and Runemastered bases, and affixes that only the Genesis tree gives.

The invented game always has some of it. So the pinned searches in test_search.py prove that nothing
changes as long as nobody allows it."""
import re
import unittest
from dataclasses import replace

from buildfinder import guide, jobs, uniques
from buildfinder.check import check
from buildfinder.evaluator import Evaluator
from buildfinder.gamedata import Forged, Unique
from buildfinder.model import Affix, Goal, Item
from buildfinder.search import frugal
from buildfinder.search.core import Search
from buildfinder.search.finder import Effort, Finder

from . import world

OFF, ON = Goal(budget="any"), Goal(budget="any", exotic=True)
RING = Item("Band", affixes=(Affix("Grown1"),))
CAP = Item("Runeforged Cap")
BELT = Item("Runemastered Sash", "UNIQUE", "Rich Belt")


def hard(data, build) -> set[str]:
    """Slots with something that is hard to get."""
    return {slot for slot, i in build.all_items() if data.bases[i.base].forged_from or any(a.mod in data.born.get(i.base, ()) for a in i.affixes)}


class Exotic(unittest.TestCase):
    def setUp(self):
        self.data, self.build = world.make_data(), world.fit_by_hand()

    def test_rules_with_and_without_the_option(self):
        for slot, item in (("Ring 1", RING), ("Helmet", CAP), ("Belt", BELT)):
            with self.subTest(item.title):
                worn = self.build.with_item(slot, item)
                self.assertEqual([self.data.item_allowed(item, goal) for goal in (None, OFF, ON)], [False, False, True])
                self.assertEqual(check(self.data, worn, ON), [])
                for goal in (OFF, None):
                    self.assertTrue(any(p.startswith(slot) for p in check(self.data, worn, goal)))
        offered = [{b.name for b in self.data.bases_for("Helmet", self.build, goal)} for goal in (None, OFF, ON)]
        self.assertEqual(offered, [{"Cap"}, {"Cap"}, {"Cap", "Runeforged Cap"}])
        self.assertEqual([b.name for b in self.data.bases_for("Belt", self.build, ON)], ["Sash"], "the other one exists only for a unique")

    def test_a_base_for_uniques_gets_no_affixes_and_no_other_unique(self):
        for item in (Item("Runemastered Sash", affixes=(Affix("Life3"),)), Item("Runemastered Sash"), replace(BELT, unique="Frozen Heart")):
            self.assertNotEqual(check(self.data, self.build.with_item("Belt", item), ON), [])

    def test_the_two_branches_never_share_a_ring(self):
        both = Item("Band", affixes=(Affix("Grown1"), Affix("Called1")))
        self.assertFalse(self.data.item_allowed(both, ON))
        self.assertIn("Ring 1: affixes from two branches of the Genesis tree", check(self.data, self.build.with_item("Ring 1", both), ON))

    def test_limits_for_good_affixes_hold_for_these_too(self):
        self.assertEqual({m.id for m in self.data.rollable("Band", 60, ON).values()} - {m.id for m in self.data.rollable("Band", 60).values()},
                         {"Grown2", "Called2"})
        self.assertTrue(self.data.is_good("Band", self.data.mods["Grown2"]))
        self.assertEqual(self.data.ordinary("Band", self.data.mods["Grown2"], 60).id, "Grown1")
        two = Item("Band", affixes=(Affix("Grown2"), Affix("Mana3")))
        self.assertTrue(any("2 affixes of a good tier" in p for p in check(self.data, self.build.with_item("Ring 1", two), replace(ON, budget="cheap"))))

    def test_a_forged_unique_has_a_price_of_its_own(self):
        def offered(goal):
            return {i.base for i in self.data.uniques_for("Belt", self.build, goal)}

        self.assertEqual((offered(OFF), offered(ON)), ({"Sash"}, {"Sash", "Runemastered Sash"}))
        self.assertEqual(offered(replace(ON, price=350.0)), {"Sash"})
        self.assertIn("Belt: Rich Belt is too expensive", check(self.data, self.build.with_item("Belt", BELT), replace(ON, price=350.0)))
        self.data.uniques["Rich Belt"] = replace(self.data.uniques["Rich Belt"], forged=(Forged("Runemastered Sash", 2),))
        self.assertEqual(offered(replace(ON, price=5000.0)), {"Sash"}, "nobody knows the price")
        self.assertEqual(guide.costs(self.data, self.build.with_item("Belt", BELT))[0], ("Rich Belt (Runemastered Sash)", None))

    def test_a_search_finds_them_only_if_allowed_and_the_guide_names_them(self):
        found = {}
        for goal in (OFF, ON):
            evaluate = Evaluator([world.ToyEngine(self.data)], goal)
            result = Finder(self.data, evaluate, "Bolt", 60, ascendancies=["Seer"], effort=Effort(300, 300, 3000, 1)).run()
            best = result.best.build
            self.assertEqual(check(self.data, best, goal), [])
            found[goal.exotic] = result.best.score, hard(self.data, best)
            text = guide.write(self.data, evaluate, result)
            marked = set(re.findall(r"^- \*\*([^:]+):\*\* .*hard to get", text, re.M))
            self.assertEqual(marked, hard(self.data, best))
        self.assertEqual(found[False][1], set())
        self.assertLessEqual({"Helmet", "Belt"}, found[True][1])
        self.assertTrue({"Ring 1", "Ring 2"} & found[True][1])
        self.assertGreater(found[True][0], found[False][0])

    def test_the_cheap_version_has_none_of_it(self):
        worn = self.build.with_item("Ring 1", replace(RING, affixes=(*RING.affixes, Affix("Life2")))).with_item("Helmet", CAP).with_item("Belt", BELT)
        goal = jobs.frugal_goal(self.data, ON)
        self.assertFalse(goal.exotic)
        less = frugal.reduced(Search(self.data, Evaluator([world.ToyEngine(self.data)], goal)), worn)
        self.assertEqual(hard(self.data, less), set())
        self.assertEqual((less.item("Helmet").base, less.item("Ring 1").affixes), ("Cap", (Affix("Life2"),)))
        self.assertEqual(check(self.data, less, goal), [])

    def test_the_option_reaches_the_search(self):
        self.assertFalse(jobs.Request.parse({"skill": "Bolt"}).goal().exotic)
        self.assertTrue(jobs.Request.parse({"skill": "Bolt", "exotic": True}).goal().exotic)
        self.assertIn("exotic", jobs.SHARED)
        with self.assertRaises(ValueError):
            jobs.Request.parse({"skill": "Bolt", "exotic": "yes"})


class Texts(unittest.TestCase):
    """The text of a unique lists its other bases, as Path of Building writes it."""

    RAW = "\n".join((
        "Rarity: UNIQUE", "Old Strap", "Heavy Belt", "Base Variant: Regular Base", "Base Variant: Runemastered: more Ward",
        "Base Variant: Runemastered: more Life", "Base Type Id: 2=Belts/Nine1", "Base Type Id: 3=Belts/Nine2", "Selected Base Variant: 1",
        "{base:1}Heavy Belt", "{base:2,3}Runemastered Heavy Belt", "Implicits: 3", "{base:1,2,3}{range:0.5}(20-30)% increased Stun Threshold",
        "{base:2}{range:1}+(10-20) to maximum Runic Ward", "{base:3}{range:1}+(30-40) to maximum Life", "+5 to Strength"))

    def test_each_base_shows_its_own_lines_with_middle_rolls(self):
        strap = Unique("Old Strap", "Heavy Belt", raw=self.RAW)
        common = ["(20-30)% increased Stun Threshold", "+5 to Strength"]
        self.assertEqual(uniques.lines(strap, ()), common)
        self.assertEqual(uniques.lines(strap, (), 2), [common[0], "+(10-20) to maximum Runic Ward", common[1]])
        self.assertEqual(uniques.lines(strap, (), 3), [common[0], "+(30-40) to maximum Life", common[1]])
        self.assertEqual(uniques.resolved(strap, ()), self.RAW)
        other = uniques.resolved(strap, (), 3)
        self.assertIn("Selected Base Variant: 3", other)
        self.assertIn("{base:3}{range:0.5}+(30-40)", other)


if __name__ == "__main__":
    unittest.main()
