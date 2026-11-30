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
  await expect(page.locator('main .page-answer')).toContainText(/^Against Norte at home on Sat 28 Nov, the Season use criteria pick this \d-\d-\d(-\d)?\./);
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
  await expect(page.locator('main .page-answer')).toContainText('the Goals criteria pick');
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
  await expect(page.locator('main .page-answer')).toContainText('the Recent appearances criteria pick');
  // The stub holds no matchday-squad lists: those criteria are off, said once.
  await expect(page.locator('.bd-off')).toContainText('Named in the last 6 matchday squads');
  await page.goto(PATH + '?lists=MF:pos,goals,apps');
  const adjust = page.locator('#bd-adjust');
  if (!(await adjust.evaluate(box => box.open))) await adjust.locator(':scope > summary').click();
  const mf = page.locator('section.bd-family[aria-labelledby="bd-family-MF"]');
  await expect(mf.locator('.bd-chip-label')).toHaveText(['Listed position', 'Goals, all competitions', 'Appearances, all competitions']);
  const down = mf.locator('.bd-chip').nth(1).locator('a[aria-label="Move Goals, all competitions down"]');
  await down.focus();
  const moved = await asks(page, () => page.keyboard.press('Enter'));
  expect(moved).toEqual([PANEL + '?lists=MF:pos,apps,goals']);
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
  await expect(page.locator('.bd-changes')).toContainText(/^With \S+ marked unavailable, /);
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
  await page.getByRole('button', { name: 'Copy link' }).click();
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
