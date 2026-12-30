"""Builds that others saved: read by Path of Building itself, and measured with the same numbers as the file.

Skipped when Path of Building is not there.
"""
import json
import random
import re
import unittest
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path

from buildfinder import importer, pobcode
from buildfinder.backend import BackendMissing
from buildfinder.check import check
from buildfinder.engine import CAMPAIGN, backend
from buildfinder.engine.text import sockets
from buildfinder.evaluator import Evaluator
from buildfinder.model import Build, Goal, Group, Item
from buildfinder.search import tree
from buildfinder.search.core import Search
from buildfinder.treegraph import Node, TreeGraph

ROOT = Path(__file__).resolve().parent.parent
FILES = sorted((ROOT / "reference" / "builds").glob("*.xml"))
BACKEND = None
MONSTERS = "Metadata/Monsters/"
WOLF, CROW = MONSTERS + "Wolves/Wolf1", MONSTERS + "CrowBell/CrowBellBossMinion1"

AMULET = """Rarity: RARE
Doom Locket
Bloodstone Amulet
Item Level: 80
Implicits: 3
{enchant}Allocates Arcane Intensity
+(30-40) to maximum Life
+12% to Chaos Resistance
+50 to maximum Mana
Corrupted"""
ROBE = """Rarity: RARE
Soul Cloak
Vile Robe
Unique ID: 0123456789abcdef
Item Level: 82
Quality: 27
Sockets: S S S
Rune: Perfect Mind Rune
Rune: Perfect Desert Rune
Rune: Perfect Glacial Rune
Implicits: 0
+90 to maximum Energy Shield
{range:0.25}(80-91)% increased Energy Shield
Twice Corrupted"""
SCEPTRE = """Rarity: RARE
Corpse Call
Shrine Sceptre
Item Level: 80
Quality: 10
Implicits: 1
Grants Skill: Level 17 Purity of Fire
+40 to Spirit"""
WAND = """Rarity: RARE
Corpse Song
Acrid Wand
Item Level: 80
Implicits: 1
Grants Skill: Level 18 Decompose
90% increased Spell Damage"""


def setUpModule():
    global BACKEND
    try:
        BACKEND = backend(1)
    except BackendMissing as error:
        raise unittest.SkipTest(str(error))


def tearDownModule():
    if BACKEND:
        BACKEND.engines[0].close()


def unique(name, base, *lines) -> str:
    return "\n".join(["Rarity: UNIQUE", name, base, "Item Level: 80", *lines])


class File:
    """A saved build that gets parts our own engine never writes."""

    def __init__(self, xml: str):
        self.root, self.last = ET.fromstring(xml), 900

    def item(self, raw: str, slot: str) -> "File":
        self.last += 1
        items = self.root.find("Items")
        item = ET.Element("Item", id=str(self.last))
        item.text = raw
        items.insert(0, item)
        if slot.startswith("Jewel "):
            ET.SubElement(self.root.find("Tree/Spec/Sockets"), "Socket", nodeId=slot[6:], itemId=str(self.last))
        for place in items.iterfind("ItemSet/Slot"):
            if place.get("name") == slot:
                place.set("itemId", str(self.last))
                place.set("active", "true")
        return self

    def group(self, *gems, **attributes) -> "File":
        group = ET.SubElement(self.root.find("Skills/SkillSet"), "Skill", {"enabled": "true", **attributes})
        for gem in gems:
            gem = {"nameSpec": gem} if isinstance(gem, str) else gem
            ET.SubElement(group, "Gem", {"level": "20", "quality": "0", "enabled": "true", "count": "1",
                                         **{k: str(v) for k, v in gem.items()}})
        return self

    def nodes(self, *ids, **weapon_sets) -> "File":
        spec = self.root.find("Tree/Spec")
        spec.set("nodes", ",".join([spec.get("nodes"), *map(str, ids)]))
        for name, node in weapon_sets.items():
            ET.SubElement(spec, name, nodes=str(node))
        return self

    def select(self, number: int) -> "File":
        self.root.find("Build").set("mainSocketGroup", str(number))
        return self

    def __str__(self) -> str:
        return ET.tostring(self.root, encoding="unicode")


class Import(unittest.TestCase):
    maxDiff = 3000

    def setUp(self):
        self.data, self.engine, self.goal = BACKEND.data, BACKEND.engines[0], Goal()
        self.search = Search(self.data, Evaluator([self.engine], self.goal), random.Random(1))

    def comet(self, *supports, **more) -> Build:
        return Build("Sorceress", "Stormweaver", 90, (Group("Comet", supports or ("Elemental Focus",)),),
                     items=(("Weapon 1", Item("Chiming Staff")),), **more)

    def summoner(self, *groups) -> Build:
        return Build("Witch", "Infernalist", 90, groups, items=(("Weapon 1", Item("Rattling Sceptre")),))

    def file(self, build: Build | None = None) -> File:
        return File(self.engine.save(build or self.comet(), self.goal))

    def passive(self, name: str) -> int:
        return next(n.id for n in self.data.tree.nodes.values() if n.name == name)

    def raw(self, build: Build) -> dict:
        return self.engine.measure(build, self.goal).extra

    def saved(self, build: Build) -> dict:
        """What Path of Building makes of our export of this build."""
        code = pobcode.encode(self.engine.save(build, self.goal))
        return self.engine.measure_xml(pobcode.decode(code), self.goal, build.main.skill, army=build.army).extra

    def same(self, file) -> importer.Imported:
        """Reads it and makes sure that nothing changed, also after an export and a second import."""
        done = importer.read(BACKEND, str(file))
        for number in done.drift:
            self.assertAlmostEqual(number, 1, delta=0.001, msg=done.notes)
        ours = self.raw(done.build)
        self.assertEqual(self.saved(done.build), ours, "the export has other numbers")
        again = importer.read(BACKEND, pobcode.encode(self.engine.save(done.build, self.goal)))
        self.assertEqual(again.build, done.build)
        self.assertEqual(again.drift, (1.0, 1.0))
        self.assertEqual(check(self.data, done.build, self.goal, done.build), [])
        return done

    def roles(self, done) -> dict:
        return {g.skill: (g.role, bool(g.raw)) for g in done.build.groups}


class WholeFiles(Import):
    def test_the_four_old_builds_are_read_without_any_loss(self):
        for path in FILES:
            with self.subTest(path.stem):
                text = path.read_text(encoding="utf-8")
                done = self.same(text)
                self.assertEqual(done.notes, ())
                self.assertEqual(self.raw(done.build), self.engine.measure_xml(text, self.goal, done.build.main.skill).extra)
                self.assertAlmostEqual(done.shown["TotalEHP"], self.raw(done.build)["ehp"], delta=1)
                self.assertFalse(done.build.nodes & set(CAMPAIGN))
                self.assertTrue(all(i.own and i.raw.startswith("Rarity:") for _, i in done.build.all_items()))
                self.assertFalse(done.build.main.raw, "the search could not change its supports")

    def test_everything_works_after_the_changes_a_search_makes(self):
        """Exchanged runes, anoints, supports, items and passives, measured in any order."""
        own = importer.read(BACKEND, FILES[2].read_text(encoding="utf-8")).build
        helmet, amulet = own.item("Helmet"), own.item("Amulet")
        leaf = next(n for n in sorted(own.nodes) if self.data.tree.nodes[n].kind == "notable"
                    and sum(o in own.nodes for o in self.data.tree.links[n]) == 1)
        changed = {
            "as it was": own,
            "other rune": own.with_item("Helmet", replace(helmet, runes=("Perfect Mind Rune",))),
            "no rune": own.with_item("Helmet", replace(helmet, runes=())),
            "anoint": own.with_item("Amulet", replace(amulet, anoint="Heavy Frost")),
            "made staff": own.with_item("Weapon 1", Item("Chiming Staff")),
            "no belt": own.with_item("Belt", None),
            "three supports": own.with_main(own.main.with_supports(own.main.supports[:3])),
            "no buffs": own.with_buffs(()),
            "one passive less": own.with_nodes(own.nodes - {leaf}),
            "no jewels": replace(own, jewels=()),
            "a made build": self.comet(),
        }
        first = {name: self.raw(build) for name, build in changed.items()}
        self.assertGreater(first["other rune"]["mana"], first["no rune"]["mana"])
        for name in set(changed) - {"as it was", "anoint"}:
            self.assertNotEqual(first[name], first["as it was"], name)
        for name, build in changed.items():
            with self.subTest(name):
                self.assertEqual(self.saved(build), first[name])
        order = list(changed) * 3
        random.Random(2).shuffle(order)
        for name in order:
            self.assertEqual(self.raw(changed[name]), first[name], name)
        self.assertEqual(changed["one passive less"].options, own.options, "the choices of the campaign are lost")

    def test_the_page_can_draw_it_and_nothing_stays_behind(self):
        file = self.file().item(AMULET, "Amulet").item(ROBE, "Body Armour").group("Blasphemy", "Enfeeble")
        file.item("Rarity: MAGIC\nUltimate Life Flask\nItem Level: 80\nQuality: 20\nImplicits: 0", "Flask 1")
        file.item("Rarity: MAGIC\nThawing Charm\nItem Level: 80\nImplicits: 0", "Charm 1")
        build = importer.read(BACKEND, str(file)).build
        before = self.raw(build)
        shown = json.loads(BACKEND.picture(BACKEND.export(build, self.goal)))
        self.assertEqual(self.raw(build), before)
        items = {i["slot"]: i for i in shown["items"]}
        self.assertEqual({s: items[s]["base"] for s in ("Amulet", "Body Armour", "Flask 1", "Charm 1")},
                         {"Amulet": "Bloodstone Amulet", "Body Armour": "Vile Robe", "Flask 1": "Ultimate Life Flask",
                          "Charm 1": "Thawing Charm"})
        self.assertEqual(items["Amulet"]["title"], "Doom Locket")
        self.assertTrue(any("Arcane Intensity" in line for line in items["Amulet"]["lines"]))
        self.assertIn(["Blasphemy", "Enfeeble"], [[g["name"] for g in group["gems"]] for group in shown["groups"]])
        self.assertNotIn("Default Attack", [group["source"] for group in shown["groups"]])


class Items(Import):
    def test_corrupted_items_keep_their_rolls_sockets_and_double_implicits(self):
        done = self.same(self.file().item(AMULET, "Amulet").item(ROBE, "Body Armour"))
        amulet, robe = done.build.item("Amulet"), done.build.item("Body Armour")
        self.assertEqual((amulet.base, amulet.rarity, amulet.anoint), ("Bloodstone Amulet", "RARE", "Arcane Intensity"))
        self.assertNotIn("Allocates", amulet.raw)
        self.assertIn("Implicits: 2", amulet.raw)
        self.assertEqual(robe.runes, ("Perfect Mind Rune", "Perfect Desert Rune", "Perfect Glacial Rune"))
        self.assertNotIn("Perfect", robe.raw)
        self.assertEqual(sockets(robe), 3)
        self.assertEqual(robe.raw.split("\n")[:3], ["Rarity: RARE", "Soul Cloak", "Vile Robe"])
        for line in ("Quality: 27", "Sockets: S S S", "Twice Corrupted"):
            self.assertIn(line, robe.raw)
        self.assertNotIn("0123456789abcdef", str(done.build), "the number of the item belongs to the player")
        plain = self.raw(done.build)
        self.assertGreater(plain["energyShield"], self.raw(done.build.with_item(
            "Body Armour", replace(robe, raw=robe.raw.replace("Quality: 27", "Quality: 20"))))["energyShield"])
        # the search takes one rune out, there are still three holes
        two = done.build.with_item("Body Armour", replace(robe, runes=robe.runes[:2]))
        self.assertLess(self.raw(two)["resists"][1], plain["resists"][1])
        self.assertEqual(self.raw(two)["resists"][0], plain["resists"][0])
        self.assertEqual(self.saved(two), self.raw(two))
        self.assertEqual(self.engine.save(two, self.goal).count("Sockets: S S S"), 1)
        # another anoint takes the place of the old one
        other = done.build.with_item("Amulet", replace(amulet, anoint="Heart of Oak"))
        texts = "".join(i.text for i in ET.fromstring(self.engine.save(other, self.goal)).iterfind("Items/Item"))
        self.assertIn("Allocates Heart of Oak", texts)
        self.assertNotIn("Arcane Intensity", texts)

    def test_uniques_keep_the_chosen_variant(self):
        belts = [Item("Utility Belt", "UNIQUE", "Mageblood", choices=(c,)) for c in self.data.uniques["Mageblood"].pool[:3]]
        seen = set()
        for belt in belts:
            done = self.same(self.file(self.comet().with_item("Belt", belt)))
            item = done.build.item("Belt")
            self.assertEqual((item.unique, item.base, item.own), ("Mageblood", "Utility Belt", True))
            seen.add(json.dumps(self.raw(done.build), sort_keys=True))
        self.assertGreater(len(seen), 1)

    def test_flasks_and_charms_stay_but_do_not_count(self):
        without = self.raw(self.comet())
        file = self.file().item("Rarity: MAGIC\nUltimate Mana Flask\nItem Level: 80\nQuality: 20\nImplicits: 0", "Flask 2")
        file.item(unique("The Fall of the Axe", "Silver Charm", "Implicits: 1", "Used when you are affected by a Slow",
                         "Grants Onslaught during effect"), "Charm 1")
        done = self.same(file)
        self.assertEqual({s for s, _ in done.build.items}, {"Weapon 1", "Flask 2", "Charm 1"})
        self.assertEqual(self.raw(done.build)["speed"], without["speed"])
        self.assertTrue(any("flasks" in note and "charms" in note for note in done.notes))
        self.assertFalse(self.data.bases["Silver Charm"].craftable)

    def test_bases_and_uniques_we_never_offer_are_only_added_for_this_build(self):
        item = ROBE.replace("Vile Robe", "Runeforged Vile Robe").replace("Twice Corrupted", "Corrupted")
        done = self.same(self.file().item(item, "Body Armour").item(
            unique("Old Relic", "Heavy Belt", "Implicits: 0", "+50 to maximum Life"), "Belt"))
        self.assertEqual(done.build.item("Body Armour").base, "Runeforged Vile Robe")
        self.assertTrue(self.data.runes_for("Runeforged Vile Robe", self.goal))
        for budget in ("any", "high"):
            goal = Goal(budget=budget)
            self.assertNotIn("Runeforged Vile Robe", [b.name for b in self.data.bases_for("Body Armour", done.build)])
            offers = self.data.uniques_for("Belt", done.build, goal) + self.data.free_uniques_for("Belt", done.build, goal)
            self.assertNotIn("Old Relic", [i.unique for i in offers])

    def test_items_path_of_building_drops_are_named(self):
        done = importer.read(BACKEND, str(self.file().item("Rarity: RARE\nGone Girdle\nImaginary Belt\n+5 to Strength", "Belt")))
        self.assertTrue(any("Gone Girdle, Imaginary Belt (Belt)" in note for note in done.notes), done.notes)

    def test_the_weapons_of_the_main_skill_become_the_first_set(self):
        both = tree.force(self.search, self.comet(), [self.passive("Arcane Intensity"), self.passive("Heavy Frost")])
        staff = "\n".join(("Rarity: RARE", "Third Eye", "Chiming Staff", "Item Level: 80", "Quality: 5", "Implicits: 1",
                           "Grants Skill: Level 15 Sigil of Power", "80% increased Spell Damage"))
        file = self.file(both).item(WAND, "Weapon 1").item(SCEPTRE, "Weapon 2").item(staff, "Weapon 1 Swap")
        file.nodes(WeaponSet1=self.passive("Heavy Frost"), WeaponSet2=self.passive("Arcane Intensity"))
        for name, on in (("set1", "false"), ("set2", "true")):
            file.root.find("Skills/SkillSet/Skill").set(name, on)
        file.group("Spark", set1="true", set2="false").group("Archmage")
        done = self.same(file)
        self.assertEqual({s: i.base for s, i in done.build.items},
                         {"Weapon 1": "Chiming Staff", "Weapon 1 Swap": "Acrid Wand", "Weapon 2 Swap": "Shrine Sceptre"})
        self.assertIn(self.passive("Arcane Intensity"), done.build.nodes)
        self.assertNotIn(self.passive("Heavy Frost"), done.build.nodes)
        self.assertEqual(self.roles(done), {"Comet": ("main", False), "Spark": ("kept", True), "Archmage": ("buff", False)})
        self.assertTrue(any("weapon set 2" in note for note in done.notes))
        self.assertTrue(any("1 passive for the other weapon set" in note for note in done.notes))


class Gems(Import):
    def test_levels_above_the_limit_auras_curses_and_movement(self):
        file = self.file().group({"nameSpec": "Archmage", "level": 21, "quality": 20}).group({"nameSpec": "Trinity", "level": 18})
        file.group({"nameSpec": "Elemental Weakness", "level": 19}).group("Blink").group("Frost Bomb", enabled="false")
        file.group("Gem of Yesterday")
        gem = file.root.find("Skills/SkillSet/Skill/Gem")
        for name, value in (("corruptLevel", "1"), ("corrupted", "true"), ("quality", "23")):
            gem.set(name, value)
        done = self.same(file)
        self.assertEqual((done.build.main.level, done.build.main.quality, done.build.main.exact), (21, 23, True))
        self.assertEqual({g.skill: (g.role, g.level) for g in done.build.buffs},
                         {"Archmage": ("buff", 21), "Trinity": ("buff", 18), "Elemental Weakness": ("buff", 19), "Blink": ("kept", 20)})
        lower = done.build.with_main(replace(done.build.main, level=20, quality=20))
        self.assertGreater(self.raw(done.build)["combined"], 1.03 * self.raw(lower)["combined"])
        self.assertTrue(any("1 gem group switched off" in note for note in done.notes), done.notes)
        self.assertTrue(any("Gem of Yesterday" in note for note in done.notes), done.notes)

    def test_groups_that_are_not_plain_stay_as_they_are(self):
        file = self.file().group("Blasphemy", "Enfeeble", "Temporal Chains").group("Cast on Critical", "Spark")
        done = self.same(file.group("Herald of Ice"))
        self.assertEqual(self.roles(done), {"Comet": ("main", False), "Blasphemy": ("kept", True),
                                            "Cast on Critical": ("kept", True), "Herald of Ice": ("kept", False)})
        spirit = self.raw(done.build)["spiritUsed"]
        self.assertGreater(spirit - self.raw(done.build.with_buffs(
            g for g in done.build.buffs if g.skill != "Blasphemy"))["spiritUsed"], 60, "two curses cost Spirit twice")
        self.assertTrue(any(note.startswith("Blasphemy stays exactly as it is") for note in done.notes))

    def test_a_main_skill_that_does_nothing_gives_way(self):
        done = self.same(self.file().group("Archmage").group("Spark").select(3))       # the second one is the sigil of the staff
        self.assertEqual(done.build.main.skill, "Comet")
        self.assertTrue(any("Archmage is selected" in note for note in done.notes), done.notes)

    def test_damage_that_comes_from_a_support(self):
        file = self.file()
        groups = file.root.find("Skills/SkillSet")
        groups.remove(groups[0])
        done = self.same(file.group("Despair", "Doedre's Undoing", mainActiveSkill="2").select(1))
        self.assertTrue(done.build.main.raw)
        self.assertGreater(self.raw(done.build)["combined"], 0)

    def test_granted_skills_are_not_stored_but_what_the_player_did_with_them_is(self):
        file = self.file().item(WAND, "Weapon 1").item(SCEPTRE, "Weapon 2")
        plain = self.same(file).build
        self.assertEqual([g.skill for g in plain.groups], ["Comet"])
        self.assertGreater(self.raw(plain)["resists"][0], self.raw(plain.with_item("Weapon 2", None))["resists"][0])
        for enabled in ("true", "false"):
            root = File(self.engine.save(plain, self.goal))
            aura = next(g for g in root.root.iterfind("Skills/SkillSet/Skill") if g.get("source"))
            ET.SubElement(aura, "Gem", nameSpec="Vitality I", level="1", quality="0", enabled="true")
            aura.set("enabled", enabled)
            done = self.same(root)
            self.assertEqual(self.roles(done)["Purity of Fire"], ("kept", True))
            self.assertEqual(self.raw(done.build)["resists"] == self.raw(plain)["resists"], enabled == "true")
            # without the sceptre there is nothing to support, and that is no error
            self.assertEqual(self.raw(done.build.with_item("Weapon 2", None)), self.raw(plain.with_item("Weapon 2", None)))

    def test_a_main_skill_that_an_item_grants_needs_that_item(self):
        maul = Build("Warrior", "Titan", 90, (Group("Boneshatter"),), items=(("Weapon 1", Item("Sacred Maul")),))
        file = self.file(maul).group({"nameSpec": "Mace Strike", "skillId": "Melee2HMacePlayer"},
                                     source="Default Attack", slot="Weapon 1").select(2)
        done = self.same(file)
        self.assertEqual(self.roles(done), {"Mace Strike": ("main", True), "Boneshatter": ("kept", False)})
        self.assertGreater(self.raw(done.build)["combined"], 0)
        gone = self.engine.measure(done.build.with_item("Weapon 1", None), self.goal)
        self.assertTrue(any("Mace Strike is not granted" in p for p in gone.problems), gone.problems)
        self.assertEqual(self.engine.measure(done.build, self.goal).problems, ())

    def test_what_is_typed_in_by_hand_does_not_count(self):
        file = self.file()
        file.root.find("Config/ConfigSet/CustomModifierBlock").text = "100% more Damage\n+500 to maximum Life"
        done = self.same(file)
        self.assertEqual(self.raw(done.build), self.raw(self.comet()))
        self.assertTrue(any("typed in by hand" in note for note in done.notes))


class Minions(Import):
    def test_spectres_companions_and_others_beside_them(self):
        spectres = self.summoner(
            Group("Summon Spectre", monster=WOLF, count=2), Group("Skeletal Warrior", role="kept", count=3),
            Group("Tamed Companion", role="kept", monster=WOLF), Group("Summon Spectre", role="kept", monster=CROW))
        done = self.same(self.engine.save(spectres, self.goal))
        found = [(g.skill, g.monster, g.count, bool(g.raw)) for g in done.build.groups]
        self.assertEqual(found, [(g.skill, g.monster, g.count, False) for g in spectres.groups] + [("Skeletal Warrior", "", 2, True)],
                         "the sceptre calls some as well")
        self.assertEqual([g.role for g in done.build.groups], ["main", "minion", "minion", "kept", "minion"], "the crow deals nothing")
        self.assertEqual(done.build.army, ("Skeletal Warrior", "Tamed Companion", "@Skeletal Warrior"))
        alone = replace(done.build, groups=tuple(replace(g, role="kept") if g.role == "minion" else g for g in done.build.groups))
        self.assertEqual(self.raw(alone)["minions"], self.raw(spectres)["minions"])
        self.assertGreater(self.raw(done.build)["minions"]["dps"], 0)

    def test_a_companion_as_the_main_skill(self):
        build = self.summoner(Group("Tamed Companion", monster=WOLF), Group("Summon Spectre", role="kept", monster=CROW))
        done = self.same(self.engine.save(build, self.goal))
        self.assertEqual((done.build.main.skill, done.build.main.monster), ("Tamed Companion", WOLF))
        self.assertGreater(done.build and self.raw(done.build)["minions"]["dps"], 0)

    def test_the_chosen_skill_of_the_minion_is_a_part_and_a_weak_one_stays_main(self):
        """Path of Building names saved spectres after their monster, the gem tells what they are."""
        parts = max(range(1, 4), key=lambda p: self.raw(self.summoner(Group("Skeletal Sniper", count=4, part=p)))["speed"])
        for part in {1, 2, parts}:
            build = self.summoner(Group("Skeletal Sniper", count=4, part=part), Group("Spark", role="kept"))
            done = self.same(self.engine.save(build, self.goal))
            self.assertEqual((done.build.main.skill, done.build.main.part, done.build.main.raw), ("Skeletal Sniper", part, ""))
        done = self.same(self.engine.save(self.summoner(Group("Raging Spirits"), Group("Spark", role="kept")), self.goal))
        self.assertEqual(done.build.main.skill, "Raging Spirits")


class Trees(Import):
    def near(self, build: Build, wanted) -> Build:
        return tree.force(self.search, build, [wanted])

    def test_conditional_passives_stay_and_do_nothing_without_their_condition(self):
        """The Oracle walks paths nobody else can see."""
        character, unseen = self.data.classes["Oracle"], self.passive("The Unseen Path")
        base = self.near(replace(self.comet(), character=character, ascendancy="Oracle"), unseen)
        raw = json.loads(next((ROOT / "cache").glob("game-*.json")).read_text(encoding="utf-8"))["nodes"]
        whole = TreeGraph({n["id"]: Node(n["id"], n["name"], n["kind"], tuple(n["links"]), n["ascendancy"]) for n in raw})
        closed = {n["id"] for n in raw if n["closed"] and not n["ascendancy"]}
        paths = whole.reach(frozenset(), self.data.starts[character])
        way = min((paths[n["id"]] for n in raw if n["id"] in closed and n["id"] in paths
                   and any(re.fullmatch(r"\d+% increased (Spell |Elemental )?Damage", line) for line in n["stats"])), key=len)
        done = self.same(self.file(base).nodes(*way))
        self.assertLessEqual(set(way), done.build.nodes)
        self.assertTrue(any("condition" in note for note in done.notes), done.notes)
        world = frozenset(n for n in done.build.nodes if not self.data.tree.nodes[n].ascendancy)
        self.assertTrue(self.data.tree.is_connected(world, self.data.starts[character]))
        self.assertGreater(self.raw(done.build)["combined"], self.raw(done.build.with_nodes(done.build.nodes - closed))["combined"])
        blind = done.build.with_nodes(done.build.nodes - {unseen})
        self.assertEqual(self.raw(blind), self.raw(blind.with_nodes(blind.nodes - closed)))
        # one condition behind another: 20677 opens 10451, and that one opens 2024
        for given, left in (((20677, 10451, 2024), {20677, 10451, 2024}), ((10451, 2024), set())):
            root = ET.fromstring(self.engine.save(replace(self.comet(), nodes=frozenset(given)), self.goal))
            self.assertEqual({int(n) for n in root.find("Tree/Spec").get("nodes").split(",")} & {20677, 10451, 2024}, left)

    def test_versions_and_weapon_passives_of_the_master_at_arms(self):
        """His third weapon set, passives that only count for one set, and some behind a choice."""
        base = replace(self.comet(), character=self.data.classes["Master at Arms"], ascendancy="Master at Arms",
                       groups=(Group("Boneshatter"),), items=(("Weapon 1", Item("Sacred Maul")),))
        base = self.near(base, self.passive("Lessons in War")).with_choice("options", self.passive("Lessons in War"), "19007")
        base = self.near(base, self.passive("Manifold Master"))
        maul = "Rarity: RARE\nBig One\nSacred Maul\nItem Level: 80\nQuality: 12\nImplicits: 0\n150% increased Physical Damage"
        file = self.file(base).item(maul, "Weapon 1 Set 3").nodes(15234, 18262, 8478, WeaponSet1=18262, WeaponSet3=8478)
        for name in ("set1", "set2"):
            file.root.find("Skills/SkillSet/Skill").set(name, "false")
        done = self.same(file)
        self.assertLessEqual({15234, 8478}, done.build.nodes)
        self.assertNotIn(18262, done.build.nodes)
        self.assertIn("Big One", done.build.item("Weapon 1").raw)
        self.assertEqual([s for s, _ in done.build.items], ["Weapon 1", "Weapon 1 Set 3"])

    def socket(self) -> tuple[int, Build]:
        start = self.data.starts["Sorceress"]
        paths = self.data.tree.reach(frozenset(), start)
        node = min((n.id for n in self.data.tree.nodes.values() if n.kind == "socket" and n.id in paths),
                   key=lambda n: len(paths[n]))
        return node, self.near(self.comet(), node)

    def test_passives_that_only_a_jewel_connects(self):
        node, base = self.socket()
        every = [n.id for n in self.data.tree.nodes.values() if n.kind == "notable" and not n.ascendancy]
        ring = unique("Controlled Metamorphosis", "Diamond", "Radius: Variable", "Limited to: 1", "Implicits: 0",
                      "Only affects Passives in Medium-Large Ring",
                      "Passives in Radius can be Allocated without being connected to your tree")
        done = self.same(self.file(base).item(ring, f"Jewel {node}").nodes(*every))
        far = done.build.nodes - base.nodes
        self.assertGreater(len(far), 5)
        self.assertTrue(any("without a connection" in note for note in done.notes), done.notes)
        main = frozenset(done.build.nodes)
        self.assertTrue(self.data.tree.is_connected(main, self.data.starts["Sorceress"]))
        # The search may take the socket out, then they are gone too, but it cannot walk on from them.
        rest = self.data.tree.without(main, self.data.starts["Sorceress"], node)
        loose = [n for n in far if self.data.tree.links[n] == (node,)]
        self.assertTrue(loose)
        self.assertFalse(rest & set(loose))
        # The next import starts with the whole tree again.
        importer.read(BACKEND, str(self.file(base)))
        self.assertTrue(all(node not in self.data.tree.links[n] for n in loose))

    def test_a_second_start_and_sockets_that_an_item_brings_along(self):
        node, base = self.socket()
        start = self.data.starts["Warrior"]
        first = next(n for n in self.data.tree.links[start] if self.data.tree.nodes[n].kind != "start")
        split = unique("Split Personality", "Ruby", "Limited to: 1", "Implicits: 0",
                       "Can Allocate Passive Skills from the Warrior's starting point", "Corrupted")
        self.assertIn(first, self.same(self.file(base).item(split, f"Jewel {node}").nodes(first)).build.nodes)
        voices = unique("Voices", "Sapphire", "Limited to: 1", "Implicits: 0", "Allocates 3 Sinister Jewel sockets", "Corrupted")
        file = self.file(base).item(voices, f"Jewel {node}")
        for extra in (23960, 26178, 3367, 39087, 62152):
            file.item("Rarity: RARE\nHate Spark\nSapphire\nImplicits: 0\n5% increased maximum Energy Shield", f"Jewel {extra}")
        done = self.same(file)
        slots = [s for s, _ in done.build.items if s.startswith("Jewel")]
        self.assertEqual(len(slots), 3)
        self.assertTrue(any("2 jewels in sockets" in note for note in done.notes), done.notes)
        fewer = done.build.with_nodes(done.build.nodes)
        self.assertEqual([s for s, _ in fewer.items if s.startswith("Jewel")], slots, "a change of the tree drops them")

    def test_a_timeless_jewel_changes_the_passives_around_it(self):
        base = self.near(self.near(self.comet(), 36130), self.passive("Eldritch Battery"))
        hate = unique("Undying Hate", "Timeless Jewel", "Radius: Very Large", "Limited to: 1 Historic", "Implicits: 0",
                      "Glorifying the defilement of 2000 souls in tribute to Kurgal",
                      "Passives in radius are Conquered by the Abyssals", "Historic")
        done = self.same(self.file(base).item(hate, "Jewel 36130"))
        without = done.build.with_jewel(36130, None)
        self.assertNotEqual(self.raw(done.build)["energyShield"], self.raw(without)["energyShield"])
        self.assertEqual(self.raw(without)["energyShield"], self.raw(base)["energyShield"], "it left something behind")

    def test_runes_in_the_body(self):
        monk = Build("Monk", "Martial Artist", 90, (Group("Ice Strike"),), items=(("Weapon 1", Item("Sinister Quarterstaff")),))
        file = self.file(self.near(monk, self.passive("Runic Meridians")))
        next(s for s in file.root.iterfind("Items/ItemSet/RuneSlot") if s.get("slotName") == "Helmet Rune #1").set(
            "runeName", "Perfect Mind Rune")
        done = self.same(file)
        self.assertGreater(self.raw(done.build)["mana"], self.raw(done.build.with_item("Helmet Rune #1", None))["mana"])

    def test_rewards_of_the_campaign(self):
        file = self.file()
        spec = file.root.find("Tree/Spec")
        spec.set("nodes", ",".join(n for n in spec.get("nodes").split(",") if n not in ("9654", "14354")))
        for node, effect in ((7855, 28411), (61963, 28333)):
            ET.SubElement(spec.find("Overrides"), "VariantOverride", nodeId=str(node), effectId=str(effect))
        done = importer.read(BACKEND, str(file.nodes(57906)))
        self.assertEqual(done.build.options, ((7855, "28411"), (61963, "28333")))
        self.assertIn(57906, done.build.nodes)
        self.assertTrue(any("lacks 2 rewards" in note for note in done.notes), done.notes)
        self.assertEqual(done.drift, (1.0, 1.0), "rewards that the file lacks are no mistake of the copy")
        self.assertGreater(self.raw(done.build)["mana"], self.raw(done.build.with_nodes(()))["mana"])

    def test_an_older_tree_is_read_as_it_is_today(self):
        text = str(self.file()).replace('treeVersion="1_0"', 'treeVersion="0_3"')
        done = importer.read(BACKEND, text)
        self.assertTrue(any("older version of the game (0.3)" in note for note in done.notes), done.notes)
        self.assertEqual(done.drift, (1.0, 1.0))


class Broken(Import):
    def test_broken_files_give_a_plain_message_and_leave_nothing_behind(self):
        good, before = str(self.file()), self.raw(self.comet())
        cases = {
            "nothing in it": "<PathOfBuilding2/>",
            "only a character": "<PathOfBuilding2><Build level='90' className='Witch' ascendClassName='Lich'/></PathOfBuilding2>",
            "no class": good.replace("classId=", "clazz=").replace("classInternalId=", "clazz2="),
            "no ascendancy": good.replace('ascendClassId="1"', 'ascendClassId="0"').replace(
                f'ascendancyInternalId="{ET.fromstring(good).find("Tree/Spec").get("ascendancyInternalId")}"', 'ascendancyInternalId=""'),
        }
        for name, text in cases.items():
            with self.subTest(name):
                with self.assertRaises(ValueError) as raised:
                    importer.read(BACKEND, text)
                self.assertNotIn(".lua", str(raised.exception))
        self.assertEqual(self.raw(self.comet()), before)
        self.assertEqual(importer.read(BACKEND, good).drift, (1.0, 1.0))


if __name__ == "__main__":
    unittest.main()
