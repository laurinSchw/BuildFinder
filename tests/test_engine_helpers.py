"""What a player does beside the main skill: charges for totems, curses, buffs that have to be renewed.

Skipped when Path of Building is not there.
"""
import json
import unittest
from dataclasses import replace
from pathlib import Path

from buildfinder.backend import BackendMissing
from buildfinder import realism
from buildfinder.check import check
from buildfinder.engine import backend
from buildfinder.evaluator import Evaluator
from buildfinder.model import Build, Goal, Group, Item
from buildfinder.search import buffs, tree
from buildfinder.search.core import Search
from buildfinder.search.finder import Finder
from buildfinder.search.gear import craft, place, places
from tests.test_engine_mechanics import Mechanics

BACKEND = None


def setUpModule():
    global BACKEND
    try:
        BACKEND = backend(1)
    except BackendMissing as error:
        raise unittest.SkipTest(str(error))


def tearDownModule():
    if BACKEND:
        BACKEND.engines[0].close()


class Helpers(Mechanics):
    def setUp(self):
        self.data, self.engine, self.goal = BACKEND.data, BACKEND.engines[0], Goal()

    def measure(self, build):
        return self.engine.measure(build, self.goal)

    def wearing(self, build, name, slot="Body Armour"):
        return build.with_item(slot, Item(self.data.uniques[name].base, "UNIQUE", name))


class ChargeTotems(Helpers):
    def totem(self, skill, by, source, supports=(), more=()):
        build = self.user(skill)
        return build.with_main(replace(build.main, trigger=by, supports=tuple(more))).with_buffs(
            (Group(source, tuple(supports), role="source"),))

    def test_without_charges_there_is_almost_no_totem(self):
        build = self.totem("Earthquake", "Ancestral Warrior Totem", "Perfect Strike")
        self.assertLess(self.measure(build).extra["totems"]["count"], 0.1)

    def test_every_totem_costs_three_charges(self):
        build = self.totem("Earthquake", "Ancestral Warrior Totem", "Perfect Strike", ["Perfected Endurance"])
        raw = self.measure(build).extra
        totems, rate = raw["totems"], raw["chargeRates"]["Endurance"]
        self.assertGreater(rate, 0.1)
        self.assertLessEqual(rate, 0.5 * 0.75 + 1e-6)               # half a strike a second, three of four in time
        self.assertAlmostEqual(totems["count"], totems["lasts"] * rate / 3 / (1 + rate / 3 * totems["place"]), 4)

    def test_warriors_rest_after_their_strike(self):
        alone = self.user("Earthquake")
        build = self.totem("Earthquake", "Ancestral Warrior Totem", "Perfect Strike", ["Perfected Endurance"])
        raw = self.measure(build).extra
        one = sum(s["dps"] for s in raw["sources"]) / raw["totems"]["count"]
        self.assertLess(one, 0.7 * sum(s["dps"] for s in self.measure(alone).extra["sources"]))

    def test_supports_can_keep_or_double_charges(self):
        plain = self.totem("Earthquake", "Ancestral Warrior Totem", "Perfect Strike", ["Perfected Endurance"])
        more = self.totem("Earthquake", "Ancestral Warrior Totem", "Perfect Strike",
                          ["Perfected Endurance", "Charge Profusion I"])
        kept = self.totem("Earthquake", "Ancestral Warrior Totem", "Perfect Strike", ["Perfected Endurance"],
                          ["Perpetual Charge"])
        count = self.measure(plain).extra["totems"]["count"]
        for build in (more, kept):
            self.assertGreater(self.measure(build).extra["totems"]["count"], 1.2 * count)

    def test_hits_of_the_totem_bring_no_charges(self):
        build = self.wearing(self.totem("Comet", "Spell Totem", "Arc"), "Voll's Protector")
        with_arc = self.measure(build).extra["chargeRates"]["Power"]
        self.assertGreater(with_arc, 0)
        self.assertGreater(with_arc, self.measure(build.with_buffs(())).extra["chargeRates"]["Power"])
        self.assertEqual(self.measure(build.with_buffs(())).extra["chargeRates"]["Power"], 0)

    def test_the_player_pays_for_both(self):
        build = self.totem("Comet", "Spell Totem", "Arc")
        alone = self.user("Arc").with_item("Weapon 1", build.item("Weapon 1"))
        self.assertGreater(self.measure(build).mana_cost, 0.9 * self.measure(alone).mana_cost)

    def test_only_what_the_totem_can_use(self):
        for name, skill in self.data.skills.items():
            for totem in ("Spell Totem", "Ancestral Warrior Totem"):
                if totem in skill.triggers:
                    with self.subTest(skill=name, totem=totem):
                        self.assertTrue(skill.shown)
        self.assertIn("Spell Totem", self.data.skills["Comet"].triggers)
        self.assertNotIn("Spell Totem", self.data.skills["Frost Bomb"].triggers)        # has a cooldown
        self.assertNotIn("Ancestral Warrior Totem", self.data.skills["Perfect Strike"].triggers)    # is channelled

    def test_the_rules_allow_it_only_with_a_source(self):
        build = self.totem("Earthquake", "Ancestral Warrior Totem", "Perfect Strike", ["Perfected Endurance"])
        self.assertFalse([p for p in check(self.data, build) if "trigger" in p or "Totem" in p])
        self.assertTrue([p for p in check(self.data, build.with_buffs(())) if "trigger" in p])
        wrong = self.totem("Earthquake", "Ancestral Warrior Totem", "Eviscerate")
        self.assertTrue([p for p in check(self.data, wrong) if "trigger" in p])


class Curses(Helpers):
    def test_a_curse_by_hand_costs_time_and_mana(self):
        plain, cursed = self.user("Comet"), self.user("Comet", "Elemental Weakness")
        one, two = self.judge(plain), self.judge(cursed)
        self.assertGreater(two.facts.busy, 0.03)
        self.assertLess(two.facts.busy, 0.12)
        self.assertGreater(two.facts.mana_cost, one.facts.mana_cost)
        self.assertGreater(two.dps, 1.2 * one.dps)

    def test_blasphemy_costs_spirit_instead(self):
        build = self.user("Comet")
        build = build.with_buffs((Group("Elemental Weakness", role="buff", trigger="Blasphemy"),))
        facts = self.measure(build)
        self.assertEqual(facts.busy, 0)
        self.assertGreater(facts.spirit_used, 40)
        self.assertEqual(facts.curses, 1)
        self.assertGreater(self.judge(build).raw_dps, 1.1 * self.judge(self.user("Comet")).raw_dps)

    def test_both_together_are_two_curses(self):
        build = self.user("Comet").with_buffs((Group("Elemental Weakness", role="buff", trigger="Blasphemy"),
                                               Group("Despair", role="buff")))
        self.assertEqual(self.measure(build).curses, 2)
        self.assertTrue(self.judge(build).problems)

    def test_one_blasphemy_is_enough(self):
        aura = Group("Elemental Weakness", role="buff", trigger="Blasphemy")
        build = self.user("Comet").with_buffs((aura, replace(aura, skill="Despair")))
        self.assertIn("two Blasphemy gems", check(self.data, build))
        self.assertFalse([p for p in check(self.data, build.with_buffs((aura,))) if "Blasphemy" in p])
        for skill in ("Archmage", "Freezing Mark"):
            self.assertTrue(check(self.data, build.with_buffs((replace(aura, skill=skill),))))

    def test_the_search_offers_both_ways(self):
        search = Search(self.data, Evaluator([self.engine], self.goal))
        by_hand = Group("Despair", ("Heightened Curse",), role="buff")
        build = self.user("Comet").with_buffs((by_hand,))
        aura, = buffs.as_aura(search, build, by_hand)
        self.assertEqual((aura.trigger, aura.supports), ("Blasphemy", ("Heightened Curse",)))
        self.assertEqual(buffs.as_aura(search, build.with_buffs((aura,)), aura), [by_hand])
        self.assertFalse(buffs.as_aura(search, build.with_buffs((aura,)), Group("Enfeeble", role="buff")))
        self.assertFalse(buffs.as_aura(search, build, Group("Archmage", role="buff")))

    def test_minions_do_not_wait_for_the_player(self):
        build = self.user("Skeletal Sniper", "Despair", ascendancy="Infernalist")
        verdict = self.judge(build)
        self.assertGreater(verdict.facts.busy, 0)
        self.assertNotIn("busy", {c.rule for c in verdict.corrections})


class Renewed(Helpers):
    def test_a_mana_tempest_eats_mana(self):
        one, two = self.judge(self.user("Comet")), self.judge(self.user("Comet", "Mana Tempest"))
        self.assertGreater(two.raw_dps, 1.5 * one.raw_dps)
        self.assertGreater(two.facts.mana_cost, 1.5 * one.facts.mana_cost)
        self.assertGreater(two.facts.busy, 0.05)

    def test_soul_offering_needs_a_skeleton(self):
        build = self.user("Comet", "Soul Offering")
        self.assertEqual(dict(self.measure(build).helpers)["Soul Offering"], 0)
        sceptre = next(b for b in self.data.bases.values() if b.weapon == "Sceptre" and "Skeletal Warrior" in b.implicit)
        wand = replace(build, items=(("Weapon 1", Item(self.base("Wand"))), ("Weapon 2", Item(sceptre.name))))
        self.assertGreater(dict(self.measure(wand).helpers)["Soul Offering"], 0.5)

    def test_charged_staff_holds_what_critical_hits_bring(self):
        build = self.wearing(self.user("Ice Strike", "Charged Staff"), "Voll's Protector")
        facts = self.measure(build)
        rate, share = facts.extra["chargeRates"]["Power"], dict(facts.helpers)["Charged Staff"]
        self.assertGreater(rate, 0)
        self.assertAlmostEqual(share, min(1, rate * 7.2), 2)        # six seconds each, 20 % quality
        self.assertEqual(facts.charges, ())                         # the staff took them all
        self.assertGreater(facts.extra["sources"][0]["dps"], self.measure(self.wearing(self.user("Ice Strike"), "Voll's Protector")).extra["sources"][0]["dps"])

    def test_without_charges_the_staff_stays_empty(self):
        self.assertEqual(dict(self.measure(self.user("Ice Strike", "Charged Staff")).helpers)["Charged Staff"], 0)

    def test_siphoning_strike_needs_a_shocked_enemy(self):
        cold, shock = (self.measure(self.user(s, "Siphoning Strike")).extra["chargeRates"]["Power"]
                       for s in ("Ice Strike", "Falling Thunder"))
        self.assertEqual(cold, 0)
        self.assertGreater(shock, 0)
        self.assertLessEqual(shock, 0.25)

    def test_the_weapon_decides_what_is_offered(self):
        self.assertIn("Charged Staff", self.data.buffs(90, (), "Quarterstaff"))
        self.assertNotIn("Charged Staff", self.data.buffs(90, (), "Wand"))
        build = self.user("Comet", "Charged Staff").with_item("Weapon 1", Item(self.base("Wand")))
        self.assertIn("Charged Staff does not work with a Wand", check(self.data, build))


class Infusions(Helpers):
    RUNE = "Perfect Ward Rune"

    def warded(self, skill, *helpers, nodes=()):
        """With Runic Ward from runes in the armour."""
        build = self.user(skill, *helpers, ascendancy="Stormweaver")
        for slot in ("Helmet", "Body Armour", "Gloves", "Boots"):
            base = max((b for b in self.data.bases.values() if b.slot == slot and b.craftable and not b.forged_from and b.level_req <= 90),
                       key=lambda b: (b.level_req, b.name))
            build = build.with_item(slot, Item(base.name, runes=(self.RUNE,) * base.sockets))
        return build.with_nodes({n.id for n in self.data.tree.nodes.values() if n.name in nodes})

    def test_verisium_costs_runic_ward(self):
        without = self.measure(self.user("Comet", "Powered by Verisium"))
        self.assertEqual((without.infused, without.extra["beside"]), (0, []))
        facts = self.measure(self.warded("Comet", "Powered by Verisium"))
        one, = facts.extra["beside"]
        self.assertEqual(one["makes"], "any")
        self.assertGreater(4 * one["every"], 5)                 # cannot be used more often than its cooldown
        self.assertAlmostEqual(facts.infused, 1 / one["every"] / (facts.extra["speed"] * (1 - facts.busy)), 3)

    def test_spent_ward_protects_nobody(self):
        self.assertLess(self.measure(self.warded("Comet", "Powered by Verisium")).ehp,
                        0.95 * self.measure(self.warded("Comet")).ehp)

    def supported(self, build, *supports):
        return replace(build, groups=(replace(build.main, supports=supports), *build.groups[1:]))

    def test_supports_that_cost_runic_ward(self):
        for support in ("Scouring Flame", "Runic Extraction"):
            with self.subTest(support=support):
                plain, costly = self.warded("Comet"), self.supported(self.warded("Comet"), support)
                facts = self.measure(costly)
                self.assertEqual(self.measure(plain).ward_cost, 0)
                self.assertGreater(facts.ward_cost, 0)
                self.assertLess(facts.ehp, 0.95 * self.measure(plain).ehp, "ward that is spent protects nobody")

    def test_nobody_casts_without_the_ward_for_it(self):
        bare = self.judge(self.supported(self.user("Comet"), "Scouring Flame"))
        self.assertEqual(bare.facts.ward_gain, 0)
        self.assertLess(bare.dps, 0.02 * bare.raw_dps)
        warded = self.judge(self.supported(self.warded("Comet"), "Scouring Flame"))
        self.assertLess(warded.facts.ward_gain, warded.facts.ward_cost)
        paid = [c for c in warded.corrections if c.rule == "sustain"]
        self.assertAlmostEqual(paid[0].factor, warded.facts.ward_gain / warded.facts.ward_cost, 3)
        self.assertGreater(warded.dps, bare.dps)

    def test_a_cost_that_nobody_counts_is_not_offered(self):
        self.assertIn("Scouring Flame", self.data.supports)
        self.assertNotIn("Derange", self.data.supports)

    def test_the_same_ward_is_not_spent_twice(self):
        both = self.measure(self.supported(self.warded("Comet", "Powered by Verisium"), "Scouring Flame"))
        self.assertEqual((both.infused, both.extra["beside"]), (0, []))

        for skill in ("Comet", "Spark", "Ice Nova", "Ball Lightning", "Arc", "Frost Darts", "Ember Fusillade", "Firestorm"):
            with self.subTest(skill=skill):
                plain, infused = (self.judge(self.warded(skill, *more)) for more in ((), ("Powered by Verisium",)))
                self.assertGreater(infused.facts.infused, 0.03)
                self.assertGreater(infused.raw_dps, 1.01 * plain.raw_dps)

    def test_a_storm_needs_one_of_each_kind(self):
        facts = self.measure(self.warded("Firestorm", "Powered by Verisium"))
        self.assertEqual({s.name.split(":")[0] for s in facts.sources} & {"Ice Bolts", "Lightning Bolts"},
                         {"Ice Bolts", "Lightning Bolts"})
        cold = self.measure(self.warded("Firestorm", "Frost Bomb"))
        self.assertNotIn("Lightning Bolts: hit", {s.name for s in cold.sources})

    def test_passives_for_infusions(self):
        plain = self.measure(self.warded("Comet", "Powered by Verisium"))
        kept = self.measure(self.warded("Comet", "Powered by Verisium", nodes=("Everlasting Infusions",)))
        self.assertAlmostEqual(kept.infused, plain.infused / 0.9, 3)
        self.assertGreater(sum(s.dps for s in self.measure(self.warded(
            "Comet", "Powered by Verisium", nodes=("Empowering Infusions",))).sources), 1.1 * sum(s.dps for s in plain.sources))
        other = self.measure(self.warded("Comet", "Frost Bomb", nodes=("Refracted Infusion",)))
        self.assertGreater(other.infused, 0)                    # every second time it is a fire infusion as well
        self.assertEqual(self.measure(self.warded("Comet", "Frost Bomb")).infused, 0)

    def test_consumed_infusions_make_power_charges(self):
        rate = self.measure(self.warded("Comet", "Powered by Verisium", nodes=("Infusion of Power",))).extra["chargeRates"]["Power"]
        self.assertGreater(rate, 0.1)
        self.assertEqual(self.measure(self.warded("Comet", nodes=("Infusion of Power",))).extra["chargeRates"]["Power"], 0)

    def test_siphon_elements_needs_an_ailment(self):
        makes = {one["makes"] for one in self.measure(self.warded("Fireball", "Siphon Elements")).extra["beside"]}
        self.assertEqual(makes, {"fire"})


class States(Helpers):
    """Buffs that Path of Building only counts when somebody types in how far they have grown."""

    def damage(self, build):
        return sum(s.dps for s in self.measure(build).sources)

    def taking(self, build, *names):
        return build.with_nodes({n.id for n in self.data.tree.nodes.values() if n.name in names})

    def test_rage_comes_with_melee_hits(self):
        plain, rage = self.user("Boneshatter"), self.user("Boneshatter", supports=["Rage I"])
        self.assertIsNone(self.measure(plain).extra.get("rage"))
        self.assertEqual(self.measure(rage).extra["rage"], 30)
        self.assertGreater(self.damage(rage), 1.25 * self.damage(plain))
        node = self.taking(plain, "Bestial Rage")
        self.assertEqual(self.measure(node).extra["rage"], 30)

    def test_arrows_bring_no_rage(self):
        bow = self.taking(self.user("Lightning Arrow", ascendancy="Deadeye"), "Bestial Rage")
        self.assertFalse(self.measure(bow).extra.get("rage"))
        self.assertEqual(self.measure(self.user("Lightning Arrow", "Eternal Rage", ascendancy="Deadeye")).extra["rage"], 30)

    def test_berserk_costs_life(self):
        calm, mad = (self.measure(self.user("Boneshatter", *more, supports=["Rage I"])) for more in ((), ("Berserk",)))
        self.assertGreater(sum(s.dps for s in mad.sources), 1.1 * sum(s.dps for s in calm.sources))
        self.assertGreater(mad.life_cost, calm.life_cost + 0.02 * mad.life)

    def test_a_banner_needs_glory_from_attacks(self):
        share = lambda skill, **more: dict(self.measure(self.user(skill, "War Banner", **more)).helpers)["War Banner"]
        self.assertEqual(share("Comet"), 0)
        self.assertEqual(share("Lightning Arrow", ascendancy="Deadeye"), 1)
        slow = share("Boneshatter")
        self.assertTrue(0.3 < slow < 1, slow)
        with_more = self.taking(self.user("Boneshatter", "War Banner"), "Banner Glory Gained")
        self.assertGreater(dict(self.measure(with_more).helpers)["War Banner"], slow)

    def test_a_banner_costs_all_its_spirit(self):
        facts = self.measure(self.user("Boneshatter", "War Banner"))
        self.assertGreater(facts.spirit_used, 26)
        self.assertGreater(facts.busy, 0)

    def test_only_one_banner_stands(self):
        build = self.user("Boneshatter", "War Banner", "Defiance Banner")
        self.assertIn("only one banner can stand", check(self.data, build))
        self.assertFalse([p for p in check(self.data, self.user("Boneshatter", "War Banner")) if "banner" in p])
        search = Search(self.data, Evaluator([self.engine], self.goal))
        self.assertNotIn("Defiance Banner", buffs.offered(search, self.user("Boneshatter", "War Banner")))

    def test_trinity_grows_with_every_strong_element(self):
        one = self.user("Comet", "Trinity")
        self.assertEqual(self.measure(one).extra["states"]["Multiplier:ResonanceCount"], 100)
        physical = self.user("Boneshatter", "Trinity")
        self.assertEqual(self.measure(physical).extra["states"]["Multiplier:ResonanceCount"], 0)

    def test_broken_armour_comes_and_goes(self):
        plain, broken = (self.measure(self.user("Boneshatter", *more)) for more in ((), ("Armour Breaker",)))
        self.assertGreater(sum(s.dps for s in broken.sources), sum(s.dps for s in plain.sources))
        self.assertTrue(0.7 < broken.extra["broken"] < 1)
        self.assertGreater(broken.busy, 0.05)
        plated = self.measure(self.user("Boneshatter", "Armour Breaker", "Scavenged Plating"))
        self.assertTrue(0.4 < dict(plated.helpers)["Scavenged Plating"] < 0.7)
        self.assertEqual(dict(self.measure(self.user("Boneshatter", "Scavenged Plating")).helpers)["Scavenged Plating"], 0)

    def test_what_helps_for_a_moment_helps_no_longer_against_broken_armour(self):
        breaker = self.user("Boneshatter", "Armour Breaker")
        alone = sum(s.dps for s in self.measure(breaker).sources)
        for mark in ("Sniper's Mark", "Voltaic Mark"):
            facts = self.measure(self.user("Boneshatter", "Armour Breaker", mark))
            self.assertEqual(dict(facts.helpers).get(mark, 0), 0)
            self.assertAlmostEqual(sum(s.dps for s in facts.sources) / alone, 1, 3, mark)

    def test_several_that_help_for_a_part_of_the_time(self):
        """A second one that never works once brought the first one back in full, so the search added it."""
        witch = self.taking(self.user("Comet", ascendancy="Infernalist"), "Demonic Possession")
        for build, sets in ((self.user("Boneshatter", "Armour Breaker"), (("War Banner", "Voltaic Mark"), ("War Banner", "Scavenged Plating", "Pain Offering"))),
                            (self.user("Lightning Arrow"), (("Voltaic Mark", "Pain Offering"), ("Freezing Mark", "Dread Banner", "Pain Offering"))),
                            (witch, (("Voltaic Mark", "Dread Banner"),))):
            for names in sets:
                with self.subTest(skill=build.main.skill, names=names):
                    one, other = (self.measure(build.with_buffs((*build.buffs, *(Group(n, role="buff") for n in order))))
                                  for order in (names, names[::-1]))
                    self.assertEqual(sorted(one.helpers), sorted(other.helpers))
                    self.assertAlmostEqual(sum(s.dps for s in one.sources) / sum(s.dps for s in other.sources), 1, 6)
                    self.assertAlmostEqual(one.ehp / other.ehp, 1, 6)
                    never = [n for n, share in one.helpers if share == 0 and n in names]
                    self.assertTrue(never)
                    fewer = [Group(n, role="buff") for n in names if n not in never]
                    without = self.measure(build.with_buffs((*build.buffs, *fewer)))
                    self.assertAlmostEqual(sum(s.dps for s in one.sources) / sum(s.dps for s in without.sources), 1, 6)

    def test_no_minion_survives_minion_pact(self):
        plain = self.taking(self.user("Lightning Arrow", ascendancy="Deadeye"), "Mirage Deadeye")
        self.assertAlmostEqual(self.damage(plain.with_group(0, plain.main.with_supports(["Minion Pact II"]))) / self.damage(plain), 1, 6)

    def test_a_sigil_wants_mana_to_be_spent(self):
        staff = next(b for b in self.data.bases.values() if "Sigil of Power" in b.implicit)
        facts = self.measure(self.user("Comet").with_item("Weapon 1", Item(staff.name)))
        self.assertTrue(0.1 < dict(facts.helpers)["Sigil of Power"] < 0.9)
        self.assertGreater(facts.busy, 0)

    def test_a_breach_has_two_purple_flames(self):
        monk = self.user("Ice Strike", ascendancy="Acolyte of Chayula")
        self.assertGreater(self.damage(self.taking(monk, "Waking Dream")), 1.1 * self.damage(monk))

    def test_demon_form_only_if_it_is_worth_half_of_the_life(self):
        witch = self.user("Comet", ascendancy="Infernalist")
        weak = self.measure(self.taking(witch, "Demonic Possession"))
        self.assertEqual((dict(weak.helpers)["Demon Form"], round(weak.ehp)), (0, round(self.measure(witch).ehp)))
        # with a lot of energy shield the life does not matter much
        for slot in ("Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Ring 1", "Ring 2"):
            bases = [b for b in self.data.bases.values() if b.slot == slot.split(" 1")[0].split(" 2")[0] and b.craftable and not b.forged_from
                     and b.level_req <= 90 and ("int_armour" in b.tags or slot[0] in "AR")]
            base = max(bases, key=lambda b: b.level_req)
            shield = [m for m in self.data.rollable(base.name, 90).values() if "Energy Shield" in "".join(m.lines)]
            witch = witch.with_item(slot, Item(base.name, affixes=tuple(self.data.affix(m) for m in shield[:3])))
        strong = self.measure(self.taking(witch, "Demonic Possession"))
        self.assertTrue(0 < dict(strong.helpers)["Demon Form"] < 1)
        self.assertLess(strong.ehp, self.measure(witch).ehp)
        self.assertGreater(sum(s.dps for s in strong.sources), 1.05 * self.damage(witch))
        # another one beside it, that never works or for a part of the time
        demon = self.taking(witch, "Demonic Possession")
        marked, banner = (self.measure(demon.with_buffs([Group(n, role="buff")])) for n in ("Voltaic Mark", "Dread Banner"))
        self.assertEqual((marked.helpers, round(marked.ehp)), ((*strong.helpers, ("Voltaic Mark", 0)), round(strong.ehp)))
        self.assertAlmostEqual(sum(s.dps for s in marked.sources) / sum(s.dps for s in strong.sources), 1, 3)
        self.assertTrue(0 < dict(banner.helpers)["Demon Form"] < 1)

    def test_chaos_inoculation_and_attacks_have_no_demon_form(self):
        keystone = self.taking(self.user("Comet", ascendancy="Infernalist"), "Demonic Possession", "Chaos Inoculation")
        self.assertEqual(dict(self.measure(keystone).helpers)["Demon Form"], 0)
        attack = self.taking(self.user("Boneshatter", ascendancy="Infernalist"), "Demonic Possession")
        self.assertEqual(dict(self.measure(attack).helpers)["Demon Form"], 0)


class Eviscerate(Helpers):
    def swordsman(self, *helpers, parry=True, supports=()):
        sword = max((b for b in self.data.bases.values() if b.weapon == "One Hand Sword" and b.craftable
                     and b.level_req <= 90 and ("Parry" in b.implicit) == parry), key=lambda b: (b.level_req, b.name))
        return self.user("Eviscerate", *helpers, supports=supports).with_item("Weapon 1", Item(sword.name))

    def test_engage_brings_three_charges_for_every_parry(self):
        alone, engage = (self.judge(self.swordsman(*more)) for more in ((), ("Engage",)))
        self.assertAlmostEqual(engage.facts.extra["chargeRates"]["Frenzy"], 0.75, 3)
        self.assertGreater(engage.dps, 2.5 * alone.dps)
        self.assertTrue(0.2 < engage.facts.busy < 0.6)

    def test_waiting_for_charges_is_no_lost_time(self):
        verdict = self.judge(self.swordsman("Engage"))
        source = verdict.facts.sources[0]
        self.assertAlmostEqual(verdict.dps / verdict.raw_dps, 3 * 0.75 / source.uses_per_second, 1)

    def test_all_charges_go_into_one_burst(self):
        facts = self.measure(self.swordsman("Engage"))
        self.assertEqual(facts.charges, ())
        self.assertGreater(facts.extra["speed"], 5)                 # nine strikes in a row, not one after a break

    def test_who_cannot_parry_does_it_with_the_second_weapon_set(self):
        two_handed = max((b for b in self.data.bases.values() if b.weapon == "Two Hand Sword" and b.craftable
                          and b.level_req <= 90 and "Parry" not in b.implicit), key=lambda b: b.level_req)
        facts = self.measure(self.user("Eviscerate", "Engage").with_item("Weapon 1", Item(two_handed.name)))
        self.assertAlmostEqual(facts.extra["chargeRates"]["Frenzy"], 0.75, 3)
        self.assertFalse(facts.extra["parries"])
        mace = self.measure(self.user("Sunder", "Engage"))
        self.assertEqual(mace.extra["chargeRates"]["Frenzy"], 0, "Engage needs a sword")

    def test_bleeding_ends_before_the_next_charge(self):
        verdict = self.judge(self.swordsman(supports=["Bleed III"]))
        bleed = next(s for s in verdict.facts.sources if s.name == "bleed")
        burst, lands = verdict.facts.extra["burst"], verdict.facts.extra["hitChance"] / 100
        self.assertIn(burst, (3, 9), "one charge after the other or three at once, whatever is better")
        self.assertAlmostEqual(bleed.burst, burst * lands)
        why = {c.rule: c.factor for c in verdict.corrections if c.target == "bleed"}
        there = bleed.duration + (burst - 1) / verdict.facts.extra["speed"]
        self.assertAlmostEqual(why.get("luck", 1), min(1, there / (4 * burst / 3)), 2)
        engage = self.measure(self.swordsman("Engage", supports=["Bleed III"]))
        self.assertEqual(engage.extra["burst"], 9, "Engage brings three at once, and Eviscerate takes them all")
        self.assertLess(why["roll"], 1, "fewer critical hits to choose from than Path of Building thinks")

    def test_supports_keep_or_add_charges(self):
        plain = self.judge(self.swordsman("Engage"))
        kept = self.judge(self.swordsman("Engage", supports=["Perpetual Charge"]))
        self.assertGreater(kept.dps, 1.2 * plain.dps)
        build = self.swordsman("Engage")
        more = self.judge(build.with_group(1, build.groups[1].with_supports(["Charge Profusion I"])))
        self.assertAlmostEqual(more.dps / plain.dps, 1, 1, "Engage brings three, and nobody can have a fourth")
        luckier = self.judge(build.with_nodes({n.id for n in self.data.tree.nodes.values() if n.name == "Savagery"}))
        self.assertGreater(luckier.facts.extra["chargeRates"]["Frenzy"], 1.1 * plain.facts.extra["chargeRates"]["Frenzy"])
        self.assertAlmostEqual(luckier.facts.extra["paid"], plain.facts.extra["paid"], 3, "the additional charge is lost as well")

    def test_path_of_building_shows_what_we_calculated_with(self):
        """Once the import code had none of it, and showed 154k DPS for a build with 896k."""
        for build, settings in ((self.user("Ice Nova", "Frost Bomb", "Withering Presence"), ('name="multiplierWitheredStackCount"',)),
                                (self.user("Boneshatter", supports=["Rage I"]), ('name="multiplierRage"',))):
            with self.subTest(build.main.skill):
                before = self.judge(build)
                xml = self.engine.save(build, self.goal)
                for setting in settings:
                    self.assertIn(setting, xml)
                self.assertEqual(self.judge(build).dps, before.dps, "the settings are gone again")
                again = realism.judge(self.engine.measure_xml(xml, self.goal, build.main.skill), self.goal)
                self.assertAlmostEqual(again.dps / before.dps, 1, 3, "and nobody counts them twice")
        rarely = self.engine.save(self.user("Ice Nova", "Frost Bomb"), self.goal)
        always = rarely.replace('grantedEffect="IceNovaPlayer" index="1"', 'grantedEffect="IceNovaPlayer" index="2"')
        self.assertNotEqual(rarely, always)
        one, other = (self.engine.measure_xml(xml, self.goal, "Ice Nova") for xml in (rarely, always))
        self.assertAlmostEqual(other.infused, one.infused, 6, "choosing the infused version brings no infusions")
        self.assertAlmostEqual(realism.judge(other, self.goal).dps, realism.judge(one, self.goal).dps, 3)


class Pace(Helpers):
    """Path of Building marks many skills as "average damage only". Found with characters nobody had looked at before."""

    def share(self, skill, *helpers, weapon=None):
        build = self.user(skill, *helpers)
        if weapon:
            build = build.with_item("Weapon 1", Item(self.base(weapon)))
        verdict = self.judge(build)
        self.assertGreater(verdict.raw_dps, 0, skill)
        return verdict, [c for c in verdict.corrections if c.rule == "uses"]

    def test_an_ordinary_attack_is_as_fast_as_it_is(self):
        for skill, weapon in (("Charged Slash", "One Hand Sword"), ("Shattering Palm", "Quarterstaff"), ("Leap Slam", "Two Hand Mace")):
            with self.subTest(skill):
                self.assertEqual(self.share(skill, weapon=weapon)[1], [])

    def test_what_is_held_and_released_gathers_all_its_stages(self):
        for skill, weapon, stages, end in (("Flameblast", None, 10, 0.6), ("Supercharged Slam", "Two Hand Mace", 3, 1.0)):
            with self.subTest(skill):
                verdict, limits = self.share(skill, weapon=weapon)
                extra = verdict.facts.extra
                self.assertAlmostEqual(extra["speed"] / extra["hitSpeed"], stages, 1)
                self.assertAlmostEqual(limits[0].factor, extra["holds"] / (extra["holds"] + end), 3, "the end takes time too")
                self.assertAlmostEqual(verdict.facts.mana_cost, extra["manaCost"] * limits[0].factor, 3, "and costs nothing")

    def test_an_infusion_does_not_slow_the_skill_down(self):
        verdict, limits = self.share("Ice Nova", "Frost Bomb")
        self.assertIn("infused", [c.rule for c in verdict.corrections])
        self.assertEqual(limits, [])

    def test_what_something_else_has_to_cause_stays_limited(self):
        self.assertTrue(self.share("Lightning Warp")[1])


class Withered(Helpers):
    def stacks(self, build):
        facts = self.measure(build)
        return (facts.extra.get("states") or {}).get("enemy Multiplier:WitheredStack", 0), facts

    def burning(self, facts):
        return next(s.dps for s in facts.sources if s.name == "ignite")

    def test_the_presence_withers_and_damage_over_time_gains(self):
        plain, helped = self.user("Fireball"), self.user("Fireball", "Withering Presence")
        (none, before), (some, after) = self.stacks(plain), self.stacks(helped)
        self.assertEqual(none, 0)
        self.assertTrue(3 <= some <= 6, "one every 1.4 to 1.8 seconds, for 6 seconds")
        self.assertAlmostEqual(self.burning(after) / self.burning(before), 1 + 0.05 * some, 2)
        hit = [next(s.dps for s in f.sources if s.name == "hit") for f in (before, after)]
        self.assertAlmostEqual(hit[0], hit[1], msg="hits do not gain")

    def test_a_longer_duration_means_more_at_once(self):
        build = self.user("Fireball", "Withering Presence")
        longer = build.with_group(1, build.groups[1].with_supports(["Prolonged Duration II"]))
        self.assertGreater(self.stacks(longer)[0], self.stacks(build)[0])

    def test_with_blackflame_they_stay_while_the_enemy_burns(self):
        build = self.user("Ember Fusillade", "Withering Presence", supports=["Ignite III", "Eternal Flame II"])
        build = build.with_main(replace(build.main, level=45, exact=True))
        worn = self.wearing(build, "Blackflame", "Ring 1")
        self.assertGreater(self.stacks(worn)[0], self.stacks(build)[0])
        self.assertLess(self.stacks(worn)[0], 10, "it takes a while until there are ten")


class ThirdRound(Helpers):
    """Three mistakes that characters nobody had looked at before brought to light."""

    def test_the_bell_rings_while_it_stands(self):
        names = {s.name: s.dps for s in self.measure(self.user("Tempest Bell")).sources}
        self.assertEqual(set(n.split(":")[0] for n in names), {"Impact", "Shockwave"})
        self.assertGreater(names["Shockwave: hit"], names["Impact: hit"])

    def test_a_trap_can_go_off_again(self):
        plain, twice = (self.judge(self.user("Null Trap", supports=s)) for s in ((), ("Rearm II",)))
        self.assertAlmostEqual(twice.dps / plain.dps, 1.35, 1)

    def test_shred_needs_no_item_that_grants_it(self):
        self.assertEqual(self.data.skills["Shred"].granted_by, ())
        facts = self.measure(self.user("Shred"))
        self.assertEqual(facts.problems, ())
        self.assertGreater(facts.sources[0].dps, 0)


class Caused(Helpers):
    """What the own hits cause almost always counts, what they cause now and then does not."""

    def states(self, build):
        facts = self.measure(build)
        return (facts.extra.get("states") or {}), next(s.dps for s in facts.sources if s.name == "hit")

    def passive(self, *words, without=()):
        return next(n for n in self.data.tree.nodes.values() if not n.ascendancy and not n.options and any(
            all(w in s.lower() for w in words) and not any(w in s.lower() for w in without) for s in n.stats))

    def archer(self, *supports, level, nodes=()):
        """A finished build for Lightning Arrow, with a gem level as it pleases."""
        build = Build.from_json(json.loads((Path(__file__).parent / "blood_mage.json").read_text(encoding="utf-8")))
        return replace(build.with_main(replace(build.main, supports=supports, level=level, exact=True)), nodes=build.nodes | set(nodes))

    def test_shock_makes_all_damage_stronger(self):
        weak, strong = (self.states(self.archer("Rapid Attacks II", level=level)) for level in (5, 40))
        self.assertNotIn("enemy Condition:Shocked", weak[0])
        self.assertTrue(strong[0]["enemy Condition:Shocked"])
        self.assertGreaterEqual(strong[0]["enemy ShockVal"], 20)

    def test_critical_hits_happened_recently_if_there_are_many(self):
        node = self.passive("critical", "recently", "damage", without=("haven't", "not"))
        often, supports = "Condition:CritRecently", ("Rapid Attacks II", "Pinpoint Critical")
        self.assertIn(often, self.states(self.archer(*supports, level=20, nodes=(node.id,)))[0])
        self.assertNotIn(often, self.states(self.archer(*supports, level=20))[0], "nobody asks for it")
        self.assertNotIn(often, self.states(self.archer(level=20, nodes=(node.id,)))[0], "18 % at this speed is not enough")

    def test_infernal_step_collects_flames(self):
        build = self.wearing(self.user("Infernal Step"), "Oro's Sacrifice", "Weapon 1")
        self.assertEqual(self.states(build)[0]["Multiplier:SacrificialFlame"], 3)

    def test_nothing_asks_nothing_changes(self):
        """A second calculation takes time, so it only happens if a passive, item or support asks for it."""
        build = self.user("Fireball")
        self.assertEqual(self.states(build.with_main(replace(build.main, level=60, exact=True)))[0], {})


class Exposure(Helpers):
    def hit(self, *supports, skill="Ember Fusillade", level=45):
        build = self.user(skill, supports=supports)
        facts = self.measure(build.with_main(replace(build.main, level=level, exact=True)))
        return next(s.dps for s in facts.sources if s.name == "hit"), (facts.extra.get("states") or {}).get("enemy FireExposure", 0)

    def test_every_ignite_exposes_the_enemy_for_a_while(self):
        (plain, none), (exposed, some) = self.hit(), self.hit("Fire Exposure")
        self.assertEqual((none, some), (0, 30))
        self.assertGreater(exposed, 1.1 * plain)

    def test_who_never_ignites_exposes_nobody(self):
        self.assertEqual(self.hit("Cold Exposure")[1], 0)
        self.assertLess(self.hit("Fire Exposure", level=1)[1], 30)

    def test_the_boss_is_an_enemy_nearby(self):
        """A Knight deals 15 % more damage and takes 15 % less while a single unique enemy is there."""
        lone = next(n for n in self.data.tree.nodes.values() if n.name == "Lead the Crusade")
        build = self.user("Fireball", ascendancy="Knight")
        before = self.measure(build)
        chosen = [self.measure(replace(build, nodes=frozenset((lone.id,)), options=((lone.id, option),))) for option in lone.options]
        self.assertAlmostEqual(max(f.sources[0].dps for f in chosen) / before.sources[0].dps, 1.15, 2)
        self.assertGreater(max(f.ehp for f in chosen), 1.1 * before.ehp)


class Remnants(Helpers):
    def caster(self, *helpers, level=45):
        """Somebody who ignites the enemy and, with a high level, cannot pay for all casts."""
        build = self.user("Ember Fusillade", *helpers)
        return build.with_main(replace(build.main, level=level, exact=True))

    def test_mana_remnants_pay_for_casts_and_cost_time(self):
        before, after = (self.measure(self.caster(*more)) for more in ((), ("Mana Remnants",)))
        self.assertGreater(before.mana_cost, before.mana_gain)
        self.assertGreater(after.extra["fetched"]["mana"], 0)
        self.assertAlmostEqual(after.mana_gain - before.mana_gain, after.extra["fetched"]["mana"], delta=0.05 * after.mana_gain)
        self.assertGreater(after.busy, before.busy)

    def test_reach_and_power_help(self):
        build = self.caster("Mana Remnants")
        plain = self.measure(build)
        strong = self.measure(build.with_group(1, build.groups[1].with_supports(["Remnant Potency"])))
        self.assertAlmostEqual(strong.extra["fetched"]["mana"] / plain.extra["fetched"]["mana"], 1.25, 1)
        far = self.measure(build.with_group(1, build.groups[1].with_supports(["Harmonic Remnants II"])))
        self.assertLess(far.busy, plain.busy)

    def test_nobody_walks_for_mana_that_is_not_needed(self):
        cheap = self.measure(self.caster("Mana Remnants", level=1))
        self.assertLess(cheap.mana_cost, cheap.mana_gain + cheap.flask_mana)
        self.assertIsNone(cheap.extra.get("fetched"))


class FromItems(Helpers):
    """Skills that no gem has. They are only there as long as the item is."""

    def granted(self):
        return {n: s for n, s in self.data.skills.items() if s.granted_by}

    def test_they_know_where_they_come_from(self):
        skills = self.granted()
        self.assertGreater(len(skills), 25)
        self.assertEqual(skills["Fangs of Agnar"].granted_by, ("Agnar",))
        self.assertEqual(skills["Fangs of Agnar"].granted_slot, "Weapon 1")
        self.assertIn("Critical Wand", skills["Chaos Bolt"].granted_by)
        self.assertEqual(skills["Candlemaker's Incinerate"].granted_slot, "Gloves")
        for name, skill in skills.items():
            for giver in skill.granted_by:
                self.assertTrue(giver in self.data.uniques or giver in self.data.bases, (name, giver))

    def test_a_name_means_the_gem_if_there_is_one(self):
        for name in ("Spark", "Ember Fusillade", "Arohongui's Bloodmoon"):
            self.assertEqual(self.data.skills[name].granted_by, ())

    def test_without_the_item_there_is_no_skill(self):
        build = self.user("Chaos Bolt")
        self.assertTrue(self.judge(build).problems)
        self.assertTrue([p for p in check(self.data, build) if "only comes from" in p])
        right = build.with_item("Weapon 1", Item("Critical Wand"))
        self.assertFalse(self.judge(right).problems)
        self.assertGreater(self.judge(right).dps, 0)
        self.assertFalse([p for p in check(self.data, right) if "only comes from" in p])

    def test_only_items_with_the_skill_are_offered(self):
        build = self.user("Fangs of Agnar").with_item("Weapon 1", Item(self.data.uniques["Agnar"].base, "UNIQUE", "Agnar"))
        goal = Goal(budget="high")
        self.assertEqual({i.unique for i in self.data.uniques_for("Weapon 1", build, goal)}, {"Agnar"})
        self.assertEqual(self.data.bases_for("Weapon 1", build), [])
        self.assertIn("Weapon 1", places(Search(self.data, Evaluator([self.engine], goal)), build))
        bolt = self.user("Chaos Bolt").with_item("Weapon 1", Item("Critical Wand"))
        self.assertLessEqual({b.name for b in self.data.bases_for("Weapon 1", bolt)}, set(self.data.skills["Chaos Bolt"].granted_by))

    def test_every_one_that_is_offered_deals_damage(self):
        for name, skill in self.granted().items():
            if not skill.shown:
                continue
            with self.subTest(skill=name):
                finder = Finder(self.data, Evaluator([self.engine], self.goal), name, 90, ascendancies=["Titan"])
                build = self.user(name)
                best = max(self.judge(given.with_main(replace(build.main, part=part))).raw_dps
                           for given in finder._given(finder.search, build)[:3] for part in skill.usable)
                self.assertGreater(best, 0)

    def test_too_expensive_items_are_named(self):
        dear = max((u for u in self.data.uniques.values() if u.grants in self.data.skills and self.data.skills[u.grants].granted_by == (u.name,)
                    and self.data.skills[u.grants].shown), key=lambda u: u.price or 0)
        finder = Finder(self.data, Evaluator([self.engine], Goal(budget="none")), dear.grants, 96, ascendancies=["Titan"])
        with self.assertRaisesRegex(ValueError, f"only comes from {dear.name}"):
            finder.run()


class Jewels(Helpers):
    """Jewels that make the passives around them stronger, and jewels that need no path to some passives."""

    def setUp(self):
        super().setUp()
        self.search = Search(self.data, Evaluator([self.engine], self.goal))
        build = self.user("Comet", ascendancy="Stormweaver")
        tree = self.data.tree
        paths = tree.reach(frozenset(), self.data.start_of(build))
        self.socket = min((len(p), n) for n, p in paths.items() if tree.nodes[n].kind == "socket")[1]
        self.build = build.with_nodes(paths[self.socket])
        for node in self.build.nodes:
            if tree.nodes[node].kind == "attribute":
                self.build = self.build.with_choice("attributes", node, "Intelligence")

    def notable(self, nodes):
        return min(n for n in nodes if self.data.tree.nodes[n].kind == "notable")

    def test_the_circles_and_rings_are_known(self):
        self.assertGreater(len(self.data.near), 35)
        self.assertTrue(all(5 < len(nodes) < 60 for nodes in self.data.near.values()))
        sizes = [len(self.data.rings[self.socket, ring]) for ring in ("Very Small Ring", "Massive Ring")]
        self.assertLess(sizes[0], sizes[1])
        kinds = {self.data.tree.nodes[n].kind for nodes in (*self.data.near.values(), *self.data.rings.values()) for n in nodes}
        self.assertFalse(kinds & {"socket", "start"})

    def test_from_nothing_allows_passives_far_away(self):
        node = self.notable(self.data.near["Crimson Assault"])
        far = self.build.with_nodes(self.build.nodes | {node})
        self.assertFalse(tree.legal(self.search, far))
        self.assertIn("passive tree is not connected", check(self.data, far))
        jewel = Item("Diamond", "UNIQUE", "From Nothing", choices=("Crimson Assault",))
        allowed = far.with_jewel(self.socket, jewel)
        self.assertTrue(tree.legal(self.search, allowed))
        self.assertEqual(check(self.data, allowed), [])
        other = far.with_jewel(self.socket, replace(jewel, choices=("Conduit",)))
        self.assertIn("passive tree is not connected", check(self.data, other))

    def test_a_ring_lies_around_its_own_socket(self):
        nodes = self.data.rings[self.socket, "Massive Ring"] - self.build.nodes
        jewel = Item("Diamond", "UNIQUE", "Controlled Metamorphosis", choices=("Massive Ring",))
        build = self.build.with_nodes(self.build.nodes | {self.notable(nodes)}).with_jewel(self.socket, jewel)
        self.assertTrue(tree.legal(self.search, build))
        self.assertEqual(check(self.data, build), [])

    def test_without_the_jewel_the_passives_are_gone(self):
        node = self.notable(self.data.near["Crimson Assault"])
        build = self.build.with_nodes(self.build.nodes | {node}).with_jewel(
            self.socket, Item("Diamond", "UNIQUE", "From Nothing", choices=("Crimson Assault",)))
        self.assertIn(node, place(self.search, build, 7960 if self.socket != 7960 else 1, None).nodes)
        self.assertEqual(place(self.search, build, self.socket, None).nodes, self.build.nodes)
        cut = dict(tree._cuts(self.search, build, False))
        self.assertNotIn(node, cut[self.socket].nodes)              # the socket goes, and what it allowed goes with it
        self.assertEqual(cut[node].nodes, self.build.nodes)

    def test_the_search_sees_them_without_a_path(self):
        jewel = Item("Diamond", "UNIQUE", "From Nothing", choices=("Crimson Assault",))
        ideas = tree._ideas(self.search, self.build.with_jewel(self.socket, jewel), False, 5)
        node = self.notable(self.data.near["Crimson Assault"])
        self.assertEqual(ideas[node], (node,))
        self.assertNotIn(node, tree._ideas(self.search, self.build, False, 5))

    def test_the_import_code_keeps_them(self):
        near = sorted(n for n in self.data.near["Crimson Assault"] if self.data.tree.nodes[n].kind == "notable")
        build = self.build.with_nodes(self.build.nodes | set(near)).with_jewel(
            self.socket, Item("Diamond", "UNIQUE", "From Nothing", choices=("Crimson Assault",)))
        facts = self.measure(build)
        xml = self.engine.save(build, self.goal)
        self.assertLessEqual(set(near), {n["id"] for n in self.engine.read_xml(xml)["nodes"]})
        again = self.engine.measure_xml(xml, self.goal, "Comet")
        self.assertAlmostEqual(again.extra["combined"], facts.extra["combined"], 3)
        self.assertAlmostEqual(again.ehp, facts.ehp, 1)

    def test_a_time_lost_jewel_strengthens_what_is_around_it(self):
        nodes = self.data.near and frozenset().union(*(self.data.rings[self.socket, r] for r in ("Very Small Ring", "Small Ring")))
        small = {n for n in nodes if self.data.tree.nodes[n].kind == "normal"}
        build = self.build.with_nodes(self.build.nodes | small)
        mods = self.data.rollable("Time-Lost Sapphire", 90)
        damage = next(m for m in mods.values() if "Small Passive" in m.lines[0] and "increased Spell Damage" in m.lines[0])
        jewel = Item("Time-Lost Sapphire", affixes=(self.data.affix(damage),))
        combined = lambda b: self.measure(b).extra["combined"]
        with_it = combined(build.with_jewel(self.socket, jewel))
        self.assertGreater(with_it, combined(build))
        larger = next(m for m in mods.values() if "Upgrades Radius to Medium" in m.lines[0])
        self.assertGreaterEqual(combined(build.with_jewel(self.socket, replace(jewel, affixes=(*jewel.affixes, self.data.affix(larger))))), with_it)

    def test_time_lost_jewels_have_their_own_step_and_are_not_cheap(self):
        names = {b.name for b in self.data.bases_for("Jewel 1", self.build)}
        self.assertLessEqual({"Ruby", "Emerald", "Sapphire"}, names)
        self.assertLessEqual({"Time-Lost Ruby", "Time-Lost Emerald", "Time-Lost Sapphire"}, names)
        self.assertNotIn("Time-Lost Diamond", names)                # only as a unique
        state = self.search.state(self.build)
        made = dict(craft(self.search, state, self.socket).build.jewels).get(self.socket)
        self.assertFalse(made and made.base.startswith("Time-Lost"))
        jewel = self.build.with_jewel(self.socket, Item("Time-Lost Ruby"))
        self.assertTrue([p for p in check(self.data, jewel, Goal(budget="cheap")) if "too expensive" in p])
        self.assertFalse(check(self.data, jewel, Goal(budget="medium")))


class FromPassives(Helpers):
    """Skills that only one ascendancy has."""

    def finder(self, skill, *ascendancies):
        return Finder(self.data, Evaluator([self.engine], self.goal), skill, 90, ascendancies=ascendancies)

    def test_they_know_their_passive(self):
        node, option = self.data.skills["Explosive Concoction"].granted_at[0]
        self.assertEqual(self.data.tree.nodes[node].name, "Brew Concoction")
        self.assertIn(option, self.data.tree.nodes[node].options)
        five = {self.data.skills[f"{kind} Concoction"].granted_at for kind in
                ("Explosive", "Shattering", "Fulminating", "Acidic", "Bleeding")}
        self.assertEqual(len(five), 5)

    def test_only_the_right_class_can_have_them(self):
        plan = self.data.plans[0]
        for skill, owner in (("Explosive Concoction", "Pathfinder"), ("Summon Infernal Hound", "Infernalist"),
                             ("Wild Protector", "Spirit Walker"), ("Manifest Weapon", "Smith of Kitava")):
            with self.subTest(skill=skill):
                finder = self.finder(skill, owner, "Titan")
                self.assertIsNone(finder.start("Titan", plan))
                build, locks = finder.start(owner, plan)
                self.assertTrue(self.data.granted(build))
                self.assertTrue(locks.nodes)
                self.assertFalse([p for p in check(self.data, build) if "grants" in p])
                bare = build.with_nodes(())
                self.assertIn(f"nothing grants {skill}", self.judge(bare).problems)
                self.assertIn(f"no passive grants {skill}", check(self.data, bare))
                armed = finder._armed(finder.search, build, plan)
                self.assertGreater(armed.verdict.raw_dps, 0)

    def test_the_wrong_choice_grants_something_else(self):
        build, _ = self.finder("Explosive Concoction", "Pathfinder").start("Pathfinder", self.data.plans[0])
        node, option = self.data.skills["Bleeding Concoction"].granted_at[0]
        self.assertFalse(self.data.granted(build.with_choice("options", node, option)))

    def test_a_flask_has_only_so_many_charges(self):
        build, _ = self.finder("Explosive Concoction", "Pathfinder").start("Pathfinder", self.data.plans[0])
        plain = self.judge(build)
        self.assertAlmostEqual(plain.facts.sources[0].max_uses_per_second, 0.5, 3)      # 15 throws in 30 seconds
        node = next(n.id for n in self.data.tree.nodes.values() if n.name == "Spring Forest")
        more = self.judge(build.with_nodes(build.nodes | {node}))
        self.assertAlmostEqual(more.facts.sources[0].max_uses_per_second, 0.55, 3)
        self.assertEqual(self.data.bases_for("Weapon 1", build), [])        # thrown with empty hands
        self.assertFalse([p for p in check(self.data, build) if "needs a weapon" in p])


class FromSupports(Helpers):
    """Dark Consequences comes from the support Doedre's Undoing on a curse."""

    def toads(self, *helpers, part=1, supports=()):
        build = self.user("Dark Consequences", *helpers, ascendancy="Lich", part=part, supports=supports)
        wand = self.base("Wand")
        return build.with_main(replace(build.main, trigger="Doedre's Undoing")).with_item("Weapon 1", Item(wand))

    def test_two_areas_with_toads_and_the_time_for_the_curse(self):
        verdict = self.judge(self.toads())
        self.assertGreater(verdict.dps, 1000)
        self.assertAlmostEqual(verdict.facts.extra["speed"], 8, 2)
        self.assertTrue(0.05 < verdict.facts.busy < 0.25)
        self.assertLess(verdict.dps, 0.75 * verdict.raw_dps)        # the enemy does not always stand in both
        self.assertEqual(verdict.facts.curses, 1)
        self.assertTrue(self.judge(self.toads("Enfeeble")).problems)    # a second curse is one too many

    def test_despair_helps_chaos_damage_most(self):
        parts = self.data.skills["Dark Consequences"].parts
        best = max(self.data.skills["Dark Consequences"].usable, key=lambda p: self.judge(self.toads(part=p)).dps)
        self.assertEqual(parts[best - 1], "Despair")

    def test_the_rules_want_the_support(self):
        build = self.toads(supports=["Chaos Mastery"])
        self.assertEqual([p for p in check(self.data, build) if "Dark" in p or "Doedre" in p], [])
        without = build.with_main(replace(build.main, trigger=""))
        self.assertIn("Dark Consequences needs Doedre's Undoing", check(self.data, without))
        self.assertNotIn("Doedre's Undoing", self.data.fits["Dark Consequences"])
        five = build.with_main(build.main.with_supports(self.data.fits["Dark Consequences"][:5]))
        self.assertIn("Dark Consequences has 5 supports", check(self.data, five))

    def test_import_code_and_search(self):
        build = self.toads(supports=["Chaos Mastery"])
        facts = self.measure(build)
        again = self.engine.measure_xml(self.engine.save(build, self.goal), self.goal, "Dark Consequences")
        self.assertAlmostEqual(sum(s.dps for s in again.sources), sum(s.dps for s in facts.sources), 2)
        finder = Finder(self.data, Evaluator([self.engine], self.goal), "Dark Consequences", 90, ascendancies=["Lich"])
        start, _ = finder.start("Lich", self.data.plans[0])
        self.assertEqual(start.main.trigger, "Doedre's Undoing")
        armed = finder._armed(finder.search, start, self.data.plans[0])
        self.assertGreater(armed.score, 0)
        self.assertEqual([p.name for p in self.data.plans_for("Dark Consequences") if p.trigger], [])


class Uniques(Helpers):
    def test_uniques_on_bases_of_their_own_are_offered(self):
        for name in ("Sable Edge", "Liminal Coil", "The Whispering Ice", "Twisted Empyrean"):
            base = self.data.bases[self.data.uniques[name].base]
            self.assertFalse(base.craftable, name)              # nobody finds that base without the unique
            build = self.user("Comet").with_item("Weapon 1", Item(base.name, "UNIQUE", name))
            self.assertFalse(self.measure(build).problems, name)

    def test_drawbacks_nobody_calculates_keep_them_out(self):
        for name in ("Hateforge", "Demon Stitcher", "Reins of the Lord", "Indigon", "Heroic Tragedy"):
            self.assertNotIn(name, self.data.uniques)
        for name in ("Atziri's Step", "Decree of Loyalty", "Skysliver"):    # these only sound bad
            self.assertIn(name, self.data.uniques)

    def test_a_wand_that_loves_curses(self):
        wand = self.user("Comet").with_item("Weapon 1", Item(self.data.uniques["Liminal Coil"].base, "UNIQUE", "Liminal Coil"))
        curses = [Group(c, role="buff") for c in ("Despair", "Enfeeble", "Temporal Chains")]
        one, three = (self.judge(wand.with_buffs(curses[:n])) for n in (1, 3))
        self.assertFalse(three.problems)                        # it knows no limit
        self.assertGreater(three.raw_dps, 1.3 * one.raw_dps)
        self.assertGreater(three.facts.busy, 2.5 * one.facts.busy)


class SupportsWithAPrice(Helpers):
    def test_they_are_offered(self):
        from buildfinder.engine.game import KNOWN_PRICE
        self.assertLessEqual(KNOWN_PRICE, set(self.data.supports))

    def test_extraction_costs_life_for_every_cast(self):
        plain, more = (self.measure(self.user("Comet", supports=s)) for s in ((), ("Extraction",)))
        self.assertGreater(sum(s.dps for s in more.sources), 1.3 * sum(s.dps for s in plain.sources))
        self.assertAlmostEqual(more.life_cost - plain.life_cost, 0.1 * more.life * more.extra["speed"], 1)

    def test_who_has_no_life_cannot_sacrifice_it(self):
        node = {n.id for n in self.data.tree.nodes.values() if n.name == "Chaos Inoculation"}
        build = self.user("Comet", supports=("Extraction",)).with_nodes(node)
        self.assertIn("has no life to sacrifice", self.judge(build).problems)

    def test_rageforged_needs_rage(self):
        none = self.measure(self.user("Boneshatter", supports=("Rageforged I",)))
        self.assertAlmostEqual(sum(s.dps for s in none.sources), sum(s.dps for s in self.measure(self.user("Boneshatter")).sources), 1)
        poor = self.measure(self.user("Boneshatter", supports=("Rageforged I", "Rage I")))
        rich = self.measure(self.user("Boneshatter", supports=("Rageforged I", "Rage I", "Medved's Felling")))
        self.assertTrue(5 < poor.extra["rage"] < 10, poor.extra["rage"])       # 3 Rage for each hit, but 10 for each use
        self.assertGreater(rich.extra["rage"], poor.extra["rage"])
        kept = self.measure(self.user("Boneshatter", supports=("Rage I",)))
        self.assertLess(sum(s.dps for s in poor.sources), 1.35 * sum(s.dps for s in kept.sources))

    def test_rage_comes_twice_a_second_at_most(self):
        quick = {n.id for n in self.data.tree.nodes.values() if n.name == "Attack Speed"}
        fast = self.measure(self.user("Viper Strike", supports=("Rageforged I", "Rage I")).with_nodes(quick))
        speed = fast.extra["speed"]
        self.assertGreater(speed, 2.2)
        self.assertAlmostEqual(fast.extra["rage"], 5 + 5 * 2 * 3 / (10 * speed), 1)       # 3 Rage from two hits, 10 for every use

    def test_medveds_felling_costs_life(self):
        facts = self.measure(self.user("Boneshatter", supports=("Medved's Felling",)))
        self.assertAlmostEqual(facts.life_cost, 0.06 * facts.life * facts.extra["speed"], 1)

    def test_ablation_brings_power_charges(self):
        build = self.user("Skeletal Sniper", "Pain Offering", ascendancy="Infernalist")
        build = build.with_group(1, build.groups[1].with_supports(["Guatelitzi's Ablation"]))
        facts = self.measure(build)
        self.assertAlmostEqual(facts.extra["chargeRates"]["Power"], 0.7 / 4, 3)
        self.assertGreater(facts.life_cost, 0)

    def test_hyrris_draw_makes_attacks_slower(self):
        bow = lambda *s: self.measure(self.user("Lightning Arrow", supports=s, ascendancy="Deadeye")).extra["speed"]
        self.assertAlmostEqual(bow("Hyrri's Draw"), 0.8 * bow(), 2)


if __name__ == "__main__":
    unittest.main()
