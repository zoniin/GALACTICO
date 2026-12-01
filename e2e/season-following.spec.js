const { test, expect } = require('@playwright/test');
const gates = require('./season-gates');

// Following (/following) and Real Madrid's matchday squad on the Match page, PLAN P3-B and
// PRODUCT 6.8 and 6.2 (section 2), through the stub hosted app (e2e/season_stub_app.py:
// football-data.org's invented world, Wikipedia's invented season article, Friday 27 November
// 2026 at 19:00 in Madrid).
//
// Each test is one way the page could fail a reader: a page past the screen, small text or
// targets on a phone (FL-7, the MH-9 gates); a first view that needs script (FL-1); a reader's
// list asked for more than once, out of order or past 30 of a kind (FL-2); Real Madrid still
// followed somewhere after the reader unfollowed them (FL-3); a shared list that changes this
// device before "Follow all" (FL-4); a cookie (FL-5); a matchday squad shown where its checks
// do not hold, or with a word about injury, suspension or a player being out (MP-7).

const PAGE = '/following';
const PANEL = '/api/season/following/panel';
const KEY = 'galactico.following';
const SHARED = '/following?team=86,90001&player=70017';
const HOME_WIN = '/matches/100001-real-madrid-v-a-fc-2026-08-22';
const CUP = '/matches/atletico-prueba-v-real-madrid-2026-10-28';
const LIST = { teams: [90021, 86, 90001], players: [71012, 70017], matches: [] };

function watch(page) {
  const errors = [];
  page.on('pageerror', error => errors.push('pageerror: ' + error.message));
  page.on('console', message => { if (message.type() === 'error') errors.push('console: ' + message.text()); });
  page.on('response', reply => {
    if (reply.status() >= 400 && !reply.url().includes('/favicon')) errors.push(`${reply.status()} ${reply.url()}`);
  });
  return errors;
}

// A cold view is partial by design (PLAN 3.6, three requests); the views before it fill it.
async function warm(page, path) {
  for (let i = 0; i < 4; i++) await page.request.get(path);
}

function query(list) {
  return ['teams', 'players', 'matches'].filter(k => list[k].length)
    .map(k => `${k}=${[...list[k]].map(Number).sort((a, b) => a - b).join(',')}`).join('&');
}

async function store(page, list) {
  await page.addInitScript(([key, value]) => {
    if (!window.sessionStorage.getItem('fl-test-set')) {
      window.localStorage.setItem(key, JSON.stringify(value));
      window.sessionStorage.setItem('fl-test-set', '1');
    }
  }, [KEY, list]);
}

async function clubs(page) {
  return page.locator('#fl-board .fl-club').evaluateAll(cards => cards.map(c => c.getAttribute('data-club')));
}

test('Following passes every gate at 1440, 390 and 320 px in light and dark', async ({ page }) => {
  test.setTimeout(240000);
  const errors = watch(page);
  await warm(page, PAGE);
  await warm(page, SHARED);
  await warm(page, `${PANEL}?${query(LIST)}`);
  expect(await gates.all(page, p => p.goto(PAGE))).toEqual([]);
  expect(await gates.all(page, p => p.goto(SHARED), { focus: false })).toEqual([]);
  await page.addInitScript(([key, value]) => window.localStorage.setItem(key, JSON.stringify(value)), [KEY, LIST]);
  const custom = await gates.all(page, async p => {
    await p.goto(PAGE);
    await expect(p.locator('#fl-board')).toHaveAttribute('data-fl-query', query(LIST));
  }, { template: false, answer: false, focus: false });
  expect(custom).toEqual([]);
  expect(errors).toEqual([]);
});

test('with no stored list the HTML is Real Madrid’s card, the same with script off', async ({ browser, page }) => {
  await warm(page, PAGE);
  const context = await browser.newContext({ javaScriptEnabled: false });
  const off = await context.newPage();
  await off.goto(PAGE);
  await expect(off.locator('main h1')).toHaveText('Following');
  await expect(off.locator('main .page-answer')).toHaveText(/^You follow Real Madrid; they play Norte at home in La Liga on Saturday 28 November\.$/);
  await expect(off.locator('.fl-club')).toHaveCount(1);
  await expect(off.locator('.fl-club')).toHaveAttribute('data-club', '86-real-madrid');
  await expect(off.locator('.fl-club .fl-fixture[data-kind="next"] .ui-match-row')).toBeVisible();
  await expect(off.locator('.fl-club .fl-fixture[data-kind="last"] .ui-outcome')).toBeVisible();
  await expect(off.locator('.fl-club .fl-place')).toHaveCount(2);
  // What needs the script (copy, clear) is not shown without it.
  await expect(off.locator('[data-kit-copy]')).toBeHidden();
  await expect(off.locator('[data-fl-clear]')).toBeHidden();
  await expect(off.locator('.fl-manage')).not.toHaveAttribute('open', '');
  await context.close();
  // With script, the default list asks the server for nothing more.
  const asked = [];
  page.on('request', r => { if (r.url().includes(PANEL)) asked.push(r.url()); });
  await page.goto(PAGE);
  await page.waitForLoadState('networkidle');
  expect(asked).toEqual([]);
});

test('a stored list is asked for once, ids sorted and 30 of a kind at most', async ({ page }) => {
  await warm(page, `${PANEL}?${query(LIST)}`);
  const asked = [];
  page.on('request', r => { if (r.url().includes(PANEL)) asked.push(new URL(r.url()).search.slice(1)); });
  await store(page, LIST);
  await page.goto(PAGE);
  await expect(page.locator('#fl-board')).toHaveAttribute('data-fl-query', query(LIST));
  await page.waitForLoadState('networkidle');
  expect(asked).toEqual([query(LIST)]);
  // The server's order, printed: Real Madrid first, then A to Z; players A to Z.
  expect(await clubs(page)).toEqual(['86-real-madrid', '90001-a-fc', '90021-test-albion']);
  await expect(page.locator('.fl-player .fl-player-name')).toHaveText(['Ciro Arco', 'Kai Delantero']);
  await expect(page.locator('.page-answer')).toHaveText(/^You follow 3 clubs and 2 players; /);
  await expect(page.locator('#fl-board .ui-order')).toContainText('Real Madrid first while you follow them');

  // Thirty-five clubs stored: thirty asked for, in numeric order.
  const many = { teams: Array.from({ length: 35 }, (_, i) => 91040 - i), players: [], matches: [] };
  const seen = [];
  const other = await page.context().newPage();
  other.on('request', r => { if (r.url().includes(PANEL)) seen.push(new URL(r.url()).searchParams.get('teams')); });
  await other.addInitScript(([key, value]) => window.localStorage.setItem(key, JSON.stringify(value)), [KEY, many]);
  await other.goto(PAGE);
  await other.waitForLoadState('networkidle');
  expect(seen.length).toBe(1);
  const ids = seen[0].split(',').map(Number);
  expect(ids.length).toBe(30);
  expect(ids).toEqual([...ids].sort((a, b) => a - b));
  await other.close();
});

test('unfollowing Real Madrid removes them everywhere; their page stays', async ({ page }) => {
  await warm(page, PAGE);
  await warm(page, '/?day=2026-11-28');
  await page.goto('/?day=2026-11-28');
  await expect(page.locator('#mh-following .ui-match-row')).toHaveCount(1);
  await page.goto(PAGE);
  await page.locator('.fl-manage > summary').click();
  const madrid = page.locator('.fl-manage-item .ui-follow[data-follow="team"][data-follow-id="86"]');
  await expect(madrid).toHaveAttribute('aria-pressed', 'true');
  await madrid.click();
  await expect(page.locator('.fl-club')).toHaveCount(0);
  await expect(page.locator('.page-answer')).toHaveText('You don’t follow any club or player on this device yet.');
  await expect(page.locator('[data-fl-follow-madrid]')).toBeVisible();
  // The Matches page's Following group follows the stored list.
  await page.goto('/?day=2026-11-28');
  await expect(page.locator('#mh-following .ui-match-row')).toHaveCount(0);
  // The Real Madrid page is still there, its star off.
  await page.goto('/teams/86-real-madrid');
  await expect(page.locator('main h1')).toHaveText('Real Madrid');
  await expect(page.locator('.tm-hero .ui-follow')).toHaveAttribute('aria-pressed', 'false');
  // Following them again from the empty page brings the card back.
  await page.goto(PAGE);
  await page.locator('[data-fl-follow-madrid]').click();
  await expect(page.locator('.fl-club')).toHaveCount(1);
  expect(await clubs(page)).toEqual(['86-real-madrid']);
});

test('clearing the list asks first, then empties it', async ({ page }) => {
  await store(page, LIST);
  await page.goto(PAGE);
  await expect(page.locator('#fl-board')).toHaveAttribute('data-fl-query', query(LIST));
  await page.locator('.fl-manage > summary').click();
  const share = page.locator('.fl-manage [data-kit-copy]');
  await expect(share).toBeVisible();
  await expect(share).toHaveAttribute('data-kit-copy', '/following?team=86,90001,90021&player=70017,71012');
  const clear = page.locator('[data-fl-clear]');
  await clear.click();
  await expect(clear).toHaveText('Press again to clear this device’s list');
  expect(await clubs(page)).toHaveLength(3);
  await clear.click();
  await expect(page.locator('.page-answer')).toHaveText('You don’t follow any club or player on this device yet.');
  const kept = await page.evaluate(key => JSON.parse(window.localStorage.getItem(key)), KEY);
  expect(kept).toEqual({ teams: [], players: [], matches: [] });
});

test('a shared list changes nothing on this device until “Follow all on this device”', async ({ page }) => {
  await warm(page, SHARED);
  await page.goto(SHARED);
  await expect(page.locator('main h1')).toHaveText('A shared list');
  await expect(page.locator('main [data-follow]')).toHaveCount(0);
  await expect(page.locator('.fl-manage')).toHaveCount(0);
  expect(await clubs(page)).toEqual(['86-real-madrid', '90001-a-fc']);
  const before = await page.evaluate(key => JSON.parse(window.localStorage.getItem(key)), KEY);
  expect(before === null || (before.teams.length === 1 && before.teams[0] === 86)).toBe(true);
  await page.getByRole('button', { name: 'Follow all on this device' }).click();
  const after = await page.evaluate(key => JSON.parse(window.localStorage.getItem(key)), KEY);
  expect(after.teams).toEqual([86, 90001]);
  expect(after.players).toEqual([70017]);
  await page.getByRole('link', { name: 'Open your list' }).click();
  await expect(page).toHaveURL(/\/following$/);
  // The stored list differs from the default, so the board is the panel the kit swaps in:
  // asked until it is there (P4 root step: read once, it could land mid-swap).
  await expect.poll(() => clubs(page)).toEqual(['86-real-madrid', '90001-a-fc']);
  await expect(page.locator('.fl-player .fl-player-name')).toHaveText(['Kai Delantero']);
});

test('a change in another tab reaches the stars and the board here', async ({ page }) => {
  await warm(page, PAGE);
  await page.goto(PAGE);
  const other = await page.context().newPage();
  await other.goto('/teams/86-real-madrid');
  await other.locator('.tm-hero .ui-follow').click();
  await expect(page.locator('.fl-club')).toHaveCount(0);
  await other.close();
});

test('nothing is kept on the server: no cookie', async ({ page }) => {
  await page.goto(PAGE);
  await store(page, LIST);
  await page.goto(PAGE);
  await page.waitForLoadState('networkidle');
  await page.goto(SHARED);
  expect(await page.context().cookies()).toEqual([]);
  const reply = await page.request.get(`${PANEL}?${query(LIST)}`);
  expect(reply.headers()['set-cookie']).toBeUndefined();
});

// Re-pinned in wave V2 (C02, the rich stub, P3-B R2): the stub now holds Real Madrid's
// players' lists of matches, read as the app starts (as the warm run keeps them), and its
// invented Rúben Banda has a birth date of his own, so every check holds and the squad is
// shown; the withheld state stays covered by tests/test_season_following.py.
test('the matchday squad is shown where its checks hold: by position, who appeared ticked', async ({ page }) => {
  await warm(page, HOME_WIN);
  await page.goto(HOME_WIN);
  const squad = page.locator('#mp-squad');
  await expect(squad.locator('h2')).toHaveText('Real Madrid’s matchday squad');
  await expect(squad.locator('.mp-squad-groups .mp-player')).toHaveCount(20);
  await expect(squad.locator('.mp-group-title')).toHaveText([/^Goalkeepers/, /^Defenders/, /^Midfielders/, /^Forwards/]);
  await expect(squad.locator('details.mp-not-named > summary')).toHaveText('Not named (2)');
  await expect(squad.locator('details.mp-not-named')).not.toHaveAttribute('open', '');
  expect(await squad.innerText()).not.toMatch(/\b(injur\w*|suspen\w*|out)\b/i);
  // Summary's order: the goals, then the squad, which carries who appeared (C01).
  const order = await page.locator('#mp-panel-summary > section').evaluateAll(s => s.map(x => x.id));
  expect(order.indexOf('mp-goals')).toBeLessThan(order.indexOf('mp-squad'));
  // A cup tie has no matchday squad: football-data.org lists none there.
  await warm(page, CUP);
  await page.goto(CUP);
  await expect(page.locator('#mp-squad')).toHaveCount(0);
});

// Phase V, wave V2 (C11, V1-B1-15): with a stored list without Real Madrid, the answer read
// "You follow Real Madrid; …" until the board for the stored list arrived, then changed.
test('the answer waits, marked busy, until the stored list is read: no default sentence first', async ({ page }) => {
  const list = { teams: [90003], players: [], matches: [] };
  await warm(page, `${PANEL}?${query(list)}`);
  let release;
  const held = new Promise(resolve => { release = resolve; });
  await page.route(`**${PANEL}?**`, async route => { await held; return route.fulfill({ response: await route.fetch() }); });
  await store(page, list);
  await page.goto(PAGE);
  const answer = page.locator('.page-header .page-answer');
  await expect(answer).toHaveAttribute('aria-busy', 'true');
  // Neutral while it waits: the default list's sentence is not shown to the reader.
  expect(await answer.evaluate(node => getComputedStyle(node).color)).toMatch(/rgba\(\d+, \d+, \d+, 0\)|transparent/);
  release();
  await expect(answer).toHaveText(/^You follow Ribera;/);
  await expect(answer).not.toHaveAttribute('aria-busy', 'true');
  expect(await answer.evaluate(node => getComputedStyle(node).color)).not.toMatch(/rgba\(\d+, \d+, \d+, 0\)|transparent/);
  await page.unrouteAll({ behavior: 'ignoreErrors' });
});

test('with the default list the answer shows at once, and with script off it is never hidden', async ({ page, browser }) => {
  await warm(page, PAGE);
  await page.goto(PAGE);
  const answer = page.locator('.page-header .page-answer');
  await expect(answer).toHaveText(/^You follow Real Madrid/);
  await expect(answer).not.toHaveAttribute('aria-busy', 'true');
  expect(await answer.evaluate(node => getComputedStyle(node).color)).not.toMatch(/rgba\(\d+, \d+, \d+, 0\)|transparent/);
  const context = await browser.newContext({ javaScriptEnabled: false });
  const off = await context.newPage();
  await off.goto(PAGE);
  expect(await off.locator('.page-header .page-answer').evaluate(node => getComputedStyle(node).color))
    .not.toMatch(/rgba\(\d+, \d+, \d+, 0\)|transparent/);
  await context.close();
});

// Phase V, wave V2 (W12, the web part of G14; V1-B1-05, V1-R-17): task 5, "follow a club, see
// its next match on Matches", needed a workaround: Matches said only that none of the clubs
// followed played on the day. Keyed on G14's interface: the Following group's empty state
// links the followed club's next day (a.mh-next-followed).
test('task 5: following Norte, Matches on a day Norte does not play links Norte’s next match', async ({ page }) => {
  await page.clock.install({ time: new Date('2026-11-27T18:00:00Z') });
  for (const path of ['/teams/90002-norte', '/', '/api/season/day/panel?day=2026-11-27&teams=90002']) {
    await warm(page, path);
  }
  await page.goto('/teams/90002-norte');
  await page.locator('main button.ui-follow').first().click();
  await page.evaluate(() => Kit.follow('team', 86, false));
  expect((await page.evaluate(() => Kit.following())).teams).toEqual([90002]);
  await page.goto('/');
  const section = page.locator('#mh-following');
  const next = section.locator('a.mh-next-followed');
  await expect(next).toHaveAttribute('href', /^\/\?day=2026-11-28/);
  await expect(section).toContainText('Norte play next on Saturday 28 November');
  await next.click();
  await expect(page).toHaveURL(/\?day=2026-11-28/);
  await expect(page.locator('#mh-following .ui-match-row[data-match^="100008-"]')).toHaveCount(1);
});
