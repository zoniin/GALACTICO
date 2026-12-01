/* The season pages' kit (PLATFORM 6.2): what every page of web/season/ does in the browser,
   written once. A classic script, loaded deferred after the shell's site.js; it declares one
   global, Kit, and wires every page it is loaded on when the document is parsed.

   The server writes the page (R10). Every football sentence, every order and every number is in
   the HTML the server sends, or in a fragment of it the kit asks for. The kit inserts that HTML,
   writes a reader's local time and a relative time ("Starts in 3 h 20 min"), and keeps a
   reader's own choices on this device (the clubs and players followed, a disclosure left open).
   It never sorts a list, never composes a sentence about a match, a table or a player, and
   never computes a number shown as football.

   Fragments. Kit.swap(el, url) replaces el's content with a server panel. It asks only this
   site's own season panels (/api/season/<...>/panel), so nothing outside the site, and no other
   address of it, is ever written into a page. A panel that fails to load says so in one line,
   with a Retry.

   Tabs. Kit.tabs(root) makes a row of tab links (role="tab", each an ordinary ?tab= link that
   works without script) into tabs: the panel the server filled is shown at once, another is
   asked for on its first opening, the tab is kept in the address (history.replaceState), and
   the arrow keys, Home and End move between tabs.

   Polling. Kit.poll(el, url, ms) asks again for a live fragment every ms while the page is
   visible and the server marks el live (data-live). A fragment whose results, statuses and
   announcement are the same as el's changes only el's times, in place; another replaces el,
   and the reader's keyboard focus goes back to the same control in it. One the server no
   longer marks live ends the polling. A goal the server announces (data-announce) is read
   out once, politely; a result that changed fades in.

   Times. A <time datetime> the server wrote in Madrid's wall clock (markup.time_tag) is
   rewritten in the reader's zone (data-local: "time", "day" or "day-time"), the weekday added
   where the reader's day is not Madrid's; an empty data-relative one says "Starts in 3 h 20 min"
   within a day and "Starts tomorrow", "Starts in 3 days" by the reader's calendar beyond it,
   while a kick-off is to come within a week, and moves on once a minute while in view.

   Following. Kit.follow(type, id) follows or unfollows a club ("team"), a player or a match on
   this device (localStorage "galactico.following"). With nothing stored the list is Real
   Madrid alone (PRODUCT 3.5); the old Matches board's saved fixtures join it on the first read
   (its private feed's own ids, digits alone, are not carried over).
   Every star (markup.follow_button: data-follow, data-follow-id) for that club, player or match
   on the page follows suit (aria-pressed, and "Follow" or "Following" where the button shows
   words), a match row of a club or a match followed carries data-followed, and the page hears
   "kit:following" (a change made in another tab of the site too). A list holds 30 of each
   kind at most: a 31st is refused, with a line, and nothing is dropped to make room.
   Kit.followingQuery() is the following panel's query (PRODUCT 3.5): each kind's ids in one
   canonical order, the cache key, capped at 30.

   Moving between pages. Where the browser can (cross-document view transitions), a match row
   opened grows its two plates into the match header, and a club's plate into its page's hero;
   under reduced motion nothing moves. */
(function () {
  'use strict';

  var FOLLOWING = 'galactico.following';
  var SAVED = 'galactico.saved-fixtures';
  var DISCLOSURES = 'galactico.disclosures';
  var MADRID = 86;
  var KINDS = { team: 'teams', player: 'players', match: 'matches' };
  var CAP = 30;
  var MINUTE = 60000;
  var DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov',
    'Dec'];
  var FAILED = 'This part of the page can’t be loaded right now.';
  var FULL = 'This device’s list holds 30 of these at most. Unfollow one to add another.';
  var LOADING = 'Loading';
  var PANEL = /^\/api\/season\/[A-Za-z0-9._~-]+(?:\/[A-Za-z0-9._~-]+)*\/panel$/;
  var LIVE = /^\/api\/season\/[A-Za-z0-9._~-]+(?:\/[A-Za-z0-9._~-]+)*\/(?:panel|live)$/;

  // ---------------------------------------------------------------- elements

  function el(tag, text, className) {
    var node = document.createElement(tag);
    if (text != null) node.textContent = String(text);
    if (className) node.className = className;
    return node;
  }

  function button(label, action, className) {
    var node = el('button', label, className || 'ui-btn');
    node.type = 'button';
    if (action) node.addEventListener('click', action);
    return node;
  }

  function link(label, href, className) {
    var node = el('a', label, className);
    node.href = href;
    return node;
  }

  function all(root, selector) {
    var found = Array.prototype.slice.call((root || document).querySelectorAll(selector));
    if (root && root.nodeType === 1 && root.matches(selector)) found.unshift(root);
    return found;
  }

  function reduced() {
    return Boolean(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  }

  // The device's storage; where a browser refuses it (a private window, storage blocked), the
  // reader's choices last for this visit, in memory.
  var memory = {};
  function store(key, value) {
    try {
      if (value === undefined) {
        var kept = window.localStorage.getItem(key);
        return kept === null ? (key in memory ? memory[key] : null) : JSON.parse(kept);
      }
      window.localStorage.setItem(key, JSON.stringify(value));
    } catch (error) {
      if (value === undefined) return key in memory ? memory[key] : null;
      memory[key] = value;
    }
    return null;
  }

  // ---------------------------------------------------------------- dates and times

  function pad(n) { return (n < 10 ? '0' : '') + n; }

  // A calendar day written one way on screen: "Fri 27 Nov 2026", or "Fri 27 Nov".
  function day(iso, withYear) {
    var d = new Date(String(iso).slice(0, 10) + 'T12:00:00Z');
    if (isNaN(d.getTime())) return '';
    var text = DAYS[d.getUTCDay()] + ' ' + d.getUTCDate() + ' ' + MONTHS[d.getUTCMonth()];
    return withYear === false ? text : text + ' ' + d.getUTCFullYear();
  }

  function shift(iso, offset) {
    var d = new Date(String(iso).slice(0, 10) + 'T12:00:00Z');
    d.setUTCDate(d.getUTCDate() + offset);
    return d.toISOString().slice(0, 10);
  }

  function instant(iso) {
    var when = new Date(iso);
    return isNaN(when.getTime()) ? null : when;
  }

  // The reader's own calendar day and clock time of an instant.
  function localDay(iso) {
    var when = instant(iso);
    return when ? when.getFullYear() + '-' + pad(when.getMonth() + 1) + '-' + pad(when.getDate())
      : null;
  }

  function time(iso) {
    var when = instant(iso);
    return when ? pad(when.getHours()) + ':' + pad(when.getMinutes()) : null;
  }

  // The reader's calendar days from one instant to another: 1 for any time tomorrow, however
  // few or many hours away (noon of each local day, so a change of clocks is no day).
  function calendarDays(from, to) {
    var a = new Date(from.getFullYear(), from.getMonth(), from.getDate(), 12);
    var b = new Date(to.getFullYear(), to.getMonth(), to.getDate(), 12);
    return Math.round((b.getTime() - a.getTime()) / (24 * 60 * MINUTE));
  }

  // "Starts in 25 min", "Starts in 3 h 20 min" within a day; beyond that the reader's calendar
  // days, "Starts tomorrow", "Starts in 2 days", within a week. Anything else is left to the
  // server's own words (null).
  function relative(iso, now) {
    var when = instant(iso);
    if (!when) return null;
    var from = new Date(now || Date.now());
    var minutes = Math.round((when.getTime() - from.getTime()) / MINUTE);
    if (minutes < 1) return null;
    if (minutes < 60) return 'Starts in ' + minutes + ' min';
    if (minutes < 24 * 60) {
      var hours = Math.floor(minutes / 60), rest = minutes % 60;
      return 'Starts in ' + hours + ' h' + (rest ? ' ' + rest + ' min' : '');
    }
    var days = calendarDays(from, when);
    if (days > 7) return null;
    return days <= 1 ? 'Starts tomorrow' : 'Starts in ' + days + ' days';
  }

  // The calendar day of an instant in Madrid, the day a listing is filed under (D2).
  var madrid = null;
  function madridDay(iso) {
    var when = instant(iso);
    if (!when) return null;
    try {
      madrid = madrid || new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Madrid',
        year: 'numeric', month: '2-digit', day: '2-digit' });
      return madrid.format(when);
    } catch (error) { return null; }
  }

  // A <time datetime> the server wrote in Madrid's wall clock, rewritten in the reader's zone
  // (markup.time_tag):
  //   data-local="time"      "21:00", with the weekday where the reader's day is not
  //                          Madrid's (the day the match is listed under), as Site.kickoff;
  //   data-local="day"       "Sat 28 Nov";
  //   data-local="day-time"  "Sat 28 Nov · 21:00";
  //   data-relative          "Starts in 3 h 20 min" within a day, "Starts tomorrow" or
  //                          "Starts in 3 days" by the reader's calendar beyond it, while the
  //                          kick-off is to come within a week; else left empty, as the
  //                          server sends it.
  function times(root) {
    var now = Date.now();
    all(root, 'time[datetime][data-local]').forEach(function (node) {
      var iso = node.getAttribute('datetime'), form = node.getAttribute('data-local');
      var at = time(iso), local = localDay(iso), text = null;
      if (!at) return;
      if (form === 'time') {
        var listed = madridDay(iso);
        text = listed && local !== listed ? at + ' ' + DAYS[instant(iso).getDay()] : at;
      } else if (form === 'day') {
        text = day(local, false);
      } else if (form === 'day-time') {
        text = day(local, false) + ' · ' + at;
      }
      if (text && node.textContent !== text) node.textContent = text;
    });
    all(root, 'time[datetime][data-relative]').forEach(function (node) {
      var text = relative(node.getAttribute('datetime'), now) || '';
      if (node.textContent !== text) node.textContent = text;
    });
  }

  // ---------------------------------------------------------------- the live region

  var region = null, lastSaid = '';
  function announce(text) {
    if (!text || text === lastSaid) return;
    if (!region) {
      region = el('div', null, 'sr-only');
      region.setAttribute('aria-live', 'polite');
      region.setAttribute('data-kit-live-region', '');
      document.body.appendChild(region);
    }
    lastSaid = text;
    region.textContent = '';
    // A new line in a region already on the page is what a screen reader announces.
    window.setTimeout(function () { region.textContent = text; }, 60);
  }

  // ---------------------------------------------------------------- fragments

  // The one kind of address the kit fetches: this site's own season fragment.
  function fragment(url, pattern) {
    var address;
    try { address = new URL(url, window.location.href); } catch (error) { return null; }
    if (address.origin !== window.location.origin) return null;
    if (!(pattern || PANEL).test(address.pathname)) return null;
    return address;
  }

  function parse(html) {
    var holder = document.createElement('template');
    holder.innerHTML = html;
    return holder.content;
  }

  function failed(target, retry) {
    var box = el('div', null, 'ui-callout kit-failed');
    box.setAttribute('data-tone', 'unavailable');
    box.appendChild(el('p', FAILED));
    box.appendChild(button('Retry', retry));
    target.replaceChildren(box);
  }

  function swap(target, url) {
    var address = fragment(url, PANEL);
    if (!target || !address) return Promise.resolve(false);
    target.setAttribute('aria-busy', 'true');
    if (!target.querySelector('.ui-skeleton')) target.replaceChildren(skeleton());
    return window.fetch(address.href, { headers: { Accept: 'text/html' } })
      .then(function (reply) {
        var type = reply.headers.get('content-type') || '';
        // A designed state the server wrote (unavailable, not found) is its words: shown as sent.
        if (type.indexOf('text/html') !== 0) throw new Error('not a panel');
        return reply.text().then(function (html) { return { ok: reply.ok, html: html }; });
      })
      .then(function (reply) {
        target.replaceChildren(parse(reply.html));
        target.setAttribute('data-loaded', '');
        target.removeAttribute('aria-busy');
        enhance(target);
        return reply.ok;
      }, function () {
        target.removeAttribute('aria-busy');
        failed(target, function () { swap(target, url); });
        return false;
      });
  }

  function skeleton() {
    var shape = el('div', null, 'kit-skeleton');
    shape.setAttribute('aria-hidden', 'true');
    for (var i = 0; i < 4; i++) shape.appendChild(el('span', null, 'ui-skeleton'));
    var said = el('span', LOADING, 'sr-only');
    var box = document.createDocumentFragment();
    box.appendChild(shape);
    box.appendChild(said);
    return box;
  }

  // ---------------------------------------------------------------- tabs

  function tabs(root) {
    var list = root.matches('[role="tablist"]') ? root : root.querySelector('[role="tablist"]');
    if (!list || list.hasAttribute('data-kit-ready')) return;
    list.setAttribute('data-kit-ready', '');
    var items = all(list, '[role="tab"]');
    function panelOf(tab) {
      var id = tab.getAttribute('aria-controls');
      return id ? document.getElementById(id) : null;
    }
    function select(tab, focus) {
      items.forEach(function (other) {
        var on = other === tab;
        other.setAttribute('aria-selected', String(on));
        other.setAttribute('tabindex', on ? '0' : '-1');
        var panel = panelOf(other);
        if (panel) panel.hidden = !on;
      });
      if (focus) tab.focus();
      var panel = panelOf(tab);
      if (panel && !panel.hasAttribute('data-loaded') && tab.getAttribute('data-panel')) {
        swap(panel, tab.getAttribute('data-panel'));
      }
      if (tab.href) {
        try { window.history.replaceState(window.history.state, '', tab.href); } catch (error) {
          /* An address the browser refuses to write keeps the old one. */
        }
      }
      list.dispatchEvent(new CustomEvent('kit:tab', { bubbles: true, detail: { tab: tab } }));
    }
    items.forEach(function (tab) {
      tab.setAttribute('tabindex', tab.getAttribute('aria-selected') === 'true' ? '0' : '-1');
      tab.addEventListener('click', function (event) {
        // A new tab or window is the reader's own choice, and a tab with no panel on this page
        // is a page of its own: the link is followed as it is.
        if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        if (!panelOf(tab)) return;
        event.preventDefault();
        select(tab, false);
      });
      tab.addEventListener('keydown', function (event) {
        var at = items.indexOf(tab), next = null;
        if (event.key === 'ArrowRight') next = items[(at + 1) % items.length];
        else if (event.key === 'ArrowLeft') next = items[(at - 1 + items.length) % items.length];
        else if (event.key === 'Home') next = items[0];
        else if (event.key === 'End') next = items[items.length - 1];
        else if (event.key === ' ' && tab.tagName === 'A') next = tab;
        if (!next) return;
        event.preventDefault();
        select(next, true);
      });
    });
  }

  // ---------------------------------------------------------------- polling

  // What a reader follows in a live view: whether it is still live, each result the server
  // keys (data-kit-key), each status and the line it announces. Two copies alike in these
  // differ only in the times the server stamped on them ("as of").
  function liveState(node) {
    var parts = [node.hasAttribute('data-live') ? 'live' : 'ended'];
    all(node, '[data-kit-key]').forEach(function (part) {
      parts.push(part.getAttribute('data-kit-key') + '=' + part.textContent.trim());
    });
    all(node, '[data-status]').forEach(function (part) { parts.push(part.getAttribute('data-status')); });
    var said = node.querySelector('[data-announce]');
    parts.push(said ? said.textContent.trim() : '');
    return parts.join('\n');
  }

  // A copy alike in what a reader follows: only its times move on, in place, so the reader's
  // focus and place stay where they are. False where the times do not line up one for one.
  function retime(target, next) {
    var here = all(target, 'time[datetime]'), there = all(next, 'time[datetime]');
    if (here.length !== there.length) return false;
    here.forEach(function (node, at) {
      var iso = there[at].getAttribute('datetime');
      if (node.getAttribute('datetime') !== iso) {
        node.setAttribute('datetime', iso);
        node.textContent = there[at].textContent;
      }
    });
    times(target);
    return true;
  }

  // Where the reader's keyboard focus is inside a live view, said so that the same control can
  // be found in the server's next copy: its data-kit-key, else its address and which of the
  // links to that address it is, else its id, else its place among its parents' children.
  function focusMark(root) {
    var active = document.activeElement;
    if (!active || active === document.body || !root.contains(active)) return null;
    if (active === root) return { self: true };
    if (active.hasAttribute('data-kit-key')) return { key: active.getAttribute('data-kit-key') };
    var href = active.getAttribute('href');
    if (href !== null) {
      return { href: href, at: all(root, 'a[href]').filter(function (a) {
        return a.getAttribute('href') === href;
      }).indexOf(active) };
    }
    if (active.id) return { id: active.id };
    var path = [];
    for (var node = active; node && node !== root; node = node.parentElement) {
      path.unshift(Array.prototype.indexOf.call(node.parentElement.children, node));
    }
    return { path: path };
  }

  function refocus(root, mark) {
    if (!mark) return;
    var found = null;
    if (mark.self) {
      found = root;
    } else if (mark.key) {
      found = all(root, '[data-kit-key]').filter(function (node) {
        return node.getAttribute('data-kit-key') === mark.key;
      })[0];
    } else if (mark.href !== undefined) {
      var same = all(root, 'a[href]').filter(function (a) { return a.getAttribute('href') === mark.href; });
      found = same[Math.max(0, Math.min(mark.at, same.length - 1))];
    } else if (mark.id) {
      found = all(root, '[id]').filter(function (node) { return node.id === mark.id; })[0];
    } else if (mark.path) {
      found = root;
      for (var i = 0; found && i < mark.path.length; i++) found = found.children[mark.path[i]];
    }
    // The control is gone from the new copy (its match left the list): focus stays in the view
    // the reader was in, never thrown back to the top of the page.
    if (!found || typeof found.focus !== 'function') {
      root.setAttribute('tabindex', '-1');
      found = root;
    }
    try { found.focus({ preventScroll: true }); } catch (error) { found.focus(); }
  }

  function poll(target, url, ms) {
    var every = Math.max(Number(ms) || MINUTE, 15000);
    var address = fragment(url, LIVE);
    var timer = 0, stopped = false, last = Date.now();
    if (!target || !address || !target.hasAttribute('data-live')) return { stop: function () {} };

    function stop() {
      stopped = true;
      window.clearTimeout(timer);
      document.removeEventListener('visibilitychange', wake);
    }
    function wait(delay) {
      window.clearTimeout(timer);
      if (!stopped && document.visibilityState === 'visible') timer = window.setTimeout(ask, delay);
    }
    // The next ask is due a minute after the last one was asked, not after its reply: a reply
    // that lands after the tab comes back must not put off the catch-up wake() set.
    function due() {
      wait(Math.max(0, every - (Date.now() - last)));
    }
    function wake() {
      if (document.visibilityState !== 'visible') { window.clearTimeout(timer); return; }
      due();
    }
    function ask() {
      if (stopped || document.visibilityState !== 'visible') return;
      last = Date.now();
      window.fetch(address.href, { headers: { Accept: 'text/html' } })
        .then(function (reply) { return reply.ok ? reply.text() : Promise.reject(reply.status); })
        .then(function (html) {
          var next = parse(html).firstElementChild;
          if (!next) return due();
          // Nothing the reader follows changed: the view stays as it is (and with it the
          // reader's focus and a screen reader's place); only its times move on.
          if (liveState(next) === liveState(target) && retime(target, next)) return due();
          var before = {};
          all(target, '[data-kit-key]').forEach(function (node) {
            before[node.getAttribute('data-kit-key')] = node.textContent;
          });
          var mark = focusMark(target);
          next.setAttribute('data-kit-ready', '');
          target.replaceWith(next);
          target = next;
          refocus(target, mark);
          all(target, '[data-kit-key]').forEach(function (node) {
            var key = node.getAttribute('data-kit-key');
            if (key in before && before[key] !== node.textContent) node.classList.add('is-changed');
          });
          var said = target.querySelector('[data-announce]');
          if (said) announce(said.textContent.trim());
          enhance(target);
          // The server no longer marks the view live: nothing more to ask.
          if (!target.hasAttribute('data-live')) return stop();
          due();
        }, due);
    }
    document.addEventListener('visibilitychange', wake);
    wait(every);
    return { stop: stop };
  }

  // ---------------------------------------------------------------- following

  function ids(value, numeric) {
    var out = [];
    (Array.isArray(value) ? value : []).forEach(function (id) {
      var item = numeric ? Number(id) : String(id);
      if (numeric ? !(Number.isInteger(item) && item > 0) : !/^[A-Za-z0-9._-]{1,120}$/.test(item)) {
        return;
      }
      if (out.indexOf(item) < 0) out.push(item);
    });
    return out.slice(0, CAP);
  }

  function following() {
    var kept = store(FOLLOWING);
    if (kept && typeof kept === 'object') {
      return { teams: ids(kept.teams, true), players: ids(kept.players, true),
        matches: ids(kept.matches, false) };
    }
    // First read on this device: Real Madrid, and the old board's saved matches. An id of
    // digits alone was the private feed's own match (the board kept those too): it names no
    // match of these pages, so it is not carried over.
    var saved = ids(store(SAVED), false).filter(function (id) { return !/^\d+$/.test(id); });
    var list = { teams: [MADRID], players: [], matches: saved };
    store(FOLLOWING, list);
    return list;
  }

  function isFollowed(type, id) {
    var kind = KINDS[type];
    if (!kind) return false;
    var list = following()[kind];
    return list.indexOf(kind === 'matches' ? String(id) : Number(id)) >= 0;
  }

  function follow(type, id, on) {
    var kind = KINDS[type];
    if (!kind) return false;
    var list = following();
    var item = kind === 'matches' ? String(id) : Number(id);
    var at = list[kind].indexOf(item);
    var want = on === undefined ? at < 0 : Boolean(on);
    if (want && at < 0 && list[kind].length >= CAP) {
      // The list holds 30 of a kind at most (the panel's cap): nothing is dropped to make
      // room, and the reader is told.
      if (window.Site && window.Site.toast) window.Site.toast(FULL);
      stars(document);
      return false;
    }
    if (want && at < 0) list[kind] = list[kind].concat([item]);
    if (!want && at >= 0) list[kind].splice(at, 1);
    store(FOLLOWING, list);
    stars(document);
    document.dispatchEvent(new CustomEvent('kit:following', { detail: list }));
    return want;
  }

  // A list changed in another tab of this site: the stars here follow it, and the page hears
  // "kit:following" as it would for a change made here.
  window.addEventListener('storage', function (event) {
    if (event.key !== FOLLOWING) return;
    stars(document);
    document.dispatchEvent(new CustomEvent('kit:following', { detail: following() }));
  });

  // The query a following panel is asked with: each kind's ids in one canonical order
  // (ascending, the cache key of PRODUCT 3.5), capped at 30. An order of ids in an address is
  // a cache key, not an order shown to a reader: the server orders what the panel shows.
  function canonical(values) {
    var out = [];
    values.forEach(function (value) {
      var at = 0;
      while (at < out.length && String(out[at]).localeCompare(String(value), 'en',
        { numeric: true }) < 0) at++;
      out.splice(at, 0, value);
    });
    return out;
  }

  function followingQuery(list) {
    var chosen = list || following();
    var parts = [];
    ['teams', 'players', 'matches'].forEach(function (kind) {
      var values = canonical(chosen[kind] || []).slice(0, CAP);
      if (values.length) parts.push(kind + '=' + values.map(encodeURIComponent).join(','));
    });
    return parts.join('&');
  }

  // A club's football-data.org id from its key ("86-real-madrid" is 86); a club with no id
  // (a cup opponent known only by name) is not one a reader can follow.
  function teamId(key) {
    var found = /^(\d+)-/.exec(String(key || ''));
    return found ? Number(found[1]) : null;
  }

  function stars(root) {
    var list = following();
    all(root, '[data-follow][data-follow-id]').forEach(function (star) {
      var kind = KINDS[star.getAttribute('data-follow')];
      if (!kind) return;
      var raw = star.getAttribute('data-follow-id');
      var on = list[kind].indexOf(kind === 'matches' ? raw : Number(raw)) >= 0;
      star.setAttribute('aria-pressed', String(on));
      // The text variant reads "Follow" or "Following"; the icon's name stays "Follow …".
      var label = star.querySelector('.ui-follow-label[data-on][data-off]');
      if (label) label.textContent = label.getAttribute(on ? 'data-on' : 'data-off');
      if (!star.hasAttribute('data-kit-ready')) {
        star.setAttribute('data-kit-ready', '');
        star.addEventListener('click', function (event) {
          event.preventDefault();
          follow(star.getAttribute('data-follow'), star.getAttribute('data-follow-id'));
        });
      }
    });
    // A row of a club or a match the reader follows carries the followed mark.
    all(root, '.ui-match-row[data-match]').forEach(function (row) {
      var mark = [teamId(row.getAttribute('data-home')), teamId(row.getAttribute('data-away'))]
        .some(function (id) { return id !== null && list.teams.indexOf(id) >= 0; }) ||
        list.matches.indexOf(row.getAttribute('data-match')) >= 0;
      if (mark) row.setAttribute('data-followed', '');
      else row.removeAttribute('data-followed');
    });
  }

  // ---------------------------------------------------------------- small enhancements

  // A disclosure a reader opened or closed stays so on this device.
  function disclosures(root) {
    var kept = store(DISCLOSURES) || {};
    all(root, 'details[data-kit-persist]').forEach(function (box) {
      var key = box.getAttribute('data-kit-persist');
      if (Object.prototype.hasOwnProperty.call(kept, key)) box.open = Boolean(kept[key]);
      if (box.hasAttribute('data-kit-ready')) return;
      box.setAttribute('data-kit-ready', '');
      box.addEventListener('toggle', function () {
        var now = store(DISCLOSURES) || {};
        now[key] = box.open;
        store(DISCLOSURES, now);
      });
    });
  }

  function copies(root) {
    all(root, '[data-kit-copy]').forEach(function (control) {
      if (control.hasAttribute('data-kit-ready')) return;
      control.setAttribute('data-kit-ready', '');
      control.addEventListener('click', function (event) {
        event.preventDefault();
        var address = control.getAttribute('data-kit-copy') || window.location.href;
        if (window.Site && window.Site.copyLink) window.Site.copyLink(new URL(address,
          window.location.href).href);
      });
    });
  }

  // A form whose one choice is its submission (a date to go to): sent when the choice changes.
  function forms(root) {
    all(root, 'form[data-kit-autosubmit]').forEach(function (form) {
      if (form.hasAttribute('data-kit-ready')) return;
      form.setAttribute('data-kit-ready', '');
      form.addEventListener('change', function () {
        if (form.requestSubmit) form.requestSubmit();
        else form.submit();
      });
    });
  }

  function lives(root) {
    all(root, '[data-live][data-poll]').forEach(function (target) {
      if (target.hasAttribute('data-kit-ready')) return;
      target.setAttribute('data-kit-ready', '');
      poll(target, target.getAttribute('data-poll'), target.getAttribute('data-poll-ms'));
    });
  }

  function enhance(root) {
    var scope = root || document;
    times(scope);
    stars(scope);
    disclosures(scope);
    copies(scope);
    forms(scope);
    all(scope, '[data-kit-tabs]').forEach(tabs);
    lives(scope);
  }

  // ---------------------------------------------------------------- between pages

  // A plate's club: its own data-club, its row's (a table row), or its side of a match
  // (data-home, data-away on the row or card that holds it).
  function clubOf(plate) {
    if (plate.hasAttribute('data-club')) return plate.getAttribute('data-club');
    var side = plate.closest('[data-side]');
    var match = plate.closest('[data-home][data-away]');
    if (side && match) return match.getAttribute('data-' + side.getAttribute('data-side'));
    var row = plate.closest('[data-club]');
    return row ? row.getAttribute('data-club') : null;
  }
  function named(nodes) {
    var used = {}, done = [];
    nodes.forEach(function (node) {
      var club = String(clubOf(node) || '').replace(/[^A-Za-z0-9-]/g, '');
      if (!club || used[club]) return;
      used[club] = true;
      node.style.viewTransitionName = 'club-plate-' + club;
      done.push(node);
    });
    return done;
  }
  function unname(nodes) {
    nodes.forEach(function (node) { node.style.removeProperty('view-transition-name'); });
  }
  // A transition the browser aborts (a phone's viewport changing under it, a name it cannot
  // use) rejects its promises: each is caught, and the names come off whichever way it ends.
  function settled(transition, done) {
    function quiet() {}
    ['ready', 'updateCallbackDone'].forEach(function (name) {
      var promise = transition[name];
      if (promise && typeof promise.then === 'function') promise.then(quiet, quiet);
    });
    var finished = transition.finished;
    if (finished && typeof finished.then === 'function') finished.then(done, done);
    else done();
  }

  // Leaving: the plates of the row or link that was opened take the names the next page's
  // header gives its own plates, so the browser carries one into the other.
  window.addEventListener('pageswap', function (event) {
    if (!event.viewTransition) return;
    var target = null;
    if (!reduced() && event.activation && event.activation.entry) {
      try { target = new URL(event.activation.entry.url); } catch (error) { target = null; }
    }
    var opened = null;
    if (target && target.origin === window.location.origin) {
      opened = all(document, 'a[href]').filter(function (a) {
        return a.pathname === target.pathname && a.getClientRects().length;
      })[0] || null;
    }
    if (!opened) { settled(event.viewTransition, function () {}); return; }
    // A match opened carries both plates (and its row becomes the header); a club opened, its own.
    var match = /^\/matches\//.test(target.pathname);
    var holder = opened.closest('.ui-match-row, .ui-match-card, .ui-next-match, tr, li') || opened;
    var plates = named(all(holder, '.ui-club').filter(function (plate) {
      return match || '/teams/' + clubOf(plate) === target.pathname;
    }));
    if (match && holder.matches('.ui-match-row, .ui-match-card, .ui-next-match')) {
      holder.style.viewTransitionName = 'match-head';
      plates.push(holder);
    }
    settled(event.viewTransition, function () { unname(plates); });
  });

  // Arriving: the header's plates (a match's, a club's hero) are named for the plates that left.
  window.addEventListener('pagereveal', function (event) {
    if (!event.viewTransition) return;
    if (reduced()) { settled(event.viewTransition, function () {}); return; }
    var plates = named(all(document, '.season-hero .ui-club'));
    settled(event.viewTransition, function () { unname(plates); });
  });

  // ---------------------------------------------------------------- start

  function start() {
    enhance(document);
    // Relative times move on once a minute while the page is in view; nothing is fetched.
    window.setInterval(function () {
      if (document.visibilityState === 'visible') times(document);
    }, MINUTE);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();

  window.Kit = Object.freeze({
    el: el, button: button, link: link, day: day, shift: shift, time: time, localDay: localDay,
    relative: relative, madridDay: madridDay, times: times, announce: announce, fragment: fragment, swap: swap,
    tabs: tabs, poll: poll, follow: follow, following: following, isFollowed: isFollowed,
    followingQuery: followingQuery, enhance: enhance,
  });
})();
