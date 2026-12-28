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
