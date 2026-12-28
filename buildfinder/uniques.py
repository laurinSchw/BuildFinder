"""The text of unique items, as Path of Building writes them."""
from __future__ import annotations

import re

HEADER = re.compile(r"(Variant|Version|Selected (Alt )?Variant|Selected Version|Has Alt Variant|"
                    r"Allow Duplicate Variants|Selected Variant Group)\b")


def resolved(unique, choices: tuple[str, ...]) -> str:
    """A unique's text with only the chosen properties left in it.

    Some uniques list up to 961 possible properties, and Path of Building needs
    longer to read that than to calculate the whole build.
    """
    raw = unique.raw if unique.raw.startswith("Rarity") else "Rarity: UNIQUE\n" + unique.raw
    if not choices:
        return raw
    wanted = {unique.variants.index(c) + 1 for c in choices}
    if unique.repeats:                     # the unpicked slot gets something of little use
        spare = next(p for p in unique.pool if p not in choices)
        wanted.add(unique.variants.index(spare) + 1)
    version = re.search(r"^Selected Version: (\d+)", raw, re.M)
    current = int(version[1]) if version else len(re.findall(r"^Version:", raw, re.M))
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
        picked = re.search(r"\{variant:([\d,]+)\}", line)
        dated = re.search(r"\{version:([\d,]+)\}", line)
        if picked and not wanted & {int(n) for n in picked[1].split(",")}:
            continue
        if dated and current not in {int(n) for n in dated[1].split(",")}:
            continue
        lines.append(re.sub(r"\{(variant|version|group):[\d,]+\}", "", line))
        if implicit:
            kept = int(re.match(r"Implicits: (\d+)", lines[position] + " ")[1]) if "kept" in lines[position] else 0
            lines[position] = f"Implicits: {kept + 1} kept"
    if position is not None:
        lines[position] = lines[position].removesuffix(" kept") if "kept" in lines[position] else "Implicits: 0"
    return "\n".join(lines)


def lines(unique, choices: tuple[str, ...]) -> list[str]:
    """What the item says, without the notes that only Path of Building needs."""
    if not unique.raw:
        return [unique.text, *choices] if unique.text else list(choices)
    text = resolved(unique, choices)
    selected = re.search(r"^Selected Variant: (\d+)", text, re.M)
    keep, result = int(selected[1]) if selected else 0, []
    for line in text.split("\n")[3:]:
        variant = re.search(r"\{variant:([\d,]+)\}", line)
        if variant and keep and str(keep) not in variant[1].split(","):
            continue
        line = re.sub(r"\{[^}]*\}", "", line).strip()
        if line and not NOTE.match(line) and line != unique.base and not line.endswith(f" {unique.base}"):
            result.append(f"{line} (not counted)" if line in unique.ignored else line)
    return result


NOTE = re.compile(r"(Variant|Base Variant|Selected|Has Alt|Allow Dup|Version|League|Source|Implicits|Item Level|"
                  r"Quality|LevelReq|Limited to|Radius|Sockets|Rune|Armour|Evasion|Energy Shield|Charm Slots|"
                  r"Runic Ward|Requires|Unique ID|Upgrade|Spirit)\b[^:+%]*(:|$)|Corrupted$")
