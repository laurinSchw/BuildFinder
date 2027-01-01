"""Writes a build as the Lua table that ``bridge.lua`` understands."""
from __future__ import annotations

from ..gamedata import RADIUS, GameData
from ..model import Build, Goal, Item
from ..uniques import resolved
from .reach import OTHERS


RARE = "Build Finder"       # the name of every rare item we make


def quote(text: str) -> str:
    text = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "")
    return f'"{text}"'


def numbers(values) -> str:
    return "{" + ",".join(str(int(v)) for v in values) + "}"


def item_text(data: GameData, item: Item) -> str:
    """The item as Path of Building's own item text."""
    if item.own:
        return item.raw
    if item.rarity == "UNIQUE":
        other = data.uniques[item.unique].on(item.base)
        return resolved(data.uniques[item.unique], item.choices, other.number if other else 0)
    base = data.bases[item.base]
    if base.slot == "Rune":
        return base.name
    implicits = [f"{{range:0.5}}{line}" for line in base.implicit.split("\n") if line]
    lines = [f"{{range:{a.roll:g}}}{line}" for a in item.affixes for line in data.mods[a.mod].lines]
    if item.anoint:
        implicits.insert(0, f"{{enchant}}Allocates {item.anoint}")
    head = [*(["Rarity: NORMAL"] if item.rarity == "NORMAL" else ["Rarity: RARE", RARE]), base.called or base.name, f"Item Level: {data.rules.item_level}"]
    if base.type_id:
        head.append(f"Base Type Id: {base.type_id}")
    if RADIUS in base.tags:
        head.append("Radius: Small")
    return "\n".join([*head, f"Implicits: {len(implicits)}", *implicits, *lines])


def item_table(data: GameData, item: Item) -> str:
    known = data.texts.get(item)
    if known is None:
        raw = item_text(data, item)
        runes = "{" + ",".join(quote(r) for r in item.runes) + "}"
        own = f",own=true,anoint={quote(item.anoint)}" if item.anoint else ",own=true"
        known = (f"{{key={quote(f'{raw}|{item.runes}|{item.anoint}|{item.own}')},raw={quote(raw)},runes={runes}"
                 f"{own if item.own else ''}}}")
        data.texts[item] = known
    return known


def sockets(item: Item) -> int:
    """How many runes fit into an own item. Players have more sockets than the base alone."""
    return max([len(item.runes), *(line.count("S") - 1 for line in item.raw.split("\n")
                                   if line.startswith("Sockets: S"))])


def goal_table(goal: Goal) -> str:
    return f"{{enemy={quote(goal.enemy)}}}"


def blend_table(data: GameData, name: str, goal: Goal) -> str:
    """The parts of a skill that count together, nothing if it is only one."""
    skill = data.skills.get(name)
    blend = skill.blend if skill else ()
    if skill and goal.purpose == "maps" and OTHERS.get(name) in skill.parts:       # those that only hit other monsters, too
        blend = (*(blend or ((skill.usable[0], 1),)), (skill.parts.index(OTHERS[name]) + 1, 1))
    if not blend:
        return ""
    parts = ",".join(f"[{part}]={times:g}" for part, times in blend)
    return f"{{turn={'true' if skill.in_turn else 'false'},parts={{{parts}}}}}"


def build_table(data: GameData, build: Build, goal: Goal, campaign=()) -> str:
    groups = []
    for g in build.groups:
        supports = ",".join(quote(s) for s in g.supports)
        groups.append(f"{{skill={quote(g.skill)},level={g.level},quality={g.quality},count={g.count},"
                      f"monster={quote(g.monster)},part={g.part},supports={{{supports}}}"
                      f"{f',trigger={quote(g.trigger)}' if g.trigger else ''}{',ally=true' if g.role == 'minion' else ''}"
                      f"{',source=true' if g.role == 'source' else ''}"
                      f"{',exact=true' if g.exact else ''}{f',raw={quote(g.raw)}' if g.raw else ''}}}")
    choices = ",".join(f"[{n}]={quote(v)}" for n, v in (*build.attributes, *build.options))
    items = [f"[{quote(slot)}]={item_table(data, item)}" for slot, item in build.items]
    items += [f"[{quote(f'Jewel {node}')}]={item_table(data, item)}" for node, item in build.jewels]
    nodes = sorted(build.nodes | set(campaign))
    blend = blend_table(data, build.main.skill, goal)
    return (f"return {{class={quote(build.character)},ascendancy={quote(build.ascendancy)},level={build.level},"
            f"goal={goal_table(goal)},nodes={numbers(nodes)},choices={{{choices}}},"
            f"items={{{','.join(items)}}},groups={{{','.join(groups)}}}"
            f"{f',blend={blend}' if blend else ''}}}")
