const { test, expect } = require('@playwright/test');
const gates = require('./season-gates');

// The lineup builder (/lineup/builder), PLAN L3-A, REC 8 and PRODUCT 6.9, through the stub
// hosted app (e2e/season_stub_app.py: football-data.org's invented world, Wikipedia's invented
// season article, Friday 27 November 2026 at 19:00 in Madrid; the next fixture is Real Madrid
// v Norte on Saturday 28 November).
//
// Each test is one way the page could fail a reader (REC's Playwright list, items 1 to 8, and
// LB-1 to LB-9): a page past the screen, small text or targets, gold off the selected plate; a
// change the browser worked out rather than the server, or that costs more than one request; a
// panel that takes focus and does not give it back; a link that does not reopen the same
// criteria; a state without its sentence; a page that needs script for its first view.

const PATH = '/lineup/builder';
const PANEL = '/api/season/lineup/builder/panel';

function watch(page) {
  const errors = [];
  page.on('pageerror', error => errors.push('pageerror: ' + error.message));
  page.on('console', message => { if (message.type() === 'error') errors.push('console: ' + message.text()); });
  page.on('response', reply => {
    const status = reply.status();
    if (status >= 400 && status !== 422 && !reply.url().includes('/favicon')) errors.push(`${status} ${reply.url()}`);
  });
  return errors;
}

// A cold view is partial by design (PLAN 3.6, two requests); the views before it fill it.
async function warm(page, path) {
  for (let i = 0; i < 3; i++) await page.request.get(path);
}

// The requests the page makes for its own fragment while `act` runs.
async function asks(page, act) {
  const seen = [];
  const listen = request => { if (new URL(request.url()).pathname.startsWith('/api/season/lineup/builder')) seen.push(request.url()); };
  page.on('request', listen);
  await act();
  await page.waitForLoadState('networkidle');
  page.off('request', listen);
  return seen.map(url => { const u = new URL(url); return u.pathname + u.search; });
}

async function answer(page) {
  return (await page.locator('main .page-answer').textContent()).trim();
}

test('the builder passes every gate at 1440, 390 and 320 px in light and dark', async ({ page }) => {
  test.setTimeout(240000);
  const errors = watch(page);
  await warm(page, PATH);
  const failed = await gates.all(page, p => p.goto(PATH));
  expect(failed).toEqual([]);
  // The same with a position's reasons open, and with a plate off its first choice.
  const open = await gates.all(page, async p => {
    await p.goto(PATH + '?formation=4-2-3-1&lock=ST.19');
    await p.locator('.bd-slot[data-slot="RCB"]').click();
  }, { template: false, copy: false, focus: false });
  expect(open).toEqual([]);
  expect(errors).toEqual([]);
});

test('LB-1: the first view (opponent, board, answer, the first reasons) is in the HTML with script off', async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await page.goto(PATH);
  await expect(page.locator('main h1')).toHaveText('Which XI do your criteria pick against Norte?');
  // Re-pinned in wave V2 (N-G23): the answer quotes the preset's name.
  await expect(page.locator('main .page-answer')).toContainText(/^Against Norte at home on Sat 28 Nov, the criteria of “Season use” pick this \d-\d-\d(-\d)?\./);
  await expect(page.locator('.bd-fixture[aria-current="true"]')).toContainText('Norte');
  await expect(page.locator('.bd-slots .bd-slot')).toHaveCount(11);
  await expect(page.locator('.bd-why[data-shown]')).toHaveCount(1);
  await expect(page.locator('.bd-why[data-shown] .bd-facts tbody tr').first()).toBeVisible();
  // A plate links to its reasons: with script off the address's target shows them.
  const rcm = page.locator('.bd-slot[data-slot="RCM"]');
  await rcm.click();
  await expect(page).toHaveURL(/#bd-why-RCM$/);
  await expect(page.locator('#bd-why-RCM')).toBeVisible();
  await expect(page.locator('#bd-why-GK')).toBeHidden();
  // A preset is an ordinary link the server answers.
  await page.locator('.bd-preset', { hasText: 'Goals' }).click();
  await expect(page).toHaveURL(/\/lineup\/builder\?preset=goals$/);
  await expect(page.locator('main .page-answer')).toContainText('the criteria of “Goals” pick');
  // A formation is a GET form with its button.
  await page.locator('.bd-shape-form select').selectOption('3-5-2');
  await page.locator('.bd-shape-form button[type="submit"]').click();
  await expect(page).toHaveURL(/formation=3-5-2/);
  await expect(page.locator('.bd-shape-name')).toContainText('3-5-2');
  await context.close();
});

test('the opponent picker opens on the next fixture; another changes the H1 and the answer, from the server', async ({ page }) => {
  const errors = watch(page);
  await warm(page, PATH);
  await page.goto(PATH);
  const cards = page.locator('.bd-fixtures .bd-fixture');
  await expect(cards.first()).toHaveAttribute('aria-current', 'true');
  const before = await answer(page);
  const seen = await asks(page, () => cards.nth(1).click());
  expect(seen).toEqual([PANEL + '?fixture=100009']);
  await expect(page).toHaveURL(PATH + '?fixture=100009');
  await expect(page.locator('main .page-answer')).toContainText('Against Norte away on Sun 6 Dec');
  expect(await answer(page)).not.toBe(before);
  await expect(page.locator('.bd-fixtures .bd-fixture').nth(1)).toHaveAttribute('aria-current', 'true');
  // Another club: a hypothetical fixture on today's facts, said so.
  await page.locator('.bd-another > summary').click();
  await page.locator('.bd-club-form select').selectOption('90011-test-roma');
  await page.locator('.bd-club-form input[value="away"]').check({ force: true });
  await page.locator('.bd-club-form button[type="submit"]').click();
  await expect(page.locator('main h1')).toHaveText('Which XI do your criteria pick against Test Roma?');
  await expect(page).toHaveURL(/opponent=90011-test-roma&venue=away/);
  await expect(page.locator('.bd-note-hypothetical')).toBeVisible();
  // Back goes to the fixture before, from the history.
  await page.goBack();
  await expect(page).toHaveURL(PATH + '?fixture=100009');
  await expect(page.locator('main h1')).toHaveText('Which XI do your criteria pick against Norte?');
  expect(errors).toEqual([]);
});

test('Past matches replays a played match: the pick before it, each pick marked appeared or not', async ({ page }) => {
  // REC 8.10 and Playwright item 7's replay, from root step L4 (E-14 has run; /replay is on).
  const errors = watch(page);
  await warm(page, PATH);
  await page.goto(PATH);
  await page.locator('.bd-past > summary').click();
  const select = page.locator('.bd-past-form select[name="match"]');
  await expect(select).toBeVisible();
  const key = await select.locator('option').first().getAttribute('value');
  const seen = await asks(page, () => page.locator('.bd-past-form button[type="submit"]').click());
  expect(seen).toEqual([PANEL + '?match=' + key]);
  await expect(page).toHaveURL(PATH + '?match=' + key);
  await expect(page.locator('main h1')).toHaveText(/^Which XI did these criteria pick before /);
  await expect(page.locator('.bd-replay-note')).toContainText('Agreement with who played is not a measure of the picks.');
  await expect(page.locator('.bd-slots .bd-slot[data-appeared]')).toHaveCount(11);
  await expect(page.locator('.bd-past > summary')).toHaveAttribute('aria-current', 'true');
  // A preset keeps the match first; a fixture leaves the replay.
  await page.locator('.bd-presets .bd-preset', { hasText: 'Goals' }).click();
  await expect(page).toHaveURL(PATH + '?match=' + key + '&preset=goals');
  await expect(page.locator('main h1')).toHaveText(/^Which XI did these criteria pick before /);
  await page.locator('.bd-fixtures a.bd-fixture').first().click();
  await expect(page).toHaveURL(PATH + '?preset=goals');
  await expect(page.locator('main h1')).toHaveText('Which XI do your criteria pick against Norte?');
  expect(errors).toEqual([]);
});

test('LB-4: a preset and a criterion moved are one GET each with a canonical link; keyboard works', async ({ page }) => {
  const errors = watch(page);
  await warm(page, PATH + '?lists=MF:pos,goals,apps');
  await page.goto(PATH);
  const seen = await asks(page, () => page.locator('.bd-preset', { hasText: 'Recent appearances' }).click());
  expect(seen).toEqual([PANEL + '?preset=recent']);
  await expect(page.locator('main .page-answer')).toContainText('Recent appearances');
  // Re-pinned in wave V2 (C02, the rich stub): the stub reads Real Madrid's matchday-squad
  // lists as it starts, as the warm run keeps them, so the preset's named criterion reads and
  // no line says it is off; a plate's reasons give it.
  await expect(page.locator('.bd-off')).toHaveCount(0);
  await expect(page.locator('#bd-why-ST')).toContainText(/named in \d+ of the matchday squads/);
  await page.goto(PATH + '?lists=MF:pos,goals,apps');
  const adjust = page.locator('#bd-adjust');
  if (!(await adjust.evaluate(box => box.open))) await adjust.locator(':scope > summary').click();
  const mf = page.locator('section.bd-family[aria-labelledby="bd-family-MF"]');
  await expect(mf.locator('.bd-chip-label')).toHaveText(['Listed position', 'Goals, all competitions', 'Appearances, all competitions']);
  const down = mf.locator('.bd-chip').nth(1).locator('a[aria-label="Move Goals, all competitions down"]');
  await down.focus();
  const moved = await asks(page, () => page.keyboard.press('Enter'));
  // Re-pinned in wave V2 (C15, Phase V decisions): one GET for the view; Adjust criteria's
  // body, open here, is its own part, asked for once it opens again in the new view.
  expect(moved[0]).toBe(PANEL + '?lists=MF:pos,apps,goals');
  expect(moved.slice(1)).toEqual(moved.length > 1 ? [PANEL + '?lists=MF:pos,apps,goals&part=adjust'] : []);
  await expect(page).toHaveURL(PATH + '?lists=MF:pos,apps,goals');
  await expect(mf.locator('.bd-chip-label')).toHaveText(['Listed position', 'Appearances, all competitions', 'Goals, all competitions']);
  // Focus stays with the criterion moved (now last: its Move up), and the change is read out.
  const focused = await page.evaluate(() => document.activeElement.getAttribute('aria-label'));
  expect(focused).toBe('Move Goals, all competitions up');
  await expect(page.locator('[data-kit-live-region]')).toContainText('Goals, all competitions is now 3rd of 3 for midfielders.');
  // The browser orders nothing: the chips came from the server in the new order.
  expect(errors).toEqual([]);
});

test('lock, mark unavailable and make available re-pick and say what moved; a swap is an edited lineup', async ({ page }) => {
  const errors = watch(page);
  await warm(page, PATH + '?formation=4-3-3');
  await page.goto(PATH + '?formation=4-3-3');
  const striker = page.locator('.bd-slot[data-slot="ST"]');
  const number = await striker.getAttribute('data-number');
  await striker.click();
  const why = page.locator('#bd-why-ST');
  await expect(why).toBeVisible();
  await why.getByRole('link', { name: 'Mark unavailable' }).click();
  await expect(page).toHaveURL(new RegExp(`out=${number}`));
  // W3-04: what the declaration moved is said on the board, above the pitch.
  await expect(page.locator('.bd-board .bd-board-declared .bd-changes')).toContainText(/^With \S+ marked unavailable, /);
  await expect(page.locator('.bd-out-list')).toContainText(number);
  expect(await page.locator('.bd-slot[data-slot="ST"]').getAttribute('data-number')).not.toBe(number);
  await page.locator('.bd-out-list').getByRole('link', { name: 'Make available' }).click();
  await expect(page).toHaveURL(PATH + '?formation=4-3-3');
  await expect(page.locator('.bd-slot[data-slot="ST"]')).toHaveAttribute('data-number', number);
  // Lock: the plate carries a padlock, and his panel offers Unlock.
  await page.locator('.bd-slot[data-slot="RW"]').click();
  await page.locator('#bd-why-RW').getByRole('link', { name: 'Lock here' }).click();
  await expect(page).toHaveURL(/lock=RW\.\d+/);
  await expect(page.locator('.bd-slot[data-slot="RW"] .bd-lock')).toHaveCount(1);
  await expect(page.locator('#bd-why-RW')).toBeVisible();
  await expect(page.locator('#bd-why-RW').getByRole('link', { name: 'Unlock' })).toBeVisible();
  // Swap: two plates change places; the server writes how the lineup compares with the pick.
  await page.goto(PATH + '?formation=4-3-3');
  await page.locator('.bd-slot[data-slot="LW"]').click();
  await page.locator('#bd-why-LW').getByRole('button', { name: 'Swap with another player' }).click();
  await expect(page.locator('[data-bd-swap-note]')).toBeVisible();
  await page.locator('.bd-slot[data-slot="RW"]').click();
  await expect(page).toHaveURL(/xi=\d+(-\d+){10}/);
  await expect(page.locator('.bd-status')).toHaveText('Your lineup');
  await expect(page.locator('.bd-board-note p').first()).toContainText(/^This 4-3-3 /);
  // A bench player, then the position he takes.
  await page.goto(PATH + '?formation=4-3-3');
  const bench = page.locator('.bd-reserve:not([data-out])').last();
  const benchNumber = await bench.getAttribute('data-number');
  await bench.click();
  await page.locator('.bd-slot[data-slot="ST"]').click();
  await expect(page.locator('.bd-slot[data-slot="ST"]')).toHaveAttribute('data-number', benchNumber);
  await expect(page.locator('.bd-board-note p').first()).toContainText('keeps 10 of the 11 picks');
  expect(errors).toEqual([]);
});

test('Why opens on a tap or Enter, takes focus and gives it back; on a phone it is a bottom sheet', async ({ page }) => {
  await warm(page, PATH);
  await page.goto(PATH);
  // Desktop: beside the board; Enter on a plate opens its reasons, Escape returns.
  const lcb = page.locator('.bd-slot[data-slot="LCB"]');
  await lcb.focus();
  await page.keyboard.press('ArrowRight');
  await expect(page.locator('.bd-slot[data-slot="RCB"]')).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.locator('#bd-why-RCB')).toBeVisible();
  await expect(page.locator('#bd-why-RCB')).toBeFocused();
  await expect(page.locator('.bd-slot[data-slot="RCB"]')).toHaveAttribute('data-selected', '');
  expect(await page.locator('.bd-slot[data-selected]').count()).toBe(1);
  await page.keyboard.press('Escape');
  await expect(page.locator('.bd-slot[data-slot="RCB"]')).toBeFocused();
  // LB-7: the selected plate is gold, and nothing else on the page is.
  const plate = page.locator('.bd-slot[data-slot="RCB"] .ln-plate');
  await expect.poll(() => plate.evaluate(el => getComputedStyle(el).backgroundColor)).toContain(gates.GOLD);
  expect(await gates.gold(page)).toEqual([]);
  // Phone: a bottom sheet over a dimmed page; Close gives focus back to the plate.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(PATH);
  const whys = page.locator('.bd-whys');
  await expect(whys).toBeHidden();
  await page.locator('.bd-slot[data-slot="DM"]').click();
  await expect(page.locator('main')).toHaveAttribute('data-bd-sheet', '');
  await expect(page.locator('#bd-why-DM')).toBeFocused();
  const box = await whys.boundingBox();
  expect(Math.round(box.y + box.height)).toBeGreaterThanOrEqual(843);
  await page.locator('#bd-why-DM').getByRole('button', { name: 'Close' }).click();
  await expect(page.locator('main')).not.toHaveAttribute('data-bd-sheet', '');
  await expect(page.locator('.bd-slot[data-slot="DM"]')).toBeFocused();
});

test('a share link reopens the same criteria; a link the page refuses says so above the default pick', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  const asked = PATH + '?preset=goals&formation=4-4-2&out=9';
  await warm(page, asked);
  await page.goto(asked);
  const shown = await answer(page);
  // Re-pinned in wave V2 (N-G26 and N-W01): Copy link is a link to the share address, which
  // the script copies.
  await page.getByRole('link', { name: 'Copy link' }).click();
  await expect(page.locator('.ui-toast')).toHaveText('Link copied. It opens these criteria against this opponent.');
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(new URL(copied).pathname + new URL(copied).search).toBe(PATH + '?fixture=100008&preset=goals&formation=4-4-2&out=9');
  await page.goto(copied);
  expect(await answer(page)).toBe(shown);
  // Save on this device, then Open your saved criteria from another view.
  await page.getByRole('button', { name: 'Save on this device' }).click();
  await expect(page.locator('.ui-toast')).toContainText('Saved on this device.');
  await page.goto(PATH);
  const saved = page.getByRole('link', { name: 'Open your saved criteria' });
  await expect(saved).toBeVisible();
  await saved.click();
  await expect(page).toHaveURL(/preset=goals&formation=4-4-2&out=9/);
  // Undo: the change before, from this visit's history.
  await page.locator('.bd-preset', { hasText: 'Season use' }).click();
  await expect(page).toHaveURL(/formation=4-4-2&out=9$/);
  await page.getByRole('button', { name: 'Undo' }).click();
  await expect(page).toHaveURL(/preset=goals&formation=4-4-2&out=9/);
  // A refused link: 422, one plain sentence that does not echo it, the default pick below.
  const reply = await page.goto(PATH + '?lists=XX:zz');
  expect(reply.status()).toBe(422);
  await expect(page.locator('.bd-refused')).toBeVisible();
  await expect(page.locator('.bd-refused')).not.toContainText('XX');
  await expect(page.locator('.bd-slots .bd-slot')).toHaveCount(11);
});

test('the conflict, the list for a position and the ties have their sentences', async ({ page }) => {
  const errors = watch(page);
  await warm(page, PATH + '?formation=4-3-3&out=1,13');
  await page.goto(PATH + '?formation=4-3-3&out=1,13');
  await expect(page.locator('.bd-status')).toHaveText('No XI with what you declared');
  await expect(page.locator('.bd-board-conflict p')).toContainText(/^Goalkeeper has no player left on its list: /);
  await expect(page.locator('.bd-slot-open[data-empty]')).toHaveCount(1);
  await page.locator('.bd-repair').first().click();
  await expect(page.locator('.bd-slots a.bd-slot')).toHaveCount(11);
  // The whole list for a position, from its reasons.
  await page.goto(PATH);
  await page.locator('.bd-slot[data-slot="RCM"]').click();
  await page.locator('#bd-why-RCM').getByRole('link', { name: 'The whole list for this position' }).click();
  const lists = page.locator('#bd-lists');
  await expect(lists).toHaveAttribute('open', '');
  await expect(lists.locator('.bd-list-head')).toContainText(/^Right central midfield has \d+ players on its list/);
  await lists.locator('select[name="list"]').selectOption('ST');
  await expect(lists.locator('.bd-list-head')).toContainText(/^Striker has /);
  // The ties, worked out when opened.
  await page.locator('#bd-ties > summary').click();
  await expect(page.locator('#bd-ties .bd-ties-members p').first()).toContainText(/^(In every XI that ties|No player is in every)/);
  expect(errors).toEqual([]);
});

test('LB-6: Open on the lineup board shows the same eleven in the same shape', async ({ page }) => {
  await warm(page, PATH + '?formation=4-4-2');
  await page.goto(PATH + '?formation=4-4-2');
  const names = await page.locator('.bd-slots .bd-slot .ln-plate span').allTextContents();
  await page.getByRole('link', { name: 'Open on the lineup board' }).click();
  await expect(page).toHaveURL(/\/lineup\?formation=4-4-2&xi=/);
  await expect(page.locator('#formation')).toHaveValue('4-4-2');
  const board = page.locator('.ln-slots .ln-plate span');
  await expect(board).toHaveCount(11);
  expect((await board.allTextContents()).slice().sort()).toEqual(names.slice().sort());
});

test('the builder is reached from Matches by the pages’ own links (the crawl gate)', async ({ page }) => {
  await page.goto('/');
  const lineup = page.locator('a[data-nav="lineup"]').first();
  await expect(lineup).toHaveAttribute('href', PATH);
  await lineup.click();
  await expect(page).toHaveURL(PATH);
  await expect(page.locator('main h1')).toContainText('Which XI do your criteria pick against');
  await expect(page.locator('.site-subnav a[aria-current="page"]')).toContainText('Lineup builder');
});

// ---------------------------------------------------------------- Phase V, wave V2

/** The focused element, said briefly: its tag and its data-bd-key (or class). */
function focusNow(page) {
  return page.evaluate(() => {
    const el = document.activeElement;
    if (!el || el === document.body) return 'BODY';
    return `${el.tagName}${el.getAttribute('data-bd-key') ? ' ' + el.getAttribute('data-bd-key') : ''}${el.className && typeof el.className === 'string' ? '.' + el.className.split(' ')[0] : ''}`;
  });
}

/** Focus the control, press Enter, wait for the page's fragment, and say where focus is. */
async function enter(page, control) {
  await control.focus();
  const landed = page.waitForResponse(reply => reply.url().includes(PANEL));
  await page.keyboard.press('Enter');
  await landed;
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(150);
  // Root step V3: a control inside Adjust criteria waits for that body (asked for after the
  // view, C15) before focus goes back to it; 'networkidle' is a load state already reached, so
  // it does not wait for that second GET. Give focus up to 5 s to land; never landing still
  // reads BODY and fails.
  await page.waitForFunction(() => document.activeElement && document.activeElement !== document.body,
    null, { timeout: 5000 }).catch(() => {});
  return focusNow(page);
}

// V4-05: a step folded under the board on a phone (#bd-fold-opponent, #bd-fold-criteria),
// opened as a reader opens it; from 641 px it is always open and its summary is not drawn.
async function openFold(page, key) {
  const fold = page.locator(`#bd-fold-${key}`);
  if (!(await fold.evaluate(box => box.open))) await fold.locator(':scope > summary').click();
  await expect(fold).toHaveAttribute('open', '');
}

async function openAdjust(page) {
  const adjust = page.locator('#bd-adjust');
  if (!(await adjust.evaluate(box => box.open))) await adjust.locator(':scope > summary').click();
  await expect(adjust.locator('.bd-family').first()).toBeVisible();
}

// Phase W last step (W3-04): a lock's line now sits on the board, above the pitch, so a lock
// moves the whole pitch down. The plates glide only for a move on the pitch, measured from the
// pitch's corner: none for the lock (the XI is the same), some when a player is marked out.
test('a line that comes above the pitch makes no plate glide; a player who moves does', async ({ page }) => {
  const errors = watch(page);
  for (const path of [PATH + '?formation=4-3-3', PATH + '?formation=4-3-3&lock=LB.2',
    PATH + '?formation=4-3-3&lock=LB.2&out=9']) await warm(page, path);
  await page.addInitScript(() => {
    window.__glides = 0;
    const animate = Element.prototype.animate;
    Element.prototype.animate = function (...args) {
      if (this.matches && this.matches('.bd-slot')) window.__glides += 1;
      return animate.apply(this, args);
    };
  });
  await page.goto(PATH + '?formation=4-3-3');
  await page.locator('.bd-page[data-bd-js]').waitFor({ state: 'attached' });
  await page.locator('.bd-slot[data-slot="LB"]').click();
  const locked = page.waitForResponse(reply => reply.url().includes(PANEL));
  await page.locator('#bd-why-LB [data-bd-key="lock-LB"]').click();
  await locked;
  await expect(page.locator('.bd-board .bd-board-declared')).toContainText('locked at left-back');
  await page.waitForTimeout(100);
  expect(await page.evaluate(() => window.__glides)).toBe(0);
  await page.locator('.bd-slot[data-slot="ST"]').click();
  const marked = page.waitForResponse(reply => reply.url().includes(PANEL));
  await page.locator('#bd-why-ST [data-bd-key="out-9"]').click();
  await marked;
  await expect(page.locator('.bd-board .bd-board-declared')).toContainText('marked unavailable');
  await page.waitForTimeout(100);
  expect(await page.evaluate(() => window.__glides)).toBeGreaterThan(0);
  expect(errors).toEqual([]);
});

// W07 (V1-B2-02): after lock, unavailable, add, remove, a mini board or a repair, focus fell
// to <body>: the control used was gone and its fallback could not take focus.
test('focus never falls to the page after a change: each control hands it to its successor', async ({ page }) => {
  test.setTimeout(120000);
  const errors = watch(page);
  for (const path of [PATH, PATH + '?lock=LB.2', PATH + '?out=2', PATH + '?out=1,13', PATH + '?lists=W:pos,apps,last']) await warm(page, path);
  await page.goto(PATH);
  // Lock here → Unlock; Unlock → Lock here.
  await page.locator('.bd-slot[data-slot="LB"]').click();
  expect(await enter(page, page.locator('#bd-why-LB [data-bd-key="lock-LB"]'))).toBe('A unlock-LB.ui-btn');
  expect(await enter(page, page.locator('#bd-why-LB [data-bd-key="unlock-LB"]'))).toBe('A lock-LB.ui-btn');
  // Mark unavailable → Make available; Make available → Mark unavailable.
  await page.locator('.bd-slot[data-slot="LB"]').click();
  expect(await enter(page, page.locator('#bd-why-LB [data-bd-key="out-2"]'))).toMatch(/^A in-2\./);
  expect(await enter(page, page.locator('[data-bd-key="in-2"]').first())).toMatch(/^A out-2\./);
  // A criterion added → its chip's Remove; removed → the family's next chip, else its Add.
  // Re-pinned at root step V3 (D01): Season use's wide list now holds four criteria (its floor
  // first), the most a list takes, so it has no Add; the registered three-criterion list has.
  await page.goto(PATH + '?lists=W:pos,apps,last');
  await page.locator('.bd-page[data-bd-js]').waitFor({ state: 'attached' });
  await openAdjust(page);
  await page.locator('details[data-bd-key="W-add"] > summary').click();
  const added = await enter(page, page.locator('[data-bd-key="W-add-goals"]'));
  expect(added).toMatch(/^A W-goals-(remove|up|down)/);
  await openAdjust(page);
  const removed = await enter(page, page.locator('[data-bd-key="W-goals-remove"]'));
  expect(removed).not.toBe('BODY');
  expect(removed).toMatch(/W-/);
  // A mini board → the picked mini board.
  const mini = page.locator('a.bd-mini').first();
  expect(await enter(page, mini)).toMatch(/^DIV\.bd-mini|^DIV.*bd-mini/);
  expect(await page.evaluate(() => document.activeElement.hasAttribute('data-picked'))).toBe(true);
  // A conflict's repair → the board's status line.
  await page.goto(PATH + '?out=1,13');
  expect(await enter(page, page.locator('[data-bd-key="repair-0"]'))).not.toBe('BODY');
  expect(await page.evaluate(() => Boolean(document.activeElement.closest('.bd-stage, .bd-board, .bd-board-head, .bd-shape-head') || document.activeElement.matches('.bd-status, #bd-step-3, #bd-board-head')))).toBe(true);
  // A window ("Last 10") and a floor keep focus on the chip they changed.
  await page.goto(PATH);
  await openAdjust(page);
  const windowLink = page.locator('[data-bd-key="W-last-w10"]');
  if (await windowLink.count()) expect(await enter(page, windowLink)).not.toBe('BODY');
  expect(errors).toEqual([]);
});

// W08 (V1-B2-03): after "Pick against them" or "Replay this match" the popover reopened over
// the page, and neither Escape nor a click outside closed it.
test('Another club and Past matches close once used, and on Escape or a click outside', async ({ page }) => {
  const errors = watch(page);
  await warm(page, PATH);
  await page.goto(PATH);
  const another = page.locator('details.bd-another');
  await another.locator(':scope > summary').click();
  await expect(another).toHaveAttribute('open', '');
  await page.keyboard.press('Escape');
  await expect(another).not.toHaveAttribute('open', '');
  await expect(another.locator(':scope > summary')).toBeFocused();
  await another.locator(':scope > summary').click();
  await page.locator('main h1').click();
  await expect(another).not.toHaveAttribute('open', '');
  // Used: closed, focus on the chosen card.
  await another.locator(':scope > summary').click();
  await page.locator('.bd-club-form select').selectOption('90011-test-roma');
  await page.locator('.bd-club-form button[type="submit"]').click();
  await expect(page.locator('main h1')).toHaveText('Which XI do your criteria pick against Test Roma?');
  await expect(page.locator('details.bd-another')).not.toHaveAttribute('open', '');
  expect(await page.evaluate(() => document.activeElement.matches('.bd-fixture[aria-current="true"]'))).toBe(true);
  // Past matches: the same.
  const past = page.locator('details.bd-past');
  await past.locator(':scope > summary').click();
  await page.keyboard.press('Escape');
  await expect(past).not.toHaveAttribute('open', '');
  await past.locator(':scope > summary').click();
  await page.locator('.bd-past-form button[type="submit"]').click();
  await expect(page.locator('main h1')).toHaveText(/^Which XI did these criteria pick before /);
  await expect(page.locator('details.bd-past')).not.toHaveAttribute('open', '');
  expect(await page.evaluate(() => document.activeElement.matches('.bd-fixture[aria-current="true"]'))).toBe(true);
  expect(errors).toEqual([]);
});

// W09 (V1-B2-04): at 320 px the list for a position painted a name under its "where" text;
// W10 (V1-B2-05): its position select, the club and match selects and Home and Away were under
// 44 px on a phone.
test('on a phone the list, another club and a replay pass the gates, nothing overlapping', async ({ page }) => {
  test.setTimeout(180000);
  for (const path of [PATH + '?list=LB', PATH + '?match=200003']) await warm(page, path);
  const states = {
    list: async p => { await p.goto(PATH + '?list=LB#bd-lists'); },
    // V4-05: on a phone the opponent's step is folded under the board; it opens first.
    another: async p => { await p.goto(PATH); await openFold(p, 'opponent'); await p.locator('details.bd-another > summary').click(); },
    past: async p => { await p.goto(PATH); await openFold(p, 'opponent'); await p.locator('details.bd-past > summary').click(); },
    replay: async p => { await p.goto(PATH + '?match=200003'); },
  };
  for (const [name, open] of Object.entries(states)) {
    const failed = await gates.all(page, open, { widths: [[390, 844], [320, 700]], template: false, answer: false, copy: false, focus: false });
    expect(failed, name).toEqual([]);
  }
  for (const [width, height] of [[390, 844], [320, 700]]) {
    await page.setViewportSize({ width, height });
    await page.goto(PATH + '?list=LB#bd-lists');
    await gates.settle(page);
    expect(await gates.overlap(page, '#bd-lists .bd-list-players', '.bd-list-name'), `${width}`).toEqual([]);
  }
});

// N-W03 (V1-B2-11): a form changed with script on left "lists=GK%3Apos%2Capps%7E3" in the
// address bar and the panel request, while links and the share give the readable spelling.
// N-W05 (V1-B2-19): choosing a past match loaded the replay at once, then its button again.
test('a form sends the readable query; Past matches waits for its button', async ({ page }) => {
  const errors = watch(page);
  await warm(page, PATH);
  await page.goto(PATH);
  await openAdjust(page);
  const floor = page.locator('select[data-bd-key="W-apps-floor"]');
  const value = await floor.locator('option').nth(1).getAttribute('value');
  const seen = await asks(page, () => floor.selectOption(value));
  // One GET for the view; Adjust criteria's body, open here, is its own part (C15).
  expect(seen.filter(url => !url.includes('part=adjust')).length).toBe(1);
  for (const url of seen) expect(url).not.toMatch(/%3A|%2C|%7E|%3B|%40/i);
  // Re-pinned at root step V3 (D01): Season use's lists lead with the floor apps~1.
  expect(seen[0]).toMatch(/lists=W:apps~1,pos,apps~/);
  expect(page.url()).not.toMatch(/%3A|%2C|%7E/i);
  // Past matches: choosing a match asks nothing; its button asks once.
  await page.locator('details.bd-past > summary').click();
  const select = page.locator('.bd-past-form select[name="match"]');
  const options = await select.locator('option').evaluateAll(nodes => nodes.map(node => node.value));
  const chosen = await asks(page, () => select.selectOption(options[options.length - 1]));
  expect(chosen).toEqual([]);
  const sent = await asks(page, () => page.locator('.bd-past-form button[type="submit"]').click());
  // One ask, for the match chosen, keeping the criteria the page shows.
  expect(sent.length).toBe(1);
  expect(sent[0]).toMatch(new RegExp(`^${PANEL.replace(/\//g, '\\/')}\\?match=${options[options.length - 1]}(&|$)`));
  expect(errors).toEqual([]);
});

// C15 (Phase V decisions): a part the page sends empty, with its own address (data-bd-lazy),
// is asked for once when it first opens, and filled; the page's own content is untouched.
test('a disclosure sent empty is asked for once when it opens, and filled', async ({ page }) => {
  let asked = 0;
  await page.route('**/api/season/lineup/builder/panel?part=adjust**', route => {
    asked++;
    return route.fulfill({ contentType: 'text/html; charset=utf-8', body: '<p class="probe-part">The part.</p>' });
  });
  await warm(page, PATH);
  await page.goto(PATH);
  await page.evaluate(() => {
    const box = document.createElement('details');
    box.id = 'bd-probe';
    box.setAttribute('data-bd-lazy', '/api/season/lineup/builder/panel?part=adjust&probe=1');
    box.innerHTML = '<summary>Probe</summary><div class="probe-body"></div>';
    document.querySelector('.bd-page').append(box);
    const inner = document.createElement('details');
    inner.id = 'bd-probe-2';
    inner.innerHTML = '<summary>Probe 2</summary><div class="probe-body-2" data-bd-lazy="/api/season/lineup/builder/panel?part=adjust&probe=2"></div>';
    document.querySelector('.bd-page').append(inner);
  });
  await page.locator('#bd-probe > summary').click();
  await expect(page.locator('#bd-probe .probe-body .probe-part')).toHaveText('The part.');
  await page.locator('#bd-probe > summary').click();
  await page.locator('#bd-probe > summary').click();
  await page.locator('#bd-probe-2 > summary').click();
  await expect(page.locator('#bd-probe-2 .probe-body-2 .probe-part')).toHaveText('The part.');
  expect(asked).toBe(2);
});

// V4-05 (Phase W): on a phone (640 px and below) the first screen is the answer, its buttons
// and then the board with its pitch; the opponent and the criteria come under the board as two
// closed summaries ("Opponent: Norte, home · Change", "Criteria: Season use · Change") that
// open in place, in the keyboard's and a screen reader's order too. Phase X (X-02) gives wide
// screens the same order, the summaries beside the board from 1100 px.
test('V4-05: on a phone the board follows the answer; the opponent and the criteria fold under it', async ({ page }) => {
  const errors = watch(page);
  await warm(page, PATH);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(PATH);
  await gates.settle(page);
  // The pitch starts within the first screen, above the phone's tab bar.
  const pitch = await page.locator('.bd-slots').boundingBox();
  const bar = await page.locator('.site-nav').boundingBox();
  expect(pitch.y).toBeLessThan(Math.min(844, bar.y) - 160);
  const opponent = page.locator('#bd-fold-opponent');
  const criteria = page.locator('#bd-fold-criteria');
  await expect(opponent.locator(':scope > summary')).toHaveAccessibleName('Opponent: Norte, home · Change');
  await expect(criteria.locator(':scope > summary')).toHaveAccessibleName('Criteria: Season use · Change');
  for (const fold of [opponent, criteria]) {
    expect(await fold.evaluate(box => box.open)).toBe(false);
    await expect(fold.locator(':scope > summary')).toBeVisible();
  }
  await expect(page.locator('.bd-fixtures')).toBeHidden();
  await expect(page.locator('.bd-presets')).toBeHidden();
  // Under the board, in the page's order (what a keyboard and a screen reader follow).
  const order = await page.evaluate(() => {
    const board = document.querySelector('.bd-board');
    const fold = document.querySelector('#bd-fold-opponent');
    const after = Boolean(board.compareDocumentPosition(fold) & Node.DOCUMENT_POSITION_FOLLOWING);
    return { after, gap: Math.round(fold.getBoundingClientRect().top - board.getBoundingClientRect().bottom) };
  });
  expect(order.after).toBe(true);
  expect(order.gap).toBeGreaterThanOrEqual(0);
  // The keyboard reaches the board before the summaries.
  await page.locator('[data-bd-save]').focus();
  const reached = [];
  for (let step = 0; step < 40 && !reached.includes('fold'); step++) {
    await page.keyboard.press('Tab');
    reached.push(await page.evaluate(() => {
      const el = document.activeElement;
      if (el.closest('.bd-board')) return 'board';
      if (el.closest('.bd-fold')) return 'fold';
      return 'other';
    }));
  }
  expect(reached.indexOf('board')).toBeGreaterThanOrEqual(0);
  expect(reached.indexOf('board')).toBeLessThan(reached.indexOf('fold'));
  // A summary opens in place with the keyboard, says so, and a choice in it is the server's.
  await opponent.locator(':scope > summary').focus();
  await page.keyboard.press('Enter');
  expect(await opponent.evaluate(box => box.open)).toBe(true);
  await expect(page.locator('.bd-fixtures')).toBeVisible();
  await expect(opponent.locator(':scope > summary')).toHaveAccessibleName('Opponent: Norte, home · Close');
  await page.locator('.bd-fixtures .bd-fixture').nth(1).click();
  await expect(page.locator('main .page-answer')).toContainText('Against Norte away on Sun 6 Dec');
  await expect(page.locator('#bd-fold-opponent > summary')).toHaveAccessibleName(/^Opponent: Norte, away · /);
  await expect(page.locator('#bd-fold-criteria')).not.toHaveAttribute('open', '');
  await page.locator('#bd-fold-criteria > summary').click();
  await page.locator('.bd-preset', { hasText: 'Goals' }).click();
  await expect(page.locator('#bd-fold-criteria > summary')).toHaveAccessibleName(/^Criteria: Goals · /);
  // Re-pinned in Phase X (X-02): a laptop has the phone's order too, the two summaries closed
  // beside the board (from 1100 px), above "Why he is picked", and the board under the answer.
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(PATH);
  await gates.settle(page);
  await expect(page.locator('#bd-fold-opponent > summary')).toBeVisible();
  await expect(page.locator('.bd-fixtures')).toBeHidden();
  await expect(page.locator('.bd-presets')).toBeHidden();
  const top = await page.evaluate(() => ({
    answer: document.querySelector('main .page-answer').getBoundingClientRect().bottom,
    board: document.querySelector('.bd-board').getBoundingClientRect(),
    controls: document.querySelector('.bd-controls').getBoundingClientRect(),
    whys: document.querySelector('.bd-whys').getBoundingClientRect().top,
  }));
  expect(top.answer).toBeLessThan(top.board.top);
  expect(top.controls.left).toBeGreaterThanOrEqual(top.board.right);
  expect(top.controls.top).toBeLessThan(top.board.top + 8);
  expect(top.controls.bottom).toBeLessThanOrEqual(top.whys);
  expect(errors).toEqual([]);
});

test('V4-05: with script off a phone still has the board first and both steps under it', async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false, viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await context.newPage();
  await page.goto(PATH);
  const pitch = await page.locator('.bd-slots').boundingBox();
  expect(pitch.y).toBeLessThan(844 - 160);
  const board = await page.locator('.bd-board').boundingBox();
  const fold = await page.locator('#bd-fold-opponent > summary').boundingBox();
  expect(fold.y).toBeGreaterThan(board.y + board.height - 1);
  // Each step works without script: its summary opens it, a choice is an ordinary link.
  const criteria = page.locator('#bd-fold-criteria');
  if (!(await criteria.evaluate(box => box.open))) await criteria.locator(':scope > summary').click();
  await page.locator('.bd-preset', { hasText: 'Goals' }).click();
  await expect(page).toHaveURL(/\/lineup\/builder\?preset=goals$/);
  await expect(page.locator('main .page-answer')).toContainText('the criteria of “Goals” pick');
  await context.close();
});

// X-02 (Phase X; X0-builder-01, -09 and -11): on a laptop the XI was below the first screen
// (0 of 11 plates at 1280 by 720, 1440 by 900 and 1536 by 864) and the answer named nobody. Now,
// on every width: the answer, its buttons, then the board, with the opponent and the criteria
// as two summaries beside it (under it below 1100 px) above Why; the answer names the eleven.
async function platesInView(page) {
  return page.evaluate(() => [...document.querySelectorAll('.bd-slots .bd-slot')].filter(plate => {
    const box = plate.getBoundingClientRect();
    return box.height > 0 && box.top >= 0 && box.bottom <= window.innerHeight;
  }).length);
}

test('X-02: the XI is on a laptop’s first screen with script on and off, and the answer names the eleven', async ({ browser, page }) => {
  test.setTimeout(120000);
  await warm(page, PATH);
  const reply = await (await page.request.get('/api/season/lineup/builder/pick')).json();
  const shorts = reply.xi.map(entry => entry.player.short);
  expect(shorts).toHaveLength(11);
  for (const js of [true, false]) {
    for (const [width, height, least] of [[1440, 900, 9], [1536, 864, 9], [1280, 720, 5]]) {
      const context = await browser.newContext({ javaScriptEnabled: js, viewport: { width, height } });
      const view = await context.newPage();
      await view.goto(PATH);
      if (js) await gates.settle(view);
      expect(await platesInView(view), `${width}x${height}, script ${js ? 'on' : 'off'}`).toBeGreaterThanOrEqual(least);
      const words = await view.locator('main .page-answer').textContent();
      for (const name of shorts) expect(words, name).toContain(name);
      // The two summaries are on the first screen, beside the board from 1100 px.
      for (const key of ['opponent', 'criteria']) {
        const summary = await view.locator(`#bd-fold-${key} > summary`).boundingBox();
        expect(summary, key).not.toBeNull();
        expect(summary.y + summary.height, key).toBeLessThanOrEqual(height);
      }
      await context.close();
    }
  }
  // The phone is unchanged (V4-05): 6 of 11 plates above 844 px, the board's top at 437.
  for (const js of [true, false]) {
    const context = await browser.newContext({ javaScriptEnabled: js, viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
    const view = await context.newPage();
    await view.goto(PATH);
    if (js) await gates.settle(view);
    expect(await platesInView(view), `390, script ${js ? 'on' : 'off'}`).toBeGreaterThanOrEqual(6);
    const board = await view.locator('.bd-board').boundingBox();
    expect(Math.abs(board.y - 437), `board top ${board.y}`).toBeLessThanOrEqual(10);
    await context.close();
  }
});

test('X-02: the keyboard reaches the first plate in at most 8 presses after Skip to content; Skip to the XI', async ({ page }) => {
  await warm(page, PATH);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(PATH);
  await gates.settle(page);
  await page.keyboard.press('Tab');
  await expect(page.locator('.skip-link')).toBeFocused();
  await page.keyboard.press('Enter');
  let presses = 0;
  while (presses < 40) {
    await page.keyboard.press('Tab');
    presses++;
    if (await page.evaluate(() => document.activeElement.matches('.bd-slots .bd-slot'))) break;
  }
  expect(presses).toBeLessThanOrEqual(8);
  // "Skip to the XI": the first stop in the page; from it, the next press is the first plate.
  await page.goto(PATH);
  await gates.settle(page);
  await page.keyboard.press('Tab');
  await page.keyboard.press('Enter');
  await page.keyboard.press('Tab');
  const skip = page.locator('main a.bd-skip');
  await expect(skip).toBeFocused();
  await expect(skip).toHaveText('Skip to the XI');
  await expect(skip).toBeInViewport();
  await page.keyboard.press('Enter');
  await page.keyboard.press('Tab');
  expect(await page.evaluate(() => document.activeElement.matches('.bd-slots .bd-slot'))).toBe(true);
});

test('X-02: at 1440 the opponent step shows every card, Past matches included, inside the screen', async ({ page }) => {
  const errors = watch(page);
  await warm(page, PATH);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(PATH);
  await gates.settle(page);
  await openFold(page, 'opponent');
  // The row no longer scrolls sideways: every card is in it, none cut.
  const row = await page.locator('.bd-fixtures').evaluate(node => node.scrollWidth - node.clientWidth);
  expect(row).toBeLessThanOrEqual(0);
  for (const selector of ['details.bd-another > summary', 'details.bd-past > summary']) {
    const box = await page.locator(selector).boundingBox();
    expect(box.x, selector).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width, selector).toBeLessThanOrEqual(1440);
    expect(box.y, selector).toBeGreaterThanOrEqual(0);
    expect(box.y + box.height, selector).toBeLessThanOrEqual(900);
  }
  // A choice in it is the server's, and the board stays where it was.
  const before = await page.locator('.bd-board').boundingBox();
  await page.locator('.bd-fixtures .bd-fixture').nth(1).click();
  await expect(page.locator('main .page-answer')).toContainText('Against Norte away on Sun 6 Dec');
  const after = await page.locator('.bd-board').boundingBox();
  expect(Math.abs(after.y - before.y)).toBeLessThanOrEqual(30);
  expect(errors).toEqual([]);
});
