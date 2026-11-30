/* The lineup builder in the browser (builder.html, PLAN L3-A, REC 8). A classic script,
   loaded deferred after the kit (window.Kit).

   The server writes the page (R10): every pick, every order, every sentence and every link.
   Each control is an ordinary link or GET form the server wrote, so the page works with script
   off. With script on, this file:

   - asks the page's own fragment for the same address (/api/season/lineup/builder/panel, the
     page's <main>) instead of loading the page again, puts it in place, keeps the address in
     the history (one entry a change; the server answers a link out of its canonical spelling
     with a 308, and the address shown is the one it ends on), reads out what changed (the
     control's own server-written line) and puts focus back on the control that was used;
   - moves the plates that stay on the board to their new places, and fades in the ones that
     are new, unless the reader asks for reduced motion;
   - selects a plate (gold on it alone) and shows "Why he is picked" beside the board, or in a
     bottom sheet on a phone; arrow keys move between plates, Enter opens a plate's reasons,
     Escape closes them and focus goes back to the plate;
   - sets up a swap the reader asks for (two plates, or a bench player and a plate): the
     lineup is then the reader's, sent to the server as eleven shirt numbers in the board's
     slot order (xi=), and the server writes how it compares with the pick;
   - opens each position's list and the ties' membership when their disclosure opens;
   - in the reader's own formation rule (PLAN L5-B), shows the chosen fact's line and number
     bounds as the server wrote them on its option, offers only that fact's comparisons, and
     sends the rule with its button alone (the server evaluates it and writes the verdict);
   - Copy link, Save on this device (localStorage, in try/catch) and Undo (the history).

   It computes no pick, orders no player and writes no football sentence: the only numbers it
   handles are shirt numbers it reads off the board to send a swap, and screen positions. */
(function () {
  'use strict';

  var PATH = '/lineup/builder';
  var PANEL = '/api/season/lineup/builder/panel';
  var SAVED = 'galactico.builder.saved';
  var PHONE = '(max-width: 760px)';
  var main = document.querySelector('.bd-page');
  if (!main || !window.Kit) return;

  var busy = 0;
  var selected = null;
  var swapFrom = null;

  // ---------------------------------------------------------------- small helpers

  function all(root, selector) {
    return Array.prototype.slice.call((root || main).querySelectorAll(selector));
  }

  function phone() {
    return Boolean(window.matchMedia && window.matchMedia(PHONE).matches);
  }

  function reduced() {
    return Boolean(window.matchMedia &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  }

  function kept(key, value) {
    try {
      if (value === undefined) return window.localStorage.getItem(key);
      window.localStorage.setItem(key, value);
      return value;
    } catch (error) {
      return null;
    }
  }

  function toast(text) {
    if (text && window.Site && window.Site.toast) window.Site.toast(text);
  }

  // A page address of this builder, or null (nothing else is ever loaded in place).
  function own(href) {
    var address;
    try { address = new URL(href, window.location.href); } catch (error) { return null; }
    if (address.origin !== window.location.origin || address.pathname !== PATH) return null;
    return address;
  }

  function depth() {
    var state = window.history.state;
    return state && typeof state.bd === 'number' ? state.bd : 0;
  }

  // ---------------------------------------------------------------- loading a view in place

  function load(href, options) {
    var page = own(href);
    if (!page) return false;
    var opts = options || {};
    var fragment = window.Kit.fragment(PANEL + page.search);
    if (!fragment) return false;
    var mine = ++busy;
    var spinner = main.querySelector('[data-bd-busy]');
    main.setAttribute('aria-busy', 'true');
    if (spinner) spinner.hidden = false;
    var before = places();
    var open = all(main, 'details[id]').filter(function (box) { return box.open; })
      .map(function (box) { return box.id; });
    window.fetch(fragment.href, { headers: { Accept: 'text/html' } })
      .then(function (reply) {
        var type = reply.headers.get('content-type') || '';
        if (type.indexOf('text/html') !== 0 || (!reply.ok && reply.status !== 422 &&
            reply.status !== 503)) throw new Error('not the page');
        return reply.text().then(function (html) { return { url: reply.url, html: html }; });
      })
      .then(function (reply) {
        if (mine !== busy) return;
        var landed = new URL(reply.url, window.location.href);
        var address = PATH + landed.search + (page.hash || '');
        var holder = document.createElement('template');
        holder.innerHTML = reply.html;
        main.replaceChildren(holder.content);
        main.removeAttribute('aria-busy');
        if (opts.push !== false) {
          window.history.pushState({ bd: depth() + 1 }, '', address);
        } else if (opts.replace) {
          window.history.replaceState({ bd: depth() }, '', address);
        }
        prepare(open);
        if (opts.slot && main.querySelector('#bd-slot-' + opts.slot)) {
          select(opts.slot, { focus: false, sheet: opts.sheet });
        } else {
          select(null, { focus: false });
        }
        move(before);
        settle(opts);
      }, function () {
        if (mine !== busy) return;
        window.location.assign(page.href);
      });
    return true;
  }

  // Focus back on the control used, or on its neighbour where it is gone (a chip moved to the
  // top has no Move up), and the control's own line read out with the server's answer.
  function settle(opts) {
    var target = null;
    if (opts.key) {
      var keys = [opts.key, opts.key.replace(/-up$/, '-down'), opts.key.replace(/-down$/, '-up')];
      for (var i = 0; i < keys.length && !target; i++) {
        target = main.querySelector('[data-bd-key="' + keys[i].replace(/"/g, '') + '"]');
      }
      if (!target && opts.within) target = main.querySelector(opts.within);
    }
    if (target) {
      var details = target.closest('details');
      while (details) {
        details.open = true;
        details = details.parentElement && details.parentElement.closest('details');
      }
      try { target.focus({ preventScroll: true }); } catch (error) { target.focus(); }
    }
    var answer = main.querySelector('.page-answer');
    var also = opts.announce ? main.querySelector(opts.announce) : null;
    var said = [opts.said, answer && answer.textContent, also && also.textContent]
      .filter(Boolean).join(' ');
    if (said) window.Kit.announce(said);
  }

  // ---------------------------------------------------------------- motion

  function places() {
    var found = {};
    all(main, '.bd-slots .bd-slot[data-number]').forEach(function (plate) {
      var box = plate.getBoundingClientRect();
      found[plate.getAttribute('data-number')] = { x: box.left, y: box.top };
    });
    return found;
  }

  // The plates of players still on the board glide from where they were; a new one fades in.
  function move(before) {
    if (reduced() || !Element.prototype.animate) return;
    all(main, '.bd-slots .bd-slot[data-number]').forEach(function (plate) {
      var was = before[plate.getAttribute('data-number')];
      var box = plate.getBoundingClientRect();
      if (was) {
        var dx = was.x - box.left, dy = was.y - box.top;
        if (Math.abs(dx) < 1 && Math.abs(dy) < 1) return;
        plate.animate([{ translate: dx + 'px ' + dy + 'px' }, { translate: '0 0' }],
          { duration: 380, easing: 'cubic-bezier(0.2, 0, 0, 1)' });
      } else if (Object.keys(before).length) {
        plate.animate([{ opacity: 0, scale: 0.8 }, { opacity: 1, scale: 1 }],
          { duration: 280, easing: 'cubic-bezier(0.2, 0, 0, 1)' });
      }
    });
  }

  // ---------------------------------------------------------------- the page, made live

  function prepare(open) {
    main.setAttribute('data-bd-js', '');
    window.Kit.enhance(main);
    (open || []).forEach(function (id) {
      var box = main.querySelector('details#' + id);
      if (box && !box.open) box.open = true;
    });
    all(main, '[data-bd-save], [data-bd-swap], [data-bd-close]').forEach(function (node) {
      node.hidden = false;
    });
    // The chosen opponent in view in its row (a phone scrolls the row sideways; a replay's
    // card is last).
    all(main, '.bd-fixtures').forEach(function (row) {
      var current = row.querySelector('[aria-current="true"]');
      if (!current) return;
      var box = row.getBoundingClientRect();
      var card = (current.closest('.bd-fixture-item') || current).getBoundingClientRect();
      if (card.right > box.right) row.scrollLeft += card.right - box.right + 8;
      else if (card.left < box.left) row.scrollLeft -= box.left - card.left + 8;
    });
    // Undo shows once there is a change to undo (the history of this visit).
    var undo = main.querySelector('[data-bd-undo]');
    if (undo) {
      undo.hidden = depth() < 1;
      undo.disabled = depth() < 1;
    }
    var save = main.querySelector('[data-bd-save]');
    var saved = kept(SAVED);
    var opener = main.querySelector('[data-bd-open-saved]');
    if (opener) {
      var mine = saved && own(saved);
      opener.hidden = !(mine && save && saved !== save.getAttribute('data-bd-save'));
      if (mine) opener.href = mine.pathname + mine.search;
    }
    var bench = all(main, '.bd-reserve[data-bd-reserve]:not([data-out])');
    var plates = all(main, '.bd-slots .bd-slot[data-number]');
    bench.forEach(function (chip) { chip.disabled = plates.length === 0; });
    var hint = main.querySelector('[data-bd-hint]');
    if (hint) hint.hidden = plates.length === 0;
    swapFrom = null;
    main.removeAttribute('data-bd-swapping');
    all(main, 'details#bd-lists, details#bd-ties').forEach(function (box) {
      if (box.open) lazy(box);
    });
    all(main, 'form.bd-mine-form').forEach(mineFact);
  }

  // ---------------------------------------------------------------- selecting a plate

  function select(slot, options) {
    var opts = options || {};
    var stage = main.querySelector('.bd-stage');
    var plate = slot ? main.querySelector('#bd-slot-' + slot) : null;
    if (!plate && stage) {
      slot = stage.getAttribute('data-bd-selected') || null;
      plate = slot ? main.querySelector('#bd-slot-' + slot) : null;
    }
    selected = slot;
    all(main, '.bd-slots .bd-slot').forEach(function (node) {
      var on = node === plate;
      node.toggleAttribute('data-selected', on);
      if (on) node.setAttribute('aria-current', 'true');
      else node.removeAttribute('aria-current');
    });
    var panel = slot ? main.querySelector('#bd-why-' + slot) : null;
    all(main, '.bd-why').forEach(function (node) {
      node.toggleAttribute('data-shown', node === panel);
    });
    if (stage && slot) stage.setAttribute('data-bd-selected', slot);
    if (opts.sheet && phone()) main.setAttribute('data-bd-sheet', '');
    else if (!opts.sheet) main.removeAttribute('data-bd-sheet');
    if (opts.focus && panel) {
      window.setTimeout(function () {
        try { panel.focus({ preventScroll: !phone() && wide(panel) }); } catch (error) { panel.focus(); }
      }, phone() ? 60 : 0);
    }
  }

  // On a wide screen the reasons sit beside the board: no scroll is needed to read them.
  function wide(panel) {
    var box = panel.getBoundingClientRect();
    return box.top >= 0 && box.top < window.innerHeight;
  }

  function closeSheet() {
    main.removeAttribute('data-bd-sheet');
    var plate = selected && main.querySelector('#bd-slot-' + selected);
    if (plate) plate.focus();
  }

  // The arrow keys move between plates: left and right along the board's order, up and down
  // to the nearest plate in the line ahead or behind.
  function neighbour(plate, key) {
    var plates = all(main, '.bd-slots .bd-slot');
    var at = plates.indexOf(plate);
    if (key === 'ArrowRight') return plates[at + 1] || plates[0];
    if (key === 'ArrowLeft') return plates[at - 1] || plates[plates.length - 1];
    var here = plate.getBoundingClientRect();
    var up = key === 'ArrowUp';
    var near = null, gap = Infinity;
    plates.forEach(function (other) {
      if (other === plate) return;
      var box = other.getBoundingClientRect();
      var dy = up ? here.top - box.top : box.top - here.top;
      if (dy < 12) return;
      var cost = dy + 2 * Math.abs(box.left - here.left);
      if (cost < gap) { gap = cost; near = other; }
    });
    return near;
  }

  // ---------------------------------------------------------------- a swap

  function numbers() {
    return all(main, '.bd-slots .bd-slot[data-number]').map(function (plate) {
      return plate.getAttribute('data-number');
    });
  }

  function startSwap(from) {
    swapFrom = from;
    main.setAttribute('data-bd-swapping', '');
    main.removeAttribute('data-bd-sheet');
    all(main, '[data-swap-from]').forEach(function (node) { node.removeAttribute('data-swap-from'); });
    if (from.slot) {
      var plate = main.querySelector('#bd-slot-' + from.slot);
      if (plate) plate.setAttribute('data-swap-from', '');
    } else if (from.chip) {
      from.chip.setAttribute('data-swap-from', '');
      from.chip.setAttribute('aria-pressed', 'true');
    }
    var note = main.querySelector('[data-bd-swap-note]');
    if (note) {
      note.hidden = false;
      window.Kit.announce(note.querySelector('p').textContent);
    }
    var first = main.querySelector('.bd-slots .bd-slot');
    if (first && from.chip) first.focus();
  }

  function stopSwap() {
    swapFrom = null;
    main.removeAttribute('data-bd-swapping');
    all(main, '[data-swap-from]').forEach(function (node) {
      node.removeAttribute('data-swap-from');
      if (node.hasAttribute('aria-pressed')) node.setAttribute('aria-pressed', 'false');
    });
    var note = main.querySelector('[data-bd-swap-note]');
    if (note) note.hidden = true;
  }

  // The reader's lineup, as the server reads it: eleven shirt numbers in the board's order.
  function finishSwap(target) {
    var shirts = numbers();
    var slots = all(main, '.bd-slots .bd-slot[data-number]').map(function (plate) {
      return plate.getAttribute('data-slot');
    });
    var from = swapFrom;
    stopSwap();
    if (!from || shirts.length === 0) return;
    if (from.slot && target.slot) {
      var a = slots.indexOf(from.slot), b = slots.indexOf(target.slot);
      if (a < 0 || b < 0 || a === b) return;
      var held = shirts[a]; shirts[a] = shirts[b]; shirts[b] = held;
    } else {
      var slot = from.slot || target.slot;
      var number = from.number || target.number;
      var at = slots.indexOf(slot);
      if (at < 0 || !number) return;
      shirts[at] = number;
    }
    var page = own(window.location.href);
    var params = new URLSearchParams(page.search);
    ['xi', 'list', 'ties'].forEach(function (name) { params.delete(name); });
    params.append('xi', shirts.join('-'));
    load(PATH + '?' + params.toString(), { slot: from.slot || target.slot, key: 'back-to-pick' });
  }

  // ---------------------------------------------------------------- the lazy disclosures

  function lazy(box) {
    var body = box.querySelector('[data-bd-panel]');
    if (!body) return;
    var url = body.getAttribute('data-bd-panel');
    if (box.id === 'bd-lists') {
      var choice = box.querySelector('select[name="list"]');
      if (!choice) return;
      if (body.getAttribute('data-bd-for') === choice.value && body.childElementCount) return;
      body.setAttribute('data-bd-for', choice.value);
      url += '&list=' + encodeURIComponent(choice.value);
    } else if (body.hasAttribute('data-loaded') || body.querySelector('.bd-ties-members')) {
      return;
    }
    window.Kit.swap(body, url);
  }

  function openList(slot) {
    var box = main.querySelector('details#bd-lists');
    if (!box) return false;
    var choice = box.querySelector('select[name="list"]');
    if (choice && slot) choice.value = slot;
    box.open = true;
    lazy(box);
    main.removeAttribute('data-bd-sheet');
    box.scrollIntoView({ block: 'start', behavior: reduced() ? 'auto' : 'smooth' });
    var summary = box.querySelector('summary');
    if (summary) summary.focus({ preventScroll: true });
    return true;
  }

  // ---------------------------------------------------------------- the reader's own rule

  // The fact chosen in the rule's form: its line (what the opponent's record holds now, as the
  // server wrote it on the option) is shown under the form, and the number field takes the
  // bounds the server wrote for that fact. Nothing is evaluated here: the rule goes to the
  // server as a link, which says whether it applies and what it picks.
  function mineFact(form) {
    var field = form.querySelector('.bd-mine-fact select');
    if (!field) return;
    var option = field.options[field.selectedIndex];
    if (!option) return;
    var now = form.querySelector('[data-bd-mine-now]');
    if (now) {
      var text = option.getAttribute('data-bd-now') || '';
      now.textContent = text;
      now.hidden = !text;
    }
    var number = form.querySelector('.bd-mine-value input');
    if (number) {
      ['min', 'max'].forEach(function (bound) {
        var value = option.getAttribute('data-bd-' + bound);
        if (value) number.setAttribute(bound, value);
      });
    }
    // The comparisons the server wrote for this kind of fact ("within the first" for a place,
    // "at least" for a count): the other kinds' are set aside, and where the one chosen was
    // another kind's, this kind's first (the menu's order) is chosen.
    var op = form.querySelector('.bd-mine-op select');
    if (!op) return;
    var fact = option.value;
    var keep = null;
    all(op, 'optgroup').forEach(function (group) {
      var ids = ' ' + (group.getAttribute('data-bd-facts') || '') + ' ';
      var mine = ids.indexOf(' ' + fact + ' ') >= 0;
      group.hidden = !mine;
      group.disabled = !mine;
      if (mine && !keep) keep = group;
    });
    var chosen = op.options[op.selectedIndex];
    if (keep && (!chosen || chosen.parentElement !== keep)) {
      var first = keep.querySelector('option');
      if (first) first.selected = true;
    }
  }

  // ---------------------------------------------------------------- the page's actions

  function copyLink(button) {
    var address = new URL(button.getAttribute('data-bd-copy'), window.location.href).href;
    var said = button.getAttribute('data-bd-copied');
    function fallback() {
      if (window.Site && window.Site.copyLink) window.Site.copyLink(address);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(address).then(function () { toast(said); }, fallback);
    } else {
      fallback();
    }
  }

  function save(button) {
    var path = button.getAttribute('data-bd-save');
    var done = kept(SAVED, path) === path;
    toast(button.getAttribute(done ? 'data-bd-saved' : 'data-bd-failed'));
    var opener = main.querySelector('[data-bd-open-saved]');
    if (opener && done) opener.hidden = true;
  }

  // ---------------------------------------------------------------- events

  main.addEventListener('click', function (event) {
    // A tap on the dimmed page around the sheet closes it.
    if (event.target === main && main.hasAttribute('data-bd-sheet')) {
      closeSheet();
      return;
    }
    if (event.defaultPrevented || event.button > 0 || event.metaKey || event.ctrlKey ||
        event.shiftKey || event.altKey) return;
    var node = event.target.closest('a, button');
    if (!node || !main.contains(node)) return;

    if (node.matches('.bd-slots .bd-slot[data-number]')) {
      event.preventDefault();
      var slot = node.getAttribute('data-slot');
      if (swapFrom) {
        finishSwap({ slot: slot });
        return;
      }
      select(slot, { focus: true, sheet: true });
      return;
    }
    if (node.matches('.bd-reserve[data-bd-reserve]')) {
      event.preventDefault();
      var number = node.getAttribute('data-number');
      if (swapFrom && swapFrom.slot) finishSwap({ number: number });
      else if (swapFrom && swapFrom.chip === node) stopSwap();
      else startSwap({ number: number, chip: node });
      return;
    }
    if (node.matches('[data-bd-swap]')) {
      event.preventDefault();
      startSwap({ slot: node.getAttribute('data-bd-swap') });
      var plate = main.querySelector('#bd-slot-' + node.getAttribute('data-bd-swap'));
      if (plate) plate.focus();
      return;
    }
    if (node.matches('[data-bd-swap-cancel]')) {
      event.preventDefault();
      stopSwap();
      return;
    }
    if (node.matches('[data-bd-close]')) {
      event.preventDefault();
      closeSheet();
      return;
    }
    if (node.matches('[data-bd-copy]')) {
      event.preventDefault();
      copyLink(node);
      return;
    }
    if (node.matches('[data-bd-save]')) {
      event.preventDefault();
      save(node);
      return;
    }
    if (node.matches('[data-bd-undo]')) {
      event.preventDefault();
      if (depth() > 0) window.history.back();
      return;
    }
    if (node.matches('[data-bd-list]')) {
      if (openList(node.getAttribute('data-bd-list'))) event.preventDefault();
      return;
    }
    if (node.matches('a[data-bd-go]')) {
      var family = node.closest('.bd-family');
      var rule = node.closest('.bd-mine');
      var started = load(node.href, {
        key: node.getAttribute('data-bd-key'),
        said: node.getAttribute('data-bd-said'),
        slot: selected,
        sheet: main.hasAttribute('data-bd-sheet') && Boolean(node.closest('.bd-why')),
        within: family ? '#' + family.getAttribute('aria-labelledby')
          : rule ? '#bd-mine-head' : null,
      });
      if (started) event.preventDefault();
    }
  });

  function send(form) {
    if (form.hasAttribute('data-bd-lazy-form')) {
      var box = form.closest('details');
      if (box) lazy(box);
      return true;
    }
    var action = own(form.getAttribute('action') || PATH);
    if (!action) return false;
    var params = new URLSearchParams(new FormData(form));
    var control = form.querySelector('[data-bd-key]');
    return load(PATH + '?' + params.toString(), {
      key: (form.getAttribute('data-bd-key') || (control && control.getAttribute('data-bd-key'))),
      slot: selected,
      announce: form.getAttribute('data-bd-announce'),
    });
  }

  main.addEventListener('submit', function (event) {
    var form = event.target;
    if (!form.matches('form[data-bd-form], form[data-bd-lazy-form]')) return;
    if (send(form)) event.preventDefault();
  });

  // A select is sent as it changes (the club form waits for its button: it has two choices;
  // so does the reader's own rule, which has four).
  main.addEventListener('change', function (event) {
    var field = event.target;
    var form = field.form;
    if (!form || !field.matches('select')) return;
    if (form.matches('.bd-mine-form')) {
      mineFact(form);
      return;
    }
    if (form.matches('.bd-club-form')) return;
    if (form.matches('form[data-bd-form], form[data-bd-lazy-form]')) send(form);
  });

  main.addEventListener('toggle', function (event) {
    var box = event.target;
    if (box.matches && box.matches('details#bd-lists, details#bd-ties') && box.open) lazy(box);
  }, true);

  main.addEventListener('keydown', function (event) {
    var plate = event.target.closest && event.target.closest('.bd-slots .bd-slot');
    if (plate && /^Arrow(Up|Down|Left|Right)$/.test(event.key)) {
      var next = neighbour(plate, event.key);
      if (next) {
        event.preventDefault();
        next.focus();
      }
      return;
    }
    if (event.key !== 'Escape') return;
    if (swapFrom) {
      stopSwap();
      return;
    }
    if (main.hasAttribute('data-bd-sheet') || event.target.closest('.bd-why')) {
      event.preventDefault();
      closeSheet();
    }
  });

  window.addEventListener('popstate', function () {
    load(window.location.href, { push: false, slot: selected });
  });

  // ---------------------------------------------------------------- start

  if (typeof window.history.state !== 'object' || window.history.state === null ||
      typeof window.history.state.bd !== 'number') {
    window.history.replaceState({ bd: 0 }, '', window.location.href);
  }
  prepare([]);
  var asked = /^#bd-why-([A-Z]{2,3})$/.exec(window.location.hash);
  select(asked ? asked[1] : null, { focus: false });
})();
