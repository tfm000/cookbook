#!/usr/bin/env python3
"""Check the recipes and build the site. Standard library only.

    python3 cookbook.py check          check every file in recipes/
    python3 cookbook.py build _site    check, then write the site to _site/

Exit code 0 on success, 1 when a recipe is invalid. The format is in AGENTS.md.
"""
from __future__ import annotations

import json
import math
import re
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parent
SCHEMA = 1
KEBAB = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
HEX = re.compile(r"#[0-9a-fA-F]{6}")
TOKEN = re.compile(r"\{([^{}]*)\}")
RESERVED = {"settings", "sidebar", "customize", "upgrade", "downloads"}
VESSELS = {"pan", "bowl", "tray", "plate"}
SHAPES = {"chunk", "leaf", "ring", "dot", "drizzle", "strip"}
SECTIONS = ("breakfasts", "brunches", "lunches", "snacks", "dinners", "desserts", "drinks")
# The 14 UK allergens, then other things people avoid. Fixed, so that filters can be trusted.
CONTAINS = {"celery", "crustaceans", "eggs", "fish", "gluten", "lupin", "milk", "molluscs", "mustard",
            "nuts", "peanuts", "sesame", "soya", "sulphites", "alcohol", "beef", "caffeine", "pork"}
MAX_BYTES = 200_000

# unit -> (dimension, size in the dimension's base unit). Metric spoons.
UNITS: dict[str, tuple[str, float]] = {
    "g": ("mass", 1), "kg": ("mass", 1000),
    "ml": ("volume", 1), "l": ("volume", 1000),
    "tsp": ("volume", 5), "tbsp": ("volume", 15),
}
COUNT_UNITS = {"", "clove", "slice", "sprig", "stick", "bunch", "pinch", "handful", "sheet", "leaf"}

RECIPE = ({"schema", "title", "section", "tags", "servings", "time", "ingredients", "stages"},
          {"summary", "source", "equipment", "notes", "art", "sample"})
INGREDIENT = ({"id", "name", "qty", "unit"}, {"plural", "group", "note", "pack", "buy", "optional"})
STAGE = ({"id", "name", "prep", "steps"}, {"when"})
PREP = ({"id", "ingredient", "qty", "unit"}, {"form"})
TASK = ({"id", "task"}, {"timers"})
STEP = ({"id", "text"}, {"timers", "tip"})


def _number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0


def _text(x: Any) -> bool:
    return isinstance(x, str) and bool(x.strip())


def _base(qty: float, unit: str) -> tuple[str, float]:
    """Quantity as (dimension, amount), so 1 tbsp and 3 tsp compare equal."""
    dimension, size = UNITS.get(unit, (f"count:{unit}", 1))
    return dimension, qty * size


def check(recipe: Any, recipe_id: str) -> list[str]:
    """Every problem in one recipe, in plain words. Empty means valid."""
    out: list[str] = []
    ids: Counter[str] = Counter()

    def fields(obj: Any, spec: tuple[set[str], set[str]], where: str) -> bool:
        if not isinstance(obj, dict):
            out.append(f"{where}: must be an object")
            return False
        need, may = spec
        out.extend(f"{where}: missing '{k}'" for k in sorted(need - obj.keys()))
        out.extend(f"{where}: unknown field '{k}'" for k in sorted(obj.keys() - need - may))
        if "id" in need:
            i = obj.get("id")
            if not isinstance(i, str) or not KEBAB.fullmatch(i):
                out.append(f"{where}: id must be lower-case words joined by hyphens")
            else:
                ids[i] += 1
        return need <= obj.keys()

    def texts(obj: dict[str, Any], names: str, where: str) -> None:
        out.extend(f"{where}: '{k}' must be non-empty text"
                   for k in names.split() if k in obj and not _text(obj[k]))

    def items(obj: dict[str, Any], key: str, where: str, empty: bool = False) -> Iterator[tuple[str, Any]]:
        value = obj.get(key, [])
        if not isinstance(value, list) or (not value and not empty):
            out.append(f"{where}: '{key}' must be a {'list' if empty else 'non-empty list'}")
            return
        for n, item in enumerate(value, 1):
            name = item.get("id") if isinstance(item, dict) else None
            yield f"{where}{key} {name or n}", item

    def amount(obj: dict[str, Any], where: str) -> bool:
        qty, unit = obj["qty"], obj["unit"]
        if not isinstance(unit, str) or (unit not in UNITS and unit not in COUNT_UNITS):
            out.append(f"{where}: unknown unit {unit!r}")
            return False
        if qty is not None and not _number(qty):
            out.append(f"{where}: qty must be a number above 0, or null for 'to taste'")
            return False
        return True

    def timers(obj: dict[str, Any], where: str) -> None:
        if "timers" not in obj:
            return
        for at, t in items(obj, "timers", f"{where} "):
            if fields(t, ({"label", "seconds"}, set()), at):
                texts(t, "label", at)
                s = t["seconds"]
                if not isinstance(s, int) or isinstance(s, bool) or not 0 < s <= 172_800:
                    out.append(f"{at}: seconds must be a whole number from 1 to 172800")

    if not KEBAB.fullmatch(recipe_id) or recipe_id in RESERVED or recipe_id.startswith("comment-"):
        out.append(f"recipe id '{recipe_id}' must be lower-case words joined by hyphens, and not a reserved word")
    if not fields(recipe, RECIPE, "recipe"):
        return out
    if len(json.dumps(recipe, ensure_ascii=False).encode()) > MAX_BYTES:
        out.append(f"recipe: larger than {MAX_BYTES} bytes")
    if recipe["schema"] != SCHEMA:
        out.append(f"recipe: schema must be {SCHEMA}")
    texts(recipe, "title summary source", "recipe")
    for key in ("equipment", "notes"):
        if key in recipe and not (isinstance(recipe[key], list) and all(map(_text, recipe[key]))):
            out.append(f"recipe: '{key}' must be a list of text")
    if recipe["section"] not in SECTIONS:
        out.append(f"recipe: section must be one of {', '.join(SECTIONS)}")
    if fields(recipe["tags"], ({"cuisine", "contains"}, {"other"}), "tags"):
        for key, tags in recipe["tags"].items():
            if not (isinstance(tags, list) and all(map(_text, tags)) and len(set(tags)) == len(tags)):
                out.append(f"tags: '{key}' must be a list of different texts")
            elif key == "contains" and (odd := sorted(set(tags) - CONTAINS)):
                out.append(f"tags: contains has {odd}; allowed are {sorted(CONTAINS)}")
    if "sample" in recipe and not isinstance(recipe["sample"], bool):
        out.append("recipe: 'sample' must be true or false")
    s = recipe["servings"]
    if not isinstance(s, int) or isinstance(s, bool) or not 1 <= s <= 100:
        out.append("recipe: servings must be a whole number from 1 to 100")
    if fields(recipe["time"], ({"active", "total"}, set()), "time"):
        active, total = recipe["time"]["active"], recipe["time"]["total"]
        if not (_number(active) and _number(total) and active <= total):
            out.append("time: active and total are minutes, and active cannot exceed total")
    if "art" in recipe and fields(recipe["art"], ({"vessel", "base", "bits"}, set()), "art"):
        art = recipe["art"]
        bits = art["bits"]
        if art["vessel"] not in VESSELS:
            out.append(f"art: vessel must be one of {sorted(VESSELS)}")
        if not isinstance(art["base"], str) or not HEX.fullmatch(art["base"]):
            out.append("art: base must be a colour like #d9531e")
        if not isinstance(bits, list) or not all(
                isinstance(b, dict) and b.keys() == {"shape", "color"} and b["shape"] in SHAPES
                and isinstance(b["color"], str) and HEX.fullmatch(b["color"]) for b in bits):
            out.append(f"art: each bit is a shape from {sorted(SHAPES)} and a colour like #3f8f3a")

    bought: dict[str, dict[str, Any]] = {}
    for at, ing in items(recipe, "ingredients", ""):
        if not fields(ing, INGREDIENT, at):
            continue
        texts(ing, "name plural group note", at)
        for key in ("buy", "optional"):
            if key in ing and not isinstance(ing[key], bool):
                out.append(f"{at}: '{key}' must be true or false")
        if amount(ing, at) and isinstance(ing["id"], str):
            bought[ing["id"]] = ing
            if "pack" in ing and fields(ing["pack"], ({"qty", "unit", "name"}, set()), f"{at} pack"):
                p = ing["pack"]
                texts(p, "name", f"{at} pack")
                if amount(p, f"{at} pack"):
                    if p["qty"] is None or ing["qty"] is None:
                        out.append(f"{at} pack: pack and ingredient both need a qty")
                    elif _base(1, p["unit"])[0] != _base(1, ing["unit"])[0]:
                        out.append(f"{at} pack: unit does not match the ingredient's")

    portions: dict[str, dict[str, Any]] = {}
    seen: set[str] = set()
    used: defaultdict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    mentions: Counter[str] = Counter()
    for at, stage in items(recipe, "stages", ""):
        if not fields(stage, STAGE, at):
            continue
        texts(stage, "name when", at)
        for where, p in items(stage, "prep", f"{at}: ", empty=True):
            if isinstance(p, dict) and "task" in p:
                if fields(p, TASK, where):
                    texts(p, "task", where)
                    timers(p, where)
            elif fields(p, PREP, where):
                texts(p, "form", where)
                if not isinstance(p["ingredient"], str) or p["ingredient"] not in bought:
                    out.append(f"{where}: no valid ingredient called {p['ingredient']!r}")
                elif amount(p, where) and isinstance(p["id"], str):
                    portions[p["id"]] = p
                    seen.add(p["id"])
                    used[p["ingredient"]].append((where, p))
        for where, step in items(stage, "steps", f"{at}: "):
            if not fields(step, STEP, where):
                continue
            texts(step, "text tip", where)
            timers(step, where)
            if "{" in str(step.get("tip", "")):
                out.append(f"{where}: portions go in 'text', not 'tip'")
            text = step["text"] if isinstance(step["text"], str) else ""
            if "{" in TOKEN.sub("", text) or "}" in TOKEN.sub("", text):
                out.append(f"{where}: unmatched brace")
            for token in TOKEN.findall(text):
                if token not in seen:
                    later = "is not prepped until a later stage" if token in ids else "is not a prep item so far"
                    out.append(f"{where}: {{{token}}} {later}")
                mentions[token] += 1

    out.extend(f"id '{i}' is used {n} times; ids must be unique in a recipe" for i, n in ids.items() if n > 1)
    for i, p in portions.items():
        n = mentions[i]
        if n == 0:
            out.append(f"prep {i}: prepped but no step uses {{{i}}}")
        elif n > 1 and p["qty"] is not None:
            out.append(f"prep {i}: used in {n} places; split it into one portion per use")
    for i, ing in bought.items():
        parts = used[i]
        if not parts:
            out.append(f"ingredient {i}: on the shopping list but never prepped")
            continue
        if ing["qty"] is None or any(p["qty"] is None for _, p in parts):
            if ing["qty"] is not None or any(p["qty"] is not None for _, p in parts):
                out.append(f"ingredient {i}: use null for its total and all its portions, or for none")
            continue
        dimension, total = _base(ing["qty"], ing["unit"])
        amounts = [_base(p["qty"], p["unit"]) for _, p in parts]
        if any(d != dimension for d, _ in amounts):
            out.append(f"ingredient {i}: portions and total use units that cannot be compared")
        elif not math.isclose(sum(a for _, a in amounts), total, rel_tol=1e-6):
            out.append(f"ingredient {i}: portions add up to {sum(a for _, a in amounts):g}, "
                       f"but the shopping list has {total:g} (in {dimension.replace('count:', '') or 'items'} base units)")
    return out


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = Counter(k for k, _ in pairs)
    if twice := [k for k, n in keys.items() if n > 1]:
        raise ValueError(f"field written twice: {', '.join(twice)}")
    return dict(pairs)


def load(folder: Path) -> tuple[dict[str, Any], dict[str, list[str]]]:
    """Every recipe in a folder by id, and the problems of the invalid ones by file name."""
    recipes: dict[str, Any] = {}
    problems: dict[str, list[str]] = {}
    for path in sorted(folder.glob("*.json")):
        try:
            recipe = json.loads(path.read_text("utf-8"), object_pairs_hook=_no_duplicates)
            found = check(recipe, path.stem)
        except (OSError, ValueError) as error:
            found = [str(error)]
        if found:
            problems[path.name] = found
        else:
            recipes[path.stem] = recipe
    return recipes, problems


def build(recipes: dict[str, Any], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "index.html", out / "index.html")
    (out / "recipes.json").write_text(json.dumps(recipes, ensure_ascii=False, separators=(",", ":")), "utf-8")


def main(argv: list[str]) -> int:
    if argv != ["check"] and not (len(argv) == 2 and argv[0] == "build"):
        print(__doc__, file=sys.stderr)
        return 2
    recipes, problems = load(ROOT / "recipes")
    for name, found in problems.items():
        print(f"FAIL {name}", *(f"     - {p}" for p in found), sep="\n")
    print(f"{len(recipes)} valid, {len(problems)} invalid")
    if problems:
        return 1
    if argv[0] == "build":
        build(recipes, Path(argv[1]))
        print(f"site written to {argv[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
