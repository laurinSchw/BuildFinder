"""Prices: read from poe.ninja, kept for a day, and never a reason to crash."""
import json
import os
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from buildfinder import prices
from tests import world


def site(path, **query):
    """A tiny poe.ninja."""
    if path == "economy/leagues":
        return [{"id": "Toy", "name": "Toy"}, {"id": "HC Toy", "name": "HC Toy"}]
    assert query["league"] == "Toy"
    if "stash" in path:
        lines = [{"name": f"Filler {i}", "baseType": "Sash", "primaryValue": 1, "listingCount": 5} for i in range(120)]
        lines += [{"name": "Rich Belt", "baseType": "Runeforged Sash", "primaryValue": 400, "listingCount": 7},
                  {"name": "Rich Belt", "baseType": "Sash", "primaryValue": 300.5, "listingCount": 80}]
        return {"lines": lines if query["type"] == "UniqueAccessories" else []}
    items = {"LineageSupportGems": {"star": ("Lon\u00e9ly Star", 7)},
             "Runes": {"iron": ("Iron", 0.01), "aldur": ("Aldur's Legacy", 200)},
             "Delirium": {"a": ("Concentrated Liquid Fear", 2), "b": ("Ancient Concentrated Liquid Fear", 9),
                          "c": ("Diluted Liquid Ire", 0.5)}}.get(query["type"], {})
    return {"items": [{"id": i, "name": n} for i, (n, _) in items.items()],
            "lines": [{"id": i, "primaryValue": p} for i, (_, p) in items.items()]}


def offline(path, **query):
    raise OSError("no internet")


class Prices(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "cache" / "prices.json"

    def load(self, get):
        with redirect_stdout(StringIO()):
            return prices.load(self.file, get)

    def test_reads_all_kinds(self):
        found = self.load(site)
        self.assertEqual(found.league, "Toy")
        self.assertEqual(found.unique("Rich Belt", "Sash"), 300.5)
        self.assertEqual(found.unique("Rich Belt", "unknown base"), 300.5)
        self.assertEqual((found.listings("Rich Belt", "Sash"), found.listings("Nothing", "Sash")), (80, None))
        self.assertEqual(found.support("Lonely Star"), 7)
        self.assertEqual((found.anoint(("Fear", "Ire", "Fear")), found.anoint(("Fear", "Joy"))), (4.5, None))
        self.assertEqual(found.rune("Iron"), 0.01)
        self.assertIsNone(found.unique("Nothing", "Sash"))

    def test_a_legacy_rune_costs_the_unique_and_aldurs_legacy(self):
        found = self.load(site)
        self.assertEqual(found.rune("Legacy of Rich Belt"), 500.5)
        self.assertIsNone(found.rune("Legacy of Nothing"))

    def test_kept_for_a_day_and_used_longer_without_internet(self):
        self.assertEqual(self.load(offline).date, "")
        first = self.load(site)
        self.assertEqual(self.load(offline), first)
        old = time.time() - 3 * prices.MAX_AGE
        os.utime(self.file, (old, old))
        self.assertEqual(self.load(offline), first)
        self.file.write_text(json.dumps({**json.loads(self.file.read_text()), "format": 1}))
        self.assertEqual(self.load(offline).date, "", "a file of an older version")
        self.assertEqual(self.load(site), first)
        self.file.write_text(json.dumps({**json.loads(self.file.read_text()), "league": "Old"}))
        os.utime(self.file, (old, old))
        self.assertEqual(self.load(site).league, "Toy")

    def age(self, file, days=3):
        old = time.time() - days * prices.MAX_AGE
        os.utime(file, (old, old))

    def test_every_league_has_a_file_of_its_own(self):
        asked = []

        def two(path, **query):
            asked.append(query.get("league", path))
            return site(path, **{**query, "league": "Toy"}) if query else site(path)

        def load(league=""):
            with redirect_stdout(StringIO()):
                return prices.load(self.file, two, league)

        folder = self.file.parent
        self.assertEqual((load("HC Toy").league, load("HC Toy").league), ("HC Toy", "HC Toy"))
        self.assertEqual((set(asked), asked.count("economy/leagues")), ({"economy/leagues", "HC Toy"}, 1), "the second time from the file")
        self.assertEqual(load().league, "Toy")
        asked.clear()
        self.assertEqual([load(name).league for name in ("Toy", "", "HC Toy")], ["Toy", "Toy", "HC Toy"], "chosen by name or not, it is the same file")
        self.assertEqual(asked, [])
        self.assertEqual(sorted(f.name for f in folder.iterdir()), ["leagues.json", "prices HC Toy.json", "prices.json"])
        self.age(self.file)
        load("Toy")
        self.assertIn("Toy", asked)
        self.assertNotIn("HC Toy", asked)
        self.assertEqual(len(list(folder.iterdir())), 3)

    def test_a_new_league_does_not_get_the_file_of_the_old_one(self):
        """Somebody who chose the old league by its name still gets it, and everybody else the new one."""
        self.load(site)
        self.age(self.file)

        def later(path, **query):
            return [{"id": "New"}, {"id": "Toy"}] if path == "economy/leagues" else site(path, **{**query, "league": "Toy"})

        with redirect_stdout(StringIO()):
            self.assertEqual(prices.load(self.file, later, "Toy").league, "Toy")
            self.assertEqual(prices.load(self.file, later).league, "New")
            self.assertEqual(prices.load(self.file, offline, "Toy").league, "Toy")
            over = lambda path, **query: [{"id": "New"}]
            self.age(self.file.with_name("prices Toy.json"))
            self.assertEqual(prices.load(self.file, over, "Toy").league, "Toy", "it is over, its last prices are still there")
            with self.assertRaisesRegex(prices.UnknownLeague, "no league called HC Toy. There are: New"):
                prices.load(self.file, over, "HC Toy")
            self.assertEqual(prices.load(self.file, offline, "HC Toy").date, "", "nobody knows whether it exists")

    def test_the_list_of_leagues_is_kept_for_a_day(self):
        def leagues(get):
            with redirect_stdout(StringIO()):
                return prices.leagues(self.file, get)

        self.assertEqual(leagues(offline), [])
        self.assertEqual(leagues(site), ["Toy", "HC Toy"])
        self.assertEqual(leagues(offline), ["Toy", "HC Toy"])
        self.age(self.file.with_name(prices.LEAGUES))
        for get in (offline, lambda path: {}, lambda path: None):
            self.assertEqual(leagues(get), ["Toy", "HC Toy"])
        self.assertEqual(leagues(lambda path: [{"id": "New"}]), ["New"])

    def test_a_page_that_counts_in_exalted_orbs(self):
        """Seen for a league that hardly anybody plays. Read as divine orbs everything would cost 200 times as much."""
        for core, price in (({"primary": "exalted", "rates": {"divine": 0.005}}, 0.035), ({"primary": "exalted", "rates": {}}, None),
                            ({"primary": "divine", "rates": {"exalted": 200}}, 7)):
            self.file.unlink(missing_ok=True)

            def other(path, core=core, **query):
                page = site(path, **query)
                return {**page, "core": core} if "exchange" in path else page

            found = self.load(other)
            self.assertEqual(found.unique("Rich Belt", "Sash"), 300.5)
            self.assertEqual(found.support("Lonely Star"), price)

    def test_nonsense_from_the_site_changes_nothing(self):
        for answer in ({}, [], [{"id": "Toy"}], {0: {"id": "Toy"}, "lines": [], "items": []}, None):
            self.assertEqual(self.load(lambda path, **query: answer).date, "")
            self.assertFalse(self.file.exists())

    def test_written_into_the_game_data(self):
        data = world.make_data()
        data.recipes["Honed"] = ("Ire", "Ire", "Fear")
        data = prices.apply(data, self.load(site))
        self.assertEqual(data.anoint_prices, {"Honed": 3})
        self.assertEqual((data.uniques["Rich Belt"].price, data.uniques["Rich Belt"].listings), (300.5, 80))
        self.assertIsNone(data.uniques["Frozen Heart"].price)
        self.assertEqual(data.supports["Lonely Star"].price, 7)
        self.assertEqual(data.rune_prices, {"Iron": 0.01})
        self.assertTrue(data.prices_from.startswith("Toy, "))


if __name__ == "__main__":
    unittest.main()
