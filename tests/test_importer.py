"""What the importer makes of a description, without Path of Building.

The descriptions are small and made by hand, in the form of ``Engine.read_xml``.
"""
import math
import unittest
from dataclasses import replace

from buildfinder import importer, pobcode
from buildfinder.backend import Backend
from buildfinder.engine import EngineError
from buildfinder.engine.text import build_table, sockets
from buildfinder.gamedata import Base
from buildfinder.model import Goal, Group, Item
from buildfinder.realism import Facts, Source

from . import world

XML = "<PathOfBuilding2><Build><PlayerStat stat='Life' value='1234'/></Build></PathOfBuilding2>"


def gems(name, *supports, key="#1", main=False, **more) -> dict:
    skill = {"name": name, "level": 20, "quality": 20, "count": 1, "part": 1, "monster": "",
             "info": {"tags": [], "weapons": [], "parts": [""], "text": "", "minion": False, "spirit": 0}}
    skill.update({k: more.pop(k) for k in list(more) if k in skill})
    return {"key": key, "main": main, "granted": False, "changed": False, "enabled": True, "odd": [], "unknown": [], "source": "",
            "raw": f'<Skill label="{name}"/>', "dps": 100 if main else 0, "skill": skill,
            "supports": [{"name": s, "family": s, "lineage": False, "level": 0, "tier": 0} for s in supports], **more}


def passive(number, kind="normal", links=(100,), **more) -> dict:
    return {"id": number, "name": f"P{number}", "kind": kind, "links": list(links), "stats": [], "ascendancy": "", "options": [],
            "parent": 0, "free": False, "closed": False, "choice": "", "set": 0, "quest": False, "granted": False, "hub": 0, **more}


def worn(slot, base, *lines, rarity="RARE", title="Old Thing", kind="Ring", **more) -> dict:
    raw = "\n".join([f"Rarity: {rarity}", title, base, *lines])
    return {"slot": slot, "node": 0, "rarity": rarity, "title": title, "runes": [], "anoint": "", "corrupted": False, "raw": raw,
            "base": {"id": f"Metadata/{base}", "name": base, "type": kind, "subType": "", "tags": [], "level": 5, "implicit": ""}, **more}


def description(**more) -> dict:
    return {"class": "Mage", "ascendancy": "Seer", "level": 90, "selected": "#1", "weaponSet": 1, "groups": [gems("Bolt", main=True)],
            "nodes": [passive(n) for n in importer.CAMPAIGN], "items": [], "tattoos": [], "idleJewels": 0, "unknownPassives": 0,
            "unread": [], "ignored": [], "oldTree": "", "sets": 1, **more}


class Engine:
    def __init__(self, found, ours=(100.0, 10.0), file=(100.0, 10.0)):
        self.found, self.ours, self.file, self.asked = found, ours, file, []

    def read_xml(self, xml):
        if isinstance(self.found, Exception):
            raise self.found
        return self.found

    def measure(self, build, goal, campaign=()):
        return Facts((Source("hit", self.ours[0]),), ehp=self.ours[1], max_hits=(1e9,), mana=1)

    def measure_xml(self, xml, goal, skill, main=""):
        self.asked.append((skill, main))
        return Facts((Source("hit", self.file[0]),), ehp=self.file[1], max_hits=(1e9,), mana=1)


class Case(unittest.TestCase):
    def setUp(self):
        self.data = world.make_data()

    def convert(self, **more):
        return importer.convert(self.data, description(**more))

    def read(self, found=None, text=XML, **numbers):
        self.engine = Engine(found or description(), **numbers)
        return importer.read(Backend(self.data, [self.engine], None), text)

    def said(self, notes, *words):
        self.assertTrue(any(all(w in note for w in words) for note in notes), notes)


class Text(Case):
    def test_codes_and_saved_builds_are_read(self):
        for text in (XML, "\ufeff\n " + XML, pobcode.encode(XML), pobcode.encode(XML)[:20] + "\n " + pobcode.encode(XML)[20:]):
            done = self.read(text=text)
            self.assertEqual((done.build.main.skill, done.shown, done.drift, done.notes), ("Bolt", {"Life": 1234.0}, (1.0, 1.0), ()))

    def test_anything_else_gives_a_message_that_helps(self):
        code = pobcode.encode(XML * 1 + " " * 500)
        for text, words in (
            ("  ", "Generate and Copy"), ("https://pobb.in/abcDEF", "link"), ("poe.ninja/poe2/pob/1f2", "link"), ("maxroll.gg/a", "link"),
            ("my comet build please", "Generate and Copy"), ("ünïcödé", "Generate and Copy"), (code[:-8], "cut off"),
            ("<PathOfBuilding><Build/></PathOfBuilding>", "first Path of Exile"), ("<html/>", "not a saved build"),
            ("<PathOfBuilding2><Build>", "damaged"), ("<!DOCTYPE x [<!ENTITY a 'b'>]><PathOfBuilding2/>", "document type"),
            (XML.replace("<Build>", "<Items><Item>Sockets: " + "S " * 5000 + "</Item></Items><Build>"), "too large"),
        ):
            with self.subTest(text[:30]), self.assertRaises(ValueError) as raised:
                self.read(text=text)
            self.assertIn(words, str(raised.exception))

    def test_errors_of_the_engine_become_plain_messages(self):
        for error, words in (("Classes/Item.lua:12: attempt to index a nil value", "Path of Building cannot open it."),
                             ('[string "return {class=..."]:1: attempt to perform arithmetic on a nil value', "Path of Building cannot open it."),
                             ("Path of Building needed more than 90 seconds for this", "90 seconds")):
            with self.assertRaises(ValueError) as raised:
                self.read(EngineError(error))
            self.assertIn(words, str(raised.exception))
            self.assertNotIn("nil", str(raised.exception))

    def test_drift_compares_the_same_main_skill(self):
        found = description(groups=[gems("Mana Song"), gems("Bolt", key="#2", main=True)])
        done = self.read(found, ours=(50.0, 12.0))
        self.assertEqual(done.drift, (0.5, 1.2))
        self.assertEqual(self.engine.asked, [("Bolt", "#2")])
        self.assertEqual(self.read(ours=(0.0, 10.0), file=(0.0, 10.0)).drift, (1.0, 1.0))
        self.assertEqual(self.read(ours=(5.0, 10.0), file=(0.0, 10.0)).drift[0], math.inf)

    def test_characters_we_cannot_plan_for(self):
        for more, words in (({"ascendancy": "None"}, "no ascendancy yet"), ({"ascendancy": "Brute"}, "unknown"),
                            ({"groups": []}, "no skill gem"), ({"groups": [gems("", main=True)]}, "no skill gem")):
            with self.subTest(words), self.assertRaises(ValueError) as raised:
                self.convert(**more)
            self.assertIn(words, str(raised.exception))


class Gems(Case):
    def test_the_main_skill_comes_first_and_everything_has_its_role(self):
        build, notes = self.convert(groups=[
            gems("Mana Song"), gems("Hex", "Plain A", key="#2"), gems("Bolt", "Spark", key="#3", main=True, level=21, quality=23),
            gems("Smash", key="#4"), gems("Doom", key="#5", odd=["several skills in one group"]), gems("War Song", key="#6", enabled=False),
            gems("", key="#7", unknown=["Old Gem"]), gems("", key="#8")], selected="#3")
        self.assertEqual([(g.skill, g.role, g.supports) for g in build.groups], [
            ("Bolt", "main", ("Spark",)), ("Mana Song", "buff", ()), ("Hex", "buff", ("Plain A",)), ("Smash", "kept", ()), ("Doom", "kept", ())])
        self.assertTrue(all(g.exact for g in build.groups))
        self.assertEqual((build.main.level, build.main.quality, build.main.raw), (21, 23, ""))
        self.assertEqual(build.groups[-1].raw, '<Skill label="Doom"/>')
        self.said(notes, "Doom stays exactly as it is", "several skills in one group")
        self.said(notes, "1 gem group switched off")
        self.said(notes, "1 gem group without a skill")
        self.said(notes, "Old Gem")

    def test_another_main_skill_is_explained(self):
        both = [gems("Mana Song"), gems("Bolt", key="#2", main=True)]
        self.said(self.convert(groups=both, selected="#1")[1], "Mana Song is selected", "Bolt counts as the main skill")
        weak = gems("Bolt", main=True, dps=0)
        self.said(self.convert(groups=[weak])[1], "Bolt deals no damage")
        weak["skill"]["info"]["minion"] = True
        self.said(self.convert(groups=[weak])[1], "minions of Bolt")
        self.said(self.convert(weaponSet=2)[1], "Bolt uses weapon set 2")
        turning = [gems("Bolt", importer.TURNS, main=True)]
        self.said(self.convert(weaponSet=2, groups=turning)[1], importer.TURNS, "not that of your file")
        self.assertFalse(any(importer.TURNS in note and "file" in note for note in self.convert(groups=turning)[1]))

    def test_granted_skills_are_only_kept_if_the_player_changed_them(self):
        plain = gems("Mana Song", key="a", granted=True)
        build, _ = self.convert(groups=[gems("Bolt", main=True), plain, gems("War Song", key="b", granted=True, changed=True)])
        self.assertEqual([(g.skill, g.role, bool(g.raw)) for g in build.buffs], [("War Song", "kept", True)])
        build, notes = self.convert(groups=[gems("Bolt", main=True, granted=True)])
        self.assertTrue(build.main.raw)
        self.said(notes, "comes with an item or a passive")

    def test_unknown_gems_are_added_but_never_offered(self):
        minions = gems("Raise Bear", key="#2", monster="Bear", count=3)
        minions["skill"]["info"]["minion"] = True
        build, notes = self.convert(groups=[gems("Bolt", "Odd Support", main=True), minions])
        self.assertEqual((build.groups[1].monster, build.groups[1].count, build.groups[1].role), ("Bear", 3, "kept"))
        self.assertTrue(self.data.skills["Raise Bear"].minion)
        self.assertFalse(self.data.skills["Raise Bear"].shown)
        self.assertNotIn("Raise Bear", self.data.buffs(100))
        self.assertIn("Odd Support", self.data.supports)
        self.assertNotIn("Odd Support", self.data.supports_for("Bolt", 100, Goal()))
        self.said(notes, "Odd Support", "can stay")


class Passives(Case):
    def test_choices_rewards_and_weapon_sets(self):
        nodes = [passive(n) for n in importer.CAMPAIGN if n not in (7855, 9654)]
        nodes += [passive(7855, options=["1", "2"], choice="2", quest=True), passive(100, "attribute", choice="Strength"),
                  passive(101, set=1), passive(102, set=2), passive(900, "socket", granted=True, closed=True)]
        build, notes = self.convert(nodes=nodes)
        self.assertEqual(build.nodes, {100, 101})
        self.assertEqual((build.attributes, build.options), (((100, "Strength"),), ((7855, "2"),)))
        self.said(notes, "1 passive for the other weapon set")
        self.said(notes, "lacks 1 reward")
        self.assertEqual(build.with_nodes({100}).options, ((7855, "2"),), "a change of the tree must not lose it")
        table = build_table(self.data, build, Goal(), importer.CAMPAIGN)
        self.assertIn('[7855]="2"', table)

    def test_conditional_passives_join_the_tree(self):
        build, notes = self.convert(nodes=description()["nodes"] + [
            passive(100, "attribute", (1, 139, 101)), passive(800, "notable", (100, 801), closed=True),
            passive(57906, "normal", (), closed=True, quest=True, free=True)])
        self.assertEqual(build.nodes, {100, 800, 57906})
        self.assertTrue(self.data.tree.is_connected(build.nodes, 1))
        self.assertEqual(self.data.tree.trim(build.nodes, 1), build.nodes, "the search would drop them")
        self.said(notes, "have a condition (P800)")
        self.assertEqual(self.data.split(build), (build.nodes, frozenset()))

    def test_loose_passives_hang_on_their_jewel_and_lead_nowhere(self):
        whole = self.data.tree
        way = [passive(n) for n in (*whole.reach(frozenset(), 1)[302], 302)]
        build, notes = self.convert(nodes=description()["nodes"] + way + [passive(222, hub=302), passive(223, hub=302), passive(224, hub=302)])
        tree = self.data.tree
        self.assertTrue(tree.is_connected(build.nodes, 1))
        self.said(notes, "3 passives without a connection")
        self.assertEqual(tree.links[222], (223, 302))
        self.assertFalse({n for n in tree.reach(frozenset({222, 223, 224}), 222) if n not in (302,)} - set(tree.reach(frozenset({302}), 1)))
        self.assertFalse({222, 223, 224} & tree.without(build.nodes, 1, 302))
        self.convert()
        self.assertEqual({n: self.data.tree.links[n] for n in (222, 223, 302)}, {n: whole.links[n] for n in (222, 223, 302)})


class Items(Case):
    def test_own_items_keep_their_text_and_lose_nothing(self):
        build, notes = self.convert(items=[
            worn("Weapon 1", "Ash Wand", "Sockets: S S S", kind="Wand", runes=["Iron", "Mind"]),
            worn("Ring 1", "Band", rarity="RELIC", title="Twin Band"), worn("Amulet", "Pendant", kind="Amulet", anoint="Notable 3"),
            worn("Jewel 302", "Gem", kind="Jewel", node=302), worn("Jewel 999", "Gem", kind="Jewel", node=999),
            worn("Charm 1", "Stone Charm", kind="Charm", rarity="MAGIC"), worn("Flask 1", "Red Flask", kind="Flask")],
            nodes=description()["nodes"] + [passive(302, "socket")])
        self.assertTrue(all(i.own and not i.affixes and not i.choices for _, i in build.all_items()))
        self.assertEqual([s for s, _ in build.items], ["Amulet", "Charm 1", "Flask 1", "Jewel 999", "Ring 1", "Weapon 1"])
        self.assertEqual([n for n, _ in build.jewels], [302])
        ring, wand = build.item("Ring 1"), build.item("Weapon 1")
        self.assertEqual((ring.rarity, ring.unique), ("UNIQUE", "Twin Band"))
        self.assertEqual((wand.runes, sockets(wand)), (("Iron", "Mind"), 3))
        self.assertEqual(build.item("Amulet").anoint, "Notable 3")
        self.said(notes, "charms and flasks stay")
        table = build_table(self.data, build, Goal())
        self.assertIn('own=true,anoint="Notable 3"', table)
        self.assertIn("raw=\"Rarity: RARE\\nOld Thing\\nAsh Wand", table)
        other = build.with_item("Amulet", replace(build.item("Amulet"), anoint="Notable 5"))
        self.assertNotEqual(build_table(self.data, other, Goal()), table)

    def test_unknown_bases_and_uniques_are_never_offered(self):
        build, _ = self.convert(items=[worn("Helmet", "Runed Cap", kind="Helmet"),
                                       worn("Belt", "Sash", kind="Belt", rarity="UNIQUE", title="Lost Sash")])
        self.assertEqual(self.data.bases["Runed Cap"].slot, "Helmet")
        self.assertNotIn("Runed Cap", [b.name for b in self.data.bases_for("Helmet", build)])
        self.assertEqual(self.data.rune_kinds("Runed Cap"), self.data.rune_kinds("Cap"))
        offers = self.data.uniques_for("Belt", build, Goal()) + self.data.free_uniques_for("Belt", build, Goal())
        self.assertEqual([i.unique for i in offers], ["Rich Belt"])

    def test_bases_with_the_same_name_are_told_apart(self):
        self.data.bases["Band"] = replace(self.data.bases["Band"], called="Band", type_id="Metadata/first")
        self.data.bases["Band (cold)"] = Base("Band (cold)", "Ring", called="Band", type_id="Metadata/cold")
        found = worn("Ring 1", "Band")
        for number, name in (("Metadata/cold", "Band (cold)"), ("Metadata/first", "Band"), ("Metadata/new", "Band")):
            found["base"]["id"] = number
            self.assertEqual(self.convert(items=[found])[0].item("Ring 1").base, name)

    def test_what_is_missing_is_said(self):
        _, notes = self.convert(idleJewels=2, unread=["Gone Girdle (Belt)"], ignored=["buffs of other players"], sets=3,
                                unknownPassives=1, oldTree="0_3")
        for words in (("2 jewels",), ("Gone Girdle (Belt)",), ("buffs of other players",), ("several sets",), ("1 passive that",),
                      ("older version", "0.3")):
            self.said(notes, *words)

    def test_runes_in_the_body_are_items_too(self):
        build, _ = self.convert(tattoos=[{"slot": "Helmet Rune #1", "rune": "Mind"}])
        self.assertEqual(build.items, (("Helmet Rune #1", Item("Mind", "NORMAL", raw="Mind")),))
        self.assertIn("Mind", self.data.bases)


class Table(Case):
    def test_exact_levels_and_raw_groups_reach_the_engine(self):
        build = replace(world.fit_by_hand(), groups=(
            Group("Bolt", level=21, exact=True), Group("Hex", role="kept", raw='<Skill label="a&quot;b">\n</Skill>')))
        table = build_table(world.make_data(), build, Goal())
        self.assertIn('skill="Bolt",level=21', table)
        self.assertEqual(table.count("exact=true"), 1)
        self.assertIn('raw="<Skill label=\\"a&quot;b\\">\\n</Skill>"', table)


if __name__ == "__main__":
    unittest.main()
