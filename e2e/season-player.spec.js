const { test, expect } = require('@playwright/test');
const gates = require('./season-gates');

// Player (/players/{key}), PLAN P3-A and PRODUCT 6.6, through the stub hosted app
// (e2e/season_stub_app.py: football-data.org's invented world, Wikipedia's invented season
// article and Wikidata's items, Friday 27 November 2026 at 19:00 in Madrid).
//
// Each test is one way the page could fail a reader: a page past the screen, small text or
// targets on a phone, gold anywhere (nothing is selected on this page: PP-8, G-7); a first view
// that needs script, a tab that does not load its panel or keep its address (PP-1, G-12); the
// Matches tab without its subtitle, or the words it alone may use elsewhere (PP-5); a shirt
// number on another club's player (PP-3); an image of a player (PP-7).

const KAI = '/players/70017-kai-delantero';
const KEEPER = '/players/70001-inaki-portero';
const STRIKER = '/players/71012-ciro-arco';
const SUBTITLE = 'Matches he was named for, started or on the bench. The source doesn’t say which, or for how long.';

function watch(page) {
  const errors = [];
  page.on('pageerror', error => errors.push('pageerror: ' + error.message));
  page.on('console', message => { if (message.type() === 'error') errors.push('console: ' + message.text()); });
  page.on('response', reply => {
    if (reply.status() >= 400 && !reply.url().includes('/favicon')) errors.push(`${reply.status()} ${reply.url()}`);
  });
  return errors;
}

// A cold view is partial by design (PLAN 3.6, two requests); the views before it fill it.
async function warm(page, ...paths) {
  for (const path of paths) for (let i = 0; i < 3; i++) await page.request.get(path);
}

for (const [name, path] of [['A Real Madrid player', KAI], ['His Goals tab', `${KAI}?tab=goals`],
  ['A goalkeeper', KEEPER], ['Another club’s player', STRIKER]]) {
  test(`${name}: every gate at 1440, 390 and 320 px in light and dark`, async ({ page }) => {
    test.setTimeout(180000);
    const errors = watch(page);
    await warm(page, path, `${KAI}?tab=matches`);
    const failed = await gates.all(page, p => p.goto(path));
    expect(failed).toEqual([]);
    expect(errors).toEqual([]);
  });
}

test('the first view: the name, the answer, his card and the Season table, no image', async ({ page }) => {
  await warm(page, KAI);
  await page.goto(KAI);
  await expect(page.locator('main h1')).toHaveText('Kai Delantero');
  await expect(page.locator('main .page-answer')).toHaveText(
    /^Kai Delantero has scored \d+ goals in \d+ appearances this season: .+ and \d+ in the Copa del Rey\.$/);
  const head = page.locator('.ui-person-head');
  await expect(head.locator('.pl-mark')).toHaveText('9');
  await expect(head.locator('.pl-mark')).toHaveAttribute('aria-hidden', 'true');
  await expect(head.locator('.season-eyebrow')).toHaveText('Forward');
  await expect(head.locator('.pl-club a')).toHaveAttribute('href', '/teams/86-real-madrid');
  await expect(head.locator('.ui-fact-list')).toContainText('Height');
  await expect(page.getByRole('tab')).toHaveText(['Season', 'Matches', 'Goals']);
  await expect(page.locator('#pl-panel-season')).toHaveAttribute('data-loaded', '');
  // The card's figures are the table's "All" row.
  const all = page.locator('#pl-panel-season .pl-table-main tfoot');
  await expect(all.locator('[data-col="appearances"]')).toHaveText(await head.locator('.pl-tile-num').nth(0).textContent());
  await expect(all.locator('[data-col="goals"]')).toHaveText(await head.locator('.pl-tile-num').nth(1).textContent());
  expect(await page.locator('img').count()).toBe(0);
  const markup = await page.content();
  expect(markup).not.toContain('crests.');
  expect(markup).not.toMatch(/commons\.wikimedia|upload\.wikimedia/);
});

test('another club’s player shows his position, never a shirt number, and no Goals tab', async ({ page }) => {
  await warm(page, STRIKER);
  await page.goto(STRIKER);
  await expect(page.locator('.pl-mark')).toHaveText('FW');
  await expect(page.locator('.pl-mark')).toHaveAttribute('data-kind', 'position');
  await expect(page.getByRole('tab')).toHaveText(['Season', 'Matches']);
  await expect(page.locator('main .page-answer')).toHaveText(/^Ciro Arco has \d+ La Liga goals? for A FC this season/);
  await expect(page.locator('#pl-panel-season')).toContainText('— none recorded by the source');
});

test('each tab loads its panel once, keeps its address and works from the keyboard', async ({ page }) => {
  const errors = watch(page);
  await warm(page, KAI, `${KAI}?tab=matches`, `${KAI}?tab=goals`);
  await page.goto(KAI);
  const panels = [];
  page.on('request', request => { if (request.url().includes('/panel')) panels.push(new URL(request.url()).search); });
  await page.getByRole('tab', { name: 'Matches' }).click();
  await expect(page.locator('#pl-panel-matches')).toHaveAttribute('data-loaded', '');
  expect(new URL(page.url()).search).toBe('?tab=matches');
  // PP-5: the subtitle, verbatim, over the matches he was named for, each row a link.
  await expect(page.locator('#pl-panel-matches .pl-subtitle')).toHaveText(SUBTITLE);
  const rows = page.locator('#pl-panel-matches .ui-match-row-link');
  expect(await rows.count()).toBeGreaterThan(0);
  await expect(rows.first()).toHaveAttribute('href', /^\/matches\//);
  await page.getByRole('tab', { name: 'Matches' }).focus();
  await page.keyboard.press('ArrowRight');
  await expect(page.getByRole('tab', { name: 'Goals' })).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('#pl-panel-goals .pl-goal-match').first()).toBeVisible();
  await page.keyboard.press('Home');
  await expect(page.getByRole('tab', { name: 'Season' })).toHaveAttribute('aria-selected', 'true');
  await page.getByRole('tab', { name: 'Matches' }).click();
  expect(panels).toEqual(['?tab=matches', '?tab=goals']);
  // PP-5: the four words appear only in the subtitle, every disclosure opened.
  const text = (await gates.words(page)).join(' ').replace(SUBTITLE, '');
  expect(text).not.toMatch(/\b(played|started|minutes|bench)\b/i);
  expect(errors).toEqual([]);
});

test('without script the first view is whole and each tab is an address', async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await warm(page, KAI, `${KAI}?tab=goals`);
  await page.goto(KAI);
  await expect(page.locator('main h1')).toHaveText('Kai Delantero');
  await expect(page.locator('#pl-panel-season .pl-table-main')).toBeVisible();
  await page.getByRole('tab', { name: 'Goals' }).click();
  await expect(page).toHaveURL(/\?tab=goals$/);
  await expect(page.locator('#pl-panel-goals .pl-goal-match').first()).toBeVisible();
  await expect(page.locator('#pl-panel-goals .ui-outcome').first()).toHaveText(/W|D|L/);
  await context.close();
});

test('the rail names his position’s team-mates by shirt number and the next match', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await warm(page, KAI);
  await page.goto(KAI);
  const rail = page.locator('.season-rail');
  await expect(rail.locator('.pl-next .ui-next-match')).toBeVisible();
  const marks = await rail.locator('.pl-mate-mark').allTextContents();
  const numbers = marks.map(Number);
  expect(numbers).toEqual([...numbers].sort((a, b) => a - b));
  expect(numbers).not.toContain(9);
  await expect(rail.locator('.ui-order')).toHaveText('By shirt number (Wikipedia’s squad list).');
});

test('an unknown player is the designed page, not a crash', async ({ page }) => {
  const reply = await page.goto('/players/79999-nobody-here');
  expect(reply.status()).toBe(404);
  await expect(page.locator('main')).toContainText('We can’t find this player in the sources this site reads.');
});
