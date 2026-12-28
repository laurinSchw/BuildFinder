"""Writes the result as a guide that a player can follow."""
from __future__ import annotations

import math
import re
from collections import Counter, deque
from dataclasses import dataclass, replace

from . import uniques
from .evaluator import Evaluator
from .gamedata import BUDGETS, GameData
from .model import Build, Goal, Item
from .realism import misses
from .search.finder import Result
from .search.improve import Improvement


ENEMIES = {"Pinnacle": "a pinnacle boss", "Uber": "an uber boss", "None": "normal monsters"}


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


def costs(data: GameData, build: Build, start: Build | None = None) -> list[tuple[str, float | None]]:
    """Everything in a build that has a price of its own and that the player does not have yet.
    ``start`` is what the player has, for a build that was improved."""
    parts, had = [], {bare(i): i for _, i in start.all_items()} if start else {}
    for _, item in build.all_items():
        old = had.get(bare(item), item) if item.own else None
        if item.unique and not old:
            parts.append((item.unique, data.uniques[item.unique].price))
        new = Counter(item.runes) - Counter(old.runes if old else ())
        parts += [(rune, data.rune_prices.get(rune)) for rune in new.elements()]
        if item.anoint and not (old and old.anoint == item.anoint):
            parts.append((f"Anoint {item.anoint}", data.anoint_prices.get(item.anoint)))
    have = {s for g in start.groups for s in g.supports} if start else set()
    parts += [(s, data.supports[s].price) for g in build.groups for s in g.supports
              if s in data.supports and data.supports[s].lineage and s not in have]
    return sorted(parts, key=lambda p: (-(p[1] if p[1] is not None else float("inf")), p[0]))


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


def _budget(data: GameData, build: Build, goal, instead) -> list[str]:
    if not data.prices_from:
        return []
    parts = costs(data, build)
    known = [p for _, p in parts if p is not None]
    budget = BUDGETS.get(goal.budget)
    out = ["", "## What it costs", "",
           (f"No unique, lineage support, rune or anoint costs more than {budget.price:g} divine. " if budget else "")
           + f"Together they cost about {divines(sum(known))}. Rare items are not included, nobody knows their price. "
           f"Prices: poe.ninja, {data.prices_from}."]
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


def bare(item: Item) -> Item:
    """The item without what can be exchanged on it."""
    return replace(item, runes=(), anoint="")


def own_name(item: Item) -> str:
    """The name on the player's own item. Builds can come from strangers, so only
    letters and the like are taken over."""
    lines = [line.strip() for line in item.raw.split("\n") if line.strip()]
    at = next((i for i, line in enumerate(lines) if line.startswith("Rarity:")), -1)
    name = lines[at + 1] if at + 1 < len(lines) else ""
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


def item_text(data: GameData, item) -> tuple[str, list[str]]:
    """What it is called, and its properties. Those of the player's own items the player knows."""
    lines = []
    if item.own:
        name = own_name(item)
        head = f"**{name}** (your own{'' if item.base in name else ' ' + item.base})"
    elif item.rarity == "UNIQUE":
        head = f"**{item.unique}** (unique {item.base})"
        unique = data.uniques[item.unique]
        lines += uniques.lines(unique, item.choices)
        if unique.slots > 1:
            lines.append("one more property is random and not chosen here")
    else:
        base = data.bases[item.base]
        head = base.called or base.name
        if base.type_id:                        # the implicit tells which one of several
            lines += base.implicit.split("\n")
        for affix in item.affixes:
            lines += data.mods[affix.mod].lines
    lines += [f"Rune: {r}" for r in item.runes]
    if item.anoint:
        lines.append(f"Anoint: {item.anoint}")
    return head, lines


def write(data: GameData, evaluate: Evaluator, result: Result, *, code: str = "",
          problems=(), rows=None, instead=()) -> str:
    build, verdict = result.best.build, result.best.verdict
    facts, goal = verdict.facts, evaluate.goal
    enemy = ENEMIES[goal.enemy]
    out = [f"# {build.main.skill}: {build.ascendancy} ({build.character})", "",
           f"Level {build.level}, calculated in Path of Building against {enemy}. "
           "Items have middle rolls and no best-tier affixes."
           + (f" A rare item has at most {BUDGETS[goal.budget].good} of the next best tiers."
              if goal.budget in BUDGETS else ""), ""]
    if problems:
        out += ["> **Do not use this build.** The rule check found: " + "; ".join(problems), ""]
    below = misses(facts, verdict.ehp, goal)
    if below:
        out += ["> **Below our minimum:** " + ", ".join(below) + ".", ""]
    if not result.complete:
        out += ["> The search was stopped early, so this is only the best build so far.", ""]
    out += ["| | |", "|---|---|", f"| DPS | {short(verdict.dps)} |"]
    if verdict.raw_dps > verdict.dps * 1.005:
        out.append(f"| DPS before our corrections | {short(verdict.raw_dps)} |")
    out += [f"| Effective HP | {short(verdict.ehp)} |",
            f"| Life / energy shield / mana | {facts.life:.0f} / {facts.energy_shield:.0f} / {facts.mana:.0f} |",
            f"| Resistances (fire / cold / lightning / chaos) | {resistances(facts)} |",
            f"| Spirit used | {facts.spirit_used:.0f} of {facts.spirit:.0f} |", ""]
    corrections = [c for c in verdict.corrections if c.factor < 0.995]
    if corrections:
        out += ["## What we corrected", "",
                "Path of Building counts these parts higher than a player can reach.", ""]
        for c in sorted(corrections, key=lambda c: c.factor):
            out.append(f"- **{c.target}** counts {c.factor:.0%}: {c.why}")
        out.append("")
    out += ["## Gems", "", f"- **{build.main.skill}:** {', '.join(build.main.supports) or 'no supports'}"]
    for group in build.buffs:
        extra = f" with {', '.join(group.supports)}" if group.supports else ""
        out.append(f"- {group.skill}{extra}")
    nodes = [data.tree.nodes[n] for n in sorted(build.nodes)]
    options = dict(build.options)
    ascended = [n.name + (f" ({options[n.id]})" if n.id in options else "")
                for n in nodes if n.ascendancy and n.kind == "notable"]
    out += ["", "## Passives", "", f"- **Ascendancy:** {', '.join(ascended) or 'none'}"]
    left = [total - data.tree.cost(part) for total, part in zip(data.points(build.level), data.split(build))]
    for count, name in zip(left, ("passive", "ascendancy")):
        if count > 0:
            out.append(f"- {count} {name} points are free. Path of Building sees no gain in the rest, "
                       "so take what you like.")
    for title, kind in (("Keystones", "keystone"), ("Notables", "notable")):
        names = sorted(n.name for n in nodes if n.kind == kind and not n.ascendancy)
        if names:
            out.append(f"- **{title}:** {', '.join(names)}")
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
    if len(result.finals) > 1:
        top = result.best.score or 1
        out += ["", "## Other finished builds", "", "| Class / starting plan | DPS | EHP | Score |", "|---|---|---|---|"]
        out += [f"| {a.name} | {short(a.state.verdict.dps)} | {short(a.state.verdict.ehp)} | "
                f"{a.state.score / top:.0%} |" for a in result.finals]
    if result.first_look:
        out += ["", "## First look at every class", "", "| Ascendancy | Plan | DPS | EHP |", "|---|---|---|---|"]
        out += [f"| {a} | {p} | {short(d)} | {short(e)} |" for a, p, d, e, _ in result.first_look]
    return "\n".join(out) + "\n"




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


def swap(out, into, add="add", drop="take out") -> str:
    if out and into:
        return f"replace {listed(out)} by {listed(into)}"
    return f"{add} {listed(into)}" if into else f"{drop} {listed(out)}"


def changes(data: GameData, old: Build, new: Build) -> list[Change]:
    """Everything that is different. It compares the builds and does not ask what a step
    was meant to do, so nothing the search changed on the side can be missing."""
    found = []
    before, after = dict(old.items), dict(new.items)
    for slot in sorted(before.keys() | after.keys()):
        found += _item_changes(data, slot, "item", before.get(slot), after.get(slot))
    before, after = dict(old.jewels), dict(new.jewels)
    for node in sorted(before.keys() | after.keys()):
        found += _item_changes(data, _socket(data, node), "jewel", before.get(node), after.get(node))
    return found + _gem_changes(data, old, new) + _passive_changes(data, old, new)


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
        return [Change(kind, f"{where}: {drop} {item_name(data, old)}, nothing takes its place", out)]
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


def _socket(data: GameData, node: int) -> str:
    """Sockets have no names, the nearest notable tells which one it is."""
    seen, queue = {node}, deque([node])
    while queue and node in data.tree.nodes:
        for other in data.tree.links[queue.popleft()]:
            if data.tree.nodes[other].kind in ("notable", "keystone"):
                return f"Jewel socket near {data.tree.nodes[other].name}"
            if other not in seen:
                seen.add(other)
                queue.append(other)
    return "Jewel socket"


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
            found.append(Change("supports", f"{b.skill}: {swap(out, into)}", out, into))
        for name, x, y in (("level", a.level, b.level), ("quality", a.quality, b.quality), ("number", a.count, b.count),
                           ("counted part", _part(data, a), _part(data, b)), ("monster", a.monster, b.monster)):
            if x != y:
                found.append(Change("gem", f"{b.skill}: {name} {y or 'none'} instead of {x or 'none'}",
                                    (f"{name} {x}",), (f"{name} {y}",)))
        if len(found) == known and a != b:
            found.append(Change("gem", f"{b.skill}: the group of gems is set up in another way"))
    if gone or come:
        out, into = (tuple(g.skill + (f" with {listed(g.supports)}" if g.supports else "") for g in groups)
                     for groups in (gone, come))
        title = f"use {listed(into)} instead of {listed(out)}" if out and into else swap(out, into, "use", "stop using")
        found.append(Change("buffs", f"Buffs: {title}", out, into))
    return found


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
        out, names_out = _passive_names(data, gone, {n: c[0] for n, c in chosen.items()})
        into, names_into = _passive_names(data, come, {n: c[1] for n, c in chosen.items()})
        fresh = Counter(chosen[n][1] for n in come if n in chosen and nodes[n].kind == "attribute")
        switched = Counter((nodes[n].name if n in nodes and nodes[n].kind != "attribute" else "", *chosen[n])
                           for n in here(chosen) if n in old.nodes & new.nodes and chosen[n][0] != chosen[n][1])
        turns = [f"Choose {b or 'nothing'} instead of {a or 'nothing'} on "
                 + (name or f"{count} attribute passive{'s' * (count != 1)}")
                 for (name, a, b), count in sorted(switched.items())]
        if not (gone or come or turns):
            continue
        sentences = [f"{verb} {_points(data, some, ascended)}: {listed(names)}"
                     for verb, some, names in (("Take back", gone, out), ("Spend", come, into)) if some]
        details = []
        if fresh:
            details.append("On the new attribute passives choose "
                           + listed(f"{count} x {choice}" for choice, count in sorted(fresh.items()) if choice))
        title = turns[0] if not (gone or come) else \
            f"take {listed(names_into, 4)}" + (f" instead of {listed(names_out, 4)}" if gone else "") if come else \
            f"give back {listed(names_out, 4)}"
        found.append(Change("ascendancy" if ascended else "tree", f"{what}: {title[0].lower()}{title[1:]}", tuple(out),
                            tuple(into), tuple(sentences), (*details, *(turns if gone or come else turns[1:]))))
    return found


def _passive_names(data: GameData, some, choices) -> tuple[list[str], list[str]]:
    """All of them, and only the ones worth a headline."""
    known = [data.tree.nodes[n] for n in some if n in data.tree.nodes]
    names = [n.name + (f" ({choices[n.id]})" if choices.get(n.id) else "")
             for n in known if n.kind in ("notable", "keystone") or n.options and n.kind != "attribute"]
    names += ["a jewel socket" for n in known if n.kind == "socket"]
    small = len(some) - len(names)
    rest = [f"{small} small passive{'s' * (small != 1)}"] if small else []
    return names + rest, names or rest


def _points(data: GameData, some, ascended: bool) -> str:
    count = data.tree.cost(n for n in some if n in data.tree.nodes)
    return f"{count} {'ascendancy ' if ascended else ''}point{'s' * (count != 1)}"


def title(data: GameData, step) -> str:
    """A whole step in one plain line."""
    return "; ".join(c.title for c in step_changes(data, step)) or f"{step.kind} {step.where}".strip()


def step_changes(data: GameData, step) -> list[Change]:
    """What the step is about comes first, then what had to change with it."""
    return sorted(changes(data, step.before.build, step.after.build), key=lambda c: c.kind != step.kind)


def steps_json(data: GameData, result: Improvement) -> list[dict]:
    """For the page. Resistances are in percent, null for chaos means immune."""
    def numbers(state):
        facts = state.verdict.facts
        return {"dps": state.verdict.dps, "ehp": state.verdict.ehp, "score": state.score,
                "resists": {**dict(zip(("fire", "cold", "lightning"), facts.resists)),
                            "chaos": None if facts.chaos_immune else facts.chaos_resist}}

    found = []
    for step in result.steps:
        parts = step_changes(data, step)
        found.append({"kind": step.kind, "where": str(step.where), "title": title(data, step),
                      "out": [line for c in parts for line in c.out], "in": [line for c in parts for line in c.into],
                      "details": [line for c in parts for line in c.details],
                      "before": numbers(step.before), "after": numbers(step.after)})
    return found


def percent(new: float, old: float) -> str:
    if old <= 0:
        return "the same" if new <= 0 else f"{short(new)} instead of 0"
    share = new / old - 1
    return "the same" if abs(share) < 5e-4 else f"{share:+.1%}" if abs(share) < 0.0995 else f"{share:+.0%}"


def _gain(before, after, goal: Goal) -> str:
    """What a step brings. Some only repair resistances or attributes, that has to be said too."""
    a, b = before.verdict, after.verdict
    parts = [f"DPS {percent(b.dps, a.dps)}", f"effective HP {percent(b.ehp, a.ehp)}"]
    kinds = zip(("fire", "cold", "lightning", "chaos"), (*a.facts.resists, a.facts.chaos_resist),
                (*b.facts.resists, b.facts.chaos_resist), (goal.min_resist,) * 3 + (goal.min_chaos_resist,))
    parts += [f"{name} resistance {y:.0f}% instead of {x:.0f}%" for name, x, y, wanted in kinds
              if min(x, y) < wanted and abs(x - y) >= 0.5]
    if abs(a.facts.missing_attributes - b.facts.missing_attributes) >= 0.5:
        parts.append(f"missing attributes {b.facts.missing_attributes:.0f} instead of {a.facts.missing_attributes:.0f}")
    return ", ".join(parts)


def _new_parts(data: GameData, start: Build, build: Build, goal: Goal) -> list[str]:
    if not data.prices_from:
        return []
    parts = costs(data, build, start)
    had = {bare(i) for _, i in start.all_items()}
    rare = sum(1 for _, i in build.all_items() if not i.own and not i.unique and bare(i) not in had)
    out = ["", "## What the new parts cost", ""]
    known = [p for _, p in parts if p is not None]
    line = f"Without what you have already: about {divines(sum(known))}." if known else \
        "None of the new parts has a price of its own."
    if rare:
        line += f" {rare} new rare item{'s are' if rare > 1 else ' is'} not included, nobody knows the price."
    return out + [f"{line} Prices: poe.ninja, {data.prices_from}."] + _price_list(data, build, parts)


def match(drift, allowed: float = 0.01) -> str:
    """Says so if our copy of the player's build is not like the original."""
    if not all(math.isfinite(d) and d > 0 for d in drift):
        return "We could not compare our copy of your build with the original, so be careful with the numbers."
    if all(abs(d - 1) <= allowed for d in drift):
        return ""
    return (f"Our copy of your build does not match exactly. Measured the same way it has {drift[0]:.0%} of the DPS "
            f"and {drift[1]:.0%} of the effective HP of the original. The gains are meant for the copy.")


def write_improvement(data: GameData, goal: Goal, result: Improvement, *, notes=(), shown=None,
                      drift=(1.0, 1.0), code: str = "", problems=()) -> str:
    start, best = result.start, result.best
    build, a, b = best.build, start.verdict, best.verdict
    better = bool(result.steps)
    out = [f"# Your {build.main.skill} build{', improved' * better}: {build.ascendancy or 'no ascendancy'} "
           f"({build.character})", "",
           f"Level {build.level}, calculated in Path of Building against {ENEMIES[goal.enemy]}."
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
        out += ["| | Before | After | |", "|---|---|---|---|",
                f"| DPS | {short(a.dps)} | {short(b.dps)} | {percent(b.dps, a.dps)} |",
                f"| Effective HP | {short(a.ehp)} | {short(b.ehp)} | {percent(b.ehp, a.ehp)} |",
                "| Resistances (fire / cold / lightning / chaos) | "
                f"{resistances(a.facts)} | {resistances(b.facts)} | |",
                "", "## What to change", "",
                "Best first. Each gain comes on top of the steps before it."]
        for number, step in enumerate(result.steps, 1):
            out += ["", f"**{number}. {title(data, step)}**", "", f"- {_gain(step.before, step.after, goal)}"]
            out += [f"- {line}" for c in step_changes(data, step) for line in (*c.sentences, *c.details)]
    else:
        out += ["| | |", "|---|---|", f"| DPS | {short(a.dps)} |", f"| Effective HP | {short(a.ehp)} |",
                f"| Resistances (fire / cold / lightning / chaos) | {resistances(a.facts)} |",
                "", "## What to change", "",
                "Nothing. We found no change within your budget that makes this build better."
                if result.complete else "Nothing was found before the search was stopped."]
    notes = [" ".join(note.split()) for note in (*notes, match(drift)) if note]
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
    dps = next((shown[k] for k in ("FullDPS", "CombinedDPS", "TotalDPS") if shown.get(k)), 0)
    there = f" ({short(dps)} DPS)" if dps else ""
    return (f"**Why your own Path of Building shows other numbers{there}:** we always calculate against "
            f"{ENEMIES[goal.enemy]}, without conditions that are only there for a while, and take off what a player "
            "cannot reach.")
