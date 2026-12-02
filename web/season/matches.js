/* The Matches page's own steps in the browser (PRODUCT 6.1), on top of the kit. A classic
   script, deferred after kit.js; it declares no global.

   The server writes the page; this script only applies the reader's own choices kept on this
   device, and asks the server for whatever they change:

   - Following. The HTML holds the default list (Real Madrid). Where the reader's list differs,
     the Following section is asked of the server for that list (Kit.swap, the day's panel with
     the ids). Following or unfollowing on the page asks for the section again.
   - In play. Where the server marks the day's list live (data-live), the kit polls its
     fragment (Kit.poll, every minute while the page is in view) at the address the server
     wrote (data-poll-from) with the reader's ids added, so a poll keeps the reader's list; a
     change of list starts the poll again with the new ids.
   - Groups. On a phone, the competition groups after the fourth start closed, unless the
     reader opened or closed that group before (the kit keeps each toggle).
   - "Go to a date" opens the browser's own calendar and goes to the day chosen. Its layout
     with script is the first paint's (``:root.js``, set by theme.js in the head: X-07), so
     nothing moves when this script runs.
   - "Copy link" is drawn by the server from the first frame (X-07); a page an older server
     wrote with it hidden is shown here.

   It never sorts, never composes a sentence about football, and never computes a number. */
(function () {
  'use strict';

  var DEFAULT = 'teams=86';
  var DISCLOSURES = 'galactico.disclosures';

  function kept(key) {
    try {
      var all = JSON.parse(window.localStorage.getItem(DISCLOSURES) || '{}');
      return Object.prototype.hasOwnProperty.call(all, key);
    } catch (error) {
      return false;
    }
  }

  function query() {
    if (!window.Kit) return DEFAULT;
    var asked = window.Kit.followingQuery();
    // Players are not on this page; an empty list is still the reader's own.
    var parts = asked.split('&').filter(function (part) { return part && part.indexOf('players=') !== 0; });
    return parts.length ? parts.join('&') : 'teams=';
  }

  function withList(address, list) {
    return address + (address.indexOf('?') < 0 ? '?' : '&') + list;
  }

  var polling = null;

  function poll(list) {
    var board = document.getElementById('mh-board');
    if (polling) polling.stop();
    polling = null;
    if (!board || !window.Kit || !board.hasAttribute('data-live')) return;
    var from = board.getAttribute('data-poll-from');
    if (!from) return;
    polling = window.Kit.poll(board, list === DEFAULT ? from : withList(from, list),
      Number(board.getAttribute('data-poll-ms')) || 60000);
  }

  function following(force) {
    var section = document.getElementById('mh-following');
    var list = query();
    poll(list);
    if (!section || !window.Kit) return;
    if (list === DEFAULT && !force) return;
    var panel = section.getAttribute('data-following-panel');
    if (panel) window.Kit.swap(section, withList(panel, list));
  }

  function fold() {
    if (!window.matchMedia || !window.matchMedia('(max-width: 640px)').matches) return;
    var groups = document.querySelectorAll('details[data-fold][data-kit-persist]');
    for (var i = 0; i < groups.length; i++) {
      if (!kept(groups[i].getAttribute('data-kit-persist'))) groups[i].open = false;
    }
  }

  function dates() {
    var forms = document.querySelectorAll('.mh-goto');
    for (var i = 0; i < forms.length; i++) {
      var form = forms[i];
      var field = form.querySelector('input[type="date"]');
      if (!field) continue;
      field.addEventListener('click', function (event) {
        var input = event.currentTarget;
        if (typeof input.showPicker === 'function') {
          try { input.showPicker(); } catch (error) { /* The field takes the typing instead. */ }
        }
      });
    }
  }

  // The shown day in view in its strip, with the days either side of it (the strip only).
  function centre() {
    var strip = document.querySelector('.mh-days');
    var day = strip && strip.querySelector('[aria-current="date"]');
    if (!day || strip.scrollWidth <= strip.clientWidth) return;
    var item = day.parentElement;
    var at = item.getBoundingClientRect().left - strip.getBoundingClientRect().left;
    strip.scrollLeft += at - (strip.clientWidth - item.offsetWidth) / 2;
  }

  function copies() {
    var buttons = document.querySelectorAll('.page-actions [data-kit-copy][hidden]');
    for (var i = 0; i < buttons.length; i++) buttons[i].hidden = false;
  }

  function start() {
    copies();
    centre();
    fold();
    dates();
    following(false);
    document.addEventListener('kit:following', function () { following(true); });
    // A poll replaces the day's list: its groups fold again as they did on arrival.
    var primary = document.querySelector('.season-primary');
    if (primary && window.MutationObserver) {
      new window.MutationObserver(fold).observe(primary, { childList: true });
    }
  }

  start();
})();
