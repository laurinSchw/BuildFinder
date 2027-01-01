"""Mechanics of the game that Path of Building counts too high, too low or not at all.

Skipped when Path of Building is not there.
"""
import json
import random
import unittest
from dataclasses import replace
from pathlib import Path

from buildfinder import guide, pobcode
from buildfinder.backend import BackendMissing
from buildfinder.check import check
from buildfinder.engine import backend
from buildfinder.evaluator import Evaluator
from buildfinder.model import Build, Goal, Group, Item
from buildfinder.realism import judge
from buildfinder.search import tree
from buildfinder.search.core import Search, State
from buildfinder.search.finder import Finder, Result, with_source
from buildfinder.search.improve import Improvement

BACKEND = None
# Skills from uniques that nobody is offered yet, because Path of Building does not know a line on them.
NOT_OFFERED = {"Perfect Draw"}


def setUpModule():
    global BACKEND
    try:
        BACKEND = backend(1)
    except BackendMissing as error:
        raise unittest.SkipTest(str(error))


def tearDownModule():
    if BACKEND:
        BACKEND.engines[0].close()


class Mechanics(unittest.TestCase):
    def setUp(self):
        self.data, self.engine = BACKEND.data, BACKEND.engines[0]
        self.goal = Goal()

    def user(self, skill, *helpers, part=None, ascendancy="Titan", supports=()) -> Build:
        """A bare character with a weapon for the skill."""
        info = self.data.skills[skill]
        build = Build(self.data.classes[ascendancy], ascendancy, 90, (
            Group(skill, tuple(supports), part=part or info.usable[0]), *(Group(h, role="buff") for h in helpers)))
        for kind in sorted(info.weapons - {"None"})[-1:]:
            build = build.with_item("Weapon 1", Item(self.base(kind)))
        return build

    def base(self, kind):
        return max((b for b in self.data.bases.values() if b.weapon == kind and b.craftable and b.level_req <= 90),
                   key=lambda b: b.level_req).name

    def judge(self, build):
        return judge(self.engine.measure(build, self.goal), self.goal)


class Parts(Mechanics):
    def test_every_named_part_exists(self):
        from buildfinder.engine.game import IN_TURN, OTHER_PARTS, TOGETHER
        for table in (OTHER_PARTS, TOGETHER, IN_TURN):
            for skill, labels in table.items():
                if skill in NOT_OFFERED:
                    self.assertNotIn(skill, self.data.skills)       # else it is time to take it off the list
                    continue
                self.assertLessEqual(set(labels), set(self.data.skills[skill].parts), skill)
                self.assertTrue(self.data.skills[skill].shown, skill)

    def test_every_searchable_skill_deals_damage_or_needs_something(self):
        """Sandblast once stopped the search because its first part deals no damage."""
        silent = []
        for skill in self.data.skills.values():
            if not skill.shown or skill.monsters:
                continue
            weapons = [Item(self.base(kind)) for kind in sorted(skill.weapons - {"None"})] or [None]
            best = 0
            for weapon in weapons:
                for part in skill.usable:
                    build = self.user(skill.name, part=part).with_item("Weapon 1", weapon)
                    for other in (None, weapon, Item(self.base("Tower Shield")), Item(self.base("Buckler"))):
                        best = best or self.judge(build.with_item("Weapon 2", other)).raw_dps
                if best:
                    break
            if not best:
                silent.append(skill.name)
        self.assertEqual(silent, ["Bitter Dead"], "it needs corpses")

    def test_skills_that_need_something_in_the_other_hand_get_it(self):
        for skill in ("Shield Charge", "Gladiator's Prowess"):
            search = Search(self.data, Evaluator([self.engine], self.goal), random.Random(1))
            finder = Finder(self.data, search.evaluate, skill, 90, ascendancies=["Titan"])
            build = replace(self.user(skill), items=())
            armed = finder._armed(search, build)
            self.assertGreater(armed.score, 0, skill)
            self.assertIsNotNone(armed.build.item("Weapon 2"), skill)

    def test_parts_that_hit_together_add_up(self):
        both = self.user("Earthquake")
        alone = [self.engine.measure(replace(both, groups=(Group("Earthquake", part=p),)), self.goal) for p in (1, 2)]
        hits = {s.name: s.dps for s in alone[0].sources if s.kind == "hit"}
        self.assertEqual(set(hits), {"Impact: hit", "Aftershock: hit"})
        self.assertEqual({s.name: round(s.dps, 6) for s in alone[1].sources if s.kind == "hit"},
                         {name: round(dps, 6) for name, dps in hits.items()})

    def test_a_supercharged_slam_has_one_impact_and_three_aftershocks(self):
        """Path of Building has all four in the number of either part, so only one part may count."""
        raw = self.engine.measure(self.user("Supercharged Slam"), self.goal).extra
        hits = [s for s in raw["sources"] if s["name"].endswith("hit")]
        self.assertEqual(len(hits), 1)
        self.assertEqual(self.data.skills["Supercharged Slam"].blend, ())

    def test_the_third_strike_is_every_third_one(self):
        build = self.user("Ice Strike", ascendancy="Invoker")
        facts = self.engine.measure(build, self.goal)
        hits = {s.name: s for s in facts.sources if s.kind == "hit"}
        normal, third = hits["Normal Strikes: hit"], hits["Third Strike: hit"]
        time = 2 / normal.empowered[3] + 1 / third.empowered[3] if normal.empowered else None
        self.assertIsNone(time, "nothing empowers these")
        speeds = facts.extra["speed"]
        single = {}
        for part in (1, 2):
            skill = self.data.skills.pop("Ice Strike")
            try:                                     # without the table there is only one part
                self.data.skills["Ice Strike"] = replace(skill, blend=())
                raw = self.engine.measure(replace(build, groups=(Group("Ice Strike", part=part),)), self.goal).extra
            finally:
                self.data.skills["Ice Strike"] = skill
            single[part] = raw["sources"][0]["dps"], raw["speed"]
        round_ = 2 / single[1][1] + 1 / single[2][1]
        self.assertAlmostEqual(speeds, 3 / round_)
        self.assertAlmostEqual(normal.dps, single[1][0] * (2 / single[1][1]) / round_)
        self.assertAlmostEqual(third.dps, single[2][0] * (1 / single[2][1]) / round_)

    def test_a_foreign_build_is_counted_the_same_way(self):
        for skill, ascendancy in (("Earthquake", "Titan"), ("Ice Strike", "Invoker"), ("Sandblast", "Titan")):
            build = self.user(skill, ascendancy=ascendancy)
            code = pobcode.encode(self.engine.save(build, self.goal))
            again = self.engine.measure_xml(pobcode.decode(code), self.goal, skill)
            facts = self.engine.measure(build, self.goal)
            self.assertEqual([(s.name, round(s.dps, 3)) for s in again.sources],
                             [(s.name, round(s.dps, 3)) for s in facts.sources], skill)

    def test_a_sand_disk_stays_longer_than_glory_takes(self):
        verdict = self.judge(self.user("Sandblast"))
        self.assertGreater(verdict.dps, 0.95 * verdict.raw_dps)

    def test_the_shockwave_needs_a_stunned_boss(self):
        facts = self.engine.measure(self.user("Boneshatter"), self.goal)
        wave = next(s for s in facts.sources if s.name == "Shockwave: hit")
        self.assertEqual(wave.max_uses_per_second, facts.extra["stuns"])
        self.assertLess(facts.extra["stuns"], 0.2)


class Helpers(Mechanics):
    def archer(self, *helpers):
        return self.user("Lightning Arrow", *helpers, ascendancy="Deadeye").with_item("Weapon 1", Item(self.base("Bow")))

    def test_barrage_helps_one_shot_and_not_all(self):
        without, with_it = self.judge(self.archer()), self.judge(self.archer("Barrage"))
        self.assertGreater(with_it.raw_dps, 2 * without.raw_dps)          # what Path of Building says
        self.assertLess(with_it.dps, 1.25 * without.dps)
        self.assertGreaterEqual(with_it.dps, 0.999 * without.dps)
        self.assertIn("empowered", [c.rule for c in with_it.corrections])

    def test_marks_count_as_often_as_the_boss_is_frozen(self):
        build = self.user("Comet", ascendancy="Stormweaver").with_item("Weapon 1", Item(self.base("Staff")))
        marked = replace(build, groups=(*build.groups, Group("Freezing Mark", role="buff")))
        facts = self.engine.measure(marked, self.goal)
        (name, share), = facts.helpers
        self.assertEqual(name, "Freezing Mark")
        self.assertLess(share, 0.5, "a weak character hardly ever freezes a boss")
        plain = self.judge(build)
        self.assertAlmostEqual(judge(facts, self.goal).dps, plain.dps * (1 + 0.35 * share), delta=0.06 * plain.dps)

    def test_snipers_mark_is_gone_after_one_hit(self):
        build = self.archer()
        marked = replace(build, groups=(*build.groups, Group("Sniper's Mark", role="buff")))
        self.assertAlmostEqual(self.judge(marked).dps, self.judge(build).dps, places=6)

    def test_nothing_stays_switched_off(self):
        build = self.archer("Voltaic Mark", "Barrage")
        first = self.engine.measure(build, self.goal).extra
        self.engine.measure(self.user("Earthquake"), self.goal)
        self.assertEqual(self.engine.measure(build, self.goal).extra, first)

    def test_the_search_offers_them(self):
        self.assertLessEqual({"Barrage", "Freezing Mark", "Voltaic Mark"}, set(self.data.buffs(90)))
        self.assertNotIn("Sniper's Mark", self.data.buffs(90))


class Triggers(Mechanics):
    def caster(self, trigger="Cast on Critical", source="Frostbolt", skill="Comet", supports=()):
        build = self.user(skill, ascendancy="Stormweaver").with_item("Weapon 1", Item(self.base("Staff")))
        main = replace(build.main, trigger=trigger, supports=tuple(supports))
        return with_source(replace(build, groups=(main,)), source)

    def test_the_other_skill_fills_the_gem(self):
        for trigger, source in (("Cast on Critical", "Frostbolt"), ("Cast on Elemental Ailment", "Arc"),
                                ("Elemental Invocation", "Spark")):
            facts = self.engine.measure(self.caster(trigger, source), self.goal)
            self.assertEqual(facts.problems, (), trigger)
            told = facts.extra["trigger"]
            self.assertEqual((told["used"], told["source"], told["works"]), ("Comet", source, True))
            self.assertGreater(told["rate"], 0)
            self.assertAlmostEqual(facts.extra["speed"], told["rate"])
            self.assertGreaterEqual(facts.spirit_used, 60)

    def test_the_player_pays_for_what_he_casts(self):
        build = self.caster()
        alone = replace(build, groups=(replace(build.source, role="main"),))
        self.assertGreaterEqual(self.engine.measure(build, self.goal).mana_cost,
                                self.engine.measure(alone, self.goal).mana_cost)

    def test_without_a_source_nothing_happens(self):
        """Path of Building then calculates as if somebody cast the skill by hand."""
        build = self.caster()
        silent = replace(build, groups=build.groups[:1])
        verdict = self.judge(silent)
        self.assertIn("Cast on Critical does not trigger Comet", verdict.problems)
        self.assertEqual((verdict.dps, verdict.score), (0, 0))
        self.assertIn("nobody knows what triggers the main skill", check(self.data, silent))

    def test_supports_of_the_gem_help_and_there_is_one_socket_less(self):
        offered = self.data.supports_for("Comet", 90, self.goal, "Cast on Critical")
        self.assertIn("Boundless Energy II", offered)
        self.assertNotIn("Boundless Energy II", self.data.supports_for("Comet", 90, self.goal))
        rate = lambda *s: self.engine.measure(self.caster(supports=s), self.goal).extra["trigger"]["rate"]
        self.assertGreater(rate("Boundless Energy II"), 1.1 * rate())
        full = [s for s in ("Concentrated Area", "Cold Attunement", "Elemental Focus", "Considered Casting", "Boundless Energy II")]
        self.assertTrue(any("5 supports" in p for p in check(self.data, self.caster(supports=full))))
        self.assertFalse(any("supports" in p for p in check(self.data, self.caster(supports=full[1:]))))

    def test_import_code_keeps_the_trigger(self):
        build = self.caster(supports=("Boundless Energy II",))
        facts = self.engine.measure(build, self.goal)
        code = pobcode.encode(self.engine.save(build, self.goal))
        again = self.engine.measure_xml(pobcode.decode(code), self.goal, "Comet")
        self.assertAlmostEqual(sum(s.dps for s in again.sources), sum(s.dps for s in facts.sources), places=3)
        self.assertEqual(again.extra["trigger"], facts.extra["trigger"])
        self.assertAlmostEqual(again.mana_cost, facts.mana_cost, places=3)

    def test_the_search_finds_a_source(self):
        self.assertNotIn("Cast on Critical", [p.trigger for p in self.data.plans_for("Lightning Arrow")])
        finder = Finder(self.data, Evaluator([self.engine], self.goal), "Comet", 90, ascendancies=["Stormweaver"])
        plan = next(p for p in self.data.plans_for("Comet") if p.trigger == "Cast on Critical")
        build, _ = finder.start("Stormweaver", plan)
        armed = finder._armed(finder.search, build, plan)
        self.assertGreater(armed.score, 0)
        self.assertTrue(self.data.skills[armed.build.source.skill].charges)
        self.assertFalse([p for p in check(self.data, armed.build, self.goal) if "choice" not in p])


class Charges(Mechanics):
    def critic(self, *items, skill="Lightning Arrow", helpers=()):
        build = self.user(skill, *helpers, ascendancy="Deadeye").with_item("Weapon 1", Item(self.base("Bow")))
        for slot, name in items:
            build = build.with_item(slot, Item(self.data.uniques[name].base, "UNIQUE", name))
        return build

    def test_nobody_has_charges_for_nothing(self):
        self.assertEqual(self.engine.measure(self.critic(), self.goal).charges, ())
        self.assertEqual(self.engine.measure(self.critic(helpers=["Combat Frenzy"]), self.goal).charges, (),
                         "a weak character never freezes a boss")

    def test_charges_come_as_often_as_critical_hits(self):
        """25 % per critical hit, each lasts for 15 seconds."""
        build = replace(self.critic().with_item("Weapon 1", Item(self.base("Crossbow"))), groups=(Group("Rapid Shot"),))
        worn = replace(build, items=(*build.items, *self.critic(("Body Armour", "Voll's Protector")).items[:1]))
        facts = self.engine.measure(worn, self.goal)
        crits = facts.extra["speed"] * facts.extra["hitChance"] / 100 * facts.extra["crit"] / 100
        self.assertEqual(self.engine.measure(build, self.goal).charges, ())
        self.assertGreater(crits, 0)
        self.assertEqual(dict(facts.charges).get("Power", 0), min(3, int(crits * 0.25 * 15)))
        self.assertEqual(self.engine.measure(worn, self.goal).charges, facts.charges)

    def test_eviscerate_needs_a_charge_for_every_use(self):
        for sword, parries in (("Balanced Longsword", True), ("Greatsword", False)):
            build = self.user("Eviscerate").with_item("Weapon 1", Item(sword))
            facts = self.engine.measure(build, self.goal)
            hit = next(s for s in facts.sources if s.kind == "hit")
            self.assertEqual(hit.max_uses_per_second, 3 / 4, "three strikes per charge, one charge in 4 seconds")
            self.assertAlmostEqual(facts.mana_cost, facts.extra["manaCost"] * 0.75 / facts.extra["speed"])
            self.assertEqual(facts.extra["parries"], parries)
            evaluate = Evaluator([self.engine], self.goal)      # the guide sees only what this one remembers
            text = guide.write(self.data, evaluate, Result(State(build, evaluate(build))))
            self.assertIn("Frenzied Riposte", text)
            self.assertEqual("second weapon set" in text, not parries)
            helped = build.with_buffs([Group("Engage", role="buff")])
            text = guide.write(self.data, evaluate, Result(State(helped, evaluate(helped))))
            self.assertIn("Parry the boss about every 4 seconds, then use Engage", text)
            two = helped.with_item("Weapon 1 Swap", Item("Balanced Longsword"))
            for own, told in ((helped, "Your weapon cannot parry"), (two, "If none of your weapons can parry")):
                text = guide.write_improvement(self.data, self.goal, Improvement(State(own, evaluate(own))))
                self.assertIn("- Eviscerate needs Frenzy Charges. Parry the boss about every 4 seconds, then use Engage", text)
                self.assertEqual(told in text, not parries)
        free = self.engine.measure(self.user("Double Strike" if "Double Strike" in self.data.skills else "Cyclone"), self.goal)
        self.assertIsNone(next(s for s in free.sources if s.kind == "hit").max_uses_per_second)

    def spender(self, skill, *items):
        build = self.user(skill, ascendancy="Deadeye")
        for slot, name in items:
            build = build.with_item(slot, Item(self.data.uniques[name].base, "UNIQUE", name))
        return self.engine.measure(build, self.goal)

    VOLL, EGG = ("Body Armour", "Voll's Protector"), ("Amulet", "Serpent's Egg")

    def test_a_charge_is_only_spent_if_there_is_one(self):
        """Falling Thunder fires projectiles with a Power Charge. 25 % per critical hit bring one."""
        self.assertEqual(self.spender("Falling Thunder").charged, 0)
        facts = self.spender("Falling Thunder", self.VOLL)
        self.assertGreater(facts.charged, 0)
        self.assertAlmostEqual(facts.charged, facts.extra["chargeRates"]["Power"] / facts.extra["speed"], places=5)
        self.assertIn("Projectile: hit", [s.name for s in facts.sources])
        self.assertIn("charged", [c.rule for c in judge(facts, self.goal).corrections])

    def test_another_part_comes_in_place_of_the_first(self):
        plain, strong = self.spender("Oil Barrage"), self.spender("Oil Barrage", self.VOLL, self.EGG)
        self.assertEqual([s.name for s in plain.sources], ["hit"])
        self.assertEqual({s.name for s in strong.sources}, {"Base: hit", "Empowered: hit"})

    def test_spent_charges_do_not_pile_up(self):
        """Enough for one that lasts 15 seconds, but the skill spends it."""
        facts = self.spender("Oil Barrage", self.VOLL, self.EGG)
        self.assertGreater(15 * facts.extra["chargeRates"]["Power"], 1)
        self.assertEqual(facts.charges, ())

    def test_serpents_egg_doubles_charges(self):
        one, two = (self.spender("Falling Thunder", *worn).extra for worn in ((self.VOLL,), (self.VOLL, self.EGG)))
        rate = lambda raw: raw["chargeRates"]["Power"] / raw["speed"] / raw["crit"] / raw["hitChance"]
        self.assertAlmostEqual(rate(two) / rate(one), 2, places=5)

    def test_skills_that_are_off_stay_off(self):
        """Also when a skill is calculated several times for its damage parts."""
        build = self.user("Ice Strike", "Elemental Weakness", ascendancy="Invoker")
        xml = self.engine.save(build, self.goal)
        off = xml.replace('<Skill enabled="true"', '<Skill enabled="false"').replace('<Skill enabled="false"', '<Skill enabled="true"', 1)
        self.assertNotEqual(off, xml)
        alone = self.engine.save(self.user("Ice Strike", ascendancy="Invoker"), self.goal)
        off, alone = (judge(self.engine.measure_xml(x, self.goal, "Ice Strike"), self.goal) for x in (off, alone))
        self.assertGreater(self.judge(build).dps, 1.05 * alone.dps)
        self.assertAlmostEqual(off.dps, alone.dps, places=3)
        self.assertEqual(off.facts.spirit_used, alone.facts.spirit_used)

    def test_a_shout_costs_time(self):
        plain, shouting = self.user("Perfect Strike"), self.user("Perfect Strike", "Infernal Cry")
        before, after = self.engine.measure(plain, self.goal), self.engine.measure(shouting, self.goal)
        self.assertEqual(before.busy, 0)
        self.assertGreater(after.busy, 0.03)
        verdict = judge(after, self.goal)
        self.assertGreater(verdict.raw_dps, judge(before, self.goal).raw_dps)
        self.assertIn("busy", [c.rule for c in verdict.corrections])

    def test_heralds_are_offered(self):
        self.assertIn("Herald of Thunder", self.data.buffs(90))
        self.assertIn("Infernal Cry", self.data.buffs(90))


class Totems(Mechanics):
    def test_the_damage_is_that_of_the_totem(self):
        for skill in ("Shockwave Totem", "Siege Ballista", "Artillery Ballista", "Dark Effigy"):
            self.assertTrue(self.data.skills[skill].shown, skill)
            facts = self.engine.measure(self.user(skill), self.goal)
            totems = facts.extra["totems"]
            self.assertEqual((totems["name"], totems["count"]), (skill, 1))
            self.assertGreater(sum(s.dps for s in facts.sources), 0, skill)
            self.assertLess(facts.mana_cost, 15, "somebody raises it every few seconds, not all the time")
            self.assertEqual(facts.problems, ())

    def test_supports_reach_what_the_totem_does(self):
        self.assertIn("Elemental Focus", self.data.fits["Siege Ballista"] + self.data.fits["Fireball"])
        self.assertIn("Concentrated Area", self.data.fits["Shockwave Totem"])
        plain, wide = self.user("Shockwave Totem"), self.user("Shockwave Totem", supports=["Concentrated Area"])
        self.assertGreater(self.judge(wide).dps, 1.1 * self.judge(plain).dps)

    def test_a_cannon_uses_grenades(self):
        build = self.user("Explosive Grenade")
        shot = replace(build, groups=(replace(build.main, trigger="Mortar Cannon"),))
        self.assertIn("used by Mortar Cannon", [p.name for p in self.data.plans_for("Explosive Grenade")])
        self.assertNotIn("used by Mortar Cannon", [p.name for p in self.data.plans_for("Rapid Shot")])
        verdict = self.judge(shot)
        self.assertEqual(verdict.problems, ())
        self.assertGreater(verdict.dps, 1.05 * self.judge(build).dps, "a cannon has a shorter cooldown")
        self.assertEqual([p for p in check(self.data, shot) if "trigger" in p], [])
        code = pobcode.encode(self.engine.save(shot, self.goal))
        again = self.engine.measure_xml(pobcode.decode(code), self.goal, "Explosive Grenade")
        self.assertAlmostEqual(sum(s.dps for s in again.sources), verdict.raw_dps, places=3)


class Minions(Mechanics):
    def summoner(self, skill, *helpers, monster="", part=1, count=0):
        build = Build("Witch", "Infernalist", 90, (Group(skill, count=count, monster=monster, part=part),
                                                    *(Group(h, role="buff") for h in helpers)))
        return build.with_item("Weapon 1", Item(self.base("Sceptre")))

    def test_as_many_as_the_spirit_pays_for(self):
        alone = self.engine.measure(self.summoner("Skeletal Sniper"), self.goal)
        self.assertEqual(alone.problems, ())
        self.assertGreater(alone.minions, 3)
        self.assertLess(alone.spirit - alone.spirit_used, 30, "one more would fit")
        beside = self.engine.measure(self.summoner("Skeletal Sniper", "Grim Feast"), self.goal)
        self.assertLess(beside.minions, alone.minions)
        self.assertLessEqual(beside.spirit_used, beside.spirit)
        fixed = self.engine.measure(self.summoner("Skeletal Sniper", count=int(alone.minions)), self.goal)
        self.assertEqual([round(s.dps, 6) for s in fixed.sources], [round(s.dps, 6) for s in alone.sources])

    def test_the_import_code_says_how_many(self):
        build = self.summoner("Skeletal Sniper")
        facts = self.engine.measure(build, self.goal)
        code = pobcode.encode(self.engine.save(build, self.goal))
        again = self.engine.measure_xml(pobcode.decode(code), self.goal, "Skeletal Sniper")
        self.assertEqual(again.minions, facts.minions)
        self.assertAlmostEqual(sum(s.dps for s in again.sources), sum(s.dps for s in facts.sources), places=3)

    def test_every_offered_minion_deals_damage(self):
        for name, skill in self.data.skills.items():
            # those of an ascendancy have a test of their own
            if skill.minion and skill.shown and name != "Unearth" and not skill.monsters and not skill.granted_at:
                for part in skill.usable:
                    with self.subTest(name, part=part):
                        self.assertGreater(self.judge(self.summoner(name, part=part)).dps, 0)

    def test_spectres_and_companions_have_a_monster(self):
        for name in ("Summon Spectre", "Tamed Companion"):
            kinds = self.data.skills[name].monsters
            self.assertGreater(len({kind for kind, _ in kinds}), 25, name)
            best = max(self.judge(self.summoner(name, monster=kind, part=part)).dps for kind, part in kinds[::6])
            self.assertGreater(best, 0, name)
            self.assertTrue(all(self.data.monsters[kind] for kind, _ in kinds))

    def test_an_offering_needs_a_skeleton(self):
        share = lambda skill, **more: self.engine.measure(self.summoner(skill, "Pain Offering", **more), self.goal).helpers
        self.assertEqual(share("Skeletal Sniper"), (("Pain Offering", 0.7),))
        wolves = self.summoner("Wolf Pack", "Pain Offering")            # the sceptre brings its own skeletons
        self.assertEqual(self.engine.measure(wolves, self.goal).helpers, (("Pain Offering", 0.7),))
        self.assertEqual(self.engine.measure(wolves.with_item("Weapon 1", None), self.goal).helpers, (("Pain Offering", 0),))

    def test_the_search_starts_with_a_monster(self):
        finder = Finder(self.data, Evaluator([self.engine], self.goal), "Tamed Companion", 90, ascendancies=["Infernalist"])
        build, _ = finder.start("Infernalist", self.data.plans_for("Tamed Companion")[0])
        armed = finder._armed(finder.search, build)
        self.assertGreater(armed.score, 0)
        self.assertIn(armed.build.main.monster, self.data.monsters)
        self.assertEqual([p for p in check(self.data, armed.build, self.goal) if "choice" not in p], [])


class Rewards(Mechanics):
    def test_the_choices_of_the_campaign_count(self):
        search = Search(self.data, Evaluator([self.engine], self.goal), random.Random(1))
        self.assertGreaterEqual(len(self.data.rewards), 6)
        before = search.state(self.user("Comet", ascendancy="Stormweaver").with_item("Weapon 1", Item(self.base("Staff"))))
        after = tree.choose_rewards(search, before)
        self.assertGreater(after.score, before.score)
        chosen = dict(after.build.options)
        self.assertTrue(set(chosen) <= set(self.data.rewards))
        self.assertEqual([p for p in check(self.data, after.build) if "choice" in p], [])
        node = next(iter(chosen))
        self.assertTrue(any("choice" in p for p in check(self.data, after.build.with_choice("options", node, "nonsense"))))
        code = pobcode.encode(self.engine.save(after.build, self.goal))
        again = self.engine.measure_xml(pobcode.decode(code), self.goal, "Comet")
        self.assertEqual(again.resists, after.verdict.facts.resists)
        self.assertAlmostEqual(again.ehp, after.verdict.facts.ehp, places=3)


class Traps(Mechanics):
    def test_no_faster_than_the_cooldown(self):
        """Path of Building throws them 1.65 times per second. Two can be stored, but that helps only once."""
        for skill, cooldown in (("Fire Trap", 6), ("Freezing Trap", 6), ("Poison Trap", 3), ("Null Trap", 5)):
            facts = self.engine.measure(self.user(skill, ascendancy="Assassin"), self.goal)
            self.assertGreater(facts.extra["speed"], 1)
            for source in facts.sources:
                rate = source.hits_per_second if source.kind == "ailment" else source.max_uses_per_second
                self.assertLess(0.02, rate, skill)
                self.assertLessEqual(rate, 1 / cooldown + 1e-9, skill)
            self.assertGreater(facts.mana_cost, 0, skill)

    def test_one_ignite_at_a_time_has_an_average_roll(self):
        """Path of Building takes the best of all that it thinks are there."""
        facts = self.engine.measure(self.user("Fire Trap", ascendancy="Assassin"), self.goal)
        ignite = next(s for s in facts.sources if s.name == "ignite")
        thought = facts.extra["speed"] * facts.extra["hitChance"] / 100 * ignite.chance * ignite.duration
        self.assertAlmostEqual(ignite.roll[1], max(0.5, thought / (thought + 1)), places=2)
        self.assertTrue(0.2 < ignite.roll[0] < 0.9)
        self.assertLess(ignite.hits_per_second, 0.2)

    def test_they_need_a_trap_in_hand(self):
        self.assertEqual({b.weapon for b in self.data.bases_for("Weapon 1", self.user("Fire Trap"))}, {"Trap"})
        bare = replace(self.user("Fire Trap"), items=())
        self.assertGreater(self.judge(self.user("Fire Trap")).dps, 10 * self.judge(bare).dps)


class Survival(Mechanics):
    def test_a_dead_blood_mage_is_dead(self):
        """Path of Building let characters with Grasping Wounds survive up to ten times as long.
        If a quarter of the life loss comes later, at most a third more can be survived."""
        node = next(n.id for n in self.data.tree.nodes.values() if n.name == "Grasping Wounds")
        build = Build.from_json(json.loads(Path(__file__).with_name("blood_mage.json").read_text("utf-8")))
        self.assertIn(node, build.nodes)
        before, after = (self.engine.measure(b, self.goal) for b in (replace(build, nodes=build.nodes - {node}), build))
        for one, other in zip((before.ehp, *before.max_hits), (after.ehp, *after.max_hits)):
            self.assertGreater(other, 1.1 * one)
            self.assertLess(other, 1.4 * one)


class Infusions(Mechanics):
    def caster(self, skill, *helpers):
        return self.user(skill, *helpers, ascendancy="Stormweaver").with_item("Weapon 1", Item(self.base("Staff")))

    @staticmethod
    def casts(facts) -> float:
        """Per second, without the way to the infusions."""
        return facts.extra["speed"] * (1 - facts.busy) / (1 - facts.extra["walking"])

    def test_somebody_has_to_fetch_the_infusions(self):
        """Two seconds for three of them, which lie under the boss."""
        facts = self.engine.measure(self.caster("Spark", "Frost Bomb"), self.goal)
        each = 1 / facts.extra["beside"][0]["every"]
        self.assertAlmostEqual(facts.extra["walking"], 1 - 1 / (1 + each * 2 / 3))
        self.assertGreater(facts.extra["walking"], 0.05)
        none = self.engine.measure(self.caster("Arc", "Frost Bomb"), self.goal)
        self.assertEqual(none.extra.get("walking", 0), 0, "a cold infusion is of no use for Arc")
        self.assertGreater(none.mana_cost, 0)

    def test_frost_bomb_costs_time_and_brings_exposure(self):
        plain, helped = (self.engine.measure(self.caster("Arc", *h), self.goal) for h in ((), ("Frost Bomb",)))
        self.assertEqual((plain.busy, plain.infused), (0, 0))
        self.assertAlmostEqual(helped.busy, 0.8 / 6, delta=0.05)
        self.assertGreater(helped.mana_cost, 0)
        self.assertGreater(judge(helped, self.goal).raw_dps, 1.1 * judge(plain, self.goal).raw_dps)
        self.assertEqual(helped.infused, 0, "Arc has no part for a cold infusion")
        self.assertIn("busy", [c.rule for c in judge(helped, self.goal).corrections])

    def test_only_some_casts_are_infused(self):
        facts = self.engine.measure(self.caster("Spark", "Frost Bomb"), self.goal)
        casts = self.casts(facts)
        self.assertAlmostEqual(facts.infused, 1 / facts.extra["beside"][0]["every"] / casts)
        self.assertLess(facts.infused, 0.3)
        self.assertEqual(self.engine.measure(self.caster("Spark"), self.goal).infused, 0)

    def test_comet_needs_fire_and_a_keystone_makes_it(self):
        build = self.caster("Comet", "Frost Bomb")
        self.assertEqual(self.engine.measure(build, self.goal).infused, 0)
        keystone = next(n.id for n in self.data.tree.nodes.values() if n.name == "Elemental Equilibrium")
        search = Search(self.data, Evaluator([self.engine], self.goal), random.Random(1))
        self.assertGreater(self.engine.measure(tree.force(search, build, [keystone]), self.goal).infused, 0.1)

    def test_living_bomb_has_to_be_shot_open(self):
        """Fire infusions without a keystone, but a weak character waits long for each."""
        build = self.caster("Comet", "Living Bomb")
        facts = self.engine.measure(build, self.goal)
        bomb, = facts.extra["beside"]
        hit = next(s.dps for s in self.engine.measure(self.caster("Comet"), self.goal).sources if s.kind == "hit")
        self.assertEqual(bomb["makes"], "fire")
        self.assertGreater(bomb["every"] * hit, 50_000, "a boss takes that much before the bomb goes off")
        self.assertAlmostEqual(facts.infused, 1 / bomb["every"] / self.casts(facts), places=5)
        self.assertEqual(self.engine.measure(self.caster("Spark", "Living Bomb"), self.goal).infused, 0, "Spark needs a cold one")
        keystone = next(n.id for n in self.data.tree.nodes.values() if n.name == "Elemental Equilibrium")
        search = Search(self.data, Evaluator([self.engine], self.goal), random.Random(1))
        self.assertEqual(self.engine.measure(tree.force(search, build, [keystone]), self.goal).infused, 0)

    def test_frost_bomb_is_a_main_skill_too(self):
        self.assertTrue(self.data.skills["Frost Bomb"].shown)
        self.assertIn("Frost Bomb", self.data.buffs(90, {"Comet"}))
        self.assertNotIn("Frost Bomb", self.data.buffs(90, {"Frost Bomb"}))


if __name__ == "__main__":
    unittest.main()
