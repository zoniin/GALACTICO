/* The Following page's own steps in the browser (PRODUCT 6.8), on top of the kit. A classic
   script, deferred after kit.js; it declares no global.

   The server writes the page; this script only applies the reader's own list, kept on this
   device (Kit.following), and asks the server for the board that list shows:

   - Your list. The HTML holds the default list (Real Madrid). Where the reader's list differs,
     the board is asked of the server for that list (Kit.swap of /api/season/following/panel
     with Kit.followingQuery(): each kind's ids in one canonical order, 30 at most), and the
     answer and the freshness line the server wrote for it (the board carries them) take the
     places of the default ones. Following or unfollowing anything, here or in another tab,
     asks for the board again.
   - Manage. "Copy a link to this list" (the server writes the link) and "Clear this device’s
     list" (pressed twice: the first press asks) need the script, so they are shown by it.
   - With nothing followed, "Follow Real Madrid" follows them.
   - A shared list (/following?team=…&player=…) changes nothing on this device until "Follow
     all on this device" is pressed; then each club and player it holds is followed here.
   - The answer waits. Until the reader's own list is read, the answer the HTML holds (the
     default list's) is shown neutral, never as words (following.css), and marked busy while
     the board for another list is asked for; it shows once it is the list's own answer.

   It never sorts, never composes a sentence about football, and never computes a number: the
   lines it writes are interface feedback only. */
(function () {
  'use strict';

  var CONFIRM = 'Press again to clear this device’s list';
  var CLEARED = 'This device’s list is cleared.';
  var ADDED = 'Followed on this device.';
  var EMPTY_QUERY = 'teams=';

  var list = document.getElementById('fl-list');
  if (!list || !window.Kit) return;
  var Kit = window.Kit;
  var shared = Boolean(list.querySelector('[data-fl-shared]'));
  var pending = 0;

  function board() { return document.getElementById('fl-board'); }

  var answer = document.querySelector('.page-header .page-answer');
  // The answer is the shown list's own: no longer neutral, no longer busy.
  function ready() {
    if (!answer) return;
    answer.setAttribute('data-fl-ready', '');
    answer.removeAttribute('aria-busy');
  }

  function mine() { return Kit.followingQuery() || EMPTY_QUERY; }

  // The answer and the freshness line the server wrote for the board on the page.
  function sync() {
    var shown = board();
    if (!shown) return;
    var answer = shown.querySelector('template[data-fl-answer]');
    var target = document.querySelector('.page-header .page-answer');
    if (answer && target && target.textContent !== answer.content.textContent) {
      target.replaceChildren(answer.content.cloneNode(true));
    }
    var freshness = shown.querySelector('template[data-fl-freshness]');
    var slot = document.querySelector('.season-freshness');
    if (freshness && slot) {
      slot.replaceChildren(freshness.content.cloneNode(true));
      Kit.times(slot);
    }
    reveal(shown);
  }

  function reveal(root) {
    var hidden = root.querySelectorAll('[data-kit-copy][hidden], [data-fl-clear][hidden], ' +
      '[data-fl-follow-madrid][hidden]');
    for (var i = 0; i < hidden.length; i++) hidden[i].hidden = false;
  }

  function load(force) {
    var query = mine();
    var shown = board();
    if (!force && shown && shown.getAttribute('data-fl-query') === query) { ready(); return; }
    var focused = document.activeElement;
    if (answer) answer.setAttribute('aria-busy', 'true');
    Kit.swap(list, list.getAttribute('data-following-panel') + '?' + query).then(function () {
      // The board for this list came with its answer; where none came (the board can't be
      // loaded), the default list's answer would be false for this one: it is left out.
      if (board()) sync();
      else if (answer && !answer.hasAttribute('data-fl-ready')) answer.hidden = true;
      ready();
      // A control that left with the old board hands focus to the list, not to the page.
      if (focused && focused !== document.body && !document.contains(focused)) list.focus();
    });
  }

  function later() {
    window.clearTimeout(pending);
    pending = window.setTimeout(function () { load(false); }, 120);
  }

  function clear(button) {
    if (!button.hasAttribute('data-armed')) {
      button.setAttribute('data-armed', '');
      button.setAttribute('data-label', button.textContent);
      button.textContent = CONFIRM;
      window.setTimeout(function () {
        if (!button.isConnected || !button.hasAttribute('data-armed')) return;
        button.removeAttribute('data-armed');
        button.textContent = button.getAttribute('data-label');
      }, 5000);
      return;
    }
    var now = Kit.following();
    now.teams.forEach(function (id) { Kit.follow('team', id, false); });
    now.players.forEach(function (id) { Kit.follow('player', id, false); });
    now.matches.forEach(function (id) { Kit.follow('match', id, false); });
    if (window.Site && window.Site.toast) window.Site.toast(CLEARED);
  }

  function followAll(button) {
    var teams = (button.getAttribute('data-teams') || '').split(',').filter(Boolean);
    var players = (button.getAttribute('data-players') || '').split(',').filter(Boolean);
    teams.forEach(function (id) { Kit.follow('team', id, true); });
    players.forEach(function (id) { Kit.follow('player', id, true); });
    button.hidden = true;
    if (window.Site && window.Site.toast) window.Site.toast(ADDED);
  }

  document.addEventListener('click', function (event) {
    var target = event.target.closest('[data-fl-clear], [data-fl-follow-madrid], [data-fl-follow-all]');
    if (!target) return;
    event.preventDefault();
    if (target.hasAttribute('data-fl-clear')) clear(target);
    else if (target.hasAttribute('data-fl-follow-madrid')) Kit.follow('team', 86, true);
    else followAll(target);
  });

  // A poll of a board with a match in play replaces it: its answer and freshness follow.
  if (window.MutationObserver) {
    new window.MutationObserver(function () { sync(); }).observe(list, { childList: true });
  }

  list.setAttribute('tabindex', '-1');
  if (shared) {
    var all = document.querySelector('[data-fl-follow-all][hidden]');
    if (all) all.hidden = false;
    reveal(list);
    ready();
    return;
  }
  reveal(list);
  load(false);
  document.addEventListener('kit:following', later);
})();
