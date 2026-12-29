#!/usr/bin/env python3
"""Check the recipes and build the site. Standard library only.

    python3 cookbook.py check          check every file in recipes/
    python3 cookbook.py build _site    check, then write the site to _site/
    python3 cookbook.py images         list the recipe images still to be made, as JSON with a prompt for each

Exit code 0 on success, 1 when a recipe is invalid. Warnings do not change it. The format is in AGENTS.md.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from reprlib import repr as short
from typing import Any, Iterator, TextIO
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
ASSETS = ("fonts", "icons")  # folders copied to the site as they are
SOURCES = {"recipes", "images", *ASSETS, "testdata", ".git", ".github"}  # folders never to build into
OUTPUT = {"index.html", "recipes.json", "images", *ASSETS}
SCHEMA = 1
KEBAB = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
HEX = re.compile(r"#[0-9a-fA-F]{6}")
TOKEN = re.compile(r"\{([^{}]*)\}")
# Added to every image description, so that all images look alike. Changing it makes every image out of date.
IMAGE_STYLE = ("Professional cookbook photograph. The dish stands alone in the centre of the frame with clear space around "
               "it, seen from a 45 degree angle. The background is one plain, seamless, warm off-white surface. Soft daylight "
               "from the left, one gentle shadow to the right, sharp focus, natural colours. No text, no labels, no people.")
IMAGE_FILE = re.compile(rf"({KEBAB.pattern})-[0-9a-f]{{8}}\.webp")
SECTIONS = ("breakfasts", "brunches", "lunches", "snacks", "dinners", "desserts", "drinks")
# The 14 UK allergens, then other things people avoid. Fixed, so that filters can be trusted.
CONTAINS = {"celery", "crustaceans", "eggs", "fish", "gluten", "lupin", "milk", "molluscs", "mustard",
            "nuts", "peanuts", "sesame", "soya", "sulphites",
            "alcohol", "beef", "caffeine", "meat", "pork", "poultry"}
MAX_BYTES = 200_000
MAX_SECONDS = 604_800  # 7 days
MAX_MINUTES = 525_600  # a year

# unit -> (dimension, size in the dimension's base unit). Metric spoons.
UNITS: dict[str, tuple[str, float]] = {
    "g": ("mass", 1), "kg": ("mass", 1000),
    "ml": ("volume", 1), "cl": ("volume", 10), "l": ("volume", 1000),
    "tsp": ("volume", 5), "tbsp": ("volume", 15),
}
COUNT_UNITS = {"", "clove", "slice", "sprig", "stick", "bunch", "pinch", "dash", "handful", "sheet", "leaf"}

# Object -> (required fields, optional fields)
Spec = tuple[set[str], set[str]]
RECIPE: Spec = ({"schema", "title", "section", "tags", "servings", "time", "ingredients", "stages", "art"},
                {"summary", "source", "equipment", "notes", "sample", "makes"})
TAGS: Spec = ({"cuisine", "contains"}, {"other"})
TIME: Spec = ({"active", "total"}, set())
MAKES: Spec = ({"qty", "name"}, set())
ART: Spec = ({"base", "image"}, set())
INGREDIENT: Spec = ({"id", "name", "qty", "unit"},
                    {"plural", "group", "note", "pack", "buy", "optional", "not_contains"})
PACK: Spec = ({"qty", "unit", "name"}, {"plural"})
STAGE: Spec = ({"id", "name", "prep", "steps"}, {"when", "after"})
PORTION: Spec = ({"id", "ingredient", "qty", "unit"}, {"form", "shared"})
TASK: Spec = ({"id", "task"}, {"timers"})
STEP: Spec = ({"id", "text"}, {"timers", "tip", "until"})
TIMER: Spec = ({"label", "seconds"}, set())

# What ingredients usually contain, as "tags: words". The longest match wins, so a phrase such as "peanut butter"
# hides the words inside it, and an entry without tags lists false friends. Plurals and accents do not matter.
# Indented lines continue the entry above.
FOOD_WORDS = """
milk: milk, butter, buttermilk, cream, creme fraiche, halfandhalf, yogurt, yoghurt, yogourt, cheese, ghee, custard,
    kefir, quark, whey, casein, paneer, labneh, skyr, curd cheese, dairy, dulce de leche, caramel, toffee, fudge,
    butterscotch, tzatziki, raita, cheddar, parmesan, parmigiano, pecorino, grana padano, mozzarella, burrata, feta,
    ricotta, mascarpone, halloumi, brie, camembert, gruyere, emmental, gouda, edam, stilton, manchego, gorgonzola,
    roquefort, comte, raclette, taleggio, fontina, provolone, monterey jack, pepper jack, red leicester, double
    gloucester, wensleydale, cotija, queso, boursin, philadelphia, port salut, goat cheese, goat milk, goat butter,
    goat yogurt, goat curd
gluten: matzo, flour, bread, breadcrumb, panko, toast, crouton, pasta, spaghetti, penne, lasagne, lasagna, macaroni,
    tagliatelle, linguine, fusilli, farfalle, rigatoni, cannelloni, conchiglie, orzo, vermicelli, gnocchi, noodle,
    ramen, udon, soba, couscous, bulgur, bulghur, semolina, wheat, wheatgerm, spelt, rye, barley, farro, freekeh,
    durum, kamut, einkorn, seitan, oat, oatmeal, oatcake, granola, muesli, weetabix, cornflake, corn flake, malt, malt
    vinegar, malt extract, tortilla, wrap, pitta, pita, bagel, baguette, ciabatta, focaccia, sourdough, bun, burger
    bun, hamburger bun, hot dog bun, muffin, crumpet, cracker, cream cracker, biscuit, bourbon biscuit, cookie,
    digestive, wafer, ice cream cone, cake, cornbread, gingerbread, pastry, filo, phyllo, dough, pizza base, pie
    crust, mince pie, stuffing, batter, wonton wrapper, gyoza wrapper, dumpling wrapper, spring roll wrapper, brown
    sauce
gluten milk: naan, shortbread, croissant, horlicks, bechamel
gluten eggs: fettuccine, pappardelle, ravioli, tortellini, ladyfinger, lady finger, sponge finger
gluten milk eggs: brioche, pancake, waffle, yorkshire pudding, madeira cake
gluten soya: soy sauce, soya sauce, shoyu, teriyaki, ponzu, kecap manis, black bean sauce, yellow bean sauce,
    gochujang, doubanjiang
gluten soya sesame: hoisin
gluten celery: marmite
gluten molluscs: oyster sauce
gluten meat: haggis
gluten beef meat: suet
gluten pork meat: black pudding
gluten fish: fish finger, fish cake, fishcake
gluten crustaceans: scampi
gluten fish crustaceans eggs: crab stick, surimi
soya: soy, soya, soybean, tofu, tempeh, edamame, miso, tamari, natto, bean curd, beancurd, dark chocolate, plain
    chocolate, bittersweet chocolate, semisweet chocolate, soya mince, soy mince
milk soya: chocolate, milk chocolate, white chocolate
milk soya nuts: nutella, gianduja
eggs: egg, mayonnaise, mayo, aioli, meringue, tartare sauce, tartar sauce, thousand island, coleslaw, quorn, quorn
    mince, duck egg, hen egg, chicken egg, quail egg, goose egg
eggs milk: hollandaise, bearnaise, ranch dressing
eggs mustard: salad cream
eggs milk fish: caesar dressing
fish: fish, salmon, tuna, cod, haddock, mackerel, sardine, pilchard, anchovy, trout, bass, bream, halibut, plaice,
    sole, pollock, coley, hake, monkfish, kipper, herring, whitebait, sprat, tilapia, basa, snapper, turbot, skate,
    swordfish, mahi, catfish, carp, eel, caviar, roe, taramasalata, bonito, dashi, kimchi, worcestershire sauce,
    worcester sauce, fish sauce, tuna steak, salmon steak, cod steak, halibut steak, swordfish steak, cod liver oil,
    mackerel pate, salmon pate, tuna pate
fish sesame: furikake
fish crustaceans molluscs: seafood
crustaceans molluscs: shellfish, xo sauce
crustaceans: prawn, shrimp, crab, lobster, langoustine, crayfish, crawfish, krill, prawn cracker, shrimp cracker,
    belacan, thai curry paste, red curry paste, green curry paste, laksa paste, tom yum paste
molluscs: mussel, squid, clam, oyster, scallop, octopus, calamari, cuttlefish, cockle, whelk, winkle, abalone, snail,
    escargot
nuts: nut, almond, hazelnut, walnut, cashew, pecan, pistachio, macadamia, marzipan, praline, dukkah
nuts eggs: amaretti, nougat
nuts eggs milk: frangipane
nuts gluten: baklava
nuts milk: pesto
peanuts: peanut, groundnut, ground nut, monkey nut, satay sauce
sesame: sesame, tahini, hummus, houmous, halva, zaatar, gomasio
mustard: mustard, piccalilli
lupin: lupin, lupini, lupin flour
celery: celery, celeriac, vegetable stock, veg stock, vegetable broth, vegetable bouillon, stock cube, stock pot,
    bouillon, mirepoix
sulphites: sulphite, sulfite, dried apricot, golden raisin
alcohol sulphites: wine, prosecco, champagne, cava, cider, hard cider, vermouth, port, sherry, cream sherry, madeira,
    marsala, lillet, dubonnet
alcohol gluten: beer, ale, lager, stout, guinness, shaoxing wine
alcohol: alcohol, vodka, rum, gin, whisky, whiskey, bourbon, scotch, malt whisky, brandy, cognac, armagnac, calvados,
    tequila, mezcal, cachaca, pisco, grappa, kirsch, schnapps, sake, mirin, rice wine, soju, liqueur, triple sec,
    cointreau, grand marnier, curacao, limoncello, campari, aperol, amaretto, chartreuse, absinthe, pastis, pernod,
    ouzo, sambuca, pimms, bitter, maraschino liqueur, sloe gin, chambord, galliano, creme de menthe, creme de cacao,
    creme de cassis, creme de mure, creme de violette
alcohol milk: irish cream, baileys
alcohol eggs milk: eggnog
alcohol eggs: advocaat
alcohol nuts: frangelico, nocino
alcohol caffeine: kahlua, tia maria
caffeine: coffee, espresso, cold brew, tea, matcha, cola, coke, energy drink, guarana, yerba mate
poultry meat: chicken, turkey, duck, goose, quail, pheasant, partridge, guinea fowl, poussin, capon, pigeon, poultry,
    chicken mince, turkey mince, chicken liver, duck liver, chicken sausage, turkey sausage, chicken meatball, turkey
    meatball, turkey bacon, duck bacon, turkey ham, turkey steak, chicken burger, turkey burger, chicken pate, duck
    pate, chicken liver pate
beef meat: beef, steak, rump steak, veal, brisket, sirloin, ribeye, rib eye, oxtail, ox, bresaola, pastrami,
    hamburger, beefburger, beef sausage, beef bacon, tallow, dripping, bone marrow
pork meat: pork, bacon, ham, gammon, pancetta, prosciutto, salami, pepperoni, chorizo, guanciale, lardon, lard, nduja,
    mortadella, speck, jamon, crackling, chipolata, sausage, sausagemeat, frankfurter, hot dog, bratwurst, coppa, char
    siu, pork steak, gammon steak
meat: meat, lamb, mutton, hogget, venison, goat, rabbit, hare, merguez, mince, meatball, kidney, liver, sweetbread,
    pate, gelatine, gelatin, marshmallow, lamb steak, venison steak, lamb sausage, venison sausage
: butter bean, butter lettuce, butter nut squash, cocoa butter, shea butter, apple butter, cream of tartar, cream of coconut, cream
    soda, custard powder, custard apple, milk thistle, water kefir
: rice flour, corn flour, maize flour, masa flour, potato flour, tapioca flour, cassava flour, buckwheat flour,
    chickpea flour, gram flour, coconut flour, quinoa flour, millet flour, sorghum flour, teff flour, chestnut flour,
    plantain flour, banana flour, tiger nut flour, corn tortilla, tortilla chip, corn chip, rice noodle, glass noodle,
    mung bean noodle, sweet potato noodle, buckwheat noodle, konjac noodle, courgette noodle, zucchini noodle, rice
    vermicelli, rice pasta, corn pasta, lentil pasta, chickpea pasta, buckwheat pasta, rice cracker, rice cake,
    lettuce wrap
: egg plant, egg replacer, egg substitute, flax egg, chia egg, crab apple, oyster mushroom, chicken of the wood, hen
    of the wood, beef tomato, kidney bean, lamb lettuce, cauliflower steak, celeriac steak, mushroom pate
: pine nut, water chestnut, tiger nut, corn nut, coco nut, duck sauce, scotch bonnet, bourbon vanilla, bitter melon,
    bitter gourd, bitter orange, bitter lemon
: wine vinegar, rice wine vinegar, sherry vinegar, champagne vinegar, cider vinegar, ginger beer, root beer, ginger
    ale, wine gum
: herbal tea, fruit tea, peppermint tea, mint tea, chamomile tea, camomile tea, ginger tea, rooibos tea, hibiscus tea
"""
PLANTS = {"coconut": "", "rice": "", "hemp": "", "pea": "", "plant": "", "oat": "gluten", "soya": "soya", "soy": "soya",
          "peanut": "peanuts", "nut": "nuts", "almond": "nuts", "cashew": "nuts", "hazelnut": "nuts", "pistachio": "nuts",
          "walnut": "nuts", "pecan": "nuts", "macadamia": "nuts"}
DAIRY = ("milk", "cream", "butter", "yogurt", "yoghurt", "cheese", "ice cream", "creme fraiche")

FLESH = frozenset({"meat", "poultry", "beef", "pork"})
SEAFOOD = frozenset({"fish", "crustaceans", "molluscs"})
VEGETARIAN = FLESH | SEAFOOD
VEGAN = VEGETARIAN | {"milk", "eggs"}
# Words that rule tags out: in an ingredient ("gluten-free flour") and as a claim in tags.other ("Vegan").
WITHOUT = {
    "vegan": VEGAN, "plant based": VEGAN, "vegetarian": VEGETARIAN, "veggie": VEGETARIAN, "pescatarian": FLESH,
    "meat free": VEGETARIAN, "meatless": VEGETARIAN, "chicken free": {"poultry", "meat"}, "beef free": {"beef", "meat"},
    "pork free": {"pork", "meat"}, "fish free": {"fish"}, "shellfish free": {"crustaceans", "molluscs"},
    "gluten free": {"gluten"}, "wheat free": set(), "dairy free": {"milk"}, "milk free": {"milk"}, "lactose free": set(),
    "egg free": {"eggs"}, "eggless": {"eggs"}, "nut free": {"nuts", "peanuts"}, "peanut free": {"peanuts"},
    "soya free": {"soya"}, "soy free": {"soya"}, "sesame free": {"sesame"}, "celery free": {"celery"},
    "mustard free": {"mustard"}, "sulphite free": {"sulphites"}, "sulfite free": {"sulphites"},
    "alcohol free": {"alcohol"}, "non alcoholic": {"alcohol"}, "caffeine free": {"caffeine"},
    "decaf": {"caffeine"}, "decaffeinated": {"caffeine"},
}


def _singular(word: str) -> str:
    """Close enough to match a word with its plural; both sides of a comparison go through it."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("ie"):
        return word[:-2] + "y"
    if word.endswith(("ches", "shes", "sses", "xes", "oes", "uses")):
        return word[:-2]
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")) else word


def singulars(text: str) -> tuple[str, ...]:
    """The words of a text in lower case and singular, without accents or apostrophes."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))
    return tuple(map(_singular, re.findall(r"[a-z0-9]+", re.sub(r"['’]", "", plain))))


FOODS = {singulars(word): frozenset(tags.split()) for tags, _, words in
         (entry.partition(":") for entry in re.split(r"\n(?! )", FOOD_WORDS.strip())) for word in words.split(",")}
FOODS |= {singulars(f"{plant} {dairy}"): frozenset(tags.split()) for plant, tags in PLANTS.items() for dairy in DAIRY}
RULED_OUT = {singulars(words): frozenset(tags) for words, tags in WITHOUT.items()}
LONGEST = max(map(len, FOODS))


def guess_contains(name: str) -> dict[str, str]:
    """The tags an ingredient's name suggests, each with the words that suggest it."""
    guess: dict[str, str] = {}
    name = re.sub(r"half[ -](?:and|&)[ -]half", "halfandhalf", name.casefold())
    for part in re.split(r"[^\w\s'’-]|\b(?:or|and|with|plus)\b", name):
        words = singulars(part)
        found: dict[str, str] = {}
        without: set[str] = set()
        only_rules = True
        n = 0
        while n < len(words):
            for size in range(min(LONGEST, len(words) - n), 0, -1):
                key = words[n:n + size]
                if key in RULED_OUT and words[n + size:n + size + 1] != ("range",):  # "chicken, free range"
                    without |= RULED_OUT[key]
                    break
                if key in FOODS:
                    found |= dict.fromkeys(FOODS[key], " ".join(key))
                    only_rules = False
                    break
            else:
                size, only_rules = 1, False
            n += size
        # "flour (gluten-free)": a part that only rules things out is about what came before it.
        if only_rules:
            guess, found = {}, guess
        guess |= {t: w for t, w in found.items() if t not in without}
    return guess


def _number(x: Any) -> bool:
    return type(x) in (int, float) and 0 < x <= 1_000_000


def _whole(x: Any, most: int) -> bool:
    return type(x) is int and 0 < x <= most


def _text(x: Any) -> bool:
    return isinstance(x, str) and bool(x.strip())


def _among(x: Any, options: Any) -> bool:
    return isinstance(x, str) and x in options


def _different(x: Any) -> bool:
    return isinstance(x, list) and all(map(_text, x)) and len(set(x)) == len(x)


def _https(source: str) -> bool:
    try:
        url = urlsplit(source)
        return url.scheme == "https" and bool(url.hostname) and url.port != 0 and not re.search(r"\s", source)
    except ValueError:
        return False


def _base(qty: float, unit: str) -> tuple[str, float]:
    """Quantity as (dimension, amount), so 1 tbsp and 3 tsp compare equal."""
    dimension, size = UNITS.get(unit, (f"count:{unit}", 1))
    return dimension, qty * size


def check(recipe: Any, recipe_id: str) -> list[str]:
    """Every problem in one recipe, in plain words. Empty means valid."""
    out: list[str] = []
    ids: Counter[str] = Counter()

    def fields(obj: Any, spec: Spec, where: str) -> bool:
        if not isinstance(obj, dict):
            out.append(f"{where}: must be an object")
            return False
        need, may = spec
        out.extend(f"{where}: missing '{k}'" for k in sorted(need - obj.keys()))
        out.extend(f"{where}: unknown field '{k}'" for k in sorted(obj.keys() - need - may))
        if "id" in need & obj.keys():
            if isinstance(obj["id"], str) and KEBAB.fullmatch(obj["id"]):
                ids[obj["id"]] += 1
            else:
                out.append(f"{where}: id must be lower-case words joined by hyphens")
        return need <= obj.keys()

    def texts(obj: dict[str, Any], names: str, where: str) -> None:
        out.extend(f"{where}: '{k}' must be non-empty text"
                   for k in names.split() if k in obj and not _text(obj[k]))

    def flags(obj: dict[str, Any], names: str, where: str) -> None:
        out.extend(f"{where}: '{k}' must be true or false"
                   for k in names.split() if k in obj and not isinstance(obj[k], bool))

    def items(obj: dict[str, Any], key: str, where: str, empty: bool = False) -> Iterator[tuple[str, Any]]:
        if key not in obj:
            return
        value = obj[key]
        if not isinstance(value, list) or (not value and not empty):
            out.append(f"{where}'{key}' must be a {'list' if empty else 'non-empty list'}")
            return
        for n, item in enumerate(value, 1):
            name = item.get("id") if isinstance(item, dict) else None
            yield f"{where}{key.removesuffix('s')} {name if _text(name) else n}", item

    def amount(obj: dict[str, Any], where: str) -> bool:
        good = True
        if not _among(obj["unit"], UNITS.keys() | COUNT_UNITS):
            out.append(f"{where}: unknown unit {short(obj['unit'])}")
            good = False
        if obj["qty"] is not None and not _number(obj["qty"]):
            out.append(f"{where}: qty must be a number above 0 and up to a million, or null for 'to taste'")
            good = False
        return good

    def timers(obj: dict[str, Any], where: str) -> None:
        for at, t in items(obj, "timers", f"{where}: "):
            if fields(t, TIMER, at):
                texts(t, "label", at)
                if not _whole(t["seconds"], MAX_SECONDS):
                    out.append(f"{at}: seconds must be a whole number from 1 to {MAX_SECONDS}")

    if not KEBAB.fullmatch(recipe_id):
        out.append(f"recipe id '{recipe_id}' (the file name) must be lower-case words joined by hyphens")
    try:
        size = len(json.dumps(recipe, ensure_ascii=False, allow_nan=False).encode())
    except (ValueError, TypeError, RecursionError):
        return out + ["recipe: holds something JSON cannot: NaN, half a character, a huge number or very deep nesting"]
    if size > MAX_BYTES:
        return out + [f"recipe: larger than {MAX_BYTES} bytes"]
    if not fields(recipe, RECIPE, "recipe"):
        return out
    if type(recipe["schema"]) is not int or recipe["schema"] != SCHEMA:
        out.append(f"recipe: schema must be {SCHEMA}")
    texts(recipe, "title summary source", "recipe")
    flags(recipe, "sample", "recipe")
    source = recipe.get("source")
    if isinstance(source, str) and source.strip().lower().startswith("http") and not _https(source):
        out.append("recipe: a source that starts with http must be a valid https address")
    for key in ("equipment", "notes"):
        if key in recipe and not (isinstance(recipe[key], list) and all(map(_text, recipe[key]))):
            out.append(f"recipe: '{key}' must be a list of text")
    if not _among(recipe["section"], SECTIONS):
        out.append(f"recipe: section must be one of {', '.join(SECTIONS)}")
    if not _whole(recipe["servings"], 100):
        out.append("recipe: servings must be a whole number from 1 to 100")
    if fields(recipe["time"], TIME, "time"):
        active, total = recipe["time"]["active"], recipe["time"]["total"]
        if not (_whole(active, MAX_MINUTES) and _whole(total, MAX_MINUTES) and active <= total):
            out.append("time: active and total must be whole minutes above 0, and active cannot exceed total")
    if "makes" in recipe and fields(recipe["makes"], MAKES, "makes"):
        texts(recipe["makes"], "name", "makes")
        if not _number(recipe["makes"]["qty"]):
            out.append("makes: qty must be a number above 0 and up to a million")
    if fields(recipe["art"], ART, "art"):
        texts(recipe["art"], "image", "art")
        if not isinstance(recipe["art"]["base"], str) or not HEX.fullmatch(recipe["art"]["base"]):
            out.append("art: base must be a colour like #d9531e")

    contains: set[str] | None = None  # None when unusable, so that one mistake gives one message
    if fields(recipe["tags"], TAGS, "tags"):
        tags = recipe["tags"]
        good = {k: v for k, v in tags.items() if k in TAGS[0] | TAGS[1] and _different(v)}
        out.extend(f"tags: '{k}' must be a list of different texts" for k in ("cuisine", "contains", "other")
                   if k in tags and k not in good)
        if "contains" in good:
            if odd := sorted(set(good["contains"]) - CONTAINS):
                out.append(f"tags: contains has {odd}; allowed are {sorted(CONTAINS)}")
            else:
                contains = set(good["contains"])
        free = good.get("cuisine", []) + good.get("other", [])
        out.extend(f"tags: {t!r} has spaces around it" for t in free if t != t.strip())
        out.extend(f"tags: the same tag is spelled {a!r} and {b!r}; use one"
                   for a, b in _respelled(free))
        for claim in good.get("other", []):
            if clash := sorted(RULED_OUT.get(singulars(claim), frozenset()) & (contains or set())):
                out.append(f"tags: '{claim}' contradicts {', '.join(clash)} in contains")
    for part in sorted({"beef", "pork", "poultry"} & (contains or set())):
        if contains is not None and "meat" not in contains:
            out.append(f"tags: {part} also needs 'meat' in contains")

    known: set[str] = set()                 # every ingredient id, also of those with mistakes
    bought: dict[str, dict[str, Any]] = {}  # the ones whose amounts can be used
    for at, ing in items(recipe, "ingredients", ""):
        complete = fields(ing, INGREDIENT, at)
        if not isinstance(ing, dict):
            continue
        if isinstance(ing.get("id"), str):
            known.add(ing["id"])
        texts(ing, "name plural group note", at)
        flags(ing, "buy optional", at)
        excused = ing.get("not_contains", [])
        if not _different(excused) or not set(excused) <= CONTAINS or ("not_contains" in ing and not excused):
            out.append(f"{at}: not_contains must be a list of tags from {sorted(CONTAINS)}")
        elif contains is not None and _text(ing.get("name")):
            missing = {t: w for t, w in guess_contains(ing["name"]).items() if t not in contains | set(excused)}
            if missing:
                out.append(f"{at}: '{', '.join(sorted(set(missing.values())))}' usually contains "
                           f"{', '.join(sorted(missing))}; add that to tags.contains or, if this product has none, "
                           "to the ingredient's not_contains")
        if not complete or not amount(ing, at) or not isinstance(ing["id"], str):
            continue
        bought[ing["id"]] = ing
        if ing["unit"] == "" and ing["qty"] is not None and "plural" not in ing:
            out.append(f"{at}: counted in whole items, so it needs a 'plural'")
        if "pack" in ing and fields(ing["pack"], PACK, f"{at} pack"):
            p = ing["pack"]
            texts(p, "name plural", f"{at} pack")
            if amount(p, f"{at} pack"):
                if p["qty"] is None or ing["qty"] is None:
                    out.append(f"{at} pack: pack and ingredient both need a qty")
                elif _base(1, p["unit"])[0] != _base(1, ing["unit"])[0]:
                    out.append(f"{at} pack: unit does not match the ingredient's")

    portions: dict[str, tuple[int, str]] = {}  # id -> number and name of its stage, also of those with mistakes
    broken: set[str] = set()                   # ingredients with a portion that cannot be added up
    used: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    tokens: list[tuple[str, int, str]] = []
    earlier: list[str] = []                    # ids of the stages so far
    for number, (at, stage) in enumerate(items(recipe, "stages", "")):
        fields(stage, STAGE, at)
        if not isinstance(stage, dict):
            continue
        texts(stage, "name when", at)
        if "after" in stage and not (_different(stage["after"]) and set(stage["after"]) <= set(earlier)):
            out.append(f"{at}: 'after' must be a list of different ids of earlier stages ({', '.join(earlier) or 'none yet'})")
        if isinstance(stage.get("id"), str):
            earlier.append(stage["id"])
        for where, p in items(stage, "prep", f"{at}: ", empty=True):
            if isinstance(p, dict) and "task" in p:
                fields(p, TASK, where)
                texts(p, "task", where)
                timers(p, where)
                continue
            complete = fields(p, PORTION, where)
            if not isinstance(p, dict):
                continue
            texts(p, "form", where)
            flags(p, "shared", where)
            if isinstance(p.get("id"), str):
                portions.setdefault(p["id"], (number, str(stage.get("name"))))
            i = p.get("ingredient")
            if "ingredient" in p and not _among(i, known):
                out.append(f"{where}: no ingredient has the id {short(i)}")
            elif isinstance(i, str):
                if not complete or not amount(p, where):
                    broken.add(i)
                if p.get("shared") is True and all(q.get("shared") is True for q in used[i]):
                    out.append(f"{where}: a shared portion needs an earlier portion of {i} that is not shared")
                used[i].append(p)
        for where, step in items(stage, "steps", f"{at}: "):
            fields(step, STEP, where)
            if not isinstance(step, dict):
                continue
            texts(step, "text tip until", where)
            timers(step, where)
            out.extend(f"{where}: portions go in 'text', not '{k}'" for k in ("tip", "until") if "{" in str(step.get(k, "")))
            text = step["text"] if isinstance(step.get("text"), str) else ""
            if re.search(r"[{}]", TOKEN.sub("", text)):
                out.append(f"{where}: unmatched brace")
            tokens.extend((where, number, token) for token in TOKEN.findall(text))

    for where, number, token in tokens:
        if token in portions:
            if portions[token][0] > number:
                out.append(f"{where}: {{{token}}} is not prepped until the later stage '{portions[token][1]}'")
        elif token in known:
            mine = ", ".join(str(p.get("id")) for p in used[token]) or "it has none yet"
            out.append(f"{where}: {{{token}}} is an ingredient; use the id of one of its portions ({mine})")
        else:
            out.append(f"{where}: no portion has the id '{token}'")
    out.extend(f"id '{i}' is used {n} times; ids must be unique in a recipe" for i, n in ids.items() if n > 1)
    mentions = Counter(token for *_, token in tokens)
    for i in portions:
        if mentions[i] == 0:
            out.append(f"prep {i}: prepped but no step uses {{{i}}}")
        elif mentions[i] > 1:
            out.append(f"prep {i}: used in {mentions[i]} places; split it into one portion per use")
    out.extend(f"ingredient {i}: on the shopping list but never prepped" for i in sorted(known - used.keys()))
    out.extend(f"ingredient {i}: {problem}" for i, ing in bought.items()
               if i in used and i not in broken and (problem := _adds_up(ing, used[i])))
    return out


def _adds_up(ing: dict[str, Any], parts: list[dict[str, Any]]) -> str | None:
    """What is wrong between an ingredient's total and its portions, if anything."""
    measured = [p for p in parts if p["qty"] is not None]
    counted = [p for p in measured if p.get("shared") is not True]
    if ing["qty"] is None:
        return "its total is null, so its portions must be null too" if measured else None
    if not counted:
        return "has a total, so it needs a measured portion that is not shared"
    dimension, size = _base(1, ing["unit"])
    if any(_base(1, p["unit"])[0] != dimension for p in measured):
        return "portions and total use units that cannot be compared"

    def shown(base: float) -> str:
        return f"{base / size:.10g} {ing['unit']}".strip()

    total = ing["qty"] * size
    added = sum(_base(p["qty"], p["unit"])[1] for p in counted)
    if not math.isclose(added, total, rel_tol=1e-6):
        return f"portions add up to {shown(added)}, but the shopping list has {shown(total)}"
    most = max(_base(p["qty"], p["unit"])[1] for p in measured)
    if most > total * (1 + 1e-6):
        return f"a shared portion is {shown(most)}, more than the total of {shown(total)}"
    return None


def _respelled(tags: list[str]) -> list[tuple[str, str]]:
    """Pairs of tags that differ only in capitals: the first spelling, and the other one."""
    first: dict[str, str] = {}
    return [(a, t) for t in dict.fromkeys(tags) if (a := first.setdefault(t.strip().casefold(), t)).strip() != t.strip()]


_FRACTION = "[½¼¾⅓⅔⅛]"
_COUNT = (rf"(?:\d[\d.,/–-]*\s*{_FRACTION}?|{_FRACTION}|half an?|one|two|three|four|five|six|seven|eight|nine|ten"
          r"|an?(?=\s+\w+\s+(?:of|more)\b))")
_MEASURE = (r"(?:g|kg|ml|cl|l|gram(?:me)?s?|kilo(?:gram)?s?|(?:milli)?lit(?:re|er)s?|tsps?|teaspoons?|tbsps?|tablespoons?"
            r"|(?:fl\.?\s*)?oz|(?:fluid )?ounces?|lbs?|pounds?|cups?|pints?|quarts?)")
_PIECES = r"(?:cloves?|slices?|sprigs?|sticks?|bunch(?:es)?|pinch(?:es)?|dash(?:es)?|handfuls?|sheets?|leaf|leaves)"
# "a 900 g loaf tin" and "30 g balls" are sizes, but "a 400 g tin of tomatoes" is an amount.
_SIZE = (r"(?!(?:[\s-]+\w+)?[\s-]+(?:tin|pan|saucepan|casserole|dish|bowl|jug|jar|mould|mold|glass|basin|bottle|ball|piece"
         r"|portion|chunk|patt(?:y|ie))s?\b(?!\s+of\b))")
PLAIN_QTY = re.compile(rf"(?<![\w.,/–-])(?:{_COUNT}\s*{_MEASURE}\b{_SIZE}|(?<!into ){_COUNT}\s*{_PIECES}\b)", re.I)


def warn(recipe: dict[str, Any]) -> list[str]:
    """Things in a valid recipe that are probably mistakes: amounts in plain text, which never scale."""
    texts = [(f"step {s['id']}", f"{s['text']} | {s.get('tip', '')} | {s.get('until', '')}") for stage in recipe["stages"] for s in stage["steps"]]
    texts += [(f"prep {p['id']}", p["task"]) for stage in recipe["stages"] for p in stage["prep"] if "task" in p]
    return [f"{where}: '{found[0]}' is plain text, so it will not change with the servings; make it a portion"
            for where, text in texts for found in PLAIN_QTY.finditer(text)]


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = Counter(k for k, _ in pairs)
    if twice := [k for k, n in keys.items() if n > 1]:
        raise ValueError(f"field written twice: {', '.join(twice)}")
    return dict(pairs)


def load(folder: Path) -> tuple[dict[str, Any], dict[str, list[str]]]:
    """Every valid recipe in a folder by id, and the problems of everything else by file name."""
    recipes: dict[str, Any] = {}
    problems: dict[str, list[str]] = {}
    spellings: dict[str, tuple[str, str]] = {}  # tag without capitals -> tag and the file that had it first
    try:
        paths = sorted(p for p in folder.iterdir() if not p.name.startswith("."))
    except OSError as error:
        return {}, {folder.name: [str(error)]}
    for path in paths:
        recipe = None
        if path.suffix != ".json" or not path.is_file():
            found = ["only recipe files with a name like lemon-cake.json belong here, with no folders"]
        else:
            try:
                recipe = json.loads(path.read_text("utf-8"), object_pairs_hook=_no_duplicates)
                found = check(recipe, path.stem)
            except (OSError, ValueError) as error:
                found = [str(error)]
            except RecursionError:
                found = ["nested too deep"]
        if not found and recipe is not None:
            for tag in recipe["tags"]["cuisine"] + recipe["tags"].get("other", []):
                first, file = spellings.setdefault(tag.casefold(), (tag, path.name))
                if first != tag:
                    found.append(f"tags: '{tag}' in {path.name} is spelled '{first}' in {file}; use one spelling")
        if found:
            problems[path.name] = found
        else:
            recipes[path.stem] = recipe
    return recipes, problems


def image_prompt(recipe: dict[str, Any]) -> str:
    return f"{recipe['art']['image'].strip()} {IMAGE_STYLE}"


def image_name(recipe_id: str, recipe: dict[str, Any]) -> str:
    """The file of a recipe's image. A new description or style gives a new name, so an old image is never mistaken for it."""
    return f"{recipe_id}-{hashlib.sha256(image_prompt(recipe).encode()).hexdigest()[:8]}.webp"


def find_images(recipes: dict[str, Any], folder: Path) -> tuple[dict[str, str], dict[str, str]]:
    """The image to show for each recipe that has one, and the file name of each image still to be made.

    Until its new image is made, a recipe keeps showing the old one.
    """
    old: dict[str, str] = {}
    for path in sorted(folder.iterdir()) if folder.is_dir() else ():
        if found := IMAGE_FILE.fullmatch(path.name):
            old[found[1]] = path.name
    wanted = {i: image_name(i, r) for i, r in recipes.items()}
    missing = {i: name for i, name in wanted.items() if not (folder / name).is_file()}
    return {i: old[i] if i in missing else name for i, name in wanted.items() if i in old}, missing


def build(recipes: dict[str, Any], out: Path) -> None:
    """Write the site. Only into a new or empty folder, or one that holds nothing but an earlier build."""
    out = out.resolve()
    inside = out.relative_to(ROOT).parts if out.is_relative_to(ROOT) else ("elsewhere",)
    if not inside or inside[0] in SOURCES or ROOT.is_relative_to(out):
        raise ValueError(f"{out} is part of the source; use a folder such as _site")
    if out.is_dir() and any(p.name not in OUTPUT and not p.name.startswith(".") for p in out.iterdir()):
        raise ValueError(f"{out} holds other files; use a new folder such as _site")
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "index.html", out / "index.html")
    for name in ASSETS:
        if (ROOT / name).is_dir():
            shutil.copytree(ROOT / name, out / name, dirs_exist_ok=True)
    shutil.rmtree(out / "images", ignore_errors=True)
    shown, _ = find_images(recipes, ROOT / "images")
    if shown:
        (out / "images").mkdir()
    for recipe_id, name in shown.items():
        shutil.copyfile(ROOT / "images" / name, out / "images" / name)
        recipe = recipes[recipe_id]
        recipes = {**recipes, recipe_id: {**recipe, "art": {**recipe["art"], "file": f"images/{name}"}}}
    (out / "recipes.json").write_text(json.dumps(recipes, ensure_ascii=False, separators=(",", ":")), "utf-8")


def _report(kind: str, name: str, found: list[str], file: TextIO | None = None) -> None:
    text = "\n".join([f"{kind} {name}", *(f"     - {p}" for p in found)])
    print(text.encode("utf-8", "backslashreplace").decode(), file=file)


def main(argv: list[str]) -> int:
    if argv not in (["check"], ["images"]) and not (len(argv) == 2 and argv[0] == "build"):
        print(__doc__, file=sys.stderr)
        return 2
    recipes, problems = load(ROOT / "recipes")
    for name, found in problems.items():
        _report("FAIL", name, found, sys.stderr if argv == ["images"] else None)
    _, missing = find_images(recipes, ROOT / "images")
    if argv == ["images"]:
        print(json.dumps([{"id": i, "file": name, "prompt": image_prompt(recipes[i])} for i, name in missing.items()],
                         ensure_ascii=False, indent=2))
        return 1 if problems else 0
    for recipe_id, recipe in recipes.items():
        found = warn(recipe)
        if recipe_id in missing:
            found.append(f"no image for this description yet: images/{missing[recipe_id]}")
        if found:
            _report("warn", f"{recipe_id}.json", found)
    print(f"{len(recipes)} valid, {len(problems)} invalid")
    if problems:
        return 1
    if argv[0] == "build":
        try:
            build(recipes, Path(argv[1]))
        except (OSError, ValueError) as error:
            print(f"cannot build: {error}")
            return 1
        print(f"site written to {argv[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
