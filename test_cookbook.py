"""Run with: python3 -m unittest"""
import contextlib
import copy
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from typing import Any, Iterator
from unittest import mock

import cookbook
from cookbook import build, check, guess_contains, load, main, warn

HERE = Path(__file__).parent
GOOD = json.loads((HERE / "testdata/curry.json").read_text("utf-8"))
DEEP = "[" * 100_000 + "]" * 100_000


def nested(depth: int) -> list[Any]:
    out: list[Any] = []
    for _ in range(depth):
        out = [out]
    return out


ODD: list[Any] = [None, True, False, 0, -1, 3.5, 10**400, 10**5000, float("nan"), float("inf"), "", " ", "x", "\ud800",
                  "{", "{x}", "http://[", "__proto__", [], [None], [[]], ["x", "x"], {}, {"id": []}, [{"id": {}}],
                  nested(200), nested(50_000)]


class RecipeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.r = copy.deepcopy(GOOD)

    def ingredient(self, i: str) -> dict[str, Any]:
        return next(x for x in self.r["ingredients"] if x["id"] == i)

    def portion(self, i: str) -> dict[str, Any]:
        return next(p for s in self.r["stages"] for p in s["prep"] if p["id"] == i)

    def step(self, i: str) -> dict[str, Any]:
        return next(p for s in self.r["stages"] for p in s["steps"] if p["id"] == i)

    def add(self, name: str, *, qty: Any = 1, portions: list[dict[str, Any]] | None = None, **more: Any) -> None:
        """An ingredient 'extra' with its portions (one, of everything, by default), all used in the last step."""
        self.r["ingredients"].append({"id": "extra", "name": name, "qty": qty, "unit": "g", **more})
        for n, p in enumerate([{}] if portions is None else portions):
            self.r["stages"][-1]["prep"].append({"id": f"extra-{n}", "ingredient": "extra", "qty": qty, "unit": "g", **p})
            self.step("serve")["text"] += f" {{extra-{n}}}"

    def problem(self, words: str, rid: str = "curry") -> list[str]:
        found = check(self.r, rid)
        self.assertTrue(any(words in p for p in found), f"{words!r} not in {found}")
        return found

    def only(self, words: str) -> None:
        self.assertEqual(len(self.problem(words)), 1, check(self.r, "curry"))

    def valid(self) -> None:
        self.assertEqual(check(self.r, "curry"), [])


class CheckTest(RecipeTest):
    def test_sample_is_valid(self) -> None:
        self.valid()
        self.assertEqual(warn(self.r), [])

    def test_spoons_convert(self) -> None:
        self.ingredient("paprika").update(qty=1, unit="tbsp")
        self.valid()

    def test_total_must_match_in_the_ingredients_own_unit(self) -> None:
        self.ingredient("chicken").update(qty=0.7, unit="kg")
        self.only("portions add up to 0.8 kg, but the shopping list has 0.7 kg")
        self.setUp()
        self.ingredient("lemon")["qty"] = 3
        self.only("portions add up to 2, but the shopping list has 3")

    def test_unused_prep(self) -> None:
        self.step("fry-aromatics")["text"] = "Stir."
        self.problem("no step uses {garlic-sliced}")

    def test_portion_used_twice(self) -> None:
        self.step("marinate")["text"] += " {yogurt-all}"
        self.only("used in 2 places")

    def test_null_portion_used_twice(self) -> None:
        self.add("black pepper", qty=None)
        self.valid()
        self.step("serve")["text"] += " {extra-0}"
        self.only("used in 2 places")

    def test_step_tokens_say_what_is_wrong(self) -> None:
        for token, words in {"cream-all": "not prepped until the later stage 'Finish and serve'",
                             "chicken": "is an ingredient; use the id of one of its portions (chicken-chunks)",
                             "chickn": "no portion has the id 'chickn'",
                             "heat-grill": "no portion has the id 'heat-grill'"}.items():
            self.setUp()
            self.step("mix-marinade")["text"] += f" {{{token}}}"
            self.problem(words)

    def test_never_prepped(self) -> None:
        self.add("carrot", portions=[])
        self.only("never prepped")

    def test_one_mistake_gives_one_message(self) -> None:
        self.ingredient("chicken")["unit"] = "grams"
        self.only("unknown unit 'grams'")
        self.setUp()
        self.portion("chicken-chunks")["unit"] = "grams"
        self.only("unknown unit 'grams'")
        self.setUp()
        del self.ingredient("chicken")["qty"]
        self.only("missing 'qty'")
        self.setUp()
        del self.portion("chicken-chunks")["qty"]
        self.only("missing 'qty'")

    def test_duplicate_id(self) -> None:
        self.r["stages"][1]["id"] = "marinade"
        del self.r["stages"][4]["after"]
        self.only("ids must be unique")

    def test_mixed_units(self) -> None:
        self.ingredient("chicken")["unit"] = "ml"
        self.only("cannot be compared")

    def test_to_taste(self) -> None:
        for x in (self.ingredient("salt"), self.portion("salt-marinade"), self.portion("salt-sauce")):
            x["qty"] = None
        self.valid()
        self.portion("salt-sauce")["qty"] = 1
        self.only("total is null")

    def test_any_recipe_id_the_site_can_open(self) -> None:
        for rid in ("settings", "comment-x"):
            self.assertEqual(check(self.r, rid), [])
        self.problem("recipe id", "Bad Name")

    def test_section_and_contains(self) -> None:
        self.r["section"] = "deserts"
        self.r["tags"]["contains"] = ["Alcohol"]
        self.problem("section must be one of")
        self.problem("contains has ['Alcohol']")
        del self.r["tags"]["contains"]
        self.problem("missing 'contains'")

    def test_timer_and_typo(self) -> None:
        self.step("marinate")["timers"][0]["seconds"] = 0
        self.r["serves"] = 4
        self.problem("seconds must be")
        self.problem("unknown field 'serves'")


class FormatTest(RecipeTest):
    """The additions to the format: makes, shared, extra, packs, sources and so on."""

    def test_makes(self) -> None:
        self.r["makes"] = {"qty": 24, "name": "cookies"}
        self.valid()
        for bad in ({"qty": 0, "name": "cookies"}, {"qty": 24}, {"qty": 24, "name": ""}, 24):
            self.r["makes"] = bad
            self.problem("makes")

    def test_after(self) -> None:
        for after, good in (([], True), (["marinade"], True), (["marinade", "marinade"], False), (["grill"], False),
                            (["sauce"], False), (["nope"], False), ("marinade", False), ([1], False), (None, False)):
            self.r["stages"][1]["after"] = after
            self.assertEqual(not check(self.r, "curry"), good, after)

    def test_until(self) -> None:
        step = self.r["stages"][1]["steps"][0]
        for until, good in (("golden", True), ("", False), (3, False), ("{butter-all} melts", False)):
            step["until"] = until
            self.assertEqual(not check(self.r, "curry"), good, until)

    def test_units_and_long_timer(self) -> None:
        self.step("marinate")["timers"][0]["seconds"] = 604_800
        self.ingredient("cream").update(qty=10, unit="cl")
        self.add("hot sauce", unit="dash", portions=[{"unit": "dash"}])
        self.valid()
        self.step("marinate")["timers"][0]["seconds"] += 1
        self.only("seconds must be")

    def test_shared(self) -> None:
        self.r["tags"]["contains"].append("eggs")
        whole = {"unit": "", "qty": 3, "form": "yolks"}
        self.add("eggs", qty=3, unit="", plural="eggs", portions=[whole, {**whole, "form": "whites", "shared": True}])
        self.valid()
        whites = self.portion("extra-1")
        whites["qty"] = 4
        self.only("more than the total")
        whites.update(qty=3, shared="yes")
        self.problem("'shared' must be true or false")
        whites["shared"] = True
        self.portion("extra-0")["shared"] = True
        self.problem("needs an earlier portion")

    def test_shared_must_come_after_a_portion_that_counts(self) -> None:
        self.add("carrot", portions=[{"shared": True}, {}])
        self.only("needs an earlier portion")

    def test_extra_beside_measured_portions(self) -> None:
        self.add("carrot", portions=[{}, {"qty": None, "form": "for scattering"}])
        self.valid()
        self.portion("extra-0")["qty"] = None
        self.only("needs a measured portion")

    def test_plural(self) -> None:
        del self.ingredient("onion")["plural"]
        self.only("needs a 'plural'")
        self.setUp()
        self.add("carrot", qty=None, unit="", portions=[{"unit": ""}])
        self.valid()

    def test_time_is_whole_minutes(self) -> None:
        self.r["time"]["active"] = 2.5
        self.only("whole minutes")

    def test_pack_plural(self) -> None:
        self.ingredient("tomatoes")["pack"].update(name="box", plural="boxes")
        self.valid()
        self.ingredient("tomatoes")["pack"]["plural"] = ""
        self.only("'plural' must be non-empty text")

    def test_source(self) -> None:
        for good in ("https://example.com/curry?x=1", "Mum's notebook, page 3"):
            self.r["source"] = good
            self.valid()
        for bad in ("http://example.com", "https://", "https://exa mple.com", "HTTP://x.com", "https://[", "https:example.com",
                    "https://example.com:x/"):
            self.r["source"] = bad
            self.only("valid https address")

    def test_not_contains(self) -> None:
        self.add("butter-flavoured mystery", portions=[{}], not_contains=["milk"])
        self.r["tags"]["contains"].remove("milk")
        for i in ("butter", "cream", "yogurt"):
            self.ingredient(i)["not_contains"] = ["milk"]
        self.valid()
        self.ingredient("butter")["not_contains"] = ["dairy"]
        self.problem("not_contains")

    def test_tag_spelling(self) -> None:
        self.r["tags"]["other"] = ["Curry "]
        self.only("spaces around")
        self.r["tags"]["other"] = ["Curry", "curry"]
        self.only("spelled 'Curry' and 'curry'")


class AllergenTest(RecipeTest):
    GUESSES = {
        "milk": "unsalted butter; double cream; Greek yoghurt; mature Cheddar; ghee; crème fraîche; half-and-half; goat's cheese; "
                "buttermilk; milk powder; lactose-free milk; cream cheese; vanilla ice cream",
        "gluten": "plain flour; all-purpose flour; spaghetti; breadcrumbs; couscous; rolled oats; pearl barley; oat milk; "
                  "flour tortillas; malt vinegar; puff pastry",
        "soya": "firm tofu; white miso; soya milk; gluten-free soy sauce; tamari; edamame beans",
        "gluten soya": "light soy sauce",
        "alcohol": "vodka; white rum; bourbon; Angostura bitters; triple sec; rice wine",
        "alcohol sulphites": "dry white wine; prosecco; dry cider",
        "alcohol gluten": "beer; stout",
        "alcohol milk": "Irish cream",
        "eggs": "eggs; free-range egg yolks; large free range eggs; mayonnaise; quail eggs; duck eggs",
        "eggs gluten": "egg noodles",
        "crustaceans": "raw king prawns; shrimp; crab; prawn crackers",
        "molluscs": "mussels; squid; oysters; scallops; cuttlefish",
        "sesame": "tahini; toasted sesame oil; houmous",
        "nuts": "ground almonds; walnuts; cashews; pecans; pistachio nuts; almond milk; nut butter; mixed nuts",
        "peanuts": "peanut butter; salted peanuts; groundnut oil",
        "caffeine": "instant coffee; espresso; Earl Grey tea; matcha; cola",
        "caffeine alcohol": "coffee liqueur",
        "poultry meat": "chicken thighs; turkey mince; goose fat; chicken stock; duck breasts",
        "pork meat": "smoked bacon; pancetta; chorizo; sausages; lard",
        "beef meat": "beef mince; sirloin steak; oxtail; beef stock",
        "meat": "lamb shoulder; lamb's liver; venison steak; gelatine",
        "fish": "Worcestershire sauce; anchovies; salmon fillets; fish sauce; tuna steaks; cod",
        "milk nuts": "pesto",
        "sulphites": "alcohol-free wine",
        "milk soya": "milk chocolate; white chocolate chips",
        "celery": "celery sticks; celeriac; vegetable stock",
        "mustard": "Dijon mustard; mustard seeds",
        "lupin": "lupin flour",
        "": "coconut milk; coconut cream; butternut squash; cream of tartar; cream of coconut; rice flour; gluten-free flour; ginger beer; "
            "eggplant; red wine vinegar; nutmeg; buckwheat flour; chicken-free stock; butter beans; cocoa butter; cornflour; "
            "corn tortillas; rice noodles; pine nuts; water chestnuts; oyster mushrooms; kidney beans; beef tomatoes; "
            "dairy-free butter; butter (dairy-free); plain flour, gluten-free; vegan mayonnaise; peppermint tea; decaf coffee; "
            "crab apples; Scotch bonnet chilli; ginger ale; coconut flour; gram flour; egg-free mayonnaise; "
            "cider vinegar; vegan sausages; plant-based milk; butter lettuce; water; grapes; hamper; portobello mushrooms; "
            "chickpeas; wheat-free, gluten-free pasta; chestnut mushrooms; soy-free, egg-free, plant-based spread",
        "alcohol fish": "vodka and anchovies",
        "gluten milk": "gluten-free oats or butter with flour",
    }

    def test_guesses(self) -> None:
        for tags, names in self.GUESSES.items():
            for name in filter(None, map(str.strip, names.split(";"))):
                with self.subTest(name):
                    self.assertEqual(set(guess_contains(name)), set(tags.split()))

    def test_every_tag_can_be_guessed_and_no_word_is_listed_twice(self) -> None:
        self.assertEqual({t for tags in cookbook.FOODS.values() for t in tags}, cookbook.CONTAINS)
        words = [w for line in re.split(r"\n(?! )", cookbook.FOOD_WORDS.strip()) for w in line.partition(":")[2].split(",")]
        keys = [cookbook.singulars(w) for w in words]
        self.assertEqual({k for k in keys if keys.count(k) > 1}, set())
        self.assertNotIn((), keys)

    def test_missing_tag(self) -> None:
        self.r["tags"]["contains"] = ["poultry", "meat"]
        found = self.problem("ingredient butter: 'butter' usually contains milk")
        self.assertEqual(len(found), 3, found)

    def test_meat_goes_with_every_kind_of_meat(self) -> None:
        self.r["tags"]["contains"] = ["milk", "meat", "pork", "poultry"]
        self.assertEqual(check(self.r, "curry"), [])
        self.r["tags"]["contains"].remove("meat")
        self.assertTrue({"tags: pork also needs 'meat' in contains", "tags: poultry also needs 'meat' in contains"}
                        <= set(check(self.r, "curry")))

    def test_claims_that_contradict(self) -> None:
        self.r["tags"]["contains"] = sorted(cookbook.CONTAINS)
        for claim in ("vegan", "Vegetarian", "GLUTEN FREE", "Gluten-free", "Dairy free", "Nut free", "Alcohol free", "Pescatarian"):
            self.r["tags"]["other"] = [claim]
            self.only(f"'{claim}' contradicts")
        self.r["tags"]["contains"] = GOOD["tags"]["contains"]
        self.r["tags"]["other"] = ["Nut free", "Gluten free", "Alcohol free"]
        self.valid()


class WarnTest(RecipeTest):
    def test_plain_quantities(self) -> None:
        for text in ("Add 200 ml more water", "Add 200ml water", "Add 1½ tbsp oil", "Add 1/2 cup milk", "Add 2-3 tablespoons water",
                     "Add two tablespoons of water", "Add a tablespoon of water", "Crush 2 cloves", "Add 0.5 kg", "Add ½ tsp salt",
                     "Tip in a 400 g tin of tomatoes", "Stir into 200 ml stock"):
            for spot in ("text", "tip"):
                self.setUp()
                step = self.step("serve")
                step[spot] = step.get(spot, "") + " " + text
                self.valid()
                self.assertEqual(len(warn(self.r)), 1, (text, warn(self.r)))
                self.assertIn("step serve", warn(self.r)[0])

    def test_sizes_times_and_temperatures_are_fine(self) -> None:
        for text in ("Cut into 4 cm chunks", "Heat to 180 °C, 160 °C fan, gas mark 4", "Heat to 75 C", "Wait 5 minutes",
                     "Turn 2 times", "Use a 900 g loaf tin", "Use a 2-litre pan", "Cut into 8 slices", "Roll into 30 g balls",
                     "Scrape with a teaspoon", "Cook 3 large pieces at a time", "Roll 3 mm thick"):
            self.step("serve")["tip"] = text
            self.assertEqual(warn(self.r), [], text)


class CrashTest(RecipeTest):
    def spots(self, x: Any) -> Iterator[tuple[Any, Any]]:
        """Every place in a value, as (container, key)."""
        for k in list(x) if isinstance(x, dict) else range(len(x)) if isinstance(x, list) else ():
            yield x, k
            yield from self.spots(x[k])

    def test_odd_values_everywhere(self) -> None:
        self.r["makes"] = {"qty": 4, "name": "bowls"}
        self.r["source"] = "https://example.com"
        self.ingredient("butter")["not_contains"] = ["eggs"]
        self.portion("onion-rings")["shared"] = False
        self.r["stages"] = [self.r["stages"][n] for n in (0, 4)]
        for box, key in list(self.spots(self.r)):
            old = box[key]
            for bad in ODD:
                box[key] = bad
                found = check(self.r, "curry")
                self.assertTrue(all(isinstance(p, str) and len(p) < 1000 and p.encode() for p in found), found)
                if not found:
                    warn(self.r)
                    json.dumps(self.r, ensure_ascii=False, allow_nan=False).encode()
            box[key] = old
            if isinstance(box, dict):
                del box[key]
                check(self.r, "curry")
                box[key] = old

    def test_odd_recipes(self) -> None:
        for bad in ODD:
            self.assertTrue(check(bad, "curry"))

    def test_known_crashes(self) -> None:
        self.ingredient("chicken")["qty"] = 10**400
        self.r["art"].update(base=["#d9531e"], image={})
        self.problem("qty must be a number")
        self.problem("base must be a colour")
        self.problem("image")


class SiteTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.recipes = self.root / "recipes"
        self.recipes.mkdir()
        (self.root / "index.html").write_text("page", "utf-8")
        mock.patch.object(cookbook, "ROOT", self.root).start()
        self.addCleanup(mock.patch.stopall)

    def write(self, name: str, recipe: Any = GOOD) -> None:
        path = self.recipes / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(recipe if isinstance(recipe, str) else json.dumps(recipe), "utf-8")

    def run_main(self, *argv: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            return main(list(argv)), out.getvalue()

    def test_bad_files_are_reported_and_good_ones_built(self) -> None:
        self.write("curry.json")
        bad = {"broken.json": "{", "twice.json": '{"schema": 1, "schema": 1}', "deep.json": DEEP, "huge.json": "1" * 9999,
               "odd.json": '{"\\ud800": 1, "\\ud800": 2}', "Curry.json": "{}", "other.JSON": "{}", "notes.txt": "", "sub/x.json": "{}"}
        for name, text in bad.items():
            self.write(name, text)
        (self.recipes / "bytes.json").write_bytes(b"\xff\xfe")
        (self.recipes / "gone.json").symlink_to("nowhere")
        (self.recipes / "folder.json").mkdir()
        recipes, problems = load(self.recipes)
        self.assertEqual(set(recipes), {"curry"})
        self.assertEqual(set(problems), {n.partition("/")[0] for n in bad} | {"bytes.json", "gone.json", "folder.json"})
        code, text = self.run_main("check")
        self.assertEqual(code, 1)
        text.encode()

    def test_empty_folder_is_valid(self) -> None:
        self.write(".gitkeep", "")
        self.assertEqual(load(self.recipes), ({}, {}))
        self.assertEqual(self.run_main("build", str(self.root / "out"))[0], 0)
        self.assertEqual((self.root / "out/recipes.json").read_text("utf-8"), "{}")

    def test_missing_folder_is_reported(self) -> None:
        self.recipes.rmdir()
        self.assertEqual(self.run_main("check")[0], 1)

    def test_warnings_do_not_fail(self) -> None:
        r = copy.deepcopy(GOOD)
        r["stages"][0]["steps"][0]["text"] += " Add 200 ml more water."
        self.write("curry.json", r)
        code, text = self.run_main("check")
        self.assertEqual(code, 0)
        self.assertIn("warn curry.json", text)
        self.assertIn("200 ml", text)

    def test_tag_spelling_across_recipes(self) -> None:
        r = copy.deepcopy(GOOD)
        r["tags"]["cuisine"] = ["india"]
        self.write("a.json")
        self.write("b.json", r)
        _, problems = load(self.recipes)
        self.assertEqual(list(problems), ["b.json"])
        self.assertIn("'india' in b.json is spelled 'India' in a.json", problems["b.json"][0])

    def test_build_copies_the_page_fonts_and_icons(self) -> None:
        self.write("curry.json")
        out = self.root / "_site"
        assets = ("fonts/a.woff2", "icons/icon.svg")
        for present in (False, True):
            if present:
                for name in assets:
                    (self.root / name).parent.mkdir()
                    (self.root / name).write_text("asset", "utf-8")
            self.assertEqual(self.run_main("build", str(out))[0], 0)
            self.assertEqual(json.loads((out / "recipes.json").read_text("utf-8")), {"curry": GOOD})
            self.assertEqual((out / "index.html").read_text("utf-8"), "page")
            for name in assets:
                self.assertEqual((out / name).exists(), present, name)

    def test_images(self) -> None:
        """A recipe shows its own image, keeps an old one until the new one is made, and never another recipe's."""
        self.write("curry.json")
        self.write("curry-2.json")
        images, out = self.root / "images", self.root / "_site"
        images.mkdir()

        def listed() -> list[dict[str, str]]:
            return json.loads(self.run_main("images")[1])

        def shown(recipe_id: str) -> str | None:
            self.assertEqual(self.run_main("build", str(out))[0], 0)
            file = json.loads((out / "recipes.json").read_text("utf-8"))[recipe_id]["art"].get("file")
            self.assertTrue(file is None or (out / file).is_file())
            return file

        first = {x["id"]: x for x in listed()}
        self.assertEqual(set(first), {"curry", "curry-2"})
        self.assertIn(GOOD["art"]["image"], first["curry"]["prompt"])
        self.assertIn(cookbook.IMAGE_STYLE, first["curry"]["prompt"])
        (images / first["curry-2"]["file"]).write_text("picture", "utf-8")
        self.assertIsNone(shown("curry"))
        self.assertIn("no image for this description yet", self.run_main("check")[1])
        (images / first["curry"]["file"]).write_text("picture", "utf-8")
        self.assertEqual(listed(), [])
        self.assertEqual(self.run_main("check")[1], "2 valid, 0 invalid\n")
        r = copy.deepcopy(GOOD)
        r["art"]["image"] = "A green curry."
        self.write("curry.json", r)
        self.assertEqual(shown("curry"), f"images/{first['curry']['file']}")
        self.assertNotEqual(listed()[0]["file"], first["curry"]["file"])
        (images / listed()[0]["file"]).write_text("picture", "utf-8")
        (images / first["curry"]["file"]).unlink()
        self.assertNotEqual(shown("curry"), f"images/{first['curry']['file']}")
        self.assertEqual(len(list((out / "images").iterdir())), 2)

    def test_build_refuses_folders_it_did_not_make(self) -> None:
        self.write("curry.json")
        for name in ("fonts", "docs"):
            (self.root / name).mkdir()
        (self.root / "docs/index.html").write_text("mine", "utf-8")
        (self.root / "docs/cv.txt").write_text("mine", "utf-8")
        before = {p: p.is_file() and p.read_bytes() for p in self.root.rglob("*")}
        for name in (".", "recipes", "recipes/new", "fonts", "fonts/new", "icons/new", "docs", "..", ".git/x", "index.html", "index.html/x"):
            code, text = self.run_main("build", str(self.root / name))
            self.assertEqual(code, 1, name)
            self.assertIn("cannot build", text)
        self.assertEqual(before, {p: p.is_file() and p.read_bytes() for p in self.root.rglob("*")})
        build({}, self.root / "out")

    def test_usage(self) -> None:
        self.assertEqual(self.run_main()[0], 2)


class GuideTest(unittest.TestCase):
    guide = (HERE / "AGENTS.md").read_text("utf-8")

    def test_example_is_valid(self) -> None:
        example = re.search(r"`recipes/([a-z-]+)\.json`:\n+```json\n(.*?)```", self.guide, re.S)
        assert example
        recipe = json.loads(example[2])
        self.assertEqual(check(recipe, example[1]), [])
        self.assertEqual(warn(recipe), [])

    def test_guide_is_short_and_names_everything(self) -> None:
        self.assertLess(len(self.guide.encode()), 9000)
        names = {*cookbook.CONTAINS, *cookbook.SECTIONS, *cookbook.UNITS, *cookbook.COUNT_UNITS}
        for need, may in (cookbook.RECIPE, cookbook.INGREDIENT, cookbook.PACK, cookbook.STAGE, cookbook.PORTION, cookbook.TASK,
                          cookbook.STEP, cookbook.TIMER, cookbook.ART, cookbook.TIME, cookbook.TAGS, cookbook.MAKES):
            names |= need | may
        self.assertEqual({n for n in names if not re.search(rf"\b{re.escape(n)}\b", self.guide)}, set())


if __name__ == "__main__":
    unittest.main()
