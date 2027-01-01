"""Writes the result as a guide that a player can follow."""
from __future__ import annotations

import math
import re
from collections import Counter, deque
from dataclasses import dataclass
from itertools import zip_longest

from . import packs, uniques
from .engine.text import RARE
from .evaluator import Evaluator
from .gamedata import BUDGETS, NEED_CHARGES, SPENDS, GameData, limits
from .model import Build, Goal, Item
from .money import bare, costs, rares
from .realism import misses
from .search.finder import Result
from .search.improve import Improvement


OTHERS = 10                 # so many of the next best skills are named
ENEMIES = {"Pinnacle": "a pinnacle boss", "Uber": "an uber boss", "None": "normal monsters"}


def against(goal: Goal) -> str:
    return "packs of normal monsters, for maps" if goal.purpose == "maps" else ENEMIES[goal.enemy]


def dps_name(goal: Goal) -> str:
    """In maps the number is another one than against a boss, so it has another name."""
    return "Useful DPS in maps" if goal.purpose == "maps" else "DPS"


def about_packs(clear: packs.Clear) -> list[str]:
    """What the number for maps means."""
    return ["**Useful DPS in maps** is the life that monsters in packs really lose per second, with the way to the next pack. Damage "
            "beyond the life of a monster is lost. So it says how fast a build clears, and cannot be compared with DPS to a boss. "
            f"A pack here is {packs.MONSTERS} monsters with {short(clear.life)} life each within {packs.PACK:g} metres, the next one is "
            f"{packs.GAP:g} metres away, and one in {packs.RARE_EVERY} has a rare monster with {packs.RARE_LIFE:g} times the life. "
            "These packs are estimated.", ""]


def pack_rows(clear: packs.Clear) -> list[tuple[str, str]]:
    wait = f", {clear.wait:.1f} waiting for the skill or for mana" if clear.wait >= 0.05 else ""
    return [("Time for a pack", f"{clear.seconds:.1f} seconds: {clear.fight:.1f} fighting, {clear.walk:.1f} walking{wait}"),
            ("Monsters that one use hits", f"{clear.reached:.1f} of {packs.MONSTERS}"), ("DPS to one monster", short(clear.single))]


def short(value: float) -> str:
    for size, letter in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if abs(value) >= size:
            return f"{value / size:.3g}{letter}"
    return f"{value:.0f}"


def resistances(facts) -> str:
    chaos = "immune" if facts.chaos_immune else f"{facts.chaos_resist:.0f}"
    return " / ".join([*(f"{r:.0f}" for r in facts.resists), chaos])


def ablation(data: GameData, evaluate: Evaluator, build: Build):
    """What carries the build: take one part away, change nothing else."""
    parts = []
    for name in build.main.supports:
        rest = tuple(s for s in build.main.supports if s != name)
        parts.append((name, "support", build.with_main(build.main.with_supports(rest))))
    for group in build.buffs:
        parts.append((group.skill, "buff", build.with_buffs(g for g in build.buffs if g is not group)))
    for slot, item in build.items:
        parts.append((f"{slot}: {item.title}", "item", build.with_item(slot, None)))
    for node, item in build.jewels:
        parts.append((f"Jewel: {item.title}", "item", build.with_jewel(node, None)))
    for node in sorted(build.nodes):
        info = data.tree.nodes[node]
        if info.kind == "keystone" or (info.ascendancy and info.kind == "notable"):
            kind = "keystone" if info.kind == "keystone" else "ascendancy"
            parts.append((info.name, kind, build.with_nodes(build.nodes - {node})))
    full = evaluate(build)
    rows = []
    for (name, kind, _), v in zip(parts, evaluate.many([b for *_, b in parts])):
        rows.append((name, kind, v.dps / full.dps - 1 if full.dps else 0,
                     v.ehp / full.ehp - 1 if full.ehp else 0))
    return sorted(rows, key=lambda r: r[2] + 0.5 * r[3])


def divines(price: float) -> str:
    return "under 0.1 divine" if price < 0.1 else f"{price:.1f} divine" if price < 10 else f"{price:,.0f} divine"


def about(price: float) -> str:
    text = divines(price)
    return text if text.startswith("under") else f"about {text}"


def _price_list(data: GameData, build: Build, parts) -> list[str]:
    out, dear = [], [(n, p) for n, p in parts if p is None or p >= 0.1]
    if dear:
        out += ["", "| Part | Price |", "|---|---|"]
        out += [f"| {n} | {'unknown' if p is None else divines(p)} |" for n, p in dear]
    if any(data.uniques[i.unique].slots or len(data.uniques[i.unique].choices) > 1
           for _, i in build.all_items() if i.unique and not i.own):
        out += ["", "The price of a unique with random properties is that of the cheapest one. "
                    "The properties named here can cost more."]
    return out


def _whole(parts, made, goal: Goal, which: str, everything: str) -> list[str]:
    """Everything together. ``parts`` come from costs(), ``made`` are the estimates for rare items."""
    known = [p for _, p in parts if p is not None]
    made = [p for p in made if p]               # a plain base costs nothing
    if not parts and not made:
        return []
    text = f"**{everything}: {about(math.fsum([*known, *made]))}**" + (f", at most {goal.total:g} divine were allowed." if goal.total is not None else ".")
    if made:
        text = (f"The {f'{len(made)} {which}items come' if len(made) > 1 else f'{which}item comes'} to {about(math.fsum(made))}. "
                "This part is our estimate, made from how many good affixes an item has. Nobody knows the real price of a rare item. ") + text
    if len(known) < len(parts):
        text += " Parts without a known price are not in it."
    return ["", text]


def _budget(data: GameData, build: Build, goal, instead) -> list[str]:
    if not data.prices_from:
        return []
    parts = costs(data, build)
    known = [p for _, p in parts if p is not None]
    budget = limits(goal)
    out = ["", "## What it costs", "",
           (f"No unique, lineage support, rune or anoint costs more than {budget.price:g} divine. "
            if budget and budget.price < float("inf") else "")
           + f"Together they cost {about(sum(known))}. Prices: poe.ninja, {data.prices_from}."]
    out += _whole(parts, rares(data, build), goal, "rare ", "The whole build")
    out += _price_list(data, build, parts)
    if instead:
        full = instead[0]
        out += ["", "### Cheaper alternatives", "",
                "Each row swaps one unique for the best thing under 1 divine and changes nothing else.", "",
                "| Instead of | Take | Damage | Effective HP |", "|---|---|---|---|"]
        for where, state in instead[1]:
            old = build.item(where) if isinstance(where, str) else dict(build.jewels)[where]
            new = state.build.item(where) if isinstance(where, str) else dict(state.build.jewels)[where]
            out.append(f"| {old.unique} | {describe_item(data, new)} | {state.verdict.dps / full.dps - 1:+.0%} | "
                       f"{state.verdict.ehp / full.ehp - 1:+.0%} |")
    return out


def own_name(item: Item) -> str:
    """The name on the player's own item. Builds can come from strangers, so only
    letters and the like are taken over."""
    lines = [line.strip() for line in item.raw.split("\n") if line.strip()]
    at = next((i for i, line in enumerate(lines) if line.startswith("Rarity:")), -1)
    name = lines[at + 1] if at + 1 < len(lines) and lines[at + 1] != RARE else ""
    return item.unique or re.sub(r"[^\w ',.()&-]", "", name)[:60].strip() or item.base


def item_name(data: GameData, item: Item) -> str:
    """An item in the middle of a sentence."""
    if item.own:
        return f"your {own_name(item)}"
    base = data.bases[item.base]
    return item.unique or f"a {'rare' if item.affixes else 'normal'} {base.called or base.name}"


def describe_item(data: GameData, item) -> str:
    head, lines = item_text(data, item)
    return f"{head}. {'; '.join(lines)}" if lines else head


def hard_to_get(data: GameData, item: Item) -> str:
    """What somebody has to do for an item that is not simply for sale. "" for all others."""
    if item.own:
        return ""
    base, born = data.bases[item.base], data.born.get(item.base, {})
    branch = next((born[a.mod] for a in item.affixes if a.mod in born), "")
    if branch:
        return f"hard to get: grow it on the Genesis tree, with the passive for more {branch} modifiers"
    how = (base.called or base.name).partition(" ")[0]
    return f"hard to get: {how}, made from a {base.forged_from} with Verisium" if base.forged_from else ""


def item_text(data: GameData, item) -> tuple[str, list[str]]:
    """What it is called, and its properties. Those of the player's own items the player knows."""
    lines = []
    if item.own:
        name = own_name(item)
        head = f"**{name}** (your own{'' if item.base in name else ' ' + item.base})"
    elif item.rarity == "UNIQUE":
        unique, base = data.uniques[item.unique], data.bases[item.base]
        other = unique.on(item.base)
        head = f"**{item.unique}** (unique {base.called or base.name})"
        lines += uniques.lines(unique, item.choices, other.number if other else 0)
        if unique.slots > 1:
            lines.append("one more property is random and not chosen here")
    else:
        base = data.bases[item.base]
        head = ("Normal " if item.rarity == "NORMAL" and base.slot != "Rune" else "") + (base.called or base.name)
        if base.type_id:                        # the implicit tells which one of several
            lines += base.implicit.split("\n")
        for affix in item.affixes:
            lines += data.mods[affix.mod].lines
    lines += [f"Rune: {r}" for r in item.runes]
    if item.anoint:
        lines.append(f"Anoint: {item.anoint}")
    if rare := hard_to_get(data, item):
        lines.append(rare)
    return head, lines


def how_to_charge(build, facts) -> str:
    """Where the charges come from, for a skill that cannot be used without. "" = by themselves."""
    if build.main.skill not in SPENDS:
        return ""
    kind, earned = SPENDS[build.main.skill][0], facts.extra.get("earned", 0)
    engage = any(g.skill == "Engage" for g in build.groups[1:])
    if not earned or not engage and facts.extra.get("chargeRates", {}).get(kind, 0) >= earned:
        return ""
    how = "use Engage" if engage else "hit with another attack that has the support Frenzied Riposte"
    two = any(slot.endswith("Swap") for slot, _ in build.items)
    where = "" if facts.extra.get("parries") else (" If none of your weapons can parry," if two else " Your weapon cannot parry, so")
    where += " put a sword that can, or a buckler, into the second weapon set." if where else ""
    return f"{build.main.skill} needs {kind} Charges. Parry the boss about every {1 / earned:.0f} seconds, then {how}.{where}"


def write(data: GameData, evaluate: Evaluator, result: Result, *, code: str = "",
          problems=(), rows=None, instead=(), modest=None, there=None, ranking=()) -> str:
    build, verdict = result.best.build, result.best.verdict
    facts, goal = verdict.facts, evaluate.goal
    enemy = against(goal)
    out = [f"# {build.main.skill}: {build.ascendancy} ({build.character})", "",
           f"Level {build.level}, calculated in Path of Building against {enemy}. "
           "Items have middle rolls and no best-tier affixes."
           + (f" A rare item has at most {limits(goal).good} of the next best tiers." if limits(goal) else ""), ""]
    if problems:
        out += ["> **Do not use this build.** The rule check found: " + "; ".join(problems), ""]
    below = misses(facts, verdict.ehp, goal)
    if below:
        out += ["> **Below our minimum:** " + ", ".join(below) + ".", ""]
    if not result.complete:
        out += ["> The search was stopped early, so this is only the best build so far.", ""]
    out += about_packs(verdict.clear) if verdict.clear else []
    out += ["| | |", "|---|---|", f"| {dps_name(goal)} | {short(verdict.dps)} |"]
    if verdict.clear:
        out += [f"| {name} | {value} |" for name, value in pack_rows(verdict.clear)]
    elif verdict.raw_dps > verdict.dps * 1.005:
        out.append(f"| DPS before our corrections | {short(verdict.raw_dps)} |")
    if modest:
        out.append(f"| Cautious DPS, with cheap items and time to dodge | {short(modest[1].dps)} |")
    out += [f"| Effective HP | {short(verdict.ehp)} |",
            f"| Life / energy shield / mana | {facts.life:.0f} / {facts.energy_shield:.0f} / {facts.mana:.0f} |",
            f"| Resistances (fire / cold / lightning / chaos) | {resistances(facts)} |",
            f"| Spirit used | {facts.spirit_used:.0f} of {facts.spirit:.0f} |",
            *([f"| Charges on average | {', '.join(f'{count} {kind}' for kind, count in facts.charges)} |"] if facts.charges else []), ""]
    corrections = [c for c in verdict.corrections if c.factor < 0.995]
    if corrections:
        out += ["## What we corrected", "",
                "Path of Building counts these parts higher than a player can reach.", ""]
        for c in sorted(corrections, key=lambda c: c.factor):
            out.append(f"- **{c.target}** counts {c.factor:.0%}: {c.why}")
        out.append("")
    out += ["## Gems", ""]
    if build.source and build.main.trigger in NEED_CHARGES:
        out += [f"You use {build.source.skill} all the time. That makes the charges for {build.main.trigger}, three for "
                f"every totem, and the totems use {build.main.skill}. Put {build.main.skill} and its supports into the "
                f"{build.main.trigger} gem.", ""]
    elif build.source:
        out += [f"You use {build.source.skill} all the time. That fills {build.main.trigger} with energy, which then "
                f"uses {build.main.skill}. Put {build.main.skill} and its supports into the {build.main.trigger} gem.", ""]
    elif build.main.trigger:
        out += [f"A totem uses {build.main.skill} for you. Put {build.main.skill} and its supports into the "
                f"{build.main.trigger} gem.", ""]
    if charged := how_to_charge(build, facts):
        out += [charged, ""]
    kind = data.monsters.get(build.main.monster, "")
    many = f" ({facts.minions:.0f} of them)" if facts.minions > 1 else ""
    out.append(f"- **{build.main.skill}{f' of {kind}' if kind else ''}{many}:** {', '.join(build.main.supports) or 'no supports'}")
    for group in build.buffs:
        extra = f" with {', '.join(group.supports)}" if group.supports else ""
        inside = f" inside of {group.trigger}" if group.trigger else ""
        out.append(f"- {group.skill}{inside}{extra}")
    nodes = [data.tree.nodes[n] for n in sorted(build.nodes)]
    options = dict(build.options)
    ascended = [n.name + (f" ({data.answers.get(options[n.id], options[n.id])})" if n.id in options else "")
                for n in nodes if n.ascendancy and (n.kind == "notable" or n.parent)]
    out += ["", "## Passives", "", f"- **Ascendancy:** {', '.join(ascended) or 'none'}"]
    if won := facts.extra.get("ascended"):
        out += ["", "  Path of Building has no number for these effects, because they depend on the fight. We count them like this on average:", "",
                *(f"  - {name}: {says}" for name, says in won), ""]
    if hits := facts.extra.get("triggers"):
        out += ["", "  These hit by themselves, as often as you set them off:", "",
                *(f"  - {name}: {short(dps)} DPS" for name, dps in hits), ""]
    left = [total - data.tree.cost(part) for total, part in zip(data.points_of(build), data.split(build))]
    for count, name in zip(left, ("passive", "ascendancy")):
        if count > 0:
            out.append(f"- {count} {name} points are free. Path of Building sees no gain in the rest, "
                       "so take what you like.")
    for title, kind in (("Keystones", "keystone"), ("Notables", "notable")):
        names = sorted(n.name for n in nodes if n.kind == kind and not n.ascendancy)
        if names:
            out.append(f"- **{title}:** {', '.join(names)}")
    chosen = [data.rewards[n][v] for n, v in build.options if v in data.rewards.get(n, {})]
    if chosen:
        out.append(f"- **Rewards of the campaign to choose:** {'; '.join(chosen)}")
    out += ["", "## Gear to look for", ""]
    for slot, item in build.items:
        out.append(f"- **{slot}:** {describe_item(data, item)}")
    for number, (_, item) in enumerate(build.jewels, 1):
        out.append(f"- **Jewel {number}:** {describe_item(data, item)}")
    out += _budget(data, build, goal, (verdict, instead) if instead else None)
    if rows:
        out += ["", "## What carries this build", "", "Each row takes one part away and changes nothing else.", "",
                "| Without | Damage | Effective HP |", "|---|---|---|"]
        out += [f"| {n} ({k}) | {d:+.0%} | {e:+.0%} |" for n, k, d, e in rows[:14]]
    if code:
        out += ["", "## Import code for Path of Building 2", "", "```", code, "```"]
    if modest:
        state, slow, simple, dodging = modest
        out += ["", "## With cheap items", "",
                "The numbers at the top need the right affix on every item and a player who never has to move. This is the same build "
                f"fitted again with parts of at most {BUDGETS['cheap'].price:g} divine and one good affix on a rare item.", "",
                f"| | Best | With cheap items | And dodging for {dodging} % of the fight |", "|---|---|---|---|",
                f"| DPS | {short(verdict.dps)} | {short(state.verdict.dps)} | {short(slow.dps)} |",
                f"| Effective HP | {short(verdict.ehp)} | {short(state.verdict.ehp)} | {short(slow.ehp)} |", "",
                "Minions, and what already burns or bleeds, go on while you dodge.", "",
                "Import code of the cheap version, on the page it has a button of its own:", "", "```", simple, "```"]
    if ranking:
        out += _ranking(build.main.skill, ranking)
    if len(result.finals) > 1:
        top = result.best.score or 1
        out += ["", "## Other finished builds", "", "| Class / starting plan | DPS | EHP | Score |", "|---|---|---|---|"]
        out += [f"| {a.name} | {short(a.state.verdict.dps)} | {short(a.state.verdict.ehp)} | "
                f"{a.state.score / top:.0%} |" for a in result.finals]
    if result.first_look:
        out += ["", "## First look at every class", "", "| Ascendancy | Plan | DPS | EHP |", "|---|---|---|---|"]
        out += [f"| {a} | {p} | {short(d)} | {short(e)} |" for a, p, d, e, _ in result.first_look]
    if there:
        out += on_the_way(data, build, *there)
    return "\n".join(out) + "\n"


# -- the way from level 1 --------------------------------------------------------
THE_WAY = "## On the way there"         # the page looks for this line, and what follows is a part of its own
ELEMENT = re.compile(r"(Fire|Cold|Lightning) Resistance$")
ARMOURED = re.compile(r"Armour|Evasion|Energy Shield")


def _affix(line: str) -> str:
    """What an affix is about, without its numbers."""
    line = re.sub(r"\([\d.]+-[\d.]+\)|\d+(\.\d+)?", "#", line)
    line = re.sub(r"^\+?#%? to (?=\D)|^\+?#%? ", "", line)
    return re.sub(r"^Adds (?:# to )?#", "added", line).replace("# ", "")


def _look_for(data: GameData, stage, weapon: bool, most: int) -> str:
    """The affixes of a stage in a few words, the most wanted first."""
    found: dict[str, list[str]] = {}
    side = stage.build.item("Weapon 2")
    called = {"Weapon 2": data.bases[side.base].weapon.lower() if side else "", "Ring 1": "one ring", "Ring 2": "one ring"}
    wishes = [w for w in stage.wishes if ("Weapon 1" in w.slots) == weapon]
    for wish in wishes:
        name = _affix(wish.line)
        if "Elemental Resistances" in name or ELEMENT.search(name):
            name = "resistances"
        elif ARMOURED.search(name) and "Attacks" not in name:
            name = "armour, evasion or energy shield"
        found.setdefault(name, []).extend(wish.slots)
    missing = [e for e in ("Fire", "Cold", "Lightning") if any(f"{e} Resistance" in w.line for w in wishes)]
    texts = []
    for name, slots in list(found.items())[:most]:
        what, where = f"{name} ({', '.join(missing).lower()})" if name == "resistances" and missing else name, set(slots)
        on = called.get(slots[0], slots[0].lower())
        texts.append(what if weapon else f"{what} on {len(where)} items" if len(where) > 1 else f"{what} on the {on}".replace("the one", "one"))
    return "; ".join(texts)


def _path(data: GameData, steps) -> str:
    """The passives in order. Small ones between two big ones are put together."""
    parts, small, points = [], [], 0
    for step in (*steps, None):
        node = step and data.tree.nodes[step.target]
        if node and node.kind not in ("notable", "keystone", "socket") and not node.parent:
            small.append("any attribute" if node.kind == "attribute" else node.name)
            points += step.points
            continue
        if small:
            parts.append(f"{points} small one{'s' * (points > 1)} ({', '.join(dict.fromkeys(small))})")
            small, points = [], 0
        if node:
            parts.append(f"**{'a jewel socket' if node.kind == 'socket' else node.name}** ({step.points})")
    return ", ".join(parts)


def _why_later(data: GameData, final: Build, way) -> str:
    """What keeps a character from using the main skill before."""
    main, skill = final.main, data.skills[final.main.skill]
    if skill.level_req >= way.usable:
        return "No gem for it drops before that."
    if main.trigger and data.usable_from(main.trigger) >= way.usable:
        return f"No gem for {main.trigger}, which uses it, drops before that."
    if skill.granted_by:
        return "The item that it comes with needs that level."
    return "The passive that it comes with needs points of the ascendancy." if skill.granted_at else ""


def _when(data: GameData, final: Build, way) -> list[str]:
    """What to play until when."""
    skill, turns = final.main.skill, []
    for stage in way.stages:
        if not turns or turns[-1][0] != stage.build.main.skill:
            turns.append((stage.build.main.skill, stage.level))
    before = [(name, level) for name, level in turns if name != skill]
    if not before:
        return [f"You can play {skill} from the start."]
    plan = ", then ".join(name + (f" from level {level} on" if i else "") for i, (name, level) in enumerate(before))
    lines = [f"**{skill} can be used from level {way.usable} on.** {_why_later(data, final, way)}".strip() if way.usable > 2 else
             f"{skill} can be used early, but something else is stronger at first."]
    at = next((s for s in way.stages if s.level == way.switch), None)
    if way.switch:
        other = at and at.instead
        lines.append(f"Play {plan}. **Switch to {skill} at level {way.switch}.**"
                     + (f" There it {'is better' if at.dps >= other[1] else 'is about as good'}: {short(at.dps)} DPS, and {short(other[1])} with {other[0]}, "
                        "with the same kind of gear." if other else ""))
    else:
        last = way.stages[-1]
        first = next((s.level for s in way.stages if s.early), 0)
        compared = f", at level {last.level} {short(last.instead[1])} DPS instead of {short(last.dps)}" if last.instead else ""
        lines.append(f"Play {plan}. **Switch to {skill} when you have the gear of the finished build, not before.** "
                     f"With plain gear it was weaker at every level we tried{compared}."
                     + (f" If you want to try it earlier, the stages from level {first} on have a second import code for that." if first else ""))
    return lines


def on_the_way(data: GameData, final: Build, way, codes, early) -> list[str]:
    """One short part for every stage, with its import code."""
    out = ["", THE_WAY, "", " ".join(_when(data, final, way)), "",
           "Every stage keeps all passives of the one before, so nothing has to be given back. The numbers are against an ordinary boss, with plain "
           "rare items that have a few average affixes. Nobody has tried this in the game, and how well a skill clears packs is not part of it.", "",
           "| Level | Skill | DPS | Effective HP |", "|---|---|---|---|"]
    out += [f"| {s.level} | {s.build.main.skill} | {short(s.dps)} | {short(s.ehp)} |" for s in way.stages]
    for stage, code, other in zip(way.stages, codes, early):
        build, held = stage.build, stage.build.item("Weapon 1")
        beside = [(f"{g.count} x " if g.role == "minion" else "") + g.skill + (f" with {listed(g.supports)}" if g.supports else "") for g in build.buffs]
        side = build.item("Weapon 2")
        rows = [("Gem level", str(build.main.level) if data.gem_levels else ""), ("Supports", ", ".join(build.main.supports) or "none yet"),
                ("Monster", f"{kind}, or another one until you meet it" if (kind := data.monsters.get(build.main.monster)) else ""),
                ("Number", "as many as your Spirit pays for" if data.skills[build.main.skill].minion and not build.main.count else ""),
                ("Also use", ", ".join(beside)),
                ("Ascendancy, in this order", _path(data, stage.ascended)), ("Passives, in this order", _path(data, stage.steps)),
                ("Weapon", data.bases[held.base].weapon + (f" with {look}" if (look := _look_for(data, stage, True, 3)) else "") if held else ""),
                ("Other hand", data.bases[side.base].weapon if side else ""),
                ("Other items", _look_for(data, stage, False, 5) or "whatever you find")]
        if stage.instead:
            name, dps, _ = stage.instead
            rows.append((f"{name} at this level", f"{short(dps)} DPS" + (", still weaker" if other else "")))
        if stage.free > 0:
            later = f". {listed(data.tree.nodes[n].name for n in stage.waiting[:3])} would hurt with this gear, so wait." if stage.waiting else ""
            rows.append(("Points left", f"{stage.free}{later}"))
        if stage.missing >= 0.5:
            rows.append(("Attributes", f"{stage.missing:.0f} points are missing, look for them on rings and the amulet"))
        out += ["", f"### Level {stage.level}: {build.main.skill}", "", "| | |", "|---|---|", *(f"| {a} | {b} |" for a, b in rows if b), "", "```", code, "```"]
        if other:
            out += ["", f"The same with {final.main.skill}:", "", "```", other, "```"]
    last = way.stages[-1].build.nodes
    rest = [data.tree.nodes[n].name for n in sorted(final.nodes - last) if data.tree.nodes[n].kind in ("notable", "keystone")]
    return [*out, "", f"### Level {final.level}: the finished build", "",
            f"{_points(data, final.nodes - last)} are left" + (f", among them {listed(rest)}" if rest else "") + ". The gear is the one at the top of this guide."]


def _ranking(skill: str, ranking) -> list[str]:
    """How the other skills did, if nobody asked for one by name."""
    top, searched = ranking[0].score or 1, [p.skill for p in ranking if p.searched]
    after = (f"Then {listed(searched)} got a search like one by name, and the build above is the result. The others got far less work, so their "
             "numbers are too low, those with the fewest builds most of all. All numbers here are from before that search, "
             "so they can be compared with each other, but not with the build above." if searched else
             "It was stopped before the winner got a search of its own, so all numbers are too low, also those of the build above.")
    out = ["", "## The next best skills", "",
           f"You left the skill open, so {len(ranking)} of them were compared. All got the same short look first, and only the best went on. "
           f"{after} Search for a skill by name to see what it can really do.", "",
           "| Skill | Class | DPS | Effective HP | Score | Builds tried |", "|---|---|---|---|---|---|"]
    rows = ranking[:OTHERS + 1]
    rows = [*rows, *(p for p in ranking if p.skill == skill and p not in rows)]
    return out + [f"| {f'**{p.skill}**' if p.skill == skill else p.skill} | {p.ascendancy} | {short(p.dps)} | {short(p.ehp)} | "
                  f"{p.score / top:.0%} | {p.measured:,} |" for p in rows]


# -- improving a build the player has already -------------------------------------
@dataclass(frozen=True)
class Change:
    """One difference between two builds, in plain words."""

    kind: str                       # as in search.improve.Step
    title: str
    out: tuple[str, ...] = ()       # what goes
    into: tuple[str, ...] = ()      # what comes
    sentences: tuple[str, ...] = ()     # the same for the guide, if the title does not say it all
    details: tuple[str, ...] = ()   # what neither the title nor the two lists say


def listed(names, most: int = 99) -> str:
    names = list(names)
    if len(names) > most:
        names = names[:most - 1] + [f"{len(names) - most + 1} more"]
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def swap(out, into, add="add", drop="take out", most: int = 99) -> str:
    if out and into:
        return f"replace {listed(out, most)} by {listed(into, most)}"
    return f"{add} {listed(into, most)}" if into else f"{drop} {listed(out, most)}"


def changes(data: GameData, old: Build, new: Build) -> list[Change]:
    """Everything that is different. It compares the builds and does not ask what a step
    was meant to do, so nothing the search changed on the side can be missing."""
    found = []
    before, after = dict(old.items), dict(new.items)
    for slot in sorted(before.keys() | after.keys()):
        found += _item_changes(data, slot, "item", before.get(slot), after.get(slot))
    return found + _jewel_changes(data, old, new) + _gem_changes(data, old, new) + _passive_changes(data, old, new)


def _jewel_changes(data: GameData, old: Build, new: Build) -> list[Change]:
    found, before, after = [], dict(old.jewels), dict(new.jewels)
    for node in [n for n in before if before[n] == after.get(n)]:
        del before[node], after[node]
    for node, item in list(before.items()):             # the same jewel in another socket
        there = next((n for n, other in after.items() if other == item and before.get(n) != item), None)
        if there is not None:
            found.append(Change("jewel", f"Move {item_name(data, item)} from the {_socket(data, node, 'jewel')} "
                                f"to the {_socket(data, there, 'one')}"))
            del before[node], after[there]
    for node in sorted(before.keys() | after.keys()):
        found += _item_changes(data, _socket(data, node), "jewel", before.get(node), after.get(node))
    return found


def _item_changes(data: GameData, where: str, kind: str, old: Item | None, new: Item | None) -> list[Change]:
    if old == new:
        return []
    if old and new and bare(old) == bare(new):
        out, into = ((Counter(a.runes) - Counter(b.runes)).elements() for a, b in ((old, new), (new, old)))
        out, into = tuple(out), tuple(into)
        found = [Change("runes", f"{where}: {swap(out, into, 'socket')}", out, into)] if out or into else []
        if old.anoint != new.anoint:
            out, into = ((i.anoint,) if i.anoint else () for i in (old, new))
            found.append(Change("anoint", f"{where}: {swap(out, into, 'anoint', 'without the anoint')}", out, into))
        return found or [Change("runes", f"{where}: the same runes in another order")]
    out, into = (tuple(_plain_lines(data, i)) if i else () for i in (old, new))
    wear, drop = ("put in", "take out") if kind == "jewel" else ("wear", "take off")
    if new is None:
        empty = "" if kind == "jewel" else ", nothing takes its place"
        return [Change(kind, f"{where}: {drop} {item_name(data, old)}{empty}", out)]
    name = item_name(data, new)
    if old is None:
        title = f"{where}: {wear} {name}"
    elif item_name(data, old) == name:
        title = f"{where}: other properties on {name}"
    else:
        title = f"{where}: {wear} {name} instead of {item_name(data, old)}"
    properties = [("With " if new.own else "Look for ") + "; ".join(into[1:])] if into[1:] else []
    return [Change(kind, title, out, into, tuple(properties))]


def _plain_lines(data: GameData, item: Item) -> list[str]:
    head, lines = item_text(data, item)
    return [head.replace("*", ""), *lines]


def _socket(data: GameData, node: int, called: str = "Jewel socket") -> str:
    """Sockets have no names, the nearest notable tells which one it is."""
    called = "jewel socket" if called == "jewel" else called
    seen, queue = {node}, deque([node])
    while queue and node in data.tree.nodes:
        for other in data.tree.links[queue.popleft()]:
            if data.tree.nodes[other].kind in ("notable", "keystone"):
                return f"{called} near {data.tree.nodes[other].name}"
            if other not in seen:
                seen.add(other)
                queue.append(other)
    return called


def _gem_changes(data: GameData, old: Build, new: Build) -> list[Change]:
    found, pairs = [], []
    if old.main.skill == new.main.skill:
        pairs.append((old.main, new.main))
        gone, come = list(old.buffs), list(new.buffs)
    else:
        gone, come = list(old.groups), list(new.groups)
    for same in (lambda a, b: a == b, lambda a, b: a.skill == b.skill):
        for group in list(come):
            match = next((g for g in gone if same(g, group)), None)
            if match:
                gone.remove(match)
                come.remove(group)
                pairs.append((match, group))
    for a, b in pairs:
        known = len(found)
        out, into = (tuple((Counter(x.supports) - Counter(y.supports)).elements()) for x, y in ((a, b), (b, a)))
        if out or into:
            full, title = (f"{b.skill}: {swap(out, into, most=most)}" for most in (99, 4))
            found.append(Change("supports", title, out, into, (full,) if full != title else ()))
        for name, x, y in (("level", a.level, b.level), ("quality", a.quality, b.quality), ("number", a.count, b.count),
                           ("counted part", _part(data, a), _part(data, b)), ("monster", a.monster, b.monster)):
            if x != y and name == "number":
                found.append(Change("minions", f"{b.skill}: {y} instead of {x}", (_army(a),), (_army(b),)))
            elif x != y:
                found.append(Change("gem", f"{b.skill}: {name} {y or 'none'} instead of {x or 'none'}",
                                    (f"{name} {x}",), (f"{name} {y}",)))
        if len(found) == known and a != b:
            found.append(Change("gem", f"{b.skill}: the group of gems is set up in another way"))
    out, into = (tuple(_army(g) + (f" with {listed(g.supports)}" if g.supports else "") for g in groups if g.role == "minion")
                 for groups in (gone, come))
    if out or into:
        found.append(Change("minions", f"Minions: {swap(out, into)}", out, into))
    gone, come = ([g for g in groups if g.role != "minion"] for groups in (gone, come))
    if gone or come:
        out, into = (tuple(g.skill + (f" with {listed(g.supports)}" if g.supports else "") for g in groups)
                     for groups in (gone, come))
        title = f"use {listed(into)} instead of {listed(out)}" if out and into else swap(out, into, "use", "stop using")
        found.append(Change("buffs", f"Buffs: {title}", out, into))
    return found


def _army(group) -> str:
    return f"{group.count} x {group.skill}"


def _part(data: GameData, group) -> str:
    parts = data.skills[group.skill].parts if group.skill in data.skills else ()
    return (parts[group.part - 1] if 0 < group.part <= len(parts) else "") or str(group.part)


def _passive_changes(data: GameData, old: Build, new: Build) -> list[Change]:
    found, nodes = [], data.tree.nodes
    chosen = {}                                   # node -> (choice before, choice now)
    for kind in ("options", "attributes"):
        a, b = dict(getattr(old, kind)), dict(getattr(new, kind))
        chosen |= {n: (a.get(n, ""), b.get(n, "")) for n in a.keys() | b.keys()}
    for ascended, what in ((False, "Passives"), (True, "Ascendancy")):
        def here(some):
            return sorted(n for n in some if bool(n in nodes and nodes[n].ascendancy) == ascended)

        gone, come = here(old.nodes - new.nodes), here(new.nodes - old.nodes)
        big_out, small_out = _passive_names(data, gone, {n: c[0] for n, c in chosen.items()})
        big_into, small_into = _passive_names(data, come, {n: c[1] for n, c in chosen.items()})
        out, into = big_out + small_out, big_into + small_into
        fresh = Counter(chosen[n][1] for n in come if n in chosen and nodes[n].kind == "attribute")
        switched = Counter((nodes[n].name if n in nodes and nodes[n].kind != "attribute" else "", *chosen[n])
                           for n in here(chosen) if n in old.nodes & new.nodes and chosen[n][0] != chosen[n][1])
        turns = [f"Choose {b or 'nothing'} instead of {a or 'nothing'} on "
                 + (name or f"{count} attribute passive{'s' * (count != 1)}")
                 for (name, a, b), count in sorted(switched.items())]
        if not (gone or come or turns):
            continue
        sentences = [f"{verb} {_points(data, some, 'ascendancy ' * ascended)}: {listed(names)}"
                     for verb, some, names in (("Take back", gone, out), ("Spend", come, into)) if some]
        details = []
        if fresh:
            details.append("On the new attribute passives choose "
                           + listed(f"{count} x {choice}" for choice, count in sorted(fresh.items()) if choice))
        if not (gone or come):
            title = turns[0]
        elif big_into and big_out and len(big_into) < 3 and len(big_out) < 3:
            title = f"take {listed(big_into)} instead of {listed(big_out)}"
        elif come and gone and (big_into or not big_out):
            put, to = ("put", "into") if _cost(data, come) > _cost(data, gone) else ("move", "to")
            title = f"{put} {_points(data, come)} {to} {listed(big_into or small_into, 4)}"
        elif come and gone:
            title = f"give back {listed(big_out, 4)} for {listed(small_into)}"
        else:
            title = f"{'take' if come else 'give back'} {listed(big_into or big_out or small_into or small_out, 4)}"
        found.append(Change("ascendancy" if ascended else "tree", f"{what}: {title[0].lower()}{title[1:]}", tuple(out),
                            tuple(into), tuple(sentences), (*details, *(turns if gone or come else turns[1:]))))
    return found


def _passive_names(data: GameData, some, choices) -> tuple[list[str], list[str]]:
    """The ones worth a headline, and a count of the others."""
    known = [data.tree.nodes[n] for n in some if n in data.tree.nodes]
    names = [n.name + (f" ({data.answers.get(choices[n.id], choices[n.id])})" if choices.get(n.id) else "")
             for n in known if n.kind in ("notable", "keystone") or n.options and n.kind != "attribute"]
    sockets = sum(n.kind == "socket" for n in known)
    small = len(some) - len(names) - sockets
    return names, [f"{count} {what}{'s' * (count != 1)}" if count > 1 or what != "jewel socket" else "a jewel socket"
                   for count, what in ((sockets, "jewel socket"), (small, "small passive")) if count]


def _cost(data: GameData, some) -> int:
    return data.tree.cost(n for n in some if n in data.tree.nodes)


def _points(data: GameData, some, kind: str = "") -> str:
    count = _cost(data, some)
    return f"{count} {kind}point{'s' * (count != 1)}"


@dataclass(frozen=True)
class Told:
    """One step in words."""

    title: str                      # one short line
    lines: tuple[str, ...]          # everything else, for the guide
    details: tuple[str, ...]        # the same without what the two lists already say, for the page
    out: tuple[str, ...]
    into: tuple[str, ...]


LONG = 120                          # letters of a title
TREE = ("tree", "ascendancy")


def tell(data: GameData, step, more=()) -> Told:
    """The title names what the step is about. Jewels that only come along with passives
    and the like follow below, so that nothing is missing. ``more`` is added to that."""
    found = changes(data, step.before.build, step.after.build)
    found.sort(key=lambda c: (c.kind != step.kind, not c.title.startswith(f"{step.where}:")))
    first, *others = found or [Change(step.kind, f"{step.kind} {step.where}".strip())]
    if first.kind in TREE and not _named(data, step):       # a socket is taken for the jewel in it
        jewel = next((c for c in others if c.kind == "jewel" and c.into), None)
        if jewel:
            others[others.index(jewel)], first = first, jewel
    title, hidden = first.title, 0
    lines, details = [*first.sentences, *first.details], list(first.details)
    for change in others:
        along = change.kind in ((*TREE, "jewel") if first.kind in (*TREE, "jewel") else ())
        said = not along and len(title) + len(change.title) + 2 <= LONG
        if said:
            title += f"; {change.title}"
        hidden += not said and not along
        if change.sentences and change.kind in (*TREE, "supports"):     # they say all that the title says
            lines += change.sentences
        elif change.sentences or not said:
            lines.append(". ".join([change.title, *change.sentences]))
        if not said and not (change.sentences and change.kind in TREE):
            details.append(change.title)
        lines += change.details
        details += change.details
    if hidden:
        title += f", with {hidden} more change{'s' * (hidden != 1)}"
    every = (first, *others)
    return Told(title, (*lines, *(f"{line}." for line in more)), (*details, *more),
                tuple(line for c in every for line in c.out), tuple(line for c in every for line in c.into))


def _named(data: GameData, step) -> bool:
    """Does the step bring a passive with a name of its own?"""
    new = [data.tree.nodes[n] for n in step.after.build.nodes - step.before.build.nodes if n in data.tree.nodes]
    return bool(_passive_names(data, [n.id for n in new], {})[0])


def unmeasured(data: GameData, evaluate: Evaluator, own: Build, result: Improvement) -> list[tuple[str, ...]]:
    """For every step what it takes away although we cannot tell what that does. Path of Building does
    not count everything: if the player's build measures exactly the same without a passive or
    a unique, it either does nothing or nobody told us, and only the player knows which."""
    kept = {bare(i) for _, i in result.best.build.all_items()}
    places = [*own.items, *own.jewels]
    ideas = []                                          # (step, sentence, the player's build without it)
    for number, step in enumerate(result.steps):
        old, new = step.before.build, step.after.build
        for node in sorted((old.nodes - new.nodes) & own.nodes - result.best.build.nodes):
            info = data.tree.nodes.get(node)
            if info and info.kind in ("notable", "keystone"):
                what = info.name + (f" ({'; '.join(info.stats)})" if info.stats else "")
                ideas.append((number, what, own.with_nodes(own.nodes - {node})))
        gone = {bare(i) for _, i in old.all_items()} - {bare(i) for _, i in new.all_items()} - kept
        for where, item in places:
            if item.own and item.unique and bare(item) in gone:
                without = own.with_item(where, None) if isinstance(where, str) else own.with_jewel(where, None)
                ideas.append((number, f"your {own_name(item)}", without))
    facts, found = evaluate(own).facts, [[] for _ in result.steps]
    for (number, what, _), verdict in zip(ideas, evaluate.many([b for *_, b in ideas])):
        if verdict.facts == facts:
            found[number].append(f"We could not measure {what}. Keep it if you rely on it")
    return [tuple(lines) for lines in found]


def steps_json(data: GameData, result: Improvement, unseen=()) -> list[dict]:
    """For the page. ``unseen`` comes from unmeasured(). Resistances are in percent, null for chaos means immune."""
    def numbers(state):
        facts = state.verdict.facts
        return {"dps": state.verdict.dps, "ehp": state.verdict.ehp, "score": state.score,
                "resists": {**dict(zip(("fire", "cold", "lightning"), facts.resists)),
                            "chaos": None if facts.chaos_immune else facts.chaos_resist}}

    found = []
    for step, more in zip_longest(result.steps, unseen, fillvalue=()):
        told = tell(data, step, more)
        found.append({"kind": step.kind, "where": str(step.where), "title": told.title, "out": list(told.out),
                      "in": list(told.into), "details": list(told.details),
                      "before": numbers(step.before), "after": numbers(step.after)})
    return found


def percent(new: float, old: float) -> str:
    if old <= 0:
        return "the same" if new <= 0 else f"{short(new)} instead of 0"
    share = new / old - 1
    return "the same" if abs(share) < 5e-4 else f"{share:+.1%}" if abs(share) < 0.0995 else f"{share:+.0%}"


def _gain(before, after, goal: Goal) -> list[str]:
    """What a step brings, and what it is for if that is not plain from the numbers. The page says the same."""
    a, b = before.verdict, after.verdict
    lines = [f"DPS {percent(b.dps, a.dps)}, effective HP {percent(b.ehp, a.ehp)}"]
    won, worse = [], []
    for name, x, y, wanted in zip(("fire", "cold", "lightning", "chaos"), _resists(a.facts), _resists(b.facts),
                                  (goal.min_resist,) * 3 + (goal.min_chaos_resist,)):
        change = f"{name} immunity" if y == math.inf else f"{name} resistance from {x:.0f}% to {y:.0f}%"
        if x < wanted and y >= x + 0.5:
            won.append(change)
        elif y < wanted and y <= x - 0.5:
            worse.append(f"no more {name} immunity" if x == math.inf else change)
    x, y = a.facts.missing_attributes, b.facts.missing_attributes
    if abs(x - y) >= 0.5:
        (won if y < x else worse).append(f"missing attributes from {x:.0f} to {y:.0f}")
    lost = [what for what, x, y in (("damage", a.dps, b.dps), ("effective HP", a.ehp, b.ehp)) if y < 0.95 * x]
    same = all(abs(y - x) <= 5e-4 * x for x, y in ((a.dps, b.dps), (a.ehp, b.ehp)))
    solved = [p for p in a.problems if p not in b.problems]
    if lost:
        won += [f"{what} from {short(x)} to {short(y)}"
                for what, x, y in (("effective HP", a.ehp, b.ehp), ("damage", a.dps, b.dps)) if y > 1.05 * x]
        lines.append(f"Costs {listed(lost)}" + (f", but brings {listed(won)}." if won else "."))
    elif won:
        lines.append(f"{'Brings' if same else 'Also brings'} {listed(won)}.")
    if worse:
        lines.append(f"Gets worse: {listed(worse)}.")
    if solved:
        lines.append(f"Repairs this: {'; '.join(solved)}.")
    return lines


def _resists(facts) -> tuple[float, ...]:
    return (*facts.resists, math.inf if facts.chaos_immune else facts.chaos_resist)


def _new_parts(data: GameData, start: Build, build: Build, goal: Goal) -> list[str]:
    if not data.prices_from:
        return []
    parts = costs(data, build, start)
    out = ["", "## What the new parts cost", ""]
    known = [p for _, p in parts if p is not None]
    line = f"Without what you have already: {about(sum(known))}." if known else \
        "None of the new parts has a price of its own."
    return out + [f"{line} Prices: poe.ninja, {data.prices_from}.", *_whole(parts, rares(data, build), goal, "new rare ", "All new parts together"),
                  *_price_list(data, build, parts)]


def match(drift, allowed: float = 0.01) -> str:
    """Says so if our copy of the player's build is not like the original."""
    if not all(math.isfinite(d) and d > 0 for d in drift):
        return "We could not compare our copy of your build with the original, so be careful with the numbers."
    if all(abs(d - 1) <= allowed for d in drift):
        return ""
    return (f"Our copy of your build does not match exactly. Measured the same way it has {drift[0]:.0%} of the DPS "
            f"and {drift[1]:.0%} of the effective HP of the original. The gains are meant for the copy.")


def write_improvement(data: GameData, goal: Goal, result: Improvement, *, notes=(), shown=None,
                      drift=(1.0, 1.0), code: str = "", problems=(), unseen=()) -> str:
    start, best = result.start, result.best
    build, a, b = best.build, start.verdict, best.verdict
    better = bool(result.steps)
    out = [f"# Your {build.main.skill} build{', improved' * better}: {build.ascendancy or 'no ascendancy'} "
           f"({build.character})", "",
           f"Level {build.level}, calculated in Path of Building against {against(goal)}."
           + (" New items have middle rolls and no best-tier affixes, your own keep their real ones." * better), ""]
    if problems:
        out += [f"> **{'Do not use the improved build.' if better else 'Do not trust these numbers.'}** "
                "The rule check found: " + "; ".join(problems), ""]
    if a.problems:
        out += ["> **Your build breaks a rule as it is:** " + "; ".join(a.problems) + ".", ""]
    below = misses(b.facts, b.ehp, goal)
    if below:
        out += [f"> **{'Still below' if misses(a.facts, a.ehp, goal) else 'Below'} our minimum:** "
                + ", ".join(below) + ".", ""]
    if not result.complete:
        out += ["> The search was stopped early, there may be more to gain.", ""]
    if better:
        out += about_packs(b.clear) if b.clear else []
        out += ["| | Before | After | |", "|---|---|---|---|",
                f"| {dps_name(goal)} | {short(a.dps)} | {short(b.dps)} | {percent(b.dps, a.dps)} |",
                *([f"| {name} | {x} | {y} | |" for (name, x), (_, y) in zip(pack_rows(a.clear), pack_rows(b.clear))] if b.clear else []),
                f"| Effective HP | {short(a.ehp)} | {short(b.ehp)} | {percent(b.ehp, a.ehp)} |",
                "| Resistances (fire / cold / lightning / chaos) | "
                f"{resistances(a.facts)} | {resistances(b.facts)} | |",
                "", "## What to change", "",
                "Best first. Each gain comes on top of the steps before it."]
        for number, (step, more) in enumerate(zip_longest(result.steps, unseen, fillvalue=()), 1):
            told = tell(data, step, more)
            out += ["", f"**{number}. {told.title}**", ""]
            out += [f"- {line}" for line in (*_gain(step.before, step.after, goal), *told.lines)]
    else:
        out += about_packs(a.clear) if a.clear else []
        out += ["| | |", "|---|---|", f"| {dps_name(goal)} | {short(a.dps)} |", f"| Effective HP | {short(a.ehp)} |",
                f"| Resistances (fire / cold / lightning / chaos) | {resistances(a.facts)} |",
                "", "## What to change", "",
                "Nothing. We found no change within your budget that makes this build better."
                if result.complete else "Nothing was found before the search was stopped."]
    notes = [" ".join(note.split()) for note in (how_to_charge(build, b.facts), *notes, match(drift)) if note]
    if notes:
        out += ["", "## What you should know", "", *(f"- {note}" for note in notes)]
    if better:
        out += _new_parts(data, start.build, build, goal)
    if code:                        # the page draws the build from it
        out += ["", "## Import code of the improved build", ""] if better else \
            ["", "## Import code for Path of Building 2", "", "This is your build as we measured it.", ""]
        out += ["```", code, "```"]
    out += ["", _why_different(shown or {}, goal)]
    return "\n".join(out) + "\n"


def _why_different(shown: dict[str, float], goal: Goal) -> str:
    dps = next((shown[k] for k in ("FullDPS", "CombinedDPS", "TotalDPS") if shown.get(k, 0) >= 1), 0)
    there = f" ({short(dps)} DPS)" if dps else ""
    return (f"**Why your own Path of Building shows other numbers{there}:** we always calculate against "
            f"{against(goal)}, without conditions that are only there for a while, and take off what a player "
            "cannot reach.")
