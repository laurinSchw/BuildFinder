"""Build model, import codes, passive tree graph, evaluator."""
import glob
import json
import os
import random
import unittest

from buildfinder import pobcode
from buildfinder.evaluator import Evaluator
from buildfinder.model import Affix, Build, Goal, Group, Item
from buildfinder.treegraph import Node, TreeGraph

from . import world

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Model(unittest.TestCase):
    def setUp(self):
        self.build = world.fit_by_hand()

    def test_saving_and_loading_changes_nothing(self):
        again = Build.from_json(json.loads(json.dumps(self.build.to_json())))
        self.assertEqual(again, self.build)
        self.assertEqual(again.key, self.build.key)

    def test_key_does_not_depend_on_order(self):
        a = Build("Mage", "Seer", 60, (Group("Bolt"),)).with_item("Belt", Item("Sash")).with_item("Boots", Item("Shoes"))
        b = Build("Mage", "Seer", 60, (Group("Bolt"),)).with_item("Boots", Item("Shoes")).with_item("Belt", Item("Sash"))
        self.assertEqual(a.key, b.key)

    def test_key_sees_every_change(self):
        variants = [
            self.build.with_main(self.build.main.with_supports(("Spark",))),
            self.build.with_buffs(()), self.build.with_nodes([100]),
            self.build.with_item("Belt", None),
            self.build.with_item("Belt", Item("Sash", affixes=(Affix("Life1", 0.4),))),
            self.build.with_choice("options", 406, "Fire"),
        ]
        keys = {b.key for b in variants} | {self.build.key}
        self.assertEqual(len(keys), len(variants) + 1)

    def test_dropping_a_node_drops_what_sits_on_it(self):
        build = self.build.with_nodes(self.build.nodes | {302}).with_jewel(302, Item("Gem"))
        smaller = build.with_nodes(build.nodes - {302, 406})
        self.assertEqual(smaller.jewels, ())
        self.assertEqual(smaller.options, ())


class ImportCodes(unittest.TestCase):
    def test_old_guides_survive_a_round_trip(self):
        files = glob.glob(os.path.join(ROOT, "reference", "builds", "*.xml"))
        self.assertGreaterEqual(len(files), 4)
        for name in files:
            with self.subTest(os.path.basename(name)):
                with open(name, encoding="utf-8") as file:
                    xml = file.read()
                self.assertEqual(pobcode.decode(pobcode.encode(xml)), xml)
                stats = pobcode.stats(pobcode.parse(xml))
                self.assertGreater(stats["CombinedDPS"], 0)

    def test_damaged_codes_are_refused(self):
        code = pobcode.encode("<PathOfBuilding2><Build/></PathOfBuilding2>")
        for bad in ("", "hello", code[:-9], code[5:], pobcode.encode("x" * 9_000_000)):
            with self.subTest(bad[:12]), self.assertRaises(pobcode.BadCode):
                pobcode.decode(bad)

    def test_hostile_xml_is_refused(self):
        for bad in ('<!DOCTYPE a [<!ENTITY b "c">]><PathOfBuilding2/>', "<html/>", "<PathOfBuilding2>"):
            with self.subTest(bad), self.assertRaises(pobcode.BadCode):
                pobcode.parse(bad)


class Tree(unittest.TestCase):
    def random_tree(self, rng, size=30):
        links = {n: {rng.randrange(n)} for n in range(1, size)}
        for _ in range(size // 3):
            a, b = rng.sample(range(size), 2)
            links.setdefault(max(a, b), set()).add(min(a, b))
        kinds = {0: "start"}
        return TreeGraph({n: Node(n, str(n), kinds.get(n, rng.choice(("normal", "notable"))),
                                  tuple(links.get(n, ()))) for n in range(size)})

    def test_random_trees_stay_connected_and_paths_are_shortest(self):
        rng = random.Random(1)
        for _ in range(150):
            tree = self.random_tree(rng)
            targets = rng.sample(range(1, 30), 5)
            owned = tree.connect(0, targets)
            self.assertTrue(tree.is_connected(owned, 0))
            self.assertLessEqual(set(targets), owned)
            alone = tree.reach(frozenset(), 0)
            self.assertLessEqual(len(owned), sum(len(alone[t]) for t in targets))
            for node, path in tree.reach(owned, 0).items():
                self.assertEqual(path[-1], node)
                self.assertTrue(tree.is_connected(owned | set(path), 0))
                before = {n for n, p in tree.reach(owned, 0).items() if len(p) < len(path)} | owned | {0}
                self.assertTrue(set(tree.links[node]) & before)
            for node in owned:
                rest = tree.without(owned, 0, node)
                self.assertNotIn(node, rest)
                self.assertTrue(tree.is_connected(rest, 0))

    def test_never_walks_through_another_class_or_ascendancy(self):
        data = world.make_data()
        for path in data.tree.reach(frozenset(), 1).values():
            self.assertNotIn(2, path)
            self.assertFalse(any(data.tree.nodes[n].ascendancy for n in path))
        inside = data.tree.reach(frozenset(), 400, ascendancy="Seer")
        self.assertEqual({data.tree.nodes[n].ascendancy for n in inside}, {"Seer"})


class Memory(unittest.TestCase):
    def builds(self):
        base = world.fit_by_hand()
        nodes = sorted(base.nodes)
        return [base.with_nodes(base.nodes - set(nodes[:i])) for i in range(12)] * 2

    def test_same_answer_with_one_and_with_four_engines(self):
        data = world.make_data()
        answers = []
        for count in (1, 4):
            evaluate = Evaluator([world.ToyEngine(data) for _ in range(count)], Goal())
            answers.append([v.score for v in evaluate.many(self.builds())])
            self.assertEqual(evaluate.measured, 12, "equal builds are measured once")
            evaluate.close()
        self.assertEqual(*answers)

    def test_a_crash_does_not_lose_the_engine(self):
        class Broken(world.ToyEngine):
            def measure(self, build, goal):
                if not self.calls:
                    self.calls += 1
                    raise RuntimeError("engine died")
                return super().measure(build, goal)

        evaluate = Evaluator([Broken(world.make_data())], Goal())
        with self.assertRaises(RuntimeError):
            evaluate(self.builds()[0])
        self.assertGreater(evaluate(self.builds()[0]).score, 0)


if __name__ == "__main__":
    unittest.main()
