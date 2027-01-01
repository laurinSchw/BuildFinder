"""What the radius and the projectiles of each skill mean for a pack of monsters.

Path of Building knows numbers, but not shapes: one radius is the circle that an explosion fills, the next one only
says how far a beam looks for a target. Most skills are what they seem to be, the others are listed here. Written down
from the texts of the gems, and estimated where those say nothing."""
from __future__ import annotations

from ..gamedata import GameData
from ..packs import DEPTH, STRAY, Reach

# Parts that never hit the enemy a skill is aimed at, but those around it. They do nothing for a boss.
OTHERS = {"Lightning Arrow": "Beam", "Lightning Spear": "Lightning Bolts", "Ice Shot": "Shards", "Molten Blast": "Shrapnel",
          "Cluster Grenade": "Mini Grenades", "Ember Fusillade": "Explosion"}
BEAMS = {"Lightning Arrow": 4}              # enemies that each arrow shoots at, with a gem of level 20
# The radius says how far something flies or looks for a target. It hits what it touches.
POINT = {"Lightning Arrow", "Lightning Spear", "Electrocuting Arrow", "Eviscerate", "Spiral Volley", "Permafrost Bolts",
         "Incendiary Shot", "Orb of Storms", "Storm Lance", "Shattering Palm"}
# The second radius is that of what goes off, the first one is the range.
SECOND = {"Dark Effigy", "Blade Plunge"}
# Waves, fissures, walls and jets. None: half of their width is the second radius, or the first if there is only one.
LINE = {"Storm Wave": None, "Wind Serpent's Fury": None, "Entangle": None, "Flame Breath": None, "Sunder": None,
        "Earthshatter": None, "Fury of the Mountain": None, "Incinerate": 0.7, "Candlemaker's Incinerate": 0.7, "Earthrend": 0.8,
        "Volcanic Fissure": 1.0, "Flame Wall": 0.75, "Voltaic Barrier": 1.0}
# Path of Building shows no radius for these. Metres without any bonus, from the numbers of the gem.
UNSEEN = {"Flameblast": 6.0, "Rolling Slam": 1.8, "Fungal Terrain": 1.0, "Siege Ballista": 0.5}
LINE_PARTS = {("Glacial Cascade", "Wave"), ("Gathering Storm", "Normal Dash"), ("Gathering Storm", "Perfect Dash")}
# A cone in front of the character, and not all around.
FRONT = {"Wind Blast", "Wave of Frost", "Wing Blast", "Falling Thunder", "Soul Extraction", "Lightning Conduit", "Cross Slash"}
AROUND = {"Cyclone", "Arctic Cyclone", "Whirling Slash", "Whirling Assault"}       # swings all around
# A bolt comes down beside every enemy in the area, so none of them misses.
FOR_EACH = {"Siege Cascade"}


def part_name(data: GameData, name: str, part: int | None) -> str:
    skill = data.skills.get(name)
    return skill.parts[part - 1] if skill and part and part <= len(skill.parts) else ""


def pace_of(raw: dict) -> float:
    """Uses per second as long as the skill is ready."""
    if raw.get("holds"):                        # held until it is charged up, then released
        return 1 / (raw["holds"] + raw["release"])
    pace = raw["speed"]
    hits = raw.get("hitSpeed") or pace          # slower than the use itself: that is one of many ticks of a held skill
    return max(min(pace, hits), raw["pack"]["rate"] if raw.get("pack") and raw["cooldown"] else 0.0)


def reach_of(raw: dict | None, name: str = "", part: str = "", rain: bool = False) -> Reach | None:
    """``raw`` is what reach.lua read for one part of the skill. None: the enemy is a boss."""
    if not raw:
        return None
    first, second, swing = raw["radius"] or UNSEEN.get(name, 0.0) * raw["wider"], raw["radius2"], raw["swing"]
    if rain:                                    # all of the area, rule_rain knows how many bolts each monster gets
        return Reach(max(first, second), shape="each" if name in FOR_EACH else "round")
    if name in LINE or (name, part) in LINE_PARTS:
        return Reach((LINE.get(name) or 0.0) * raw["wider"] or second or first, shape="line")
    strikes = max(0.0, raw["strikes"] - 1)
    if swing and (name in POINT or not first):  # an ordinary strike
        return Reach(swing, shape="round" if name in AROUND else "front", strikes=strikes)
    others = bool(part) and OTHERS.get(name) == part
    shots, later = 1 + STRAY * max(0.0, raw["projectiles"] - 1), raw["chain"] * raw["afterChain"]
    if others and name in BEAMS:                # they are no projectiles, even if the arrow is one
        shots *= BEAMS[name]
    else:
        later += min(raw["pierce"], DEPTH) * raw["afterPierce"] + 2 * STRAY * raw["fork"] * raw["afterFork"]
    radius = 0.0 if name in POINT else second if name in SECOND else first
    return Reach(radius, shots * (1 + later), "front" if name in FRONT else "round", strikes, others)
