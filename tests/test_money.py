"""What a whole build costs, a limit for it, and the prices of more than one league."""
import http.client
import json
import os
import random
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from functools import partial
from io import StringIO
from pathlib import Path
from unittest import mock

from buildfinder import __main__ as program
from buildfinder import guide, jobs, money, prices, server
from buildfinder.check import check
from buildfinder.evaluator import Evaluator
from buildfinder.gamedata import BUDGETS, RADIUS, Base, Mod, limits
from buildfinder.model import Affix, Build, Goal, Group, Item
from buildfinder.search import gear, improve
from buildfinder.search.core import Locks, Search, State
from buildfinder.search.finder import Effort, Finder, Moves, Result
from buildfinder.search.home import Home

from . import player, world

SMALL = Effort(200, 200, 1200, 1)
CACHE = None                            # folder with the prices, set by the tests


def rare_item(base, *mods, **more):
    return Item(base, affixes=tuple(Affix(m) for m in mods), **more)


def searched(total, seed=0, budget="medium", effort=SMALL, data=None):
    data = data or world.make_data()
    goal = Goal(budget=budget, total=total)
    evaluate = Evaluator([world.ToyEngine(data)], goal, cost=partial(money.total, data))
    finder = Finder(data, evaluate, "Bolt", 60, effort=effort, seed=seed)
    return data, evaluate, finder, finder.run()


def site(path, **query):
    """A poe.ninja with three leagues. In the last one hardly anybody trades. Everything costs more in hardcore."""
    if path == "economy/leagues":
        return [{"id": name, "name": name} for name in ("Toy", "HC Toy", "Empty")]
    times = {"Toy": 1, "HC Toy": 3, "Empty": 1}[query["league"]]
    if "stash" in path:
        there = query["type"] == "UniqueAccessories" and query["league"] != "Empty"
        names = [("Rich Belt", "Sash", 2), ("Frozen Heart", "Pendant", 2), ("Twin Band", "Band", 0.1)]
        names += [(f"Filler {i}", "Sash", 1) for i in range(120)]
        return {"lines": [{"name": n, "baseType": b, "primaryValue": p * times, "listingCount": 900} for n, b, p in names if there]}
    items = {"LineageSupportGems": {"star": ("Lonely Star", 0.5)}, "Runes": {"iron": ("Iron", 0.01), "mind": ("Mind", 0.01)}}.get(query["type"], {})
    return {"items": [{"id": i, "name": n} for i, (n, _) in items.items()],
            "lines": [{"id": i, "primaryValue": p * times} for i, (_, p) in items.items()]}


def backend(count, league=""):
    """The invented game with prices that are loaded like the real ones."""
    found, file = world.backend(count), CACHE / "prices.json"
    data = prices.apply(found.data, prices.load(file, site, league))
    return replace(found, data=data, engines=[world.ToyEngine(data) for _ in range(count)], leagues=lambda: prices.leagues(file, site))


class Cache(unittest.TestCase):
    """Prices in a folder of their own, and the whole program on them."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for patch in (mock.patch.dict(os.environ, {"BUILDFINDER_BACKEND": "tests.test_money:backend", "BUILDFINDER_WORKERS": "1"}),
                      mock.patch(f"{__name__}.CACHE", self.root / "cache"), mock.patch.object(Effort, "named", lambda name: SMALL)):
            patch.start()
            self.addCleanup(patch.stop)

    def run_job(self, **asked):
        job = jobs.create(self.root, jobs.Request.parse({"skill": "Bolt", "level": 60, "ascendancies": ["Seer"], "min_ehp": 0, **asked}))
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            program.main(["work", str(self.root / job)])
        file = self.root / job / "guide.md"
        return jobs.read(self.root, job), file.read_text(encoding="utf-8") if file.is_file() else ""


class Estimates(unittest.TestCase):
    def setUp(self):
        self.data = world.make_data()

    def add(self, name, *on, tiers=6):
        for tier in range(tiers):
            mod = Mod(f"{name}{tier + 1}", name, False, 10 * (tier + 1), (f"{name} {tier}",))
            self.data.mods[mod.id] = mod
            for base in on:
                self.data.base_mods[base] += (mod.id,)

    def test_good_affixes_make_an_item_dear(self):
        self.add("IncreasedCastSpeed", "Band")
        for item, price in ((Item("Band"), 0), (rare_item("Band", "Life2", "Fire2"), 0.05), (rare_item("Band", "Life3", "Fire2"), 0.3),
                            (rare_item("Band", "Life3", "Fire3"), 3), (rare_item("Band", "Life3", "Fire3", "Cold3"), 30),
                            (rare_item("Band", "Life3", "IncreasedCastSpeed3"), 0.3), (rare_item("Band", "Life2", "IncreasedCastSpeed4"), 0.9),
                            (rare_item("Gem", "JewelInc1", "JewelLife1"), 0.3)):
            self.assertAlmostEqual(money.rare(self.data, item), price, msg=item)

    def test_a_jewel_with_a_radius_is_never_cheap(self):
        """The budget of 1 divine leaves them out, so the estimate has to say the same."""
        self.data.bases["Time-Lost Gem"] = Base("Time-Lost Gem", "Jewel", tags=frozenset({RADIUS}))
        self.data.base_mods["Time-Lost Gem"] = self.data.base_mods["Gem"]
        self.assertGreater(money.rare(self.data, rare_item("Time-Lost Gem", "JewelInc1")), 1)

    def test_what_a_budget_allows_fits_the_estimate(self):
        for budget in BUDGETS.values():
            self.assertLessEqual(money.RARE[budget.good] * money.SOUGHT_TIMES, budget.price)

    def test_the_rule_check_adds_up_the_same(self):
        """Two ways to add up, written apart. Over many builds they have to agree."""
        data, rng = self.data, random.Random(4)
        self.add("IncreasedCastSpeed", "Band", "Ash Wand")
        data.rune_prices.update(Iron=0.4, Mind=7.0)
        data.anoints, data.anoint_prices = ("Honed",), {"Honed": 3.0}
        totals = set()
        for _ in range(150):
            build = world.fit_by_hand().with_item("Belt", rng.choice([None, Item("Sash", "UNIQUE", "Rich Belt"), Item("Sash")]))
            build = build.with_main(Group("Bolt", rng.choice([("Lonely Star",), ("Spark", "Tinder")])))
            for slot, item in build.items:
                if item.unique:
                    continue
                mods = {m.group: m for m in rng.sample([data.mods[m] for m in data.base_mods[item.base]], 4)}
                build = build.with_item(slot, replace(rare_item(item.base, *(m.id for m in mods.values())), runes=item.runes,
                                                      anoint="Honed" if slot == "Amulet" and rng.random() < 0.5 else ""))
            cost = money.total(data, build)
            totals.add(round(cost, 2))
            for most, allowed in ((cost + 0.01, True), (cost - 0.01, False)):
                found = [p for p in check(data, build, Goal(total=max(0.0, most))) if "whole build" in p]
                self.assertEqual(not found, allowed, (cost, found))
        self.assertGreater(len(totals), 50)

    def test_what_the_player_has_is_free(self):
        data, own = player.data(), player.build()
        self.assertEqual(money.total(data, own, own), 0)
        self.assertEqual([p for p in check(data, own, Goal(total=0.0), own) if "costs" in p], [])
        new = player.better(data, own)[-1][-1]
        cost = money.total(data, new, own)
        self.assertAlmostEqual(cost, 3 + 3 + 0.3, msg="an anoint, a helmet with two good affixes and a jewel")
        self.assertIn(f"everything new costs about {cost:.2f} divine, allowed are 6", check(data, new, Goal(total=6.0), own))
        self.assertEqual([p for p in check(data, new, Goal(total=7.0), own) if "costs" in p], [])


class Limit(unittest.TestCase):
    def test_a_search_ends_below_it(self):
        _, _, _, free = searched(None)
        self.assertGreater(money.total(world.make_data(), free.best.build), 20, "or the limit below does nothing")
        scores = []
        for total in (2.0, 20.0):
            for seed in range(2):
                with self.subTest(total=total, seed=seed):
                    data, evaluate, _, result = searched(total, seed)
                    cost = money.total(data, result.best.build)
                    self.assertLessEqual(cost, total)
                    self.assertGreater(cost, 0.4 * total, "money is there to be spent")
                    self.assertEqual(result.best.verdict.facts.cost, cost)
                    self.assertEqual(check(data, result.best.build, evaluate.goal), [])
                    scores.append(result.best.score)
        self.assertGreater(min(scores[2:]), max(scores[:2]), "more money, more score")
        self.assertGreater(min(scores[:2]), 0.1 * free.best.score)

    def test_without_it_nothing_changes(self):
        """Knowing the prices is not enough to change anything."""
        for budget in ("any", "medium"):
            _, evaluate, _, one = searched(None, 3, budget)
            data = world.make_data()
            other = Finder(data, Evaluator([world.ToyEngine(data)], Goal(budget=budget)), "Bolt", 60, effort=SMALL, seed=3).run()
            self.assertEqual((one.best.build, one.best.verdict, one.measured), (other.best.build, other.best.verdict, other.measured))
            self.assertEqual(one.best.verdict.facts.cost, 0)

    def test_a_goal_with_a_limit_needs_prices(self):
        with self.assertRaisesRegex(ValueError, "prices"):
            Evaluator([], Goal(total=5.0))

    def test_one_thing_cannot_cost_more_than_all_of_them(self):
        self.assertEqual([limits(Goal(budget=b, total=t)) and limits(Goal(budget=b, total=t)).price
                          for b, t in (("medium", 5.0), ("medium", 50.0), ("any", 50.0), ("any", None))], [5, 10, 50, None])
        data, bare = world.make_data(), Build("Mage", "Seer", 60, (Group("Bolt"),))
        self.assertEqual(data.uniques_for("Belt", bare, Goal(total=299.0)), [])
        self.assertTrue(data.uniques_for("Belt", bare, Goal(total=300.0)))
        found = check(data, bare.with_item("Belt", Item("Sash", "UNIQUE", "Rich Belt")), Goal(total=299.0))
        self.assertIn("Belt: Rich Belt is too expensive", found)

    def test_weaker_runes_are_an_offer_only_if_money_is_short(self):
        data = world.make_data()
        data.runes["Weapon"], data.rune_prices = (("Gold", "Silver", "Iron", "Tin"),), {"Gold": 5.0, "Silver": 6.0, "Iron": 0.1, "Tin": 0.1}
        self.assertEqual(data.runes_for("Ash Wand", Goal(budget="medium")), ["Gold"])
        self.assertEqual(data.runes_for("Ash Wand", Goal(budget="medium", total=20.0)), ["Gold", "Iron"])

    def search(self, total, data=None):
        data = data or world.make_data()
        return Search(data, Evaluator([world.ToyEngine(data)], Goal(total=total), cost=partial(money.total, data)), random.Random(1))

    def test_out_of_money_an_item_still_gets_affixes(self):
        """Only those of a good tier cost much. Once they were all that was tried, and the last items stayed bare."""
        search = self.search(3.5)
        state = search.state(Build("Mage", "Seer", 60, (Group("Bolt"),)).with_item("Weapon 1", rare_item("Ash Wand", "Inc3", "Mana3")))
        ring = gear.craft(search, state, "Ring 1").build.item("Ring 1")
        self.assertGreater(len(ring.affixes), 2)
        self.assertEqual(sum(search.data.is_good("Band", search.data.mods[a.mod]) for a in ring.affixes), 1)

    def test_saving_starts_with_what_brings_least_for_its_money(self):
        for total in (150.0, 20.0, 1.0):
            search = self.search(total)
            state = search.state(world.fit_by_hand().with_item("Ring 1", rare_item("Band", "Life3", "Fire3", "Cold3")))
            saved = gear.save(search, state)
            self.assertLessEqual(money.total(search.data, saved.build), total)
            self.assertGreater(saved.score, state.score)
            self.assertIsNone(saved.build.item("Belt").unique or None, "300 divine for a third more damage")
        self.assertIs(gear.save(search, saved), saved)
        search = self.search(None)
        state = search.state(world.fit_by_hand())
        self.assertIs(gear.save(search, state), state)

    def test_something_dear_that_is_forced_in_gets_its_money_from_the_rest(self):
        """Three slots are fitted again after that. If the others kept their good affixes, no dear unique had a chance."""
        data = world.make_data()
        data.uniques["Rich Belt"] = replace(data.uniques["Rich Belt"], price=15.0)
        search = self.search(20.0, data)
        rich = gear.save(search, search.state(world.fit_by_hand().with_item("Belt", None)))
        self.assertGreater(money.total(data, rich.build), 10)
        forced = search.state(rich.build.with_item("Belt", Item("Sash", "UNIQUE", "Rich Belt")))
        self.assertGreater(money.total(data, forced.build), 20)
        moves = Moves(data, search)
        after = moves.repair(search.with_locks(Locks(slots=frozenset({"Belt"}))), forced)
        self.assertEqual(after.build.item("Belt").unique, "Rich Belt")
        self.assertLessEqual(money.total(data, after.build), 20)

    def test_the_cheap_version_keeps_it_too(self):
        data, evaluate, _, result = searched(2.0)
        aim = Evaluator(evaluate.engines, jobs.frugal_goal(data, evaluate.goal), cost=evaluate.cost)
        self.assertEqual((aim.goal.total, limits(aim.goal).good), (2.0, 1))
        rich = world.fit_by_hand()                  # much dearer than allowed, it has to find the way down
        state = Finder(data, aim, "Bolt", 60, ascendancies=["Seer"], effort=SMALL).frugal(rich)
        self.assertLessEqual(money.total(data, state.build), 2.0)
        self.assertEqual(check(data, state.build, aim.goal), [])
        modest = jobs.cautious(data, evaluate, result.best, jobs.Request("Bolt", 60, effort="quick"), lambda: False)
        self.assertLessEqual(money.total(data, modest[0].build), 2.0)

    def test_saving_goes_back_to_what_the_player_has(self):
        data, own = player.data(), player.build()
        cost = lambda build: money.total(data, build, own)
        search = Search(data, Evaluator([player.Engine(data)], Goal(total=1.0), cost=cost), random.Random(1), home=Home(data, Goal(total=1.0), own))
        new = player.better(data, own)[-1][-1].with_item("Weapon 1", rare_item("Ash Wand", "Inc3", "Mana3")) \
            .with_item("Weapon 2", rare_item("Orb", "Inc3", "Mana3")).with_item("Body Armour", rare_item("Robe", "Life3", "Mana3"))
        self.assertGreater(cost(new), 9)
        saved = gear.save(search, search.state(new))
        self.assertLessEqual(cost(saved.build), 1)
        self.assertEqual([p for p in check(data, saved.build, Goal(total=1.0), own) if "costs" in p or "held" in p], [])
        self.assertTrue(any(saved.build.item(s) and saved.build.item(s).raw == own.item(s).raw for s in ("Weapon 1", "Body Armour", "Helmet")))

    def test_an_improvement_keeps_it_and_own_things_are_free(self):
        data, own = player.data(), player.build()
        costs = []
        for total in (0.5, 4.0):
            goal = Goal(budget="medium", total=total)
            evaluate = Evaluator([player.Engine(data)], goal, cost=lambda build: money.total(data, build, own))
            result = improve.improve(data, evaluate, own, effort=4000)
            self.assertGreater(result.best.score, result.start.score)
            costs.append(money.total(data, result.best.build, own))
            self.assertLessEqual(costs[-1], total)
            self.assertEqual([p for p in check(data, result.best.build, goal, own) if "costs" in p or "expensive" in p], [])
        self.assertGreater(costs[1], costs[0])


class WholeProgram(Cache):
    def test_from_the_request_to_the_guide(self):
        info, text = self.run_job(total=4, effort="quick")
        self.assertEqual((info["state"], [p for p in info["problems"] if "resistance" not in p], info["request"]["total"]), ("done", [], 4))
        build = Build.from_json(jobs.read_json(self.root / info["id"] / "build.json"))
        data = backend(1).data
        cost = money.total(data, build)
        self.assertLessEqual(cost, 4)
        self.assertIn(f"**The whole build: {guide.about(cost)}**, at most 4 divine were allowed.", text)
        self.assertIn(f"come to {guide.about(sum(money.rares(data, build)))}. This part is our estimate", text)
        self.assertIn("No unique, lineage support, rune or anoint costs more than 4 divine.", text)
        _, text = self.run_job(effort="quick")
        self.assertRegex(text, r"\*\*The whole build: about [\d.,]+ divine\*\*\.")

    def test_the_guide_says_what_it_does_not_know(self):
        data = world.make_data()
        evaluate = Evaluator([world.ToyEngine(data)], Goal())
        build = world.fit_by_hand()
        for price, words in ((300.0, False), (None, True)):
            data.uniques["Rich Belt"] = replace(data.uniques["Rich Belt"], price=price)
            text = guide.write(data, evaluate, Result(State(build, evaluate(build))))
            self.assertIn(f"The whole build: {guide.about(money.total(data, build))}", text)
            self.assertEqual("Parts without a known price are not in it" in text, words)
        own = player.build()
        self.assertEqual(guide._whole(money.costs(data, own, own), money.rares(data, own), Goal(), "new rare ", "All"), [])

    def test_a_dear_build_is_reported(self):
        """The rule check finds it even if the search would not care."""
        with mock.patch.object(Evaluator, "too_dear", lambda *_: False), mock.patch("buildfinder.realism.price_factor", lambda *_: 1.0), \
                mock.patch.object(gear, "save", lambda search, state, limit=None: state):
            info, text = self.run_job(total=4)
        self.assertRegex(" ".join(info["problems"]), r"the whole build costs about [\d.]+ divine, allowed are 4")
        self.assertIn("Do not use this build", text)

    def test_the_command_line(self):
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(program.main(["leagues"]), 0)
            self.assertEqual(program.main(["search", "Bolt", "--level", "60", "--classes", "Seer", "--total", "3", "--min-ehp", "0",
                                           "--league", "HC Toy", "--folder", str(self.root)]), 0)
        self.assertEqual(out.getvalue().splitlines()[:3], ["Toy", "HC Toy", "Empty"])
        info = jobs.read(self.root, "bolt-60-1")
        self.assertEqual((info["request"]["total"], info["request"]["league"]), (3, "HC Toy"))
        self.assertIn("poe.ninja, HC Toy, ", (self.root / "bolt-60-1" / "guide.md").read_text(encoding="utf-8"))


class Leagues(Cache):
    def test_two_searches_do_not_mix_their_prices(self):
        soft, hard = backend(1), backend(1, "HC Toy")
        self.assertEqual([b.data.uniques["Rich Belt"].price for b in (soft, hard, backend(1))], [2, 6, 2])
        self.assertEqual([b.engines[0].data.supports["Lonely Star"].price for b in (soft, hard)], [0.5, 1.5])
        for league, price in (("", "2.0"), ("HC Toy", "6.0"), ("Toy", "2.0")):
            info, text = self.run_job(league=league, effort="quick")
            self.assertEqual(info["state"], "done")
            self.assertIn(f"Prices: poe.ninja, {league or 'Toy'}, ", text)
            for name in ("Rich Belt", "Frozen Heart"):
                if f"| {name} |" in text:
                    self.assertIn(f"| {name} | {price} divine |", text)
            self.assertIn("| Rich Belt |", text, "or nothing was compared")
        self.assertEqual(sorted(f.name for f in (self.root / "cache").iterdir()), ["leagues.json", "prices HC Toy.json", "prices.json"])

    def test_a_league_that_does_not_exist_or_has_no_prices(self):
        for league, words in (("Nope", "no league called Nope. There are: Toy, HC Toy, Empty"), ("Empty", "no prices for the league Empty")):
            info, text = self.run_job(league=league)
            self.assertEqual((info["state"], text), ("failed", ""))
            self.assertIn(words, info["error"])

    def test_the_page(self):
        page, queue = server.make(self.root, 0)
        queue.close()                                   # the jobs only wait here
        threading.Thread(target=page.serve_forever, daemon=True).start()
        self.addCleanup(page.server_close)
        self.addCleanup(page.shutdown)

        def call(method, path, body=None):
            connection = http.client.HTTPConnection("127.0.0.1", page.server_address[1], timeout=20)
            connection.request(method, path, body and json.dumps(body), {"X-Build-Finder": "1"})
            reply = connection.getresponse()
            return reply.status, json.loads(reply.read())

        self.assertEqual(call("GET", "/api/options")[1]["leagues"], ["Toy", "HC Toy", "Empty"])
        status, answer = call("POST", "/api/jobs", {"skill": "Bolt", "league": "Nope"})
        self.assertEqual((status, answer["error"]), (400, "there is no league of that name, please pick one from the list"))
        status, made = call("POST", "/api/jobs", {"skill": "Bolt", "league": "HC Toy", "total": 12.5})
        asked = jobs.read(self.root, made["id"])["request"]
        self.assertEqual((status, asked["league"], asked["total"]), (201, "HC Toy", 12.5))
        text = server.PAGE.read_text(encoding="utf-8")
        for name in ("total", "league"):
            self.assertIn(f'id="{name}"', text)

    def test_bad_requests(self):
        for bad in ({"total": -1}, {"total": "3"}, {"total": True}, {"total": float("nan")}, {"league": 3}, {"league": "x" * 81}):
            with self.subTest(bad), self.assertRaises(ValueError):
                jobs.Request.parse({"skill": "Bolt", **bad})
        usual = jobs.Request.parse({"skill": "Bolt", "league": None})
        self.assertEqual((usual.total, usual.league, usual.goal().total), (None, "", None))


if __name__ == "__main__":
    unittest.main()
