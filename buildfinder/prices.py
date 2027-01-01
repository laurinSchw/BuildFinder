"""What unique items, rare supports and runes cost, from poe.ninja's public API.

Prices are in divine orbs. They are fetched at most once a day; without internet
the last ones stay in use, with their date.
"""
from __future__ import annotations

import json
import time
import unicodedata
import urllib.parse
import urllib.request
from dataclasses import dataclass, field, replace
from pathlib import Path

from .files import patient, swap_in
from .gamedata import GameData

SITE = "https://poe.ninja/poe2/api"
ITEMS = ("UniqueAccessories", "UniqueArmours", "UniqueWeapons", "UniqueJewels", "UniqueFlasks", "UniqueCharms")
SUPPORTS = ("LineageSupportGems",)
RUNES = ("Runes", "SoulCores", "Idols", "Verisium")
EMOTIONS = ("Delirium",)
FORMAT = 2                                  # of the file that keeps them
MAX_AGE = 24 * 3600
AGENT = "item-price-reader/1.0"
LEGACY = "legacy of "


def plain(name: str) -> str:
    """Mórrigan's and Morrigan's are the same."""
    text = unicodedata.normalize("NFKD", name.replace("\u2019", "'"))
    return "".join(c for c in text if not unicodedata.combining(c)).casefold().strip()


@dataclass(frozen=True)
class Prices:
    league: str = ""
    date: str = ""                      # day they were fetched, empty = no prices at all
    uniques: dict = field(default_factory=dict)      # name -> {base: [price, how many are for sale]}
    supports: dict = field(default_factory=dict)
    runes: dict = field(default_factory=dict)
    emotions: dict = field(default_factory=dict)
    format: int = FORMAT

    def unique(self, name: str, base: str) -> float | None:
        return self._offer(name, base)[0]

    def exactly(self, name: str, base: str) -> float | None:
        """Only if somebody sells it with this base."""
        return (self.uniques.get(plain(name), {}).get(plain(base)) or [None])[0]

    def listings(self, name: str, base: str) -> int | None:
        return self._offer(name, base)[1]

    def _offer(self, name: str, base: str) -> tuple[float, int] | tuple[None, None]:
        by_base = self.uniques.get(plain(name))
        if not by_base:
            return None, None
        return tuple(by_base.get(plain(base)) or min(by_base.values()))

    def anoint(self, recipe) -> float | None:
        parts = [self.emotions.get(plain(name)) for name in recipe]
        return None if None in parts else sum(parts)

    def support(self, name: str) -> float | None:
        return self.supports.get(plain(name))

    def rune(self, name: str) -> float | None:
        """Nobody sells "Legacy of" runes ready-made. One takes the unique and an Aldur's Legacy."""
        if plain(name).startswith(LEGACY):
            parts = self.rune("Aldur's Legacy"), self.unique(plain(name).removeprefix(LEGACY), "")
            return None if None in parts else sum(parts)
        return self.runes.get(plain(name))


def apply(data: GameData, prices: Prices) -> GameData:
    """Write the prices into the game data."""
    runes = {r for kinds in data.runes.values() for kind in kinds for r in kind}
    return replace(
        data, prices_from=f"{prices.league}, {prices.date}" if prices.date else "",
        uniques={n: replace(u, price=prices.unique(n, u.base), listings=prices.listings(n, u.base),
                            forged=tuple(replace(f, price=prices.exactly(n, data.bases[f.base].called)) for f in u.forged))
                 for n, u in data.uniques.items()},
        anoint_prices={n: p for n, r in data.recipes.items() if (p := prices.anoint(r)) is not None},
        supports={n: replace(s, price=prices.support(n)) for n, s in data.supports.items()},
        rune_prices={r: p for r in sorted(runes) if (p := prices.rune(r)) is not None})


def _get(path: str, **query) -> dict:
    url = f"{SITE}/{path}" + (f"?{urllib.parse.urlencode(query)}" if query else "")
    request = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(request, timeout=20) as reply:
        return json.load(reply)


def fetch(get=_get) -> dict:
    """All prices of the current softcore league."""
    league = get("economy/leagues")[0]["id"]        # the first one is the current challenge league
    uniques: dict[str, dict[str, list]] = {}
    for kind in ITEMS:
        for line in get("economy/stash/current/item/overview", league=league, type=kind)["lines"]:
            by_base = uniques.setdefault(plain(line["name"]), {})
            offer = [float(line["primaryValue"]), int(line["listingCount"])]
            base = plain(line["baseType"])
            by_base[base] = min(offer, by_base.get(base, offer))
    found = {}
    for target, kinds in (("supports", SUPPORTS), ("runes", RUNES), ("emotions", EMOTIONS)):
        found[target] = {}
        for kind in kinds:
            page = get("economy/exchange/current/overview", league=league, type=kind)
            names = {item["id"]: item["name"] for item in page["items"]}
            for line in page["lines"]:
                found[target][plain(names[line["id"]])] = float(line["primaryValue"])
    if len(uniques) < 100:
        raise ValueError("poe.ninja sent hardly any prices")
    # A recipe says "Despair" for Liquid Despair. The ancient ones are something else.
    found["emotions"] = {name.split("liquid ")[-1]: price for name, price in found["emotions"].items()
                         if "liquid " in name and not name.startswith("ancient ")}
    return {"league": league, "date": time.strftime("%Y-%m-%d"), "uniques": uniques, **found, "format": FORMAT}


def load(file: Path, get=_get) -> Prices:
    """Prices of today, or the newest ones there are."""
    old = None
    try:
        old = json.loads(patient(lambda: file.read_text(encoding="utf-8")))
        if old.get("format") != FORMAT:
            old = None
        elif time.time() - file.stat().st_mtime < MAX_AGE:
            return Prices(**old)
    except (OSError, ValueError):
        pass
    try:
        new = fetch(get)
    except (OSError, ValueError, LookupError, TypeError) as error:     # URLError is an OSError
        print(f"no new prices: {error}")
        return Prices(**old) if old else Prices()
    swap_in(file, json.dumps(new))
    return Prices(**new)
