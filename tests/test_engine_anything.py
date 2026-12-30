"""Many different builds, put together at random: nothing may crash or give a number that is none.

A search tries hundreds of thousands of builds, and one error ends it. Skipped when Path of Building is not there.
"""
import math
import random
import unittest

from buildfinder.backend import BackendMissing
from buildfinder.engine import backend
from buildfinder.model import Build, Goal, Group, Item
from buildfinder.realism import judge

BACKEND = None
# skill, weapon, ascendancy, gem that uses it, what the player uses meanwhile, what he uses beside it
STARTS = (
    ("Boneshatter", "Two Hand Mace", "Titan", "", (), ("Armour Breaker", "Berserk", "War Banner")),
    ("Lightning Arrow", "Bow", "Deadeye", "", (), ("Barrage", "Trinity")),
    ("Comet", "Wand", "Infernalist", "", (), ("Living Bomb", "Mana Tempest", "Powered by Verisium")),
    ("Eviscerate", "One Hand Sword", "Smith of Kitava", "", (), ("Engage", "Charge Regulation")),
    ("Falling Thunder", "Quarterstaff", "Invoker", "", (), ("Siphoning Strike", "Charged Staff")),
    ("Skeletal Sniper", "Sceptre", "Infernalist", "", (), ("Pain Offering",)),
    ("Earthquake", "Two Hand Mace", "Warbringer", "Ancestral Warrior Totem", ("Perfect Strike", "Perfected Endurance"), ()),
    ("Comet", "Wand", "Lich", "Cast on Critical", ("Arc",), ()),
    ("Firestorm", "Staff", "Stormweaver", "Spell Totem", ("Spark",), ()),
    ("Dark Consequences", "Wand", "Lich", "Doedre's Undoing", (), ()),
    ("Explosive Concoction", "", "Pathfinder", "", (), ()),
    ("Ice Strike", "Quarterstaff", "Acolyte of Chayula", "", (), ("Scavenged Plating", "Jagged Edge")),
)


def setUpModule():
    global BACKEND
    try:
        BACKEND = backend(1)
    except BackendMissing as error:
        raise unittest.SkipTest(str(error))


def tearDownModule():
    if BACKEND:
        BACKEND.engines[0].close()


class Anything(unittest.TestCase):
    def setUp(self):
        self.data, self.engine, self.goal = BACKEND.data, BACKEND.engines[0], Goal()

    def start(self, skill, weapon, ascendancy, trigger, source, helpers) -> Build:
        info = self.data.skills[skill]
        groups = [Group(skill, part=info.usable[0], trigger=trigger, count=0 if info.minion else 1)]
        groups += [Group(source[0], tuple(source[1:]), role="source")] if source else []
        build = Build(self.data.classes[ascendancy], ascendancy, 90, (*groups, *(Group(h, role="buff") for h in helpers)))
        if weapon:
            base = max((b for b in self.data.bases.values() if b.weapon == weapon and b.craftable and b.level_req <= 90),
                       key=lambda b: (b.level_req, b.name))
            build = build.with_item("Weapon 1", Item(base.name))
        return build

    def measure(self, name, build):
        verdict = judge(self.engine.measure(build, self.goal), self.goal)
        facts = verdict.facts
        for number in (verdict.dps, verdict.ehp, verdict.score, facts.mana_cost, facts.life_cost, facts.busy):
            self.assertTrue(math.isfinite(number) and number >= 0, name)
        self.assertLessEqual(facts.busy, 1, name)
        self.assertGreater(max(facts.max_hits), 0, f"{name}: the largest hits got lost, so the defence counts as nothing")

    def test_supports_everywhere(self):
        """Those that Path of Building does not calculate have rules of their own, each of them is tried."""
        special = ("Armour Break II", "Enduring Impact II", "Perfected Endurance", "Charge Profusion II", "Perpetual Charge",
                   "Rage III", "Rageforged II", "Medved's Felling", "Extraction", "Atziri's Impatience", "Guatelitzi's Ablation")
        dice = random.Random(1)
        for start in STARTS:
            build = self.start(*start)
            for index, group in enumerate(build.groups):
                names = self.data.supports_for(group.skill, 90, self.goal, "" if group.trigger == "Doedre's Undoing" else group.trigger)
                for name in [n for n in special if n in names] + dice.sample(names, min(5, len(names))):
                    with self.subTest(build=start[0], used_by=start[3], group=group.skill, support=name):
                        self.measure(name, build.with_group(index, group.with_supports([*group.supports[:1], name])))

    def test_whatever_somebody_wears_takes_and_uses(self):
        dice, slots = random.Random(2), {"Weapon": "Weapon 1", "Offhand": "Weapon 2", "Ring": "Ring 1"}
        uniques = sorted(self.data.uniques.values(), key=lambda u: u.name)
        nodes = [n for _, n in sorted(self.data.tree.nodes.items()) if n.kind in ("notable", "keystone") and not n.options]
        for start in STARTS:
            build = self.start(*start)
            for _ in range(8):
                now, unique = build, dice.choice(uniques)
                slot = self.data.bases[unique.base].slot
                if slot != "Jewel":
                    choice = unique.choices[0] if unique.choices else unique.pool[:1]
                    now = now.with_item(slots.get(slot, slot), Item(unique.base, "UNIQUE", unique.name, choices=choice))
                now = now.with_nodes({n.id for n in dice.sample(nodes, 6)})
                helper = dice.choice(self.data.buffs(90, {g.skill for g in now.groups}))
                now = now.with_buffs((*now.buffs, Group(helper, role="buff")))
                with self.subTest(build=start[0], used_by=start[3], unique=unique.name, helper=helper, nodes=sorted(now.nodes)):
                    self.measure(unique.name, now)


if __name__ == "__main__":
    unittest.main()
