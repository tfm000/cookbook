# Cook book: guide for agents

Each recipe is one file, `recipes/<recipe-id>.json`. The file name is its address on the site: lower-case words joined by hyphens, never renamed. Nothing else belongs in `recipes/`. Its image is in `images/`.

## Add or change a recipe

1. Start from the example below. When editing, change only what was asked and keep existing ids: ticks are saved by id.
2. Run `python3 cookbook.py check`. Fix every error (`FAIL`), and every `warn` unless the text is right as it is.
3. Commit. A push to `main` publishes the site; a pull request only runs the checks.

If the source leaves out something that matters (an amount, a time), ask, or say what you assumed. Never invent quantities silently. The repository is public: no personal details.

## Example

`recipes/shortbread.json`:

```json
{
  "schema": 1, "title": "Shortbread", "section": "snacks",
  "tags": {"cuisine": ["Britain"], "contains": ["gluten", "milk"], "other": ["Baking"]},
  "art": {"base": "#e3b873", "image": "A small stack of pale golden shortbread fingers on a plate, dusted with caster sugar."},
  "servings": 8, "makes": {"qty": 16, "name": "fingers"}, "time": {"active": 15, "total": 60},
  "ingredients": [
    {"id": "butter", "name": "soft butter", "qty": 200, "unit": "g", "group": "Dairy"},
    {"id": "sugar", "name": "caster sugar", "qty": 100, "unit": "g", "group": "Baking"},
    {"id": "flour", "name": "plain flour", "qty": 300, "unit": "g", "group": "Baking"}
  ],
  "stages": [{
    "id": "bake", "name": "Mix and bake",
    "prep": [
      {"id": "heat-oven", "task": "Heat the oven to 180 °C, 160 °C fan, gas mark 4. Line a 20 cm square tin"},
      {"id": "butter-all", "ingredient": "butter", "qty": 200, "unit": "g", "form": "cubed"},
      {"id": "sugar-dough", "ingredient": "sugar", "qty": 100, "unit": "g"},
      {"id": "flour-all", "ingredient": "flour", "qty": 300, "unit": "g", "form": "sifted"},
      {"id": "sugar-extra", "ingredient": "sugar", "qty": null, "unit": "g", "form": "for dusting"}
    ],
    "steps": [
      {"id": "mix", "text": "Beat {butter-all} with {sugar-dough}, then work in {flour-all}. Press into the tin."},
      {"id": "bake-dough", "text": "Bake until pale gold.", "timers": [{"label": "Bake the shortbread", "seconds": 1800}]},
      {"id": "finish", "text": "Dust with {sugar-extra}, cut into fingers and cool in the tin."}
    ]
  }],
  "notes": ["Keeps for 1 week in an airtight tin."]
}
```

## Fields

Required unless marked optional. Unknown or repeated fields are errors. Text is never empty.

- `schema`: `1`. `title`. `servings`: whole number, 1 to 100. `time`: `active` and `total`, whole minutes, active not above total.
- `section`: breakfasts, brunches, lunches, snacks, dinners, desserts or drinks.
- `tags.cuisine`: countries or regions, `[]` if none. `tags.contains`: see Allergens. `tags.other` (optional): free tags. Reuse existing spellings; different capitals or outer spaces are errors.
- `ingredients`: the shopping list. `id`, `name`, `qty` (total for all stages; `null` = to taste), `unit`. Optional: `plural` ("onions"; required when `unit` is `""` and there is a qty), `group` (shop aisle), `note`, `pack` (`qty`, `unit`, `name`, optional `plural`: a 400 g tin), `buy: false` (tap water), `optional: true`, `not_contains`.
- `stages`: in cooking order. `id`, `name`, `prep` (may be `[]`), `steps`; optional `when` ("The night before") and `after`: ids of the earlier stages that must be finished first, so that the page can show which stages overlap. Without it a stage waits for the one before; `[]` = it can start at any time.
- `prep` holds portions (`id`, `ingredient`, `qty`, `unit`; optional `form`, `shared`) and jobs (`id`, `task`; optional `timers`).
- `steps`: `id`, `text`; optional `timers`, `tip`, and `until`: what done looks like, read after the word "Until" ("soft and golden").
- `timers`: `label` that makes sense by itself, and `seconds`, whole, up to 604800 (7 days). No timer? Leave `timers` out, never `[]`.
- Optional: `summary`; `source` (a valid https address, or text such as a book name); `equipment` and `notes` (lists of text); `makes` (`qty`, `name`: the yield); `sample` (`true` on demonstrations only).
- `art`: `base`, the main colour of the dish (like `#d9531e`), and `image`: see Images.

Units: g, kg; ml, cl, l, tsp (5 ml), tbsp (15 ml); `""` for whole items, clove, slice, sprig, stick, bunch, pinch, dash, handful, sheet, leaf. Use one kind per ingredient: all weight, all volume, or the same count unit.

## Portions

- Ids are lower-case words joined by hyphens, unique in the whole recipe.
- Every ingredient has at least one portion, and its portions add up to its `qty`.
- Every portion is written exactly once as `{portion-id}` in a step's `text`, in its own stage or a later one. Never use the ingredient's id, and never a portion in a `tip` or `until`. Used twice? Make two portions.
- The page fills in the amount, name and form. An amount typed as plain text does not scale, so "add 200 ml more water" gives a warning: make it a portion. Sizes (4 cm) and temperatures are fine.
- To taste: `qty: null` for the ingredient and all its portions. Extra for dusting or greasing: a `null` portion beside the measured ones.
- Split items: 3 eggs, separated, are one portion of 3 with form "yolks" and a later one of 3 with form "whites" and `shared: true`. The same goes for a lemon's zest and juice. Shared portions are not added up, follow one that is not shared, and never exceed the total.

## Images

- Every recipe has one AI-generated image, all in one style. `art.image` describes the dish as served: vessel, colours, garnish, nothing that is not in the recipe. `IMAGE_STYLE` in `cookbook.py` adds light, background and camera.
- `python3 cookbook.py images` lists the images still to be made, with prompt and file name. A new description or style gives a new name, so the old image is out of date: delete it once replaced.
- No image generator at hand? Give the owner the prompt for ChatGPT, asking for a square image with an existing one attached as the style to match. Then save theirs: `convert in.png -resize 768x768 -strip -quality 82 images/<file>`.
- Look at each new image next to its recipe. If something is wrong or missing, reword `art.image` and make it again.

## Allergens

`tags.contains` drives the "Leave out" filter, so people rely on it. `[]` means checked, none. Use: celery, crustaceans, eggs, fish, gluten, lupin, milk, molluscs, mustard, nuts, peanuts, sesame, soya, sulphites, alcohol, beef, caffeine, meat, pork, poultry. Beef, pork and poultry also need meat. Oats count as gluten. Caffeine means coffee, tea and cola, not chocolate.

- The checker guesses from ingredient names and reports missing tags. It cannot know every product: think about compound ones yourself (stock cubes: celery; Worcestershire sauce: fish, often gluten; curry pastes: shrimp; dried fruit and wine: sulphites). If the brand decides, tag it and say so in the ingredient's `note`.
- If a guess is wrong for this product, add `"not_contains": ["milk"]` to the ingredient. Never do so just to silence the check.
- Vegan, Vegetarian, Pescatarian, Gluten free, Dairy free, Nut free and Alcohol free in `tags.other` must agree with `contains`.

## Converting and cooking safely

- US sources: convert to metric, prefer weight for solids, and say in `notes` that you converted. 1 cup = 240 ml; in grams: flour 125, white sugar 200, packed brown sugar 220, icing sugar 120, butter 227 (1 stick 113), cocoa 85, rolled oats 90, raw rice 185, honey 340. 1 oz = 28 g, 1 lb = 454 g, 1 US fl oz = 30 ml.
- Ovens: °C, fan and gas mark together. 160/140 fan/gas 3, 180/160/4 (350 °F), 190/170/5, 200/180/6 (400 °F), 220/200/7.
- Meat: give the temperature in the middle. Poultry, pork, mince, sausages and burgers: 75 °C for 30 seconds or 70 °C for 2 minutes. Whole cuts of beef or lamb may be pink if seared all over.
- Storage goes in `notes`: how long it keeps, where, and how to reheat. Leftovers: fridge within 1 to 2 hours, eat within 2 days, reheat once until steaming hot. Rice: fridge within 1 hour, eat within 24 hours.

## Change the page or the format

`index.html` is the whole page, without build tools; `cookbook.py build _site` puts it beside a `recipes.json` made from all recipes, with `fonts/` and `icons/` (draw in `icon.svg`, then export the two PNG sizes; `icon-180.png` has square corners because phones round them). Change a format in the page, checker, recipes and this guide together, then run `python3 -m unittest`. After changing the page, run `npx playwright test` (setup in `README.md`), and add a test for new behaviour. Food words are in `FOOD_WORDS` in `cookbook.py`.

The look, all set in `:root`: each dish tints its own page (`--tint`, from `art.base`). Bottle green acts, yolk is only for timers, tomato only for finished ones. One typeface, Mona Sans, wide and heavy in titles. Text has 4.5:1 contrast in light and dark. Buttons are 44 px or taller, 64 px in the cooking view (`#recipe-id/cook`).
