"""What the big passives of ascendancies bring that Path of Building does not put into a number.

Skipped when Path of Building is not there.
"""
import unittest
from dataclasses import replace

from buildfinder import importer, pobcode
from buildfinder.backend import BackendMissing
from buildfinder.check import check
from buildfinder.engine import backend
from buildfinder.evaluator import Evaluator
from buildfinder.model import BODY_RUNES, Goal, Group, Item
from buildfinder.search import gear, tree
from buildfinder.search.core import Search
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


class Ascendancies(Mechanics):
    def setUp(self):
        self.data, self.engine, self.goal = BACKEND.data, BACKEND.engines[0], Goal()

    def node(self, name):
        return next(n.id for n in self.data.tree.nodes.values() if n.name == name and n.kind != "normal")

    def having(self, build, *names, **choices):
        """With these passives and nothing that leads to them."""
        build = build.with_nodes(build.nodes | {self.node(n) for n in names})
        for name in names:
            options = self.data.tree.nodes[self.node(name)].options
            if options:
                build = build.with_choice("options", self.node(name), options[choices.get("option", 0)])
        return build

    def gain(self, build, *names, before=(), **choices):
        """(damage, effective HP) with the passives, as a multiple of without."""
        old, new = (self.judge(self.having(build, *some, **choices)) for some in (before, (*before, *names)))
        return new.dps / old.dps, new.ehp / old.ehp

    def worn(self, slot, best="level_req"):
        return max((b for b in self.data.bases.values() if b.slot == slot and b.craftable and not b.forged_from and b.level_req <= 90 and not b.called),
                   key=lambda b: (getattr(b, best), b.name)).name

    def search(self):
        return Search(self.data, Evaluator([self.engine], self.goal))


class Rules(Ascendancies):
    def test_the_game_still_says_every_line_that_has_a_rule(self):
        said = {line.lower().replace("\n", " ") for n in self.data.tree.nodes.values() if n.ascendancy for line in n.stats}
        lines = self.engine.worker.ask("rules").split("\n")
        self.assertGreater(len(lines), 25)
        missing = [line for line in lines if line not in said]
        # takes a quest, so the search does not offer it, but a player's build can have it
        self.assertEqual(missing, ["grants skill: archon of chayula"])

    def test_missing_concentration_needs_somebody_who_breaks_it(self):
        build = self.user("Comet", ascendancy="Witchhunter")
        self.assertAlmostEqual(self.gain(build, "No Mercy")[0], 1, 3)
        self.assertAlmostEqual(self.gain(build, "No Mercy", "Witchbane")[0], 1.34, 2)

    def test_the_first_and_the_last_blow_shorten_the_fight(self):
        build = self.user("Comet", ascendancy="Witchhunter")
        self.assertAlmostEqual(self.gain(build, "Judge, Jury, and Executioner")[0], 1.21, 2)
        self.assertAlmostEqual(self.gain(build, "Pitiless Killer")[0], 1.05, 2)

    def test_tailwind_is_there_until_something_hits(self):
        build = self.user("Boneshatter", ascendancy="Deadeye").with_item("Body Armour", Item(self.worn("Body Armour")))
        build = self.having(build, "Gathering Winds")
        raw = self.engine.measure(build, self.goal).extra
        stacks = raw["states"]["Multiplier:Tailwind"]
        self.assertTrue(0 < stacks < 10)
        self.assertEqual([one["says"] for one in raw["ascended"]], [f"{stacks} Tailwind"])

    def test_a_called_shot_needs_the_passive_that_uses_it(self):
        build = self.user("Shattering Palm", ascendancy="Deadeye")
        alone = [self.gain(build, name)[0] for name in ("Called Shots", "Bullseye")]
        both = self.gain(build, "Called Shots", "Bullseye")[0]
        self.assertGreater(both, 1.02 * alone[0] * alone[1])

    def test_an_open_weakness_is_half_of_the_fight(self):
        build = self.user("Comet", ascendancy="Amazon")
        damage = self.gain(build, "Predatory Instinct")[0]
        self.assertTrue(1.15 < damage < 1.22)
        self.assertGreater(self.gain(build, "Predatory Instinct", "In for the Kill")[0], damage)

    def test_reserved_life_takes_a_curse(self):
        build = self.user("Comet", ascendancy="Blood Mage")
        self.assertAlmostEqual(self.gain(build, "Whispers of the Flesh")[0], 1, 3)
        self.assertAlmostEqual(self.gain(self.user("Comet", "Despair", ascendancy="Blood Mage"), "Whispers of the Flesh")[0], 1.18, 2)

    def test_only_slams_are_boosted(self):
        slam, other = self.user("Earthquake"), self.user("Boneshatter")
        self.assertTrue(1.14 < self.gain(slam, "Ancestral Empowerment")[0] < 1.25)       # more damage also breaks and stuns faster
        self.assertAlmostEqual(self.gain(other, "Ancestral Empowerment")[0], 1, 3)

    def test_an_echo_is_for_spells(self):
        spell, attack = (self.user(s, ascendancy="Chronomancer") for s in ("Comet", "Boneshatter"))
        self.assertGreater(self.gain(spell, "Now and Again")[0], 1.05)
        self.assertAlmostEqual(self.gain(attack, "Now and Again")[0], 1, 3)

    def test_time_snap_gives_back_a_skill_that_waits(self):
        waits, free, lasts = (self.user(s, ascendancy="Chronomancer", supports=x) for s, x in
                              (("Cluster Grenade", ()), ("Comet", ()), ("Tornado", ("Hourglass",))))
        old, new = (self.engine.measure(b, self.goal) for b in (waits, self.having(waits, "Unbound Encore")))
        more = old.extra["cooldown"] / 32.4         # one use more every time
        self.assertAlmostEqual(self.gain(waits, "Unbound Encore")[0], (1 + more) * (1 - new.busy), 1)
        self.assertAlmostEqual(new.mana_cost / old.mana_cost, 1 + more, 1)
        for build in (free, lasts):
            self.assertAlmostEqual(self.gain(build, "Unbound Encore")[0], 1, 3)

    def test_a_mirage_shoots_half_of_the_time_with_half_of_the_damage(self):
        plain = self.user("Lightning Arrow", ascendancy="Deadeye", supports=("Deliberation", "Elemental Armament II", "Heavy Projectiles II", "Rapid Attacks II"))
        old, new = (self.engine.measure(b, self.goal) for b in (plain, self.having(plain, "Mirage Deadeye")))
        hits = [next(s.dps for s in f.sources if s.name.endswith("hit")) for f in (old, new)]
        self.assertAlmostEqual(hits[1] / hits[0], 1.25, 2)
        self.assertAlmostEqual(new.mana_cost / old.mana_cost, 1.5, 1)
        kept = Evaluator([self.engine], self.goal)(self.having(plain, "Mirage Deadeye")).facts.extra
        self.assertIn("Put Lightning Arrow into its gem too, with Deliberation", kept["ascended"][0][1])
        for skill in ("Comet", "Boneshatter"):
            with self.subTest(skill):
                self.assertAlmostEqual(self.gain(self.user(skill, ascendancy="Deadeye"), "Mirage Deadeye")[0], 1, 3)
        # one support less than the main skill has, and the build itself stays what it is
        full = plain.with_group(0, plain.main.with_supports((*plain.main.supports, "Charged Shots II")))
        before = self.engine.measure(full, self.goal).extra["sources"]
        self.assertLess(self.gain(full, "Mirage Deadeye")[0], 1.25)
        self.assertEqual(self.engine.measure(full, self.goal).extra["sources"], before)

    def test_charges_that_count_twice_bring_more_strikes(self):
        build = self.user("Eviscerate", "Engage", ascendancy="Deadeye")
        self.assertGreater(self.gain(build, "Thrilling Chase")[0], 1.3)
        self.assertAlmostEqual(self.gain(self.user("Boneshatter", ascendancy="Deadeye"), "Thrilling Chase")[0], 1, 3)

    def test_skills_that_take_charges_tell_what_counted(self):
        """Their last calculation forgot it, so the guide and the import code did not have it."""
        build = self.having(self.user("Eviscerate", "Engage", "War Banner", ascendancy="Witchhunter"), "Pitiless Killer")
        raw = self.engine.measure(build, self.goal).extra
        self.assertEqual([one["says"] for one in raw["ascended"]], ["5% more Damage"])
        self.assertIn("Condition:BannerPlanted", raw["states"])

    def test_attacks_break_armour_too(self):
        """The damage of a hit is in another place for attacks, so for them nothing was broken."""
        build = self.user("Falling Thunder", ascendancy="Warbringer")
        self.assertGreater(self.engine.measure(self.having(build, "Anvil's Weight"), self.goal).extra["breaks"], 0)
        self.assertGreater(self.gain(build, "Anvil's Weight", "Imploding Impacts")[0], self.gain(build, "Anvil's Weight")[0])

    def test_the_guide_learns_where_it_comes_from(self):
        build = self.having(self.user("Comet", ascendancy="Witchhunter"), "Judge, Jury, and Executioner")
        self.assertEqual(self.engine.measure(build, self.goal).extra["ascended"],
                         [{"from": "Judge, Jury, and Executioner", "says": "21% more Damage", "text": "21% more Damage"}])

        # and it is still there when the search is over
        kept = Evaluator([self.engine], self.goal)(build).facts.extra
        self.assertEqual(kept["ascended"], (("Judge, Jury, and Executioner", "21% more Damage"),))
        bells = self.having(self.user("Shattering Palm", ascendancy="Martial Artist"), "Hollow Focus Technique")
        self.assertEqual([name for name, _ in Evaluator([self.engine], self.goal)(bells).facts.extra["triggers"]], ["Hollow Focus"])

    def test_choices_have_names(self):
        names = [self.data.answers[o] for n in ("Infernal Covenant", "Target: Cadigan's Forge") for o in self.data.tree.nodes[self.node(n)].options]
        self.assertEqual(names[0], "Surrender to Beidat")
        self.assertIn("Leylines", names)

    def test_the_next_build_starts_without(self):
        plain = self.user("Comet", ascendancy="Witchhunter")
        before = self.engine.measure(plain, self.goal).extra
        self.engine.measure(self.having(plain, "No Mercy", "Witchbane"), self.goal)
        self.assertEqual(self.engine.measure(plain, self.goal).extra, before)


class Triggered(Ascendancies):
    def test_a_bell_rings_with_every_hit(self):
        build = self.having(self.user("Shattering Palm", ascendancy="Martial Artist"), "Hollow Focus Technique", "Hollow Resonance Technique")
        sources = {s.name: s.dps for s in self.engine.measure(build, self.goal).sources}
        self.assertGreater(sources["Hollow Focus"], 0)
        self.assertGreater(sources["Hollow Resonance"], 0)

    def test_spells_trigger_storms_and_melee_hits_waves(self):
        for name, passive, yes, no, world in (("Elemental Storm", "Tempest Caller", "Comet", "Boneshatter", "Stormweaver"),
                                              ("Elemental Expression", "...and Scatter Them to the Winds", "Boneshatter", "Comet", "Invoker"),
                                              ("Blades of the Blackguard", "Formative Years", "Earthquake", "Comet", "Master at Arms")):
            for skill, there in ((yes, True), (no, False)):
                with self.subTest(name, skill=skill):
                    build = self.having(self.user(skill, ascendancy=world), passive)
                    self.assertEqual(name in {s.name for s in self.engine.measure(build, self.goal).sources}, there)

    def test_waves_cost_mana_and_bells_do_not(self):
        for skill, world, passive, costs in (("Boneshatter", "Invoker", "...and Scatter Them to the Winds", True),
                                             ("Shattering Palm", "Martial Artist", "Hollow Resonance Technique", False)):
            plain = self.user(skill, ascendancy=world)
            old, new = (self.engine.measure(b, self.goal).mana_cost for b in (plain, self.having(plain, passive)))
            with self.subTest(passive):
                self.assertEqual(new > old + 0.5, costs)

    def test_an_apocalypse_takes_elemental_hits_and_time(self):
        for skill, there in (("Comet", True), ("Boneshatter", False)):
            with self.subTest(skill):
                plain = self.user(skill, ascendancy="Shaman")
                old, new = (self.engine.measure(b, self.goal) for b in (plain, self.having(plain, "Bringer of the Apocalypse")))
                found = {s.name for s in new.sources if s.name.startswith("Apocalypse: ")}
                self.assertEqual(found, {f"Apocalypse: {n}" for n in ("Meteor", "Hailstorm", "Crash Lightning")} if there else set())
                self.assertEqual(new.busy > old.busy, there)
        # twelve seconds of it, and then five hits for the next one
        every = {one["name"]: one["every"] for one in self.engine.measure(self.having(self.user("Comet", ascendancy="Shaman"), "Bringer of the Apocalypse"), self.goal).extra["beside"]}
        self.assertGreater(every["Apocalypse"], 12 + 5 * 0.5)

    def test_hailstones_do_not_all_hit_one_boss(self):
        verdict = self.judge(self.having(self.user("Comet", ascendancy="Shaman"), "Bringer of the Apocalypse"))
        share = {c.target: c.factor for c in verdict.corrections if c.rule == "rain"}
        self.assertEqual(list(share), ["Apocalypse: Hailstorm"])
        self.assertTrue(0.5 < share["Apocalypse: Hailstorm"] < 1)

    def sources(self, build):
        return {s.name for s in self.engine.measure(build, self.goal).sources}

    def test_waves_of_justice_take_strikes_and_no_rage(self):
        for skill, supports, there in (("Boneshatter", (), True), ("Earthquake", (), False), ("Boneshatter", ("Rage I",), False)):
            with self.subTest(skill, supports=supports):
                build = self.having(self.user(skill, ascendancy="Knight", supports=supports), "Honourbound")
                self.assertEqual("Honourbound: Wave of Justice" in self.sources(build), there)
                said = [one["says"] for one in self.engine.measure(build, self.goal).extra.get("ascended") or ()]
                self.assertEqual(any("more Armour" in s for s in said), not supports)

    def test_more_glory_makes_more_waves(self):
        rate = [next(s.dps for s in self.engine.measure(self.having(self.user("Boneshatter", *banner, ascendancy="Knight"), "Honourbound"), self.goal).sources
                     if s.name.startswith("Honourbound")) for banner in ((), ("Defiance Banner",))]
        self.assertGreater(rate[1], 1.2 * rate[0])

    def test_the_anvil_takes_time_from_melee_attacks(self):
        for skill, there in (("Boneshatter", True), ("Comet", False), ("Lightning Arrow", False)):
            with self.subTest(skill):
                plain = self.user(skill, ascendancy="Smith of Kitava")
                old, new = (self.engine.measure(b, self.goal) for b in (plain, self.having(plain, "Against the Anvil")))
                self.assertEqual("Temper Weapon: Combust" in {s.name for s in new.sources}, there)
                self.assertEqual(new.busy > old.busy + 0.1, there)

    def test_surges_come_from_charges_that_are_spent(self):
        # a charge for each time the boss is frozen, which is hardly ever for this character
        spender, alone, other = (self.user(*names, ascendancy="Amazon") for names in (("Glacial Lance", "Combat Frenzy"), ("Glacial Lance",), ("Ice Strike", "Combat Frenzy")))
        self.assertIn("Elemental Surge", self.sources(self.having(spender, "Elemental Surge")))
        for build in (alone, other):
            self.assertNotIn("Elemental Surge", self.sources(self.having(build, "Elemental Surge")))
        one, two = (next(s.dps for s in self.engine.measure(self.having(spender, *names), self.goal).sources if s.name == "Elemental Surge")
                    for names in (("Elemental Surge",), ("Elemental Surge", "Surging Avatar")))
        self.assertAlmostEqual(two / one, 2, 2)

    def test_hazards_shoot_darts_and_stuns_make_sand_disks(self):
        for name, passive, option, yes, no, world in (("Dart Traps", "Target: The Lord's Labyrinth", 0, "Spearfield", "Boneshatter", "Infiltrator"),
                                                      ("Sand of the Dunes", "Formative Years", 2, "Boneshatter", "Comet", "Master at Arms")):
            for skill, there in ((yes, True), (no, False)):
                with self.subTest(name, skill=skill):
                    build = self.having(self.user(skill, ascendancy=world), passive, option=option)
                    self.assertEqual(name in self.sources(build), there)

    def test_the_main_skill_stays_what_it_is(self):
        plain = self.user("Shattering Palm", ascendancy="Martial Artist")
        old, new = (self.engine.measure(b, self.goal) for b in (plain, self.having(plain, "Hollow Resonance Technique")))
        self.assertEqual([(s.name, round(s.dps)) for s in old.sources], [(s.name, round(s.dps)) for s in new.sources if s.name != "Hollow Resonance"])
        self.assertEqual(round(old.ehp), round(new.ehp))


class Places(Ascendancies):
    """Slots and passives that only some have."""

    def test_a_third_ring(self):
        ring = Item(self.worn("Ring"))
        mods = self.data.rollable(ring.base, 90).values()
        life = next(m for m in mods if "maximum Life" in "".join(m.lines))
        ring = replace(ring, affixes=(self.data.affix(life),))
        plain = self.user("Comet", ascendancy="Ritualist").with_item("Ring 3", ring)
        build = self.having(plain, "Unfurled Finger")
        self.assertEqual(round(self.judge(plain).ehp), round(self.judge(plain.with_item("Ring 3", None)).ehp))
        self.assertGreater(self.judge(build).ehp, 1.01 * self.judge(build.with_item("Ring 3", None)).ehp)
        self.assertIsNone(self.data.fitting(plain).item("Ring 3"))
        self.assertEqual(self.data.fitting(build), build)
        self.assertIn("there is no slot Ring 3", check(self.data, plain, self.goal))
        self.assertNotIn("there is no slot Ring 3", check(self.data, build, self.goal))

    def tattooed(self):
        build = self.having(self.user("Shattering Palm", ascendancy="Martial Artist"), "Runic Meridians")
        search = self.search()
        state = search.state(build)
        for slot in BODY_RUNES:
            state = gear.fit(search, state, slot)
        return build, state.build

    def test_runes_in_the_body(self):
        bare, build = self.tattooed()
        self.assertEqual([s for s, _ in build.items if s in BODY_RUNES], sorted(BODY_RUNES))
        self.assertGreater(self.judge(build).score, 1.1 * self.judge(bare).score)
        wrong = [e for e in check(self.data, build, self.goal) if "Rune" in e or "slot" in e]
        self.assertEqual(wrong, [])
        self.assertTrue(any("cannot be tattooed" in e for e in check(self.data, build.with_item("Boots Rune #1", Item(self.worn("Boots"))), self.goal)))
        # the import code has them, and they come back
        xml = self.engine.save(build, self.goal)
        back = importer.read(BACKEND, pobcode.encode(xml)).build
        self.assertEqual({s: i.base for s, i in back.items if s in BODY_RUNES}, {s: i.base for s, i in build.items if s in BODY_RUNES})

    def test_a_normal_body_armour(self):
        armour = Item(self.worn("Body Armour"))
        life = next(m for m in self.data.rollable(armour.base, 90).values() if "maximum Life" in "".join(m.lines))
        rare = self.user("Boneshatter", ascendancy="Smith of Kitava").with_item("Body Armour", replace(armour, affixes=(self.data.affix(life),)))
        build = self.having(rare, "Smith's Masterwork")
        self.assertTrue(any("only a normal one" in e for e in check(self.data, build, self.goal)))
        build = self.data.fitting(build)
        self.assertEqual((build.item("Body Armour").rarity, build.item("Body Armour").affixes), ("NORMAL", ()))
        self.assertFalse(any("normal" in e for e in check(self.data, build, self.goal)))
        # a search tried to put affixes on it, and nothing stopped it
        affix = build.with_item("Body Armour", replace(build.item("Body Armour"), affixes=(self.data.affix(life),)))
        self.assertEqual(self.data.fitting(affix), build)
        self.assertIn("Body Armour: affixes on a normal item", check(self.data, affix, self.goal))
        search = self.search()
        fitted = gear.fit(search, search.state(build), "Body Armour").build.item("Body Armour")
        self.assertEqual((fitted.rarity, fitted.affixes), ("NORMAL", ()))
        self.assertGreater(self.judge(self.having(build, "Kitavan Engraving")).ehp, 1.05 * self.judge(build).ehp)
        # back to an armour that affixes can go on
        self.assertEqual(self.data.fitting(build.with_nodes(())).item("Body Armour").rarity, "RARE")

    def test_passives_that_another_one_opens(self):
        seer = self.node("The Unseen Path")
        unseen = [n for n in self.data.tree.nodes.values() if seer in n.needs]
        self.assertGreater(len(unseen), 100)
        self.assertLess({n.id for n in unseen}, self.data.locked(frozenset()))
        self.assertTrue(self.data.locked(frozenset({seer})).isdisjoint(n.id for n in unseen))
        damage = next(n for n in unseen if n.name == "Cower Before the First Ones")
        build = self.user("Comet", ascendancy="Oracle")
        build = build.with_nodes({seer, damage.id})
        self.assertGreater(self.judge(build).dps, 1.05 * self.judge(build.with_nodes({seer})).dps)
        closed = build.with_nodes({damage.id})
        self.assertTrue(any("stays closed without The Unseen Path" in e for e in check(self.data, closed, self.goal)))
        self.assertEqual(self.data.fitting(closed).nodes, frozenset())

    def test_damage_instead_of_attributes(self):
        nodes = [n.id for n in self.data.tree.nodes.values() if n.kind == "attribute" and not n.ascendancy and not n.needs][:20]
        plain = self.user("Comet", ascendancy="Pathfinder").with_nodes({self.node("Traveller's Wisdom"), *nodes})
        for node in nodes:
            plain = plain.with_choice("attributes", node, "Strength")
        build = plain
        for node in nodes:
            build = build.with_choice("attributes", node, "Damage")
        self.assertGreater(self.judge(build).dps, 1.3 * self.judge(plain).dps)
        self.assertFalse(any("attribute" in e for e in check(self.data, build, self.goal)))
        without = build.with_nodes(nodes)
        self.assertTrue(any("attribute" in e for e in check(self.data, without, self.goal)))
        self.assertEqual({c for _, c in self.data.fitting(build.with_nodes({self.node("Traveller's Wisdom"), *nodes} - {self.node("Traveller's Wisdom")})).attributes}, {"Strength"})

    def test_one_weapon_mastery(self):
        master = self.node("Manifold Master")
        masteries = [n for n in self.data.tree.nodes.values() if n.name.startswith("Weapon Mastery")]
        self.assertEqual({(n.parent, n.free) for n in masteries}, {(master, True)})


    def test_points_and_a_second_place_to_begin(self):
        """The Pathfinder can also begin where the Sorceress does, with four points more."""
        path, plain = self.node("Path Seeker"), self.user("Comet", ascendancy="Pathfinder")
        answer = next(n.id for n in self.data.tree.nodes.values() if n.name == "Path of the Sorceress")
        build = tree.force(self.search(), plain, [answer])
        self.assertIn(path, build.nodes)
        self.assertEqual(self.data.points_of(build)[0] - self.data.points_of(plain)[0] - 4,
                         sum(self.data.more_points.get(n, 0) for n in build.nodes - {answer}))
        near = self.data.tree.reach(frozenset(), self.data.starts["Sorceress"], limit=3)
        target = next(p for n, p in sorted(near.items()) if len(p) == 3 and n not in self.data.tree.reach(frozenset(), self.data.starts["Ranger"], limit=9))
        there = build.with_nodes(build.nodes | set(target))
        for node in target:
            if self.data.tree.nodes[node].kind == "attribute":
                there = there.with_choice("attributes", node, "Intelligence")
        self.assertFalse(any("connected" in e for e in check(self.data, there, self.goal)))
        self.assertEqual(self.data.settled(there), there)
        without = there.with_nodes(there.nodes - {answer})
        self.assertTrue(any("connected" in e for e in check(self.data, without, self.goal)))
        self.assertTrue(self.data.settled(without).nodes.isdisjoint(target))

    def test_points_that_are_gone_are_given_back(self):
        search = self.search()
        giver = next(n for n in self.data.more_points if self.data.tree.nodes[n].ascendancy == "Oracle")
        build = self.user("Comet", ascendancy="Oracle").with_nodes({giver})
        start, limit = self.data.start_of(build), self.data.points_of(build)[0]
        for node in sorted(self.data.tree.reach(frozenset(), start, limit=30)):
            grown = tree.force(search, build, [node])
            if grown is None or tree.free_points(search, grown, False) < 0:
                break
            build = grown
        self.assertLessEqual(self.data.tree.cost(self.data.split(build)[0]), limit)
        less = tree._settled(search, build.with_nodes(build.nodes - {giver}))
        self.assertGreaterEqual(tree.free_points(search, less, False), 0)
        self.assertLess(len(build.nodes) - len(less.nodes), 12)


class Choosing(Ascendancies):
    def test_two_passives_that_need_each_other(self):
        search = self.search()
        state = search.state(self.user("Shattering Palm", ascendancy="Deadeye"))
        chosen = {self.data.tree.nodes[n].name for n in tree.ascend(search, state).build.nodes}
        self.assertLess({"Called Shots", "Bullseye"}, chosen)

    def test_a_locked_passive_stays_with_its_choice(self):
        search = self.search()
        build, node = self.user("Comet", ascendancy="Infernalist"), self.node("Infernal Covenant")
        option = self.data.tree.nodes[node].options[-1]
        build = tree.force(search, build, [node]).with_choice("options", node, option)
        kept = search.with_locks(replace(search.locks, nodes=frozenset({node})))
        self.assertEqual(dict(tree.ascend(kept, kept.state(build)).build.options)[node], option)

    def test_runes_are_chosen_with_the_passive_that_allows_them(self):
        search = self.search()
        state = search.state(self.user("Shattering Palm", ascendancy="Martial Artist"))
        build = tree.ascend(search, state).build
        self.assertIn("Runic Meridians", {self.data.tree.nodes[n].name for n in build.nodes})
        self.assertGreaterEqual(sum(s in BODY_RUNES for s, _ in build.items), 3)


class ImportCode(Ascendancies):
    def test_path_of_building_gets_the_rules_and_we_do_not_read_them_back(self):
        build = tree.force(self.search(), self.user("Comet", ascendancy="Witchhunter"), [self.node("No Mercy")])
        xml = self.engine.save(build, self.goal)
        self.assertIn("34% more Damage", xml)
        again = importer.read(BACKEND, pobcode.encode(xml))
        self.assertFalse(any("typed in" in note for note in again.notes), again.notes)
        self.assertAlmostEqual(self.judge(again.build).dps / self.judge(build).dps, 1, 2)


if __name__ == "__main__":
    unittest.main()
