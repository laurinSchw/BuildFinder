"""The text of unique items, as Path of Building writes them."""
from __future__ import annotations

import re

HEADER = re.compile(r"(Variant|Version|Selected (Alt )?Variant|Selected Version|Has Alt Variant|"
                    r"Allow Duplicate Variants|Selected Variant Group)\b")


def newest(raw: str) -> int:
    """Number of the game version that counts: Path of Building takes the last one. 0 = there is only one."""
    chosen = re.search(r"^Selected Version: (\d+)", raw, re.M)
    return int(chosen[1]) if chosen else len(re.findall(r"^Version:", raw, re.M))


def _marked(kind: str, line: str) -> set[int]:
    """Versions or variants a line belongs to, empty = all of them."""
    found = re.search(rf"\{{{kind}:([\d,]+)\}}", line)
    return {int(n) for n in found[1].split(",")} if found else set()


def _on(raw: str, number: int) -> str:
    """The text with another base. What that base brings is written with its best roll there, here it gets the middle one."""
    raw = re.sub(r"^Selected Base Variant: \d+", f"Selected Base Variant: {number}", raw, flags=re.M)
    return "\n".join(line.replace("{range:1}", "{range:0.5}") if number in _marked("base", line) else line for line in raw.split("\n"))


def resolved(unique, choices: tuple[str, ...], base: int = 0) -> str:
    """A unique's text with only the chosen properties left in it. ``base`` is the number of a
    Runeforged or Runemastered base, 0 = the ordinary one.

    Some uniques list up to 961 possible properties, and Path of Building needs
    longer to read that than to calculate the whole build.
    """
    raw = unique.raw if unique.raw.startswith("Rarity") else "Rarity: UNIQUE\n" + unique.raw
    raw = _on(raw, base) if base else raw
    if not choices:
        return raw
    wanted = {unique.variants.index(c) + 1 for c in choices}
    if unique.repeats:                     # the unpicked slot gets something of little use
        spare = next(p for p in unique.pool if p not in choices)
        wanted.add(unique.variants.index(spare) + 1)
    current = newest(raw)
    lines, implicits, position = [], 0, None
    for line in raw.split("\n"):
        if HEADER.match(line):
            continue
        if line.startswith("Implicits:"):
            position, implicits = len(lines), int(line.split(":")[1])
            lines.append(line)
            continue
        implicit = position is not None and implicits > 0
        implicits -= implicit
        picked, dated = _marked("variant", line), _marked("version", line)
        if (picked and not wanted & picked) or (dated and current not in dated):
            continue
        lines.append(re.sub(r"\{(variant|version|group):[\d,]+\}", "", line))
        if implicit:
            kept = int(re.match(r"Implicits: (\d+)", lines[position] + " ")[1]) if "kept" in lines[position] else 0
            lines[position] = f"Implicits: {kept + 1} kept"
    if position is not None:
        lines[position] = lines[position].removesuffix(" kept") if "kept" in lines[position] else "Implicits: 0"
    return "\n".join(lines)


def lines(unique, choices: tuple[str, ...], base: int = 0) -> list[str]:
    """What the item says today, without the notes that only Path of Building needs."""
    if not unique.raw:
        return [unique.text, *choices] if unique.text else list(choices)
    text = resolved(unique, choices, base)
    selected = re.search(r"^Selected Variant: (\d+)", text, re.M)
    # Old versions of a unique are variants too ("Pre 0.2.0", "Current"), again the last one counts.
    last = 0 if "{group:" in text else len(re.findall(r"^Variant:", text, re.M))
    keep, version, result = int(selected[1]) if selected else last, newest(text), []
    ground = re.search(r"^Selected Base Variant: (\d+)", text, re.M)       # the plain base or a runeforged one
    kind = int(ground[1]) if ground else 1
    names = {re.sub(r"\{[^}]*\}", "", n) for n in text.partition("\nImplicits:")[0].split("\n") if n.startswith("{base:")}
    for line in text.split("\n")[3:]:
        marks = ((_marked("variant", line), keep), (_marked("version", line), version), (_marked("base", line), kind))
        if any(meant and now and now not in meant for meant, now in marks):
            continue
        line = re.sub(r"\{[^}]*\}", "", line).strip()
        if line and not NOTE.match(line) and line != unique.base and line not in names:
            result.append(f"{line} (not counted)" if line in unique.ignored else line)
    return result


NOTE = re.compile(r"(Variant|Base Variant|Base Type Id|Selected|Has Alt|Allow Dup|Version|League|Source|Implicits|"
                  r"Item Level|Quality|LevelReq|Limited to|Radius|Sockets|Rune|Armour|Evasion|Energy Shield|"
                  r"Charm Slots|Runic Ward|Requires|Unique ID|Upgrade|Spirit)\b[^:+%]*:|"
                  r"Requires\b|(Corrupted|Mirrored)$")
