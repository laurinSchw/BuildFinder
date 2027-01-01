"""Immutable description of a build.

A build is a value. Searching means creating new values, never editing one in
place, so a rejected idea cannot leave anything behind. (In the first version
tried buffs stayed in the build and spoiled every later score.)
"""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field, replace
from functools import cached_property, lru_cache

SLOTS = (
    "Weapon 1", "Weapon 2", "Helmet", "Body Armour", "Gloves", "Boots",
    "Amulet", "Ring 1", "Ring 2", "Belt",
)
# Places that only some have, because a passive opens them. The last ones take a rune and nothing else.
BODY_RUNES = ("Helmet Rune #1", "Body Armour Rune #1", "Body Armour Rune #2", "Gloves Rune #1", "Boots Rune #1")
MORE_SLOTS = ("Ring 3", *BODY_RUNES)
ALL_SLOTS = SLOTS + MORE_SLOTS
MAX_SUPPORTS = 5


@lru_cache(maxsize=200_000)
def _text(part) -> str:
    """repr of a group or an item; the same few are asked for again and again."""
    return repr(part)


@dataclass(frozen=True)
class Group:
    """One active gem with its supports."""

    skill: str
    supports: tuple[str, ...] = ()
    role: str = "main"          # main | source (what the player uses to trigger the main skill) | buff
                                # | minion (counts beside a main skill that summons, too)
                                # | kept (the player's own, never changed or dropped)
    level: int = 20
    quality: int = 20
    count: int = 1              # how many of a reserved minion are out, 0 = as many as the Spirit pays for
    monster: str = ""           # spectre or companion type
    part: int = 1               # damage part of the skill that is counted
    exact: bool = False         # level and quality are what the player has, even above the usual limit
    raw: str = ""               # <Skill> of the player's file. If set, exactly this is loaded and nothing else
    trigger: str = ""           # gem like Cast on Critical that uses the skill instead of the player

    @property
    def room(self) -> int:
        """Supports it can have. A skill takes one of the sockets of the gem that triggers it."""
        return MAX_SUPPORTS - 1 if self.trigger else MAX_SUPPORTS

    @property
    def granted(self) -> bool:
        """Does it come with an item or a passive, not with a gem?"""
        return 'source="' in self.raw.partition(">")[0]

    def with_supports(self, supports) -> "Group":
        return replace(self, supports=tuple(supports))


@dataclass(frozen=True)
class Affix:
    mod: str
    roll: float = 0.5


@dataclass(frozen=True)
class Item:
    base: str
    rarity: str = "RARE"        # NORMAL | RARE | UNIQUE
    unique: str = ""            # name of the unique, rarity UNIQUE only
    affixes: tuple[Affix, ...] = ()
    runes: tuple[str, ...] = ()
    choices: tuple[str, ...] = ()  # chosen variants or notables of a unique
    anoint: str = ""
    raw: str = ""               # the player's own item as text, without its runes and its anoint

    @property
    def title(self) -> str:
        return self.unique or self.base

    @property
    def own(self) -> bool:
        """The player has it already: real rolls, no budget and no affix limits."""
        return bool(self.raw)


@dataclass(frozen=True)
class Build:
    character: str
    ascendancy: str
    level: int
    groups: tuple[Group, ...]
    nodes: frozenset[int] = frozenset()
    attributes: tuple[tuple[int, str], ...] = ()   # choice on "+5 to any attribute" nodes
    options: tuple[tuple[int, str], ...] = ()      # choice on ascendancy option nodes
    items: tuple[tuple[str, Item], ...] = ()
    jewels: tuple[tuple[int, Item], ...] = ()

    # -- reading ---------------------------------------------------------
    @property
    def main(self) -> Group:
        return self.groups[0]

    @property
    def buffs(self) -> tuple[Group, ...]:
        return self.groups[1:]

    @property
    def army(self) -> tuple[str, ...]:
        """The skills whose minions count beside those of the main skill, with @ if an item
        or a passive calls them."""
        return tuple("@" * g.granted + g.skill for g in self.groups if g.role == "minion")

    @property
    def source(self) -> Group | None:
        """What the player really uses, if a gem triggers the main skill."""
        return next((g for g in self.groups if g.role == "source"), None)

    def item(self, slot: str) -> Item | None:
        return dict(self.items).get(slot)

    def all_items(self):
        yield from self.items
        for node, item in self.jewels:
            yield f"Jewel {node}", item

    def runes(self):
        """All runes, those in the body of the character too."""
        for where, item in self.all_items():
            yield from item.runes
            if where in BODY_RUNES:
                yield item.base

    def supports(self):
        for group in self.groups:
            yield from group.supports

    @cached_property
    def key(self) -> str:
        """Same content, same key, in every process and on every run."""
        text = repr((self.character, self.ascendancy, self.level, sorted(self.nodes),
                     self.attributes, self.options)) \
            + "".join(_text(g) for g in self.groups) \
            + "".join(f"{where}{_text(item)}" for where, item in (*self.items, *self.jewels))
        return hashlib.sha256(text.encode()).hexdigest()[:24]

    # -- changing (always returns a new build) ----------------------------
    def with_main(self, group: Group) -> "Build":
        return replace(self, groups=(group,) + self.groups[1:])

    def with_group(self, index: int, group: Group) -> "Build":
        groups = list(self.groups)
        groups[index] = group
        return replace(self, groups=tuple(groups))

    def with_buffs(self, buffs) -> "Build":
        return replace(self, groups=(self.main,) + tuple(buffs))

    def with_nodes(self, nodes) -> "Build":
        nodes = frozenset(nodes)
        return replace(
            self,
            nodes=nodes,
            attributes=tuple(p for p in self.attributes if p[0] in nodes),
            # rewards of the campaign have a choice too, but are no passives of the build
            options=tuple(p for p in self.options if p[0] in nodes or p[0] not in self.nodes),
            jewels=tuple(p for p in self.jewels if p[0] in nodes),
        )

    def with_item(self, slot: str, item: Item | None) -> "Build":
        items = dict(self.items)
        items.pop(slot, None)
        if item is not None:
            items[slot] = item
        return replace(self, items=tuple(sorted(items.items())))

    def with_jewel(self, node: int, item: Item | None) -> "Build":
        jewels = dict(self.jewels)
        jewels.pop(node, None)
        if item is not None:
            jewels[node] = item
        return replace(self, jewels=tuple(sorted(jewels.items())))

    def with_choice(self, kind: str, node: int, value: str | None) -> "Build":
        choices = dict(getattr(self, kind))
        choices.pop(node, None)
        if value is not None:
            choices[node] = value
        return replace(self, **{kind: tuple(sorted(choices.items()))})

    # -- saving ------------------------------------------------------------
    def to_json(self) -> dict:
        data = asdict(self)
        data["nodes"] = sorted(self.nodes)
        return data

    @staticmethod
    def from_json(data: dict) -> "Build":
        def item(d):
            return Item(
                base=d["base"], rarity=d["rarity"], unique=d["unique"],
                affixes=tuple(Affix(**a) for a in d["affixes"]),
                runes=tuple(d["runes"]), choices=tuple(d["choices"]),
                anoint=d["anoint"], raw=d.get("raw", ""),
            )

        return Build(
            character=data["character"], ascendancy=data["ascendancy"],
            level=data["level"],
            groups=tuple(
                Group(**{**g, "supports": tuple(g["supports"])}) for g in data["groups"]
            ),
            nodes=frozenset(data["nodes"]),
            attributes=tuple((int(n), v) for n, v in data["attributes"]),
            options=tuple((int(n), v) for n, v in data["options"]),
            items=tuple((s, item(i)) for s, i in data["items"]),
            jewels=tuple((int(n), item(i)) for n, i in data["jewels"]),
        )


@dataclass(frozen=True)
class Goal:
    """What the search aims for. Equal for every build that is compared."""

    enemy: str = "Pinnacle"       # Pinnacle | Uber | None (maps)
    purpose: str = "boss"         # boss | maps: packs of ordinary monsters, see packs.py. Goes with enemy None
    boss_radius: float = 1.0      # metres, decides how much of a storm hits
    min_resist: int = 75          # what the search aims for
    must_resist: int = -200       # fire, cold and lightning, a build below this is not accepted
    min_chaos_resist: int = 0
    min_ehp: int = 0
    min_life: int = 0
    spirit_debt: float = 0.0      # so much more Spirit than there is was in use before, see improving.py
    curse_debt: int = 0           # the same for curses
    budget: str = "any"           # cheap | medium | high | none, see gamedata.BUDGETS. any = no limits at all
    price: float | None = None    # most divine orbs for one thing, instead of what the budget says
    good: int | None = None       # affixes of a good tier on one rare item, the same
    total: float | None = None    # most divine orbs for everything the player does not have yet, see money.py
    uniques: bool = True
    listed: bool = True           # leave out what hardly anybody sells
    exotic: bool = False          # also Runeforged and Runemastered bases, and affixes from the Genesis tree
    weight: float = 0.5           # how much effective HP counts beside damage, as a power of it
    banned: frozenset[str] = field(default_factory=frozenset)
