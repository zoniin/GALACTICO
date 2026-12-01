const { test, expect } = require('@playwright/test');

// The kit's own promises (web/season/kit.js), held on the stub hosted app
// (e2e/season_stub_app.py) at its Friday 27 November 2026, 19:00 in Madrid (Phase V, wave V2):
//
// - a live poll never takes keyboard focus away (W01): a reply that changes nothing of the
//   match leaves the region as it is, and a reply that does change it puts focus back on the
//   same control in the new one, on Matches and on a Match page in play;
// - a cross-document view transition the browser aborts (a phone's viewport changing under it)
//   is no error on the page (W05);
// - "Starts in" counts the reader's calendar days beyond the hours it shows (W11).
const NOW = new Date('2026-11-27T18:00:00Z');
const IN_PLAY = '/matches/100007-ribera-v-a-fc-2026-11-27';

function watch(page) {
  const errors = [];
  page.on('pageerror', error => errors.push('pageerror: ' + error.message));
  page.on('console', message => { if (message.type() === 'error') errors.push('console: ' + message.text()); });
  return errors;
}

// A cold view reads up to two football-data.org resources (PLAN 3.6), and Search finds only
// the clubs whose squads are held: the stub's caches are warmed first, as the warm run keeps
// them in production.
test.beforeAll(async ({ request }) => {
  for (let i = 0; i < 5; i++) {
    for (const address of ['/', IN_PLAY, '/teams/90002-norte', '/competitions/la-liga',
      '/search?q=norte', '/following']) await request.get(address);
  }
});

/** The focused element: its tag, its href, whether it is inside `selector`. */
function focused(page, selector) {
  return page.evaluate(selector => {
    const el = document.activeElement;
    return { tag: el ? el.tagName : null, href: el && el.getAttribute('href'),
      inside: Boolean(el && el.closest(selector)) };
  }, selector);
}

test('a poll that changes nothing keeps the region and the reader’s focus (Matches)', async ({ page }) => {
  await page.clock.install({ time: NOW });
  let calls = 0;
  page.on('request', request => { if (request.url().includes('/api/season/day/live')) calls++; });
  await page.goto('/');
  const board = page.locator('#mh-board');
  await expect(board).toHaveAttribute('data-live', '');
  const link = board.locator('a.ui-match-row-link').first();
  const href = await link.getAttribute('href');
  await link.focus();
  const before = await board.elementHandle();
  await page.clock.runFor(61000);
  await expect.poll(() => calls).toBe(1);
  await page.waitForLoadState('networkidle');
  await page.clock.runFor(500);
  expect(await focused(page, '#mh-board')).toEqual({ tag: 'A', href, inside: true });
  expect(await before.evaluate(node => node.isConnected)).toBe(true);
});

test('a poll that changes a result puts focus back on the same link in the new list (Matches)', async ({ page }) => {
  await page.clock.install({ time: NOW });
  let calls = 0;
  await page.route('**/api/season/day/live?**', async route => {
    calls++;
    const reply = await route.fetch();
    // Ribera score a second goal: the reply differs from the list on the page.
    const body = (await reply.text()).replaceAll(
      'data-kit-key="100007-ribera-v-a-fc-2026-11-27:home">1<',
      'data-kit-key="100007-ribera-v-a-fc-2026-11-27:home">2<');
    return route.fulfill({ response: reply, body });
  });
  await page.goto('/');
  const board = page.locator('#mh-board');
  const before = await board.elementHandle();
  // The second link to the in-play match: its row in the La Liga group, after its card.
  const links = board.locator('a[href="/matches/100007-ribera-v-a-fc-2026-11-27"]');
  await expect(links).toHaveCount(2);
  await links.nth(1).focus();
  await page.clock.runFor(61000);
  await expect.poll(() => calls).toBe(1);
  await expect.poll(() => before.evaluate(node => !node.isConnected)).toBe(true);
  await expect(page.locator('#mh-board .ui-match-card-goals').first()).toHaveText('2');
  expect(await focused(page, '#mh-board')).toEqual(
    { tag: 'A', href: '/matches/100007-ribera-v-a-fc-2026-11-27', inside: true });
  // The same one of the two: the row, not the card.
  expect(await page.evaluate(() => document.activeElement.matches('.ui-match-row-link'))).toBe(true);
  await page.unrouteAll({ behavior: 'ignoreErrors' });
});

test('a poll keeps focus in the header of a match in play (Match page)', async ({ page }) => {
  await page.clock.install({ time: NOW });
  let calls = 0;
  page.on('request', request => { if (request.url().includes('/live?part=head')) calls++; });
  await page.goto(IN_PLAY);
  const head = page.locator('#mp-head');
  await expect(head).toHaveAttribute('data-live', '');
  await head.locator('a[href="/teams/90001-a-fc"]').focus();
  await page.clock.runFor(61000);
  await expect.poll(() => calls).toBe(1);
  await page.waitForLoadState('networkidle');
  await page.clock.runFor(500);
  expect(await focused(page, '#mp-head')).toEqual({ tag: 'A', href: '/teams/90001-a-fc', inside: true });
});

test('a changed header on a Match page in play gives focus back to the same club', async ({ page }) => {
  await page.clock.install({ time: NOW });
  let calls = 0;
  await page.route('**/live?part=head**', async route => {
    calls++;
    const reply = await route.fetch();
    const body = (await reply.text()).replace(
      'data-kit-key="100007-ribera-v-a-fc-2026-11-27:away">0<',
      'data-kit-key="100007-ribera-v-a-fc-2026-11-27:away">1<');
    return route.fulfill({ response: reply, body });
  });
  await page.goto(IN_PLAY);
  const before = await page.locator('#mp-head').elementHandle();
  await page.locator('#mp-head a[href="/teams/90001-a-fc"]').focus();
  await page.clock.runFor(61000);
  await expect.poll(() => calls).toBe(1);
  await expect.poll(() => before.evaluate(node => !node.isConnected)).toBe(true);
  expect(await focused(page, '#mp-head')).toEqual({ tag: 'A', href: '/teams/90001-a-fc', inside: true });
  await page.unrouteAll({ behavior: 'ignoreErrors' });
});

test('a view transition the browser aborts is no error on the page', async ({ page }) => {
  const errors = watch(page);
  await page.goto('/');
  // The browser rejects a transition's promises when it aborts one (a phone's viewport
  // changing under it): the kit's handlers on both sides of a navigation must catch them.
  await page.evaluate(() => {
    function aborted() {
      const failure = () => Promise.reject(new DOMException('Transition was aborted because of invalid state. Viewport size changed', 'InvalidStateError'));
      return { ready: failure(), finished: failure(), updateCallbackDone: failure(), skipTransition() {} };
    }
    const reveal = new Event('pagereveal');
    Object.defineProperty(reveal, 'viewTransition', { value: aborted() });
    window.dispatchEvent(reveal);
    const href = new URL(document.querySelector('a.ui-match-row-link').getAttribute('href'), location.href).href;
    const swap = new Event('pageswap');
    Object.defineProperty(swap, 'viewTransition', { value: aborted() });
    Object.defineProperty(swap, 'activation', { value: { entry: { url: href } } });
    window.dispatchEvent(swap);
  });
  await page.waitForTimeout(300);
  expect(errors).toEqual([]);
});

test('a phone’s walk from Search to a club, Follow, Matches and Following has no page error', async ({ browser }) => {
  test.setTimeout(180000);
  for (let run = 0; run < 6; run++) {
    const context = await browser.newContext({ viewport: { width: 320, height: 700 }, isMobile: true,
      hasTouch: true, timezoneId: 'Europe/Madrid', baseURL: process.env.GALACTICO_STUB_URL });
    const page = await context.newPage();
    if (run % 2 === 0) await page.clock.install({ time: NOW });
    const errors = watch(page);
    await page.goto('/search?q=norte');
    await Promise.all([page.waitForURL('**/teams/90002**'),
      page.locator('main a[href^="/teams/90002"]').first().tap()]);
    await page.locator('main button.ui-follow').first().tap();
    await Promise.all([page.waitForURL(url => !url.pathname.startsWith('/teams')),
      page.locator('a[data-nav="matches"]').tap()]);
    await page.waitForLoadState('networkidle');
    await page.goto('/?filter=following');
    await page.waitForLoadState('networkidle');
    await page.goto('/following');
    await page.waitForLoadState('networkidle');
    await page.waitForTimeout(300);
    expect(errors, `run ${run}`).toEqual([]);
    await context.close();
  }
});

test('Starts in counts the reader’s calendar days beyond the hours it shows', async ({ browser }) => {
  const context = await browser.newContext({ timezoneId: 'Europe/Madrid', baseURL: process.env.GALACTICO_STUB_URL });
  const page = await context.newPage();
  await page.goto('/__gallery');
  const said = await page.evaluate(() => {
    const at = iso => Date.parse(iso);
    return {
      // Tue 1 Dec, 01:21 in Madrid: Wed 2 Dec at 19:00 is tomorrow, 41 h away.
      tomorrow: Kit.relative('2026-12-02T18:00:00Z', at('2026-12-01T00:21:00Z')),
      // Tue 1 Dec, 23:00: Thu 3 Dec at 01:00 is two days on, though 26 h away.
      twoDays: Kit.relative('2026-12-03T00:00:00Z', at('2026-12-01T22:00:00Z')),
      // Within the day the hours stay.
      hours: Kit.relative('2026-12-01T20:00:00Z', at('2026-12-01T16:40:00Z')),
      minutes: Kit.relative('2026-12-01T20:00:00Z', at('2026-12-01T19:35:00Z')),
      // A week of calendar days, then the server's words.
      week: Kit.relative('2026-12-08T18:00:00Z', at('2026-12-01T09:00:00Z')),
      beyond: Kit.relative('2026-12-09T18:00:00Z', at('2026-12-01T09:00:00Z')),
      past: Kit.relative('2026-12-01T08:00:00Z', at('2026-12-01T09:00:00Z')),
    };
  });
  expect(said).toEqual({ tomorrow: 'Starts tomorrow', twoDays: 'Starts in 2 days',
    hours: 'Starts in 3 h 20 min', minutes: 'Starts in 25 min', week: 'Starts in 7 days',
    beyond: null, past: null });
  await context.close();
});
