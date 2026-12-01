const { test, expect } = require('@playwright/test');
const gates = require('./season-gates');

// Team and the Real Madrid club page (/teams/{key}), PLAN P2-B and PRODUCT 6.5, through the
// stub hosted app (e2e/season_stub_app.py: football-data.org's invented world, Wikipedia's
// invented season article, Friday 27 November 2026 at 19:00 in Madrid).
//
// Each test is one way the page could fail a reader: a page past the screen, small text or
// targets on a phone, gold off the page's club (TM-8, G-7); a tab that does not load its panel
// or keep its address (Kit.tabs); a squad order the browser made rather than the server
// (TM-5); a chart whose matchday line does not pin (PRODUCT 6.5); transfers on another club's
// page (TM-7); a page that needs script to show its first view or move between tabs (G-12).

const MADRID = '/teams/86-real-madrid';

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
async function warm(page, path) {
  for (let i = 0; i < 3; i++) await page.request.get(path);
}

test('Real Madrid’s page passes every gate at 1440, 390 and 320 px in light and dark', async ({ page }) => {
  test.setTimeout(180000);
  const errors = watch(page);
  await warm(page, MADRID);
  const failed = await gates.all(page, p => p.goto(MADRID));
  expect(failed).toEqual([]);
  expect(errors).toEqual([]);
});

test('the first view answers, then the hero, then the tabs with the Overview in the HTML', async ({ page }) => {
  await warm(page, MADRID);
  await page.goto(MADRID);
  await expect(page.locator('main h1')).toHaveText('Real Madrid');
  await expect(page.locator('main .page-answer')).toContainText(/^Real Madrid are \d+(st|nd|rd|th) in La Liga/);
  const hero = page.locator('.tm-hero');
  await expect(hero.locator('.season-hero-name')).toHaveText('Real Madrid');
  await expect(hero.locator('.ui-club-96')).toHaveAttribute('aria-hidden', 'true');
  await expect(hero.locator('.ui-follow')).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('tab')).toHaveText(['Overview', 'Matches', 'Squad', 'Season', 'Transfers']);
  await expect(page.locator('#tm-panel-overview')).toHaveAttribute('data-loaded', '');
  await expect(page.locator('#tm-panel-overview .tm-next .ui-next-match')).toBeVisible();
  // TM-8: the page's club is the one gold row of its table snippets.
  const selected = page.locator('#tm-panel-overview tr[data-selected]');
  expect(await selected.count()).toBeGreaterThan(0);
  for (const row of await selected.all()) await expect(row).toHaveAttribute('data-club', '86-real-madrid');
  const shadow = await selected.first().evaluate(row => getComputedStyle(row).boxShadow);
  expect(shadow).toContain(gates.GOLD);
  // No crest, emblem, flag or photo anywhere (G-6).
  expect(await page.locator('img').count()).toBe(0);
  expect(await page.content()).not.toContain('crests.');
});

test('each tab loads its panel once, keeps its address and works from the keyboard', async ({ page }) => {
  const errors = watch(page);
  await warm(page, MADRID);
  await page.goto(MADRID);
  const panels = [];
  page.on('request', request => { if (request.url().includes('/panel')) panels.push(new URL(request.url()).search); });
  await page.getByRole('tab', { name: 'Squad' }).click();
  await expect(page.locator('#tm-panel-squad')).toHaveAttribute('data-loaded', '');
  await expect(page.locator('#tm-panel-squad .ui-squad-row').first()).toBeVisible();
  expect(new URL(page.url()).search).toBe('?tab=squad');
  await page.getByRole('tab', { name: 'Squad' }).focus();
  await page.keyboard.press('ArrowRight');
  await expect(page.getByRole('tab', { name: 'Season' })).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('#tm-panel-season .tm-record')).toBeVisible();
  await page.keyboard.press('End');
  await expect(page.getByRole('tab', { name: 'Transfers' })).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('#tm-panel-transfers .tm-transfers').first()).toBeVisible();
  // TM-7: no fee column, the Wikipedia credit with its edit date.
  await expect(page.locator('#tm-panel-transfers thead').first()).not.toContainText('Fee');
  await expect(page.locator('#tm-panel-transfers')).toContainText('Wikipedia’s season article, as edited on');
  // Back to the Overview: in the HTML, nothing asked for.
  await page.getByRole('tab', { name: 'Overview' }).click();
  await expect(page.locator('#tm-panel-overview')).toBeVisible();
  expect(panels).toEqual(['?tab=squad', '?tab=season', '?tab=transfers']);
  expect(errors).toEqual([]);
});

test('the squad orders are the server’s: each one asks for its fragment and prints its order', async ({ page }) => {
  const errors = watch(page);
  await warm(page, `${MADRID}?tab=squad`);
  await page.goto(`${MADRID}?tab=squad`);
  const squad = page.locator('#tm-panel-squad');
  await expect(squad.locator('.ui-order').first()).toHaveText(/^By position, then shirt number/);
  const asked = [];
  page.on('request', request => { if (request.url().includes('/panel')) asked.push(new URL(request.url()).search); });
  // A new document would be a navigation; the order is a fragment swapped into the panel.
  let navigated = false;
  page.on('request', request => { if (request.resourceType() === 'document') navigated = true; });
  await squad.getByRole('link', { name: 'Most goals' }).click();
  await expect(squad.locator('.ui-order').first()).toHaveText(/^Most goals first/);
  expect(asked).toEqual(['?tab=squad&order=goals']);
  expect(navigated).toBe(false);
  expect(new URL(page.url()).search).toBe('?tab=squad&order=goals');
  await expect(squad.getByRole('link', { name: 'Most goals' })).toHaveAttribute('aria-current', 'true');
  await expect(squad.getByRole('link', { name: 'Most goals' })).toBeFocused();
  // Places shared where counts are level ("=n"), never split.
  const places = await squad.locator('.ui-squad-pos').allTextContents();
  expect(places.length).toBeGreaterThan(0);
  expect(places.every(p => /^(=?\d+|—)$/.test(p))).toBe(true);
  // The tab's own link follows the order chosen.
  await expect(page.getByRole('tab', { name: 'Squad' })).toHaveAttribute('href', `${MADRID}?tab=squad&order=goals`);
  // Each competition under the row's disclosure.
  const more = squad.locator('.ui-squad-more').first();
  await more.locator('summary').click();
  await expect(more.locator('.ui-squad-split')).toBeVisible();
  expect(errors).toEqual([]);
});

test('the Season tab passes the gates, and a tap pins a matchday’s line', async ({ page }) => {
  test.setTimeout(120000);
  const path = `${MADRID}?tab=season`;
  await warm(page, path);
  const failed = await gates.all(page, p => p.goto(path), { widths: [[1440, 900], [390, 844]], focus: false });
  expect(failed).toEqual([]);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(path);
  const chart = page.locator('.ui-chart-line').first();
  await expect(chart.locator('.ui-chart-col[data-pinned] .ui-chart-pin')).toBeVisible();
  const first = chart.locator('.ui-chart-col:not([data-empty])').first();
  await first.click();
  await expect(first).toHaveAttribute('data-pinned', '');
  await expect(chart.locator('.ui-chart-col[data-pinned]')).toHaveCount(1);
  await expect(first.locator('.ui-chart-pin')).toHaveText(/^After matchday \d+: (joint )?\d+(st|nd|rd|th)$/);
  await expect(page.locator('#tm-panel-season .tm-coverage')).toContainText(/^Minutes known for \d+ of \d+ goals?\.$/);
});

test('another club passes the gates; it has no Transfers tab and its squad is listed by position', async ({ page }) => {
  test.setTimeout(120000);
  const path = '/teams/90001-a-fc';
  await warm(page, path);
  const failed = await gates.all(page, p => p.goto(path), { widths: [[1440, 900], [390, 844]] });
  expect(failed).toEqual([]);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(path);
  await expect(page.locator('main h1')).toHaveText('A FC');
  await expect(page.getByRole('tab')).toHaveText(['Overview', 'Matches', 'Squad', 'Season']);
  await page.getByRole('tab', { name: 'Squad' }).click();
  // Re-pinned in wave V2 (C02, the rich stub): another club lists twelve players, over the
  // floor of eleven, by position then name, with no appearance or goal columns (those are
  // Real Madrid's, from Wikipedia).
  const squad = page.locator('#tm-panel-squad');
  await expect(squad.locator('.ui-squad-row')).toHaveCount(12);
  await expect(squad.locator('.ui-order').first()).toHaveText('By position, then name.');
  await expect(squad.locator('.ui-squad-figures')).toHaveCount(0);
  const selected = page.locator('tr[data-selected]');
  for (const row of await selected.all()) await expect(row).toHaveAttribute('data-club', '90001-a-fc');
});

test('without script the first view is whole, and tabs and orders are links', async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false, reducedMotion: 'no-preference' });
  const page = await context.newPage();
  await warm(page, MADRID);
  await page.goto(MADRID);
  await expect(page.locator('#tm-panel-overview .tm-form')).toBeVisible();
  await page.getByRole('tab', { name: 'Squad' }).click();
  await expect(page).toHaveURL(/\?tab=squad$/);
  await expect(page.locator('#tm-panel-squad .ui-squad-row').first()).toBeVisible();
  await page.locator('#tm-panel-squad').getByRole('link', { name: 'By name' }).click();
  await expect(page).toHaveURL(/\?tab=squad&order=name$/);
  await expect(page.locator('#tm-panel-squad .ui-order').first()).toHaveText('A to Z by name.');
  await context.close();
});

test('a club’s id alone goes to its page’s own address', async ({ page }) => {
  const reply = await page.goto('/teams/86');
  expect(reply.status()).toBe(200);
  expect(new URL(page.url()).pathname).toBe(MADRID);
});

// "Who appeared in each match" (PLAN P2-B, TM-11): the stub reads its invented revision
// history (P2 root step), one revision after each of Real Madrid's five played matches.
test('Real Madrid’s squad shows who appeared in each match: the squad list’s players, matches by date', async ({ page }) => {
  await warm(page, `${MADRID}?tab=squad`);
  await page.goto(`${MADRID}?tab=squad`);
  const squad = page.locator('#tm-panel-squad');
  await expect(squad.getByRole('heading', { name: 'Who appeared in each match' })).toBeVisible();
  const grid = squad.locator('table.ui-season-grid');
  await expect(grid.locator('tbody tr')).toHaveCount(20);
  await expect(grid.locator('thead .ui-grid-day')).toHaveText(['22 Aug', '29 Aug', '16 Sep', '28 Oct', '24 Nov']);
  await expect(squad.locator('.ui-season-grid-legend li')).toHaveCount(3);
  await expect(squad.locator('.ui-order', { hasText: 'By position, then shirt number; matches by date.' })).toHaveCount(1);
  // Thirteen appeared in each match: no column is ordered or filled by a count.
  await expect(grid.locator('td[data-state="appeared"]')).toHaveCount(65);
  await expect(grid.locator('td[data-state="appeared"] .sr-only').first()).toHaveText('Appeared');
  // Each column opens its match.
  await expect(grid.locator('thead a.ui-grid-match').first()).toHaveAttribute('href', /^\/matches\/100001-/);
});

// Phase V, wave V2 (W03, V1-B1-03): at 320 px the name column was 38 px wide and every name
// was cut to a few letters ("Kai D…").
test('at 320 px every squad name has room and is whole, in each order', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  for (const order of ['', '&order=goals', '&order=apps', '&order=name']) {
    const path = `${MADRID}?tab=squad${order}`;
    await warm(page, path);
    await page.goto(path);
    await gates.settle(page);
    const names = await page.locator('#tm-panel-squad .ui-squad-name').evaluateAll(nodes => nodes.map(node => {
      const box = node.getBoundingClientRect();
      return { text: node.textContent, width: Math.round(box.width), cut: node.scrollWidth > node.clientWidth + 1 };
    }));
    expect(names.length, path).toBeGreaterThan(10);
    expect(names.filter(name => name.width < 120 || name.cut), path).toEqual([]);
    expect(await gates.overlap(page, '#tm-panel-squad .ui-squad-list', '.ui-squad-name'), path).toEqual([]);
  }
});

// Phase V, wave V2 (W06, V1-B1-23, V1-B2-06): "Build Real Madrid's XI against <club>" ran out
// of the hero at 320 and 360 px and was clipped.
test('the builder action stays inside the club’s hero at 320 and 360 px', async ({ page }) => {
  const failed = [];
  for (const path of ['/teams/90002-norte', '/teams/90011-test-roma', '/teams/90001-a-fc', MADRID]) {
    await warm(page, path);
    for (const [width, height] of [[320, 700], [360, 760], [390, 844]]) {
      await page.setViewportSize({ width, height });
      await page.goto(path);
      await gates.settle(page);
      const out = await page.locator('.season-hero').first().evaluate(hero => {
        const edge = hero.getBoundingClientRect();
        return [...hero.querySelectorAll('*')].filter(el => el.getClientRects().length && !el.closest('.sr-only'))
          .map(el => ({ el, box: el.getBoundingClientRect() }))
          .filter(({ box }) => box.right > edge.right + 0.5 || box.left < edge.left - 0.5)
          .map(({ el, box }) => `${el.className || el.tagName} "${el.textContent.trim().slice(0, 40)}" ${Math.round(box.left)}–${Math.round(box.right)} in ${Math.round(edge.left)}–${Math.round(edge.right)}`);
      });
      out.forEach(item => failed.push(`${path} ${width}: ${item}`));
      const action = page.locator('.season-hero a.tm-builder');
      if (await action.count()) {
        const cut = await action.evaluate(node => node.scrollWidth > node.clientWidth + 1);
        if (cut) failed.push(`${path} ${width}: the builder action's label is cut`);
      }
    }
  }
  expect(failed).toEqual([]);
});

// Phase V, wave V2 (W04, V1-B1-04): Team › Matches' "Go to the next match" was 143 × 32 px on
// a phone (the gate's controls now include an in-page jump).
test('the Matches tab passes the gates on a phone, its jump to the next match a 44 px target', async ({ page }) => {
  test.setTimeout(120000);
  for (const path of [`${MADRID}?tab=matches`, '/teams/90002-norte?tab=matches']) {
    await warm(page, path);
    const failed = await gates.all(page, p => p.goto(path), { widths: [[390, 844], [320, 700]], template: false, answer: false, copy: false });
    expect(failed, path).toEqual([]);
  }
});
