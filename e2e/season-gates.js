// The season pages' shared browser gates (PRODUCT 8, G-1 and G-7; PLATFORM 7.2): every spec of
// a season page runs its views through these, so a rule is written once and holds everywhere.
//
//   template(page)        G-1: the season chip, one H1, the server's answer straight after it,
//                         then actions, controls, the primary visual, the tabs, the freshness
//                         line and "About these numbers", closed
//   answerFirst(page)     the answer has words and is within the first screen
//   overflow(page)        nothing wider than the screen (at 1440, 390 and 320 px)
//   smallText(page)       no visible text under 12 px, a drawing's labels included
//   smallTargets(page)    on a phone, every control in the page is at least 44 by 44 px
//   overlap(page, sel)    no text runs into other text or a plate inside sel; no name breaks
//                         inside a word or takes more than two lines
//   gold(page)            gold only on the selected subject (data-selected, aria-selected)
//   focusClear(page)      on a phone, keyboard focus never under the bottom tab bar
//   copy(page)            every word a reader meets, every disclosure opened, through the
//                         copy guard (galactico.domain.labels.scan_labels, the server's own)
//   all(page, options)    each width in light and dark, every gate; returns what failed
//
// Each gate returns a list of what failed, empty when it holds, so a spec asserts
// `expect(await gates.all(page)).toEqual([])` and a failure names the element and the width.
const { execFileSync } = require('child_process');
const path = require('path');
const fs = require('fs');

const WIDTHS = [[1440, 900], [390, 844], [320, 700]];
const THEMES = ['light', 'dark'];
const GOLD = '201, 162, 39';
/** The subjects gold may mark: a row the address selects, a selected slot or tab, the mark. */
const SELECTED = '[data-selected], [aria-selected="true"], .ui-selected-mark, .is-selected';
/** The controls a finger meets. A text link inside a sentence or a list line is exempt, as
 *  WCAG 2.5.8 exempts inline links; every button, field, tab and row link is held to 44 px. */
const CONTROLS = ['button', 'input:not([type="hidden"])', 'select', 'textarea', 'summary',
  '[role="tab"]', 'a.ui-btn', 'a.ui-chip', 'a.ui-match-row-link', 'a.ui-match-card',
  'a.ui-next-match', '[role="button"]',
  // Widened in wave V2 (W04, V1-B1-04): a filter tab without a role, a section's own link
  // ("Edit"), a place pill and an in-page jump were each a control under 44 px on a phone.
  'a.ui-tab', 'a.mh-section-link', 'a.fl-place', 'a[href^="#"]:not(.skip-link)'].join(', ');

const localPython = path.resolve('.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const PYTHON = process.env.GALACTICO_PYTHON || (fs.existsSync(localPython) ? localPython : 'python');

async function settle(page) {
  await page.evaluate(() => document.fonts && document.fonts.ready);
  await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
}

// ---------------------------------------------------------------- the template (G-1)

async function template(page) {
  return page.evaluate(() => {
    const failed = [];
    const main = document.querySelector('main#main');
    if (!main) return ['no main#main'];
    if (document.querySelectorAll('.site-header .season-chip').length !== 1) failed.push('no season chip in the header');
    const h1s = main.querySelectorAll('h1');
    if (h1s.length !== 1) failed.push(`${h1s.length} h1 in main`);
    const header = main.querySelector('.page-header');
    if (!header) return [...failed, 'no .page-header'];
    const order = ['.page-scope', 'h1', '.page-answer', '.page-actions', '.page-controls'];
    let last = -1;
    const kids = [...header.children];
    for (const selector of order) {
      const at = kids.findIndex(node => node.matches(selector));
      if (at < 0) { if (selector !== '.page-scope') failed.push(`no ${selector} in the header`); continue; }
      if (at < last) failed.push(`${selector} out of order in the header`);
      last = at;
    }
    const h1 = header.querySelector('h1');
    if (h1 && h1.nextElementSibling && !h1.nextElementSibling.matches('.page-answer')) {
      failed.push('the answer is not the first thing after the h1');
    }
    // After the header: the layout (primary, tabs, rail), the freshness line, then About.
    const sequence = [...main.children].map(node => node.matches('.page-header') ? 'header'
      : node.matches('.season-layout') ? 'layout' : node.matches('.season-freshness') ? 'freshness'
        : node.matches('details.page-about') ? 'about' : null).filter(Boolean);
    const want = ['header', 'layout', 'freshness', 'about'].filter(name => sequence.includes(name));
    if (sequence.join() !== want.join()) failed.push(`main runs ${sequence.join(' > ')}`);
    const layout = main.querySelector('.season-layout');
    if (layout) {
      const parts = [...layout.children].map(node => node.className.split(' ')[0]);
      const allowed = ['season-primary', 'season-tabs', 'season-rail'];
      if (parts.filter(p => allowed.includes(p)).join() !== allowed.filter(p => parts.includes(p)).join()) {
        failed.push(`the layout runs ${parts.join(' > ')}`);
      }
    }
    for (const about of main.querySelectorAll('details.page-about')) {
      if (about.open) failed.push('"About these numbers" is open on arrival');
      if (about !== main.lastElementChild) failed.push('"About these numbers" is not last');
    }
    return failed;
  });
}

async function answerFirst(page) {
  return page.evaluate(() => {
    const answer = document.querySelector('main .page-answer');
    if (!answer || !answer.textContent.trim()) return ['no answer'];
    const box = answer.getBoundingClientRect();
    return box.top < innerHeight && box.height > 0 ? [] : [`the answer starts at ${Math.round(box.top)} px`];
  });
}

// ---------------------------------------------------------------- layout and type (G-7)

async function overflow(page) {
  return page.evaluate(() => {
    const width = document.documentElement.clientWidth;
    const failed = [];
    if (document.documentElement.scrollWidth > width + 1) {
      failed.push(`the page is ${document.documentElement.scrollWidth} px wide on a ${width} px screen`);
    }
    // An element past the edge, unless a row that scrolls sideways (a strip, a tab list) or a
    // clipping box holds it.
    const held = el => {
      for (let node = el.parentElement; node && node !== document.body; node = node.parentElement) {
        const style = getComputedStyle(node);
        if (['auto', 'scroll', 'hidden', 'clip'].includes(style.overflowX)) return true;
      }
      return false;
    };
    for (const el of document.querySelectorAll('body *')) {
      if (!el.getClientRects().length || el.closest('.sr-only, .sr, .skip-link')) continue;
      const box = el.getBoundingClientRect();
      if ((box.right > width + 1 || box.left < -1) && !held(el)) {
        failed.push(`${el.tagName.toLowerCase()}.${el.className} spans ${Math.round(box.left)}–${Math.round(box.right)}`);
      }
    }
    return failed.slice(0, 10);
  });
}

async function smallText(page) {
  return page.evaluate(() => {
    const found = [];
    const shown = el => el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden'
      && !el.closest('details:not([open]) > :not(summary)') && !el.closest('.sr-only, .sr');
    for (const el of document.querySelectorAll('body *')) {
      if (['SCRIPT', 'STYLE', 'TITLE', 'NOSCRIPT'].includes(el.tagName)) continue;
      const own = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
      if (!own || !shown(el)) continue;
      let size = parseFloat(getComputedStyle(el).fontSize);
      if (el instanceof SVGElement) {
        const m = el.getScreenCTM();
        size *= m ? Math.hypot(m.c, m.d) : 1;
      }
      if (size < 11.95) found.push(`${el.tagName.toLowerCase()} ${size.toFixed(1)}px "${el.textContent.trim().slice(0, 30)}"`);
    }
    return found;
  });
}

async function smallTargets(page, selector = CONTROLS) {
  return page.evaluate(selector => {
    if (innerWidth > 640) return [];
    const found = [];
    for (const el of document.querySelectorAll(`main :is(${selector})`)) {
      if (!el.getClientRects().length || el.closest('.sr-only, details:not([open]) > :not(summary)')) continue;
      if (getComputedStyle(el).visibility === 'hidden') continue;
      const box = el.getBoundingClientRect();
      if (box.height < 43.5 || box.width < 43.5) {
        found.push(`${el.tagName.toLowerCase()}.${el.className} "${(el.textContent || el.getAttribute('aria-label') || '').trim().slice(0, 30)}" ${Math.round(box.width)}×${Math.round(box.height)}`);
      }
    }
    return found;
  }, selector);
}

/** Text that runs into other text or a plate inside `selector` (each match of it): the line
 *  boxes of every visible text, and every plate's box, held apart (Phase V, W02). A name
 *  broken inside a word, or longer than two lines, is named too (`names`, a selector). */
async function overlap(page, selector, names = '.ui-club-name') {
  return page.evaluate(([selector, names]) => {
    const found = [];
    const visible = el => el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden'
      && !el.closest('.sr-only, .sr, details:not([open]) > :not(summary)');
    for (const root of document.querySelectorAll(selector)) {
      const boxes = [];
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        const el = node.parentElement;
        if (!node.textContent.trim() || !el || !visible(el)) continue;
        const range = document.createRange();
        range.selectNodeContents(node);
        for (const rect of range.getClientRects()) {
          if (rect.width > 1 && rect.height > 1) boxes.push({ el, rect, text: node.textContent.trim() });
        }
      }
      for (const plate of root.querySelectorAll('.ui-club')) {
        if (visible(plate)) boxes.push({ el: plate, rect: plate.getBoundingClientRect(), text: `plate ${plate.textContent.trim()}` });
      }
      for (let i = 0; i < boxes.length; i++) {
        for (let j = i + 1; j < boxes.length; j++) {
          const a = boxes[i], b = boxes[j];
          if (a.el === b.el || a.el.contains(b.el) || b.el.contains(a.el)) continue;
          const x = Math.min(a.rect.right, b.rect.right) - Math.max(a.rect.left, b.rect.left);
          const y = Math.min(a.rect.bottom, b.rect.bottom) - Math.max(a.rect.top, b.rect.top);
          if (x > 1.5 && y > 1.5) found.push(`"${a.text.slice(0, 30)}" × "${b.text.slice(0, 30)}"`);
        }
      }
      for (const name of root.querySelectorAll(names)) {
        if (!visible(name)) continue;
        const text = name.textContent;
        const lines = new Set();
        let at = 0;
        for (const word of text.split(/(\s+)/)) {
          if (word.trim()) {
            const node = [...name.childNodes].find(n => n.nodeType === 3 && n.textContent === text) || name.firstChild;
            const range = document.createRange();
            if (node && node.nodeType === 3 && node.textContent.length >= at + word.length) {
              range.setStart(node, at);
              range.setEnd(node, at + word.length);
              const rects = [...range.getClientRects()].filter(r => r.width > 0.5);
              if (rects.length > 1) found.push(`"${text.trim()}" breaks inside "${word}"`);
              rects.forEach(r => lines.add(Math.round(r.top)));
            }
          }
          at += word.length;
        }
        if (lines.size > 2) found.push(`"${text.trim()}" takes ${lines.size} lines`);
      }
    }
    return found;
  }, [selector, names]);
}

async function gold(page) {
  return page.evaluate(([gold, selected]) => {
    const found = [];
    const props = ['color', 'background-color', 'background-image', 'border-top-color',
      'border-right-color', 'border-bottom-color', 'border-left-color', 'outline-color',
      'box-shadow', 'fill', 'stroke', 'text-decoration-color'];
    const golden = style => props.some(p => (style.getPropertyValue(p) || '').includes(gold)
      && !(p.startsWith('border') && style.getPropertyValue(p.replace('-color', '-width')) === '0px')
      && !(p === 'outline-color' && style.outlineStyle === 'none'));
    for (const el of document.querySelectorAll('body, body *')) {
      if (!el.getClientRects().length) continue;
      const own = golden(getComputedStyle(el));
      const pseudo = ['::before', '::after'].some(p => {
        const style = getComputedStyle(el, p);
        return style.content !== 'none' && golden(style);
      });
      if ((own || pseudo) && !el.closest(selected)) {
        found.push(`${el.tagName.toLowerCase()}.${el.className} is gold and not the selected subject`);
      }
    }
    return found;
  }, [GOLD, SELECTED]);
}

async function focusClear(page, steps = 30) {
  if ((page.viewportSize() || {}).width > 960) return [];
  const found = [];
  await page.evaluate(() => { window.scrollTo(0, 0); document.activeElement && document.activeElement.blur(); });
  for (let step = 0; step < steps; step++) {
    await page.keyboard.press('Tab');
    const hidden = await page.evaluate(() => {
      const el = document.activeElement;
      const bar = document.querySelector('.site-nav');
      if (!el || el === document.body || !bar || el.closest('.site-nav')) return null;
      const top = bar.getBoundingClientRect().top;
      const box = el.getBoundingClientRect();
      if (!box.height || box.height > top) return null;
      return box.bottom > top + 1 ? `${el.tagName} "${(el.textContent || '').trim().slice(0, 30)}" ends at ${Math.round(box.bottom)} under the bar at ${Math.round(top)}` : null;
    });
    if (hidden) found.push(hidden);
  }
  return found;
}

// ---------------------------------------------------------------- the copy guard (G-2)

/** Every word a reader meets on the page, every disclosure opened: its text, and the names
 *  and titles a screen reader or a pointer gives (aria-label, title, alt). */
async function words(page) {
  await page.evaluate(() => {
    for (let pass = 0; pass < 6; pass++) {
      const closed = document.querySelectorAll('details:not([open])');
      if (!closed.length) break;
      closed.forEach(box => { box.open = true; });
    }
  });
  return page.evaluate(() => {
    const out = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const parent = node.parentElement;
      if (!parent || parent.closest('script, style, noscript, template')) continue;
      const text = node.textContent.replace(/\s+/g, ' ').trim();
      if (text) out.push(text);
    }
    for (const el of document.querySelectorAll('[aria-label], [title], [alt], [data-on], [data-off]')) {
      for (const name of ['aria-label', 'title', 'alt', 'data-on', 'data-off']) {
        const value = el.getAttribute(name);
        if (value && value.trim()) out.push(value.trim());
      }
    }
    out.push(document.title);
    return out;
  });
}

/** The banned words found in `texts`, by the server's own copy guard. */
function scan(texts) {
  const code = 'import json, sys\nfrom galactico.domain.labels import scan_labels\n'
    + 'print(json.dumps(scan_labels(json.load(sys.stdin))))';
  const reply = execFileSync(PYTHON, ['-I', '-c', code], { input: JSON.stringify(texts), encoding: 'utf-8' });
  return JSON.parse(reply);
}

async function copy(page) {
  const texts = await words(page);
  return scan(texts).map(hit => {
    const at = Number((/^\[?(\d+)/.exec(hit.replace(/^text\./, '')) || [])[1]);
    return Number.isInteger(at) && texts[at] ? `${hit} in "${texts[at].slice(0, 60)}"` : hit;
  });
}

// ---------------------------------------------------------------- every gate

/**
 * Every gate at each width, in light and dark. `load(page)` opens the view (it is called once
 * per width and theme, so a view that changes with the width is loaded at that width). The
 * template, answer and copy gates run once, at the first width in light.
 * Options: widths, themes, answer (false for a view with no answer yet, a bare skeleton),
 * template (false for a page that is not a season page), focus (false to skip the tab walk).
 */
async function all(page, load, options = {}) {
  const widths = options.widths || WIDTHS;
  const themes = options.themes || THEMES;
  const failed = [];
  let first = true;
  for (const [width, height] of widths) {
    for (const theme of themes) {
      await page.setViewportSize({ width, height });
      await page.emulateMedia({ colorScheme: theme });
      await load(page);
      await settle(page);
      const where = `${width} px ${theme}`;
      const note = list => list.forEach(item => failed.push(`${where}: ${item}`));
      if (first) {
        if (options.template !== false) note(await template(page));
        if (options.answer !== false) note(await answerFirst(page));
      }
      note(await overflow(page));
      note(await smallText(page));
      note(await smallTargets(page, options.controls));
      note(await gold(page));
      if (options.focus !== false && theme === themes[0]) note(await focusClear(page));
      if (first && options.copy !== false) note(await copy(page));
      first = false;
    }
  }
  await page.emulateMedia({ colorScheme: null });
  return failed;
}

module.exports = {
  WIDTHS, THEMES, GOLD, SELECTED, CONTROLS, settle, template, answerFirst, overflow, smallText,
  smallTargets, overlap, gold, focusClear, words, scan, copy, all,
};
