"""A player's build in the invented game, with things our own rules do not know,
and small stand-ins for the parts that read and improve a build."""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, replace
from types import SimpleNamespace
from unittest import mock

from buildfinder import pobcode
from buildfinder.gamedata import Base, Skill
from buildfinder.model import Affix, Build, Group, Item
from buildfinder.search import improve
from buildfinder.search.core import State

from . import world

RAISE = Group("Raise Thing", role="kept", level=27, exact=True, monster="Bear", count=3,
              raw='<Skill><Gem nameSpec="Raise Thing"/></Skill>')


def own(name: str, base: str, *mods: str, rarity="RARE", unique="", more="", **fields) -> Item:
    text = "\n".join([f"Rarity: {rarity}", name, base, *more.split("|"), *(f"Mod: {m}" for m in mods)])
    return Item(base, rarity, unique, raw=text, **fields)


class Engine(world.ToyEngine):
    """Reads the player's own items from their text."""

    def measure(self, build, goal):
        def read(item):
            return replace(item, raw="", affixes=tuple(Affix(m) for m in re.findall(r"^Mod: (\w+)$", item.raw, re.M))) \
                if item.raw else item

        return super().measure(replace(build, items=tuple((s, read(i)) for s, i in build.items),
                                       jewels=tuple((n, read(i)) for n, i in build.jewels)), goal)


def data():
    game = world.make_data()
    game.anoints, game.anoint_prices = ("Honed", "Dull"), {"Honed": 3.0, "Dull": 50.0}
    # What the importer adds for this build, never offered to anyone.
    game.skills["Raise Thing"] = Skill("Raise Thing", shown=False, minion=True)
    game.bases["Stone Charm"] = Base("Stone Charm", "Charm", craftable=False)
    game.bases["Odd Cap"] = Base("Odd Cap", "Helmet", craftable=False)
    return game


def build() -> Build:
    """Legal in the game, but it breaks our rules for made builds in many ways."""
    best = world.fit_by_hand()
    items = {
        **dict(best.items),
        "Weapon 1": own("Storm Song", "Old Staff", "Inc4", "Mana4", "Crit2", "Fire4", "Cold4", "Light4",
                        more="Sockets: S S S|Corrupted", runes=("Iron", "Iron")),
        "Helmet": own("Grim Shell", "Odd Cap", "Life1", runes=("Old Rune",)),
        "Body Armour": own("Dusk Hide", "Robe", "Life4", "Fire4", "Cold4", "Light4"),
        "Gloves": own("Loath Grip", "Mitts", "Life4", "Mana4", "Flat2", "Fire4", "Cold4", "Light4"),
        "Boots": own("Plain Shoes", "Shoes", rarity="NORMAL"),
        "Amulet": own("Doom Locket", "Pendant", "Inc4", "Life4", anoint="Dull"),
        "Ring 1": own("Twin Band", "Band", "Inc3", rarity="UNIQUE", unique="Twin Band"),
        "Ring 2": own("Twin Band", "Band", "Inc2", rarity="UNIQUE", unique="Twin Band"),
        "Belt": own("Rich Belt", "Sash", rarity="UNIQUE", unique="Rich Belt"),
        "Charm 1": own("Little Charm", "Stone Charm", rarity="MAGIC"),
    }
    main = Group("Bolt", ("Strong I", "Strong II", "Plain A", "Plain E", "Plain F"), level=23, quality=23, exact=True)
    groups = (main, Group("Mana Song", role="buff"), Group("Hex", ("Plain A",), "buff", 25, exact=True), RAISE, RAISE)
    # 131 hangs on nothing, a jewel allows that
    return replace(best, groups=groups, items=tuple(sorted(items.items())), options=((406, "Fire"),),
                   nodes=best.nodes | {131})


def saved(player: Build) -> str:
    """The build as a file. Only the stand-in below can read it."""
    return (f'<PathOfBuilding2><Build level="{player.level}" mainSocketGroup="1"/><Skills><SkillSet><Skill>'
            f'<Gem nameSpec="{player.main.skill}"/></Skill></SkillSet></Skills>'
            f"<Toy>{json.dumps(player.to_json()).replace('<', '&lt;')}</Toy></PathOfBuilding2>")


@dataclass
class Imported:
    build: Build
    notes: tuple = ("Raise Thing stays as it is.",)
    shown: dict = None
    drift: tuple = (1.0, 1.0)


def read(backend, text: str) -> Imported:
    root = pobcode.parse(text if text.startswith("<") else pobcode.decode(text))
    if root.find("Toy") is None:
        raise ValueError("this build has no main skill")
    return Imported(Build.from_json(json.loads(root.find("Toy").text)), shown={"FullDPS": 5e6})


def backend(count: int = 1):
    game = world.backend(count)
    game.data = data()
    game.engines = [Engine(game.data) for _ in range(count)]
    return game


def better(game, player: Build) -> list[tuple[str, str, Build]]:
    """One step of every kind, all of them legal: kind, where, build after it."""
    def step(kind, where, new):
        steps.append((kind, where, new))
        return new

    def rare(base, *mods):
        return Item(base, affixes=tuple(Affix(m) for m in mods))

    steps, b = [], player
    b = step("supports", "Bolt", b.with_main(replace(b.main, supports=("Strong II", "Plain A", "Plain B", "Plain C"))))
    b = step("item", "Helmet", b.with_item("Helmet", replace(
        rare("Cap", "Life3", "Mana3", "Fire2", "Cold2", "Light2"), runes=("Mind",))))
    b = step("buffs", "", b.with_buffs(Group("Doom", role="buff") if g.skill == "Hex" else g for g in b.buffs))
    b = step("runes", "Weapon 1", b.with_item("Weapon 1", replace(b.item("Weapon 1"), runes=("Iron",) * 3)))
    b = step("anoint", "Amulet", b.with_item("Amulet", replace(b.item("Amulet"), anoint="Honed")))
    socket = game.tree.connect(1, [302])
    b = step("tree", "", b.with_nodes(b.nodes | socket))
    b = step("jewel", "302", b.with_jewel(302, rare("Gem", "JewelInc1", "JewelLife1")))
    b = step("ascendancy", "", b.with_choice("options", 406, "Ice"))
    return steps


def stand_ins(steps=better, drift=(1.0, 1.0)):
    """Replaces the importer and the search for one ``with`` block."""
    def reading(backend, text):
        return replace(read(backend, text), drift=drift)

    def improving(game, evaluate, player, *, effort="normal", seed=0, log=None, stopped=None):
        log(f"improving with effort {effort}")
        state = State(player, evaluate(player))
        result = improve.Improvement(state, complete=not stopped())
        for kind, where, new in steps(game, player) if steps else ():
            after = State(new, evaluate(new))
            result.steps.append(improve.Step(kind, where, state, after))
            state = after
        result.measured = evaluate.measured
        return result

    both = mock.patch.dict(sys.modules, {"buildfinder.importer": SimpleNamespace(read=reading)}), \
        mock.patch.object(improve, "improve", improving, create=True)

    class Both:
        def __enter__(self):
            for patch in both:
                patch.start()

        def __exit__(self, *_):
            for patch in reversed(both):
                patch.stop()

    return Both()
