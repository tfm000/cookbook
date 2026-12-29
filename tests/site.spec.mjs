// What a cook relies on, on every device in playwright.config.mjs.
import {readFileSync} from 'node:fs';
import {expect, test} from '@playwright/test';

const curry = JSON.parse(readFileSync(new URL('../testdata/curry.json', import.meta.url), 'utf8'));
const copy = changes => ({...structuredClone(curry), ...changes});
const tags = (cuisine, contains, other = []) => ({cuisine, contains, other});
const book = {
  curry,
  'banh-mi': copy({title: 'Bánh mì', section: 'lunches', tags: tags(['Vietnam'], ['gluten'])}),
  'apple-pie': copy({title: 'apple pie', tags: tags(['Britain'], ['gluten', 'milk'])}),
  negroni: copy({title: 'Negroni', section: 'drinks', tags: tags(['Italy'], ['alcohol'])}),
  'long-name': copy({title: 'Donaudampfschifffahrtsgesellschaftskuchen', section: 'desserts', tags: tags([], [])}),
};

let errors;
test.beforeEach(async ({page}) => {
  errors = [];
  page.on('pageerror', e => errors.push(e.message));
});
test.afterEach(() => expect(errors).toEqual([]));

const open = async (page, id = '', recipes = book) => {
  await page.route('**/recipes.json', route => route.fulfill({json: recipes}));
  await page.goto('./#' + id);
  await expect(page.getByRole('heading', {level: 1})).toBeVisible();
};
const titles = page => page.locator('.card h3').allInnerTexts();
const tick = (page, name) => page.locator('#shop').getByRole('checkbox', {name});
const start = (page, label) => page.getByRole('button', {name: new RegExp(`^Start .*${label}`)}).click();
const dock = page => page.getByRole('region', {name: 'Timers'});
const fits = page => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth);

test('every published recipe opens, fits the screen and loads nothing from elsewhere', async ({page, request, baseURL}) => {
  const outside = [];
  page.on('request', r => r.url().startsWith(baseURL) || outside.push(r.url()));
  const recipes = await (await request.get('recipes.json')).json();
  await page.goto('./');
  await expect(page.locator('.card')).toHaveCount(Object.keys(recipes).length);
  for (const [id, recipe] of Object.entries(recipes)) {
    await page.goto('./#' + id);
    await expect(page.getByRole('heading', {level: 1})).toHaveText(recipe.title);
    expect(await page.locator('#recipe').innerText()).not.toMatch(/undefined|NaN|[{}]/);
    expect(await fits(page), id).toBe(true);
  }
  expect(outside).toEqual([]);
});

test('sections are in order and recipes are A to Z', async ({page}) => {
  await open(page);
  expect(await page.locator('#shelf h2').allInnerTexts()).toEqual(['Lunches', 'Dinners', 'Desserts', 'Drinks']);
  expect(await titles(page)).toEqual(
    ['Bánh mì', 'apple pie', 'Chicken tikka masala', 'Donaudampfschifffahrtsgesellschaftskuchen', 'Negroni']);
  expect(await fits(page)).toBe(true);
});

test('search ignores accents, and tags filter', async ({page}) => {
  await open(page);
  await page.getByRole('searchbox').fill('banh');
  expect(await titles(page)).toEqual(['Bánh mì']);
  await page.getByRole('searchbox').fill('');
  await page.getByRole('group', {name: 'Cuisine'}).getByRole('button', {name: 'Italy'}).click();
  expect(await titles(page)).toEqual(['Negroni']);
  await page.getByRole('group', {name: 'Cuisine'}).getByRole('button', {name: 'Italy'}).click();
  await page.getByRole('group', {name: 'Leave out'}).getByRole('button', {name: 'Alcohol'}).click();
  await page.getByRole('group', {name: 'Leave out'}).getByRole('button', {name: 'Milk'}).click();
  expect(await titles(page)).toEqual(['Bánh mì', 'Donaudampfschifffahrtsgesellschaftskuchen']);
});

test('a recipe shows the shopping list, then prep by stage and form, then the steps', async ({page}) => {
  await open(page, 'curry');
  const text = (await page.locator('#recipe').innerText()).replace(/\s+/g, ' ');
  const at = ['Shopping list', '3 onions', 'Prep, stage by stage', '2 onions finely diced', '1 onion sliced into thin rings',
    'Melt 30 g butter'].map(part => text.indexOf(part));
  expect(at).not.toContain(-1);
  expect(at).toEqual([...at].sort((a, b) => a - b));
});

test('changing the servings changes the amounts everywhere', async ({page}) => {
  await open(page, 'curry');
  for (let i = 0; i < 4; i++) await page.getByRole('button', {name: 'More servings'}).click();
  await expect(page.locator('#shop')).toContainText('6 onions');
  await expect(page.locator('#prep')).toContainText('4 onions');
  await expect(page.locator('#cook')).toContainText('4 onions');
});

test('ticks and servings are kept after a reload, and can be cleared and restored', async ({page}) => {
  await open(page, 'curry');
  await tick(page, /onion/).check();
  await page.getByRole('button', {name: 'More servings'}).click();
  await page.reload();
  await expect(tick(page, /onion/)).toBeChecked();
  await expect(page.getByText('5 servings', {exact: true})).toBeVisible();
  await page.getByRole('button', {name: 'Clear all ticks'}).click();
  await expect(tick(page, /onion/)).not.toBeChecked();
  await page.getByRole('button', {name: 'Undo clearing ticks'}).click();
  await expect(tick(page, /onion/)).toBeChecked();
});

test('several timers run at once, pause, extend, outlive a reload and ring', async ({page}) => {
  await page.clock.install();
  await open(page, 'curry');
  await start(page, 'Toast the spices');
  await start(page, 'Soften the onions');
  await expect(dock(page).locator('time')).toHaveCount(2);
  await page.clock.fastForward('00:30');
  await page.reload();
  await expect(dock(page).locator('time')).toHaveCount(2);
  await page.clock.fastForward('00:31');
  await expect(dock(page).getByText('Done')).toBeVisible();
  await dock(page).getByRole('button', {name: 'Dismiss'}).click();
  await expect(dock(page).locator('time')).toHaveCount(1);

  await dock(page).getByRole('button', {name: 'Pause'}).click();
  const paused = await dock(page).locator('time').innerText();
  await page.clock.fastForward('05:00');
  await expect(dock(page).locator('time')).toHaveText(paused);
  await dock(page).getByRole('button', {name: '+1 min'}).click();
  expect(+(await dock(page).locator('time').innerText()).split(':')[0]).toBe(+paused.split(':')[0] + 1);
  await dock(page).getByRole('button', {name: 'Cancel'}).click();
  await expect(dock(page)).toBeHidden();
});

test('timers never cover the last step', async ({page}) => {
  await open(page, 'curry');
  await start(page, 'Toast the spices');
  await start(page, 'Soften the onions');
  const last = page.getByRole('button', {name: 'Clear all ticks'});
  await expect.poll(async () => {
    await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight));
    const [button, bar] = [await last.boundingBox(), await dock(page).boundingBox()];
    return button.y + button.height <= bar.y;
  }).toBe(true);
});

test('buttons and tick boxes are big enough to tap', async ({page}) => {
  await open(page, 'curry');
  await start(page, 'Toast the spices');
  const small = await page.locator('button:visible, label:visible').evaluateAll(all => all
    .map(e => [e.innerText.slice(0, 30), e.getBoundingClientRect()])
    .filter(([, box]) => box.width < 43.5 || (box.height < 43.5)).map(([text, box]) => `${text}: ${box.width}x${box.height}`));
  expect(small).toEqual([]);
});

for (const colorScheme of ['light', 'dark']) {
  test(`text stands out in ${colorScheme} mode and long names fit`, async ({page}) => {
    await page.emulateMedia({colorScheme});
    await open(page, 'long-name');
    expect(await fits(page)).toBe(true);
    const contrast = await page.evaluate(() => {
      const light = c => c.match(/[\d.]+/g).slice(0, 3).map(v => v / 255).map(v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4)
        .reduce((sum, v, i) => sum + v * [.2126, .7152, .0722][i], 0);
      const [a, b] = ['color', 'backgroundColor'].map(k => light(getComputedStyle(document.body)[k])).sort((x, y) => y - x);
      return (a + .05) / (b + .05);
    });
    expect(contrast).toBeGreaterThan(7);
  });
}

test('recipe text is never run as code', async ({page}) => {
  const bad = '<img src=x onerror="window.hacked=1">';
  await open(page, 'bad', {bad: copy({title: bad, summary: bad, equipment: [bad], notes: [bad], source: bad, tags: tags([bad], [bad], [bad])})});
  await expect(page.getByRole('heading', {level: 1})).toHaveText(bad);
  await page.goto('./#');
  await expect(page.locator('.card')).toHaveCount(1);
  expect(await page.evaluate(() => [window.hacked, document.images.length])).toEqual([undefined, 0]);
});

test('a missing recipe and a failed download say so', async ({page}) => {
  await open(page, 'nope');
  await expect(page.getByText('isn’t in the book')).toBeVisible();
  await page.route('**/recipes.json', route => route.fulfill({status: 500}));
  await page.goto('./');
  await page.reload();
  await expect(page.getByText('can’t be shown')).toBeVisible();
});
