const { test, expect } = require('@playwright/test');
const gates = require('./season-gates');

// The season pages' frame and kit (PLAN P0-B), through the stub hosted app
// (e2e/season_stub_app.py): each template of web/season/ served through the site shell
// (/__skeleton/<page>), and the shared components drawn by the server from the stub's invented
// season (/__gallery). Every page passes the shared gates (e2e/season-gates.js) at 1440, 390
// and 320 px in light and dark; the kit (web/season/kit.js) inserts the server's HTML, keeps the
// reader's follow list on the device, writes local and relative times, swaps only the site's own
// season panels, and polls only what the server marks live while the page is in view.
const FILES = ['matches', 'match', 'competitions', 'competition', 'team', 'player', 'search',
  'following', 'builder'];

/** The stub's season pages: page key -> template file, from its own listing. */
async function skeletons(request) {
  const listing = await (await request.get('/__skeleton/')).text();
  const found = {};
  for (const [, key, file] of listing.matchAll(/href="\/__skeleton\/([^"]+)">[^<]*<\/a> \(season\/([a-z]+)\.html\)/g)) {
    found[key] = file;
  }
  return found;
}

function watch(page) {
  const errors = [];
  page.on('pageerror', error => errors.push('pageerror: ' + error.message));
  page.on('console', message => { if (message.type() === 'error') errors.push('console: ' + message.text()); });
  page.on('response', reply => { if (reply.status() >= 400) errors.push(`${reply.status()} ${reply.url()}`); });
  return errors;
}

test('every template is served through the shell, with the kit, the sheet and prefetch', async ({ page, request }) => {
  const pages = await skeletons(request);
  // Each of the nine templates is a page of the shell the stub serves.
  expect([...new Set(Object.values(pages))].sort()).toEqual([...FILES].sort());
  for (const [key, file] of Object.entries(pages)) {
    const errors = watch(page);
    const assets = {};
    page.on('response', reply => {
      const url = new URL(reply.url());
      if (url.pathname.startsWith('/static/season/')) assets[url.pathname] = reply;
    });
    const reply = await page.goto(`/__skeleton/${key}`);
    expect(reply.status(), key).toBe(200);
    await expect(page.locator('main#main')).toHaveAttribute('data-season-page', file);
    // The kit and the component sheet, at their content-versioned addresses, kept a year.
    for (const name of ['/static/season/season-components.css', '/static/season/kit.js']) {
      expect(assets[name], `${key} loads ${name}`).toBeTruthy();
      expect(assets[name].status()).toBe(200);
      expect(new URL(assets[name].url()).searchParams.get('v')).toMatch(/^[0-9a-f]{8}$/);
      expect(assets[name].headers()['cache-control']).toContain('immutable');
    }
    // One global, frozen; the shell's own script is there before it.
    expect(await page.evaluate(() => [typeof Site, typeof Kit, Object.isFrozen(Kit),
      typeof Kit.swap, typeof Kit.tabs, typeof Kit.poll, typeof Kit.follow])).toEqual(
      ['object', 'object', true, 'function', 'function', 'function', 'function']);
    // Prefetch on hover, never prerender, of the site's own entity pages (PLATFORM 6.3).
    const rules = JSON.parse(await page.locator('script[type="speculationrules"]').textContent());
    expect(Object.keys(rules)).toEqual(['prefetch']);
    expect(rules.prefetch[0].eagerness).toBe('moderate');
    expect(JSON.stringify(rules)).toContain('/teams/*');
    // The answer-first order, with the slots the view fills.
    expect(await gates.template(page), key).toEqual([]);
    expect(errors, key).toEqual([]);
    page.removeAllListeners('response');
    page.removeAllListeners('console');
    page.removeAllListeners('pageerror');
  }
});

test('every template fits 1440, 390 and 320 px in light and dark, and its words are clean', async ({ page, request }) => {
  test.setTimeout(240000);
  const pages = await skeletons(request);
  const once = {};
  for (const [key, file] of Object.entries(pages)) {
    if (once[file]) continue;
    once[file] = key;
    const failed = await gates.all(page, p => p.goto(`/__skeleton/${key}`), { answer: false });
    expect(failed, key).toEqual([]);
  }
});

test('the shared components pass every gate in light and dark', async ({ page }) => {
  test.setTimeout(180000);
  const errors = watch(page);
  const failed = await gates.all(page, p => p.goto('/__gallery'), { template: false });
  expect(failed).toEqual([]);
  expect(errors).toEqual([]);
  // The selected standings row is the one gold thing on the page, with its edge.
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/__gallery');
  const selected = page.locator('.ui-standings tr[data-selected]');
  await expect(selected).toHaveCount(1);
  expect(await selected.evaluate(row => getComputedStyle(row).boxShadow)).toContain(gates.GOLD);
  // A plate is text on a tile, hidden from a screen reader, with its club's name beside it.
  for (const plate of await page.locator('.ui-match-row .ui-club').all()) {
    await expect(plate).toHaveAttribute('aria-hidden', 'true');
  }
  await expect(page.locator('main img')).toHaveCount(0);
});

test('a match list is two lines on a phone and one line on a wide screen', async ({ page }) => {
  for (const [width, lines] of [[390, 2], [1440, 1]]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/__gallery');
    const row = page.locator('.ui-match-row').first();
    const [home, away] = await row.locator('.ui-match-row-team .ui-club').evaluateAll(
      plates => plates.map(p => p.getBoundingClientRect().top));
    expect(Math.abs(home - away) < 2 ? 1 : 2, `${width} px`).toBe(lines);
    const height = (await row.boundingBox()).height;
    expect(height).toBeGreaterThanOrEqual(width < 640 ? 56 : 44);
    // The star is a 44 px target, named for its match, outside the row's one link.
    const star = row.locator('.ui-follow-icon');
    const box = await star.boundingBox();
    expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(44);
    await expect(star).toHaveAccessibleName(/^Follow .+ v .+/);
    expect(await star.evaluate(s => s.closest('a') === null)).toBe(true);
  }
});

test('following lives on this device: Real Madrid by default, the old saved matches merged', async ({ page }) => {
  await page.addInitScript(() => {
    if (!sessionStorage.getItem('seeded')) {
      localStorage.setItem('galactico.saved-fixtures', JSON.stringify(['es.1-2026-0000000000000001']));
      sessionStorage.setItem('seeded', '1');
    }
  });
  await page.goto('/__gallery');
  // No list stored: Real Madrid, and the old board's saved match, joined on the first read.
  expect(await page.evaluate(() => Kit.following())).toEqual(
    { teams: [86], players: [], matches: ['es.1-2026-0000000000000001'] });
  const madrid = page.locator('button.ui-follow[data-follow="team"][data-follow-id="86"]');
  await expect(madrid).toHaveAttribute('aria-pressed', 'true');
  await expect(madrid).toHaveAccessibleName('Following Real Madrid');
  const other = page.locator('button.ui-follow[data-follow="team"][data-follow-id="90001"]');
  await expect(other).toHaveAttribute('aria-pressed', 'false');
  await expect(other).toHaveAccessibleName('Follow A FC');
  await other.click();
  await expect(other).toHaveAttribute('aria-pressed', 'true');
  await expect(other.locator('.ui-follow-label')).toHaveText('Following');
  // Every row of a followed club carries the mark; a reload keeps the list.
  const rows = page.locator('.ui-match-row[data-home^="90001-"], .ui-match-row[data-away^="90001-"]');
  expect(await rows.count()).toBeGreaterThan(0);
  for (const row of await rows.all()) await expect(row).toHaveAttribute('data-followed', '');
  await page.reload();
  await expect(other).toHaveAttribute('aria-pressed', 'true');
  await expect(other).toHaveAccessibleName('Following A FC');
  // Real Madrid can be unfollowed; its rows lose the mark.
  await madrid.click();
  await expect(madrid).toHaveAttribute('aria-pressed', 'false');
  await expect(madrid).toHaveAccessibleName('Follow Real Madrid');
  const madridRows = page.locator('.ui-match-row[data-home="86-real-madrid"], .ui-match-row[data-away="86-real-madrid"]');
  for (const row of await madridRows.all()) {
    const followsOther = await row.evaluate(r => /^90001-/.test(r.dataset.home) || /^90001-/.test(r.dataset.away));
    if (!followsOther) await expect(row).not.toHaveAttribute('data-followed', '');
  }
  expect((await page.evaluate(() => Kit.following())).teams).toEqual([90001]);
  // The panel's query: each kind's ids in one order, the cache key, whatever the follow order.
  await page.evaluate(() => { Kit.follow('team', 86); Kit.follow('player', 12); Kit.follow('player', 3); });
  expect(await page.evaluate(() => Kit.followingQuery())).toBe(
    'teams=86,90001&players=3,12&matches=es.1-2026-0000000000000001');
});

test('times are the reader’s own: local kick-offs, the weekday where the day differs, and Starts in', async ({ browser }) => {
  const context = await browser.newContext({ timezoneId: 'Asia/Tokyo', baseURL: process.env.GALACTICO_STUB_URL });
  const page = await context.newPage();
  await page.clock.install({ time: new Date('2026-11-27T18:00:00Z') });
  await page.goto('/__gallery');
  const checked = await page.evaluate(() => [...document.querySelectorAll('time[data-local]')].map(node => {
    const when = new Date(node.getAttribute('datetime'));
    const clock = when.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Tokyo' });
    return { form: node.getAttribute('data-local'), text: node.textContent, clock };
  }));
  expect(checked.length).toBeGreaterThan(3);
  for (const { form, text, clock } of checked) {
    if (form === 'time') expect(text).toMatch(new RegExp(`^${clock}( (Mon|Tue|Wed|Thu|Fri|Sat|Sun))?$`));
    if (form === 'day-time') expect(text).toMatch(new RegExp(`^(Mon|Tue|Wed|Thu|Fri|Sat|Sun) \\d{1,2} [A-Z][a-z]{2} · ${clock}$`));
  }
  // An evening kick-off in Madrid is the next morning in Tokyo: the weekday says so.
  expect(checked.some(({ form, text }) => form === 'time' && / [A-Z][a-z]{2}$/.test(text))).toBe(true);
  // Re-pinned in wave V2 (the rich stub): the gallery also draws a kick-off past the week,
  // whose relative time stays empty; every one the kit writes reads as the reader's own.
  const said = await page.locator('time[data-relative]').allTextContents();
  expect(said.filter(Boolean).length).toBeGreaterThan(0);
  for (const text of said.filter(Boolean)) {
    expect(text).toMatch(/^Starts (in \d+ (min|h( \d+ min)?|days)|tomorrow)$/);
  }
  await context.close();
});

test('the kit swaps only the site’s own season panels, and a failed one offers a retry', async ({ page }) => {
  await page.goto('/__gallery');
  expect(await page.evaluate(() => [
    Kit.fragment('https://example.com/api/season/day/panel'),
    Kit.fragment('/api/match-centre/summary'),
    Kit.fragment('/api/season/day/live'),
    Kit.fragment('/static/season/kit.js'),
  ])).toEqual([null, null, null, null]);
  expect(await page.evaluate(() => Kit.fragment('/api/season/teams/86-real-madrid/panel?tab=squad').pathname))
    .toBe('/api/season/teams/86-real-madrid/panel');
  let fail = true;
  await page.route('**/api/season/probe/panel**', route => fail ? route.abort()
    : route.fulfill({ contentType: 'text/html; charset=utf-8', body: '<p class="probe">Server words.</p>' }));
  await page.evaluate(() => {
    const box = document.createElement('div');
    box.id = 'probe';
    document.querySelector('main').append(box);
  });
  expect(await page.evaluate(() => Kit.swap(document.getElementById('probe'), 'https://example.com/api/season/probe/panel'))).toBe(false);
  await page.evaluate(() => Kit.swap(document.getElementById('probe'), '/api/season/probe/panel'));
  const box = page.locator('#probe');
  await expect(box.getByRole('button', { name: 'Retry' })).toBeVisible();
  await expect(box).not.toHaveAttribute('aria-busy', 'true');
  fail = false;
  await box.getByRole('button', { name: 'Retry' }).click();
  await expect(box.locator('.probe')).toHaveText('Server words.');
  await expect(box).toHaveAttribute('data-loaded', '');
});

test('tabs show the server’s panel, load another on first opening, and keep the tab in the address', async ({ page }) => {
  let asked = 0;
  await page.route('**/api/season/probe/panel?tab=second', route => {
    asked++;
    return route.fulfill({ contentType: 'text/html; charset=utf-8', body: '<p class="second">Second panel.</p>' });
  });
  await page.goto('/__gallery');
  await page.evaluate(() => {
    const root = document.createElement('section');
    root.innerHTML = '<div class="ui-tablist" role="tablist" aria-label="Probe" data-kit-tabs>'
      + '<a class="ui-tab" role="tab" id="t1" href="?tab=first" aria-controls="p1" aria-selected="true">First</a>'
      + '<a class="ui-tab" role="tab" id="t2" href="?tab=second" aria-controls="p2" aria-selected="false" data-panel="/api/season/probe/panel?tab=second">Second</a></div>'
      + '<section class="ui-tabpanel" role="tabpanel" id="p1" aria-labelledby="t1" data-loaded><p>First panel.</p></section>'
      + '<section class="ui-tabpanel" role="tabpanel" id="p2" aria-labelledby="t2" hidden></section>';
    document.querySelector('main').append(root);
    Kit.enhance(root);
  });
  const length = await page.evaluate(() => history.length);
  await page.getByRole('tab', { name: 'Second' }).click();
  await expect(page.getByRole('tab', { name: 'Second' })).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('#p2 .second')).toBeVisible();
  await expect(page.locator('#p1')).toBeHidden();
  await expect(page).toHaveURL(/\?tab=second$/);
  expect(await page.evaluate(() => history.length)).toBe(length);
  // The arrow keys move between tabs; a panel loaded once is not asked for again.
  await page.keyboard.press('ArrowLeft');
  await expect(page.getByRole('tab', { name: 'First' })).toBeFocused();
  await expect(page.locator('#p1')).toBeVisible();
  await page.keyboard.press('End');
  await expect(page.locator('#p2 .second')).toBeVisible();
  expect(asked).toBe(1);
  await expect(page.getByRole('tab', { name: 'Second' })).toHaveAttribute('tabindex', '0');
});

test('only a view the server marks live is polled, every minute while it is in view', async ({ page }) => {
  await page.clock.install({ time: new Date('2026-11-27T18:00:00Z') });
  let calls = 0, live = true, goals = 1;
  await page.route('**/api/season/probe/live', route => {
    calls++;
    goals++;
    const mark = live ? ' data-live' : '';
    return route.fulfill({ contentType: 'text/html; charset=utf-8',
      body: `<div id="live"${mark} data-poll="/api/season/probe/live"><b data-kit-key="result">${goals}–0</b>`
        + `<p class="sr-only" data-announce>Goal reported: Norte ${goals}–0 A FC.</p></div>` });
  });
  await page.goto('/__gallery');
  await page.evaluate(() => {
    const box = document.createElement('div');
    box.innerHTML = '<div id="still" data-poll="/api/season/probe/live"><b>0–0</b></div>'
      + '<div id="live" data-live data-poll="/api/season/probe/live"><b data-kit-key="result">1–0</b></div>';
    document.querySelector('main').append(box);
    Kit.enhance(box);
  });
  await page.clock.runFor(59000);
  expect(calls).toBe(0);
  await page.clock.runFor(2000);
  await expect.poll(() => calls).toBe(1);
  await expect(page.locator('#live b')).toHaveText('2–0');
  await expect(page.locator('#live b')).toHaveClass(/is-changed/);
  await expect(page.locator('[data-kit-live-region]')).toHaveText('Goal reported: Norte 2–0 A FC.');
  // Hidden, it asks nothing; in view again, it asks once the minute is up.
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
  await page.clock.runFor(1000);
  await expect.poll(() => calls).toBe(2);
  // The server stops marking it live: one more reply, then nothing.
  live = false;
  await page.clock.runFor(61000);
  await expect.poll(() => calls).toBe(3);
  await expect(page.locator('#live')).not.toHaveAttribute('data-live', '');
  await page.clock.runFor(300000);
  expect(calls).toBe(3);
});

// Phase V, wave V2 (N-W01, V1-B1-16, V1-B2-08): with script off every Follow star and the
// Team, Player, Competition and builder "Copy link" buttons were shown and did nothing.
test('with script off no button that needs script is shown', async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false, baseURL: process.env.GALACTICO_STUB_URL });
  const page = await context.newPage();
  const shown = [];
  for (const path of ['/', '/teams/86-real-madrid', '/teams/90002-norte', '/players/70016-vinicio-ala',
    '/competitions/la-liga', '/matches/100008-real-madrid-v-norte-2026-11-28', '/following', '/lineup/builder']) {
    await page.goto(path);
    const dead = await page.locator('main button.ui-follow, main button.page-copy, main button[data-bd-copy]').evaluateAll(
      nodes => nodes.filter(node => node.getClientRects().length && getComputedStyle(node).visibility !== 'hidden')
        .map(node => `${node.className} "${(node.textContent || node.getAttribute('aria-label') || '').trim().slice(0, 30)}"`));
    dead.forEach(item => shown.push(`${path}: ${item}`));
  }
  expect(shown).toEqual([]);
  await context.close();
});
