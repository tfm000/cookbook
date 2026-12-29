# Cook book: guide for agents

Each recipe is one file, `recipes/<recipe-id>.json`. The file name is the recipe's address on the site, so do not rename it.

## Add or change a recipe

1. Copy the shape of an existing recipe. Change only what was asked.
2. Run `python3 cookbook.py check` and fix everything it reports.
3. Commit. A push to `main` publishes the site; a pull request only runs the checks.

When a recipe you are given leaves out something that matters (an amount, a time, which section), ask or say what you
assumed. Never invent quantities silently. The repository may be public: leave personal details out of recipes.

## Format

| Field | Meaning |
|---|---|
| `schema` | `1` |
| `title`, `summary`, `source`, `notes[]`, `equipment[]` | Text. Only `title` is required. An https `source` becomes a link |
| `section` | `breakfasts`, `brunches`, `lunches`, `snacks`, `dinners`, `desserts` or `drinks`. The page sorts A to Z |
| `tags.cuisine[]` | Country or region: `Italy` |
| `tags.contains[]` | Everything that applies, from `CONTAINS` in `cookbook.py` (UK's 14 allergens, alcohol, beef, caffeine, pork). Drives the "Leave out" filter, so check every ingredient. `[]` means checked, none |
| `tags.other[]` | Free tags: `Make ahead`. Reuse existing spellings |
| `servings`, `time.active`, `time.total` | Whole number; minutes |
| `ingredients[]` | The shopping list: `id, name, qty, unit`, optional `plural, group, note, pack, buy, optional`. `qty` is the total for all stages; `null` means to taste. `group` is the shop aisle. `pack` is `{qty, unit, name}` for a tin or packet. `buy: false` keeps it off the list (water) |
| `stages[]` | In cooking order: `id, name, prep[], steps[]`, optional `when` ("The night before") |
| `stages[].prep[]` | A portion `{id, ingredient, qty, unit, form}` such as 2 onions, finely diced; or a job `{id, task, timers}` such as heating the oven |
| `stages[].steps[]` | `{id, text, timers, tip}`. Write each portion once as `{portion-id}`; the page fills in and scales the amount |
| `timers[]` | `{label, seconds}`. A label makes sense by itself, as several can run at once |
| `art` | Drawing: `vessel` (pan, bowl, tray, plate), `base` colour, `bits[]` of `{shape, color}` (chunk, leaf, ring, dot, drizzle, strip) |
| `sample` | `true` only on demonstration recipes |

Units: g, kg, ml, l, tsp, tbsp, `""` for whole items, clove, slice, sprig, stick, bunch, pinch, handful, sheet, leaf.
Use one kind of unit per ingredient (all weight, or all volume, or all count).
Do not type a scaling quantity as plain text in a step: it will not change with the servings.
Ids are lower case with hyphens and unique in the recipe. Keep them when editing, because ticks are saved by id.

## Change the page or the format

`index.html` is the whole page, with no build tools or dependencies. `cookbook.py build _site` puts it beside a
`recipes.json` made from all the recipes. Preview with `python3 -m http.server -d _site`.
Run `python3 -m unittest` after changing `cookbook.py`. A format change must be made in the page, the checker,
the recipes and this guide together. Ticks and timers are saved in each reader's browser.
