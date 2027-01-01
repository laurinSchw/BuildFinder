"""What unique items, rare supports and runes cost, from poe.ninja's public API.

Prices are in divine orbs. They are fetched at most once a day; without internet
the last ones stay in use, with their date. Every league has its own: the current
softcore one in the file that is asked for, each other one in a file beside it.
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
LEAGUES = "leagues.json"                    # beside the prices
NO_ANSWER = (OSError, ValueError, LookupError, TypeError, AttributeError)       # no internet (URLError is an OSError), or nonsense


class UnknownLeague(ValueError):
    """poe.ninja has no league of that name."""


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


def _in_divines(page: dict) -> float | None:
    """What one of the currency that a page counts in is worth. Where hardly anybody trades that can be
    exalted orbs, and if the page does not say what those are worth, its numbers mean nothing."""
    core = page.get("core") or {}
    return 1.0 if core.get("primary", "divine") == "divine" else core.get("rates", {}).get("divine")


def fetch(get=_get, league: str = "") -> dict:
    """All prices of one league, or of the current softcore league."""
    league = league or _names(get)[0]
    uniques: dict[str, dict[str, list]] = {}
    for kind in ITEMS:
        page = get("economy/stash/current/item/overview", league=league, type=kind)
        worth = _in_divines(page)
        for line in page["lines"] if worth else ():
            by_base = uniques.setdefault(plain(line["name"]), {})
            offer = [float(line["primaryValue"]) * worth, int(line["listingCount"])]
            base = plain(line["baseType"])
            by_base[base] = min(offer, by_base.get(base, offer))
    if len(uniques) < 100:
        raise ValueError(f"poe.ninja sent hardly any prices for {league}")
    found = {}
    for target, kinds in (("supports", SUPPORTS), ("runes", RUNES), ("emotions", EMOTIONS)):
        found[target] = {}
        for kind in kinds:
            page = get("economy/exchange/current/overview", league=league, type=kind)
            names, worth = {item["id"]: item["name"] for item in page["items"]}, _in_divines(page)
            for line in page["lines"] if worth else ():
                found[target][plain(names[line["id"]])] = float(line["primaryValue"]) * worth
    # A recipe says "Despair" for Liquid Despair. The ancient ones are something else.
    found["emotions"] = {name.split("liquid ")[-1]: price for name, price in found["emotions"].items()
                         if "liquid " in name and not name.startswith("ancient ")}
    return {"league": league, "date": time.strftime("%Y-%m-%d"), "uniques": uniques, **found, "format": FORMAT}


def _names(get) -> list[str]:
    """All leagues, the current softcore challenge league first."""
    return [str(league["id"]) for league in get("economy/leagues")]


def _kept(file: Path) -> tuple[dict | None, bool]:
    """What a file says, if it is one of ours, and whether it is from today."""
    try:
        old = json.loads(patient(lambda: file.read_text(encoding="utf-8")))
        if old.get("format") == FORMAT:
            return old, time.time() - file.stat().st_mtime < MAX_AGE
    except (OSError, ValueError, AttributeError):
        pass
    return None, False


def _ask_for_leagues(file: Path, get) -> list[str]:
    names = _names(get)
    if not names:
        raise ValueError("poe.ninja named no league")
    swap_in(file, json.dumps({"leagues": names, "format": FORMAT}))
    return names


def leagues(file: Path, get=_get) -> list[str]:
    """The leagues one can choose from, the current softcore one first. ``file`` is where the prices are."""
    file = file.with_name(LEAGUES)
    old, fresh = _kept(file)
    if not fresh:
        try:
            return _ask_for_leagues(file, get)
        except NO_ANSWER as error:
            print(f"no new list of leagues: {error}")
    return old["leagues"] if old else []


def load(file: Path, get=_get, league: str = "") -> Prices:
    """Prices of today, or the newest ones there are. Without a league those of the current softcore one."""
    own = file.with_name(f"prices {urllib.parse.quote(league, safe=' ')}.json") if league else file
    there = []
    for place in dict.fromkeys((own, file)):            # somebody may choose the current league by its name
        old, fresh = _kept(place)
        if old and league in ("", old.get("league")):
            if fresh:
                return Prices(**old)
            there.append(old)
    newest = Prices(**max(there, key=lambda old: old.get("date", ""))) if there else Prices()
    try:
        names = _ask_for_leagues(file.with_name(LEAGUES), get)
        new = fetch(get, league or names[0]) if not league or league in names else None
    except NO_ANSWER as error:
        print(f"no new prices: {error}")
        return newest
    if new is None:
        if there:                                       # a league that is over
            return newest
        raise UnknownLeague(f"poe.ninja knows no league called {league}. There are: {', '.join(names)}.")
    swap_in(file if new["league"] == names[0] else own, json.dumps(new))
    return Prices(**new)
