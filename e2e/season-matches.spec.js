const { test, expect } = require('@playwright/test');
const gates = require('./season-gates');

// The Matches page (PLAN P1-A, PRODUCT 6.1) through the stub hosted app
// (e2e/season_stub_app.py): its invented Friday 27 November 2026 has a La Liga match in play,
// a Champions League match paused and a Premier League match suspended; Real Madrid play Norte
// the next evening. The page passes the shared gates at 1440, 390 and 320 px in light and
// dark (MH-9, G-1, G-2, G-7), works without script (MH-1, G-12), applies a reader's own
// follow list from the server's panel (MH-10), polls only while the server marks the list
// live and the page is in view (MH-6, G-11), and keeps its old addresses (MH-14).
const NOW = new Date('2026-11-27T18:00:00Z');

function watch(page) {
  const errors = [];
  page.on('pageerror', error => errors.push('pageerror: ' + error.message));
  page.on('console', message => { if (message.type() === 'error') errors.push('console: ' + message.text()); });
  page.on('response', reply => { if (reply.status() >= 400) errors.push(`${reply.status()} ${reply.url()}`); });
  return errors;
}

// A cold Matches view reads one more football-data.org resource per view (PLAN 3.6); the
// stub's caches are warmed first, as the warm run keeps them in production.
test.beforeAll(async ({ request }) => {
  for (let i = 0; i < 5; i++) await request.get('/');
});

test('the page passes every gate at 1440, 390 and 320 px, light and dark', async ({ page }) => {
  test.setTimeout(240000);
  const errors = watch(page);
  for (const address of ['/', '/?filter=following', '/?day=2026-11-24', '/?day=2026-12-01']) {
    const failed = await gates.all(page, async p => {
      await p.clock.install({ time: NOW });
      await p.goto(address);
    });
    expect(failed, address).toEqual([]);
  }
  expect(errors).toEqual([]);
});

test('the answer is first, the date strip and filters are links, and the rows fit a phone', async ({ page }) => {
  await page.clock.install({ time: NOW });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  // MH-2: the answer is above the fold, straight after the H1.
  const answer = page.locator('main .page-answer');
  await expect(answer).toContainText('Real Madrid');
  expect((await answer.boundingBox()).y).toBeLessThan(844);
  // The shown day is today's, marked for assistive technology, and in view in its strip.
  const shown = page.locator('.mh-day[aria-current="date"]');
  await expect(shown).toHaveCount(1);
  await expect(shown).toHaveAccessibleName(/Friday 27 November, today/);
  expect(await shown.evaluate(day => {
    const strip = day.closest('.mh-days').getBoundingClientRect(), box = day.getBoundingClientRect();
    return box.left >= strip.left - 1 && box.right <= strip.right + 1;
  })).toBe(true);
  await expect(page.locator('.mh-day[data-madrid]').first()).toHaveAccessibleName(/Real Madrid play/);
  // MH-9: every row at least 56 px tall on a phone; its star a 44 px target.
  for (const row of await page.locator('.mh-board .ui-match-row').all()) {
    expect((await row.boundingBox()).height).toBeGreaterThanOrEqual(56);
  }
  // In play now while a listed match is in play, its count in the filter strip.
  await expect(page.locator('.mh-live .ui-match-card')).toHaveCount(2);
  await expect(page.locator('.mh-tab[data-tab="in-play"]')).toHaveText('In play (2)');
  // The next day is one link away, and keeps the filter chosen: on a narrow phone the day's
  // neighbour in the strip, on a wider screen the Next arrow too.
  await page.locator('.mh-tab', { hasText: 'La Liga' }).click();
  await expect(page).toHaveURL(/\?comp=la-liga$/);
  await expect(page.locator('.mh-step[rel="next"]')).toBeHidden();
  await page.getByRole('link', { name: /^Saturday 28 November/ }).click();
  await expect(page).toHaveURL(/\?day=2026-11-28&comp=la-liga$/);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/?comp=la-liga');
  await page.locator('.mh-step[rel="next"]').click();
  await expect(page).toHaveURL(/\?day=2026-11-28&comp=la-liga$/);
  await expect(page.locator('.mh-day[aria-current="date"]')).toHaveAccessibleName(/Saturday 28 November/);
  await expect(page.locator('main .page-answer')).toContainText('Real Madrid play Norte at home in La Liga');
});

test('without script the day is whole, and every control is a link or a form', async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await page.goto('/');
  await expect(page.locator('main h1')).toHaveText('Matches');
  await expect(page.locator('main .page-answer')).not.toBeEmpty();
  await expect(page.locator('.mh-days .mh-day')).toHaveCount(11);
  await expect(page.locator('.mh-group')).toHaveCount(3);
  await expect(page.locator('#mh-following')).toContainText('No Real Madrid match on this day.');
  // "Go to a date" is a plain form: its field and its button.
  await page.locator('.mh-goto-input').fill('2026-11-24');
  await page.locator('.mh-goto-submit').click();
  await expect(page).toHaveURL(/\?day=2026-11-24$/);
  await expect(page.locator('main .page-answer')).toContainText('On Tuesday 24 November, Real Madrid beat Test Roma');
  await context.close();
});

test('a reader’s own list replaces Following with the server’s panel, and keeps it', async ({ page }) => {
  await page.clock.install({ time: NOW });
  await page.addInitScript(() => {
    if (!sessionStorage.getItem('seeded')) {
      localStorage.setItem('galactico.following', JSON.stringify({ teams: [90003], players: [], matches: [] }));
      sessionStorage.setItem('seeded', '1');
    }
  });
  const panels = [], polls = [];
  page.on('request', request => {
    if (request.url().includes('/api/season/day/panel')) panels.push(request.url());
    if (request.url().includes('/api/season/day/live')) polls.push(request.url());
  });
  await page.goto('/');
  const section = page.locator('#mh-following');
  await expect(section.locator('.ui-match-row[data-match="100007-ribera-v-a-fc-2026-11-27"]')).toHaveCount(1);
  expect(panels.some(url => /day=2026-11-27&teams=90003$/.test(url))).toBe(true);
  // The poll asks with the same list, so a poll keeps it.
  await page.clock.runFor(61000);
  await expect.poll(() => polls.length).toBe(1);
  expect(polls[0]).toContain('&teams=90003');
  await expect(section.locator('.ui-match-row[data-match="100007-ribera-v-a-fc-2026-11-27"]')).toHaveCount(1);
  await page.reload();
  await expect(section.locator('.ui-match-row[data-match="100007-ribera-v-a-fc-2026-11-27"]')).toHaveCount(1);
  // Unfollow everything: the section says so plainly.
  await page.evaluate(() => Kit.follow('team', 90003, false));
  await expect(section).toContainText('You follow no club or match on this device yet.');
});

test('the list is polled every minute while it is in play and in view, and no longer', async ({ page }) => {
  await page.clock.install({ time: NOW });
  let calls = 0, live = true;
  await page.route('**/api/season/day/live?**', async route => {
    calls++;
    const reply = await route.fetch();
    let body = await reply.text();
    if (!live) body = body.replace(' data-live ', ' ');
    return route.fulfill({ response: reply, body });
  });
  await page.goto('/');
  const board = page.locator('#mh-board');
  await expect(board).toHaveAttribute('data-live', '');
  await page.clock.runFor(59000);
  expect(calls).toBe(0);
  await page.clock.runFor(2000);
  await expect.poll(() => calls).toBe(1);
  await expect(page.locator('#mh-board .ui-match-row')).toHaveCount(3);
  // Hidden, it asks nothing.
  await page.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true });
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await page.clock.runFor(180000);
  expect(calls).toBe(1);
  await page.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true });
    document.dispatchEvent(new Event('visibilitychange'));
  });
  // The server stops marking it live: one more reply, then nothing.
  live = false;
  await page.clock.runFor(2000);
  await expect.poll(() => calls).toBe(2);
  await expect(board).not.toHaveAttribute('data-live', '');
  await page.clock.runFor(300000);
  expect(calls).toBe(2);
});

test('a reply that lands after the tab comes back does not put off the catch-up', async ({ page }) => {
  // The tab is hidden while the first poll is in flight and shown again before its reply
  // lands: the next poll is due a minute after the last one was asked, not after its reply.
  await page.clock.install({ time: NOW });
  let calls = 0, release;
  const held = new Promise(resolve => { release = resolve; });
  // Re-pinned in wave V2 (W01): a reply that changes nothing of the list leaves the board in
  // place, so the held reply carries a goal, and the board's replacement says it has landed.
  await page.route('**/api/season/day/live?**', async route => {
    calls++;
    if (calls !== 1) return route.fulfill({ response: await route.fetch() });
    await held;
    const reply = await route.fetch();
    const body = (await reply.text()).replaceAll(
      'data-kit-key="100007-ribera-v-a-fc-2026-11-27:home">1<',
      'data-kit-key="100007-ribera-v-a-fc-2026-11-27:home">2<');
    return route.fulfill({ response: reply, body });
  });
  await page.goto('/');
  const board = await page.locator('#mh-board').elementHandle();
  await page.clock.runFor(61000);
  await expect.poll(() => calls).toBe(1);
  await page.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true });
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await page.clock.pauseAt(NOW.getTime() + 240000);
  await page.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true });
    document.dispatchEvent(new Event('visibilitychange'));
  });
  release();
  await expect.poll(() => board.evaluate(node => !node.isConnected)).toBe(true);
  await page.clock.runFor(2000);
  await expect.poll(() => calls).toBe(2);
  await page.unrouteAll({ behavior: 'ignoreErrors' });
});

test('a past day is not live and polls nothing', async ({ page }) => {
  await page.clock.install({ time: NOW });
  let calls = 0;
  page.on('request', request => { if (request.url().includes('/api/season/day/live')) calls++; });
  await page.goto('/?day=2026-11-24');
  await expect(page.locator('#mh-board')).not.toHaveAttribute('data-live', '');
  await expect(page.locator('.mh-live')).toHaveCount(0);
  await page.clock.runFor(180000);
  expect(calls).toBe(0);
});

test('old addresses open the page: a day, the old saved filter, an old board id', async ({ page }) => {
  await page.goto('/match-centre?filter=saved');
  await expect(page).toHaveURL(/\/match-centre\?filter=following$/);
  await expect(page.locator('.mh-tab[aria-current="page"]')).toHaveText('Following');
  await page.goto('/?day=2026-11-21');
  await expect(page.locator('main .page-answer')).toContainText('Saturday 21 November');
  // No match page yet (wave P2-A): an old board id opens the old board, which reads it.
  await page.goto('/?match=es.1-2026-0123456789abcdef');
  await expect(page.locator('script[src*="match-centre.js"]')).toHaveCount(1);
});

test('Copy link is offered once script runs, and Go to a date goes on the choice', async ({ page }) => {
  await page.clock.install({ time: NOW });
  await page.goto('/');
  await expect(page.locator('.page-actions .page-copy')).toBeVisible();
  await expect(page.locator('.mh-goto-submit')).toBeHidden();
  await page.locator('.mh-goto-input').evaluate(input => {
    input.value = '2026-11-24';
    input.dispatchEvent(new Event('change', { bubbles: true }));
  });
  await expect(page).toHaveURL(/\?day=2026-11-24$/);
});
