"""Turns Path of Building's data into the game data the search works with."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import replace

from ..gamedata import GRIPPED, Base, Forged, GameData, Mod, Plan, Skill, Support, Unique
from ..model import BODY_RUNES
from ..treegraph import Node, TreeGraph

WEAPONS = {"Bow", "Claw", "Crossbow", "Dagger", "Flail", "One Hand Axe", "One Hand Mace", "One Hand Sword",
           "Quarterstaff", "Sceptre", "Spear", "Staff", "Talisman", "Two Hand Axe", "Two Hand Mace",
           "Trap", "Two Hand Sword", "Wand"}
TWO_HANDED = {"Bow", "Crossbow", "Quarterstaff", "Staff", "Talisman", "Trap", "Two Hand Axe", "Two Hand Mace",
              "Two Hand Sword"}
# In the data, but not in the game yet: no uniques, no skills of their own, and none of
# 248,356 characters on poe.ninja has one.
NOT_RELEASED = {"Claw", "Flail", "One Hand Axe", "Two Hand Axe"}
OFFHANDS = {"Buckler", "Crest Shield", "Focus", "Quiver", "Targe", "Tower Shield"}
ARMOUR = {"Helmet", "Body Armour", "Gloves", "Boots"}
JEWELLERY = {"Amulet", "Ring", "Belt"}

# Rewards of the campaign that every finished character has. Same for all builds.
CAMPAIGN = (7855, 9654, 14354, 17386, 22820, 30762, 34570, 46213, 48343, 49123, 49308, 52660, 55625,
            61559, 61963, 64768)
# These have no tier in the data. A beast has to be tamed first, and spectres are on the same page of the gem menu.
LIKE = {"Tamed Companion": "Tame Beast", "Summon Spectre": "Tame Beast"}
# Uncut support gems of each level drop from areas of this level on. The game has no other limit. Those
# without a tier are mostly lineage supports, and nobody finds one during the campaign.
SUPPORTS_FROM = {0: 65, 1: 1, 2: 16, 3: 33, 4: 45, 5: 55}
# Level of the area where each of them is, from Path of Building's list of areas. Nobody below it has the reward.
REWARD_LEVELS = {34570: 2, 46213: 11, 17386: 15, 22820: 21, 49308: 30, 52660: 35, 49123: 37, 14354: 40, 9654: 46, 61963: 46,
                 64768: 46, 7855: 47, 30762: 47, 61559: 47, 48343: 55, 55625: 58}

# Effects a support has in the game but not in Path of Building. With one of
# these the calculated number would be too good, so the support stays out.
DRAWBACK = re.compile(
    r"lose_%|sacrifice_%|_requires_X_glory|required_number|cannot_be_used|unusable|disabled_ms|aiming_delay"
    r"|only_damage|only_detonate|cannot_manually|consumes_X_rage|_per_5_rage_on|endurance_charges_on_use"
    r"|consume_X_|when_cast_interval|spectral_arrows_damage|randomise_lower|explosion_delay|delay_ms|gain_es_cost")
# For these there is a rule in bridge.lua, or the drawback does not matter: life or Rage that every use
# costs, an enemy that regenerates less, arrows that fly slower.
KNOWN_PRICE = {"Rageforged I", "Rageforged II", "Extraction", "Medved's Felling", "Sacrificial Offering",
               "Guatelitzi's Ablation", "Atziri's Impatience", "Acrimony", "Hyrri's Draw"}
ORDER = re.compile(r"when you Command", re.I)     # PoB counts as if orders were given all the time
KILL = re.compile(r"killing blow|on kill|when you kill|you kill|have killed|enemies killed|slain|on death|corpse", re.I)

# What a skill needs before it can be used, read from its description.
SKILL_NEEDS = (
    ("corpse", re.compile(r"\bcorpse", re.I)),
    ("glory", re.compile(r"\bglory\b", re.I)),
    ("combo", re.compile(r"\bcombo\b", re.I)),
    ("charge", re.compile(r"consum\w+ [\w ,]*charges?\b", re.I)),
    ("setup", re.compile(r"\b(frozen|shocked|ignited|heavy stunned|primed for stun|parried|electrocuted|pinned)\b", re.I)),
)
GRANTED = re.compile(r"Grants Skill: (?:Level \S+ )?([^\n]+)")
COMMON = {"Parry", "Raise Shield"}          # every weapon or shield of a kind has these
# Skills of items that need something else first: a minion to give up, a dying enemy, the lances of
# another skill. Of some nobody knows how the time spent on charging them up counts.
NOT_ALONE = {"Abyssal Pact", "Bunkerbuster", "Power Siphon", "Volatile Dead", "Runic Tempering", "Crushing Earth",
             "Galvanic Field", "Shattering Spite"}
# Path of Building says that these come from an item, but characters on poe.ninja have them as a gem without it.
GEMS_AFTER_ALL = {"Shred"}
# Skills that passives of an ascendancy grant and that work on a boss by themselves.
FROM_TREE = {"Explosive Concoction", "Shattering Concoction", "Fulminating Concoction", "Acidic Concoction",
             "Bleeding Concoction", "Summon Infernal Hound", "Wild Protector", "Manifest Weapon"}
NOT_SEARCHABLE = ("Meta", "Trigger", "Triggered", "Totem", "UsedByTotem", "SummonsTotem", "Persistent", "Buff",
                  "Aura", "Minion", "CreatesMinion", "Warcry", "Herald", "Offering", "Banner", "Companion", "Reservation",
                  "HasReservation", "Mark", "AppliesCurse")

# Path of Building calculates the damage parts of a skill one at a time. Only parts that
# hit an enemy standing alone count. The beams of Lightning Arrow or the bolts of Lightning
# Spear fly at other enemies, some parts need a frozen enemy, an infusion or a detonator.
#
# Instead of the first part one of these, whichever is better:
OTHER_PARTS = {
    "Fireball": ("Projectile", "Explosion"), "Stormcaller Arrow": ("Arrow", "Bolt"),
    "Explosive Spear": ("Spear", "Explosion"), "Gas Arrow": ("Arrow", "Gas Cloud"),
    "Sandblast": ("Sand Disk",), "Spearfield": ("Explosion",),
    "Frozen Locus": ("Explosion",), "Conductive Runes": ("Explosion",), "Stampede": ("Slam",),
    "Bonespear Field": ("Explosion",), "Fungal Terrain": ("Explosion",), "Chayula's Grasp": ("Crushing Vacuum",),
    "Firebolt": ("Projectile", "Explosion"), "Blazing Vortex": ("Tornado", "Impact"),
    "Frostflame Nova": ("Volatile Ice",), "Elemental Sundering": ("Lightning", "Fire"), "Snap": ("Lightning", "Fire"),
}
# One use hits the same enemy with all of these. The number is how often, if not every time.
PERFECT = 0.75                              # how often a player gets the timing right, estimated
TOGETHER = {
    "Boneshatter": {"Initial Strike": 1, "Shockwave": 1},
    "Earthquake": {"Aftershock": 1, "Impact": 1},
    "Essence Drain": {"Damage over Time": 1, "Projectile": 1},
    "Frost Darts": {"Projectile": 1, "Ice Chunk": 1},
    "Gas Grenade": {"Gas Cloud": 1, "Primary Grenade": 1},
    "Glacial Cascade": {"Final Burst": 1, "Wave": 1},
    "Poisonburst Arrow": {"Arrow": 1, "Poison Burst": 1},
    "Rapid Assault": {"Final Strike": 1, "Normal Strikes": 1},
    "Rolling Slam": {"Second Slam": 1, "First Slam": 1},
    "Shield Charge": {"Collision": 1, "Area of Effect": 1},
    "Snipe": {"Explosion": PERFECT, "Arrow": 1},
    "Storm Lance": {"Lodged Spear": 1, "Projectile": 1},
    "Supercharged Slam": {"Impact": 1, "Aftershock": 1},
    "Tempest Bell": {"Impact": 1, "Shockwave": 10},     # the bell rings ten times while the player goes on hitting it
    "Tornado Shot": {"Impact": 1, "Tornado": 1},
    "Toxic Growth": {"Explosion": 1, "Pustules": 1},
    "Vine Arrow": {"Vines": 1, "Impact": 1},
    "Volcano": {"Projectiles": 1, "Eruption": 1},
    # from items and passives
    "Acidic Concoction": {"Flask": 1, "Gas Cloud": 1},
    "Coiling Bolts": {"Chaos": 1, "Physical": 1},
    "Soulrend": {"Damage over Time": 1, "Projectile": 1},
    "Phantasmal Arrow": {"Explosion": 1, "Arrow": 1},
    "Perfect Squall": {"Large Squall": PERFECT, "Arrow": 1 - PERFECT},
    "Perfect Draw": {"Perfect Dash": PERFECT, "Dash": 1},
    "Tasalio's Charge": {"Dash": 1, "Implosion": 1, "Explosion": 1},
    "Fangs of Agnar": {"Slam": 1, "Swing": 2, "Crystal": 1},
    "Starborn Onslaught": {"Impact": 1, "Star Fall": 1},
    "Molten Crash": {"Molten Crash": 1, "Fissures": 1},
}
# These follow each other, so many times each in one round.
IN_TURN = {
    "Gathering Storm": {"Perfect Dash": PERFECT, "Normal Dash": 1 - PERFECT},
    "Haemorrhage": {"Normal Strikes": 2, "Final Strike": 1},
    "Ice Strike": {"Normal Strikes": 2, "Third Strike": 1},
    "Perfect Strike": {"Perfect Strike": PERFECT, "Normal Strikes": 1 - PERFECT},
    "Primal Strikes": {"Normal Strikes": 2, "Final Strike": 1},
    "Tempest Flurry": {"Normal Strikes": 2, "Third Strike": 1, "Fourth Strike": 1},
}
# Minions whose number is known, see minionCount in bridge.lua, and their parts that work on a boss.
MINIONS = {
    "Skeletal Sniper": ("Basic Attack", "Gas Arrow"), "Skeletal Reaver": ("Basic Attack",),
    "Skeletal Brute": ("Basic Attack", "Bonebreaker"), "Skeletal Frost Mage": ("Ice Shard",),
    "Skeletal Storm Mage": ("Arc",), "Skeletal Arsonist": ("Fire Bomb",), "Wolf Pack": ("Basic Attack",),
    "Ravenous Swarm": ("Attack",), "Rhoa Mount": ("Basic Attack",),
    "Summon Infernal Hound": ("Basic Attack",), "Wild Protector": ("Maul", "Slam", "Leap Slam"),
    "Manifest Weapon": ("Basic Attack",),
}
# These take a monster that the player has met. Name of the skill -> kind of monster.
MONSTERS = {"Summon Spectre": "spectre", "Tamed Companion": "beast"}
# Does nothing without another skill that prepares it, or Path of Building knows no damage of it.
NEEDS_ANOTHER_SKILL = {"Magnetic Salvo", "Nightmare"}
# Skills somebody uses beside the main skill to make it stronger. What they bring counts
# only for the time they really work, see PARTIAL in bridge.lua.
# Damage skills that are also cast beside another one, see "beside" in bridge.lua.
BESIDE = {"Frost Bomb", "Living Bomb",      # Exposure and a cold infusion, a fire infusion
          "Powered by Verisium",            # infusions of any kind for Runic Ward
          "Armour Breaker",                 # an enemy without armour takes more physical damage
          "Engage",                         # Frenzy Charges after a parry
          "Siphoning Strike"}               # turns the shock of the enemy into a Power Charge
# The explosions of heralds need kills. But the herald is there, and so are its supports.
HELPERS = {"Barrage", "Pain Offering", "Soul Offering", "Charged Staff", "Mana Tempest", "Freezing Mark", "Voltaic Mark", "Infernal Cry", "Herald of Ash", "Herald of Blood",
           "Herald of Ice", "Herald of Plague", "Herald of Thunder"}

# Gems that use a spell when the player does something else. Path of Building calculates how
# often. Cast on Dodge is not here, it would count as if somebody rolled all the time.
TRIGGERS = ("Cast on Critical", "Cast on Elemental Ailment", "Elemental Invocation")
# Blasphemy keeps a curse on everybody nearby. That costs Spirit instead of time and mana.
CURSE_AURA = "Blasphemy"
# The same with a totem that uses the skill. Spell Totem and Ancestral Warrior Totem need three
# charges for every totem. The player makes them with another skill in the meantime.
BY_TOTEM = ("Mortar Cannon", "Spell Totem", "Ancestral Warrior Totem")
NO_TOTEM = ("Meta", "HasUsageCondition", "Cooldown", "Triggered", "Persistent", "UsedByProxy")
TOTEMS = {"Shockwave Totem", "Siege Ballista", "Artillery Ballista", "Dark Effigy"}
# What the player uses meanwhile. Path of Building has to know how often it really hits, so
# nothing that rains, waits, has to be earned or needs an enemy in a special state.
NO_SOURCE = {"Duration", "Trapped", "Grenade", "Channel", "Triggered", "Cooldown"}
NEVER_SOURCE = {"Hailstorm Rounds", "Siege Cascade", "Stormblast Bolts", "Freezing Salvo", "Detonate Living", "Hexblast"}
ALSO_SOURCE = {"Spark", "Ice Nova"}         # their duration does not make them hit more often
MAKES_CHARGES = {"Perfect Strike"}          # good beside a totem, but not to fill a gem with energy

# Versions of Controlled Metamorphosis, from the smallest ring to the largest.
RINGS = ("Very Small Ring", "Small Ring", "Medium-Small Ring", "Medium Ring", "Medium-Large Ring", "Large Ring",
         "Very Large Ring", "Massive Ring")
PLANS = (
    Plan("free"),
    Plan("mana", ("Mind Over Matter", "Eldritch Battery"), ("Archmage",)),
    Plan("chaos inoculation", ("Chaos Inoculation",)),
    Plan("two big weapons", ("Giant's Blood",), weapons=GRIPPED),
    Plan("bow and wand", ("Arcane Archery",), weapons=frozenset({"Bow"})),
    Plan("staff and focus", ("Instruments of Power",), weapons=frozenset({"Staff"})),
    Plan("normal armour", ("Smith's Masterwork", "Tantalum Alloy", "Coal Stoker"), single=True),
    Plan("three rings", ("Unfurled Finger",), single=True),
    Plan("path of the sorceress", ("Path of the Sorceress",), single=True),
    Plan("path of the warrior", ("Path of the Warrior",), single=True),
    Plan("unseen path", ("The Unseen Path",), single=True),
    Plan("traveller's wisdom", ("Traveller's Wisdom",), single=True),
    Plan("talisman and sceptre", ("Lord of the Wilds",), weapons=frozenset({"Talisman"})),
    *(Plan(f"triggered by {gem}", trigger=gem) for gem in TRIGGERS),
    *(Plan(f"used by {gem}", trigger=gem) for gem in BY_TOTEM),
)
GRIP = re.compile(r"wield Two-Handed Axes, Maces and Swords in one hand", re.I)
OPENS = {"+1 Ring Slot": ("Ring 3",), "Can tattoo Runes onto your body": BODY_RUNES}     # what a passive says -> slots
LEAP = "in Very Large Radius of allocated Keystone Passive Skills can be allocated"
MORE_POINTS = re.compile(r"Grants (\d+) Passive Skill Point")
MORE_STARTS = re.compile(r"Can Allocate Passive Skills from the (\w+)'s starting point")
PLAIN_ONLY = "Can only use a Normal Body Armour"
CAPPING = re.compile(r"-(\d+)% to (?:all )?Maximum \w+ Resistance")
PAIR = re.compile(r"You can equip a (?:non-Unique )?(\w+) while wielding a (\w+)")


def rewards_at(level: int) -> tuple[int, ...]:
    """The rewards of the campaign that a character of this level has."""
    return tuple(n for n in CAMPAIGN if REWARD_LEVELS[n] <= level)


def _in_order(raw: dict) -> dict:
    """Path of Building's tables come out in a different order every time."""
    keys = {"bases": lambda b: (b["level"], b["id"]), "skills": lambda s: s["id"], "nodes": lambda n: n["id"],
            "uniques": lambda u: (u["name"], u["base"]), "monsters": lambda m: m["id"], "supports": lambda s: s["name"],
            "runes": lambda r: (r["name"], r["slot"]), "classes": lambda c: c["ascendancy"]}
    return {**raw, "mods": dict(sorted(raw["mods"].items())), "fits": dict(sorted(raw["fits"].items())),
            **{name: sorted(raw[name], key=key) for name, key in keys.items()}}


def game_data(raw: dict) -> GameData:
    raw = _in_order(raw)
    nodes = {}
    for n in raw["nodes"]:
        if n["closed"]:
            continue
        nodes[n["id"]] = Node(n["id"], n["name"], n["kind"], tuple(n["links"]), n["ascendancy"],
                              tuple(n["stats"]), tuple(n["options"]), n["parent"], n["free"], tuple(n["needs"]))
    classes = {c["ascendancy"]: c["class"] for c in raw["classes"]}
    starts = {c["class"]: c["start"] for c in raw["classes"]}
    starts |= {c["ascendancy"]: c["ascendStart"] for c in raw["classes"]}
    worlds = {c["ascendancy"]: nodes[c["ascendStart"]].ascendancy for c in raw["classes"]}

    supports = _supports(raw)
    usable = {n.id for n in nodes.values() if not n.ascendancy and n.kind not in ("socket", "start")}
    bases = _bases(raw)
    bases |= _forged(raw, bases)
    uniques = _uniques(raw, bases)
    skills = _skills(raw, _givers(raw, bases, uniques), _granting(raw))
    # All tiers: a higher one is often better, but some also bring a new drawback.
    fits = {skill: tuple(n for n in names if n in supports) for skill, names in raw["fits"].items()}

    mods, base_mods, born = _mods(raw, bases)
    return GameData(
        tree=TreeGraph(nodes), skills=skills, supports=supports, fits=fits,
        bases={n: b for n, (b, _) in bases.items()} | {r["name"]: Base(r["name"], "Rune", level_req=r["level"]) for r in raw["runes"] if r["body"]}, mods=mods, base_mods=base_mods, born=born,
        uniques=uniques, runes=_runes(raw, bases), classes=classes, starts=starts,
        worlds=worlds, plans=PLANS,
        near={n["name"]: frozenset(n["near"]) & usable for n in raw["nodes"] if n["near"]},
        rings={(n["id"], name): frozenset(ring) & usable for n in raw["nodes"] for name, ring in zip(RINGS, n["rings"])},
        monsters={m["id"]: m["name"] for m in raw["monsters"]},
        answers={o: _answer(n["name"], text) for n in raw["nodes"] if n["ascendancy"] for o, text in zip(n["options"], n["labels"])},
        rewards={n["id"]: dict(zip(n["options"], n["labels"])) for n in raw["nodes"] if n["id"] in CAMPAIGN and n["options"]},
        grip=frozenset(n["id"] for n in raw["nodes"] if GRIP.search("\n".join(n["stats"]))),
        pairs=tuple((frozenset({n["id"]}), found[2], found[1]) for n in raw["nodes"]
                    for found in PAIR.finditer("\n".join(n["stats"]))), rune_limits={r["name"]: (r["limitId"], r["limit"]) for r in raw["runes"] if r["limit"]},
        body_runes=_body_runes(raw), openers={slot: n["id"] for n in raw["nodes"] if not n["closed"] for says, slots in OPENS.items()
                                              if says in "\n".join(n["stats"]) for slot in slots},
        wide={n["id"]: frozenset(k for k in n["wide"] if k in usable and nodes[k].kind != "keystone") for n in raw["nodes"] if n["wide"] and n["id"] in nodes},
        leaping=frozenset(n["id"] for n in raw["nodes"] if LEAP in "\n".join(n["stats"])),
        attribute_openers={o["name"]: o["by"] for n in raw["nodes"] for o in n["opens"]},
        more_points={n["id"]: int(found[1]) for n in raw["nodes"] if (found := MORE_POINTS.search("\n".join(n["stats"])))},
        more_starts={n["id"]: starts[found[1]] for n in raw["nodes"] if (found := MORE_STARTS.search("\n".join(n["stats"]))) and found[1] in starts},
        plain_only=frozenset(n["id"] for n in raw["nodes"] if PLAIN_ONLY in "\n".join(n["stats"])),
        rune_levels={r["name"]: r["level"] for r in raw["runes"]},
        gem_levels=Counter(tuple(s["needs"]) for s in raw["skills"] if "needs" in s).most_common(1)[0][0],       # nearly all gems share one table
        capping={r["name"]: int(found[1]) for r in raw["runes"] if (found := CAPPING.search("\n".join(r["lines"])))},
        anoints=tuple(sorted({n["name"] for n in raw["nodes"] if n["anoint"] and n["kind"] == "notable"
                              and not n["ascendancy"]})),
        recipes={n["name"]: tuple(n["anoint"]) for n in raw["nodes"] if n["anoint"]},
    )


def _answer(name: str, text: str) -> str:
    """A short name for one choice. If it is called like the passive, the skill that comes with it says more."""
    short, _, rest = text.partition(": ")
    if name.startswith(short):
        short = ", ".join(GRANTED.findall(text)) or rest
    return short


def _supports(raw) -> dict[str, Support]:
    result = {}
    for s in raw["supports"]:
        if s["hidden"] or s["name"] in result:
            continue
        needs = []
        if s["name"] not in KNOWN_PRICE and (s["drawback"] or any(DRAWBACK.search(u) for u in s["unmodelled"])):
            needs.append("drawback")
        if KILL.search(s["text"]):
            needs.append("kill")
        if ORDER.search(s["text"]):
            needs.append("orders")
        result[s["name"]] = Support(s["name"], s["family"], s["lineage"], tuple(needs), SUPPORTS_FROM.get(s["tier"], 65), s["tier"],
                                    frozenset(s["conflicts"]))
    return {n: s for n, s in result.items() if not s.needs}


def _givers(raw, bases, uniques) -> dict[str, tuple[tuple[str, ...], str]]:
    """Skill -> the items that grant it, and the slot of most of them."""
    found: dict[str, dict[str, list[str]]] = {}
    items = [(name, base.slot, base.implicit) for name, (base, _) in bases.items() if base.craftable]
    items += [(u["name"], bases[u["base"]][0].slot, "\n".join(u["lines"])) for u in raw["uniques"] if u["name"] in uniques]
    for name, slot, text in items:
        for skill in GRANTED.findall(text):
            if skill not in COMMON:
                found.setdefault(skill, {}).setdefault(slot, []).append(name)
    slots = {"Weapon": "Weapon 1", "Offhand": "Weapon 2", "Ring": "Ring 1"}
    result = {}
    for skill, places in found.items():
        slot = max(places, key=lambda s: (s == "Weapon", len(places[s])))
        result[skill] = tuple(places[slot]), slots.get(slot, slot)
    return result


def _granting(raw) -> dict[str, tuple[tuple[int, str], ...]]:
    """Skill -> the passives that grant it, each with the option that has to be chosen."""
    found: dict[str, list[tuple[int, str]]] = {}
    for n in raw["nodes"]:
        if n["closed"] or n["parent"]:
            continue
        for option, text in zip(n["options"], n["labels"]) if n["options"] else [("", "\n".join(n["stats"]))]:
            for skill in GRANTED.findall(text):
                found.setdefault(skill, []).append((n["id"], option))
    return {skill: tuple(places) for skill, places in found.items()}


def _skills(raw, givers, granting) -> dict[str, Skill]:
    """Ordinary gems, and behind them what items grant. A name means the gem if there is one."""
    result = {}
    raw = {**raw, "skills": [{**s, "fromItem": False} if s["name"] in GEMS_AFTER_ALL else s for s in raw["skills"]]}
    gems = [s for s in raw["skills"] if not s["fromItem"] and not s["fromTree"]]
    granted = [s for s in raw["skills"] if s["fromItem"] and s["name"] in givers and s["name"] not in NOT_ALONE]
    granted += [s for s in raw["skills"] if s["fromTree"] and s["name"] in granting and s["name"] in FROM_TREE]
    for s in [*gems, *granted]:
        types = s["types"]
        if s["name"] in result:
            continue
        damage = types.get("Damage") or types.get("Attack") or types.get("DamageOverTime")
        curse = bool(types.get("AppliesCurse"))
        mark = bool(types.get("Mark"))
        aura = bool(s["spirit"] and (types.get("Buff") or types.get("Persistent")) and not s["minion"]
                    and not types.get("Meta") and not types.get("Herald") and not types.get("Triggered"))
        buff = (aura or curse) and not mark or s["name"] in HELPERS
        shown = s["name"] not in NEEDS_ANOTHER_SKILL and bool(damage) and not buff and not s["minion"] and not any(types.get(t) for t in NOT_SEARCHABLE) \
            or s["name"] in TOTEMS or s["name"] in MINIONS or s["name"] in MONSTERS or bool(s.get("inside"))
        needs = tuple(name for name, pattern in SKILL_NEEDS if pattern.search(s["text"])) if shown else ()
        result[s["name"]] = Skill(
            s["name"], frozenset(s["tags"]), frozenset(set(s["weapons"]) - NOT_RELEASED or (["Trap"] if "Trap" in s["name"].split() and shown else ())), s["spirit"], buff, curse, needs,
            _usable_from(s, raw["skills"]), *(givers.get(s["name"], ((), "")) if s["fromItem"] else ((), "")),
            inside=s.get("inside", ""), granted_at=granting.get(s["name"], ()) if s["fromTree"] or s["fromItem"] else (), shown=shown, parts=tuple(s["parts"]), text=s["text"], minion=s["minion"], **_parts(s),
            helper=s["name"] in HELPERS or s["name"] in BESIDE, beside=s["name"] in BESIDE,
            monsters=tuple((m["id"], part) for m in raw["monsters"] if m.get(MONSTERS.get(s["name"], ""))
                           for part in range(1, len(m["parts"]) + 1)),
            triggers=() if s.get("inside") else _used_by(types, s["weapons"]) if shown else (CURSE_AURA,) if curse and not mark else (), fuels=shown and s["name"] in MAKES_CHARGES,
            charges=s["name"] in ALSO_SOURCE or shown and not needs and not any(types.get(t) for t in NO_SOURCE)
            and s["name"] not in NEVER_SOURCE and s["name"] not in OTHER_PARTS | TOGETHER | IN_TURN)
    return result


def _usable_from(s: dict, skills) -> int:
    """The character level a gem needs, at least 1. 0 = it has no tier, so nobody knows where it comes from."""
    if s["name"] in LIKE:
        s = next((other for other in skills if other["name"] == LIKE[s["name"]]), s)
    return max(s["level"], 1) if s.get("tier") else 0


def _used_by(types: dict, weapons) -> tuple[str, ...]:
    """Gems that can use this skill instead of the player."""
    found = TRIGGERS if types.get("Spell") and types.get("Triggerable") and not types.get("Channel") else ()
    if types.get("Grenade"):
        found += ("Mortar Cannon",)
    if types.get("Totemable") and not any(types.get(t) for t in NO_TOTEM):
        if types.get("Spell"):
            found += ("Spell Totem",)
        elif types.get("Attack") and not types.get("Channel") and any("Mace" in w for w in weapons):
            found += ("Ancestral Warrior Totem",)
    return found


def _parts(s: dict) -> dict:
    """Which damage parts of a skill count, as fields of ``Skill``."""
    number = {label: i for i, label in reversed([*enumerate(s["parts"], 1)])}
    if s["name"] in MINIONS:
        return {"usable": tuple(number[label] for label in MINIONS[s["name"]])}
    if s.get("inside"):                         # each part is another gem that the support sits on
        return {"usable": tuple(range(1, len(s["parts"]) + 1))}
    blend = TOGETHER.get(s["name"]) or IN_TURN.get(s["name"])
    if blend:
        parts = tuple((number[label], times) for label, times in blend.items())
        return {"usable": (parts[0][0],), "blend": parts, "in_turn": s["name"] in IN_TURN}
    return {"usable": tuple(number[label] for label in OTHER_PARTS.get(s["name"], s["parts"][:1])) or (1,)}


BRANCH = "genesis_tree_"                    # tags of rings and belts, for affixes that only the Genesis tree gives
NOT_A_BASE = re.compile(r"Runeforged|Runemastered|^Runefather|^Random|Energy Blade")
ONLY_UNIQUE = {"Ring", "Garment"}


def _variant(b: dict, first: dict, taken) -> str:
    """Name for the second, third ... base that has the same name in the game."""
    special = re.sub(r"^.*?( to|Level \(\S+\)) |\n.*", "", b["implicit"])
    named = f"{b['name']} ({special})"
    return named if b["implicit"] != first["implicit"] and named not in taken else f"{b['name']} (level {b['level']})"


def _bases(raw) -> dict[str, tuple[Base, dict]]:
    """Uniques use the plain name. It belongs to the same base that Path of Building takes for it."""
    result = {}
    worn = {u["base"] for u in raw["uniques"]}      # some bases are hidden because they exist only as a unique
    for b in raw["bases"]:
        kind = b["type"]
        if b["hidden"] and (b["name"] not in worn or b["name"] == "Timeless Jewel") or kind in NOT_RELEASED or NOT_A_BASE.search(b["name"]) or "Demigod" in b["id"] \
                or "demigods" in b["tags"] or re.search(r"Modifiers? allowed|\{variant", b["implicit"]):
            continue
        if kind in WEAPONS:
            slot, weapon, sockets = "Weapon", kind, 2 if kind in TWO_HANDED else 1
        elif kind in OFFHANDS:
            slot, weapon, sockets = "Offhand", kind, 0 if kind == "Quiver" else 1
        elif kind in ARMOUR:
            slot, weapon, sockets = kind, "", 2 if kind == "Body Armour" else 1
        elif kind in JEWELLERY:
            slot, weapon, sockets = kind, "", 0
        elif kind == "Jewel" and b["subType"] in ("", "Radius") and b["name"].replace("Time-Lost ", "") in (
                "Ruby", "Emerald", "Sapphire", "Diamond"):
            slot, weapon, sockets = "Jewel", "", 0
        else:
            continue
        tags = frozenset(t for t in b["tags"] if not t.startswith(BRANCH))
        # every colour of jewel has affixes of its own
        kinship = f"{kind}|{b['subType']}|{b['name'] if kind == 'Jewel' else ''}|{re.sub(r'[0-9.]+', '#', b['implicit'])}"
        name = b["name"] if b["name"] not in result else _variant(b, result[b["name"]][1], result)
        if name in result:
            continue                            # differs in nothing that matters
        base = Base(name, slot, weapon, kind in TWO_HANDED, b["level"], sockets, tags, kinship, b["implicit"],
                    ("not_for_sale" not in b["tags"] or b["subType"] == "Radius" and "Diamond" not in b["name"])
                    and b["name"] not in ONLY_UNIQUE and not b["hidden"]
                    and not (name != b["name"] and "Unique" in b["id"]))
        if name != b["name"]:
            first, info = result[b["name"]]
            result[b["name"]] = replace(first, called=b["name"], type_id=info["id"]), info
            base = replace(base, called=b["name"], type_id=b["id"])
        result[name] = base, b
    return result


WORK = ("Runeforged ", "Runemastered ")


def _forged(raw, bases) -> dict[str, tuple[Base, dict]]:
    """Bases that somebody made out of others with Verisium, for searches that allow what is hard to get.

    Path of Building knows what can become what. Armour, shields and foci can be Runeforged and still get any
    affix. Weapons with that name and everything Runemastered have numbers that only fit a unique, and nearly all
    of them belong to one, so they are offered for uniques alone."""
    result, names = {}, {}
    for b in raw["bases"]:
        before, kind = b["name"].partition(" ")[2], b["type"]
        known = bases.get(b["forgedFrom"]) or bases.get(before)
        if not b["name"].startswith(WORK) or known is None or known[1]["type"] != kind:
            continue
        old, number = known[0], names.get(b["name"], 0) + 1
        names[b["name"]] = number
        for_rares = b["forgedFrom"] in bases and not b["hidden"] and b["name"].startswith(WORK[0]) and kind not in WEAPONS
        name = b["name"] if number == 1 else f"{b['name']} ({number})"
        result[name] = Base(
            name, old.slot, old.weapon, old.two_handed, b["level"], old.sockets, frozenset(t for t in b["tags"] if not t.startswith(BRANCH)),
            f"forged|{number}|{kind}|{b['subType']}|{re.sub(r'[0-9.]+', '#', b['implicit'])}", b["implicit"],
            for_rares and old.craftable, b["name"], b["id"], old.called or old.name), b
    return result


def _forged_versions(u, bases) -> tuple[Forged, ...]:
    """The other bases that the text of a unique lists. They are numbered, the ordinary one is the first."""
    names, ids = {}, dict(re.findall(r"^Base Type Id: (\d+)=(\S+)", u["raw"], re.M))
    for numbers, name in re.findall(r"^\{base:([\d,]+)\}(Rune(?:forged|mastered) .+)$", u["raw"], re.M):
        names |= dict.fromkeys(numbers.split(","), name)
    found = []
    for number, name in sorted(names.items(), key=lambda n: int(n[0])):
        ours = [n for n, (b, info) in bases.items() if b.forged_from and (info["id"] == ids[number] if number in ids else b.called == name)]
        found += [Forged(n, int(number)) for n in ours[:1]]
    return tuple(found)


def _can_roll(mod, tags) -> bool:
    for key, weight in zip(mod["keys"], mod["weights"]):
        if key in tags:
            return weight > 0
    return False


def _mods(raw, bases):
    """All affixes, those of every base, and those that a base only gets on the Genesis tree."""
    mods, base_mods, by_tags, born = {}, {}, {}, {}
    for name, (base, info) in bases.items():
        pool = "Jewel" if base.slot == "Jewel" else "Item"
        key = (pool, base.tags | {"default"})
        if key not in by_tags:
            by_tags[key] = tuple(sorted(i for i, m in raw["mods"].items()
                                        if m["pool"] == pool and _can_roll(m, key[1])))
        base_mods[name] = by_tags[key]
        # Only rings and belts grow there. Other bases can have the tag, because they roll the affixes of rings.
        branches = [t for t in info["tags"] if t.startswith(BRANCH)] if base.slot in ("Ring", "Belt") and base.craftable else ()
        for branch in branches:
            more = (pool, key[1] | {branch})
            if more not in by_tags:
                by_tags[more] = tuple(sorted(i for i, m in raw["mods"].items() if m["pool"] == pool and _can_roll(m, more[1])))
            for mod_id in by_tags[more]:
                if mod_id not in by_tags[key]:
                    born.setdefault(name, {}).setdefault(mod_id, branch.removeprefix(BRANCH))
        for mod_id in (*by_tags[key], *born.get(name, ())):
            if mod_id not in mods:
                m = raw["mods"][mod_id]
                mods[mod_id] = Mod(mod_id, m["group"], m["type"] == "Prefix", m["level"], tuple(m["lines"]),
                                   frozenset(m.get("tags") or ()), _barred(m))
    return mods, base_mods, born


def _barred(mod) -> frozenset[str]:
    """What keeps an affix away: the first key that fits decides, and here it says zero."""
    keys = []
    for key, weight in zip(mod["keys"], mod["weights"]):
        if weight:
            break
        keys.append(key)
    return frozenset(keys)


def _kinds(runes) -> tuple[tuple[str, ...], ...]:
    """Runes that differ in numbers alone are one kind, strongest first."""
    kinds: dict[tuple, list] = {}
    for rune in runes:
        if rune["lines"]:
            shape = tuple(re.sub(r"[\d.]+", "#", line) for line in rune["lines"])
            size = sum(float(x) for line in rune["lines"] for x in re.findall(r"\d+\.?\d*", line))
            kinds.setdefault(shape, []).append((-size, rune["name"]))
    return tuple(sorted(tuple(dict.fromkeys(n for _, n in sorted(k))) for k in kinds.values()))


def _body_runes(raw) -> dict[str, tuple[tuple[str, ...], ...]]:
    """What can be tattooed there."""
    return {slot: _kinds(r for r in raw["runes"] if r["body"] and r["slot"] in (slot.partition(" Rune")[0].lower(), "armour"))
            for slot in BODY_RUNES}


def _runes(raw, bases) -> dict[str, tuple[tuple[str, ...], ...]]:
    """Runes per base."""
    by_slot: dict[str, dict[str, dict]] = {}
    for rune in raw["runes"]:
        by_slot.setdefault(rune["slot"], {})[rune["name"]] = rune
    result, known = {}, {}
    for name, (base, info) in bases.items():
        if not base.sockets:
            continue
        kind = info["type"].lower()
        wide = "armour" if base.slot in ARMOUR or base.weapon in ("Buckler", "Crest Shield", "Targe", "Tower Shield") \
            else "caster" if base.weapon in ("Wand", "Staff", "Focus", "Sceptre") else "weapon"
        slots = (kind, wide)
        if slots not in known:
            known[slots] = _kinds(rune for slot in slots for rune in by_slot.get(slot, {}).values())
        result[name] = known[slots]
    return result


HARMLESS = re.compile(r"cannot be Rerolled|cannot be (Light Stunned|Broken|inflicted on you|damaged by enemies)|Rolls only the minimum or maximum"
                      r"|be a Power Charge Remnant instead|Lose 5 Life when you use a Skill|take Fire Damage instead of Physical"
                      r"|take more Spell Damage instead|cannot bypass your Energy Shield", re.I)
VERSION = re.compile(r"^(Pre |Current|Legacy \(|\d+\.\d)", re.I)
BAD_LINE = re.compile(r"\b(cannot|can't|no longer|lose|losing|less|sacrifice|only|disable|unable|instead|take \d)\b", re.I)


def _uniques(raw, bases) -> dict[str, Unique]:
    result = {}
    for u in raw["uniques"]:
        if u["base"] not in bases or u["name"] in result:
            continue
        if any(BAD_LINE.search(line) and not HARMLESS.search(line) for line in u["unknown"]):
            continue                       # a drawback Path of Building does not see
        variants = u["variants"]
        real = [i + 1 for i, v in enumerate(variants) if not VERSION.search(v) and "Test Variant" not in v
                and "(Pre" not in v]
        if not variants or not real:
            choices = ((),)
        elif u["alts"] or len(real) > 12:
            choices = ()                   # free slots, tuned one by one
        else:
            choices = tuple((variants[i - 1],) for i in real)
        slots = u["alts"] + 1 if real and not choices else 0
        by_group: dict[int, list[str]] = {}
        for numbers, group in re.findall(r"\{variant:([\d,]+)\}\{group:(\d+)\}", u["raw"]):
            for number in numbers.split(","):
                name = variants[int(number) - 1]
                if name not in by_group.setdefault(int(group), []):
                    by_group[int(group)].append(name)
        groups = tuple(tuple(by_group.get(i, ())) for i in range(1, max(by_group, default=0) + 1))
        if groups:
            choices, slots = (), len(groups)
            real = [variants.index(n) + 1 for group in groups for n in group]
        result[u["name"]] = Unique(
            u["name"], u["base"], u["level"], u["limit"] or (1 if bases[u["base"]][0].slot == "Jewel" else 99),
            choices, None, u["grants"][0] if u["grants"] else "", "; ".join(u["lines"][:8]), u["raw"],
            tuple(variants), slots, tuple(variants[i - 1] for i in real) if slots else (), tuple(u["unknown"]),
            "Allow Duplicate Variants: true" in u["raw"], groups, forged=_forged_versions(u, bases))
    return result
