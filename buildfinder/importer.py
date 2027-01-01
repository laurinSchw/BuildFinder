"""Turns a build that somebody saved in Path of Building 2 into our own ``Build``.

Path of Building itself reads the file (``Engine.read_xml``). This module only
decides what the search may change later and what stays exactly as it is, and
says in plain words what it left out. Afterwards both versions are measured:
``Imported.drift`` shows whether anything got lost on the way.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace

from . import pobcode
from .backend import Backend
from .engine import EngineError
from .engine.game import ARMOUR, CAMPAIGN, JEWELLERY, OFFHANDS, TWO_HANDED, WEAPONS, rewards_at
from .gamedata import Base, GameData, Skill, Support, Unique
from .model import Build, Goal, Group, Item
from .realism import judge
from .treegraph import Node, TreeGraph


USUAL = "/VaalGuardMortarLiving"     # the spectre of the strong characters on poe.ninja that we looked at
TURNS = "Rigwald's Ferocity"         # the only support that asks for the number of the weapon set


@dataclass(frozen=True)
class Imported:
    build: Build
    notes: tuple[str, ...]          # what was left out or is kept fixed, and why
    shown: dict[str, float]         # the numbers the file itself carries
    drift: tuple[float, float]      # dps and ehp of our build divided by those of the untouched file


def read(backend: Backend, text: str) -> Imported:
    """``text`` is an import code or the XML of a saved build. ValueError if it is neither."""
    xml, root = _open(text)
    engine, data, goal = backend.engines[0], backend.data, Goal()
    try:
        found = engine.read_xml(xml)
    except EngineError as error:
        raise ValueError(f"This build cannot be read. {_short(error)}") from error
    build, notes = convert(data, found)
    main = next(g["key"] for g in found["groups"] if g["main"])
    # Rewards that the file lacks count in every measurement but this one: they are
    # no mistake of the copy, and a note tells about them.
    rewards = tuple(sorted(set(CAMPAIGN) & {n["id"] for n in found["nodes"]}))
    try:
        ours = judge(engine.measure(build, goal, rewards), goal)
        army = (build.army,) if build.army else ()
        file = judge(engine.measure_xml(xml, goal, build.main.skill, main, *army), goal)
        build = _minions(engine, data, goal, build, found["selected"] == main, notes)
    except EngineError as error:
        raise ValueError(f"This build cannot be calculated. {_short(error)}") from error
    if ours.dps == file.dps == 0:                 # say something about damage that no boss would suffer, too
        dps = _ratio(ours.raw_dps, file.raw_dps)
    else:
        dps = _ratio(ours.dps, file.dps)
    return Imported(build, tuple(notes), pobcode.stats(root), (dps, _ratio(ours.ehp, file.ehp)))


def _minions(engine, data: GameData, goal: Goal, build: Build, chosen: bool, notes: list[str]) -> Build:
    """What a file from the game does not say about minions. ``chosen``: the player picked the main skill."""
    def damage(first: int, group: Group) -> float:
        rest = (g if g.role != "minion" else replace(g, role="kept") for i, g in enumerate(groups) if i != first)
        facts = engine.measure(replace(build, groups=(replace(group, role="main"), *rest)), goal)
        return judge(replace(facts, sources=tuple(s for s in facts.sources if s.by_minion)), goal).dps

    groups = list(build.groups)
    for i, group in enumerate(groups):
        skill = data.skills.get(group.skill)
        if group.role in ("main", "minion") and skill and skill.monsters and not group.monster and not group.raw:
            # The strongest one on paper is often one that nobody plays.
            usual = [kind for kind in skill.monsters if kind[0].endswith(USUAL)]
            kinds = [replace(group, monster=monster, part=part) for monster, part in usual or skill.monsters]
            groups[i] = max(kinds, key=lambda g: damage(i, g))
            notes.append(f"The file does not say which monster {group.skill} calls, files from the game never do. "
                         f"{data.monsters.get(groups[i].monster, groups[i].monster)} counts, "
                         + ("as with the strong characters we compared with. " if usual else "the strongest one for this build. ")
                         + "If you have another one, choose it in Path of Building and export again.")
            chosen = False
    alone = {i: damage(i, g) for i, g in enumerate(groups) if g.role in ("main", "minion")}
    for i, dps in alone.items():
        if i and dps <= 0:                          # like those that need corpses. Asking every time takes time
            groups[i] = replace(groups[i], role="kept")
    army = [i for i in alone if groups[i].role != "kept"]
    if len(army) == 1:
        return replace(build, groups=tuple(groups))
    if not chosen:                                  # the strongest gives the build its name
        first = max(army, key=alone.get)
        groups[0], groups[first] = replace(groups[first], role="main"), replace(groups[0], role="minion" if first else "main")
    notes.append("The damage of all your minions counts together.")
    if all(groups[i].count == 1 for i in army):
        notes.append("Files from the game always say one minion of each kind. If you have more of them, "
                     "enter the numbers in Path of Building and export again.")
    return replace(build, groups=tuple(groups))


def _open(text: str):
    text = text.strip().lstrip("\ufeff").strip()
    xml = text if text.startswith("<") else pobcode.decode(text)
    if len(xml) > pobcode.MAX_XML or re.search(r"Sockets:[ SJ]{100}", xml):    # Path of Building would try for minutes
        raise pobcode.BadCode("This is far too large for a build.")
    return xml, pobcode.parse(xml)


def _short(error) -> str:
    """Players can do something with Path of Building's own messages, but not with those of Lua."""
    first = str(error).strip().split("\n")[0]
    return "Path of Building cannot open it." if re.search(r'\.lua:|\[string "', first) else first[:200].rstrip(".") + "."


def _ratio(ours: float, file: float) -> float:
    return 1.0 if ours == file else ours / file if file else math.inf


def convert(data: GameData, found: dict) -> tuple[Build, list[str]]:
    """The description of ``Engine.read_xml`` as a build, and notes for the player.

    What the game data lacks is added to it, in a way that it is never offered."""
    character, ascendancy = found["class"], found["ascendancy"]
    if data.classes.get(ascendancy) != character:
        if ascendancy in ("", "None"):
            raise ValueError("This character has no ascendancy yet. Choose one in Path of Building first.")
        raise ValueError(f"{character} with the ascendancy {ascendancy} is unknown here.")
    notes: list[str] = []
    groups = _groups(data, found, notes)
    nodes, attributes, options = _passives(data, found, notes)
    items, jewels = _items(data, found, nodes, notes)
    if found["sets"] > 1:
        notes.append("The file has several sets of items, gems or passives. Only the selected ones were read.")
    if found["ignored"]:
        notes.append(f"Left out: {', '.join(found['ignored'])}.")
    return Build(character, ascendancy, int(found["level"]), groups, nodes, attributes, options, items, jewels), notes


# -- gems ---------------------------------------------------------------------
def _groups(data: GameData, found: dict, notes: list[str]) -> tuple[Group, ...]:
    main = next((g for g in found["groups"] if g["main"] and g["skill"]["name"]), None)
    if main is None:
        raise ValueError("There is no skill gem in this build.")
    main_name = main["skill"]["name"]
    selected = next((g for g in found["groups"] if g["key"] == found["selected"]), main)
    if main["dps"] <= 0:
        who = f"The minions of {main_name} deal" if main["skill"]["info"]["minion"] else f"{main_name} deals"
        notes.append(f"{who} no damage that can be calculated.")
    elif selected is not main:
        notes.append(f"{selected['skill']['name'] or 'The selected skill'} is selected in the file but deals no damage. "
                     f"{main_name} counts as the main skill instead.")
    if found["weaponSet"] != 1:
        notes.append(f"{main_name} uses weapon set {found['weaponSet']}. "
                     "It is the first set here, and the first one takes its place.")
        if any(s["name"] == TURNS for s in main["supports"]):
            notes.append(f"{TURNS} does something else in each weapon set. It counts as in the first one here, "
                         "so the damage is not that of your file.")

    result, off, empty, unsure = [_group(data, main, "main")], 0, 0, set()
    if main["granted"]:
        notes.append(f"{main_name} comes with an item or a passive. The skill and its supports stay as they are.")
    # Heralds, marks and the like also help outside of a boss fight. Nobody shall lose them.
    buffs = {n for n in data.buffs(found["level"]) if not data.skills[n].helper}
    for g in found["groups"]:
        ally = g["skill"]["name"] and main["skill"]["info"]["minion"] and g["skill"]["info"]["minion"] and g["enabled"]
        if g is main or (g["granted"] and not g["changed"] and not ally):
            continue                          # Path of Building adds what items and passives grant by itself
        if not g["granted"] and not g["enabled"]:
            off += 1
        elif not g["skill"]["name"]:
            empty += not g["unknown"]
        else:
            name = g["skill"]["name"]
            if ally:
                result.append(_group(data, g, "minion"))
                continue
            free = name in buffs and not (g["odd"] or g["granted"] or g["skill"]["monster"])
            # Nobody wants to lose the skill they move with for a bit more damage.
            result.append(_group(data, g, "buff" if free and "travel" not in data.skills[name].tags else "kept"))
    for g in found["groups"]:
        if g["odd"] and not g["granted"] and g["enabled"] and g["skill"]["name"]:
            notes.append(f"{g['skill']['name']} stays exactly as it is, with its supports: {', '.join(g['odd'])}.")
    for group in result:
        unsure |= {s for s in group.supports if data.supports[s].needs}
    unknown = sorted({name for g in found["groups"] if g["enabled"] for name in g["unknown"]})
    if unknown:
        notes.append(f"Path of Building does not know these gems, they were left out: {', '.join(unknown)}.")
    if off:
        notes.append(f"Left out: {_count(off, 'gem group')} switched off in the file.")
    if empty:
        notes.append(f"Left out: {_count(empty, 'gem group')} without a skill.")
    if unsure:
        notes.append(f"{', '.join(sorted(unsure))}: can stay, but would not be suggested to anyone, "
                     "because Path of Building does not know everything this gem does.")
    return tuple(result)


def _group(data: GameData, g: dict, role: str) -> Group:
    skill = g["skill"]
    if skill["name"] not in data.skills:
        info = skill["info"]
        data.skills[skill["name"]] = Skill(
            skill["name"], frozenset(info["tags"]), frozenset(info["weapons"]), info["spirit"], shown=False,
            parts=tuple(info["parts"]) or ("",), text=info["text"], minion=info["minion"])
    for s in g["supports"]:
        if s["name"] not in data.supports:    # and it is in no list of what fits, so nobody else gets it
            data.supports[s["name"]] = Support(s["name"], s["family"], s["lineage"], ("unsure",), s["level"], s["tier"])
    return Group(skill["name"], tuple(s["name"] for s in g["supports"]), role, skill["level"], skill["quality"],
                 skill["count"], skill["monster"], skill["part"], exact=True,
                 raw=g["raw"] if g["odd"] or g["granted"] else "")


# -- passives -------------------------------------------------------------------
def _passives(data: GameData, found: dict, notes: list[str]):
    owned, other_set, rewards, choices = {}, 0, set(), {"attribute": {}, "option": {}}
    for n in found["nodes"]:
        campaign = n["id"] in CAMPAIGN
        if n["granted"]:
            continue                          # a socket that an item brings along
        if campaign:
            rewards.add(n["id"])              # everybody has these, only the choice differs
        elif n["set"] > 1:
            other_set += 1
            continue
        else:
            owned[n["id"]] = n
        if n["choice"]:
            choices["attribute" if n["kind"] == "attribute" else "option"][n["id"]] = n["choice"]
    if other_set:
        notes.append(f"Left out: {_count(other_set, 'passive')} for the other weapon set.")
    if found["unknownPassives"]:
        notes.append(f"Left out: {_count(found['unknownPassives'], 'passive')} that this version of the game does not have.")
    missing = set(rewards_at(int(found["level"]))) - rewards
    if missing:
        notes.append(f"The file lacks {_count(len(missing), 'reward')} of the campaign. "
                     "Every character gets them, so they count here.")
    if found["oldTree"]:
        notes.append(f"The passive tree is from an older version of the game ({found['oldTree'].replace('_', '.')}). "
                     "The passives count as they are today.")
    _complete_tree(data, found, owned, notes)
    return (frozenset(owned), tuple(sorted(choices["attribute"].items())), tuple(sorted(choices["option"].items())))


def _complete_tree(data: GameData, found: dict, owned: dict[int, dict], notes: list[str]) -> None:
    """Makes the game data know the passives of this build that the search never offers.

    That are those with a condition, like the paths of the Oracle, and those that
    hang together with the start only because of a jewel. Of the latter the graph
    gets just the links that hold this build together, no path leads on from there."""
    new = {i: Node(i, n["name"], n["kind"] if n["links"] else "notable", tuple(n["links"]), n["ascendancy"],
                   tuple(n["stats"]), tuple(n["options"]), n["parent"], n["free"])
           for i, n in owned.items() if n["closed"]}
    tree, loose = data.tree, 0
    if new or getattr(tree, "bent", False):    # an earlier import must not shape this one
        tree = TreeGraph({**tree.nodes, **new})
    for start in (data.starts[found["class"]], data.starts[found["ascendancy"]]):
        world = tree.nodes[start].ascendancy
        mine = frozenset(i for i in owned if tree.nodes[i].ascendancy == world)
        there = tree.connected(mine, start)
        lost = mine - there - {start}
        if not lost:
            continue
        if tree is data.tree:
            tree = TreeGraph(dict(tree.nodes))
        tree.bent = True
        for node in lost:
            hub = owned[node]["hub"] if owned[node]["hub"] in there else start
            for other in set(tree.links[node]) - lost:
                tree.links[other] = tuple(n for n in tree.links[other] if n != node)
            tree.links[node] = tuple(sorted(set(tree.links[node]) & lost | {hub}))
            tree.links[hub] = tuple(sorted({*tree.links[hub], node}))
        loose += sum(1 for n in lost if owned[n]["links"])
    data.tree = tree
    names = sorted({owned[i]["name"] for i in new if not owned[i]["quest"]})
    if names:
        notes.append(f"Some passives of this build have a condition ({', '.join(names[:3])}{', ...' * (len(names) > 3)}). "
                     "They stay, but no others of this kind are looked for.")
    if loose:
        notes.append(f"{_count(loose, 'passive')} without a connection to the start: a jewel or another passive allows that. "
                     "They stay until something better is found, but no path leads on from them.")


def _count(number: int, what: str) -> str:
    return f"{number} {what}{'s' * (number != 1)}"


# -- items ------------------------------------------------------------------------
def _items(data: GameData, found: dict, nodes: frozenset[int], notes: list[str]):
    items, jewels, idle_kinds = {}, {}, set()
    for i in found["items"]:
        base, unique = _base(data, i["base"]), i["rarity"] in ("UNIQUE", "RELIC")
        if unique and i["title"] not in data.uniques:
            data.uniques[i["title"]] = Unique(i["title"], base, i["base"]["level"], limit=99, choices=())
        item = Item(base, "UNIQUE" if unique else i["rarity"], i["title"] if unique else "",
                    runes=tuple(i["runes"]), anoint=i["anoint"], raw=i["raw"])
        if i["node"] in nodes:
            jewels[i["node"]] = item
        else:                                  # also jewels in sockets that an item brings along
            items[i["slot"]] = item
        if i["base"]["type"] in ("Flask", "Charm"):
            idle_kinds.add(i["base"]["type"].lower() + "s")
    for tattoo in found["tattoos"]:            # runes in the body of the character
        name = tattoo["rune"]
        data.bases.setdefault(name, Base(name, "Rune", craftable=False))
        items[tattoo["slot"]] = Item(name, "NORMAL", raw=name)
    if idle_kinds:
        notes.append(f"The {' and '.join(sorted(idle_kinds))} stay in the build. "
                     "Their effect does not count, it is not there all the time.")
    if found["unread"]:
        notes.append(f"Path of Building cannot use these items, they are missing here: {'; '.join(found['unread'])}.")
    if found["idleJewels"]:
        notes.append(f"Left out: {_count(found['idleJewels'], 'jewel')} in sockets that are not allocated.")
    return tuple(sorted(items.items())), tuple(sorted(jewels.items()))


def _base(data: GameData, b: dict) -> str:
    """Our name of a base. Some have the same name in the game."""
    same = [k for k in data.bases.values() if (k.called or k.name) == b["name"]]
    for known in same:
        if known.type_id and known.type_id == b["id"]:
            return known.name
    if same:
        return min(same, key=lambda k: (bool(k.type_id), k.name != b["name"], k.name)).name
    kind = b["type"]
    if kind in WEAPONS:
        slot, weapon, holes = "Weapon", kind, 2 if kind in TWO_HANDED else 1
    elif kind in OFFHANDS:
        slot, weapon, holes = "Offhand", kind, 0 if kind == "Quiver" else 1
    elif kind in ARMOUR:
        slot, weapon, holes = kind, "", 2 if kind == "Body Armour" else 1
    else:
        slot, weapon, holes = kind, "", 0
    data.bases[b["name"]] = Base(b["name"], slot, weapon, kind in TWO_HANDED, b["level"], holes, frozenset(b["tags"]),
                                 implicit=b["implicit"], craftable=False)
    data.base_mods.setdefault(b["name"], ())
    # The same runes fit as into any other base of this kind.
    kin = next((k.name for k in data.bases.values() if (k.slot, k.weapon) == (slot, weapon) and k.name in data.runes), None)
    if kin and slot not in JEWELLERY:
        data.runes.setdefault(b["name"], data.runes[kin])
    return b["name"]
