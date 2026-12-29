# Cook book

Recipes with a shopping list, prep by stage, cooking steps and timers. Each recipe is one file in `recipes/`.
Every push to `main` checks the recipes and publishes the site with GitHub Pages. An invalid recipe stops the
publish, so the last good version stays up. Warnings are only printed.

Preview locally:

    python3 cookbook.py build _site && python3 -m http.server -d _site

To add or edit recipes, by hand or with an agent, see [AGENTS.md](AGENTS.md).

First-time setup: in the repository's Settings, under Pages, set the source to **GitHub Actions**.
