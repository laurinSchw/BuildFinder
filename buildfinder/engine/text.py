"""Writes a build as the Lua table that ``bridge.lua`` understands."""
from __future__ import annotations

from ..gamedata import GameData
from ..model import Build, Goal, Item
from ..uniques import resolved


def quote(text: str) -> str:
    text = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "")
    return f'"{text}"'


def numbers(values) -> str:
    return "{" + ",".join(str(int(v)) for v in values) + "}"


def item_text(data: GameData, item: Item) -> str:
    """The item as Path of Building's own item text."""
    if item.rarity == "UNIQUE":
        return resolved(data.uniques[item.unique], item.choices)
    base = data.bases[item.base]
    implicits = [f"{{range:0.5}}{line}" for line in base.implicit.split("\n") if line]
    lines = [f"{{range:{a.roll:g}}}{line}" for a in item.affixes for line in data.mods[a.mod].lines]
    if item.anoint:
        implicits.insert(0, f"{{enchant}}Allocates {item.anoint}")
    head = ["Rarity: RARE", "Build Finder", base.called or base.name, f"Item Level: {data.rules.item_level}"]
    if base.type_id:
        head.append(f"Base Type Id: {base.type_id}")
    return "\n".join([*head, f"Implicits: {len(implicits)}", *implicits, *lines])


def item_table(data: GameData, item: Item) -> str:
    known = data.texts.get(item)
    if known is None:
        raw = item_text(data, item)
        runes = "{" + ",".join(quote(r) for r in item.runes) + "}"
        known = f"{{key={quote(f'{raw}|{item.runes}')},raw={quote(raw)},runes={runes}}}"
        data.texts[item] = known
    return known


def goal_table(goal: Goal) -> str:
    return f"{{enemy={quote(goal.enemy)}}}"


def build_table(data: GameData, build: Build, goal: Goal, campaign=()) -> str:
    groups = []
    for g in build.groups:
        supports = ",".join(quote(s) for s in g.supports)
        groups.append(f"{{skill={quote(g.skill)},level={g.level},quality={g.quality},count={g.count},"
                      f"monster={quote(g.monster)},part={g.part},supports={{{supports}}}}}")
    choices = ",".join(f"[{n}]={quote(v)}" for n, v in (*build.attributes, *build.options))
    items = [f"[{quote(slot)}]={item_table(data, item)}" for slot, item in build.items]
    items += [f"[{quote(f'Jewel {node}')}]={item_table(data, item)}" for node, item in build.jewels]
    nodes = sorted(build.nodes | set(campaign))
    return (f"return {{class={quote(build.character)},ascendancy={quote(build.ascendancy)},level={build.level},"
            f"goal={goal_table(goal)},nodes={numbers(nodes)},choices={{{choices}}},"
            f"items={{{','.join(items)}}},groups={{{','.join(groups)}}}}}")
