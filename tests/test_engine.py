"""Path of Building itself: same build, same number, and nothing left behind.

Skipped when Path of Building is not there.
"""
import glob
import json
import random
import re
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

from buildfinder import pobcode
from buildfinder.backend import BackendMissing
from buildfinder.check import _hold, check
from buildfinder.engine import CAMPAIGN, EngineError, Worker, backend, pob_folder
from buildfinder.engine.game import game_data, rewards_at
from buildfinder.engine.text import build_table
from buildfinder.evaluator import Evaluator
from buildfinder.model import Affix, Build, Goal, Group, Item
from buildfinder.realism import judge
from buildfinder.search import buffs, gear, supports, tree
from buildfinder.search.core import Search

ROOT = Path(__file__).resolve().parent.parent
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


class Engine(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.data, self.engine = BACKEND.data, BACKEND.engines[0]
        self.goal = Goal()
        self.evaluate = Evaluator([self.engine], self.goal)
        self.search = Search(self.data, self.evaluate, random.Random(1))

    def comet(self, *supports_, level=90, **more) -> Build:
        return Build("Sorceress", "Stormweaver", level, (Group("Comet", supports_),),
                     items=(("Weapon 1", Item("Chiming Staff")),), **more)

    def raw(self, build):
        return self.engine.measure(build, self.goal).extra


class Picture(Engine):
    def test_the_page_shows_what_path_of_building_shows(self):
        jewel = Item("Emerald", affixes=(self.data.affix(next(iter(self.data.rollable("Emerald", 90).values()))),))
        socket = next(n.id for n in self.data.tree.nodes.values() if n.kind == "socket")
        build = tree.force(self.search, self.comet(), [socket]).with_jewel(socket, jewel)
        build = build.with_main(Group("Comet", ("Elemental Focus",))).with_item("Weapon 1", Item("Acrid Wand"))
        facts = self.engine.measure(build, self.goal)
        code = BACKEND.export(build, self.goal)
        with ThreadPoolExecutor(2) as pool:
            shown, whole = (json.loads(t) for t in pool.map(BACKEND.picture, (code, None)))
        plain = {re.sub(r"\^(x\w{6}|\d)", "", s["label"]): re.sub(r"\^(x\w{6}|\d)", "", s["value"]) for s in shown["stats"]}
        self.assertAlmostEqual(float(plain["Hit DPS:"].replace(",", "")), sum(s.dps for s in facts.sources), delta=0.1)
        self.assertEqual(plain["Fire Resistance:"].split("%")[0], f"{facts.resists[0]:.0f}")
        self.assertEqual((shown["class"], shown["ascendancy"], shown["level"]), ("Sorceress", "Stormweaver", 90))
        nodes = {n["id"]: n for n in whole["nodes"]}
        self.assertLessEqual(build.nodes, set(shown["nodes"]))
        self.assertLessEqual(set(shown["nodes"]), set(nodes))
        self.assertTrue(all(link["a"] in nodes and link["b"] in nodes for link in whole["links"]))
        self.assertGreater(len(whole["links"]), 4000)
        items = {i["slot"]: i for i in shown["items"]}
        self.assertEqual(items["Weapon 1"]["base"], "Acrid Wand")
        self.assertAlmostEqual(shown["dps"], sum(s.dps for s in facts.sources), delta=0.1)
        self.assertEqual(items["Jewel"]["node"], socket)
        self.assertFalse(any("Tip:" in line for i in shown["items"] for line in i["lines"]))
        gems = next(g for g in shown["groups"] if g["main"])["gems"]
        self.assertEqual([(g["name"], g["support"]) for g in gems], [("Comet", False), ("Elemental Focus", True)])


class Hands(Engine):
    def fighter(self, right, left=None, nodes=frozenset(), skill="Eviscerate", ascendancy="Titan"):
        build = Build(self.data.classes[ascendancy], ascendancy, 90, (Group(skill),))
        build = build.with_item("Weapon 1", Item(right)).with_item("Weapon 2", left and Item(left))
        return tree.force(self.search, build, sorted(nodes)) if nodes else build

    def base(self, kind):
        return next(b.name for b in self.data.bases.values() if b.weapon == kind and b.craftable and 60 < b.level_req <= 90)

    def test_search_rule_check_and_path_of_building_agree(self):
        """Every pair of weapons, with and without Giant's Blood."""
        kinds = ("Two Hand Sword", "Two Hand Mace", "One Hand Sword", "Dagger", "Wand", "Sceptre", "Spear", "Staff",
                 "Quarterstaff", "Bow", "Crossbow", "Tower Shield", "Focus", "Quiver")
        self.assertEqual(len(self.data.grip), 1)
        together = 0
        for nodes in (frozenset(), self.data.grip):
            for right in kinds[:11]:
                for left in kinds:
                    build = self.fighter(self.base(right), self.base(left), nodes)
                    fits = self.data.hands_fit(build.item("Weapon 1"), build.item("Weapon 2"), build.nodes)
                    with self.subTest(right=right, left=left, giant=bool(nodes)):
                        problems = self.engine.measure(build, self.goal).problems
                        said = not any("hold both" in p for p in problems)
                        if not fits and said and left not in ("Focus", "Quiver", "Tower Shield"):
                            kinds_held = {right.replace("One Hand ", "Two Hand "), left.replace("One Hand ", "Two Hand ")}
                            if len(kinds_held) == 2 or kinds_held == {"Sceptre"}:
                                continue    # Path of Building allows mixed pairs and two sceptres, see below
                        self.assertEqual(fits, said)
                        self.assertEqual(fits, not any("cannot be held" in p for p in check(self.data, build)))
                    together += fits
        self.assertGreater(together, 40)

    # Every pair that one of 248,356 characters on poe.ninja held on 2026-12-30. Handwraps,
    # single weapons and a quiver without a bow are left out.
    HELD = """2 Two Hand Sword, Bow/Quiver, 2 Dagger, Sceptre/Shield, 2 Sword, Wand/Focus, Two Hand Sword/Shield,
        Two Hand Mace/Sceptre, Two Hand Mace/Shield, Dagger/Shield, Wand/Buckler, Bow/Wand, 2 Mace, Wand/Sceptre,
        Wand/Shield, Sceptre/Focus, Mace/Shield, 2 Two Hand Mace, Staff/Focus, Spear/Sceptre, Sword/Shield,
        Talisman/Sceptre, Mace/Sceptre, Sword/Sceptre, Dagger/Sceptre, Two Hand Sword/Sceptre, Two Hand Sword/Focus,
        Spear/Buckler, Dagger/Focus, Spear/Shield, Sword/Focus, Two Hand Mace/Focus, Dagger/Buckler, Sword/Buckler,
        Sceptre/Buckler, Two Hand Sword/Sword, Two Hand Mace/Buckler, Sword/Two Hand Sword, Two Hand Sword/Buckler,
        Spear/Focus, Two Hand Mace/Mace, Mace/Buckler, Mace/Focus, Mace/Two Hand Mace"""

    def test_exactly_the_pairs_that_players_hold(self):
        def short(kind):
            return "Shield" if kind in ("Crest Shield", "Tower Shield", "Targe") else kind.replace("One Hand ", "")

        base = {b.weapon: b for b in sorted(self.data.bases.values(), key=lambda b: b.level_req) if b.weapon and b.craftable}
        allowed = [frozenset(), self.data.grip, *(ids for ids, *_ in self.data.pairs)]
        self.assertEqual([len(ids) for ids in allowed], [0, 1, 1, 1, 1])
        rule = {}
        for right in base:
            for left in base:
                for nodes in allowed if base[right].slot == "Weapon" else ():
                    items = Item(base[right].name), Item(base[left].name)
                    fits = self.data.hands_fit(*items, nodes)
                    words = "\n".join(line for n in nodes for line in self.data.tree.nodes[n].stats)
                    self.assertEqual(fits, _hold(base[right], base[left], words), (right, left, words))
                    pair = f"{short(right)}/{short(left)}" if short(right) != short(left) else f"2 {short(right)}"
                    rule[pair] = rule.get(pair, False) or fits
        self.assertEqual({p for p, fits in rule.items() if fits}, {" ".join(p.split()) for p in self.HELD.split(",")})

    def test_weapons_that_are_not_in_the_game_yet(self):
        kinds = {b.weapon for b in self.data.bases.values()}
        self.assertFalse(kinds & {"Claw", "Flail", "One Hand Axe", "Two Hand Axe"})

    def test_a_wand_beside_a_bow(self):
        nodes = next(ids for ids, right, _ in self.data.pairs if right == "Bow")
        archer = self.fighter(self.base("Bow"), nodes=nodes, skill="Lightning Arrow", ascendancy="Deadeye")
        self.assertIn("Wand", {b.weapon for b in self.data.bases_for("Weapon 2", archer)})
        self.assertNotIn("Wand", {b.weapon for b in self.data.bases_for("Weapon 2", archer.with_nodes(archer.nodes - nodes))})
        self.assertIn("bow and wand", [p.name for p in self.data.plans_for("Lightning Arrow")])
        self.assertNotIn("bow and wand", [p.name for p in self.data.plans_for("Comet")])

    def test_two_big_swords_are_offered_and_hit_harder(self):
        big = self.base("Two Hand Sword")
        with_grip = self.fighter(big, nodes=self.data.grip)
        offered = {b.weapon for b in self.data.bases_for("Weapon 2", with_grip)}
        self.assertLessEqual({"Two Hand Sword", "One Hand Sword", "Sceptre", "Tower Shield"}, offered)
        self.assertNotIn("Two Hand Mace", offered, "Eviscerate needs a sword")
        self.assertEqual(self.data.bases_for("Weapon 2", self.fighter(big)), [])
        both = with_grip.with_item("Weapon 2", Item(big))
        self.assertGreater(self.raw(both)["combined"], 1.3 * self.raw(with_grip)["combined"])

    def test_plan_only_for_skills_that_can_use_it(self):
        self.assertIn("two big weapons", [p.name for p in self.data.plans_for("Eviscerate")])
        for skill in ("Comet", "Lightning Arrow", "Viper Strike"):
            self.assertNotIn("two big weapons", [p.name for p in self.data.plans_for(skill)])


class SameName(Engine):
    """Two-Stone Rings come in three kinds that the game does not name differently."""

    def test_each_kind_of_ring_is_its_own_base(self):
        rings = [b.name for b in self.data.bases.values() if b.called == "Two-Stone Ring"]
        self.assertEqual(len(rings), 3)
        bare = self.engine.measure(self.comet(), self.goal).resists
        gains = set()
        for ring in rings:
            build = self.comet().with_item("Ring 1", Item(ring))
            facts = self.engine.measure(build, self.goal)
            gains.add(tuple(round(a - b) for a, b in zip(facts.resists, bare)))
            code = pobcode.encode(self.engine.save(build, self.goal))
            again = self.engine.measure_xml(pobcode.decode(code), self.goal, "Comet")
            self.assertEqual(again.resists, facts.resists, ring)
        self.assertEqual(gains, {(14, 14, 0), (14, 0, 14), (0, 14, 14)})

    def test_every_choice_survives_the_import_code(self):
        """Without its choice Path of Building counts all versions of a passive at once."""
        tree_, tested = self.data.tree, 0
        skills = {True: self.comet(), False: Build("Ranger", "Deadeye", 90, (Group("Lightning Arrow"),), items=(
            ("Weapon 1", Item("Fanatic Bow")),))}
        for node in tree_.nodes.values():
            if not node.options or node.kind == "attribute":
                continue
            for ascendancy, character in self.data.classes.items():
                if self.data.world(ascendancy) != node.ascendancy:
                    continue
                bow = character in ("Ranger", "Huntress")
                base = replace(skills[not bow], character=character, ascendancy=ascendancy)
                owned = tree.force(self.search, base, [node.id])
                for option in node.options if owned else ():
                    with self.subTest(node.name, option=option):
                        build = owned.with_choice("options", node.id, option)
                        direct = self.engine.measure(build, self.goal)
                        code = pobcode.encode(self.engine.save(build, self.goal))
                        after = self.engine.measure_xml(pobcode.decode(code), self.goal, build.main.skill)
                        self.assertAlmostEqual(after.ehp, direct.ehp, places=3)
                        self.assertAlmostEqual(sum(s.dps for s in after.sources),
                                               sum(s.dps for s in direct.sources), places=3)
                        tested += 1
                break
        self.assertGreater(tested, 25)

    def test_every_extraction_gives_the_same_data(self):
        """Path of Building's tables have a new order in every process."""
        with ThreadPoolExecutor(3) as pool:
            workers = [Worker(pob_folder()) for _ in range(3)]
            for worker in workers:
                self.addCleanup(worker.close)
            found = [game_data(json.loads(t)) for t in pool.map(lambda w: w.ask("extract"), workers)]
        for other in found[1:]:
            for name in ("skills", "supports", "fits", "bases", "mods", "base_mods", "runes", "rune_limits", "starts"):
                a, b = getattr(found[0], name), getattr(other, name)
                self.assertEqual(list(a.items()), list(b.items()), name)
            self.assertEqual(list(found[0].uniques), list(other.uniques))
        self.assertGreater(len(found[0].fits["Spark"]), 40)
        self.assertIn("Arcane Surge", found[0].fits["Spark"])

    def test_order_of_the_raw_data_does_not_matter(self):
        file = next((ROOT / "cache").glob("game-*.json"))
        raw = json.loads(file.read_text(encoding="utf-8"))
        mixed, rng = {}, random.Random(4)
        for name, part in raw.items():
            if isinstance(part, list):
                mixed[name] = rng.sample(part, len(part))
            elif isinstance(part, dict):
                mixed[name] = dict(rng.sample(list(part.items()), len(part)))
            else:
                mixed[name] = part
        one, other = game_data(raw), game_data(mixed)
        for name in ("skills", "supports", "fits", "bases", "mods", "base_mods", "uniques", "runes", "starts"):
            a, b = getattr(one, name), getattr(other, name)
            self.assertEqual(list(a.items()), list(b.items()), name)


class Prices(Engine):
    def test_only_one_legacy_rune_per_character(self):
        build = self.comet().with_item("Helmet", Item("Brimmed Helm", runes=("Legacy of Greymake",)))
        for rune in ("Legacy of Legionstride", "Legacy of Hoghunt"):
            self.assertFalse(self.data.rune_free(rune, build))
        self.assertTrue(self.data.rune_free("Perfect Storm Rune", build))
        both = build.with_item("Boots", Item("Rough Greaves", runes=("Legacy of Legionstride",)))
        self.assertFalse(any("of these runes" in p for p in check(self.data, build)))
        self.assertTrue(any("of these runes" in p for p in check(self.data, both)))

    def test_what_nobody_can_get_is_out(self):
        if not self.data.prices_from:
            self.skipTest("no prices, this PC was never online")
        high = Goal(budget="high")
        build = self.comet()
        there = {i.unique for slot in ("Belt", "Body Armour", "Ring 1", "Jewel 1")
                 for i in (*self.data.uniques_for(slot, build, high), *self.data.free_uniques_for(slot, build, high))}
        self.assertFalse(there & {"Mageblood", "Headhunter", "Temporalis", "Voices", "The Gnashing Sash"})
        self.assertGreater(len(there), 60)
        for name, most in (("Megalomaniac", 1), ("Heart of the Well", 2), ("Prism of Belief", 1)):
            unique = self.data.uniques[name]
            count = sum(unique.offers(unique.pool[:n]) >= 10 for n in range(1, unique.slots + 1))
            self.assertEqual(count, most, name)

    def test_our_names_match_those_of_the_site(self):
        """A renamed item would silently count as not for sale."""
        if not self.data.prices_from:
            self.skipTest("no prices, this PC was never online")
        data = self.data
        self.assertGreater(sum(u.price is not None for u in data.uniques.values()), 0.9 * len(data.uniques))
        lineage = [s for s in data.supports.values() if s.lineage]
        self.assertGreater(sum(s.price is not None for s in lineage), 0.9 * len(lineage))
        runes = {r for kinds in data.runes.values() for kind in kinds for r in kind}
        self.assertGreater(len(data.rune_prices), 0.9 * len(runes))
        self.assertEqual(set(data.anoint_prices), set(data.recipes), "an anoint without a price")
        medium = Goal(budget="medium")
        self.assertFalse(data.affordable(data.uniques["Mageblood"].price, medium))
        self.assertFalse(data.affordable(data.rune_prices["Legacy of Greymake"], medium))


class Repeatable(Engine):
    def infernalist(self) -> Build:
        """With Pyromantic Pact, a skill that a passive grants and that is always on."""
        build = replace(self.comet(), character="Witch", ascendancy="Infernalist")
        pact = [n.id for n in self.data.tree.nodes.values() if n.name == "Pyromantic Pact"]
        return tree.force(self.search, build, pact[:1])

    def test_granted_skill_counts_from_the_first_time_on(self):
        self.engine.close()                    # a new process has seen nothing yet
        with_pact = self.infernalist()
        first = self.raw(with_pact)
        self.assertEqual(self.raw(with_pact), first)
        self.assertGreater(first["combined"], 1.1 * self.raw(with_pact.with_nodes(()))["combined"])

    def test_forgetting_old_items_changes_nothing(self):
        """Items are thrown away now and then, or the memory of a long search grows and grows."""
        staves = [replace(self.data.plain("Chiming Staff"), affixes=(self.data.affix(m),))
                  for m in list(self.data.rollable("Chiming Staff", 90).values())[:12]]
        builds = [b.with_item("Weapon 1", staff).with_item("Belt", belt)
                  for b in (self.comet(), self.infernalist()) for staff in staves
                  for belt in (None, Item("Utility Belt", "UNIQUE", "Mageblood", choices=("Legacy of Gold",)))]
        first = [self.raw(b) for b in builds]
        self.engine.worker.ask("most_items", "3")
        self.addCleanup(self.engine.close)
        self.assertEqual([self.raw(b) for b in builds], first)
        self.assertEqual([self.raw(b) for b in reversed(builds)], first[::-1])

    def test_order_of_measuring_does_not_matter(self):
        rng = random.Random(2)
        base = tree.grow(self.search, self.search.state(self.comet(level=16))).build
        builds = [base, base.with_nodes(()), base.with_buffs((Group("Archmage", role="buff"),)),
                  base.with_buffs((Group("Elemental Weakness", role="buff"),)),
                  base.with_main(Group("Comet", ("Elemental Focus", "Concentrated Area"))),
                  base.with_item("Weapon 1", Item("Acrid Wand", runes=("Perfect Iron Rune",))),
                  base.with_item("Belt", Item("Utility Belt", "UNIQUE", "Mageblood", choices=("Legacy of Gold",))),
                  self.infernalist(),
                  Build("Warrior", "Titan", 90, (Group("Boneshatter"),), items=(("Weapon 1", Item("Sacred Maul")),))]
        first = [self.raw(b) for b in builds]
        for _ in range(3):
            order = list(range(len(builds)))
            rng.shuffle(order)
            for i in order:
                self.assertEqual(self.raw(builds[i]), first[i])

    def test_scavenged_plating_can_be_taken_out_again(self):
        before = self.raw(self.comet())
        for name in self.data.buffs(90):
            try:
                self.raw(self.comet().with_buffs((Group(name, role="buff"),)))
            except EngineError as error:
                self.fail(f"{name}: {error}")
            self.assertEqual(self.raw(self.comet()), before, f"{name} left something behind")

    def test_saved_build_loads_with_the_same_numbers(self):
        builds = [self.comet("Elemental Focus", "Efficiency II").with_buffs((Group("Archmage", role="buff"),))]
        grown = gear.fit(self.search, self.search.state(self.comet(level=20)), "Weapon 1")
        grown = tree.grow(self.search, grown)
        builds += [tree.fix_attributes(self.search, grown).build, self.infernalist()]
        for build in builds:
            xml = self.engine.save(build, self.goal)
            code = pobcode.encode(xml)
            self.assertGreater(len(code), 1000)
            loaded = self.engine.measure_xml(pobcode.decode(code), self.goal, "Comet").extra
            self.assertEqual(loaded, self.raw(build))
            root = pobcode.parse(xml)
            gems = {g.get("nameSpec") for g in root.iterfind(".//Skill/Gem")}
            self.assertLessEqual({"Comet", *build.main.supports}, gems, "saved without its gems")
            nodes = {int(n) for n in root.find(".//Tree/Spec").get("nodes").split(",")}
            self.assertLessEqual(build.nodes | set(rewards_at(build.level)), nodes)

    def test_a_foreign_build_leaves_no_items_behind(self):
        before = self.raw(self.infernalist())
        for name in ("Comet", "Boneshatter"):
            xml = (ROOT / "reference" / "builds" / f"{name}.xml").read_text(encoding="utf-8")
            first = self.engine.measure_xml(xml, self.goal, name).extra
            self.assertEqual(self.raw(self.infernalist()), before)
            self.assertEqual(self.engine.measure_xml(xml, self.goal, name).extra, first)

    def test_errors_do_not_poison_the_next_build(self):
        good = self.raw(self.comet())
        for bad in (self.comet("No Such Support"), Build("Witch", "Titan", 90, (Group("Comet"),)),
                    self.comet().with_nodes([999_999])):
            with self.assertRaises(EngineError):
                self.engine.measure(bad, self.goal)
            self.assertEqual(self.raw(self.comet()), good)

    def test_a_killed_process_comes_back(self):
        good = self.raw(self.comet())
        self.engine.worker.process.kill()
        self.engine.worker.process.wait()
        self.assertEqual(self.raw(self.comet()), good)


class OldBuilds(Engine):
    def test_old_guides_give_the_same_numbers_as_back_then(self):
        """Saved by the old program with Path of Building 0.27. Effective HP must
        fit exactly, and so must hit damage where no hand-cast extra skill is
        involved, before we take back bonuses for "not having crit recently"."""
        same_hit = {"Boneshatter": "Boneshatter", "Lightning-Arrow": "Lightning Arrow"}
        for name in glob.glob(str(ROOT / "reference" / "builds" / "*.xml")):
            stem = Path(name).stem
            with self.subTest(stem):
                xml = Path(name).read_text(encoding="utf-8")
                old = pobcode.stats(pobcode.parse(xml))
                new = self.engine.measure_xml(xml, self.goal, same_hit.get(stem, "Comet"))
                self.assertAlmostEqual(new.ehp, old["TotalEHP"], delta=1)
                hit = new.extra["hopefulHit"]
                rage = 1 + (new.extra.get("rage") or 0) / 100       # the old program did not count it, and no shock
                rage *= 1 + (new.extra.get("states") or {}).get("enemy ShockVal", 0) / 100
                for rule in new.extra.get("ascended") or ():        # nor what its ascendancy brings in a fight
                    rage *= 1 + int(rule["says"].split("%")[0]) / 100
                self.assertLessEqual(sum(s.dps for s in new.sources if s.name == "hit"), 1.002 * rage * hit)
                if stem in same_hit:
                    self.assertAlmostEqual(hit / old["TotalDPS"], 1, places=4)
                else:
                    self.assertLess(hit, old["TotalDPS"])
                    self.assertGreater(hit, 0.8 * old["TotalDPS"])


    def test_measure_command_reads_codes_and_files(self):
        with tempfile.TemporaryDirectory() as folder:
            xml = (ROOT / "reference" / "builds" / "Lightning-Arrow.xml").read_text(encoding="utf-8")
            code = Path(folder) / "code.txt"
            code.write_text(pobcode.encode(xml), encoding="utf-8")
            done = subprocess.run([sys.executable, "-m", "buildfinder", "measure", str(code)], cwd=ROOT,
                                  capture_output=True, text=True)
            self.assertIn("Lightning Arrow: 572k DPS, 13.8k EHP", done.stdout, done.stderr)
            code.write_text("nonsense", encoding="utf-8")
            done = subprocess.run([sys.executable, "-m", "buildfinder", "measure", str(code)], cwd=ROOT,
                                  capture_output=True, text=True)
            self.assertEqual(done.returncode, 1)


class NoFreeLunch(Engine):
    def test_nothing_is_assumed_that_the_build_does_not_do(self):
        text = build_table(self.data, self.comet(), self.goal, CAMPAIGN)
        self.engine.worker.ask("measure", text)
        xml = self.engine.save(self.comet(), self.goal)
        root = pobcode.parse(xml)
        inputs = {i.get("name"): i.get("boolean") or i.get("number") or i.get("string")
                  for i in root.iterfind(".//ConfigSet/Input")}
        on = {k for k, v in inputs.items() if v == "true"}
        self.assertFalse({n for n in on if n.startswith(("condition", "use", "buff")) or "Demon" in n}, on)
        for name in ("multiplierDarkWhisper", "multiplierLeviathanScale", "purpleFlameStacks", "enemyCriticalWeaknessStacks"):
            self.assertIn(inputs.get(name), (None, "0"))
        for block in root.iterfind(".//CustomModifierBlock"):
            self.assertEqual((block.text or "").strip(), "")

    def test_no_bonus_for_not_having_crit_when_the_build_crits(self):
        """Moment of Truth gives critical damage "if you haven't dealt a Critical Hit
        Recently". Path of Building grants it always."""
        def with_passive(name):
            return self.raw(self.comet().with_item("Amulet", Item("Bloodstone Amulet", anoint=name)))["combined"]
        nothing = self.raw(self.comet().with_item("Amulet", Item("Bloodstone Amulet")))["combined"]
        self.assertAlmostEqual(with_passive("Moment of Truth"), nothing)
        self.assertGreater(with_passive("Arcane Intensity"), nothing)

    def test_too_many_auras_and_curses_are_refused(self):
        auras = [n for n in self.data.buffs(90) if self.data.skills[n].spirit >= 60][:4]
        build = self.comet().with_buffs(tuple(Group(n, role="buff") for n in auras))
        self.assertFalse(self.evaluate(build).valid)
        curses = [n for n in self.data.buffs(90) if self.data.skills[n].curse][:2]
        build = self.comet().with_buffs(tuple(Group(n, role="buff") for n in curses))
        self.assertFalse(self.evaluate(build).valid)

    def test_wrong_weapon_does_no_damage(self):
        for skill, weapon in (("Lightning Arrow", "Sacred Maul"), ("Boneshatter", "Warmonger Bow")):
            build = Build("Ranger", "Deadeye", 90, (Group(skill),), items=(("Weapon 1", Item(weapon)),))
            self.assertEqual(self.evaluate(build).score, 0)

    def test_detonate_dead_finds_no_corpse_next_to_a_boss(self):
        build = Build("Witch", "Lich", 90, (Group("Detonate Dead"),))
        self.assertEqual(self.evaluate(build).dps, 0)

    def test_a_slowly_growing_moon_does_not_hit_with_every_cast(self):
        for skill, most in (("Arohongui's Bloodmoon", 0.25), ("Living Bomb", 0.5), ("Flame Breath", 3.2)):
            verdict = self.evaluate(Build("Witch", "Lich", 90, (Group(skill),)))
            if verdict.raw_dps:
                source = verdict.facts.sources[0]
                self.assertLessEqual(source.max_uses_per_second, most, skill)
                self.assertLess(verdict.dps, verdict.raw_dps, skill)

    def test_damage_that_only_hits_others_does_not_count_on_a_boss(self):
        for skill, part in (("Lightning Arrow", "Beam"), ("Lightning Spear", "Lightning Bolts"),
                            ("Boneshatter", "Shockwave"), ("Ice Strike", "Third Strike")):
            info = self.data.skills[skill]
            self.assertNotIn(info.parts.index(part) + 1, info.usable, skill)
        self.assertFalse(self.data.skills["Magnetic Salvo"].shown)

    def test_supports_that_refuse_each_other(self):
        pair = ("Zarokh's Refrain", "Zarokh's Revolt")
        self.assertFalse(supports.allowed(self.search, self.comet(), 0, pair))
        self.assertTrue(any("refuses" in p for p in check(self.data, self.comet(*pair), self.goal)))

    def test_every_searchable_skill_can_be_measured(self):
        failed, silent = [], []
        for name, skill in self.data.skills.items():
            # skills from items, passives and supports have tests of their own
            if not skill.shown or skill.granted_by or skill.granted_at or skill.inside:
                continue
            best = 0
            for weapon in [None, *sorted(skill.weapons)]:
                bases = [b.name for b in self.data.bases.values() if b.weapon == weapon and b.level_req <= 90]
                items = (("Weapon 1", Item(sorted(bases, key=lambda b: -self.data.bases[b].level_req)[0])),) if bases else ()
                build = Build("Witch", "Lich", 90, (Group(name),), items=items)
                try:
                    best = max(best, self.engine.measure(build, self.goal).extra["combined"])
                except EngineError as error:
                    failed.append((name, str(error)[:80]))
            if not best:
                silent.append(name)
        self.assertEqual(failed, [])
        self.assertLess(len(silent), 30, silent)


class GameRules(Engine):
    def test_spell_affixes_of_two_elements_never_share_an_item(self):
        """A staff for Tornado once had +4 to Fire Spells and +4 to Cold Spells."""
        staff, pick = "Chiming Staff", lambda *names: Item("Chiming Staff", affixes=tuple(
            self.data.affix(next(m for m in self.data.rollable("Chiming Staff", 96).values() if m.id.startswith("Item:" + n))) for n in names))
        fire, cold = "GlobalFireSpellGemsLevelTwoHandWeaponPrefix", "GlobalColdSpellGemsLevelTwoHandWeaponPrefix"
        free = "GlobalSpellGemsLevelTwoHandWeaponPrefix", "MoreSpellDamageOnTwoHandWeapon"
        self.assertIn(staff, self.data.bases)
        complaint = "affixes that exclude each other"
        for names, fine in (((fire, *free), True), ((cold, *free), True), ((fire, cold), False), ((cold, fire, free[0]), False)):
            with self.subTest(names):
                item = pick(*names)
                self.assertEqual(self.data.item_allowed(item), fine)
                build = Build("Sorceress", "Stormweaver", 96, (Group("Comet"),)).with_item("Weapon 1", item)
                self.assertEqual(any(complaint in p for p in check(self.data, build, self.goal)), not fine)

    def test_made_items_give_what_they_say(self):
        ring = Item("Ruby Ring", affixes=(Affix("Item:IncreasedLife5"),))
        base = self.raw(self.comet())
        with_ring = self.raw(self.comet().with_item("Ring 1", ring))
        self.assertAlmostEqual(with_ring["resists"][0] - base["resists"][0], 25, delta=1)
        self.assertGreaterEqual(with_ring["life"] - base["life"], 69)

    def test_runes_anoints_and_free_properties_count(self):
        staff = self.comet()
        runed = staff.with_item("Weapon 1", Item("Chiming Staff", runes=("Perfect Iron Rune",) * 2))
        self.assertGreater(self.raw(runed)["combined"], 1.3 * self.raw(staff)["combined"])
        plain = staff.with_item("Amulet", Item("Bloodstone Amulet"))
        oiled = staff.with_item("Amulet", Item("Bloodstone Amulet", anoint="Arcane Intensity"))
        self.assertGreater(self.raw(oiled)["combined"], self.raw(plain)["combined"])
        for name in ("Mageblood",):
            values = {self.raw(staff.with_item("Belt", Item(self.data.uniques[name].base, "UNIQUE", name, choices=(c,))))["ehp"]
                      for c in self.data.uniques[name].pool}
            self.assertGreater(len(values), 1, f"properties of {name} change nothing")

    def test_steps_of_the_search_stay_legal(self):
        search = self.search.with_budget(6000)
        state = search.state(self.comet(level=70))
        for step in (lambda s: gear.fit(search, s, "Weapon 1"), lambda s: gear.fit(search, s, "Helmet"),
                     lambda s: supports.optimise(search, s, quick=True), lambda s: buffs.optimise(search, s),
                     lambda s: tree.grow(search, s, ascendancy=True)):
            new = step(state)
            self.assertGreaterEqual(new.score, state.score)
            self.assertEqual(check(self.data, new.build, self.goal), [])
            state = new


if __name__ == "__main__":
    unittest.main()
