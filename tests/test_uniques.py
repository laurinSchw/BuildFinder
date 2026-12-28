"""What a guide says about a unique item: only what it has in the game of today."""
import unittest

from buildfinder import uniques
from buildfinder.gamedata import Unique

BELT = """Rarity: UNIQUE
Wide Loop
Sash
Version: Pre 0.2.0
Version: Pre 1.0.0
Version: Current
Base Variant: Regular Base
Base Variant: Runeforged
Base Type Id: 2=Metadata/Items/Sash2
Selected Base Variant: 1
{base:1}{version:1}Old Sash
{base:1}{version:2,3}Sash
{base:2}Runeforged Sash
Energy Shield: 34
LevelReq: 50
Implicits: 3
{version:1,2}{tags:charm}Has 1 Charm Slot
{version:3}{tags:charm}Has (1-2) Charm Slot
{base:2}5% increased Movement Speed
Energy Shield Recharge starts when you use a Mana Flask
{version:2,3}(20-30)% increased bonuses gained from left Equipped Ring
{version:1}(40-80)% increased bonuses gained from Equipped Rings
Reflects opposite Sash
Corrupted"""
TODAY = ["Has (1-2) Charm Slot", "Energy Shield Recharge starts when you use a Mana Flask",
         "(20-30)% increased bonuses gained from left Equipped Ring", "Reflects opposite Sash"]


class Text(unittest.TestCase):
    def lines(self, raw, choices=(), **more):
        return uniques.lines(Unique("Wide Loop", "Sash", raw=raw, **more), choices)

    def test_only_the_current_version_counts(self):
        self.assertEqual(self.lines(BELT), TODAY)
        old = self.lines(BELT.replace("Base Type Id", "Selected Version: 1\nBase Type Id"))
        self.assertIn("Has 1 Charm Slot", old)
        self.assertNotIn(TODAY[0], old)

    def test_old_versions_can_be_variants(self):
        raw = "Rarity: UNIQUE\nWide Loop\nSash\nVariant: Pre 0.4.0\nVariant: Current\n" \
              "{variant:1}+4 to Life\n{variant:2}+6 to Life\n+1 to Mana"
        self.assertEqual(self.lines(raw), ["+6 to Life", "+1 to Mana"])
        self.assertEqual(self.lines(raw.replace("Variant: Current", "Variant: Current\nSelected Variant: 1")),
                         ["+4 to Life", "+1 to Mana"])

    def test_with_a_chosen_property(self):
        raw = BELT.replace("Implicits", "Variant: Fire\nVariant: Ice\nImplicits") \
            + "\n{version:3}{variant:1}Fire inside\n{version:3}{variant:2}Ice inside\n{version:1}{variant:1}Old fire"
        self.assertEqual(self.lines(raw, ("Fire",), variants=("Fire", "Ice")), [*TODAY, "Fire inside"])


if __name__ == "__main__":
    unittest.main()
