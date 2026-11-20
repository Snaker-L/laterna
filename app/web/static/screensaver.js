/* Laterna screensaver (user wish 2026-11-21): glowing lanterns rise slowly through a night sky, with the time.
   Starts after N minutes without input (per household: GET /api/screensaver, 0 = off), never while something plays.
   Plain ES5 on purpose: the same file runs in the browser and - pasted into the TV app - on older Samsung TVs.
   Config: LaternaScreensaver.init({fetchMinutes(cb), busy(), root}) */
(function () {
  if (window.LaternaScreensaver) return;
  var minutes = 0, last = Date.now(), shown = false, shownAt = 0, el = null, clockTimer = null, cfg = {}, started = false;
  var DAYS = ["Sonntag", "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag"];
  var MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];

  // one lantern in the style of the Laterna logo (handle, cap, metal frame, blue-violet glass with the play flame, base)
  function lanternSvg() {
    return '<svg viewBox="0 0 64 64" width="100%" height="100%" aria-hidden="true">' +
      '<path d="M27 11a5 5 0 0 1 10 0" fill="none" stroke="url(#lsmetal)" stroke-width="2.4" stroke-linecap="round"/>' +
      '<path d="M23 15h18l-3 6H26z" fill="url(#lsmetal)"/><rect x="30" y="11" width="4" height="4" rx="1" fill="#c9c9d1"/>' +
      '<rect x="24.5" y="21" width="15" height="24" rx="2" fill="#1b1b21" stroke="url(#lsmetal)" stroke-width="2"/>' +
      '<rect x="27" y="23.5" width="10" height="19" rx="1.2" fill="url(#lsglass)"/>' +
      '<path d="M28.5 27.7v10.6l7-5.3z" fill="#f3efff"/>' +
      '<rect x="22" y="45" width="20" height="4.5" rx="1.5" fill="url(#lsmetal)"/></svg>';
  }
  function rnd(a, b) { return a + Math.random() * (b - a); }

  function build() {
    var root = cfg.root || document.body;
    el = document.createElement("div");
    el.className = "lscreen";
    var h = '<svg width="0" height="0" style="position:absolute"><defs>' +
      '<linearGradient id="lsglass" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4f8cff"/><stop offset="1" stop-color="#7b3fe4"/></linearGradient>' +
      '<linearGradient id="lsmetal" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#c9c9d1"/><stop offset="1" stop-color="#8d8d97"/></linearGradient>' +
      "</defs></svg>";
    var i;
    for (i = 0; i < 46; i++)  // stars
      h += '<i class="lsstar" style="left:' + rnd(0, 100).toFixed(1) + "%;top:" + rnd(0, 70).toFixed(1) + "%;-webkit-animation-delay:-" + rnd(0, 6).toFixed(1) + "s;animation-delay:-" + rnd(0, 6).toFixed(1) + "s;opacity:" + rnd(.25, .9).toFixed(2) + '"></i>';
    // lanterns: far ones small, dim and slow; near ones big and faster. Negative delays: the sky is full right away
    var n = 13;
    for (i = 0; i < n; i++) {
      var depth = i / (n - 1), size = Math.round(54 + depth * 150), dur = (78 - depth * 38) * rnd(.85, 1.15);
      var delay = -rnd(0, dur), sway = rnd(5, 9), left = (i * 61 % 100) * .92 + rnd(0, 6);
      h += '<div class="lslan" style="left:' + left.toFixed(1) + "%;width:" + size + "px;height:" + size + "px;opacity:" + (.45 + depth * .55).toFixed(2) +
        ";-webkit-animation-duration:" + dur.toFixed(1) + "s;animation-duration:" + dur.toFixed(1) + "s;-webkit-animation-delay:" + delay.toFixed(1) + "s;animation-delay:" + delay.toFixed(1) + 's">' +
        '<div class="lssway" style="-webkit-animation-duration:' + sway.toFixed(1) + "s;animation-duration:" + sway.toFixed(1) + 's"><div class="lsglow"></div>' + lanternSvg() + "</div></div>";
    }
    h += '<div class="lsclock"><b></b><span></span></div><div class="lsbrand">Laterna</div>';
    el.innerHTML = h;
    root.appendChild(el);
  }
  function tickClock() {
    if (!el) return;
    var d = new Date(), m = d.getMinutes();
    el.querySelector(".lsclock b").textContent = d.getHours() + ":" + (m < 10 ? "0" : "") + m;
    el.querySelector(".lsclock span").textContent = DAYS[d.getDay()] + ", " + d.getDate() + ". " + MONTHS[d.getMonth()];
  }
  function show() {
    if (shown) return;
    if (!el) build();
    shown = true; shownAt = Date.now();
    tickClock(); clockTimer = setInterval(tickClock, 10000);
    el.style.display = "block";
    setTimeout(function () { if (shown && el) el.className = "lscreen on"; }, 30);
  }
  function hide() {
    if (!shown) return;
    shown = false; last = Date.now();
    clearInterval(clockTimer);
    if (el) { el.className = "lscreen"; var e = el; setTimeout(function () { if (!shown) e.style.display = "none"; }, 450); }
  }
  // any input: ends the screensaver (and is swallowed, so the key/click does nothing else) or just counts as activity
  function input(ev) {
    if (shown) {
      hide();
      if (ev && ev.type !== "mousemove" && ev.type !== "scroll") { try { ev.preventDefault(); ev.stopPropagation(); if (ev.stopImmediatePropagation) ev.stopImmediatePropagation(); } catch (x) {} }
      return;
    }
    last = Date.now();
  }
  var lastMove = 0;
  function move(ev) {  // mice jitter: only a real movement counts, and at most every second
    var now = Date.now(); if (shown && now - shownAt < 1500) return; if (now - lastMove < 1000) return; lastMove = now; input(ev);
  }
  function tick() {
    var busy = false;
    try { busy = cfg.busy ? cfg.busy() : false; } catch (e) {}
    if (busy) { last = Date.now(); return; }
    if (!shown && minutes > 0 && Date.now() - last >= minutes * 60000) show();
  }
  function refresh() {
    if (!cfg.fetchMinutes) return;
    cfg.fetchMinutes(function (m) { if (typeof m === "number") minutes = m; });
  }
  window.LaternaScreensaver = {
    init: function (c) {
      if (started) return; started = true; cfg = c || {};
      var opt = true;
      ["keydown", "mousedown", "touchstart", "wheel", "pointerdown"].forEach(function (t) { window.addEventListener(t, input, opt); });
      window.addEventListener("mousemove", move, true);
      window.addEventListener("scroll", function () { if (!shown) last = Date.now(); }, true);
      refresh(); setInterval(refresh, 10 * 60000);  // a changed setting reaches running devices within 10 minutes
      setInterval(tick, 5000);
    },
    setMinutes: function (m) { minutes = m; last = Date.now(); },
    setActive: function () { last = Date.now(); },
    refresh: refresh,
    show: function () { last = Date.now(); show(); },
    hide: hide,
    isShown: function () { return shown; }
  };
})();
