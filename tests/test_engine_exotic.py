"""Items that are hard to get, as Path of Building reads them.

Skipped when Path of Building is not there.
"""
import json
import subprocess
import sys
import unittest
from dataclasses import replace
from pathlib import Path

from buildfinder import guide
from buildfinder.backend import BackendMissing
from buildfinder.check import check
from buildfinder.engine import backend
from buildfinder.engine.game import BAD_LINE
from buildfinder.engine.text import item_text
from buildfinder.evaluator import Evaluator
from buildfinder.model import Build, Goal, Group, Item
from buildfinder.realism import judge
from buildfinder.search.finder import Effort, Finder

ROOT = Path(__file__).resolve().parent.parent
BACKEND = None

# What Path of Building makes of the text of an item: base, defences, its lines, and those it does not understand.
READ = '''
import json, os, sys
from buildfinder.engine import pob_folder
from buildfinder.engine.host import boot
out = os.fdopen(os.dup(1), "w")
lua = boot(pob_folder())
lua.run("""
    function bf_item(raw)
        local item, lines, unknown = new("Item"):Item(raw), {}, {}
        for _, group in ipairs({ item.implicitModLines, item.explicitModLines }) do
            for _, line in ipairs(group) do
                if item:CheckModLineVariant(line) then
                    table.insert(lines, line.line)
                    if line.extra or not line.modList or #line.modList == 0 then table.insert(unknown, line.line) end
                end
            end
        end
        local list = { __jsontype = "array" }
        return require("dkjson").encode({ id = item.base and item.base.id or "", name = item.baseName or "", ward = item.armourData and item.armourData.Ward or 0,
            shield = item.armourData and item.armourData.EnergyShield or 0, lines = setmetatable(lines, list), unknown = setmetatable(unknown, list) })
    end""", "item")
json.dump([json.loads(lua.call("bf_item", text)) for text in json.load(sys.stdin)], out)
out.close()
'''


def setUpModule():
    global BACKEND
    try:
        BACKEND = backend(1)
    except BackendMissing as error:
        raise unittest.SkipTest(str(error))


def tearDownModule():
    if BACKEND:
        BACKEND.engines[0].close()


def shape(line: str) -> str:
    """A line without its numbers."""
    return "".join("#" if c.isdigit() or c in "()-.+" else c for c in line).replace("#", "")


class Exotic(unittest.TestCase):
    def setUp(self):
        self.data, self.engine, self.goal = BACKEND.data, BACKEND.engines[0], Goal(exotic=True)

    def read(self, items) -> list[dict]:
        self.engine.close()                 # one Path of Building at a time
        done = subprocess.run([sys.executable, "-c", READ], cwd=ROOT, capture_output=True, text=True, timeout=300,
                              input=json.dumps([item_text(self.data, i) for i in items]))
        self.assertTrue(done.stdout, done.stderr[-2000:])
        return json.loads(done.stdout)

    def test_path_of_building_reads_each_of_them(self):
        """Every base it has, every unique on every other base, every affix of the Genesis tree."""
        data = self.data
        bases = [Item(b.name) for b in data.bases.values() if b.forged_from and b.craftable]
        forged = [Item(f.base, "UNIQUE", u.name, choices=u.choices[0] if u.choices else ()) for u in data.uniques.values() for f in u.forged]
        grown = [Item(base, affixes=(data.affix(data.mods[m]),)) for base in ("Iron Ring", "Rawhide Belt") for m in data.born[base]]
        self.assertGreater(min(len(bases), len(forged)), 400)
        self.assertGreater(len(grown), 150)
        idle = set()
        for item, found in zip(bases + forged + grown, self.read(bases + forged + grown)):
            with self.subTest(item.title, base=item.base):
                base = data.bases[item.base]
                wanted = base.implicit.split("\n") if base.implicit else []
                self.assertEqual(found["name"], base.called or base.name)
                if base.forged_from:
                    self.assertEqual(found["id"], base.type_id, "a base with the same name")
                if base.forged_from and base.craftable and not item.unique:
                    self.assertGreater(found["ward"], 0)
                if item.affixes:
                    wanted += data.mods[item.affixes[0].mod].lines
                if item.unique:                         # a unique can replace what its base brings
                    wanted = [line for line in wanted if line in data.uniques[item.unique].raw]
                shown = {shape(line) for line in found["lines"]}
                for line in wanted:
                    self.assertIn(shape(line), shown)
                idle |= {(item.affixes[0].mod if item.affixes else item.base, line) for line in found["unknown"] if shape(line) in map(shape, wanted)}
        self.assertEqual([line for _, line in sorted(idle) if BAD_LINE.search(line)], [], "a drawback that does not count")

    def test_they_change_the_numbers_of_a_build(self):
        bare = Build("Sorceress", "Stormweaver", 90, (Group("Comet"),), items=(("Weapon 1", Item("Chiming Staff")),))
        spell = next(m for m in self.data.rollable("Iron Ring", 90, self.goal).values() if m.group == "SpellDamage")
        raw = {name: self.engine.measure(build, self.goal) for name, build in {
            "bare": bare, "ring": bare.with_item("Ring 1", Item("Iron Ring", affixes=(self.data.affix(spell),))),
            "robe": bare.with_item("Body Armour", Item("Vile Robe")), "forged": bare.with_item("Body Armour", Item("Runeforged Vile Robe")),
            "belt": bare.with_item("Belt", Item("Heavy Belt", "UNIQUE", "Headhunter")),
            "mastered": bare.with_item("Belt", Item("Runemastered Heavy Belt (2)", "UNIQUE", "Headhunter"))}.items()}
        self.assertGreater(sum(s.dps for s in raw["ring"].sources), 1.05 * sum(s.dps for s in raw["bare"].sources))
        self.assertGreater(raw["robe"].energy_shield, raw["forged"].energy_shield)
        self.assertGreater(raw["forged"].ehp, raw["bare"].ehp)
        self.assertGreater(raw["forged"].ward_gain, raw["robe"].ward_gain)
        self.assertAlmostEqual(raw["belt"].life, raw["mastered"].life)

    def test_a_forged_unique_survives_the_import_code(self):
        for base in ("Runeforged Vile Robe", "Runemastered Heavy Belt (4)"):
            unique = next(u for u in self.data.uniques.values() if u.on(base)) if "Belt" in base else None
            build = Build("Sorceress", "Stormweaver", 90, (Group("Comet"),), items=(("Weapon 1", Item("Chiming Staff")),)).with_item(
                "Belt" if unique else "Body Armour", Item(base, "UNIQUE", unique.name) if unique else Item(base))
            ours, code = self.engine.measure(build, self.goal), BACKEND.export(build, self.goal)
            other = BACKEND.reimport(code, self.goal, "Comet")
            self.assertEqual(round(judge(ours, self.goal).ehp), round(judge(other, self.goal).ehp))
            self.assertEqual(ours.ward_gain, other.ward_gain)

    def test_a_search_with_and_without_them(self):
        """Ward and more spell damage, and every rule kept both times."""
        data = replace(self.data, plans=self.data.plans[:1])
        for exotic in (False, True):
            goal = Goal(budget="medium", exotic=exotic)
            result = Finder(data, Evaluator([self.engine], goal), "Ice Nova", 90, ascendancies=["Stormweaver"],
                            effort=Effort(300, 300, 1500, 1)).run()
            best = result.best.build
            hard = [i for _, i in best.all_items() if guide.hard_to_get(data, i)]
            self.assertEqual(bool(hard), exotic, hard)
            self.assertEqual(check(self.data, best, goal), [])
            self.assertEqual(bool(check(self.data, best, replace(goal, exotic=False))), exotic)
            self.assertEqual("hard to get" in guide.write(data, Evaluator([self.engine], goal), result), exotic)


if __name__ == "__main__":
    unittest.main()
