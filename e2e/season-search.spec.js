const { test, expect } = require('@playwright/test');
const gates = require('./season-gates');

// Search (/search) and the header's search, PLAN P3-A and PRODUCT 3.2 and 6.7, through the
// stub hosted app (e2e/season_stub_app.py: football-data.org's invented world, Wikipedia's
// invented season article, Friday 27 November 2026 at 19:00 in Madrid).
//
// Each test is one way search could fail a reader: a page past the screen, small text or
// targets on a phone, gold anywhere (SR-8, G-7); a search that needs script (SR-1); results in
// an order the page doesn't print (SR-2); suggestions that can't be reached from the keyboard,
// or whose count isn't read out (SR-7); a header field that doesn't search from another page,
// or a phone with no way to search (PRODUCT 3.2).

function watch(page) {
  const errors = [];
  page.on('pageerror', error => errors.push('pageerror: ' + error.message));
  page.on('console', message => { if (message.type() === 'error') errors.push('console: ' + message.text()); });
  page.on('response', reply => {
    if (reply.status() >= 400 && !reply.url().includes('/favicon')) errors.push(`${reply.status()} ${reply.url()}`);
  });
  return errors;
}

// Search reads only what is held (SR-4): the clubs and squads earlier views have read.
async function warm(page) {
  for (const slug of ['la-liga', 'champions-league', 'premier-league']) {
    for (let i = 0; i < 3; i++) await page.request.get(`/competitions/${slug}?tab=clubs`);
  }
  await page.request.get('/teams/86-real-madrid');
}

for (const path of ['/search', '/search?q=a', '/search?q=bruno&type=player', '/search?q=zzzz']) {
  test(`${path}: every gate at 1440, 390 and 320 px in light and dark`, async ({ page }) => {
    test.setTimeout(180000);
    const errors = watch(page);
    await warm(page);
    const failed = await gates.all(page, p => p.goto(path));
    expect(failed).toEqual([]);
    expect(errors).toEqual([]);
  });
}

test('a search works without script, and its results follow the printed order', async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await warm(page);
  await page.goto('/search');
  await page.getByRole('searchbox', { name: 'Search clubs, players and leagues' }).fill('Bruno');
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await expect(page).toHaveURL(/\/search\?q=bruno$/);
  await expect(page.locator('main .page-answer')).toHaveText(/^\d+ players? match(es)? “bruno”\.$/);
  // SR-2: Real Madrid's Bruno first among the names that start with the search, then A to Z.
  const names = await page.locator('.search-group[data-kind="player"] .search-row-name').allTextContents();
  expect(names[0]).toBe('Bruno Guante');
  const rest = names.slice(1);
  expect(rest).toEqual([...rest].sort((a, b) => a.localeCompare(b)));
  await expect(page.locator('main .ui-order')).toHaveText(
    'Exact matches first, then names that start with your search, then the rest; Real Madrid first within each; then A to Z.');
  // The type strip is a row of links: no script needed to narrow the results.
  await page.locator('.search-types a', { hasText: 'Leagues' }).click();
  await expect(page).toHaveURL(/\/search\?q=bruno&type=competition$/);
  await context.close();
});

test('the suggestions are a listbox the keyboard drives, their count read out politely', async ({ page }) => {
  const errors = watch(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await warm(page);
  await page.goto('/search');
  const field = page.locator('#search-q');
  await field.pressSequentially('bru', { delay: 30 });
  const list = page.locator('.search-popup [role="listbox"]');
  await expect(list).toBeVisible();
  await expect(field).toHaveAttribute('aria-expanded', 'true');
  const options = list.getByRole('option');
  expect(await options.count()).toBeLessThanOrEqual(8);
  const count = await page.locator('.search-popup [data-count]').getAttribute('data-count');
  await expect(page.locator('.ui-search [aria-live="polite"]')).toHaveText(count);
  await page.keyboard.press('ArrowDown');
  await expect(options.first()).toHaveAttribute('aria-selected', 'true');
  await expect(field).toHaveAttribute('aria-activedescendant', await options.first().getAttribute('id'));
  await page.keyboard.press('ArrowDown');
  await expect(options.nth(1)).toHaveAttribute('aria-selected', 'true');
  await page.keyboard.press('ArrowUp');
  await expect(options.first()).toHaveAttribute('aria-selected', 'true');
  await page.keyboard.press('Escape');
  await expect(list).toBeHidden();
  await expect(field).toHaveAttribute('aria-expanded', 'false');
  // The server's order: the first suggestion is the full page's first result.
  await page.keyboard.press('ArrowDown');
  const first = await options.first().getAttribute('href');
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(new RegExp(first.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '$'));
  expect(errors).toEqual([]);
});

test('the header searches from any other page, with suggestions, and Enter shows them all', async ({ page }) => {
  const errors = watch(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await warm(page);
  await page.goto('/competitions');
  const field = page.getByRole('combobox', { name: 'Search clubs, players and leagues' });
  await field.pressSequentially('ciro', { delay: 30 });
  const list = page.locator('.site-search .search-popup [role="listbox"]');
  await expect(list).toBeVisible();
  expect(await list.getByRole('option').count()).toBeGreaterThan(0);
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/\/search\?q=ciro$/);
  await expect(page.locator('main h1')).toHaveText('Search');
  expect(errors).toEqual([]);
});

// Re-pinned in wave V2 (C10, Phase V decisions): the field shows from 1100 px, where it fits
// beside the five destinations; the icon link stays from 961 to 1099 px and on a phone.
test('from 1100 px the header holds the field beside the destinations, without overlap', async ({ page }) => {
  for (const width of [1100, 1180, 1279, 1440]) {
    await page.setViewportSize({ width, height: 800 });
    await page.goto('/competitions');
    await expect(page.locator('.site-search .site-search-input')).toBeVisible();
    const [nav, form] = await Promise.all([page.locator('.site-nav').boundingBox(), page.locator('.site-search').boundingBox()]);
    expect(form.x, `${width}`).toBeGreaterThan(nav.x + nav.width + 16);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await expect(page.locator('.site-search-link')).toBeHidden();
  }
});

test('between 961 and 1099 px and on a phone the header holds a 44 px search link', async ({ page }) => {
  for (const [width, height] of [[1024, 800], [1099, 800], [390, 844], [320, 700]]) {
    await page.setViewportSize({ width, height });
    await page.goto('/competitions');
    await expect(page.locator('.site-search')).toBeHidden();
    const link = page.getByRole('link', { name: 'Search clubs, players and leagues' });
    await expect(link).toBeVisible();
    const box = await link.boundingBox();
    expect(box.width).toBeGreaterThanOrEqual(44);
    expect(box.height).toBeGreaterThanOrEqual(44);
  }
  await page.getByRole('link', { name: 'Search clubs, players and leagues' }).click();
  await expect(page).toHaveURL(/\/search$/);
});

test('the header search works without script on an archive page too', async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false, viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  await page.goto('/lineup');
  await page.getByRole('searchbox', { name: 'Search clubs, players and leagues' }).fill('Real Madrid');
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/\/search\?q=real\+madrid$/);
  await expect(page.locator('main .page-answer')).toHaveText(/“real madrid”/);
  await context.close();
});
