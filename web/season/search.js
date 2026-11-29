/* Search's suggestions (PRODUCT 3.2 and 6.7). A classic script, deferred; it declares no
   global and needs nothing else (the header loads it on every page of both apps, where the
   season kit may not be).

   Every search field the server marks (form[data-search-suggest]: the Search page's own, and
   the header's, site_nav.search_markup) is a GET form to /search that works without
   script. This script adds the suggestions: two characters or more and a quarter of a second
   after the reader stops typing, it asks the server's suggestions panel
   (/api/season/search/panel?q=, the search in its normal form, so the panel's address is its
   cache key) and shows what the server sent, in the server's order, as a listbox under the
   field. The arrow keys move through it, Enter opens the one chosen (or, with none chosen,
   submits the form: the full results), Escape closes it, and the server's count line is read
   out politely.

   It never filters, never sorts and never writes a sentence: the panel's rows and its count
   are the server's (R10). */
(function () {
  'use strict';

  var WAIT = 250;
  var LEAST = 2;
  var LIMIT = 60;
  var PANEL = '/api/season/search/panel';
  var made = 0;

  // The search's normal form, as the server keeps it in an address: spaces collapsed, lower
  // case, 60 characters at most. The server sends anything else to this form (a 308).
  function normal(value) {
    return String(value || '').replace(/\s+/g, ' ').trim().toLowerCase().slice(0, LIMIT).trim();
  }

  // The one address this script asks: this site's own suggestions panel for q.
  function panel(q) {
    var address;
    try { address = new URL(PANEL + '?q=' + encodeURIComponent(q), window.location.href); }
    catch (error) { return null; }
    return address.origin === window.location.origin ? address : null;
  }

  function enhance(form) {
    if (form.hasAttribute('data-suggest-ready')) return;
    var input = form.querySelector('input[name="q"]');
    if (!input || !window.fetch || !window.DOMParser) return;
    form.setAttribute('data-suggest-ready', '');
    made += 1;
    var id = 'search-suggest-' + made;
    var box = document.createElement('div');
    box.className = 'search-popup';
    box.id = id;
    box.hidden = true;
    var said = document.createElement('p');
    said.className = 'sr-only';
    said.setAttribute('aria-live', 'polite');
    form.appendChild(box);
    form.appendChild(said);
    input.setAttribute('role', 'combobox');
    input.setAttribute('aria-autocomplete', 'list');
    input.setAttribute('aria-expanded', 'false');
    input.setAttribute('aria-controls', id);

    var timer = null;
    var asked = '';
    var active = -1;

    function options() {
      return Array.prototype.slice.call(box.querySelectorAll('[role="option"]'));
    }

    function close() {
      box.hidden = true;
      input.setAttribute('aria-expanded', 'false');
      input.removeAttribute('aria-activedescendant');
      active = -1;
    }

    function choose(at) {
      var found = options();
      if (!found.length) return;
      active = (at + found.length) % found.length;
      found.forEach(function (option, n) {
        option.setAttribute('aria-selected', String(n === active));
      });
      input.setAttribute('aria-activedescendant', found[active].id);
      found[active].scrollIntoView({ block: 'nearest' });
    }

    function show(html) {
      // The server's fragment, parsed inert (no script in it runs), then moved in.
      var parsed = new DOMParser().parseFromString(html, 'text/html').body;
      var list = parsed.querySelector('.search-suggest-list');
      box.replaceChildren.apply(box, Array.prototype.slice.call(parsed.childNodes));
      if (!list || !list.children.length) {
        var count = box.querySelector('[data-count]');
        said.textContent = count ? count.getAttribute('data-count') : '';
        close();
        return;
      }
      list.setAttribute('role', 'listbox');
      list.setAttribute('aria-label', input.getAttribute('aria-label') ||
        (form.querySelector('label') ? form.querySelector('label').textContent : ''));
      Array.prototype.forEach.call(list.children, function (item, n) {
        item.setAttribute('role', 'none');
        var link = item.querySelector('a');
        if (!link) return;
        link.id = id + '-' + n;
        link.setAttribute('role', 'option');
        link.setAttribute('aria-selected', 'false');
        link.setAttribute('tabindex', '-1');
      });
      box.hidden = false;
      input.setAttribute('aria-expanded', 'true');
      active = -1;
      var count = box.querySelector('[data-count]');
      said.textContent = count ? count.getAttribute('data-count') : '';
    }

    function ask() {
      var q = normal(input.value);
      if (q.length < LEAST) {
        asked = '';
        close();
        return;
      }
      if (q === asked) return;
      asked = q;
      var url = panel(q);
      if (!url) return;
      window.fetch(url.href, { headers: { Accept: 'text/html' } })
        .then(function (reply) { return reply.ok ? reply.text() : Promise.reject(reply.status); })
        .then(function (html) {
          // A later search has been asked since: its answer is the one to show.
          if (asked === q && normal(input.value) === q) show(html);
        }, function () { close(); });
    }

    input.addEventListener('input', function () {
      window.clearTimeout(timer);
      timer = window.setTimeout(ask, WAIT);
    });

    input.addEventListener('keydown', function (event) {
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        if (box.hidden) {
          if (options().length) {
            box.hidden = false;
            input.setAttribute('aria-expanded', 'true');
          } else return;
        }
        event.preventDefault();
        choose(active + (event.key === 'ArrowDown' ? 1 : -1));
      } else if (event.key === 'Escape') {
        if (!box.hidden) {
          event.preventDefault();
          close();
        }
      } else if (event.key === 'Enter' && !box.hidden && active >= 0) {
        var chosen = options()[active];
        if (chosen && chosen.href) {
          event.preventDefault();
          window.location.assign(chosen.href);
        }
      }
    });

    input.addEventListener('focus', function () {
      if (options().length && normal(input.value) === asked && asked) {
        box.hidden = false;
        input.setAttribute('aria-expanded', 'true');
      }
    });

    // A press inside the list keeps the field's focus until the link is followed.
    box.addEventListener('mousedown', function (event) { event.preventDefault(); });

    document.addEventListener('click', function (event) {
      if (!form.contains(event.target)) close();
    });

    form.addEventListener('focusout', function (event) {
      if (!event.relatedTarget || !form.contains(event.relatedTarget)) close();
    });
  }

  function start() {
    Array.prototype.forEach.call(document.querySelectorAll('form[data-search-suggest]'), enhance);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
