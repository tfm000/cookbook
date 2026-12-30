# Tyler’s Cookbook

Recipes with a shopping list, prep by stage, cooking steps and timers. Each recipe is one file in `recipes/`.
Every push to `main` checks the recipes, tests the site in Chrome, Firefox and Safari's engine, and publishes the site with GitHub Pages. An invalid recipe or a failed test stops the
publish, so the last good version stays up. Warnings are only printed.

Preview locally:

    python3 cookbook.py build _site && python3 -m http.server -d _site

Browser tests, at phone and laptop sizes (the only part that needs packages):

    npm ci && npx playwright install && npx playwright test

To add or edit recipes, by hand or with an agent, see [AGENTS.md](AGENTS.md).

First-time setup: in the repository's Settings, under Pages, set the source to **GitHub Actions**.
