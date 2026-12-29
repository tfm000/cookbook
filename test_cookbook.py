"""Run with: python3 -m unittest test_cookbook"""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from cookbook import build, check, load

GOOD = json.loads((Path(__file__).parent / "testdata/curry.json").read_text("utf-8"))


class CheckTest(unittest.TestCase):
    def setUp(self):
        self.r = copy.deepcopy(GOOD)

    def problem(self, words, rid="curry"):
        found = check(self.r, rid)
        self.assertTrue(any(words in p for p in found), found)

    def test_sample_is_valid(self):
        self.assertEqual(check(self.r, "curry"), [])

    def test_spoons_convert(self):
        ing = next(i for i in self.r["ingredients"] if i["id"] == "paprika")
        ing.update(qty=1, unit="tbsp")
        self.assertEqual(check(self.r, "curry"), [])

    def test_shopping_total_must_match(self):
        self.r["ingredients"][0]["qty"] = 700
        self.problem("portions add up to 800")

    def test_unused_prep(self):
        self.r["stages"][1]["steps"][1]["text"] = "Stir."
        self.problem("no step uses {garlic-sliced}")

    def test_portion_used_twice(self):
        self.r["stages"][0]["steps"][1]["text"] += " {yogurt-all}"
        self.problem("used in 2 places")

    def test_used_before_prepped(self):
        self.r["stages"][0]["steps"][0]["text"] += " {cream-all}"
        self.problem("{cream-all}")

    def test_never_prepped(self):
        self.r["ingredients"].append({"id": "naan", "name": "naan", "qty": 2, "unit": ""})
        self.problem("never prepped")

    def test_duplicate_id(self):
        self.r["stages"][1]["id"] = "marinade"
        self.problem("ids must be unique")

    def test_mixed_units(self):
        self.r["ingredients"][0]["unit"] = "ml"
        self.problem("cannot be compared")

    def test_to_taste(self):
        for i in [self.r["ingredients"][18]] + [p for s in self.r["stages"] for p in s["prep"] if p.get("ingredient") == "salt"]:
            i["qty"] = None
        self.assertEqual(check(self.r, "curry"), [])
        self.r["ingredients"][18]["qty"] = 1
        self.problem("for none")

    def test_bad_values_never_crash(self):
        for path in [("servings",), ("time",), ("ingredients",), ("stages",), ("art",), ("title",), ("tags",), ("section",)]:
            for bad in [None, 3.5, "x", [], [None], [[]], {}, [{"id": []}]]:
                r = copy.deepcopy(GOOD)
                r[path[0]] = bad
                if (path[0], bad) != ("title", "x"):
                    self.assertTrue(check(r, "curry"), (path, bad))
        for bad in [None, [], {}, 5, True]:
            for spot in (self.r["ingredients"][0], self.r["stages"][0]["prep"][0], self.r["stages"][0]["steps"][0]):
                for key in list(spot):
                    old, spot[key] = spot[key], bad
                    check(self.r, "curry")
                    spot[key] = old

    def test_ids_the_site_cannot_open(self):
        for rid in ("settings", "comment-x", "Bad Name"):
            self.problem("recipe id", rid)

    def test_section_and_tags(self):
        self.r["section"] = "deserts"
        self.r["tags"]["contains"] = ["Alcohol"]
        self.problem("section must be one of")
        self.problem("contains has ['Alcohol']")
        del self.r["tags"]["contains"]
        self.problem("missing 'contains'")

    def test_timer_and_typo(self):
        self.r["stages"][0]["steps"][1]["timers"][0]["seconds"] = 0
        self.r["serves"] = 4
        self.problem("seconds must be")
        self.problem("unknown field 'serves'")


class SiteTest(unittest.TestCase):
    def test_bad_files_are_reported_and_good_ones_built(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "curry.json").write_text(json.dumps(GOOD), "utf-8")
            (root / "broken.json").write_text("{", "utf-8")
            (root / "twice.json").write_text('{"schema": 1, "schema": 1}', "utf-8")
            recipes, problems = load(root)
            self.assertEqual(set(recipes), {"curry"})
            self.assertEqual(set(problems), {"broken.json", "twice.json"})
            build(recipes, root / "out")
            self.assertEqual(json.loads((root / "out/recipes.json").read_text("utf-8")), {"curry": GOOD})
            self.assertTrue((root / "out/index.html").exists())


if __name__ == "__main__":
    unittest.main()
