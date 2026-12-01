const { test, expect } = require('@playwright/test');
const gates = require('./season-gates');

// The lineup builder's own formation rules (PLAN L5-B, REC 4.5), through the stub hosted app
// (e2e/season_stub_app.py: Friday 27 November 2026 at 19:00 in Madrid; the next fixture is Real
// Madrid v Norte on Saturday 28 November, and Norte are 3rd in La Liga with 5 goals conceded in
// 3 matches, three results in the sources).
//
// Each test is one way the rule editor could fail a reader: a page past the screen, small text
// or targets, a rule written for him; an editor that needs script, or that the browser
// evaluates or sends before its button; a change that costs more than one request or lands on a
// link the server would send elsewhere; a rule's verdict, order or fixture run that is not the
// server's; focus lost after a change.

const PATH = '/lineup/builder';
const PANEL = '/api/season/lineup/builder/panel';
const APPLIES = 'mine:conceded.ge.4.4-2-3-1';
const SEVERAL = 'mine:place.le.2.3-5-2,conceded.ge.4.4-2-3-1,wins5.ge.3.4-4-2';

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
  return seen.map(url => { const u = new URL(url); return decodeURIComponent(u.pathname + u.search); });
}

test('the rule card passes every gate at 1440, 390 and 320 px in light and dark', async ({ page }) => {
  test.setTimeout(240000);
  const errors = watch(page);
  await warm(page, PATH + '?rule=' + SEVERAL);
  const failed = await gates.all(page, p => p.goto(PATH + '?rule=' + SEVERAL));
  expect(failed).toEqual([]);
  // The same with one rule in force and the form to add another open.
  const open = await gates.all(page, async p => {
    await p.goto(PATH + '?rule=' + APPLIES);
    await p.locator('.bd-mine-more > summary').click();
  }, { template: false, focus: false });
  expect(open).toEqual([]);
  expect(errors).toEqual([]);
});

test('no rule is written for the reader: the card offers the form, its number empty', async ({ page }) => {
  await warm(page, PATH);
  await page.goto(PATH);
  const card = page.locator('section.bd-mine');
  await expect(card).toHaveAttribute('data-state', 'none');
  await expect(card.locator('.ui-badge[data-evidence="HEURISTIC"]')).toHaveText('Heuristic');
  await expect(card.locator('input[name="rule_value"]')).toHaveValue('');
  await expect(card.locator('.bd-mine-verdict, .bd-mine-clause, .bd-mine-run')).toHaveCount(0);
  await expect(page.locator('.bd-status')).not.toHaveAttribute('data-evidence', 'HEURISTIC');
});

test('with script off the form writes a rule, the page answers its canonical link, and Remove takes it off', async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await warm(page, PATH);
  await page.goto(PATH);
  const form = page.locator('form.bd-mine-form');
  await form.locator('select[name="rule_fact"]').selectOption('conceded');
  await form.locator('select[name="rule_op"]').selectOption({ label: 'at least' });
  await form.locator('input[name="rule_value"]').fill('4');
  await form.locator('select[name="rule_shape"]').selectOption('4-2-3-1');
  await form.locator('button[type="submit"]').click();
  // One 308 from the form's four fields to the link's one rule.
  await expect(page).toHaveURL(PATH + '?rule=' + APPLIES);
  const card = page.locator('section.bd-mine');
  await expect(card).toHaveAttribute('data-state', 'applies');
  await expect(card.locator('.bd-mine-verdict')).toContainText('Your rule applies: Norte have conceded 5 goals in 3 matches in La Liga, at least the 4 your rule names, so it picks 4-2-3-1.');
  await expect(page.locator('.bd-shape-name')).toContainText('4-2-3-1');
  await expect(page.locator('.bd-status')).toHaveText('Your rule');
  await expect(page.locator('.bd-status')).toHaveAttribute('data-evidence', 'HEURISTIC');
  await expect(page.locator('main .page-answer')).toContainText('this XI in the 4-2-3-1 your rule names');
  await card.getByRole('link', { name: 'Remove your rule' }).first().click();
  await expect(page).toHaveURL(PATH);
  await expect(page.locator('section.bd-mine')).toHaveAttribute('data-state', 'none');
  await context.close();
});

test('with script on the form shows each fact as the server wrote it, sends nothing until its button, then one GET', async ({ page }) => {
  const errors = watch(page);
  await warm(page, PATH);
  await warm(page, PATH + '?rule=' + APPLIES);
  await page.goto(PATH);
  const form = page.locator('form.bd-mine-form');
  const now = form.locator('[data-bd-mine-now]');
  await expect(now).toHaveText('Now: Norte are 3rd in La Liga.');
  // A change of fact, comparison or shape asks the server nothing: the line and the number's
  // bounds are the option's own, and only this fact's comparisons are offered.
  const quiet = await asks(page, async () => {
    await form.locator('select[name="rule_fact"]').selectOption('conceded');
    await form.locator('select[name="rule_shape"]').selectOption('4-2-3-1');
  });
  expect(quiet).toEqual([]);
  await expect(now).toHaveText('Now: Norte have conceded 5 goals in 3 matches in La Liga.');
  await expect(form.locator('select[name="rule_op"] option:checked')).toHaveText('at least');
  await expect(form.locator('optgroup[data-bd-facts="place"]')).toHaveAttribute('hidden', '');
  await expect(form.locator('input[name="rule_value"]')).toHaveAttribute('max', '150');
  await form.locator('select[name="rule_fact"]').selectOption('wins5');
  await expect(now).toHaveText('Only 3 results of Norte’s are in the sources before Sat 28 Nov, not five.');
  await expect(form.locator('input[name="rule_value"]')).toHaveAttribute('max', '5');
  await form.locator('select[name="rule_fact"]').selectOption('conceded');
  await form.locator('input[name="rule_value"]').fill('4');
  const plate = page.locator('.bd-slots .bd-slot').first();
  await expect(plate).toBeVisible();
  const seen = await asks(page, () => form.locator('button[type="submit"]').click());
  // One fragment asked; the server's 308 to the canonical link is followed, and the address
  // shown is the one it ends on.
  expect(seen).toEqual([PANEL + '?rule_fact=conceded&rule_op=ge&rule_value=4&rule_shape=4-2-3-1']);
  await expect(page).toHaveURL(PATH + '?rule=' + APPLIES);
  await expect(page.locator('section.bd-mine')).toHaveAttribute('data-state', 'applies');
  await expect(page.locator('.bd-shape-name')).toContainText('4-2-3-1');
  // Focus on the card's heading, and the server's verdict read out.
  await expect(page.locator('#bd-mine-head')).toBeFocused();
  await expect(page.locator('[data-kit-live-region]')).toContainText('Your rule applies: Norte have conceded 5 goals');
  expect(errors).toEqual([]);
});

test('a second rule goes on the end; Move up and Remove are the server’s links, one GET each', async ({ page }) => {
  const errors = watch(page);
  const two = 'mine:conceded.ge.4.4-2-3-1,place.le.2.3-5-2';
  const swapped = 'mine:place.le.2.3-5-2,conceded.ge.4.4-2-3-1';
  for (const rule of [APPLIES, two, swapped]) await warm(page, PATH + '?rule=' + rule);
  await page.goto(PATH + '?rule=' + APPLIES);
  await page.locator('.bd-mine-more > summary').click();
  const form = page.locator('.bd-mine-more form.bd-mine-form');
  await expect(form.locator('input[type="hidden"][name="rule"]')).toHaveValue(APPLIES);
  await form.locator('select[name="rule_fact"]').selectOption('place');
  await form.locator('select[name="rule_op"]').selectOption({ label: 'within the first' });
  await form.locator('input[name="rule_value"]').fill('2');
  await form.locator('select[name="rule_shape"]').selectOption('3-5-2');
  await form.locator('button[type="submit"]').click();
  await expect(page).toHaveURL(PATH + '?rule=' + two);
  const rows = page.locator('.bd-mine-clause');
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(0)).toHaveAttribute('data-check', 'applies');
  await expect(rows.nth(1)).toHaveAttribute('data-check', 'untried');
  await expect(page.locator('.bd-status')).toHaveText('Your rules');
  // Move the second up: it is tried first, and doesn't apply; the first then picks.
  const moved = await asks(page, () => page.getByRole('link', { name: 'Move rule 2 up' }).click());
  expect(moved).toEqual([PANEL + '?rule=' + swapped]);
  await expect(page).toHaveURL(PATH + '?rule=' + swapped);
  await expect(rows.nth(0)).toContainText('Where the opponent is in the first 2 places of the table: 3-5-2');
  await expect(rows.nth(0)).toHaveAttribute('data-check', 'not');
  await expect(rows.nth(1)).toHaveAttribute('data-check', 'applies');
  await expect(page.locator('.bd-mine-verdict')).toContainText('Your first rule doesn’t apply: Norte are 3rd in La Liga');
  // Remove the first: one rule is left.
  await page.getByRole('link', { name: 'Remove rule 1' }).click();
  await expect(page).toHaveURL(PATH + '?rule=' + APPLIES);
  await expect(rows).toHaveCount(1);
  expect(errors).toEqual([]);
});

test('the rules against the next fixtures are links that keep them; the fixture shown is marked', async ({ page }) => {
  const errors = watch(page);
  await warm(page, PATH + '?rule=' + SEVERAL);
  await warm(page, PATH + '?fixture=100009&rule=' + SEVERAL);
  await page.goto(PATH + '?rule=' + SEVERAL);
  const runs = page.locator('.bd-mine-run');
  // Re-pinned in wave V2 (C24, the rich stub): Real Madrid's next fixtures go past Norte, so
  // the rules run against five of them (Norte twice, Test Porto, Ribera, A FC).
  await expect(runs).toHaveCount(5);
  await expect(runs.nth(0)).toHaveAttribute('aria-current', 'true');
  await expect(runs.nth(0).locator('.bd-mine-run-shape')).toHaveText('4-2-3-1');
  await expect(runs.nth(0).locator('.bd-mine-run-tag')).toHaveText('Rule 2');
  await expect(runs.nth(0).locator('.bd-mine-run-here')).toHaveText('Shown above');
  await expect(runs.nth(1).locator('.bd-mine-run-here')).toHaveCount(0);
  await expect(runs.nth(2)).toHaveAttribute('data-applies', 'yes');
  await expect(runs.nth(3)).toHaveAttribute('data-applies', 'no');
  await expect(runs.nth(3).locator('.bd-mine-run-shape')).toHaveText('No rule applies');
  const seen = await asks(page, () => runs.nth(1).click());
  expect(seen).toEqual([PANEL + '?fixture=100009&rule=' + SEVERAL]);
  await expect(page).toHaveURL(PATH + '?fixture=100009&rule=' + SEVERAL);
  await expect(page.locator('main .page-answer')).toContainText('Against Norte away on Sun 6 Dec');
  await expect(page.locator('.bd-mine-run').nth(1)).toHaveAttribute('aria-current', 'true');
  await expect(page.locator('.bd-mine-run').nth(1)).toBeFocused();
  expect(errors).toEqual([]);
});

test('a rule the server refuses says so above the default pick, and never echoes the link', async ({ page }) => {
  const reply = await page.goto(PATH + '?rule=mine:wins5.le.5.4-4-2');
  expect(reply.status()).toBe(422);
  await expect(page.locator('.bd-refused')).toContainText('holds against every opponent');
  await expect(page.locator('.bd-refused')).not.toContainText('wins5');
  await expect(page.locator('section.bd-mine')).toHaveAttribute('data-state', 'none');
  await expect(page.locator('.bd-slots .bd-slot')).toHaveCount(11);
});
