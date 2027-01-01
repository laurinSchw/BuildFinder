"""A tiny invented game whose strongest build is known.

It contains every trap the first version of the build finder fell into, so the
search can be tested in seconds and without Path of Building.
"""
from __future__ import annotations

import math
import random
from dataclasses import replace

from buildfinder.gamedata import Base, Forged, GameData, Mod, Plan, Skill, Support, Unique
from buildfinder.model import Affix, Build, Goal, Group, Item
from buildfinder.realism import Facts, Source
from buildfinder.treegraph import Node, TreeGraph

EFFECTS: dict[int, dict[str, float]] = {}


def make_tree() -> TreeGraph:
    nodes, links = {}, {}
    EFFECTS.clear()

    def add(node, name, kind, *to, asc="", effect=None, options=()):
        nodes[node] = (name, kind, asc, options)
        links[node] = to
        EFFECTS[node] = effect or {}

    add(1, "Mage", "start")
    add(2, "Fighter", "start")
    # a ring of path nodes with branches; both classes start on the ring
    ring = list(range(100, 140))
    for i, node in enumerate(ring):
        add(node, "Path", "attribute" if i % 4 == 0 else "normal", ring[i - 1],
            effect={} if i % 4 == 0 else {"inc": 2})
    links[ring[0]] += (1,)
    links[ring[20]] += (2,)
    rng = random.Random(7)
    node = 200
    for i in range(0, 40, 2):                 # 20 branches: two small nodes, one notable
        a, b, big = node, node + 1, node + 2
        node += 3
        kind = i // 2 % 5
        effect = [{"inc": 25 + rng.randint(0, 20)}, {"life": 60 + rng.randint(0, 40)},
                  {"crit": 20 + rng.randint(0, 15)}, {"mana": 150 + rng.randint(0, 80)},
                  {"cold": 40}][kind]
        small = {k: round(v / 6, 1) for k, v in effect.items()}
        add(a, "Small", "normal", ring[i], effect=small)
        add(b, "Small", "normal", a, effect=small)
        add(big, f"Notable {i // 2}", "notable", b, effect=effect)
    add(300, "Mind Well", "keystone", ring[5], effect={"mind_well": 1})
    add(301, "Glass", "keystone", ring[30], effect={"more": 0.3, "life_more": -0.6})
    add(302, "Socket", "socket", ring[10])
    for start, asc, more in ((400, "Seer", 0.35), (420, "Hexer", 0.10), (440, "Brute", 0.30)):
        add(start, asc, "start", asc=asc)
        for j in range(4):
            add(start + 1 + 2 * j, "Small", "normal", start, asc=asc, effect={"inc": 4})
            good = {"more": more} if j == 1 else {"inc": 15 + 5 * j}
            options = ("Fire", "Ice") if j == 2 else ()
            add(start + 2 + 2 * j, f"{asc} {j}", "notable", start + 1 + 2 * j, asc=asc,
                effect=good, options=options)
    return TreeGraph({n: Node(n, name, kind, tuple(links[n]), asc,
                              tuple(f"{k} {v}" for k, v in EFFECTS[n].items()), options)
                      for n, (name, kind, asc, options) in nodes.items()})


SUPPORT_EFFECTS = {
    "Plain A": {"more": 0.25}, "Plain B": {"more": 0.24}, "Plain C": {"more": 0.22},
    "Plain D": {"more": 0.20}, "Plain E": {"more": 0.18}, "Plain F": {"more": 0.05},
    "Strong I": {"more": 0.10}, "Strong II": {"more": 0.21},
    "Lonely Star": {}, "Spark": {}, "Tinder": {}, "Kill Burst": {}, "Chill Focus": {},
}


def make_data() -> GameData:
    tree = make_tree()
    supports = {n: Support(n, family="Strong" if n.startswith("Strong") else "",
                           lineage=n == "Lonely Star", price=0.5 if n == "Lonely Star" else None,
                           needs=("kill",) if n == "Kill Burst" else (),
                           conflicts=frozenset({"Plain F"}) if n == "Plain E" else frozenset())
                for n in SUPPORT_EFFECTS}
    skills = {
        "Bolt": Skill("Bolt", weapons=frozenset({"Wand", "Staff"})),
        "Smash": Skill("Smash", weapons=frozenset({"Mace"})),
        "Mana Song": Skill("Mana Song", spirit=60, buff=True),
        "War Song": Skill("War Song", spirit=50, buff=True),
        "Hex": Skill("Hex", buff=True, curse=True),
        "Doom": Skill("Doom", buff=True, curse=True),
    }
    bases = {b.name: b for b in (
        Base("Ash Wand", "Weapon", "Wand", sockets=1), Base("Old Staff", "Weapon", "Staff", True, sockets=2),
        Base("Club", "Weapon", "Mace", sockets=1), Base("Orb", "Offhand", "Focus"),
        Base("Cap", "Helmet", sockets=1), Base("Robe", "Body Armour", sockets=2),
        Base("Mitts", "Gloves"), Base("Shoes", "Boots"), Base("Pendant", "Amulet"),
        Base("Band", "Ring"), Base("Late Band", "Ring", level_req=95), Base("Sash", "Belt"),
        Base("Gem", "Jewel"),
        # hard to get, so only offered to somebody who allows it
        Base("Runeforged Cap", "Helmet", sockets=1, forged_from="Cap"),
        Base("Runemastered Sash", "Belt", craftable=False, forged_from="Sash"),
    )}
    mods, base_mods = {}, {b: [] for b in bases}

    def mod(group, prefix, values, on):
        for tier, value in enumerate(values, 1):
            m = Mod(f"{group}{len(values) - tier + 1}", group, prefix, 85 - 12 * tier,
                    (f"{group} {value}",))
            mods[m.id] = m
            for base in on:
                base_mods[base].append(m.id)

    everywhere = [b for b in bases if b != "Gem"]
    weapons = ["Ash Wand", "Old Staff", "Club"]
    mod("Life", True, (120, 100, 80, 50), everywhere)
    mod("Mana", True, (160, 140, 100, 60), everywhere)
    mod("Inc", True, (60, 50, 40, 20), weapons + ["Orb", "Band", "Late Band", "Pendant"])
    mod("Flat", True, (30, 20), ["Mitts", "Band", "Late Band"])
    mod("Crit", False, (40, 30), weapons + ["Mitts", "Pendant"])
    mod("Fire", False, (45, 40, 35, 20), everywhere)
    mod("Cold", False, (45, 40, 35, 20), everywhere)
    mod("Light", False, (45, 40, 35, 20), everywhere)
    mod("Attr", False, (30, 20), everywhere)
    mod("JewelInc", True, (12, 8), ["Gem"])
    mod("JewelLife", False, (8, 5), ["Gem"])
    base_mods["Runemastered Sash"] = []
    mod("Grown", True, (90, 80), ["Band"])
    mod("Called", False, (90, 80), ["Band"])
    born = {"Band": {m: branch for group, branch in (("Grown", "caster"), ("Called", "minion")) for m in base_mods["Band"] if m.startswith(group)}}
    base_mods["Band"] = [m for m in base_mods["Band"] if m not in born["Band"]]
    uniques = {u.name: u for u in (
        Unique("Frozen Heart", "Pendant", price=2.0, listings=900,         # halves damage without cold passives
               text="Much stronger with enough cold passives"),
        Unique("Rich Belt", "Sash", price=300.0, listings=900, forged=(Forged("Runemastered Sash", 2, 400.0),)),
        Unique("Twin Band", "Band", limit=1, choices=(("a",), ("b",)), price=0.1, listings=900),
    )}
    return GameData(
        tree=tree, skills=skills, supports=supports,
        fits={"Bolt": tuple(SUPPORT_EFFECTS),
              "Smash": tuple(s for s in SUPPORT_EFFECTS if s != "Chill Focus")},
        bases=bases, mods=mods, base_mods={k: tuple(v) for k, v in base_mods.items()}, born=born,
        uniques=uniques, runes={"Weapon": (("Iron",),), "Helmet": (("Iron",), ("Mind",)),
                                "Body Armour": (("Iron",), ("Mind",))},
        rune_prices={"Iron": 0.0, "Mind": 0.0}, prices_from="Toy League, 2026-01-01",
        classes={"Seer": "Mage", "Hexer": "Mage", "Brute": "Fighter"},
        starts={"Mage": 1, "Fighter": 2, "Seer": 400, "Hexer": 420, "Brute": 440},
        plans=(Plan("free"), Plan("mana", ("Mind Well",), ("Mana Song",))),
    )


class ToyEngine:
    """Closed formula in place of Path of Building."""

    def __init__(self, data: GameData):
        self.data = data
        self.calls = 0

    def close(self):
        pass

    def measure(self, build: Build, goal: Goal) -> Facts:
        self.calls += 1
        t = {"inc": 0.0, "life": 0.0, "mana": 0.0, "crit": 0.0, "cold": 0.0, "flat": 0.0}
        more, life_more, mind_well = 1.0, 1.0, False
        res = {"Fire": 0.0, "Cold": 0.0, "Light": 0.0}
        for node in build.nodes:
            for name, value in EFFECTS[node].items():
                if name == "more":
                    more *= 1 + value
                elif name == "life_more":
                    life_more *= 1 + value
                elif name == "mind_well":
                    mind_well = True
                else:
                    t[name] += value
        for node, choice in build.options:
            if choice == "Ice":
                t["inc"] += 20
        for _, item in build.all_items():
            for affix in item.affixes:
                group, value = self.data.mods[affix.mod].lines[0].split()
                value = float(value)
                if group in res:
                    res[group] += value
                elif group in ("Life", "Mana", "Inc", "Crit", "Flat"):
                    t[group.lower()] += value
                elif group in ("JewelInc", "Grown", "Called"):
                    t["inc"] += value
            t["inc"] += 10 * item.runes.count("Iron")
            t["mana"] += 40 * item.runes.count("Mind")
            if item.unique == "Frozen Heart":
                more *= 0.5 if t["cold"] < 80 else 2.2
            if item.unique == "Rich Belt":
                more *= 1.3
            if item.base.startswith("Rune"):
                more *= 1.2
        weapon = build.item("Weapon 1")
        usable = weapon and self.data.bases[weapon.base].weapon in self.data.skills[build.main.skill].weapons
        if weapon and weapon.base == "Old Staff":
            more *= 1.25
        have = set(build.main.supports)
        for name in have:
            more *= 1 + SUPPORT_EFFECTS[name].get("more", 0)
        if "Lonely Star" in have:
            more *= 2.4 if len(have) == 1 else 0.4
        if {"Spark", "Tinder"} <= have:
            more *= 2.1
        if "Chill Focus" in have and t["cold"] >= 80:
            more *= 1.5
        spirit = sum(self.data.skills[g.skill].spirit for g in build.buffs)
        songs = {g.skill for g in build.buffs}
        mana = 200 + t["mana"]
        if "Mana Song" in songs:
            more *= 1 + mana / 1500
        if "War Song" in songs:
            more *= 1.15
        if "Hex" in songs:
            more *= 1.2
        if "Doom" in songs:
            more *= 1.3
        life = (900 + t["life"]) * life_more
        pool = life + (mana if mind_well else 0)
        if mind_well:
            more *= 0.9
        dps = 100 * (1 + t["flat"] / 100) * (1 + t["inc"] / 100) * (1 + t["crit"] / 100) * more
        sources = [Source("hit", dps if usable else 0.0)]
        if "Kill Burst" in have:
            sources.append(Source("burst", 5e6, needs=("kill",)))
        resists = tuple(min(75.0, v - 60) for v in res.values())
        avoid = 1.0
        for value in resists:
            avoid *= 1 / (1 - max(-60, value) / 100)
        return Facts(tuple(sources), ehp=pool * avoid ** (1 / 3), life=life, mana=mana,
                     spirit=100, spirit_used=spirit, curses=len(songs & {"Hex", "Doom"}),
                     resists=resists)


def fit_by_hand(skill="Bolt") -> Build:
    """A strong build put together by someone who knows the formula."""
    def item(base, *mods, **more):
        return Item(base, affixes=tuple(Affix(m) for m in mods), **more)

    data = make_data()
    items = {
        "Weapon 1": item("Old Staff", "Inc3", "Mana3", "Crit2", "Fire3", "Cold3", runes=("Iron", "Iron")),
        "Helmet": item("Cap", "Mana3", "Life3", "Fire3", "Cold3", "Light3", runes=("Mind",)),
        "Body Armour": item("Robe", "Mana3", "Life3", "Fire3", "Cold3", "Light3", runes=("Mind", "Mind")),
        "Gloves": item("Mitts", "Mana3", "Flat2", "Life3", "Crit2", "Light3"),
        "Boots": item("Shoes", "Mana3", "Life3", "Light3"),
        "Amulet": item("Pendant", "Mana3", "Inc3", "Life3", "Crit2", "Light3"),
        "Ring 1": item("Band", "Mana3", "Inc3", "Flat2", "Fire3", "Cold3"),
        "Ring 2": item("Band", "Mana3", "Inc3", "Flat2", "Fire3", "Light3"),
        "Belt": Item("Sash", "UNIQUE", "Rich Belt"),
    }
    supports = ("Spark", "Tinder", "Plain A", "Plain B", "Plain C")
    big = [n.id for n in data.tree.nodes.values() if n.kind == "notable" and not n.ascendancy]
    nodes = data.tree.connect(1, [300] + sorted(big, key=lambda n: -sum(EFFECTS[n].values()))[:7])
    ascendancy = data.tree.connect(400, [404, 406, 408], ascendancy="Seer")
    return Build("Mage", "Seer", 60, (Group(skill, supports), Group("Mana Song", role="buff"),
                                      Group("Doom", role="buff")),
                 nodes | ascendancy, options=((406, "Ice"),), items=tuple(sorted(items.items())))


def best_known() -> Build:
    """The best build of many long searches for Bolt without a budget: Frozen Heart, both keystones, and all
    of the ring but the three passives that lead nowhere. It needs 81 points, those of level 62."""
    hand = replace(fit_by_hand(), level=62)
    main = hand.main.with_supports(("Spark", "Tinder", "Plain A", "Plain B", "Chill Focus"))
    branches = [n for i in (0, 2, 3, 4, 5, 7, 8, 10, 12, 13, 15, 17, 18, 19) for n in range(200 + 3 * i, 203 + 3 * i)]
    nodes = {n for n in hand.nodes if n >= 400} | set(range(100, 127)) | set(range(130, 140)) | {300, 301, *branches}
    return hand.with_main(main).with_nodes(nodes).with_item("Amulet", Item("Pendant", "UNIQUE", "Frozen Heart"))


def backend(count: int):
    """The whole program on the invented game, for BUILDFINDER_BACKEND."""
    from buildfinder import pobcode
    from buildfinder.backend import Backend

    data = make_data()
    return Backend(data, [ToyEngine(data) for _ in range(count)],
                   lambda build, goal: pobcode.encode(f"<PathOfBuilding2>{build.key}</PathOfBuilding2>"),
                   picture=lambda code: picture(data, code))


def picture(data, code) -> str:
    """The tree as a spiral, and a build that wears one belt."""
    import json

    if code is None:
        kinds = {"normal": "Normal", "attribute": "Normal", "notable": "Notable", "keystone": "Keystone",
                 "socket": "Socket", "start": "ClassStart"}
        nodes = [{"id": n.id, "x": round(400 * i ** 0.5 * math.cos(i / 3)), "y": round(400 * i ** 0.5 * math.sin(i / 3)),
                  "name": n.name, "type": kinds[n.kind], "asc": n.ascendancy, "stats": list(n.stats)}
                 for i, n in enumerate(data.tree.nodes.values())]
        links = [{"a": n.id, "b": o} for n in data.tree.nodes.values() for o in n.links if n.id < o]
        return json.dumps({"nodes": nodes, "links": links})
    return json.dumps({
        "class": "Mage", "ascendancy": "Seer", "level": 60, "dps": 1234, "nodes": sorted(data.tree.nodes)[:20], "changed": [],
        "stats": [{"label": "^7Hit DPS:", "value": "^71,234"}, {"label": "", "value": ""},
                  {"label": "^xB97123Fire Resistance:", "value": "^775%^x808080 (+2%)"}],
        "items": [{"slot": "Belt", "name": "Rich Belt, Sash", "title": "Rich Belt", "base": "Sash", "rarity": "UNIQUE",
                   "lines": ["^xAF6025Rich Belt^7", "^xAF6025Sash^7", "", "^x8888FF+5 to <b>Life</b>^7"]}],
        "groups": [{"main": True, "source": "", "gems": [
            {"name": "Bolt", "level": 20, "quality": 20, "color": "^x7070FF", "support": False, "text": "Throws a bolt."},
            {"name": "Plain A", "level": 1, "quality": 0, "color": "^xE05030", "support": True, "text": "More."}]}]})
