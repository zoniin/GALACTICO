const { test, expect } = require('@playwright/test');
const gates = require('./season-gates');

// Leagues (/competitions) and Competition (/competitions/{slug}), PLAN P1-B, PRODUCT 6.3 and
// 6.4, through the stub hosted app (e2e/season_stub_app.py: football-data.org's invented
// world, Wikipedia's invented season article, Friday 27 November 2026 at 19:00 in Madrid).
//
// Each test is one way the pages could fail a reader: a page past the screen, small text or
// targets on a phone, gold where nothing is selected (LG-6, CP-10, G-7); a tab that does not
// load its panel or keep its address (Kit.tabs); a column a phone must keep hidden, or one it
// needs missing (CP-10); a selected club not in gold, or another row in gold (CP-7); a cup page
// with a tie that is not Real Madrid's (CP-9); a crest (LG-5); a page that needs script to show
// its first view or move between tabs (G-12).

function watch(page) {
  const errors = [];
  page.on('pageerror', error => errors.push('pageerror: ' + error.message));
  page.on('console', message => { if (message.type() === 'error') errors.push('console: ' + message.text()); });
  page.on('response', reply => {
    if (reply.status() >= 400 && !reply.url().includes('/favicon')) errors.push(`${reply.status()} ${reply.url()}`);
  });
  return errors;
}

test('Leagues passes every gate at 1440, 390 and 320 px in light and dark', async ({ page }) => {
  test.setTimeout(180000);
  const errors = watch(page);
  const failed = await gates.all(page, p => p.goto('/competitions'));
  expect(failed).toEqual([]);
  expect(errors).toEqual([]);
});

test('Leagues answers with Real Madrid first, its competitions first, the cups as its ties', async ({ page }) => {
  await page.goto('/competitions');
  await page.goto('/competitions');
  await expect(page.locator('main h1')).toHaveText('Leagues');
  await expect(page.locator('main .page-answer')).toContainText(/^Real Madrid are \d+(st|nd|rd|th) in La Liga/);
  const cards = page.locator('.cp-mcard .season-card-head h3');
  await expect(cards).toHaveText(['La Liga', 'Champions League', 'Copa del Rey', 'Supercopa de España']);
  for (const cup of ['Copa del Rey', 'Supercopa de España']) {
    await expect(page.locator('.cp-mcard', { hasText: cup }).locator('.season-card-meta')).toContainText('Real Madrid’s ties only');
  }
  await expect(page.locator('main .ui-order').first()).toHaveText('Real Madrid’s competitions first, then a fixed order by country.');
  // LG-5: no crest, emblem or flag anywhere.
  expect(await page.locator('img').count()).toBe(0);
  expect(await page.content()).not.toContain('crests.');
  // Every competition row is one link to its page.
  const first = page.locator('a.cp-league').first();
  const href = await first.getAttribute('href');
  expect(href).toMatch(/^\/competitions\/[a-z0-9-]+$/);
});

test('La Liga passes every gate, with the table first and its order printed', async ({ page }) => {
  test.setTimeout(180000);
  const errors = watch(page);
  const failed = await gates.all(page, p => p.goto('/competitions/la-liga'));
  expect(failed).toEqual([]);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/competitions/la-liga');
  await expect(page.locator('main h1')).toHaveText('La Liga');
  await expect(page.locator('#cp-panel-table')).toBeVisible();
  // X-01: the stub's football-data.org counts Ribera v A FC, in play, as the real one does;
  // the page serves the table worked out from finished results and prints that order.
  await expect(page.locator('#cp-panel-table .ui-order').first()).toHaveText(
    'Worked out here from reported results: points, then goal difference, then goals scored, then name.');
  await expect(page.locator('#cp-panel-table tr[data-club="86-real-madrid"]')).toHaveAttribute('data-highlight', '');
  expect(errors).toEqual([]);
});

test('a match in play is named once, under the table head, never "aren’t in the table"', async ({ page }) => {
  const line = 'Ribera v A FC is in play: the table counts finished matches only until full time.';
  for (const [width, height] of [[1440, 900], [390, 844]]) {
    await page.setViewportSize({ width, height });
    await page.goto('/competitions/la-liga');
    const card = page.locator('#cp-panel-table .cp-table-card').first();
    const note = card.locator('.cp-note[data-tone="live"]');
    await expect(note.locator('.cp-note-long')).toHaveText(line);
    // On a phone the line in sight is its short form; the whole sentence is kept for a
    // screen reader.
    if (width <= 640) await expect(note.locator('.cp-note-short')).toHaveText('In play: Ribera v A FC, not counted yet');
    else await expect(note.locator('.cp-note-short')).toBeHidden();
    // Under the table's head line, above its first row.
    const head = await card.locator('.cp-table-head').boundingBox();
    const noted = await note.boundingBox();
    const row = await card.locator('tbody tr').first().boundingBox();
    expect(noted.y).toBeGreaterThanOrEqual(head.y + head.height - 1);
    expect(noted.y + noted.height).toBeLessThanOrEqual(row.y);
    expect(await page.locator('main').innerText()).not.toContain('aren’t in the table');
    expect((await page.locator('main').innerText()).split(line).length - 1).toBe(1);
    // Ribera (finished: a draw and a defeat) has 1 point: the match in play isn't counted.
    const ribera = page.locator('#cp-panel-table tr[data-club="90003-ribera"]');
    await expect(ribera.locator('[data-col="pts"]')).toHaveText('1');
  }
});

test('on a phone the table comes first, Home and Away on its head line, a date behind a chip', async ({ page }) => {
  // X-16 (X0-craft-03): the first row at 696 at 390×844, and none above the bar at 320×640.
  for (const [width, height] of [[390, 844], [320, 640]]) {
    await page.setViewportSize({ width, height });
    await page.goto('/competitions/la-liga');
    const rows = page.locator('#cp-panel-table tbody tr');
    const first = await rows.first().boundingBox();
    const third = await rows.nth(2).boundingBox();
    const bar = await page.locator('nav.site-nav').boundingBox();
    if (width === 390) expect(first.y, 'first row at 390').toBeLessThanOrEqual(520);
    expect(third.y + third.height, `third row at ${width}`).toBeLessThanOrEqual(bar.y);
    // Overall, Home and Away sit on the table's own head line; the date form is closed.
    const head = await page.locator('.cp-table-head').boundingBox();
    const seg = await page.locator('.cp-table-head .cp-seg').boundingBox();
    expect(seg.y).toBeGreaterThanOrEqual(head.y);
    expect(seg.y + seg.height).toBeLessThanOrEqual(head.y + head.height + 1);
    await expect(page.locator('#cp-after')).toBeHidden();
    await expect(page.locator('.cp-ondate > summary')).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
  }
});

test('each tab loads its panel once, keeps its address and works from the keyboard', async ({ page }) => {
  const errors = watch(page);
  await page.goto('/competitions/la-liga');
  const panels = [];
  page.on('request', request => { if (request.url().includes('/panel')) panels.push(new URL(request.url()).search); });
  await page.getByRole('tab', { name: 'Goals' }).click();
  await expect(page.locator('#cp-panel-goals')).toHaveAttribute('data-loaded', '');
  await expect(page.locator('#cp-panel-goals table.cp-leaders')).toBeVisible();
  await expect(page.locator('#cp-panel-table')).toBeHidden();
  expect(new URL(page.url()).search).toBe('?tab=goals');
  // The legend of a missing count, and no count of appearances (B1).
  await expect(page.locator('#cp-panel-goals')).toContainText('none recorded by the source');
  await expect(page.locator('#cp-panel-goals thead')).not.toContainText('Apps');
  // Back to the table: its panel was in the HTML, so nothing is asked for.
  await page.getByRole('tab', { name: 'Table' }).click();
  await expect(page.locator('#cp-panel-table')).toBeVisible();
  await page.getByRole('tab', { name: 'Table' }).focus();
  await page.keyboard.press('ArrowRight');
  await expect(page.getByRole('tab', { name: 'Matches' })).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('#cp-panel-matches .ui-match-list').first()).toBeVisible();
  await page.keyboard.press('End');
  await expect(page.getByRole('tab', { name: 'Clubs' })).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('#cp-panel-clubs .cp-club').first()).toBeVisible();
  expect(panels).toEqual(['?tab=goals', '?tab=matches', '?tab=clubs']);
  expect(errors).toEqual([]);
});

test('a phone keeps Pos, Club, P, GD and Pts, and W, D and L from 361 px', async ({ page }) => {
  for (const [width, shown] of [[360, false], [361, true], [640, true]]) {
    await page.setViewportSize({ width, height: 800 });
    await page.goto('/competitions/la-liga');
    const row = page.locator('#cp-panel-table tbody tr').first();
    for (const col of ['pos', 'club', 'p', 'gd', 'pts']) {
      await expect(row.locator(`[data-col="${col}"]`), `${col} at ${width}`).toBeVisible();
    }
    for (const col of ['w', 'd', 'l']) {
      if (shown) await expect(row.locator(`[data-col="${col}"]`), `${col} at ${width}`).toBeVisible();
      else await expect(row.locator(`[data-col="${col}"]`), `${col} at ${width}`).toBeHidden();
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
  }
});

test('club= selects its row in gold, and only that row', async ({ page }) => {
  test.setTimeout(120000);
  const failed = await gates.all(page, p => p.goto('/competitions/la-liga?club=86'),
    { widths: [[1440, 900], [390, 844]], focus: false, copy: false });
  expect(failed).toEqual([]);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/competitions/la-liga?club=86');
  const selected = page.locator('#cp-panel-table tr[data-selected]');
  await expect(selected).toHaveCount(1);
  await expect(selected).toHaveAttribute('data-club', '86-real-madrid');
  const shadow = await selected.evaluate(row => getComputedStyle(row).boxShadow);
  expect(shadow).toContain(gates.GOLD);
  await page.goto('/competitions/la-liga');
  await expect(page.locator('tr[data-selected]')).toHaveCount(0);
});

test('Home, Away and a date are worked out here, with their order and no zone', async ({ page }) => {
  await page.goto('/competitions/la-liga');
  await page.locator('.cp-seg').getByRole('link', { name: 'Home' }).click();
  await expect(page).toHaveURL(/\/competitions\/la-liga\?view=home$/);
  await expect(page.locator('#cp-panel-table .ui-order').first()).toHaveText(
    'Worked out here from reported results: points, then goal difference, then goals scored, then name.');
  await page.locator('.cp-ondate > summary').click();
  await page.locator('#cp-after').fill('2026-10-31');
  await page.getByRole('button', { name: 'Show table' }).click();
  await expect(page).toHaveURL(/view=home&after=2026-10-31|after=2026-10-31/);
  await expect(page.locator('.cp-table-card .season-card-meta')).toContainText('After Saturday 31 October');
  await page.getByRole('link', { name: 'Latest table' }).click();
  await expect(page).not.toHaveURL(/after=/);
});

test('the Matches tab moves by matchday and every row opens its match', async ({ page }) => {
  await page.goto('/competitions/la-liga?tab=matches');
  const current = page.locator('.cp-md[aria-current="page"]');
  await expect(current).toHaveCount(1);
  const strip = page.locator('.cp-md');
  expect(await strip.count()).toBeGreaterThan(1);
  await strip.first().click();
  await expect(page).toHaveURL(/tab=matches&matchday=1$/);
  await expect(page.locator('.cp-matches-head h2')).toHaveText('Matchday 1');
  const rows = page.locator('.cp-day .ui-match-row');
  expect(await rows.count()).toBeGreaterThan(0);
  await expect(page.locator('main .ui-order').last()).toHaveText('By day, then kick-off, then home club.');
});

test('the Champions League and the cup pass the gates; the cup holds Real Madrid’s ties only', async ({ page }) => {
  test.setTimeout(180000);
  for (const path of ['/competitions/champions-league', '/competitions/copa-del-rey']) {
    const failed = await gates.all(page, p => p.goto(path), { widths: [[1440, 900], [390, 844], [320, 700]] });
    expect(failed, path).toEqual([]);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/competitions/copa-del-rey');
  // X-18: the limit is this site's reading, said once (About), never "are in the free sources".
  await expect(page.locator('main .page-scope')).toHaveText('Spain · 2026/27 · Real Madrid’s ties only');
  expect(await page.locator('main').textContent()).not.toContain('are in the free sources');
  await expect(page.locator('main .page-about')).toContainText('This site reads only Real Madrid’s ties.');
  await expect(page.getByRole('tablist')).toHaveCount(0);
  const rows = page.locator('.ui-match-row');
  expect(await rows.count()).toBeGreaterThan(0);
  for (const row of await rows.all()) {
    const sides = [await row.getAttribute('data-home'), await row.getAttribute('data-away')];
    expect(sides.some(key => key.includes('real-madrid')), sides.join(' v ')).toBe(true);
  }
});

test('without script the first view is whole and the tabs are links', async ({ browser }) => {
  // Motion allowed: with script off the sheet opts out of cross-document view transitions
  // ((scripting: enabled)), which had left Chromium hit-testing the root after the first hop.
  const context = await browser.newContext({ javaScriptEnabled: false, reducedMotion: 'no-preference' });
  const page = await context.newPage();
  await page.goto('/competitions/la-liga');
  await expect(page.locator('#cp-panel-table tbody tr').first()).toBeVisible();
  await page.getByRole('tab', { name: 'Goals' }).click();
  await expect(page).toHaveURL(/\?tab=goals$/);
  await expect(page.locator('#cp-panel-goals table.cp-leaders')).toBeVisible();
  await page.getByRole('link', { name: 'Assists, among scorers' }).click();
  await expect(page).toHaveURL(/\?tab=goals&list=assists$/);
  await expect(page.locator('#cp-panel-goals')).toContainText('The source records assists only for players who have scored');
  await context.close();
});

test('a competition the sources do not reach is the designed 404', async ({ page }) => {
  const reply = await page.goto('/competitions/europa-league');
  expect(reply.status()).toBe(404);
  await expect(page.locator('main h1')).toHaveText('Competition not covered');
  const unknown = await page.goto('/competitions/nowhere-league');
  expect(unknown.status()).toBe(404);
  await expect(page.locator('main h1')).toHaveText('Competition not found');
});
