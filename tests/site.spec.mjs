// What a cook relies on, on every device in playwright.config.mjs.
import {readFileSync} from 'node:fs';
import {AxeBuilder} from '@axe-core/playwright';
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
const wide = page => page.viewportSize().width >= 1100;
const now = page => page.locator('.now');
const next = page => page.locator('#next').click();
/* the plan is a column on a laptop and a sheet on a phone */
const stage = async (page, name) => {
  if (!wide(page)) await page.getByRole('button', {name: 'Plan'}).click();
  await page.locator(wide(page) ? 'aside' : '#plan').getByRole('button', {name}).click();
};
const titles = page => page.locator('.card h3').allInnerTexts();
const tick = (page, name) => page.locator('#shop').getByRole('checkbox', {name});
const start = (page, label) => page.getByRole('button', {name: new RegExp(`^Start (?!both).*${label}`)}).click();
const sheet = page => page.locator('#timer');
const chip = (page, label) => dock(page).getByRole('button', {name: label});
const dock = page => page.getByRole('region', {name: 'Timers'});
const fits = page => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth);

test('every published recipe opens, fits the screen and loads nothing from elsewhere', async ({page, request, baseURL}) => {
  const outside = [];
  page.on('request', r => r.url().startsWith(baseURL) || outside.push(r.url()));
  const recipes = await (await request.get('recipes.json')).json();
  test.setTimeout(30_000 + 5_000 * Object.keys(recipes).length); // this one test opens every step of every recipe
  await page.goto('./');
  await expect(page.locator('.card')).toHaveCount(Object.keys(recipes).length);
  for (const [id, recipe] of Object.entries(recipes)) {
    await page.goto('./#' + id);
    await expect(page.getByRole('heading', {level: 1})).toHaveText(recipe.title);
    expect(await page.locator('#recipe').innerText()).not.toMatch(/undefined|NaN|[{}]/);
    expect(await fits(page), id).toBe(true);
    await page.goto(`./#${id}/cook`);
    for (const step of recipe.stages.flatMap(s => s.steps)) {
      await expect(now(page), step.id).toBeVisible();
      expect(await page.locator('#kitchen').innerText()).not.toMatch(/undefined|NaN|[{}]/);
      expect(await fits(page), step.id).toBe(true);
      await next(page);
    }
    await expect(page.getByText('That’s everything')).toBeVisible();
  }
  expect(outside).toEqual([]);
});

test('the page has an icon for tabs and for the home screen', async ({page}) => {
  await open(page);
  const icons = await page.evaluate(() => Promise.all(
    [...document.querySelectorAll('link[rel=icon],link[rel=apple-touch-icon]')].map(async link => {
      const image = new Image();
      image.src = link.href;
      await image.decode();
      return [link.rel, link.type, image.naturalWidth];
    })));
  expect(icons.map(([rel]) => rel)).toEqual(['icon', 'icon', 'apple-touch-icon']);
  expect(icons[0][2]).toBe(48);
  expect(icons[1][1]).toBe('image/svg+xml');
  expect(icons[2][2]).toBe(180);
});

test('the title of the site stays on one line and clear of the search box', async ({page}) => {
  const many = Array.from({length: 40}, (_, n) => `Tag number ${n}`);
  await open(page, '', {curry: copy({tags: tags(['India'], [], many)})});
  await page.getByRole('button', {name: 'Filter'}).click();
  await expect(page).toHaveTitle('Tyler’s Cookbook');
  await expect(page.getByRole('heading', {level: 1})).toHaveText('Tyler’s Cookbook');
  for (const width of [280, 320, 390, 660, 999, 1000, 1440]) {
    await page.setViewportSize({width, height: 800});
    for (const part of ['.find', '#tags']) {
      const box = await page.locator(part).boundingBox();
      expect(box.x + box.width).toBeLessThanOrEqual(width);
    }
    const {lines, clear} = await page.locator('.top h1').evaluate(h1 => {
      const text = document.createRange();
      text.selectNodeContents(h1);
      const a = text.getBoundingClientRect(), b = document.querySelector('.find').getBoundingClientRect();
      return {lines: new Set([...text.getClientRects()].map(r => Math.round(r.top))).size, clear: a.right <= b.left || a.bottom <= b.top + 8};
    });
    expect({width, lines, clear}).toEqual({width, lines: 1, clear: true});
    expect(await fits(page)).toBe(true);
  }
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
  await page.getByRole('button', {name: 'Filter'}).click();
  await page.getByRole('group', {name: 'Cuisine'}).getByRole('button', {name: 'Italy'}).click();
  expect(await titles(page)).toEqual(['Negroni']);
  await page.getByRole('group', {name: 'Cuisine'}).getByRole('button', {name: 'Italy'}).click();
  await page.getByRole('group', {name: 'Leave out'}).getByRole('button', {name: 'Alcohol'}).click();
  await page.getByRole('group', {name: 'Leave out'}).getByRole('button', {name: 'Milk'}).click();
  expect(await titles(page)).toEqual(['Bánh mì', 'Donaudampfschifffahrtsgesellschaftskuchen']);
  await page.getByRole('button', {name: 'Clear filters'}).click();
  expect(await titles(page)).toHaveLength(5);
  await page.getByRole('group', {name: 'Cuisine'}).getByRole('button', {name: 'Italy'}).click();
  await page.getByRole('searchbox').fill('no such dish');
  await expect(page.locator('.card')).toHaveCount(0);
  await page.getByRole('button', {name: 'Show all recipes'}).click();
  expect(await titles(page)).toHaveLength(5);
});

test('a recipe shows the shopping list, then prep by stage and form, then the steps', async ({page}) => {
  await open(page, 'curry');
  const text = (await page.locator('#recipe').innerText()).replace(/\s+/g, ' ');
  const at = ['Shopping list', '3 onions', 'Prep, stage by stage', '2 onions, finely diced', '1 onion, sliced into thin rings',
    'In a large bowl', 'Melt butter'].map(part => text.indexOf(part));
  expect(at).not.toContain(-1);
  expect(at).toEqual([...at].sort((a, b) => a - b));
});

test('the bar on a recipe marks the part on screen, also after a jump back to the top', async ({page}) => {
  await open(page, 'curry');
  const current = page.locator('#where [aria-current=true]');
  const first = page.viewportSize().width >= 1000 ? 'Prep' : 'Shopping';
  await expect(current).toContainText(first);
  await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight));
  await expect(current).toContainText('Method');
  await page.evaluate(() => scrollTo(0, 0));
  await expect(current).toContainText(first);
});

test('changing the servings changes the amounts everywhere', async ({page}) => {
  await open(page, 'curry');
  for (let i = 0; i < 4; i++) await page.getByRole('button', {name: 'More servings'}).click();
  await expect(page.locator('#shop')).toContainText('6 onions');
  await expect(page.locator('#prep')).toContainText('4 onions');
  await expect(page.locator('#method')).toContainText('4 onions');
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
  await expect(dock(page).getByText('Done: Toast the spices')).toBeVisible();
  await dock(page).getByRole('button', {name: 'Dismiss'}).click();
  await expect(dock(page).getByText('Done: Toast the spices')).toBeHidden();
  await expect(dock(page).locator('time')).toHaveCount(1);

  await chip(page, 'Soften the onions').click();
  await sheet(page).getByRole('button', {name: 'Pause'}).click();
  const paused = await sheet(page).locator('time').innerText();
  await page.clock.fastForward('05:00');
  await expect(sheet(page).locator('time')).toHaveText(paused);
  await sheet(page).getByRole('button', {name: '+1 min'}).click();
  expect(+(await sheet(page).locator('time').innerText()).split(':')[0]).toBe(+paused.split(':')[0] + 1);
  await sheet(page).getByRole('button', {name: 'Cancel'}).click();
  await expect(sheet(page)).toBeHidden();
  await expect(page.locator('#dock')).toHaveText('');
  await expect(dock(page)).toBeHidden();
});

test('a tap still counts when the sound starts or another timer ends during it', async ({page}) => {
  /* the sound starts a moment after the first touch, as on a real device */
  await page.addInitScript(() => {
    window.AudioContext = window.webkitAudioContext = class {
      state = 'suspended';
      async resume() { setTimeout(() => { this.state = 'running'; this.onstatechange?.(); }, 20); }
      currentTime = 0;
      createOscillator() { return {frequency: {}, connect: () => ({connect() {}}), start() {}, stop() {}}; }
      createGain() { return {gain: {setValueAtTime() {}, exponentialRampToValueAtTime() {}}}; }
    };
  });
  await page.clock.install();
  await open(page, 'curry');
  await start(page, 'Toast the spices');
  await start(page, 'Soften the onions');
  await page.reload();
  const press = async (button, during) => {
    const box = await button.boundingBox();
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await during();
    await page.mouse.up();
  };
  await press(chip(page, 'Toast the spices'), () => page.clock.runFor(150));
  await expect(sheet(page)).toBeVisible();
  await expect(dock(page).getByText('Tap to turn on the alarm sound')).toBeHidden();
  await sheet(page).getByRole('button', {name: 'Close'}).click();
  await page.clock.runFor(58_500);
  await press(chip(page, 'Soften the onions'), () => page.clock.runFor(1000));
  await expect(sheet(page)).toContainText('Soften the onions');
  await expect(page.locator('#dock')).toContainText('Done: Toast the spices');
});

test('recipes that arrive late leave an open timer alone', async ({page}) => {
  await open(page, 'curry');
  await start(page, 'Soften the onions');
  let arrive;
  const late = new Promise(resolve => { arrive = resolve; });
  await page.unroute('**/recipes.json');
  await page.route('**/recipes.json', async route => { await late; await route.fulfill({json: book}); });
  await page.reload();
  await chip(page, 'Soften the onions').click();
  arrive();
  await expect(page.getByRole('heading', {name: curry.title, includeHidden: true})).toHaveCount(1);
  await expect(sheet(page)).toBeVisible();
  await sheet(page).getByRole('button', {name: 'Cancel'}).click();
  await expect(sheet(page)).toBeHidden();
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
  await page.goto('./#curry/cook');
  await expect(now(page)).toBeVisible();
  const low = await page.locator('.now button:visible, #moves button:visible, .plan button:visible').evaluateAll(all => all
    .map(e => [e.innerText, e.getBoundingClientRect().height]).filter(([, height]) => height < 63.5));
  expect(low).toEqual([]);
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

test('the cooking view steps through a stage, goes back, and is where you left it after a reload', async ({page}) => {
  await open(page, 'curry');
  await page.getByRole('link', {name: 'Start cooking'}).click();
  await expect(now(page)).toContainText('Step 1 of 2');
  await next(page);
  await expect(now(page)).toContainText('Step 2 of 2');
  await expect(page.locator('#next')).toContainText('Done, go to Masala sauce');
  await next(page);
  await expect(page.getByRole('heading', {level: 1})).toHaveText('Masala sauce');
  await page.reload();
  await expect(now(page)).toContainText('Melt butter');
  await page.locator('#back').click();
  await expect(now(page)).toContainText('800 g boneless');
  await page.getByRole('link', {name: 'Close the cooking view'}).filter({visible: true}).click();
  await expect(page.getByRole('link', {name: 'Continue cooking'}).filter({visible: true})).toBeVisible();
  await expect(page.locator('#method').getByRole('checkbox', {checked: true})).toHaveCount(1);
});

test('the plan shows what can overlap, jumps between stages, and comes back to open steps', async ({page}) => {
  await open(page, 'curry/cook');
  if (!wide(page)) await page.getByRole('button', {name: 'Plan'}).click();
  const plan = page.locator(wide(page) ? 'aside' : '#plan');
  await expect(plan.getByRole('group', {name: 'These can overlap'}).getByRole('button')).toHaveText([/^Masala sauce/, /^Rice/, /^Grilled chicken/]);
  await plan.getByRole('button', {name: /^Rice/}).click();
  await expect(page.getByRole('heading', {level: 1})).toHaveText('Rice');
  await next(page);
  await expect(page.locator('#next')).toContainText('Done, go to Marinade');
  await stage(page, /^Grilled chicken/);
  await page.getByRole('checkbox', {name: /Heat the grill/}).check();
  await page.reload();
  await expect(page.getByRole('heading', {level: 1})).toHaveText('Grilled chicken');
  await expect(page.getByRole('checkbox', {name: /Heat the grill/})).toHaveCount(0);
});

test('two timers of one step start together, the soonest first, in a thin strip', async ({page}) => {
  await page.clock.install();
  await open(page, 'curry/cook');
  await stage(page, /^Rice/);
  await start(page, 'Cook the rice');
  await stage(page, /^Grilled chicken/);
  await page.getByRole('button', {name: /^Start both timers/}).click();
  await expect(dock(page).locator('.chip:has(time)')).toHaveCount(3);
  expect(await dock(page).locator('.chip:has(time)').first().innerText()).toContain('Turn the chicken');
  if (!wide(page)) expect((await dock(page).boundingBox()).height).toBeLessThanOrEqual(72);
  await page.clock.fastForward('06:01');
  await expect(dock(page).getByText('Done: Turn the chicken')).toBeVisible();
  await expect(dock(page).getByRole('button', {name: 'Dismiss'})).toBeInViewport({ratio: 1});
  if (!wide(page)) expect((await dock(page).boundingBox()).height).toBeLessThanOrEqual(72);
  if (wide(page)) await expect(page.locator('aside').getByRole('button', {name: /^Grilled chicken/})).toContainText('Chicken done');
  await chip(page, 'Cook the rice').click();
  await sheet(page).getByRole('button', {name: 'Go to its step'}).click();
  await expect(now(page)).toContainText('basmati rice');
});

test('an alarm asks to sound through the silent switch, and only while it rings', async ({page}) => {
  await page.addInitScript(() => Object.defineProperty(navigator, 'audioSession', {value: {type: 'auto'}}));
  await page.clock.install();
  await open(page, 'curry');
  const type = () => page.evaluate(() => navigator.audioSession.type);
  await start(page, 'Toast the spices');
  expect(await type()).toBe('ambient');
  await page.clock.fastForward('01:01');
  await expect.poll(type).toBe('playback');
  await dock(page).getByRole('button', {name: 'Dismiss'}).click();
  await page.clock.fastForward('00:01');
  await expect.poll(type).toBe('ambient');
});

test('the screen stays on in the cooking view without a timer', async ({page}) => {
  await page.addInitScript(() => {
    window.locks = 0;
    const request = async () => { window.locks++; return {released: false, async release() { this.released = true; window.locks--; }}; };
    Object.defineProperty(navigator, 'wakeLock', {value: {request}});
  });
  await open(page, 'curry');
  const locks = () => page.evaluate(() => window.locks);
  expect(await locks()).toBe(0);
  await page.goto('./#curry/cook');
  await expect.poll(locks).toBe(1);
  await page.goto('./#curry');
  await expect.poll(locks).toBe(0);
});

test('keys on a laptop: space, arrows and T', async ({page}) => {
  test.skip(!wide(page), 'laptop only');
  await open(page, 'curry/cook');
  await page.keyboard.press('Space');
  await page.keyboard.press('ArrowDown');
  await expect(now(page)).toContainText('Melt butter');
  await page.keyboard.press('ArrowUp');
  await expect(now(page)).toContainText('800 g boneless');
  await page.keyboard.press('t');
  await expect(chip(page, 'Marinate the chicken')).toBeVisible();
});

test('a phone shows ingredients at once, and every step fits on a small screen', async ({page}) => {
  await page.setViewportSize({width: 390, height: 844});
  await open(page, 'curry');
  const start = await page.locator('#start').boundingBox();
  const seen = await page.locator('#shop label').evaluateAll((all, end) => all.filter(e => e.getBoundingClientRect().bottom <= end).length, start.y);
  expect(seen).toBeGreaterThanOrEqual(5);
  await page.setViewportSize({width: 390, height: 664});
  await page.goto('./#curry/cook');
  const cut = [];
  for (const step of curry.stages.flatMap(s => s.steps)) {
    await expect(now(page)).toBeVisible();
    for (const box of await page.locator('.jobs input').all()) await box.check();
    await page.evaluate(() => dispatchEvent(new Event('resize')));
    const [card, foot] = [await now(page).boundingBox(), await page.locator('#foot').boundingBox()];
    if (card.y < 0 || card.y + card.height > foot.y + 1) cut.push(`${step.id}: ${Math.round(card.y + card.height - foot.y)} px`);
    await next(page);
  }
  expect(cut).toEqual([]);
});

test('a recipe with one stage has no plan', async ({page}) => {
  const one = copy({stages: curry.stages.slice(0, 1)});
  await open(page, 'one/cook', {one});
  await expect(now(page)).toBeVisible();
  await expect(page.locator('.plan, .track')).toHaveCount(0);
  await next(page);
  await next(page);
  await expect(page.getByText('That’s everything')).toBeVisible();
  await page.getByRole('button', {name: 'cook it again'}).click();
  await expect(now(page)).toContainText('Step 1 of 2');
});

for (const colorScheme of ['light', 'dark']) {
  test(`accessibility rules hold on every view in ${colorScheme} mode`, async ({page}) => {
    await page.emulateMedia({colorScheme, reducedMotion: 'reduce'});
    await open(page);
    await page.getByRole('button', {name: 'Filter'}).click();
    const scan = async view => {
      const {violations} = await new AxeBuilder({page}).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
        .disableRules('target-size').analyze(); // it counts what scrolls under a fixed bar; sizes have their own test
      expect(violations.map(v => `${view} ${v.id}: ${v.nodes.map(n => `${n.target} ${n.any[0]?.message}`)}`)).toEqual([]);
    };
    await scan('library');
    await page.goto('./#curry');
    await tick(page, /onion/).check();
    await start(page, 'Toast the spices');
    await scan('recipe');
    await page.goto('./#curry/cook');
    await next(page);
    await scan('cooking');
    await chip(page, 'Toast the spices').click();
    await scan('timer');
  });
}

test('a timer of a week shows days, and does not keep the screen on all week', async ({page}) => {
  await page.addInitScript(() => {
    window.locks = 0;
    const request = async () => { window.locks++; return {released: false, async release() { this.released = true; window.locks--; }}; };
    Object.defineProperty(navigator, 'wakeLock', {value: {request}});
  });
  await page.clock.install();
  const week = copy({});
  week.stages[0].steps[1].timers[0].seconds = 604800;
  await open(page, 'week', {week});
  const locks = () => page.evaluate(() => window.locks);
  await start(page, 'Marinate the chicken');
  await page.clock.fastForward('02:00:00');
  await expect(dock(page)).toContainText('6 d 22 h');
  expect(await locks()).toBe(0);
  await page.clock.fastForward(165 * 3600 * 1000);
  await expect.poll(locks).toBe(1);
});

test('a recipe shows its own photograph, and an empty plate until it has one', async ({page}) => {
  const pixel = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64');
  await page.route('**/images/*', route => route.fulfill({contentType: 'image/png', body: pixel}));
  const file = 'images/curry-0123abcd.webp', art = {...curry.art, file};
  await open(page, '', {curry: copy({art}), plain: copy({title: 'Plain'}), odd: copy({title: 'Odd', art: {...curry.art, file: 'https://example.com/x.webp'}})});
  await expect(page.locator('.card img')).toHaveCount(1);
  await expect(page.locator('.card svg')).toHaveCount(2);
  await page.goto('./#curry');
  const picture = page.locator('.head img');
  await expect(picture).toHaveAttribute('src', file);
  const box = await picture.boundingBox();
  expect(Math.abs(box.width - box.height)).toBeLessThan(1);
  expect(await fits(page)).toBe(true);
});
