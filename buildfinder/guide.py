"""Writes the result as a guide that a player can follow."""
from __future__ import annotations

from . import uniques
from .evaluator import Evaluator
from .gamedata import BUDGETS, GameData
from .model import Build
from .realism import misses
from .search.finder import Result


def short(value: float) -> str:
    for size, letter in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if abs(value) >= size:
            return f"{value / size:.3g}{letter}"
    return f"{value:.0f}"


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


def costs(data: GameData, build: Build) -> list[tuple[str, float | None]]:
    """Everything in a build that has a price of its own."""
    parts = []
    for _, item in build.all_items():
        if item.unique:
            parts.append((item.unique, data.uniques[item.unique].price))
        parts += [(rune, data.rune_prices.get(rune)) for rune in item.runes]
        if item.anoint:
            parts.append((f"Anoint {item.anoint}", data.anoint_prices.get(item.anoint)))
    parts += [(s, data.supports[s].price) for g in build.groups for s in g.supports if data.supports[s].lineage]
    return sorted(parts, key=lambda p: (-(p[1] if p[1] is not None else float("inf")), p[0]))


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
    dear = [(n, p) for n, p in parts if p is None or p >= 0.1]
    if dear:
        out += ["", "| Part | Price |", "|---|---|"]
        out += [f"| {n} | {'unknown' if p is None else divines(p)} |" for n, p in dear]
    if any(data.uniques[i.unique].slots or len(data.uniques[i.unique].choices) > 1
           for _, i in build.all_items() if i.unique):
        out += ["", "The price of a unique with random properties is that of the cheapest one. "
                    "The properties named here can cost more."]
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


def describe_item(data: GameData, item) -> str:
    lines = []
    if item.rarity == "UNIQUE":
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
    return f"{head}. {'; '.join(lines)}" if lines else head


def write(data: GameData, evaluate: Evaluator, result: Result, *, code: str = "",
          problems=(), rows=None, instead=()) -> str:
    build, verdict = result.best.build, result.best.verdict
    facts, goal = verdict.facts, evaluate.goal
    enemy = {"Pinnacle": "a pinnacle boss", "Uber": "an uber boss", "None": "normal monsters"}[goal.enemy]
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
            f"| Resistances (fire / cold / lightning / chaos) | {' / '.join(f'{r:.0f}' for r in facts.resists)}"
            f" / {'immune' if facts.chaos_immune else f'{facts.chaos_resist:.0f}'} |",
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


