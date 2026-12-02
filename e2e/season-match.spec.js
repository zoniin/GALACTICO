const { test, expect } = require('@playwright/test');
const gates = require('./season-gates');

// The Match page (PLAN P2-A, PRODUCT 6.2) through the stub hosted app (e2e/season_stub_app.py):
// its invented Friday 27 November 2026 has a La Liga match in play, a Champions League match
// paused with a goal OpenLigaDB names, and Real Madrid's finished matches with the goals
// Wikipedia's season article names. The page passes the shared gates at 1440, 390 and 320 px
// in light and dark (MP-11, G-1, G-2, G-7), works without script (MP-1, G-12), opens its tabs
// in place and keeps them in the address, switches its three tables, polls only while the
// match is in play and the page in view (MP-12, G-11), and keeps the result first on a phone.
const NOW = new Date('2026-11-27T18:00:00Z');
const HOME_WIN = '/matches/100001-real-madrid-v-a-fc-2026-08-22';
const PAUSED = '/matches/200004-test-porto-v-test-roma-2026-11-27';
const TIMED = '/matches/100008-real-madrid-v-norte-2026-11-28';
const PREMIER = '/matches/300002-test-albion-v-test-city-2026-11-26';
const AWAY_WIN = '/matches/100003-ribera-v-real-madrid-2026-08-29';

function watch(page) {
  const errors = [];
  page.on('pageerror', error => errors.push('pageerror: ' + error.message));
  page.on('console', message => { if (message.type() === 'error') errors.push('console: ' + message.text()); });
  page.on('response', reply => { if (reply.status() >= 400) errors.push(`${reply.status()} ${reply.url()}`); });
  return errors;
}

// A cold Match view reads up to two football-data.org resources (PLAN 3.6); the stub's caches
// are warmed first, as the warm run keeps them in production.
test.beforeAll(async ({ request }) => {
  for (let i = 0; i < 5; i++) {
    for (const address of [HOME_WIN, PAUSED, TIMED, PREMIER, AWAY_WIN]) await request.get(address);
  }
});

test('the page passes every gate at 1440, 390 and 320 px, light and dark', async ({ page }) => {
  test.setTimeout(300000);
  const errors = watch(page);
  for (const address of [HOME_WIN, PAUSED, TIMED, PREMIER, `${AWAY_WIN}?tab=table`]) {
    const failed = await gates.all(page, async p => {
      await p.clock.install({ time: NOW });
      await p.goto(address);
    });
    expect(failed, address).toEqual([]);
  }
  expect(errors).toEqual([]);
});

test('on a phone the result comes first, large, with the H1 and the answer in the first screen', async ({ page }) => {
  await page.clock.install({ time: NOW });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(HOME_WIN);
  const card = page.locator('#mp-head');
  const h1 = page.locator('main h1');
  expect((await card.boundingBox()).y).toBeLessThan((await h1.boundingBox()).y);
  const size = await page.locator('.ui-scoreline-result').evaluate(el => parseFloat(getComputedStyle(el).fontSize));
  expect(size).toBeGreaterThanOrEqual(40);
  const answer = page.locator('main .page-answer');
  await expect(answer).toContainText('Real Madrid beat A FC 3–1 at home in La Liga');
  expect((await answer.boundingBox()).y).toBeLessThan(844);
  // Both clubs' plates and names stay inside the card at 320 px too.
  await page.setViewportSize({ width: 320, height: 700 });
  const inside = await page.evaluate(() => {
    const card = document.querySelector('#mp-head').getBoundingClientRect();
    return [...document.querySelectorAll('#mp-head .ui-scoreline-team')].every(team => {
      const box = team.getBoundingClientRect();
      return box.left >= card.left - 1 && box.right <= card.right + 1;
    });
  });
  expect(inside).toBe(true);
  // On a desktop the H1 sits above the card (PRODUCT 6.2).
  await page.setViewportSize({ width: 1440, height: 900 });
  expect((await h1.boundingBox()).y).toBeLessThan((await card.boundingBox()).y);
});

test('the goals read in minute order with the half-time line, and the Premier League says why it has none', async ({ page }) => {
  await page.clock.install({ time: NOW });
  await page.goto(HOME_WIN);
  const minutes = await page.locator('.ui-timeline-goal .ui-timeline-minute').allTextContents();
  expect(minutes).toEqual(['12’', '55’', '70’', '90+2’']);
  await expect(page.locator('.ui-timeline-break[data-kind="half-time"]')).toContainText('Half-time 1–0');
  await expect(page.locator('.ui-timeline-goal').first()).toContainText('pen.');
  await page.goto(PREMIER);
  await expect(page.locator('.ui-timeline')).toHaveCount(0);
  await expect(page.locator('main')).toContainText('Goal scorers for the Premier League aren’t in the free sources this site reads.');
  await expect(page.getByRole('heading', { name: 'Goals', exact: true })).toHaveCount(0);
});

test('tabs open in place, keep the address, and the Table tab switches its three tables', async ({ page }) => {
  const errors = watch(page);
  await page.clock.install({ time: NOW });
  await page.goto(AWAY_WIN);
  await page.getByRole('tab', { name: 'Table' }).click();
  await expect(page).toHaveURL(/\?tab=table$/);
  const table = page.locator('#mp-panel-table');
  await expect(table).toBeVisible();
  await expect(page.locator('#mp-panel-summary')).toBeHidden();
  await expect(table.getByRole('tab', { name: 'Now' })).toHaveAttribute('aria-selected', 'true');
  await expect(table.locator('.mp-movement')).toContainText('After this result, Real Madrid');
  await table.getByRole('tab', { name: 'Before kick-off' }).click();
  await expect(page).toHaveURL(/\?tab=table&table=before$/);
  await expect(table.locator('#mp-seg-panel-before')).toBeVisible();
  await expect(table.locator('#mp-seg-panel-now')).toBeHidden();
  // Both clubs bold on a filled row, never gold (MP-10).
  await expect(table.locator('#mp-seg-panel-before tr[data-highlight]')).toHaveCount(2);
  await expect(table.locator('[data-selected]')).toHaveCount(0);
  await page.getByRole('tab', { name: 'Head-to-head' }).click();
  await expect(page).toHaveURL(/\?tab=h2h$/);
  await expect(page.locator('#mp-panel-h2h .ui-h2h-span')).toContainText('Meetings');
  await page.getByRole('tab', { name: 'Form' }).click();
  await expect(page.locator('#mp-panel-form .mp-form')).toHaveCount(2);
  await expect(page.locator('#mp-panel-form .mp-caption').first()).toContainText(/before kick-off|in the sources this season/);
  expect(errors).toEqual([]);
});

test('without script the first view is whole and every tab is an address', async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await page.goto(HOME_WIN);
  await expect(page.locator('main h1')).toHaveText('Real Madrid v A FC');
  await expect(page.locator('#mp-goals .ui-timeline-goal')).toHaveCount(4);
  await expect(page.locator('#mp-facts')).toContainText('Estadio Invento');
  await expect(page.locator('.page-copy')).toBeHidden();
  await page.getByRole('tab', { name: 'Form' }).click();
  await expect(page).toHaveURL(/\?tab=form$/);
  await expect(page.locator('#mp-panel-form')).toBeVisible();
  await page.getByRole('tab', { name: 'Table' }).click();
  await page.getByRole('tab', { name: 'After full time' }).click();
  await expect(page).toHaveURL(/\?tab=table&table=after$/);
  await expect(page.locator('#mp-seg-panel-after')).toBeVisible();
  await context.close();
});

test('only a match in play polls, every minute while the page is in view', async ({ page }) => {
  await page.clock.install({ time: NOW });
  const asked = [];
  page.on('request', request => { if (request.url().includes('/live')) asked.push(request.url()); });
  await page.goto(HOME_WIN);
  await page.clock.runFor(130000);
  expect(asked).toEqual([]);
  await page.goto(PAUSED);
  await expect(page.locator('#mp-head')).toHaveAttribute('data-live', '');
  await page.clock.runFor(61000);
  await expect.poll(() => asked.length).toBeGreaterThanOrEqual(1);
  const seen = asked.length;
  await page.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' });
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await page.clock.runFor(180000);
  expect(asked.length).toBe(seen);
  // The card came back from the poll whole, still marked live.
  await expect(page.locator('#mp-head .ui-scoreline-result')).toContainText('0');
  await expect(page.locator('#mp-head')).toContainText('Paused');
});

// Who appeared for Real Madrid (PLAN P2-A): the stub reads its invented revision history (P2
// root step). Re-pinned in wave V2 (C01, Phase V decisions): who appeared is marked inside the matchday
// squad sheet (a tick, and ", appeared" for a screen reader) under the appearance table's label
// and revision; "Appeared for Real Madrid" no longer repeats the names below it.
test('Real Madrid’s match marks who appeared inside the squad sheet, under its label and revision', async ({ page }) => {
  await page.clock.install({ time: NOW });
  await page.goto(HOME_WIN);
  const squad = page.locator('#mp-squad');
  await expect(page.locator('#mp-appeared')).toHaveCount(0);
  const appeared = squad.locator('.mp-squad-groups .mp-player[data-appeared="true"]');
  await expect(appeared).toHaveCount(13);
  await expect(appeared.locator('.ms-tick')).toHaveCount(13);
  await expect(appeared.first().locator('.sr-only').last()).toHaveText(', appeared');
  expect(await appeared.locator('.ms-tick').evaluateAll(ticks => ticks.every(t => t.getAttribute('aria-hidden') === 'true'
    && t.getBoundingClientRect().width >= 16))).toBe(true);
  await expect(squad.locator('.mp-squad-groups .mp-player:not([data-appeared]) .ms-tick')).toHaveCount(0);
  await expect(squad).toContainText('Appeared, starting or as a substitute (Wikipedia’s appearance table, revision of');
  await expect(squad.locator('a[href*="Special:PermanentLink/"]')).toHaveCount(1);
  // Position, then shirt number: each group's numbers rise.
  for (const group of await squad.locator('.mp-squad-group').all()) {
    const shirts = (await group.locator('.mp-shirt').allTextContents()).map(Number);
    expect(shirts).toEqual([...shirts].sort((a, b) => a - b));
  }
  // Only on Real Madrid's matches.
  await page.goto(PAUSED);
  await expect(page.locator('#mp-squad .ms-tick')).toHaveCount(0);
});

test('on a phone the header holds every state: the status under the names, names whole (W02)', async ({ page }) => {
  // Re-pinned in wave V2 (V1-B1-02): a long status ("Postponed, as the source reports") ran
  // over both plates and names at 390 and 320 px, and a name broke inside a word.
  const states = {
    postponed: '/matches/100006-a-fc-v-real-madrid-2026-11-01',
    cancelled: '/matches/300001-test-city-v-test-albion-2026-11-25',
    suspended: '/matches/300003-test-city-v-test-albion-2026-11-27',
    awarded: '/matches/100005-norte-v-a-fc-2026-10-04',
    scheduled: '/matches/100009-norte-v-real-madrid-2026-12-06',
    finished: HOME_WIN,
    away: AWAY_WIN,
  };
  await page.clock.install({ time: NOW });
  const failed = [];
  for (const [width, height] of [[390, 844], [320, 700]]) {
    await page.setViewportSize({ width, height });
    for (const [state, address] of Object.entries(states)) {
      await page.goto(address);
      await gates.settle(page);
      (await gates.overlap(page, '.season-hero')).forEach(item => failed.push(`${state} ${width}: ${item}`));
    }
  }
  expect(failed).toEqual([]);
});

// Phase V, wave V2 (W03, V1-B1-03): the Form tab cut "Real Madrid", "Atlético Prueba" and "Test
// Roma" to "Real M…" at 390 px.
test('on a phone the Form tab names each opponent whole', async ({ page }) => {
  const failed = [];
  for (const [width, height] of [[390, 844], [320, 700]]) {
    await page.setViewportSize({ width, height });
    for (const address of [`${AWAY_WIN}?tab=form`, `${HOME_WIN}?tab=form`, `${TIMED}?tab=form`]) {
      await page.goto(address);
      await gates.settle(page);
      const cut = await page.locator('#mp-panel-form').evaluate(panel => [...panel.querySelectorAll('*')]
        .filter(el => el.getClientRects().length && !el.closest('.sr-only')
          && [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())
          && (el.scrollWidth > el.clientWidth + 1 || getComputedStyle(el).textOverflow === 'ellipsis' && el.scrollWidth > el.clientWidth))
        .map(el => `"${el.textContent.trim().slice(0, 30)}" ${el.clientWidth}/${el.scrollWidth}`));
      cut.forEach(item => failed.push(`${address} ${width}: ${item}`));
    }
  }
  expect(failed).toEqual([]);
});

// X-03 (Phase X, PR 5.1): a Real Madrid match leads into the lineup builder. Before a match to
// come the one primary action names the opponent and opens the builder on that fixture; after
// a played one the builder's replay of it; another club's match links none. Each linked
// address answers 200 itself (no 308).
test('X-03: Real Madrid’s match pages lead into the lineup builder, at 1440 and 390', async ({ page, request }) => {
  const PLAYED = '/matches/200003-test-roma-v-real-madrid-2026-11-24';
  await page.clock.install({ time: NOW });
  const linked = [];
  for (const [width, height] of [[1440, 900], [390, 844]]) {
    await page.setViewportSize({ width, height });
    await page.goto(TIMED);
    const primary = page.locator('main .page-actions .ui-btn-primary');
    await expect(primary).toHaveCount(1);
    await expect(primary).toHaveAttribute('href', '/lineup/builder?fixture=100008');
    await expect(primary).toHaveText('Build an XI against Norte');
    await expect(primary).toBeInViewport();
    // First of the actions, before Follow.
    await expect(page.locator('main .page-actions > *').first()).toHaveAttribute('href', '/lineup/builder?fixture=100008');
    linked.push(await primary.getAttribute('href'));
    await page.goto(PLAYED);
    const replay = page.locator('main .page-actions a[href^="/lineup/builder"]');
    await expect(replay).toHaveCount(1);
    await expect(replay).toHaveAttribute('href', '/lineup/builder?match=200003');
    await expect(replay).toHaveText('What the criteria picked before this match');
    linked.push(await replay.getAttribute('href'));
    for (const other of [PREMIER, PAUSED]) {
      await page.goto(other);
      await expect(page.locator('main .page-actions a[href^="/lineup/builder"]'), other).toHaveCount(0);
    }
  }
  for (const href of linked) {
    for (let i = 0; i < 4; i++) await request.get(href);
    const reply = await request.get(href, { maxRedirects: 0 });
    expect(reply.status(), href).toBe(200);
    expect(await reply.text(), href).not.toContain('This link names');
  }
});
