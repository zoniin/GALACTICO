/* The Team page's own steps in the browser (PRODUCT 6.5), on top of the kit. A classic script,
   deferred after kit.js; it declares no global.

   The server writes the page; this script only asks it again for what a reader chooses:

   - Orders and filters. A link in a panel that names its own server fragment
     (data-team-panel: Real Madrid's squad in another order, the matches of one competition)
     is the panel asked for again (Kit.swap), its address kept in the page's (replaceState),
     the tab's own link following it, and focus kept on the choice. Without the script each is
     an ordinary link to the page in that order, which the server writes the same way.
   - The position chart. A tap on a matchday pins that matchday's line, the server's own words
     ("After matchday 9: 2nd"), in place of the one pinned before; the latest is pinned first.

   It never sorts, never composes a sentence about football, and never computes a number. */
(function () {
  'use strict';

  function modified(event) {
    return event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey;
  }

  function choose(link, event) {
    var panel = link.closest('[role="tabpanel"]');
    var address = link.getAttribute('data-team-panel');
    if (!panel || !address || !window.Kit || !window.Kit.fragment(address)) return;
    event.preventDefault();
    var href = link.getAttribute('href');
    var group = link.closest('nav') ? link.closest('nav').getAttribute('aria-label') : null;
    window.Kit.swap(panel, address).then(function () {
      // The panel the server sent holds the choice again, now current: focus stays on it.
      var again = null;
      Array.prototype.forEach.call(panel.querySelectorAll('a[data-team-panel]'), function (node) {
        if (!again && node.getAttribute('href') === href) again = node;
      });
      if (again && (!group || (again.closest('nav') &&
          again.closest('nav').getAttribute('aria-label') === group))) again.focus();
    });
    try { window.history.replaceState(window.history.state, '', href); } catch (error) {
      /* An address the browser refuses to write keeps the old one. */
    }
    var tab = document.querySelector('[role="tab"][aria-controls="' + panel.id + '"]');
    if (tab) {
      tab.setAttribute('href', href);
      tab.setAttribute('data-panel', address);
    }
  }

  function pin(column) {
    var chart = column.closest('.ui-chart-line');
    if (!chart || column.hasAttribute('data-empty')) return;
    Array.prototype.forEach.call(chart.querySelectorAll('.ui-chart-col[data-pinned]'),
      function (node) { node.removeAttribute('data-pinned'); });
    column.setAttribute('data-pinned', '');
  }

  document.addEventListener('click', function (event) {
    if (modified(event) || !event.target.closest) return;
    var link = event.target.closest('a[data-team-panel]');
    if (link) {
      choose(link, event);
      return;
    }
    var column = event.target.closest('.ui-chart-col');
    if (column) pin(column);
  });
})();
