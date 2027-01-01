/* Laterna for Samsung TV (Tizen 2.3+). ES5 only: the 2015/2016 TV browsers know no arrow functions, no fetch, no Promise. */
/* ==== BEGIN screensaver.js – same file as app/web/static/screensaver.js, keep both identical ==== */
/* Laterna screensaver (user wish 2026-11-21, more pictures 2026-12-29): after N minutes without input (per household:
   GET /api/screensaver, 0 = off) one of these, always with the time - never while something plays:
     lanterns  glowing lanterns rise slowly through a night sky
     stars     a quiet starry sky with now and then a shooting star
     aurora    slowly waving green-violet veils of light over dark mountains
     walk      a night forest: gnomes walk along a path, each with a glowing lantern
     walkold   the first lantern walk: small figures with lanterns in front of a fir forest
     day       day and night: the sun rises and sets at the real time, at night the moon in its current phase
     campfire  gnomes sit around a campfire in the forest, lanterns stand beside them
     fireplace gnomes on cosy sofas by the fireplace, lanterns on the mantelpiece and the window sill
     posters   backgrounds of the library's films and series, slowly cross-fading, with the title
     random    one of them, picked anew every time it starts
   Plain ES5 on purpose: the same file runs in the browser and - pasted into the TV app - on older Samsung TVs.
   Config: LaternaScreensaver.init({fetchMinutes(cb), fetchArt(cb), busy(), root})
     fetchMinutes: cb({minutes, style}) (or cb(minutes)); fetchArt: cb([{title, sub, url}]) for "posters".
   preview(container, style): the same picture, scaled into a box (settings page) - returns {stop()}. */
(function () {
  if (window.LaternaScreensaver) return;
  var minutes = 0, style = "lanterns", last = Date.now(), shown = false, shownAt = 0, cur = null, cfg = {}, started = false;
  var STYLES = ["lanterns", "stars", "aurora", "walk", "walkold", "day", "campfire", "fireplace", "posters"];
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
  function anim(prop, v) { return "-webkit-animation-" + prop + ":" + v + ";animation-" + prop + ":" + v + ";"; }
  var CLOCK = '<div class="lsclock"><b></b><span></span></div><div class="lsbrand">Laterna</div>';

  function starsHtml(n, top, big) {
    var h = "", i;
    for (i = 0; i < n; i++) {
      var d = rnd(0, 6).toFixed(1);
      h += '<i class="lsstar' + (big && Math.random() < .18 ? " lsbig" : "") + '" style="left:' + rnd(0, 100).toFixed(1) + "%;top:" + rnd(0, top).toFixed(1) + "%;" +
        anim("delay", "-" + d + "s") + "opacity:" + rnd(.25, .9).toFixed(2) + '"></i>';
    }
    return h;
  }
  function sceneLanterns() {
    var h = '<svg width="0" height="0" style="position:absolute"><defs>' +
      '<linearGradient id="lsglass" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4f8cff"/><stop offset="1" stop-color="#7b3fe4"/></linearGradient>' +
      '<linearGradient id="lsmetal" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#c9c9d1"/><stop offset="1" stop-color="#8d8d97"/></linearGradient>' +
      "</defs></svg>" + starsHtml(46, 70, false);
    // lanterns: far ones small, dim and slow; near ones big and faster. Negative delays: the sky is full right away
    var n = 13, i;
    for (i = 0; i < n; i++) {
      var depth = i / (n - 1), size = Math.round(54 + depth * 150), dur = (78 - depth * 38) * rnd(.85, 1.15);
      var delay = -rnd(0, dur), sway = rnd(5, 9), left = (i * 61 % 100) * .92 + rnd(0, 6);
      h += '<div class="lslan" style="left:' + left.toFixed(1) + "%;width:" + size + "px;height:" + size + "px;opacity:" + (.45 + depth * .55).toFixed(2) + ";" +
        anim("duration", dur.toFixed(1) + "s") + anim("delay", delay.toFixed(1) + "s") + '">' +
        '<div class="lssway" style="' + anim("duration", sway.toFixed(1) + "s") + '"><div class="lsglow"></div>' + lanternSvg() + "</div></div>";
    }
    return h + CLOCK;
  }
  function sceneStars() {
    var h = '<div class="lsmilky"></div>' + starsHtml(170, 100, true), i;
    for (i = 0; i < 4; i++)  // shooting stars: each one now and then, at different places and times
      h += '<i class="lsshoot" style="top:' + rnd(2, 40).toFixed(1) + "%;left:" + rnd(45, 105).toFixed(1) + "%;" +
        anim("duration", rnd(11, 19).toFixed(1) + "s") + anim("delay", rnd(1, 14).toFixed(1) + "s") + '"></i>';
    // mountains on the horizon (user wish 2026-12-29: night sky with mountains and shooting stars)
    h += '<svg class="lsmount" viewBox="0 0 1000 200" preserveAspectRatio="none" aria-hidden="true">' +
      '<path d="M0 200V110l90-55 70 40 110-85 90 70 60-30 120 80 80-45 110 60 90-50 80 40 100-35v100z" fill="#0b1024"/>' +
      '<path d="M0 200v-50l140-40 100 30 130-55 140 45 120-30 160 40 110-25 100 25v60z" fill="#04060f"/></svg>';
    return h + CLOCK;
  }
  function sceneAurora() {
    var h = starsHtml(70, 60, false), bands = ["a1", "a2", "a3", "a4"], i;
    for (i = 0; i < bands.length; i++)
      h += '<div class="lsaur ' + bands[i] + '" style="' + anim("duration", rnd(14, 24).toFixed(1) + "s") + anim("delay", "-" + rnd(0, 12).toFixed(1) + "s") + '"></div>';
    h += '<svg class="lsmount" viewBox="0 0 1000 200" preserveAspectRatio="none" aria-hidden="true">' +
      '<path d="M0 200V120l70-40 60 30 90-75 80 55 70-25 110 70 90-60 100 45 80-30 90 50 60-20 100 40v40z" fill="#060a14"/>' +
      '<path d="M0 200v-45l120-30 90 25 140-45 120 40 110-25 150 35 130-30 140 30v45z" fill="#02040a"/></svg>';
    return h + CLOCK;
  }
  // ---- lantern walk (user wish 2026-12-29): night sky with moon, a forest, and walkers with lanterns on a path
  // a row of trees as one silhouette (viewBox 1000 x 300): a mixed forest of firs and broad-leaved trees
  function circ(cx, cy, r) {
    return "M" + (cx - r).toFixed(0) + " " + cy.toFixed(0) + "a" + r.toFixed(0) + " " + r.toFixed(0) + " 0 1 0 " + (2 * r).toFixed(0) + " 0" +
      "a" + r.toFixed(0) + " " + r.toFixed(0) + " 0 1 0 " + (-2 * r).toFixed(0) + " 0z";
  }
  function treesPath(base, minH, maxH, minW, maxW) {
    var d = "M-20 300V" + base + "H1020V300z", x = -20;
    while (x < 1020) {
      var w = rnd(minW, maxW), h = rnd(minH, maxH), tip = x + w / 2;
      if (Math.random() < .45) {  // broad-leaved: trunk and a round, bushy crown of a few overlapping circles
        var r = w * rnd(.42, .58), cy = base - h + r;
        d += "M" + (tip - w * .06).toFixed(0) + " " + base + "V" + cy.toFixed(0) + "h" + (w * .12).toFixed(0) + "V" + base + "z";
        d += circ(tip, cy, r) + circ(tip - r * .55, cy + r * .45, r * .7) + circ(tip + r * .55, cy + r * .4, r * .72);
      } else {  // fir: three tiers
        d += "M" + x.toFixed(0) + " " + base + "L" + (tip - w * .18).toFixed(0) + " " + (base - h * .55).toFixed(0) + "L" + (tip - w * .32).toFixed(0) + " " + (base - h * .55).toFixed(0) +
          "L" + tip.toFixed(0) + " " + (base - h).toFixed(0) + "L" + (tip + w * .32).toFixed(0) + " " + (base - h * .55).toFixed(0) + "L" + (tip + w * .18).toFixed(0) + " " + (base - h * .55).toFixed(0) +
          "L" + (x + w).toFixed(0) + " " + base + "z";
      }
      x += w * rnd(.5, .9);
    }
    return d;
  }
  // the beard of a gnome (three-quarter view, face at 30/36): it starts at the sideburns under the cap and goes round
  // the mouth; every gnome gets one of four shapes and one of several colours, a moustache on top
  var BEARDS = [
    "M22.2 32.6q-.6 4 1.2 6.6q2.6 3 6.4 2.8q4.2-.2 8.2-3.4q1.2 7-1.4 12.6q-2.4 5.2-6 8.4q-4.4-3.4-7-9q-2.8-6.2-1.4-18z",  // long and pointed
    "M22.2 32.6q-.6 4 1.2 6.6q2.6 3 6.4 2.8q4.2-.2 8.2-3.4q1.6 5.4-.4 9.4q-1 2.4-3.2 2.6q-1.2 2-3.6 1.4q-1.8 1.6-3.8.2q-2.4.4-3.6-1.8q-2.4-.6-3-3.4q-1.4-5 .4-14.4z",  // round and bushy
    "M22.2 32.6q-.6 4 1.2 6.6q2.6 3 6.4 2.8q4.2-.2 8.2-3.4q.6 4.6-1.6 7q-2.6 2.8-6.4 2.6q-4-.2-6.2-3.2q-2.2-3.4-1.6-12.4z",  // short, trimmed
    "M22.2 32.6q-.6 4 1.2 6.6q2.6 3 6.4 2.8q4.2-.2 8.2-3.4q1.2 6-1 10.4l-1.6 5.4q-1.8-2.4-3.2-4.6q-1.4 2.6-3.2 4.8q-2.8-3.6-4.4-8q-2.4-6.6-2.4-14z"];  // forked
  var BEARD_COLORS = ["#ece8de", "#f4f2ee", "#d6d1c8", "#cdbfa9", "#ece8de", "#c4884f"];
  function beardSvg() {
    var c = BEARD_COLORS[Math.floor(Math.random() * BEARD_COLORS.length)];
    return '<path d="' + BEARDS[Math.floor(Math.random() * BEARDS.length)] + '" fill="' + c + '"/>' +
      '<path d="M29.4 40.6q2.6-2.6 5.6-1.2q2.8-1.8 4.8.6q-1 1.6-3.2 1.2q-1.4-.2-1.8-.8q-.6 1-2.2 1.2q-2 .2-3.2-1z" fill="' + c + '" stroke="rgba(0,0,0,.12)" stroke-width=".4"/>';
  }
  // a gnome (Heinzelmännchen): red pointed cap, white beard, blue coat, boots - a lantern on a stick lights him up
  var LSDEFS = '<linearGradient id="lsglass" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4f8cff"/><stop offset="1" stop-color="#7b3fe4"/></linearGradient>' +
    '<linearGradient id="lsmetal" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#c9c9d1"/><stop offset="1" stop-color="#8d8d97"/></linearGradient>';
  var LCBLUE = '<radialGradient id="lcblue"><stop offset="0" stop-color="#a9b8ff" stop-opacity=".6"/><stop offset=".4" stop-color="#7b6cf0" stop-opacity=".22"/><stop offset="1" stop-color="#6c5ce7" stop-opacity="0"/></radialGradient>';
  var LWBLUE = '<radialGradient id="lwglow"><stop offset="0" stop-color="#b4c2ff" stop-opacity=".75"/><stop offset=".4" stop-color="#7b6cf0" stop-opacity=".25"/><stop offset="1" stop-color="#6c5ce7" stop-opacity="0"/></radialGradient>';
  // a closed hand seen from the side: fist with finger creases and the thumb on top; (x, y) = its middle
  function hand(x, y, rot, dark) {
    var f = dark ? 'fill="' + dark + '"' : 'fill="url(#lgSkin)" stroke="#b98060" stroke-width=".35"';
    return '<g transform="translate(' + x + " " + y + ") rotate(" + (rot || 0) + ')"><path d="M-2.6-2q2.6-1.4 4.8-.2q1.6 1 1.4 2.8q-.2 1.8-2.1 2.4q-2.5.8-4.1-.6q-1.3-1.2-.7-2.7z" ' + f + "/>" +
      (dark ? "" : '<path d="M.6-1.5q.9.5 1.3 1.5M-.4-.5q.9.5 1.3 1.4M-1.2.7q.8.5 1.2 1.2" stroke="#c48d6d" stroke-width=".35" fill="none"/>') +
      '<ellipse cx="-1.3" cy="-1.9" rx="1.6" ry=".95" transform="rotate(-25 -1.3 -1.9)" ' + f + "/></g>";
  }
  // a sleeve from the shoulder over the elbow to the wrist, with a cuff; the hand is drawn by the caller
  function sleeve(pts, w, dark) {
    var n = pts.length, ax = pts[n - 2][0], ay = pts[n - 2][1], bx = pts[n - 1][0], by = pts[n - 1][1], d = "M" + pts.join("L");
    var cx = ax + (bx - ax) * .78, cy = ay + (by - ay) * .78;
    return '<path d="' + d + '" stroke="' + (dark || "#1c3a74") + '" stroke-width="' + (w + .8) + '" stroke-linecap="round" stroke-linejoin="round" fill="none"/>' +
      (dark ? "" : '<path d="' + d + '" stroke="#2f5aa8" stroke-width="' + w + '" stroke-linecap="round" stroke-linejoin="round" fill="none"/>' +
        '<path d="M' + cx + " " + cy + "L" + (bx + (ax - bx) * .04) + " " + (by + (ay - by) * .04) + '" stroke="#24478a" stroke-width="' + (w + .6) + '" stroke-linecap="round"/>');
  }
  // the Laterna lantern hanging from its bail: (hx, hy) = where the hand holds the ring, k = size; it swings a little
  function carried(hx, hy, k) {
    return '<g class="lwswing" style="-webkit-transform-origin:' + hx + "px " + hy + "px;transform-origin:" + hx + "px " + hy + 'px">' +
      '<g transform="translate(' + (hx - 32 * k) + " " + (hy - 6.2 * k) + ") scale(" + k + ')">' +  // no nested svg: that one would not follow a mirrored walker
      "<g class=\"lwlogo\">" + lanternSvg().replace(/^<svg[^>]*>/, "").replace(/<\/svg>$/, "") + "</g></g></g>";
  }
  function walkerSvg() {
    return '<svg viewBox="0 0 64 84" width="100%" height="100%" style="overflow:visible" aria-hidden="true">' +
      '<circle class="lwhalo" cx="50" cy="69" r="22" fill="url(#lwglow)"/>' +
      '<g class="lwleg lwa"><rect x="22" y="62" width="7" height="15" rx="3" fill="#2b3f73"/><path d="M19 74.0h7q6.5 0 7.6 5v1.5H19z" fill="#4a2c1a"/><rect x="18.5" y="80.5" width="15.6" height="1.7" rx=".8" fill="#1a0f08"/></g>' +
      '<g class="lwleg lwb"><rect x="31" y="62" width="7" height="15" rx="3" fill="#2b3f73"/><path d="M29 74.0h7q6.5 0 7.6 5v1.5H29z" fill="#6b4024"/><rect x="28.5" y="80.5" width="15.6" height="1.7" rx=".8" fill="#1a0f08"/><path d="M35 75.9q3.6.2 5.4 2.6" stroke="#a06a40" stroke-width=".8" fill="none"/></g>' +
      '<path d="M16 66q-1-18 14-22 15 4 14 22z" fill="url(#lgCoat)"/><path d="M16 66q-1-18 14-22q-8 6-9 22z" fill="#1a3466" opacity=".45"/>' +                       // coat
      '<rect x="16" y="58" width="28" height="4" fill="#3a2618"/><rect x="28" y="57.5" width="5" height="5" rx="1" fill="#d9b44a"/>' +  // belt
      headSvg() + sleeve([[38, 48], [43, 55], [49.4, 55.6]], 4.4) +   // arm bent forward at the elbow
      carried(50.4, 56, .42) + hand(50.4, 55.6, 15) + "</svg>";      // the hand closes round the ring of the lantern
  }
  // the moon as it is tonight: phase from the date (synodic month from a known new moon), from new moon (only a faint
  // disc) to full moon; lit from the right while waxing, from the left while waning
  function moonPhase(d) {
    var days = ((d || new Date()).getTime() - Date.UTC(2000, 0, 6, 18, 14)) / 86400000, p = (days / 29.530588853) % 1;
    return p < 0 ? p + 1 : p;  // 0 = new, .25 = first quarter, .5 = full, .75 = last quarter
  }
  function moonPath(p) {  // the lit part of the moon in a 100 x 100 box
    var lit = (1 - Math.cos(2 * Math.PI * p)) / 2, rx = Math.abs(Math.cos(2 * Math.PI * p)) * 50, waxing = p < .5;
    var outer = waxing ? "A50 50 0 0 1 50 100" : "A50 50 0 0 0 50 100";
    var term = (waxing ? (p < .25 ? 0 : 1) : (p > .75 ? 1 : 0));
    return lit > .995 ? "M0 50a50 50 0 1 0 100 0a50 50 0 1 0 -100 0z" : "M50 0" + outer + "A" + rx.toFixed(2) + " 50 0 0 " + term + " 50 0z";
  }
  function moonHtml() {
    var p = moonPhase(), lit = (1 - Math.cos(2 * Math.PI * p)) / 2, path = moonPath(p);
    return '<div class="lwmoon" style="box-shadow:0 0 4vmin rgba(244,241,230,' + (.55 * lit).toFixed(2) + "),0 0 14vmin rgba(160,170,255," + (.25 * lit).toFixed(2) + ')">' +
      '<svg viewBox="0 0 100 100" width="100%" height="100%" aria-hidden="true"><circle cx="50" cy="50" r="50" fill="#1c2238" opacity=".55"/>' +
      (lit > .01 ? '<path d="' + path + '" fill="#f4f1e6"/>' : "") + "</svg></div>";
  }
  function sceneWalk() {
    var h = '<svg width="0" height="0" style="position:absolute"><defs>' + LWBLUE + gnomeDefs() + LSDEFS + '</defs></svg>' +
      starsHtml(90, 40, true) + moonHtml() +
      // the forest close by: three rows of tall firs, the front row nearly reaching the clock
      '<svg class="lwforest" viewBox="0 0 1000 300" preserveAspectRatio="none" aria-hidden="true">' +
      '<path d="' + treesPath(170, 90, 160, 34, 64) + '" fill="#0d1530"/>' +
      '<path d="' + treesPath(215, 110, 200, 46, 84) + '" fill="#091024"/>' +
      '<path d="' + treesPath(255, 120, 230, 60, 110) + '" fill="#050915"/>' +
      // the forest floor: wide enough that every walker, near or far, has his feet on it
      '<path d="M0 300V246q250-14 500-4t500-6V300z" fill="#070b16"/><path d="M0 300V276q300-8 600-2t400-4V300z" fill="#0c1120"/></svg>';
    // gnomes: far ones smaller, higher up and slower; near ones big. Both directions, the path is never empty
    var n = 5, i;
    for (i = 0; i < n; i++) {
      var depth = i / (n - 1), size = Math.round(120 + depth * 150), dur = (90 - depth * 35) * rnd(.85, 1.15), left2right = i % 2 === 0;
      h += '<div class="lswalk ' + (left2right ? "lwr" : "lwl") + '" style="bottom:' + (9 - depth * 7.5).toFixed(1) + "%;width:" + Math.round(size * .76) + "px;height:" + size + "px;" +
        anim("duration", dur.toFixed(1) + "s") + anim("delay", "-" + rnd(0, dur).toFixed(1) + "s") + '"><i class="lwpool"></i><div class="lwbob">' + walkerSvg() + "</div></div>";
    }
    h += '<svg class="lwfront" viewBox="0 0 1000 300" preserveAspectRatio="none" aria-hidden="true">' +
      '<path d="M0 300V0l30 40h-14l46 60H30l60 80H35l75 120z" fill="#020309"/><path d="M1000 300V10l-35 45h16l-52 70h20l-62 85h24l-75 90z" fill="#020309"/></svg>';
    return h + CLOCK;
  }
  // ---- the first lantern walk (kept as its own choice): small dark figures with lanterns in front of a fir forest
  function treesFir(base, minH, maxH, minW, maxW) {
    var d = "M0 300V" + base, x = -20;
    while (x < 1020) {
      var w = rnd(minW, maxW), h = rnd(minH, maxH), tip = x + w / 2;
      d += "L" + x.toFixed(0) + " " + base + "L" + (tip - w * .18).toFixed(0) + " " + (base - h * .55).toFixed(0) + "L" + (tip - w * .32).toFixed(0) + " " + (base - h * .55).toFixed(0) +
        "L" + tip.toFixed(0) + " " + (base - h).toFixed(0) + "L" + (tip + w * .32).toFixed(0) + " " + (base - h * .55).toFixed(0) + "L" + (tip + w * .18).toFixed(0) + " " + (base - h * .55).toFixed(0) +
        "L" + (x + w).toFixed(0) + " " + base;
      x += w * rnd(.55, .95);
    }
    return d + "L1020 300z";
  }
  function figureSvg() {
    return '<svg viewBox="0 0 48 64" width="100%" height="100%" style="overflow:visible" aria-hidden="true">' +
      '<circle class="lwhalo" cx="31" cy="38" r="15" fill="url(#lwglow)"/>' +
      '<g fill="#04050b"><circle cx="17" cy="10" r="5.2"/><path d="M12 5.5q5-5 10 0l1 2h-12z"/>' +
      '<path d="M11 17q6-3 12 0l2.5 18h-17z"/>' +
      '<g class="lvleg lwa"><rect x="12.5" y="33" width="4" height="19" rx="1.8"/></g><g class="lvleg lwb"><rect x="18" y="33" width="4" height="19" rx="1.8"/></g></g>' +
      sleeve([[21, 19], [24.5, 25], [29.6, 27.4]], 3, "#04050b") + carried(30.4, 27.8, .3) + hand(30.4, 27.6, 15, "#04050b") + "</svg>";
  }
  function sceneWalkOld() {
    var h = '<svg width="0" height="0" style="position:absolute"><defs>' + LWBLUE + LSDEFS + '</defs></svg>' +
      starsHtml(110, 55, true) + moonHtml() +
      '<svg class="lvforest" viewBox="0 0 1000 300" preserveAspectRatio="none" aria-hidden="true">' +
      '<path d="' + treesFir(210, 60, 150, 26, 52) + '" fill="#0c1326"/>' +
      '<path d="' + treesFir(250, 50, 120, 30, 60) + '" fill="#070b18"/>' +
      '<path d="M0 300V236q250-20 500-6t500-8V300z" fill="#04060d"/></svg>';
    var n = 6, i;
    for (i = 0; i < n; i++) {
      var depth = i / (n - 1), size = Math.round(70 + depth * 90), dur = (95 - depth * 40) * rnd(.85, 1.15), left2right = i % 2 === 0;
      h += '<div class="lswalk ' + (left2right ? "lwr" : "lwl") + '" style="bottom:' + (6.5 - depth * 5).toFixed(1) + "%;width:" + Math.round(size * .75) + "px;height:" + size + "px;" +
        anim("duration", dur.toFixed(1) + "s") + anim("delay", "-" + rnd(0, dur).toFixed(1) + "s") + '"><i class="lwpool"></i><div class="lwbob">' + figureSvg() + "</div></div>";
    }
    h += '<svg class="lvfront" viewBox="0 0 1000 300" preserveAspectRatio="none" aria-hidden="true">' +
      '<path d="M0 300V40l40 70h-20l55 80H40l60 90H0z" fill="#020309"/><path d="M1000 300V60l-45 75h22l-60 85h25l-70 80z" fill="#020309"/></svg>';
    return h + CLOCK;
  }
  // ---- day and night (user wish 2026-12-29): the sun rises and sets at the real time, the sky follows it;
  // at night the moon in its current phase. Without a location: Central Europe (48° N), the clock time of the device
  function sunInfo(d) {
    var R = Math.PI / 180, lat = 48 * R, y0 = new Date(d.getFullYear(), 0, 1), doy = Math.floor((d - y0) / 86400000) + 1;
    var decl = -23.44 * R * Math.cos(2 * Math.PI * (doy + 10) / 365), b = 2 * Math.PI * (doy - 81) / 364;
    var eot = 9.87 * Math.sin(2 * b) - 7.53 * Math.cos(b) - 1.5 * Math.sin(b);  // minutes
    var std = Math.max(y0.getTimezoneOffset(), new Date(d.getFullYear(), 6, 1).getTimezoneOffset());
    var noon = 12 + (d.getTimezoneOffset() < std ? 1 : 0) - eot / 60, t = d.getHours() + d.getMinutes() / 60 + d.getSeconds() / 3600;
    var alt = Math.asin(Math.sin(lat) * Math.sin(decl) + Math.cos(lat) * Math.cos(decl) * Math.cos(15 * R * (t - noon))) / R;
    var c = (Math.sin(-.833 * R) - Math.sin(lat) * Math.sin(decl)) / (Math.cos(lat) * Math.cos(decl)), h0 = Math.acos(Math.max(-1, Math.min(1, c))) / R / 15;
    return {alt: alt, max: 90 - 48 + decl / R, rise: noon - h0, set: noon + h0, t: t};
  }
  var SKY = [  // sun altitude -> sky colours top, middle, bottom
    [-90, [2, 3, 10], [7, 11, 34], [16, 21, 58]], [-18, [2, 3, 10], [7, 11, 34], [16, 21, 58]], [-10, [6, 10, 38], [20, 32, 79], [43, 47, 106]],
    [-4, [26, 36, 86], [106, 74, 138], [224, 122, 95]], [0, [58, 90, 160], [201, 122, 138], [255, 178, 107]], [6, [79, 134, 208], [143, 184, 232], [255, 217, 160]],
    [15, [61, 127, 214], [127, 180, 236], [207, 230, 250]], [90, [47, 116, 208], [111, 176, 240], [196, 226, 251]]];
  function mix(a, b, f) { return "rgb(" + Math.round(a[0] + (b[0] - a[0]) * f) + "," + Math.round(a[1] + (b[1] - a[1]) * f) + "," + Math.round(a[2] + (b[2] - a[2]) * f) + ")"; }
  function clamp(v) { return v < 0 ? 0 : v > 1 ? 1 : v; }
  function dayUpdate(el) {
    var s = sunInfo(new Date()), i = 1, q = function (c) { return el.querySelector(c); };
    while (i < SKY.length - 1 && SKY[i][0] < s.alt) i++;
    var a = SKY[i - 1], b = SKY[i], f = clamp((s.alt - a[0]) / (b[0] - a[0]));
    var g = mix(a[1], b[1], f) + " 0%," + mix(a[2], b[2], f) + " 55%," + mix(a[3], b[3], f) + " 100%";
    q(".ldsky").style.background = "linear-gradient(180deg," + g + ")";
    if (q(".ldsky").style.background.indexOf("gradient") < 0) q(".ldsky").style.background = "-webkit-linear-gradient(top," + g + ")";
    var light = clamp((s.alt + 8) / 16), dark = clamp((-s.alt - 3) / 8), warm = clamp(1 - Math.abs(s.alt - 1) / 7);
    q(".ldstars").style.opacity = dark.toFixed(2);
    // the sun on its arc from sunrise (left) to sunset (right); just below the horizon it sinks behind the hills
    var fr = (s.t - s.rise) / (s.set - s.rise), sun = q(".ldsun");
    sun.style.display = s.alt > -3 ? "block" : "none";
    sun.style.left = (6 + 88 * Math.max(-.04, Math.min(1.04, fr))).toFixed(2) + "%";
    sun.style.top = (66 - 48 * Math.max(-.06, s.alt) / Math.max(10, s.max)).toFixed(2) + "%";
    sun.className = "ldsun" + (s.alt < 8 ? " low" : "");
    // the moon at night: its arc from sunset to sunrise
    var night = s.t >= s.set ? s.t - s.set : s.t + 24 - s.set, nl = 24 - (s.set - s.rise), mn = q(".lwmoon"), mf = night / nl;
    mn.style.opacity = dark.toFixed(2);
    mn.style.left = (8 + 80 * clamp(mf)).toFixed(2) + "%";
    mn.style.top = (40 - 30 * Math.sin(Math.PI * clamp(mf))).toFixed(2) + "%";
    q(".ldshade").setAttribute("opacity", (.8 * (1 - light)).toFixed(2));
    q(".ldwarm").setAttribute("opacity", (.3 * warm).toFixed(2));
    var cl = el.querySelectorAll(".ldwin"), k;
    for (k = 0; k < cl.length; k++) cl[k].setAttribute("opacity", clamp((2 - s.alt) / 6).toFixed(2));
    cl = el.querySelectorAll(".ldcloud");
    for (k = 0; k < cl.length; k++) cl[k].style.opacity = (.85 * light * light).toFixed(2);  // at night no grey blobs
    el.className = el.className.replace(/ ldbright/g, "") + (s.alt > 4 ? " ldbright" : "");
  }
  var dayIds = 0;
  function sceneDay() {
    // night shade and evening glow only on the land (hills and trees), clipped to its outline: not over the sky
    var cid = "ldclip" + (++dayIds), far = "M0 380V170q180-70 380-30t420-20 440 10 360-30V380z", trees = treesPath(300, 120, 220, 40, 80);
    var h = '<div class="ldsky"></div><div class="ldstars">' + starsHtml(120, 60, true) + "</div>" + moonHtml() + '<div class="ldsun"></div>', i;
    for (i = 0; i < 4; i++)
      h += '<div class="ldcloud" style="top:' + rnd(6, 34).toFixed(1) + "%;width:" + Math.round(rnd(16, 30)) + "vmin;" +
        anim("duration", rnd(140, 240).toFixed(0) + "s") + anim("delay", "-" + rnd(0, 200).toFixed(0) + "s") + '"></div>';
    h += '<svg class="ldland" viewBox="0 0 1600 380" preserveAspectRatio="xMidYMax slice" aria-hidden="true">' +
      '<defs><clipPath id="' + cid + '"><path d="' + far + '"/><path transform="translate(-40 100) scale(1.68 .5)" d="' + trees + '"/>' +
      '<path d="M1037 159L1180 68 1323 159z"/><rect x="1239" y="81" width="26" height="46"/></clipPath>' +
      '<linearGradient id="lsglass" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4f8cff"/><stop offset="1" stop-color="#7b3fe4"/></linearGradient>' +
      '<linearGradient id="lsmetal" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#c9c9d1"/><stop offset="1" stop-color="#8d8d97"/></linearGradient>' +
      '<radialGradient id="ldlamp"><stop offset="0" stop-color="#a9b8ff" stop-opacity=".7"/><stop offset=".4" stop-color="#7b6cf0" stop-opacity=".25"/><stop offset="1" stop-color="#6c5ce7" stop-opacity="0"/></radialGradient></defs>' +
      '<path d="' + far + '" fill="#6aa35c"/><path transform="translate(-40 100) scale(1.68 .5)" d="' + trees + '" fill="#3f7a3c"/>' +
      '<path d="M0 380V240q260-50 560-10t560 0 480-20V380z" fill="#4d8b45"/>' +
      // the cottage: walls, roof, chimney, door, a window that glows in the evening
      '<g transform="translate(1060 88) scale(1.6)"><rect x="0" y="40" width="150" height="80" fill="#d8c3a0"/><path d="M-14 44L75 -12 164 44z" fill="#9e3b2c"/>' +
      '<rect x="112" y="-4" width="16" height="28" fill="#6d5a4e"/><rect x="20" y="70" width="28" height="50" fill="#6b4428"/>' +
      '<rect x="80" y="62" width="44" height="32" fill="#2b3440"/><rect class="ldwin" x="80" y="62" width="44" height="32" fill="#ffcf6a" opacity="0"/>' +
      '<path d="M102 62v32M80 78h44" stroke="#6b4428" stroke-width="3"/><circle cx="43" cy="96" r="1.6" fill="#d9b44a"/>' +
      '<path d="M49 64h12v2" fill="none" stroke="#2a2a33" stroke-width="1.6"/></g>' +  // door knob, the hook for the lantern
      '<path d="M0 380V300q300-40 700-10t900-10V380z" fill="#3b7535"/>' +
      '<g clip-path="url(#' + cid + ')"><rect class="ldshade" x="0" y="0" width="1600" height="380" fill="#030616" opacity="0"/>' +
      '<rect class="ldwarm" x="0" y="0" width="1600" height="380" fill="#ff8a3d" opacity="0"/></g>' +
      '<rect class="ldwin" x="1188" y="187" width="70" height="51" fill="#ffcf6a" opacity="0" style="filter:blur(2px)"/>' +
      // the Laterna lantern hangs by the door: its light at night
      '<circle class="ldwin" cx="1156" cy="222" r="64" fill="url(#ldlamp)" opacity="0"/>' +
      '<svg x="1124" y="188" width="64" height="64" viewBox="0 0 64 64">' + lanternSvg().replace(/^<svg[^>]*>/, "").replace(/<\/svg>$/, "") + "</svg></svg>";
    return h + CLOCK;
  }

  // ---- campfire and fireplace (user wish 2026-12-29): gnomes sit by the fire, lanterns stand beside them
  // a lantern that stands (a candle in a metal frame, warm light); (x, y) = its base, hgt = its height
  function lanternStand(x, y, hgt) {  // the lanterns on mantelpiece and window sill: the Laterna lantern (the logo)
    return logoLantern(x, y, hgt * 1.05);
  }
  var FLAME = "M-42 0C-50-30-30-50-22-80C-18-60-10-55-8-70C-4-95 6-110 0-135C18-110 22-85 16-65C24-72 28-80 26-95C40-70 50-40 42 0z";
  function fire(x, y, k) {
    var h = '<g transform="translate(' + x + " " + y + ") scale(" + k + ')">' +
      '<rect x="-60" y="-14" width="120" height="16" rx="8" fill="#4a2a16" transform="rotate(12)"/><rect x="-60" y="-14" width="120" height="16" rx="8" fill="#5a3420" transform="rotate(-12)"/>' +
      '<g class="lfl lf1"><path d="' + FLAME + '" fill="#ff5a14"/></g>' +
      '<g transform="scale(.72)"><g class="lfl lf2"><path d="' + FLAME + '" fill="#ffa02e"/></g></g>' +
      '<g transform="scale(.42)"><g class="lfl lf3"><path d="' + FLAME + '" fill="#fff0b0"/></g></g>', i;
    for (i = 0; i < 7; i++)
      h += '<circle class="lspark" cx="' + rnd(-30, 30).toFixed(0) + '" cy="-40" r="' + rnd(1.5, 3).toFixed(1) + '" fill="#ffc060" style="' +
        anim("duration", rnd(2.2, 3.8).toFixed(1) + "s") + anim("delay", "-" + rnd(0, 3).toFixed(1) + "s") + '"/>';
    return h + "</g>";
  }
  function glowDefs(id) {
    return '<radialGradient id="' + id + '"><stop offset="0" stop-color="#ffd890" stop-opacity=".9"/><stop offset=".35" stop-color="#ffb347" stop-opacity=".3"/>' +
      '<stop offset="1" stop-color="#ff9a2e" stop-opacity="0"/></radialGradient>';
  }
  function log(x, y, w) {  // a log to sit on, seen from the side; (x, y) = middle of its top
    return '<rect x="' + (x - w / 2) + '" y="' + y + '" width="' + w + '" height="44" rx="22" fill="#4a2e1c"/>' +
      '<ellipse cx="' + (x + w / 2 - 20) + '" cy="' + (y + 22) + '" rx="18" ry="20" fill="#8a6440"/><ellipse cx="' + (x + w / 2 - 20) + '" cy="' + (y + 22) + '" rx="9" ry="10" fill="none" stroke="#5e4029" stroke-width="2"/>';
  }
  // gradients for the gnomes (skin, nose, cap, coat): every scene with gnomes puts these into its SVG
  function gnomeDefs() {
    return '<radialGradient id="lgSkin" cx=".42" cy=".38" r=".7"><stop offset="0" stop-color="#f6d6b8"/><stop offset=".7" stop-color="#e5b48f"/><stop offset="1" stop-color="#cf9572"/></radialGradient>' +
      '<radialGradient id="lgNose" cx=".38" cy=".32"><stop offset="0" stop-color="#f6c0a2"/><stop offset="1" stop-color="#c7805f"/></radialGradient>' +
      '<linearGradient id="lgCap" x1="0" y1="0" x2="1" y2=".3"><stop offset="0" stop-color="#e6493e"/><stop offset=".6" stop-color="#c4322c"/><stop offset="1" stop-color="#951f1a"/></linearGradient>' +
      '<linearGradient id="lgCoat" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#22457f"/><stop offset=".55" stop-color="#2f5aa8"/><stop offset="1" stop-color="#3d6cc0"/></linearGradient>';
  }
  // the head of a gnome (three-quarter view, the same for every figure): ear, shaded face, eyes with iris and lids,
  // bushy brows, beard with strands, round nose, pointed cap with folds
  function headSvg() {
    return '<ellipse cx="23.4" cy="37.2" rx="1.9" ry="2.8" fill="url(#lgSkin)"/><path d="M23 36q.9 1.2 0 2.4" stroke="#b87a5a" stroke-width=".45" fill="none"/>' +
      '<circle cx="30" cy="36" r="7.8" fill="url(#lgSkin)"/><circle cx="26.4" cy="38.8" r="1.7" fill="#ee8a80" opacity=".5"/><circle cx="33.6" cy="39" r="1.3" fill="#ee8a80" opacity=".5"/>' +
      '<ellipse cx="28.5" cy="35.3" rx="1.65" ry="1.85" fill="#fff"/><ellipse cx="33" cy="35.3" rx="1.45" ry="1.75" fill="#fff"/>' +
      '<circle cx="28.9" cy="35.5" r="1.05" fill="#3d5f96"/><circle cx="33.4" cy="35.5" r=".95" fill="#3d5f96"/><circle cx="28.9" cy="35.5" r=".5" fill="#111"/><circle cx="33.4" cy="35.5" r=".45" fill="#111"/>' +
      '<circle cx="29.2" cy="35.1" r=".28" fill="#fff"/><circle cx="33.7" cy="35.1" r=".26" fill="#fff"/>' +
      '<path d="M26.8 34.2q1.7-1.1 3.4 0M31.6 34.2q1.4-.9 2.9 0" stroke="#8a5a40" stroke-width=".45" fill="none"/>' +
      '<path d="M26.2 32.7q2-1.5 4.2-.3M31.3 32.3q1.8-1 3.8.5" stroke="#f4f1ea" stroke-width="1.5" stroke-linecap="round" fill="none"/>' +
      beardSvg() +
      '<path d="M25.6 42.2q.8 3 2 5.4M29.6 43.2v4.8M33.4 42.8q-.3 3-1 5" stroke="rgba(0,0,0,.13)" stroke-width=".4" fill="none"/>' +
      '<circle cx="35.2" cy="37.6" r="2.4" fill="url(#lgNose)"/><circle cx="34.6" cy="36.9" r=".7" fill="#fff" opacity=".5"/>' +
      '<path d="M20 30Q22 8 35 0q4 3 2 7Q36 20 41 30z" fill="url(#lgCap)"/><path d="M27 27q3-11 8-22M23 28q1-8 4-13" stroke="#7d1712" stroke-width=".8" fill="none" opacity=".35"/>' +
      '<path d="M19 28.5h23q1 3-1 4H20q-2-1-1-4z" fill="#8e1f1a"/><path d="M20 29.4h21" stroke="#d24b42" stroke-width=".5" opacity=".6"/>';
  }
  var MUG = '<rect x="49" y="45" width="7" height="8" rx="1.2" fill="#b8562e"/><path d="M56 47q3 0 3 2.5T56 52" fill="none" stroke="#b8562e" stroke-width="1.4"/>';
  var COAT_SIT = '<path d="M14 68q-2-22 16-26 15 4 14 26z" fill="url(#lgCoat)"/><path d="M14 68q-2-22 16-26q-9 7-10 26z" fill="#1a3466" opacity=".45"/>' +
    '<rect x="14" y="58" width="30" height="4" fill="#3a2618"/><rect x="27" y="57.5" width="5" height="5" rx="1" fill="#d9b44a" stroke="#9c7a24" stroke-width=".5"/>';
  // a sitting gnome, facing right; (x, y) = his feet on the ground, hgt = his height; mirror = facing left.
  // prop: "mug" (drinks now and then), "book" (reads, turns the pages), "stick" (roasts a marshmallow, bends his arm and
  // eats it from the stick); act: the class that moves his arm; delay: so that not all of them move at the same time
  function gnomeSit(x, y, hgt, mirror, prop, act, delay) {
    var k = hgt / 86, d = delay ? anim("delay", delay) : "", arm;
    if (prop === "book")  // seen from the side: the open book held up in both hands in front of him
      arm = hand(45.2, 51, -40) + '<g class="lgread" style="' + d + '">' +
        '<path d="M44.6 37.6l9.6-1.4 1.6 1.2-9.6 1.4z" fill="#f4eedf"/><path d="M54.2 36.2l1.6 1.2.9 13.8-1.6-1.2z" fill="#e8dfc9"/>' +  // the pages on top and at the side
        '<path d="M44.6 37.6l9.6-1.4.9 14-9.6 1.4z" fill="#7a2e22"/><path d="M45.8 38.8v12.4" stroke="#5a1f17" stroke-width=".8"/>' +  // the cover with its spine
        '<rect x="47.6" y="41.4" width="4.6" height="3" fill="#d9b44a" transform="rotate(-8 50 43)"/>' +
        '<path class="lgpage" style="' + d + '" d="M44.6 37.6l9.6-1.4" stroke="#fff" stroke-width=".9"/></g>' +
        sleeve([[36, 47], [40.5, 55.5], [46.2, 52]], 4.6) + hand(47.4, 51.2, -30);
    else if (prop === "stick")  // upper arm, forearm (bends at the elbow) and the stick: the marshmallow comes to his mouth
      arm = '<g class="lgroast" style="' + d + '">' + sleeve([[36, 47], [42, 57]], 5) +
        '<g class="lgfore" style="' + d + '">' + sleeve([[42, 57], [52.9, 57]], 4.6) +
        '<g class="lgroasts" style="' + d + '"><path d="M51.5 55.9L71.4 63.2" stroke="#6b4a2e" stroke-width="1.2" stroke-linecap="round"/>' +
        '<ellipse class="lgmallow" style="' + d + '" cx="72.0" cy="63.4" rx="2.5" ry="2.1" transform="rotate(20 72.0 63.4)" fill="#fbf6ec"/></g>' +
        hand(54.5, 57, 20) + "</g></g>";
    else  // drinking: the forearm comes up to the mug, the hand round it
      arm = '<g class="' + (act || "") + '" style="' + d + '">' + sleeve([[36, 47], [41, 56], [48.2, 53.6]], 4.6) +
        (prop === "mug" ? MUG : "") + hand(50, 52.4, -20) + "</g>";
    return '<g transform="translate(' + x + " " + y + ") scale(" + (mirror ? -k : k) + " " + k + ')"><g class="lgbreath" transform="translate(-30 -86)">' +
      '<path d="M18 61h25q4 0 4 5v13h-8V69H20z" fill="#22335f"/><path d="M37 77.5h7q6.5 0 7.6 5v1.5H37z" fill="#4a2c1a"/><rect x="36.5" y="84" width="15.6" height="1.7" rx=".8" fill="#1a0f08"/>' +  // far leg, boot
      '<path d="M22 62h26q4 0 4 5v13h-8V70H24z" fill="#2b3f73"/><path d="M42 78.5h7q6.5 0 7.6 5v1.5H42z" fill="#6b4024"/><rect x="41.5" y="85" width="15.6" height="1.7" rx=".8" fill="#1a0f08"/><path d="M48 80.4q3.6.2 5.4 2.6" stroke="#a06a40" stroke-width=".8" fill="none"/>' +
      COAT_SIT + headSvg() + arm + "</g></g>";
  }
  // a standing gnome, facing right; (x, y) = his feet; arms: "stretch" (both up), "walk" (legs stepping), "mug" (walks with a mug)
  function gnomeStand(x, y, hgt, mirror, arms) {
    var k = hgt / 81, walk = arms !== "stretch";
    return '<g transform="translate(' + x + " " + y + ") scale(" + (mirror ? -k : k) + " " + k + ')"><g transform="translate(-30 -81)">' +
      '<g class="' + (walk ? "lwleg lwa" : "") + '"><rect x="22" y="62" width="7" height="15" rx="3" fill="#22335f"/><path d="M19 74.0h7q6.5 0 7.6 5v1.5H19z" fill="#4a2c1a"/><rect x="18.5" y="80.5" width="15.6" height="1.7" rx=".8" fill="#1a0f08"/></g>' +
      '<g class="' + (walk ? "lwleg lwb" : "") + '"><rect x="31" y="62" width="7" height="15" rx="3" fill="#2b3f73"/><path d="M29 74.0h7q6.5 0 7.6 5v1.5H29z" fill="#6b4024"/><rect x="28.5" y="80.5" width="15.6" height="1.7" rx=".8" fill="#1a0f08"/><path d="M35 75.9q3.6.2 5.4 2.6" stroke="#a06a40" stroke-width=".8" fill="none"/></g>' +
      '<path d="M16 66q-1-18 14-22 15 4 14 22z" fill="url(#lgCoat)"/><path d="M16 66q-1-18 14-22q-8 6-9 22z" fill="#1a3466" opacity=".45"/>' +
      '<rect x="16" y="58" width="28" height="4" fill="#3a2618"/><rect x="28" y="57.5" width="5" height="5" rx="1" fill="#d9b44a" stroke="#9c7a24" stroke-width=".5"/>' +
      headSvg() +
      (arms === "stretch" ? '<g class="lgstretch">' + sleeve([[26, 48], [23.6, 37], [25, 28]], 4.2) + hand(25, 26.4, -80) +
          sleeve([[34, 48], [37.6, 37.6], [38.4, 28.4]], 4.2) + hand(38.6, 26.8, -100) + "</g>"
        : arms === "mug" ? sleeve([[34, 48], [37, 55.5], [43.6, 53.4]], 4.2) + '<rect x="44" y="45.5" width="6.5" height="7.5" rx="1.2" fill="#b8562e"/>' + hand(45.4, 52.4, -20)
        : '<g class="lwarm">' + sleeve([[33, 48], [35, 55], [35.6, 60.4]], 4.2) + hand(35.6, 62, 80) + "</g>") + "</g></g>";
  }
  // a lantern in the Laterna style (the logo), standing on the ground with its blue-violet light; (x, y) = its base
  function logoLantern(x, y, hgt) {
    var k = hgt / 50;
    return '<g transform="translate(' + x + " " + y + ") scale(" + k + ')"><circle class="lwhalo" cx="0" cy="-22" r="40" fill="url(#lcblue)"/>' +
      '<svg x="-32" y="-50" width="64" height="64" viewBox="0 0 64 64">' + lanternSvg().replace(/^<svg[^>]*>/, "").replace(/<\/svg>$/, "") + "</svg></g>";
  }
  // a tent of canvas with an open door and warm light inside; (x, base) = middle of its foot
  function tent(x, base, w, h, col, dark) {
    var l = x - w / 2, r = x + w / 2, top = base - h;
    return '<path d="M' + l + " " + base + "L" + x + " " + top + "L" + r + " " + base + 'z" fill="' + col + '"/>' +
      '<path d="M' + x + " " + top + "L" + r + " " + base + "H" + (x + w * .12) + 'z" fill="' + dark + '" opacity=".55"/>' +
      '<path d="M' + (x - w * .16) + " " + base + "L" + x + " " + (base - h * .62) + "L" + (x + w * .16) + " " + base + 'z" fill="#120c08"/>' +
      '<ellipse cx="' + x + '" cy="' + (base - 8) + '" rx="' + (w * .1) + '" ry="12" fill="#ffb34d" opacity=".35"/>' +
      '<path d="M' + x + " " + (base - h * .62) + "L" + (x - w * .16) + " " + base + "L" + (x - w * .27) + " " + base + 'z" fill="' + dark + '"/>' +
      '<path d="M' + l + " " + base + "L" + (x - w * .72) + " " + (base + 8) + "M" + r + " " + base + "L" + (x + w * .72) + " " + (base + 8) + '" stroke="#6a5a3e" stroke-width="1.5"/>' +
      '<path d="M' + x + " " + top + 'v-12" stroke="#4a3420" stroke-width="3"/>';
  }
  function sceneCampfire() {
    var h = starsHtml(110, 45, true) + moonHtml() +
      '<svg class="lcscene" viewBox="0 0 1600 900" preserveAspectRatio="xMidYMax slice" aria-hidden="true"><defs>' + glowDefs("lcglow") + gnomeDefs() +
      '<radialGradient id="lcground"><stop offset="0" stop-color="#ff9a3c" stop-opacity=".55"/><stop offset="1" stop-color="#ff7a1c" stop-opacity="0"/></radialGradient>' +
      '<radialGradient id="lcblue"><stop offset="0" stop-color="#a9b8ff" stop-opacity=".6"/><stop offset=".4" stop-color="#7b6cf0" stop-opacity=".22"/><stop offset="1" stop-color="#6c5ce7" stop-opacity="0"/></radialGradient>' +
      '<linearGradient id="lsglass" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4f8cff"/><stop offset="1" stop-color="#7b3fe4"/></linearGradient>' +
      '<linearGradient id="lsmetal" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#c9c9d1"/><stop offset="1" stop-color="#8d8d97"/></linearGradient></defs>' +
      '<svg x="-40" y="360" width="1680" height="330" viewBox="0 0 1000 300" preserveAspectRatio="none"><path d="' + treesPath(300, 140, 260, 40, 80) + '" fill="#0a1226"/></svg>' +
      '<svg x="-40" y="420" width="1680" height="300" viewBox="0 0 1000 300" preserveAspectRatio="none"><path d="' + treesPath(300, 120, 240, 60, 110) + '" fill="#060b18"/></svg>' +
      '<path d="M0 900V690q400-30 800-20t800 15V900z" fill="#0d1110"/>' +
      // the tents in the background; out of the right one a gnome comes now and then, sits by the fire and goes back
      tent(300, 702, 250, 170, "#6e604a", "#3e3424") + tent(1340, 706, 210, 145, "#4c5638", "#2c331f") + logoLantern(420, 712, 52) +
      '<ellipse class="lcpool" cx="800" cy="790" rx="560" ry="150" fill="url(#lcground)"/>' +
      log(1110, 700, 150) +
      '<g class="lgtsit">' + gnomeSit(1100, 744, 140, true, "mug", "lgdrink", "-3s") + "</g>" +
      '<g transform="translate(1100 744)"><g class="lgtout">' + gnomeStand(0, 0, 150, true, "walk") + '</g><g class="lgtback">' + gnomeStand(0, 0, 150, false, "walk") + "</g></g>" +
      // close to the fire: one drinks, one roasts marshmallows
      log(630, 752, 150) + log(970, 752, 150) +
      gnomeSit(650, 796, 190, false, "mug", "lgdrink", "-" + rnd(0, 9).toFixed(1) + "s") + gnomeSit(950, 796, 190, true, "stick", "", "-" + rnd(0, 12).toFixed(1) + "s") +
      '<g fill="#3a3a3a"><ellipse cx="730" cy="812" rx="22" ry="13"/><ellipse cx="775" cy="822" rx="22" ry="12"/><ellipse cx="825" cy="822" rx="22" ry="12"/><ellipse cx="870" cy="812" rx="22" ry="13"/></g>' +
      fire(800, 806, 1.35) +
      logoLantern(470, 824, 84) + logoLantern(1175, 824, 84) +
      '<rect class="lcflick" x="0" y="0" width="1600" height="900" fill="#ff8a30" opacity=".05"/></svg>';
    return h + CLOCK;
  }
  // a gnome-sized armchair seen from the side, back on the left (the gnome in it looks right); (x, y) = back foot on the
  // floor. The gnome sits on the cushion with his back at the backrest, shins hanging down in front, feet on the floor
  function armchair(x, y, mirror) {
    return '<g transform="translate(' + x + " " + y + ") scale(" + (mirror ? -1.3 : 1.3) + ' 1.3)">' +
      '<rect x="6" y="-12" width="8" height="12" fill="#2a160c"/><rect x="90" y="-12" width="8" height="12" fill="#2a160c"/>' +
      '<rect x="14" y="-76" width="92" height="40" rx="13" fill="#5e2424"/>' +  // the far armrest
      '<rect x="0" y="-40" width="106" height="30" rx="8" fill="#6e2a2a"/><rect x="22" y="-52" width="86" height="16" rx="8" fill="#8a3838"/>' +
      '<rect x="0" y="-142" width="36" height="132" rx="16" fill="#7a3030"/><rect x="6" y="-134" width="6" height="110" rx="3" fill="#8a3838" opacity=".5"/></g>';
  }
  function sideTable(x, y) {  // a small round table with a jug and a mug
    return '<rect x="' + (x - 5) + '" y="' + (y - 100) + '" width="10" height="96" fill="#4a2a16"/><ellipse cx="' + x + '" cy="' + (y - 3) + '" rx="28" ry="6" fill="#3a2010"/>' +
      '<ellipse cx="' + x + '" cy="' + (y - 102) + '" rx="46" ry="9" fill="#6b4428"/>' +
      '<path d="M' + (x - 26) + " " + (y - 106) + 'q-4-26 4-34h16q8 8 4 34z" fill="#3e6d9c"/><path d="M' + (x - 8) + " " + (y - 134) + 'q10 4 6 16" fill="none" stroke="#3e6d9c" stroke-width="3"/>' +
      '<rect x="' + (x + 12) + '" y="' + (y - 124) + '" width="16" height="18" rx="3" fill="#b8562e"/>';
  }
  function fireScreen() {  // a wrought-iron fire screen in front of the fireplace opening
    var h = '<g stroke="#15100c" fill="none" opacity=".9"><path d="M660 682Q800 634 940 682" stroke-width="5"/><path d="M654 760H946" stroke-width="6"/><path d="M660 724H940" stroke-width="3"/>', x;
    for (x = 676; x < 940; x += 16) { var t = (x - 660) / 280; h += '<path d="M' + x + " " + (682 - 96 * t * (1 - t)).toFixed(1) + 'V760" stroke-width="2.6"/>'; }
    return h + '<path d="M660 682V760M940 682V760" stroke-width="5"/></g><g fill="#15100c"><circle cx="662" cy="764" r="6"/><circle cx="938" cy="764" r="6"/><circle cx="800" cy="650" r="6"/></g>';
  }
  function sceneFireplace() {
    var snow = [10, 11, 0, 1, 2].indexOf(new Date().getMonth()) >= 0, h = "", i, p = moonPhase(), stars = "";
    for (i = 0; i < 26; i++) stars += '<circle cx="' + rnd(1255, 1495).toFixed(0) + '" cy="' + rnd(235, 520).toFixed(0) + '" r="' + rnd(.8, 2).toFixed(1) + '" fill="#fff" opacity="' + rnd(.3, .9).toFixed(2) + '"/>';
    var lit = (1 - Math.cos(2 * Math.PI * p)) / 2;
    h += '<svg class="lcscene" viewBox="0 0 1600 900" preserveAspectRatio="xMidYMax slice" aria-hidden="true"><defs>' + glowDefs("lfglow") + LCBLUE + LSDEFS +
      gnomeDefs() + '<radialGradient id="lfroom" cx=".5" cy=".75" r=".7"><stop offset="0" stop-color="#ff9a3c" stop-opacity=".4"/><stop offset="1" stop-color="#ff7a1c" stop-opacity="0"/></radialGradient>' +
      '<linearGradient id="lfwin" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#04061a"/><stop offset="1" stop-color="#1a2050"/></linearGradient>' +
      '<linearGradient id="lsglass" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4f8cff"/><stop offset="1" stop-color="#7b3fe4"/></linearGradient>' +
      '<linearGradient id="lsmetal" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#c9c9d1"/><stop offset="1" stop-color="#8d8d97"/></linearGradient>' +
      '<clipPath id="lfclip"><rect x="1250" y="230" width="250" height="300"/></clipPath></defs>' +
      '<rect width="1600" height="900" fill="#2e1c14"/>';
    for (i = 0; i < 1600; i += 80) h += '<rect x="' + i + '" y="0" width="40" height="760" fill="#3a2419" opacity=".5"/>';
    h += '<rect x="0" y="740" width="1600" height="20" fill="#1e120b"/><rect x="0" y="760" width="1600" height="140" fill="#3a2414"/>';
    for (i = 0; i < 1600; i += 160) h += '<path d="M' + i + ' 760V900" stroke="#2a1a0e" stroke-width="3"/>';
    // the window with the night outside (moon in its current phase, snow in winter), lanterns on the window sill
    h += '<g transform="translate(0 -60)"><g clip-path="url(#lfclip)"><rect x="1250" y="230" width="250" height="300" fill="url(#lfwin)"/>' + stars +
      '<circle cx="1440" cy="290" r="24" fill="#1c2238"/>' + (lit > .01 ? '<g transform="translate(1416 266) scale(.48)"><path d="' + moonPath(p) + '" fill="#f4f1e6"/></g>' : "") +
      '<path d="M1250 530V470q60-30 125-10t125-5V530z" fill="#dfe6f2" opacity="' + (snow ? ".9" : "0") + '"/>';
    if (snow) for (i = 0; i < 24; i++)
      h += '<circle class="lsnow" cx="' + rnd(1250, 1500).toFixed(0) + '" cy="200" r="' + rnd(1.5, 3).toFixed(1) + '" fill="#fff" style="' +
        anim("duration", rnd(6, 11).toFixed(1) + "s") + anim("delay", "-" + rnd(0, 11).toFixed(1) + "s") + '"/>';
    h += '</g><rect x="1240" y="220" width="270" height="320" fill="none" stroke="#5a3a24" stroke-width="20"/><path d="M1375 230v300M1250 380h250" stroke="#5a3a24" stroke-width="10"/>' +
      '<rect x="1222" y="536" width="306" height="22" rx="4" fill="#6b4428"/>' +
      lanternStand(1290, 538, 66, "lfglow") + lanternStand(1460, 538, 54, "lfglow") + "</g>" +
      // a picture with the Laterna lantern on the left wall
      '<rect x="190" y="250" width="170" height="210" fill="#5a3a24"/><rect x="206" y="266" width="138" height="178" fill="#141a36"/>' +
      '<svg x="215" y="290" width="120" height="130" viewBox="0 0 64 64">' + lanternSvg().replace(/^<svg[^>]*>/, "").replace(/<\/svg>$/, "") + "</svg>" +
      // the fireplace: stone surround, dark opening, the fire, the mantelpiece with lanterns
      '<rect x="560" y="470" width="480" height="290" fill="#7a685a"/>';
    for (i = 0; i < 6; i++) h += '<path d="M560 ' + (510 + i * 44) + 'H1040" stroke="#5e4f44" stroke-width="3"/>';
    h += '<path d="M640 760V600q0-50 160-50t160 50V760z" fill="#0d0705"/>' +
      '<ellipse cx="800" cy="740" rx="200" ry="70" fill="url(#lfroom)"/>' +
      '<rect x="688" y="724" width="224" height="24" rx="12" fill="#4a2a16"/><ellipse cx="898" cy="736" rx="11" ry="12" fill="#a87a4e"/><ellipse cx="898" cy="736" rx="5" ry="6" fill="none" stroke="#6e4a2c" stroke-width="2"/>' +
      '<rect x="700" y="740" width="200" height="24" rx="12" fill="#5a3420"/><ellipse cx="712" cy="752" rx="11" ry="12" fill="#b38552"/><ellipse cx="712" cy="752" rx="5" ry="6" fill="none" stroke="#6e4a2c" stroke-width="2"/>' +
      '<ellipse cx="800" cy="760" rx="120" ry="9" fill="#ff7a2a" opacity=".75"/>' + fire(800, 740, .95) + fireScreen() +
      '<rect x="520" y="446" width="560" height="30" rx="4" fill="#5a3420"/><rect x="540" y="476" width="520" height="8" fill="#3a2010"/>' +
      lanternStand(590, 448, 78, "lfglow") + lanternStand(690, 448, 58, "lfglow") + lanternStand(1005, 448, 78, "lfglow") +
      '<rect x="520" y="800" width="560" height="70" rx="35" fill="#5a1e1e" opacity=".85"/>' +
      armchair(150, 800, false) + gnomeSit(240, 800, 247, false, "book") +
      armchair(1450, 800, true) + sideTable(1110, 800) +
      '<g class="lfsit1">' + gnomeSit(1360, 800, 247, true, "") + '</g><g class="lfsit2">' + gnomeSit(1360, 800, 247, true, "mug", "lgsip") + "</g>" +
      '<g transform="translate(1285 800)"><g class="lfgo">' + gnomeStand(0, 0, 225, true, "walk") + '</g><g class="lfback">' + gnomeStand(0, 0, 225, false, "mug") + "</g></g>" +
      '<rect width="1600" height="900" fill="url(#lfroom)"/><rect class="lcflick" width="1600" height="900" fill="#ff8a30" opacity=".05"/></svg>';
    return h + CLOCK;
  }
  function scenePosters() {
    return '<div class="lspic"></div><div class="lspic"></div><div class="lsshade"></div><div class="lscap"><b></b><span></span></div>' + CLOCK;
  }
  var SCENES = {lanterns: sceneLanterns, stars: sceneStars, aurora: sceneAurora, walk: sceneWalk, walkold: sceneWalkOld, day: sceneDay, campfire: sceneCampfire,
    fireplace: sceneFireplace, posters: scenePosters};

  function tickClock(inst) {
    if (!inst.el) return;
    var d = new Date(), m = d.getMinutes(), b = inst.el.querySelector(".lsclock b"), s = inst.el.querySelector(".lsclock span");
    if (b) b.textContent = d.getHours() + ":" + (m < 10 ? "0" : "") + m;
    if (s) s.textContent = DAYS[d.getDay()] + ", " + d.getDate() + ". " + MONTHS[d.getMonth()];
    if (inst.style === "day") dayUpdate(inst.el);
  }
  function setScene(inst, st) {
    inst.style = st;
    inst.el.className = inst.base + " ls-" + st;
    inst.el.innerHTML = SCENES[st]();
    tickClock(inst);
    if (st === "posters") startPosters(inst);
  }
  // pictures of the library: two layers take turns (fade + a slow zoom), the next picture is loaded before it shows
  function startPosters(inst) {
    if (!cfg.fetchArt) { setScene(inst, "lanterns"); return; }
    cfg.fetchArt(function (list) {
      if (!inst.el || inst.style !== "posters") return;
      if (!list || !list.length) { setScene(inst, "lanterns"); return; }  // nothing to show yet: the lanterns
      var pics = inst.el.querySelectorAll(".lspic"), i = 0, front = 1;
      function next() {
        var it = list[i++ % list.length], img = new Image();
        img.onload = function () {
          if (!inst.el) return;
          front = 1 - front;
          var p = pics[front], o = pics[1 - front];
          p.style.backgroundImage = "url('" + it.url.replace(/'/g, "%27") + "')";
          p.className = "lspic";
          setTimeout(function () { p.className = "lspic on"; o.className = "lspic out"; }, 30);
          inst.el.querySelector(".lscap b").textContent = it.title || "";
          inst.el.querySelector(".lscap span").textContent = it.sub || "";
        };
        img.onerror = function () { if (list.length > 1) next(); };
        img.src = it.url;
      }
      next();
      inst.timers.push(setInterval(next, 12000));
    });
  }
  function create(root, st, extra) {
    if (STYLES.indexOf(st) < 0) st = STYLES[Math.floor(Math.random() * STYLES.length)];  // random (or unknown)
    var inst = {el: document.createElement("div"), timers: [], base: "lscreen" + (extra ? " " + extra : ""), style: st};
    setScene(inst, st);
    root.appendChild(inst.el);
    inst.timers.push(setInterval(function () { tickClock(inst); }, 10000));
    return inst;
  }
  function destroy(inst) {
    var i;
    for (i = 0; i < inst.timers.length; i++) clearInterval(inst.timers[i]);
    if (inst.el && inst.el.parentNode) inst.el.parentNode.removeChild(inst.el);
    inst.el = null;
  }

  function show() {
    if (shown) return;
    shown = true; shownAt = Date.now();
    if (cur) destroy(cur);
    cur = create(cfg.root || document.body, style);
    cur.el.style.display = "block";
    var c = cur;
    setTimeout(function () { if (shown && c.el) c.el.className += " on"; }, 30);
  }
  function hide() {
    if (!shown) return;
    shown = false; last = Date.now();
    if (cur && cur.el) {
      var c = cur;
      c.el.className = c.el.className.replace(/ on\b/, "");
      setTimeout(function () { if (cur !== c || !shown) destroy(c); }, 450);
    }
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
    cfg.fetchMinutes(function (m) {
      if (typeof m === "number") minutes = m;
      else if (m && typeof m === "object") { if (typeof m.minutes === "number") minutes = m.minutes; if (m.style) style = m.style; }
    });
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
    setStyle: function (s) { style = s; },
    setActive: function () { last = Date.now(); },
    refresh: refresh,
    show: function (st) { last = Date.now(); if (st) style = st; show(); },
    hide: hide,
    isShown: function () { return shown; },
    // the full-screen picture scaled into a box: same look as on the TV, whatever the size of the box
    preview: function (box, st, fetchArt) {
      if (fetchArt && !cfg.fetchArt) cfg.fetchArt = fetchArt;
      var w = window.innerWidth || 1280, h = window.innerHeight || 720;
      box.style.position = "relative"; box.style.overflow = "hidden";
      box.style.height = Math.round(box.clientWidth * h / w) + "px";
      var inst = create(box, st, "lspreview on");
      inst.el.style.width = w + "px"; inst.el.style.height = h + "px";
      inst.el.style.webkitTransform = inst.el.style.transform = "scale(" + (box.clientWidth / w) + ")";
      return {style: inst.style, stop: function () { destroy(inst); }};
    }
  };
})();
/* ==== END screensaver.js ==== */
(function () {
  "use strict";
  // since 1.46 the installed shell loads this file from the server; if that came too late it also starts the
  // installed copy - whichever runs first wins, the other one stops here
  if (window.LATERNA_STARTED) return;
  window.LATERNA_STARTED = true;
  var SERVER = window.LATERNA_SERVER, VERSION = window.LATERNA_VERSION;
  var SHELL = window.LATERNA_SHELL && String(window.LATERNA_SHELL).indexOf("@@") < 0 ? String(window.LATERNA_SHELL) : "";
  var CODE = window.LATERNA_SOURCE === "server" ? String(window.LATERNA_CODE || "") : "";  // "" = the installed copy runs
  var K = {LEFT: 37, UP: 38, RIGHT: 39, DOWN: 40, OK: 13, BACK: 10009, ESC: 27, PLAY: 415, PAUSE: 19, PLAYPAUSE: 10252, STOP: 413, FF: 417, RW: 412,
           RED: 403, GREEN: 404, YELLOW: 405, BLUE: 406, CHUP: 427, CHDOWN: 428, EXIT: 10182, BACKSPACE: 8};
  var token = null, me = null, stack = [], screen = null, focused = null, sessionId = String(Date.now()) + Math.floor(Math.random() * 1e6);

  // ------------------------------------------------------------ helpers
  function $(id) { return document.getElementById(id); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]; }); }
  function store(k, v) { try { if (v === undefined) return localStorage.getItem("laterna." + k); if (v === null) localStorage.removeItem("laterna." + k); else localStorage.setItem("laterna." + k, v); } catch (e) { return null; } }
  function img(u) { return u ? (u.indexOf("http") === 0 ? u : SERVER + u) : ""; }
  function bg(u) { return u ? "background-image:url('" + img(u).replace(/'/g, "%27") + "')" : ""; }
  function fsk(cr) { return String(cr == null ? "" : cr).replace(/^(\d+(?:–\d+)?)(?: \((?:DE|AT)\))?$/, "FSK $1"); }  // "16", "16 (DE)", "12–16" -> "FSK …"; "TV-14 (US)" stays
  function fskOf(it) { return it.rating_range || it.content_rating; }  // shows: the span of their seasons, if they differ
  // "53–54" for a file holding two episodes, else the plain number
  function epNum(e) { var end = Number(e.episode_end); return end > e.episode_number ? e.episode_number + "–" + end : e.episode_number; }
  function dur(sec) { if (!sec) return ""; var m = Math.round(sec / 60); return m >= 60 ? Math.floor(m / 60) + " Std. " + (m % 60) + " Min." : m + " Min."; }
  function clock(sec) { sec = Math.max(0, Math.floor(sec || 0)); var h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60; return (h ? h + ":" + (m < 10 ? "0" : "") : "") + m + ":" + (s < 10 ? "0" : "") + s; }
  var toastTimer;
  function toast(t, ms) { var e = $("toast"); e.textContent = t; e.style.display = "block"; clearTimeout(toastTimer); toastTimer = setTimeout(function () { e.style.display = "none"; }, ms || 3000); }

  function api(method, path, body, cb, tok) {
    var x = new XMLHttpRequest();
    x.open(method, SERVER + "/api" + path, true);
    x.timeout = 20000;
    x.setRequestHeader("Content-Type", "application/json");
    if (tok || token) x.setRequestHeader("X-Laterna-Token", tok || token);
    x.onload = function () {
      var d = null; try { d = x.responseText ? JSON.parse(x.responseText) : null; } catch (e) {}
      if (x.status === 401 && tok) { MT = null; MTuid = null; return cb && cb("Bitte die PIN erneut eingeben", null); }
      if (x.status === 401 && path.indexOf("/tv/pair") !== 0) { store("token", null); token = null; return showPair(); }
      if (x.status >= 400) return cb && cb((d && d.detail) || ("Fehler " + x.status), null);
      if (cb) cb(null, d);
    };
    x.onerror = x.ontimeout = function () { if (cb) cb("Server nicht erreichbar (" + SERVER + ")", null); };
    x.send(body ? JSON.stringify(body) : null);
  }

  // scale the 1920x1080 layout to the real viewport (older TVs run web apps at 1280x720)
  function fit() {
    var s = Math.min(window.innerWidth / 1920, window.innerHeight / 1080) || 1;
    var r = $("root").style; r.webkitTransform = r.transform = "scale(" + s + ")";
  }
  window.addEventListener("resize", fit);

  // ------------------------------------------------------------ focus engine (spatial navigation with the arrow keys)
  // in the player, parts are hidden with visibility (title bar and rating buttons while jumping): those must not take the focus -
  // ↑ from the bar landed on the invisible "Super!" instead of "Abspann überspringen" (2026-12-20)
  function focusables() {
    var all = screen ? screen.querySelectorAll(".f") : [], out = [], inPlay = stack.length && stack[stack.length - 1].name === "play";
    for (var i = 0; i < all.length; i++) if ((all[i].offsetWidth || all[i].offsetHeight) && !(inPlay && window.getComputedStyle(all[i]).visibility === "hidden")) out.push(all[i]);
    return out;
  }
  // quiet: the focus only waits in the menu while a page loads (e.g. back from a film) - the menu stays folded;
  // it unfolds only when the user moves into it (user wish 2026-11-15)
  function setFocus(el, quiet) {
    if (!el) return;
    if (focused && focused !== el) focused.className = focused.className.replace(/\s*\bfocus\b/g, "");
    focused = el;
    if (!/\bfocus\b/.test(el.className)) el.className += " focus";
    document.body.className = inSide(el) && !quiet ? "menu-open" : "";  // the side menu unfolds while it has the focus
    if (el.tagName === "INPUT") { try { el.focus(); } catch (e) {} } else if (document.activeElement && document.activeElement.tagName === "INPUT") document.activeElement.blur();
    keepVisible(el);
    if (el.getAttribute("data-onfocus")) handlers[el.getAttribute("data-onfocus")](el);
  }
  function rect(el) { return el.getBoundingClientRect(); }
  function inSide(el) { for (var n = el; n && n !== screen; n = n.parentNode) if (/\bside\b/.test(n.className || "")) return true; return false; }
  function move(dir) {
    var list = focusables(); if (!focused || list.indexOf(focused) < 0) return setFocus(list[0]);
    // player: ↑ from the bar or the buttons below it goes straight to "… überspringen" / the "Als Nächstes" card when one is shown
    if (dir === "up" && P && $("pl") && $("pl").contains(focused)) {
      var fc = focused.getAttribute("data-c") || "", sk = $("pskip"), nc = $("pnext");
      var below = fc === "tl" || fc === "pp" || ($("pchips") && $("pchips").contains(focused));
      if (below && sk && sk.style.display !== "none") return setFocus(sk);
      if (below && nc && nc.style.display !== "none") { var nn = nc.querySelector('[data-c="nextnow"]'); if (nn) return setFocus(nn); }
    }
    var box = focused.parentNode;
    if (box && /\b(opts|nbtns|pbtn)\b/.test(box.className || "")) {
      var sib = box.querySelectorAll(".f"), idx = -1, vertical = /\bopts\b/.test(box.className), step = (dir === "down" || dir === "right") ? 1 : -1;
      for (var s = 0; s < sib.length; s++) if (sib[s] === focused) idx = s;
      if (idx >= 0 && (vertical ? (dir === "up" || dir === "down") : (dir === "left" || dir === "right")) && sib[idx + step]) return setFocus(sib[idx + step]);
    }
    // horizontal rows: left/right stay inside the row - at its end nothing happens (no jump to a card of the next row);
    // left at the first card falls through to the spatial search, so the side menu is still reachable
    var trk = focused.parentNode && /\btrack\b/.test(focused.parentNode.className) ? focused.parentNode : null;
    if (trk && (dir === "left" || dir === "right")) {
      var rs = trk.querySelectorAll(".f"), ri = -1;
      for (var r0 = 0; r0 < rs.length; r0++) if (rs[r0] === focused) ri = r0;
      var nx = rs[ri + (dir === "right" ? 1 : -1)];
      if (nx) return setFocus(nx);
      if (dir === "right") return;
    }
    var a = rect(focused), ax = a.left + a.width / 2, ay = a.top + a.height / 2, best = null, bestScore = 1e9, fromSide = inSide(focused);
    // search page: two areas - keyboard + genres on the left, names + results on the right. Up/down stay in their area
    // (↓ from the names goes to the results, not back to the digits); → from a key lands on what sits right next to it,
    // ← from the first column of results goes back to the key one came from (user wish 2026-12-27)
    var fromZone = searchZone(focused);
    // only at the right edge of the keyboard: a → b stays on the keyboard (fix 2026-12-27)
    var keyRight = false;
    if (dir === "right" && fromZone === "keys") for (var k0 = 0; k0 < list.length && !keyRight; k0++) {
      if (list[k0] === focused || searchZone(list[k0]) !== "keys") continue;
      var kr = rect(list[k0]); keyRight = kr.left >= a.right - 4 && kr.top < a.bottom && kr.bottom > a.top;
    }
    if (dir === "right" && fromZone === "keys" && !keyRight) {
      var side1 = null, s1 = 1e9;
      for (var j = 0; j < list.length; j++) {
        if (searchZone(list[j]) !== "res") continue;
        var c = rect(list[j]); if (c.bottom < 0 || c.top > 1080) continue;
        var over = c.top < a.bottom && c.bottom > a.top, sc = (over ? 0 : 1e5 + Math.abs(c.top + c.height / 2 - ay) * 10) + c.left;
        if (sc < s1) { s1 = sc; side1 = list[j]; }
      }
      if (side1) { lastKey = focused; return setFocus(side1); }
    }
    for (var i = 0; i < list.length; i++) {
      var el = list[i]; if (el === focused) continue;
      if ((dir === "up" || dir === "down") && inSide(el) !== fromSide) continue;  // rows end at the rail, the rail ends at the rows
      if ((dir === "up" || dir === "down") && fromZone && searchZone(el) !== fromZone) continue;
      var b = rect(el), bx = b.left + b.width / 2, by = b.top + b.height / 2, dx = bx - ax, dy = by - ay, main, cross;
      if (dir === "left") { if (b.right > a.left + 4 || dx >= 0) continue; main = -dx; cross = Math.abs(dy); }
      else if (dir === "right") { if (b.left < a.right - 4 || dx <= 0) continue; main = dx; cross = Math.abs(dy); }
      else if (dir === "up") { if (b.bottom > a.top + 4 || dy >= 0) continue; main = -dy; cross = Math.abs(dx); }
      else { if (b.top < a.bottom - 4 || dy <= 0) continue; main = dy; cross = Math.abs(dx); }
      // rows: prefer staying in the same row/column; vertical moves land on the nearest item of the next row
      var score = main + cross * (dir === "left" || dir === "right" ? 3 : 0.6);
      if (score < bestScore) { bestScore = score; best = el; }
    }
    // up/down into a row of cards (also from another row, e.g. the genre rows): always start at its FIRST card, the row
    // scrolled back to its beginning (user wish 2026-11-21) - not at the card that happens to sit above/below
    if (best && (dir === "up" || dir === "down") && best.parentNode && /\btrack\b/.test(best.parentNode.className) && best.parentNode !== trk) {
      var first = best.parentNode.querySelector(".f");
      if (first) best = first;
    }
    if (best && dir === "left" && fromZone === "res" && searchZone(best) === "keys" && lastKey && document.body.contains(lastKey)) best = lastKey;
    if (best) return setFocus(best);
    var sn = stack.length ? stack[stack.length - 1].name : "?", mk = sn + ":" + dir;
    if (!moveMiss[mk] && sn !== "play") { moveMiss[mk] = 1; dlog("Navigation " + dir + " auf " + sn + " ohne Ziel (von " + (focused.getAttribute("data-id") || "?") + ", " + list.length + " Elemente, " + Math.round(a.left) + "," + Math.round(a.top) + " " + Math.round(a.width) + "x" + Math.round(a.height) + ")"); }
  }
  var lastKey = null;
  function searchZone(el) {  // "keys" (keyboard, genres) / "res" (names, results) on the search page, "" elsewhere
    for (var n = el; n && n !== document.body; n = n.parentNode) {
      var cn = typeof n.className === "string" ? n.className : "";
      if (/\b(kb|sug)\b/.test(cn)) return "keys";
      if (/\bsres\b/.test(cn)) return "res";
    }
    return "";
  }
  function keepVisible(el) {
    // horizontal rows: shift the track so the card stays in view
    var track = el.parentNode && /\btrack\b/.test(el.parentNode.className) ? el.parentNode : null;
    if (track) {
      var row = track.parentNode, rw = row.offsetWidth, left = el.offsetLeft, cur = -parseInt(track.style.left || "0", 10);
      if (left - cur > rw - el.offsetWidth - 40) cur = left - rw + el.offsetWidth + 40;
      if (left < cur + 20) cur = Math.max(0, left - 20);
      track.style.left = (-cur) + "px";
    }
    // option lists (player menus): scroll the box so the focused entry stays visible
    var opts = el.parentNode && /\bopts\b/.test(el.parentNode.className) ? el.parentNode : null;
    if (opts && opts.scrollHeight > opts.clientHeight) {
      var ot = el.offsetTop, oh = el.offsetHeight, bh = opts.clientHeight;
      if (ot + oh > opts.scrollTop + bh) opts.scrollTop = ot + oh - bh; else if (ot < opts.scrollTop) opts.scrollTop = ot;
    }
    // vertical: move the page so the element sits in the visible area
    var page = screen && screen.querySelector(".page");
    if (page && page.contains(el)) {
      var top = 0, n = el; while (n && n !== page) { top += n.offsetTop; n = n.offsetParent; }
      var shift = -parseInt(page.style.top || "0", 10), h = 1080, eh = el.offsetHeight;
      if (top + eh <= h - 60) shift = 0;  // fits on the first screen: show the page from the very top (poster, title, description)
      else {
        if (top - shift + eh > h - 60) shift = top + eh - h + 120;
        if (top - shift < 60) shift = Math.max(0, top - 160);
      }
      page.style.top = (-shift) + "px";
    }
  }
  var handlers = {}, errLogged = {}, moveMiss = {};
  // profiles are managed with the rights of whoever runs the household: while another profile watches on this TV,
  // that person's PIN unlocks a separate session (MT) just for managing - the active profile stays as it is
  var MT = null, MTuid = null;
  function mapi(method, path, body, cb) { api(method, path, body, cb, MT); }
  function muid() { return MT ? MTuid : (me ? me.id : null); }
  function isOwner() { return !!(me && (me.is_admin || me.household_owner || me.household_admin)); }
  window.onerror = function (msg, src, line) {
    var k = String(msg).slice(0, 80); if (errLogged[k]) return; errLogged[k] = 1;
    dlog("JS-Fehler auf " + (stack.length ? stack[stack.length - 1].name : "?") + ": " + msg + " (" + String(src || "").split("/").pop() + ":" + line + ")");
  };

  // layout of the profile (Einstellungen › Layout & Design, same setting as in the browser): a class on #root, because
  // setFocus() rewrites the class of <body>. On the layout screen the option with the focus is shown instead.
  var SKINS = ["laterna", "netflix", "disney", "prime", "joyn"], LY = null;
  function skinOf(k) { for (var i = 0; i < SKINS.length; i++) if (SKINS[i] === k) return k; return "laterna"; }
  function applySkin(k) {
    var r = $("root"); if (!r) return;
    k = skinOf(k);
    r.className = "skin-" + k + (k !== "laterna" ? " streamskin" : "");
  }
  function render(name, html, init, opts) {
    clearInterval(heroTimer);
    if (name !== "layout") LY = null;  // left the layout screen (OK or Return): back to the saved layout
    // "Wer schaut gerade?", pairing and PIN look the same for everyone (shared screens), whatever the profile chose
    applySkin(/^(profiles|pair|pin|policy|exitask|updask|rldask)$/.test(name) ? "laterna" : LY ? LY.cur : PREFS.layout);
    screen = $("screen");
    screen.innerHTML = html;
    focused = null;
    var cur = stack[stack.length - 1];
    if (init) init();
    var want = null;
    try { want = opts && opts.focus ? screen.querySelector(opts.focus) : null; } catch (e) { dlog("Fokus-Selektor ungültig: " + opts.focus); }
    if (!want) want = findFocus(cur);
    setFocus(want || focusables()[0], true);
  }
  // the same title can sit in several rows (e.g. "Empfehlungen für dich" and "Action"): back on the page the focus returns
  // to the row it was opened from, not to the first copy of the title (user wish 2026-11-25)
  function rowOf(el) {
    var r = el.parentNode && /\btrack\b/.test(el.parentNode.className) ? el.parentNode.parentNode : null, h = r && r.previousSibling;
    while (h && h.nodeType !== 1) h = h.previousSibling;
    return h && h.tagName === "H2" ? h.textContent : null;
  }
  function findFocus(cur) {
    if (!cur || !cur.focusId || !screen) return null;
    var all = screen.querySelectorAll('[data-id="' + cur.focusId + '"]');
    if (cur.focusRow) for (var i = 0; i < all.length; i++) if (rowOf(all[i]) === cur.focusRow) return all[i];
    return all[0] || null;
  }
  function go(name, args) { if (stack.length && focused) { stack[stack.length - 1].focusId = focused.getAttribute("data-id"); stack[stack.length - 1].focusRow = rowOf(focused); } stack.push({name: name, args: args || {}}); screens[name](args || {}); }
  function replace(name, args) { stack.pop(); go(name, args); }
  function back() {
    if (stack.length <= 1) { go("exitask"); return; }  // never leave the app on Return alone - ask first
    stack.pop(); var s = stack[stack.length - 1]; screens[s.name](s.args);
  }
  function exitApp() { installPending("exit", reallyExit); }
  function reallyExit() { if (window.LaternaAndroid) return LaternaAndroid.exit(); try { tizen.application.getCurrentApplication().exit(); } catch (e) { window.close(); } }

  // ------------------------------------------------------------ side menu
  // inline SVG icons: the Samsung font has no emoji (it would show empty boxes)
  var MICON = {home: '<svg class="mico" viewBox="0 0 24 24"><g fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/></g></svg>', search: '<svg class="mico" viewBox="0 0 24 24"><g fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/></g></svg>', watchlist: '<svg class="mico" viewBox="0 0 24 24"><g fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3h12a1 1 0 0 1 1 1v17l-7-4-7 4V4a1 1 0 0 1 1-1z"/></g></svg>', info: '<svg class="mico" viewBox="0 0 24 24"><g fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 7.5v.5"/></g></svg>', profile: '<svg class="mico" viewBox="0 0 24 24"><g fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/></g></svg>', movie: '<svg class="mico" viewBox="0 0 24 24"><g fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M8 4l-1 5M14 4l-1 5"/></g></svg>', tv: '<svg class="mico" viewBox="0 0 24 24"><g fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="5" width="20" height="13" rx="2"/><path d="M8 21h8"/></g></svg>', music: '<svg class="mico" viewBox="0 0 24 24"><g fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="7" cy="18" r="3"/><circle cx="18" cy="16" r="3"/><path d="M10 18V5l11-2v11"/></g></svg>', photo: '<svg class="mico" viewBox="0 0 24 24"><g fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M3 17l5-4 4 3 3-2 6 5"/></g></svg>'};
  var LSVG = function (d) { return '<svg class="mico" viewBox="0 0 24 24">' + d + "</svg>"; };
  var LIBICON = {
    movie: LSVG('<rect x="3" y="3" width="18" height="18" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M7 3v18M17 3v18M3 7.5h4M3 12h4M3 16.5h4M17 7.5h4M17 12h4M17 16.5h4" stroke="currentColor" stroke-width="1.5"/>'),
    tv: LSVG('<rect x="2.5" y="4" width="19" height="13" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M8 20.5h8M12 17v3.5" stroke="currentColor" stroke-width="1.5"/>'),
    music: LSVG('<path d="M9 18V5.5l11-2V16" fill="none" stroke="currentColor" stroke-width="1.5"/><circle cx="6.5" cy="18" r="2.5" fill="none" stroke="currentColor" stroke-width="1.5"/><circle cx="17.5" cy="16" r="2.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M9 9l11-2" stroke="currentColor" stroke-width="1.5"/>'),
    photo: LSVG('<path d="M3 8h4l1.5-2.5h7L17 8h4v11H3z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><circle cx="12" cy="13.5" r="3.5" fill="none" stroke="currentColor" stroke-width="1.5"/>'),
    other: LSVG('<rect x="2.5" y="6" width="13" height="12" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M15.5 10.5l6-3.5v10l-6-3.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'),
    star: LSVG('<path d="M12 3l2.5 5.5 6 .5-4.5 4 1.4 5.9L12 15.8 6.6 18.9 8 13 3.5 9l6-.5z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'),
    heart: LSVG('<path d="M12 20s-7-4.3-9-8.3C1.3 8.3 3.4 5 6.6 5 8.8 5 10.5 6.6 12 8.6 13.5 6.6 15.2 5 17.4 5c3.2 0 5.3 3.3 3.6 6.7C19 15.7 12 20 12 20z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'),
    book: LSVG('<path d="M5 4h11a2 2 0 012 2v14H7a2 2 0 00-2 2z M18 18H7" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'),
    anime: LSVG('<path d="M12 3l1.6 4.8L18 9.5l-4.4 1.7L12 16l-1.6-4.8L6 9.5l4.4-1.7z M18.5 14l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/>'),
    game: LSVG('<path d="M8 10v4M6 12h4M15 11h.01M18 13h.01M7 7h10a4 4 0 014 4l.5 4a2.5 2.5 0 01-4.6 1.5L15 15H9l-1.9 2.5A2.5 2.5 0 012.5 16L3 11a4 4 0 014-4z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'),
    globe: LSVG('<circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M3 12h18M12 3c2.8 2.5 2.8 15.5 0 18M12 3c-2.8 2.5-2.8 15.5 0 18" fill="none" stroke="currentColor" stroke-width="1.5"/>'),
    flame: LSVG('<path d="M12 3c2.5 3.5 5 5.5 5 9a5 5 0 01-10 0c0-1.8.8-3 1.5-3.8 0 1.3.7 2.3 1.5 2.3.8 0 1-1 .8-2.5C11 6.5 11 4.8 12 3z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'),
    comic: LSVG('<path d="M4 5h16a1 1 0 011 1v8a1 1 0 01-1 1h-7l-4 3.5V15H4a1 1 0 01-1-1V6a1 1 0 011-1z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'),
    kids: LSVG('<circle cx="12" cy="12" r="8.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M9 10.5h.01M15 10.5h.01" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><path d="M8.8 14.3c1 1.2 5.4 1.2 6.4 0" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>'),
    theater: LSVG('<path d="M4 6c0-.8.6-1.4 1.4-1.4h7c.8 0 1.4.6 1.4 1.4 0 5-2.8 9-5 9S4 11 4 6z" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M7 8.5h.01M11 8.5h.01M7.6 11.5c.9.8 2.9.8 3.8 0" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M14 8c.3-.5 1-1 2.4-1C19 7 21 9 20 12c-.6 1.8-2 3-3.3 3.4" fill="none" stroke="currentColor" stroke-width="1.4"/>'),
    horror: LSVG('<path d="M6 19.5V11a6 6 0 1112 0v8.5l-2-1.3-2 1.3-2-1.3-2 1.3-2-1.3z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M10 10.5h.01M14 10.5h.01" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>'),
    upload: LSVG('<path d="M12 15V4M8 8l4-4 4 4M5 15v3a2 2 0 002 2h10a2 2 0 002-2v-3" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>')
  };
  function libIcon(lib) { return LIBICON[lib.icon] || LIBICON[lib.type] || LIBICON.other; }
  var libs = [], PREFS = {};
  function hiddenLib(id) { var h = PREFS.hidden_nav || []; for (var i = 0; i < h.length; i++) if (h[i] === "lib:" + id) return true; return false; }
  function side(cur) {
    var items = [["home", "home", "Start"], ["search", "search", "Suche"], ["watchlist", "watchlist", "Merkliste"]];
    // the profile sits on top (OK = "Wer schaut gerade?"), the brand at the bottom; the menu unfolds while it has the focus
    var name = me ? me.display_name || me.username : "", av = me && me.avatar_url ? bg(me.avatar_url + (me.avatar_url.indexOf("?") > 0 ? "&" : "?") + "token=" + token) : "";
    var html = '<div class="side"><div class="mi prof f" data-id="m-profile" data-go="profiles"><b class="mav" style="' + av + '">' + (av ? "" : esc((name || "?").charAt(0).toUpperCase())) + "</b><span>" + esc(name) + "</span></div>";
    for (var i = 0; i < items.length; i++) html += '<div class="mi f' + (cur === items[i][0] ? " cur" : "") + '" data-id="m-' + items[i][0] + '" data-go="' + items[i][0] + '">' + MICON[items[i][1]] + "<span>" + items[i][2] + "</span></div>";
    for (var j = 0; j < libs.length; j++) if (!hiddenLib(libs[j].id)) html += '<div class="mi f' + (cur === "lib" + libs[j].id ? " cur" : "") + '" data-id="m-lib' + libs[j].id + '" data-go="library" data-lib="' + libs[j].id + '">' + libIcon(libs[j]) + "<span>" + esc(libs[j].name) + "</span></div>";
    html += '<div class="who"><div class="mi f' + (cur === "info" ? " cur" : "") + '" data-id="m-info" data-go="info">' + MICON.info + "<span>Info</span></div>" +
      '<div class="brand"><img src="logo.svg" alt=""><span>Laterna</span></div></div></div>';
    return html;
  }
  function sideAction(el) {
    var g = el.getAttribute("data-go");
    // a menu entry starts afresh from Start: Return then leads home, not back through every page opened before
    if (g !== "home" && g !== "profiles") stack = [{name: "home", args: {}}];
    if (g === "library") return go("library", {id: +el.getAttribute("data-lib")});
    if (g === "profiles") return go("profiles", {force: true});
    if (g === "home") { stack = []; return go("home"); }
    go(g);
  }

  // ------------------------------------------------------------ cards
  // audio-language flags on posters (inline SVG: the Samsung TV font has no emoji flags)
  var FLAG_H = {de: ["#000", "#d00", "#ffce00"], ru: ["#fff", "#0039a6", "#d52b1e"], nl: ["#ae1c28", "#fff", "#21468b"], hu: ["#ce2939", "#fff", "#477050"],
    pl: ["#fff", "#dc143c"], uk: ["#0057b7", "#ffd700"], es: ["#aa151b", "#f1bf00", "#f1bf00", "#aa151b"], th: ["#a51931", "#f4f5f8", "#2d2a4a", "#2d2a4a", "#f4f5f8", "#a51931"],
    hi: ["#f93", "#fff", "#128807"], te: ["#f93", "#fff", "#128807"], ta: ["#f93", "#fff", "#128807"]};
  var FLAG_V = {fr: ["#002395", "#fff", "#ed2939"], it: ["#009246", "#fff", "#ce2b37"]};
  var FLAG_X = {sv: ["#006aa7", "#fecc00"], da: ["#c8102e", "#fff"], no: ["#ba0c2f", "#fff", "#00205b"], fi: ["#fff", "#002f6c"]};
  function flagSvg(c) {
    var b = '<svg class="flag" viewBox="0 0 30 20" aria-label="' + c + '">', e = "</svg>", s = "", i, w;
    if (FLAG_H[c]) { w = 20 / FLAG_H[c].length; for (i = 0; i < FLAG_H[c].length; i++) s += '<rect y="' + i * w + '" width="30" height="' + (w + .1) + '" fill="' + FLAG_H[c][i] + '"/>'; if (c === "hi" || c === "te" || c === "ta") s += '<circle cx="15" cy="10" r="2.2" fill="#008"/>'; return b + s + e; }
    if (FLAG_V[c]) { for (i = 0; i < 3; i++) s += '<rect x="' + i * 10 + '" width="10.1" height="20" fill="' + FLAG_V[c][i] + '"/>'; return b + s + e; }
    if (FLAG_X[c]) { var f = FLAG_X[c]; s = '<rect width="30" height="20" fill="' + f[0] + '"/><rect x="8" width="5" height="20" fill="' + f[1] + '"/><rect y="7.5" width="30" height="5" fill="' + f[1] + '"/>';
      if (f[2]) s += '<rect x="9.5" width="2" height="20" fill="' + f[2] + '"/><rect y="9" width="30" height="2" fill="' + f[2] + '"/>'; return b + s + e; }
    if (c === "en") return b + '<rect width="30" height="20" fill="#012169"/><path d="M0 0L30 20M30 0L0 20" stroke="#fff" stroke-width="4"/><path d="M0 0L30 20M30 0L0 20" stroke="#c8102e" stroke-width="1.5"/><path d="M15 0V20M0 10H30" stroke="#fff" stroke-width="6"/><path d="M15 0V20M0 10H30" stroke="#c8102e" stroke-width="3.5"/>' + e;
    if (c === "ja") return b + '<rect width="30" height="20" fill="#fff"/><circle cx="15" cy="10" r="6" fill="#bc002d"/>' + e;
    if (c === "ko") return b + '<rect width="30" height="20" fill="#fff"/><circle cx="15" cy="10" r="5.5" fill="#cd2e3a"/><path d="M9.5 10a5.5 5.5 0 0 0 11 0z" fill="#0047a0"/>' + e;
    if (c === "zh") return b + '<rect width="30" height="20" fill="#de2910"/><circle cx="6" cy="6" r="3" fill="#ffde00"/>' + e;
    if (c === "tr") return b + '<rect width="30" height="20" fill="#e30a17"/><circle cx="12" cy="10" r="5" fill="#fff"/><circle cx="13.3" cy="10" r="4" fill="#e30a17"/><circle cx="18.5" cy="10" r="1.6" fill="#fff"/>' + e;
    if (c === "pt") return b + '<rect width="30" height="20" fill="#f00"/><rect width="12" height="20" fill="#060"/><circle cx="12" cy="10" r="3.5" fill="#ff0"/>' + e;
    if (c === "cs") return b + '<rect width="30" height="10" fill="#fff"/><rect y="10" width="30" height="10" fill="#d7141a"/><path d="M0 0L15 10L0 20z" fill="#11457e"/>' + e;
    if (c === "el") { for (i = 0; i < 9; i++) s += '<rect y="' + i * 20 / 9 + '" width="30" height="' + (20 / 9 + .1) + '" fill="' + (i % 2 ? "#fff" : "#0d5eaf") + '"/>'; return b + s + '<rect width="11.1" height="11.1" fill="#0d5eaf"/><path d="M5.55 0V11.1M0 5.55H11.1" stroke="#fff" stroke-width="2.2"/>' + e; }
    if (c === "he") return b + '<rect width="30" height="20" fill="#fff"/><rect y="2.5" width="30" height="2.5" fill="#0038b8"/><rect y="15" width="30" height="2.5" fill="#0038b8"/><path d="M15 6.5l3 5.2h-6zM15 13.5l-3-5.2h6z" fill="none" stroke="#0038b8" stroke-width="1"/>' + e;
    if (c === "ar") return b + '<rect width="30" height="20" fill="#006c35"/><rect x="7" y="11" width="16" height="1.5" fill="#fff"/>' + e;
    return b + '<rect width="30" height="20" fill="#555"/><text x="15" y="14" font-size="10" text-anchor="middle" fill="#fff" font-family="sans-serif">' + String(c).toUpperCase() + "</text>" + e;
  }
  var LANG_NAMES = {de: "Deutsch", en: "Englisch", ja: "Japanisch", fr: "Französisch", es: "Spanisch", it: "Italienisch", pl: "Polnisch", hu: "Ungarisch",
    pt: "Portugiesisch", cs: "Tschechisch", ru: "Russisch", zh: "Chinesisch", tr: "Türkisch", nl: "Niederländisch", ko: "Koreanisch", sv: "Schwedisch",
    da: "Dänisch", no: "Norwegisch", fi: "Finnisch", el: "Griechisch", ar: "Arabisch", he: "Hebräisch", th: "Thai", hi: "Hindi", te: "Telugu", ta: "Tamil", uk: "Ukrainisch"};
  function langsLine(langs) {
    var l = String(langs || "").split(",").filter(function (x) { return x; }), h = [];
    for (var i = 0; i < l.length; i++) h.push('<span class="lang">' + flagSvg(l[i]) + (LANG_NAMES[l[i]] || l[i].toUpperCase()) + "</span>");
    return h.join("");
  }
  function flagsHtml(langs) {
    var l = String(langs || "").split(",").filter(function (x) { return x; });
    if (!l.length) return "";
    var h = "";
    for (var i = 0; i < Math.min(3, l.length); i++) h += flagSvg(l[i]);
    if (l.length > 3) h += '<span class="flagmore">+' + (l.length - 3) + "</span>";
    return '<div class="flags" title="Tonspuren: ' + l.join(", ").toUpperCase() + '">' + h + "</div>";
  }
  
  function card(it, wide, noSeen) {
    var p = it.progress, pct = p && !p.watched && it.duration ? Math.min(100, p.position / it.duration * 100) : 0;
    var image = wide ? (it.backdrop_url || it.thumb_url) : (it.poster_url || it.thumb_url);
    var sub = it.type === "episode" ? (it.show ? it.show.title + " · " : "") + "S" + it.season_number + " F" + epNum(it)
      : it.type === "show" ? (it.season_count ? it.season_count + " Staffel" + (it.season_count > 1 ? "n" : "") : "Serie") : (it.year || "");
    return '<div class="card f' + (wide ? " wide" : "") + '" data-id="i' + it.id + '" data-item="' + it.id + '" data-type="' + it.type + '">' +
      '<div class="img" style="' + bg(image) + '">' + (image ? "" : '<div class="ph"><span>' + esc(it.title) + "</span></div>") +
      (fskOf(it) && (it.type === "movie" || it.type === "show" || it.type === "season") ? '<div class="fskc">' + esc(fsk(fskOf(it))) + "</div>" : "") +
      ((it.type === "movie" || it.type === "show" || it.type === "season" || it.type === "episode") ? flagsHtml(it.audio_langs) : "") +
      ((it.type === "show" || it.type === "season") && it.episode_count ? '<div class="badge">' + it.episode_count + "</div>" : "") + (noSeen ? "" : seenBadge(it)) +
      (pct ? '<div class="bar"><i style="width:' + pct + '%"></i></div>' : "") + incHtml(it.incomplete) + "</div>" +
      // albums: artist first, then the album, then the year (the home rows bring the artist along)
      (albumArtist(it) ? '<div class="t">' + esc(albumArtist(it)) + '</div><div class="s alb">' + esc(it.title) + "</div>" : '<div class="t">' + esc(it.title) + "</div>") +
      '<div class="s">' + esc(sub) + "</div></div>";
  }
  // one symbol at the top centre of a poster, same as the web app: ✓ = fully watched, eye = started / some episodes watched
  var EYE_SVG = '<svg viewBox="0 0 24 24" width="26" height="26"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><circle cx="12" cy="12" r="3" fill="none" stroke="currentColor" stroke-width="2"/></svg>';
  function seenBadge(it) {
    var full;
    if (it.type === "show" || it.type === "season") {
      var n = it.episode_count || 0, seen = n - (it.unwatched_count || 0);
      if (!n || seen <= 0) return "";
      full = seen >= n;
    } else if (it.type === "movie" || it.type === "video" || it.type === "episode") {
      var p = it.progress;
      if (!p || !(p.watched || p.position > 30)) return "";
      full = !!p.watched;
    } else return "";
    return '<div class="watched seenc">' + (full ? "✓" : EYE_SVG) + "</div>";
  }
  function albumArtist(it) { return it.type === "album" && it.artist && it.artist.title ? it.artist.title : ""; }
  // yellow "!" triangle for incomplete shows/seasons/artists/albums (server: completeness.py, Sonarr/Lidarr), same as the web app
  var WARN_SVG = '<svg viewBox="0 0 24 22"><path d="M12 1.5 23 20.5H1z" fill="#f5c518" stroke="#000" stroke-opacity=".55" stroke-width="1.2" stroke-linejoin="round"/><rect x="10.8" y="7.5" width="2.4" height="7.2" rx="1.1" fill="#111"/><circle cx="12" cy="17.4" r="1.35" fill="#111"/></svg>';
  function incHtml(x, cls) { return x ? '<div class="' + (cls || "incomplete") + '">' + WARN_SVG + "</div>" : ""; }
  function missingLine(d) {
    if (!d) return "";
    var l = []; for (var i = 0; i < (d.missing || []).length; i++) l.push(esc(d.missing[i]));
    if (d.more) l.push("… und " + d.more + " weitere");
    return '<div class="dmissing">' + incHtml(d, "incomplete inline") + "<div><b>Unvollständig</b> – " + d.have + " von " + d.want + " " + esc(d.unit) +
      (l.length ? " · fehlt: " + l.join(" · ") : "") + "</div></div>";
  }
  function row(title, items, wide) {
    if (!items || !items.length) return "";
    var music = false;
    for (var m = 0; m < items.length; m++) if (albumArtist(items[m])) { music = true; break; }
    var nf = skinOf(LY ? LY.cur : PREFS.layout) === "netflix" && !music;  // Netflix: landscape tiles with the backdrop in every row
    var h = "<h2>" + esc(title) + '</h2><div class="row' + (wide || nf ? " wide" : "") + (music ? " music" : "") + '"><div class="track">';
    for (var i = 0; i < items.length; i++) h += card(items[i], wide || (nf && (items[i].type === "movie" || items[i].type === "show" || items[i].type === "season")), wide === true);  // wide=true: "Weiterschauen" - no ✓/eye there
    return h + "</div></div>";
  }
  // Top 10 (streaming layouts): big outlined number next to the poster, OK opens the title
  function top10(title, items) {
    var list = [];
    for (var i = 0; i < (items || []).length && list.length < 10; i++) if (items[i].type === "movie" || items[i].type === "show") list.push(items[i]);
    if (list.length < 3) return "";
    var h = "<h2>" + esc(title) + '</h2><div class="row top10"><div class="track">';
    for (var j = 0; j < list.length; j++) {
      var it = list[j], n = j + 1;
      h += '<div class="card f top" data-id="t10-' + it.id + '" data-item="' + it.id + '" data-type="' + it.type + '"><svg class="num" viewBox="0 0 ' + (n === 10 ? 170 : 110) + ' 150"><text x="4" y="142">' + n + "</text></svg>" +
        '<div class="img" style="' + bg(it.poster_url || it.thumb_url) + '">' + (it.poster_url || it.thumb_url ? "" : '<div class="ph"><span>' + esc(it.title) + "</span></div>") + "</div></div>";
    }
    return h + "</div></div>";
  }
  // home rows "Sender"/"Studios" (same as the web app): logo tiles on a light ground, the name when there is no logo;
  // OK opens all titles of that network/studio (screens.label)
  function tiles(title, list, kind) {
    if (!list || !list.length) return "";
    var h = '<h2 class="th">' + esc(title) + '</h2><div class="row tiles"><div class="track">';
    for (var i = 0; i < list.length; i++) {
      var t = list[i];
      h += '<div class="tile f' + (t.logo ? "" : " nologo") + '" data-id="t-' + kind + '-' + i + '" data-label="' + kind + '" data-name="' + esc(t.name) + '">' +
        (t.logo ? '<div class="lg"><span><img src="' + esc(t.logo) + '" alt=""></span></div>' : "") +
        '<div class="tn">' + esc(t.name) + '</div><div class="tc">' + t.count + "</div></div>";
    }
    return h + "</div></div>";
  }
  function bindTiles() {  // a logo that does not load -> show the name instead
    var imgs = screen ? screen.querySelectorAll(".tile img") : [];
    for (var i = 0; i < imgs.length; i++) imgs[i].onerror = function () { var t = this.parentNode.parentNode.parentNode; if (!/\bnologo\b/.test(t.className)) t.className += " nologo"; };
  }
  function openItem(el) {
    var id = +el.getAttribute("data-item"), t = el.getAttribute("data-type");
    if (t === "episode" || t === "video") return go("play", {id: id});
    go("detail", {id: id});
  }

  // ------------------------------------------------------------ hero banner (home): one focusable, ← → page through the titles
  var heroTimer;
  function trim(s) { return String(s || "").replace(/^\s+|\s+$/g, ""); }
  // banner buttons (user wish 2026-11-30): films have "Abspielen" and "Info" (to the film's page); → on "Abspielen" goes
  // to "Info", → on "Info" to the next title, ← back to "Abspielen" (and from there into the menu, as before)
  var heroSel = 0;
  function heroCur() { var s = heroSlides(); for (var i = 0; i < s.length; i++) if (/\bon\b/.test(s[i].className)) return s[i]; return null; }
  function heroMark(sel) {
    var c = heroCur(); heroSel = c && c.querySelector(".hinfo") ? sel : 0;
    var b = c ? c.querySelectorAll(".hb") : [];
    for (var i = 0; i < b.length; i++) b[i].className = "hb" + (i ? " hinfo" : "") + (i === heroSel ? "" : " hbo");
  }
  function heroKey(dir) {  // true when the banner used the key
    if (!focused || !focused.getAttribute("data-hero")) return false;
    if (dir > 0 && !heroSel && heroCur() && heroCur().querySelector(".hinfo")) { heroMark(1); return true; }
    if (dir < 0 && heroSel) { heroMark(0); return true; }
    return dir > 0 && heroShow(1);
  }
  function hero(items) {
    if (!items || !items.length) return "";
    heroSel = 0;
    var h = '<div class="hero f" data-id="hero" data-hero="1">';
    for (var i = 0; i < items.length; i++) {
      var it = items[i], facts = [], gs = (it.genres || "").split(","), gl = [];
      if (fskOf(it)) facts.push('<span class="fsk">' + esc(fsk(fskOf(it))) + "</span>");
      if (it.year) facts.push(it.year);
      for (var g = 0; g < gs.length && gl.length < 3; g++) if (trim(gs[g])) gl.push(esc(trim(gs[g])));
      if (gl.length) facts.push(gl.join(", "));
      if (it.rating) facts.push("TMDB " + Math.round(it.rating * 10) + " %");
      // the title lettering (TMDB logo): shown by the streaming layouts instead of the title as text
      var lg = it.title_logo_url ? '<img class="hlogo" src="' + esc(it.title_logo_url) + '" alt="">' : "";
      h += '<div class="hs' + (i ? "" : " on") + '" data-item="' + it.id + '" data-type="' + it.type + '" style="' + bg(it.backdrop_url || it.thumb_url) + '"><div class="htext"><div class="hk">' + (it.type === "show" ? "Serie" : "Film") +
        "</div>" + lg + "<h1" + (lg ? ' class="haslogo"' : "") + ">" + esc(it.title) + '</h1><div class="hf">' + facts.join('<i class="sep">·</i>') + "</div><p>" + esc(it.overview || "") + '</p><div class="hb">▶ ' + (it.type === "movie" ? "Abspielen" : "Ansehen") + "</div>" +
        (it.type === "movie" ? ' <div class="hb hinfo hbo">&#9432; Info</div>' : "") + "</div></div>";
    }
    h += '<div class="hdots">'; for (var d = 0; d < items.length; d++) h += "<i" + (d ? "" : ' class="on"') + "></i>";
    return h + "</div></div>";
  }
  function heroSlides() { var el = screen && screen.querySelector(".hero"); return el ? el.querySelectorAll(".hs") : []; }
  function heroShow(dir) {
    var s = heroSlides(), dots = screen.querySelectorAll(".hero .hdots i"), cur = 0;
    for (var i = 0; i < s.length; i++) if (/\bon\b/.test(s[i].className)) cur = i;
    var next = cur + dir;
    if (next < 0) next = s.length - 1;  // wraps around (→ pages; ← leads into the menu)
    if (next >= s.length) next = 0;
    for (var j = 0; j < s.length; j++) { s[j].className = "hs" + (j === next ? " on" : ""); if (dots[j]) dots[j].className = j === next ? "on" : ""; }
    heroMark(0);
    return true;
  }
  function heroOpen() {
    var c = heroCur(); if (!c) return;
    var id = +c.getAttribute("data-item");
    return c.getAttribute("data-type") === "movie" && !heroSel ? go("play", {id: id}) : go("detail", {id: id});
  }
  function heroStart() {
    clearInterval(heroTimer);
    heroTimer = setInterval(function () {
      if (!screen || !screen.querySelector(".hero")) return clearInterval(heroTimer);
      if (!heroSel || !(focused && focused.getAttribute("data-hero"))) heroShow(1);  // stays on the title while "Info" is chosen
    }, 8000);
  }

  // ------------------------------------------------------------ screens
  var screens = {};
  // defined here, not next to back(): screens must exist first (else a TypeError at start-up kills the app)
  screens.exitask = function () {
    render("exitask", '<div class="exitask"><div class="exitq">Laterna beenden?</div>' +
      '<span class="btn f" data-id="x-no" data-exit="no">Abbrechen</span><span class="btn primary f" data-id="x-yes" data-exit="yes">Beenden</span>' +
      '<div class="exithint">Zurück-Taste: weiter schauen</div></div>', null, {focus: '[data-id="x-no"]'});
  };

  function showPair() { stack = []; go("pair"); }
  var pairPoll;
  screens.pair = function () {
    clearInterval(pairPoll);
    var model = "Samsung TV"; try { model = window.LaternaAndroid ? LaternaAndroid.deviceName() : "Samsung " + webapis.productinfo.getRealModel(); } catch (e) {}
    render("pair", '<div class="center"><h1>Laterna mit deinem Konto verbinden</h1><div class="big" id="pmsg">Code wird angefordert…</div></div>');
    api("POST", "/tv/pair/start", {device: model}, function (err, d) {
      if (err) {
        // Android-TV: mit einer vertippten Adresse kam man hier nicht mehr heraus (nur über die Menü-Taste, die viele Fernbedienungen nicht haben)
        var canChange = !!(window.LaternaAndroid && LaternaAndroid.changeServer);
        $("pmsg").innerHTML = esc(err) + (canChange ? '<div class="nbtns" style="margin-top:30px"><span class="btn primary f" data-id="pair-retry" data-pairretry="1">Erneut versuchen</span>' +
          '<span class="btn f" data-id="pair-server" data-chserver="1">Server ändern</span></div>' : "<br><br>OK drücken zum Wiederholen");
        handlers.retry = screens.pair;
        if (canChange) setFocus(screen.querySelector('[data-pairretry]'), true);
        return;
      }
      $("pmsg").innerHTML = '<div class="pairwrap"><div class="pairleft">Öffne am Handy oder Computer<br><b style="color:#fff">' + esc(d.link) + '</b><br>und gib diesen Code ein:<div class="code">' + esc(d.code) +
        '</div><span class="muted">Der Code gilt 10 Minuten.</span></div>' +
        '<div class="pairqr"><img src="' + SERVER + '/api/tv/pair/' + encodeURIComponent(d.id) + '/qr.svg" alt=""><div class="muted">oder mit der Handy-Kamera scannen –<br>das öffnet die Seite mit dem Code</div></div></div>';
      pairPoll = setInterval(function () {
        api("GET", "/tv/pair/" + d.id, null, function (e2, s) {
          if (e2) { clearInterval(pairPoll); return screens.pair(); }
          if (s.status === "done") { clearInterval(pairPoll); token = s.token; store("token", token); start(); }
        });
      }, 2000);
    });
  };

  // "Wer schaut gerade?" like the big streaming apps: big pictures (rounded squares, like in the browser), the own profile marked,
  // a tile to add one for whoever runs the household
  // the profile as the Laterna logo lantern (same drawing as in the browser, app.js lanternFor): handle, cap, metal frame,
  // blue-violet glass with the picture, base, light rays and glow
  var LTN = 0;
  function lantern(u, add) {
    var n = ++LTN, name = (u && u.display_name) || "?", pic, photo = "";
    if (add) pic = '<text x="32" y="41.6" text-anchor="middle" font-size="16" font-weight="300" fill="#f3efff">+</text>';
    if (!add && u.avatar_url)  // the picture lies over the glass as a plain element: older Samsung TVs draw no <image> inside an SVG
      photo = '<div class="ltpic" data-src="' + esc(u.avatar_url) + '"></div>';  // loaded by loadPics()
    if (!add) {  // the initial underneath: stays visible if the picture does not load
      var hue = 0; for (var i = 0; i < name.length; i++) hue = (hue * 31 + name.charCodeAt(i)) % 360;
      pic = '<rect x="19.5" y="23.5" width="25" height="25" rx="1.5" fill="hsl(' + hue + ',45%,42%)"/><text x="32" y="40.3" text-anchor="middle" font-size="13" font-weight="700" fill="#fff">' + esc(name.charAt(0).toUpperCase()) + "</text>";
    }
    return '<div class="lt"><svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="12 2 40 59" width="190" height="280"><defs>'
      + '<radialGradient id="ltg' + n + '" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#8ab4ff" stop-opacity=".55"/><stop offset=".6" stop-color="#6c5ce7" stop-opacity=".18"/><stop offset="1" stop-color="#6c5ce7" stop-opacity="0"/></radialGradient>'
      + '<linearGradient id="lts' + n + '" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4f8cff"/><stop offset="1" stop-color="#7b3fe4"/></linearGradient>'
      + '<linearGradient id="ltm' + n + '" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#c9c9d1"/><stop offset="1" stop-color="#8d8d97"/></linearGradient>'
      + '<linearGradient id="ltb' + n + '" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#6aa2ff"/><stop offset="1" stop-color="#7b3fe4"/></linearGradient>'
      + '<clipPath id="ltc' + n + '"><rect x="19.5" y="23.5" width="25" height="25" rx="1.5"/></clipPath></defs>'
      + '<circle class="ltglow" cx="32" cy="36" r="29" fill="url(#ltg' + n + ')"/>'
      + '<path d="M26 9a6 6 0 0 1 12 0" fill="none" stroke="url(#ltm' + n + ')" stroke-width="2.4" stroke-linecap="round"/>'
      + '<rect x="30" y="8.5" width="4" height="4.5" rx="1" fill="#c9c9d1"/><path d="M18 13h28l-4 7H22z" fill="url(#ltm' + n + ')"/>'
      + '<rect x="16" y="20" width="32" height="31.5" rx="2.5" fill="#1b1b21" stroke="url(#ltm' + n + ')" stroke-width="2.2"/>'
      + '<rect x="19.5" y="23.5" width="25" height="25" rx="1.5" fill="url(#lts' + n + ')"/>' + pic
      + ''
      + '<rect x="13" y="51.5" width="38" height="5" rx="1.8" fill="url(#ltm' + n + ')"/><rect x="18" y="56.5" width="28" height="3.5" rx="1" fill="#8d8d97"/>'
      + '<g class="ltcol"><path d="M26 9a6 6 0 0 1 12 0" fill="none" stroke="url(#ltb' + n + ')" stroke-width="2.4" stroke-linecap="round"/>'
      + '<rect x="30" y="8.5" width="4" height="4.5" rx="1" fill="#8ab4ff"/><path d="M18 13h28l-4 7H22z" fill="url(#ltb' + n + ')"/>'
      + '<rect x="16" y="20" width="32" height="31.5" rx="2.5" fill="none" stroke="url(#ltb' + n + ')" stroke-width="2.2"/>'
      + '<rect x="13" y="51.5" width="38" height="5" rx="1.8" fill="url(#ltb' + n + ')"/><rect x="18" y="56.5" width="28" height="3.5" rx="1" fill="#5b4fd0"/></g></svg>' + photo + '</div>';
  }
  function canAddProfiles() { return isOwner() || !!MT || !!handlers.hhOwner; }
  screens.profiles = function (args) {
    var manage = !!args.manage;
    (manage ? mapi : api)("GET", "/home/users", null, function (err, users) {
      var owner = null; for (var o = 0; users && o < users.length; o++) if (users[o].manages_household && (!me || users[o].id !== me.id)) owner = users[o];
      handlers.hhOwner = owner;
      if (err || !users || (users.length < 2 && !args.force && !canAddProfiles())) { if (args.force && err) toast(err); stack = []; return go("home"); }
      var h = '<div class="center pick"><h1>' + (manage ? "Welches Profil möchtest du bearbeiten?" : "Wer schaut gerade?") + '</h1><div class="profiles">';
      for (var i = 0; i < users.length; i++) {
        var u = users[i], editable = u.can_manage || u.id === muid();
        h += '<div class="prof f' + (me && u.id === me.id ? " me" : "") + '" data-id="u' + u.id + '" data-user="' + u.id + '" data-pin="' + (u.has_pin && (!me || u.id !== me.id) ? 1 : 0) + '"' + (editable ? ' data-edit="1"' : "") + '>' + lantern(u, false) +
          (manage && editable ? '<div class="ped">' + PENCIL + "</div>" : "") + '<div class="n">' + esc(u.display_name) + '</div><div class="r">' + (u.must_rename ? "Name ändern" : u.has_pin ? "PIN" : u.is_guest ? "Gast" : "") + "</div></div>";
      }
      if (canAddProfiles()) h += '<div class="prof add f" data-id="u-add" data-add="1">' + lantern(null, true) + '<div class="n">Profil hinzufügen</div><div class="r"></div></div>';
      h += "</div>";
      if (canAddProfiles()) h += '<div class="pbtn"><span class="btn f" data-id="p-manage" data-manage="' + (manage ? "0" : "1") + '">' + (manage ? "Fertig" : "Profile verwalten") + "</span></div>";
      render("profiles", h + "</div>", null, {focus: args.fsel || (me ? '[data-user="' + me.id + '"]' : null)});
      delete args.fsel;
      loadPics();
    });
  };
  // Profile pictures: first as a plain picture with ?token=; if that fails (older Samsung TVs), fetched with the login header and
  // shown as a data: URL. What fails goes to the server log (laterna.tvapp), once per picture and app start.
  var PICLOG = {};
  function loadPics() {
    var els = document.querySelectorAll(".ltpic[data-src]");
    for (var i = 0; i < els.length; i++) (function (el) {
      var path = el.getAttribute("data-src"), url = img(path) + (path.indexOf("?") > 0 ? "&" : "?") + "token=" + encodeURIComponent(token || "");
      el.removeAttribute("data-src");
      var im = new Image();
      im.onload = function () { el.style.backgroundImage = "url('" + url.replace(/'/g, "%27") + "')"; };
      im.onerror = function () {
        var x = new XMLHttpRequest();
        x.open("GET", img(path), true);
        x.timeout = 20000;
        x.responseType = "arraybuffer";
        if (token) x.setRequestHeader("X-Laterna-Token", token);
        x.onload = function () {
          if (x.status !== 200 || !x.response) return piclog(path, "direkt nicht geladen, mit Anmeldung: Fehler " + x.status);
          var b = new Uint8Array(x.response), s = "";
          for (var k = 0; k < b.length; k += 8192) s += String.fromCharCode.apply(null, b.subarray(k, k + 8192));
          var data = "data:image/jpeg;base64," + btoa(s), t = new Image();
          t.onload = function () { el.style.backgroundImage = "url('" + data + "')"; piclog(path, "direkt nicht geladen, über Anmeldung geladen (" + b.length + " Bytes)"); };
          t.onerror = function () { piclog(path, "geladen (" + b.length + " Bytes), aber der Fernseher kann das Bild nicht anzeigen"); };
          t.src = data;
        };
        x.onerror = x.ontimeout = function () { piclog(path, "direkt und mit Anmeldung nicht erreichbar"); };
        x.send(null);
      };
      im.src = url;
    })(els[i]);
  }
  function piclog(path, what) {
    var key = path.split("?")[0];
    if (PICLOG[key]) return;
    PICLOG[key] = 1;
    dlog("Profilbild " + key + ": " + what + " · " + navigator.userAgent);
  }
  // "Profile verwalten" / "+": as the owner right away, otherwise after the owner's PIN (a session just for managing)
  function ensureManage(then) {
    var run = function () {
      var pa = stack[stack.length - 1].args;
      if (then === "add") { NP = {name: "", preset: null, age: "", pin: "", edit: null}; return go("npname"); }
      pa.manage = true; pa.fsel = '[data-id="p-manage"]'; screens.profiles(pa);
    };
    if (isOwner() || MT) return run();
    var o = handlers.hhOwner;
    if (!o) return toast("Profile verwaltet nur, wer den Haushalt führt.", 5000);
    if (o.has_pin) return go("pin", {forManage: o.id, name: o.display_name, then: then});
    api("POST", "/home/switch", {user_id: o.id, pin: null, keep_current: true}, function (err, d) { if (err) return toast(err, 6000); MT = d.token; MTuid = o.id; run(); });
  }
  // "Fertig" or back on the start page: the owner's management session is closed again
  function endManage(cb) {
    if (!MT) { if (cb) cb(); return; }
    var t = MT; MT = null; MTuid = null;
    api("POST", "/auth/logout", {}, function () { if (cb) cb(); }, t);
  }
  // the privacy notice (same text as in the browser), once per profile
  screens.policy = function () {
    render("policy", '<div class="center policy"><div class="msgbox">Lade…</div></div>');
    api("GET", "/policy", null, function (err, p) {
      if (err) { stack = []; return go("home"); }
      var h = "<h1>" + esc(p.title) + '</h1><div class="ptext"><p>' + esc(p.intro) + "</p>";
      for (var i = 0; i < p.points.length; i++) h += "<p><b>" + esc(p.points[i][0]) + ":</b> " + esc(p.points[i][1]) + "</p>";
      h += '<p class="muted">' + esc(p.footer) + '</p></div><div class="pbtns"><span class="btn primary f" data-id="pol-ok" data-policy="ok">' + esc(p.accept) + '</span><span class="btn f" data-id="pol-no" data-policy="no">' + esc(p.decline) + "</span></div>";
      handlers.policy = p;
      screen.querySelector(".center").innerHTML = h;
      setFocus(screen.querySelector('[data-policy="ok"]'));
    });
  };
  function policyAnswer(a) {
    if (a !== "ok") { toast("Ohne Zustimmung kann dieses Profil Laterna nicht nutzen."); return go("profiles", {force: true}); }
    var v = handlers.policy ? handlers.policy.version : 1;
    api("PUT", "/me/prefs", {policy_ok: v}, function () { PREFS.policy_ok = v; stack = []; go("home"); });
  }
  function renameScreen() {
    NP = {name: "", preset: null, age: "", pin: "", edit: {id: me.id, own: true, managed: false, name: me.must_rename}, rename: true};
    stack = []; go("npname");
  }
  function pickProfile(el) {
    if (el.getAttribute("data-add")) return ensureManage("add");
    var uid = +el.getAttribute("data-user");
    if (me && uid === me.id && me.must_rename && !stack[stack.length - 1].args.manage) return renameScreen();
    if (stack[stack.length - 1].args.manage) { if (!el.getAttribute("data-edit")) return toast("Dieses Profil kannst du hier nicht bearbeiten."); return go("npedit", {user: uid}); }
    if (me && uid === me.id) { store("picked", "1"); stack = []; return go("home"); }
    if (el.getAttribute("data-pin") === "1") return go("pin", {user: uid, name: el.querySelector(".n").textContent});
    doSwitch(uid, null);
  }
  function doSwitch(uid, pin) {
    api("POST", "/home/switch", {user_id: uid, pin: pin}, function (err, d) {
      if (err) { toast(err); if (stack[stack.length - 1].name === "pin") screens.pin(stack[stack.length - 1].args); return; }
      token = d.token || token; store("token", token); store("picked", "1"); start(true);
    });
  }
  screens.pin = function (args) {
    var h = '<div class="center"><h1>' + (args.forNew || args.forEdit ? "PIN für das Profil „" + esc(args.name) + "“ festlegen" : args.forManage ? "PIN von " + esc(args.name) + " eingeben, um Profile zu verwalten" : "PIN für " + esc(args.name)) + '</h1><div class="pin" id="pin">○○○○</div><div class="keys">';
    var keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "⌫", "0", "✓"];
    for (var i = 0; i < keys.length; i++) h += '<div class="key f" data-id="k' + i + '" data-key="' + keys[i] + '">' + keys[i] + "</div>";
    pinValue = "";
    render("pin", h + '</div><p class="muted big">Zifferntasten der Fernbedienung funktionieren auch.</p></div>', null, {focus: '[data-key="1"]'});
  };
  var pinValue = "";
  function pinKey(k) {
    var a = stack[stack.length - 1].args;
    var submit = function (v) {
      if (a.forNew) { NP.pin = v; return npCreate(); }
      if (a.forEdit) return saveManaged(a.forEdit, {pin: v}, "PIN gespeichert");
      if (a.forManage) return api("POST", "/home/switch", {user_id: a.forManage, pin: v, keep_current: true}, function (err, d) { if (err) { toast(err); return screens.pin(a); } MT = d.token; MTuid = a.forManage; stack.pop(); ensureManage(a.then); });
      doSwitch(a.user, v);
    };
    if (k === "⌫") pinValue = pinValue.slice(0, -1);
    else if (k === "✓") { if (pinValue.length === 4) return submit(pinValue); }
    else if (pinValue.length < 4) pinValue += k;
    $("pin").textContent = "●●●●".slice(0, pinValue.length) + "○○○○".slice(pinValue.length);
    if (pinValue.length === 4) submit(pinValue);
  }

  screens.home = function () {
    if (MT) endManage();
    render("home", side("home") + '<div class="page pad" style="position:absolute;left:0;right:0;top:0"><div class="msgbox">Lade…</div></div>', null, {focus: ".mi"});
    // refresh the library list each time, so added/removed libraries show up without restarting the app
    // ... and the libraries this profile switched off (Einstellungen in the browser), so every device shows the same menu
    api("GET", "/me/prefs", null, function (ep, pr) { api("GET", "/libraries", null, function (e0, l) {
      if (!l || !screen) return;
      var ids = function (a) { var o = []; for (var q = 0; q < a.length; q++) o.push(a[q].id); return o.join(","); };
      var hid = pr ? (pr.hidden_nav || []).join(",") : null;
      var changed = ids(l) !== ids(libs) || (hid != null && hid !== (PREFS.hidden_nav || []).join(",")); libs = l;
      if (hid != null) PREFS.hidden_nav = pr.hidden_nav || [];
      if (changed) { var old = screen.querySelector(".side"); var box = document.createElement("div"); box.innerHTML = side("home"); if (old && box.firstChild) { var keep = focused && focused.getAttribute("data-id"); old.parentNode.replaceChild(box.firstChild, old); if (keep) { var f = screen.querySelector('[data-id="' + keep + '"]'); if (f) setFocus(f); } } }
    }); });
    api("GET", "/home", null, function (err, d) {
      if (err) return msg(err);
      var sk = skinOf(PREFS.layout);
      if (sk !== "laterna") return api("GET", "/trending", null, function (e2, t) { homeStream(sk, d, t || {}); });
      var h = hero(d.hero) + tiles("Sender", d.networks, "sender") + tiles("Studios", d.studios, "studio") + tiles("Genre", d.genres, "genre");
      h += row("Weiterschauen", d.continue_watching, true) + row("Empfehlungen für dich", d.recommended) + row("Merkliste", d.watchlist);
      for (var i = 0; i < d.per_library.length; i++) h += row("Zuletzt in " + d.per_library[i].library.name + " hinzugefügt", d.per_library[i].items, d.per_library[i].library.type === "other");
      var gr = d.genre_rows || [];
      for (var j = 0; j < gr.length; j++) h += row(gr[j].genre, gr[j].items);
      if (!h) h = '<div class="msgbox">Noch keine Inhalte.</div>';
      fill(h, ".hero");
      bindTiles();
      heroStart();
    });
  };
  // start page of the streaming layouts: the order of rows of the respective app
  function homeStream(sk, d, t) {
    var name = me ? me.display_name || me.username : "", top = t.popular && t.popular.length >= 3 ? t.popular : (t.top_rated || d.recommended || []);
    var libs = "", gr = d.genre_rows || [], genres = "";
    for (var i = 0; i < d.per_library.length; i++) libs += row("Neu in " + d.per_library[i].library.name, d.per_library[i].items, d.per_library[i].library.type === "other");
    for (var j = 0; j < gr.length; j++) genres += row(gr[j].genre, gr[j].items);
    var heroItems = sk === "netflix" ? (d.hero || []).slice(0, 1) : d.hero;
    var h;
    if (sk === "netflix") h = hero(heroItems) + row("Weiterschauen für " + name, d.continue_watching, true) + top10("Top 10 heute", top) + row("Meine Liste", d.watchlist) +
      row("Neu bei Laterna", t.newest) + row("Unsere Empfehlungen für dich", d.recommended) + libs + genres;
    else if (sk === "disney") h = hero(heroItems) + tiles("", (d.studios || []).slice(0, 5), "studio").replace('<h2 class="th"></h2>', "").replace('class="row tiles"', 'class="row tiles brands"') +
      row("Weiterschauen", d.continue_watching, true) + row("Empfohlen für dich", d.recommended) + row("Neu bei Laterna", t.newest) + top10("Top 10 heute", top) + row("Merkliste", d.watchlist) + libs + genres + tiles("Sender", d.networks, "sender");
    else if (sk === "prime") h = hero(heroItems) + row("Weiterschauen", d.continue_watching, true) + top10("Top 10", top) + row("Unsere Empfehlungen für dich", d.recommended) +
      row("Merkliste", d.watchlist) + row("Neu hinzugefügt", t.newest) + libs + genres;
    else h = hero(heroItems) + tiles("Mediatheken", d.networks, "sender").replace('class="row tiles"', 'class="row tiles meds"') + row("Weiterschauen", d.continue_watching, true) + top10("Top 10", top) +
      row("Neu & beliebt", t.newest) + row("Für dich", d.recommended) + row("Merkliste", d.watchlist) + libs + genres;
    fill(h || '<div class="msgbox">Noch keine Inhalte.</div>', ".hero");
    bindTiles();
    heroStart();
  }
  function msg(t) { var p = screen && screen.querySelector(".page"); if (p) p.innerHTML = '<div class="msgbox">' + esc(t) + "</div>"; }
  function fill(h, focusSel) {
    var p = screen && screen.querySelector(".page"); if (!p) return;  // the user already left this screen
    p.innerHTML = h; p.style.top = "0px";
    var cur = stack[stack.length - 1], want = findFocus(cur);
    setFocus(want || (focusSel && screen.querySelector(focusSel)) || p.querySelector(".f") || focusables()[0]);
  }

  screens.library = function (args) {
    var lib = null; for (var i = 0; i < libs.length; i++) if (libs[i].id === args.id) lib = libs[i];
    render("library", side("lib" + args.id) + '<div class="page pad" style="position:absolute;left:0;right:0;top:0"><div class="msgbox">Lade…</div></div>', null, {focus: '[data-id="m-lib' + args.id + '"]'});
    var type = lib ? {movie: "movie", tv: "show", music: "artist", photo: "photo", other: "video", mixed: ""}[lib.type] || "" : "";
    var filter = lib && lib.type === "mixed" ? "&parent_id=0" : "&type=" + type;  // gemischt: oberste Ebene = Serien + Filme
    api("GET", "/items?library_id=" + args.id + filter + "&sort=" + (args.sort || "title") + "&limit=2000", null, function (err, items) {
      if (err) return msg(err);
      var h = "<h1>" + esc(lib ? lib.name : "") + ' <span class="muted" style="font-size:30px">' + items.length + "</span></h1>" +
        '<div class="chips"><span class="chip f' + (args.sort !== "added" ? " cur" : "") + '" data-id="sort-title" data-sort="title">A–Z</span><span class="chip f' + (args.sort === "added" ? " cur" : "") + '" data-id="sort-added" data-sort="added">Zuletzt hinzugefügt</span></div><div class="grid">';
      for (var j = 0; j < items.length; j++) h += card(items[j], type === "video");
      fill(h + "</div>", ".grid .card");
    });
  };

  screens.watchlist = function () {
    render("watchlist", side("watchlist") + '<div class="page pad" style="position:absolute;left:0;right:0;top:0"><div class="msgbox">Lade…</div></div>', null, {focus: '[data-id="m-watchlist"]'});
    api("GET", "/watchlist", null, function (err, items) {
      if (err) return msg(err);
      var h = "<h1>Merkliste</h1><div class='grid'>"; for (var i = 0; i < items.length; i++) h += card(items[i]);
      fill(items.length ? h + "</div>" : "<h1>Merkliste</h1><div class='msgbox'>Noch nichts gemerkt. Auf einer Detailseite „Merken“ wählen.</div>", ".grid .card");
    });
  };

  // all titles of one network ("sender") or studio ("studio") - opened from the tiles on the home screen
  screens.label = function (args) {
    render("label", side("home") + '<div class="page pad" style="position:absolute;left:0;right:0;top:0"><div class="msgbox">Lade…</div></div>');
    api("GET", "/" + args.kind + "?name=" + encodeURIComponent(args.name), null, function (err, items) {
      if (err) return msg(err);
      var h = "<h1>" + esc(args.name) + ' <span class="muted" style="font-size:30px">' + items.length + " Titel</span></h1><div class='grid'>";
      for (var i = 0; i < items.length; i++) h += card(items[i]);
      fill(items.length ? h + "</div>" : "<h1>" + esc(args.name) + "</h1><div class='msgbox'>Keine Filme oder Serien gefunden.</div>", ".grid .card");
    });
  };

  screens.info = function () {
    render("info", side("info") + '<div class="page pad" style="position:absolute;left:0;right:0;top:0"><h1>Info</h1><div id="infobox" class="msgbox">Lade…</div></div>', null, {focus: '[data-id="m-info"]'});
    var device = "Samsung TV";
    try { device = window.LaternaAndroid ? LaternaAndroid.deviceName() : "Samsung " + webapis.productinfo.getRealModel(); } catch (e) {}
    var app = window.LaternaAndroid ? "Android-App" : "Samsung-TV-App";
    api("GET", "/health", null, function (e1, h) {
      api("GET", "/apps", null, function (e2, a) {
        var latest = a ? (window.LaternaAndroid ? a.android : a.tizen) : null;
        // Samsung: the button is there whenever the server has a newer version (the server checks again when it is pressed)
        var canUpd = !window.LaternaAndroid && latest && (SHELL ? !!(a.tizen_code && a.tizen_code !== CODE) : latest !== VERSION);
        if (canUpd && (!UPD || UPD.version !== latest)) UPD = {version: latest};
        var state = !latest ? "" : SHELL ? (canUpd ? "neue Version " + esc(latest) + " verfügbar, wird beim nächsten Start geladen" : '<span class="ok">aktuell</span>') :
          latest === VERSION ? '<span class="ok">aktuell</span>' :
          (window.LaternaAndroid ? "Update auf " + esc(latest) + " verfügbar, die App fragt beim Start" :
           "Update auf " + esc(latest) + " verfügbar, wird spätestens beim Verlassen der App installiert");
        var row = function (k, v) { return '<tr><td class="muted" style="padding:10px 50px 10px 0">' + k + "</td><td>" + v + "</td></tr>"; };
        var el = $("infobox"); if (!el) return;
        el.className = "";
        el.innerHTML = '<table style="font-size:30px">' + row("Laterna " + app, esc(VERSION) + (state ? " · " + state : "")) +
          (window.LaternaAndroid ? "" : row("Installiertes Paket", SHELL ? esc(SHELL) + " · " + (window.LATERNA_SOURCE === "server" ? "Oberfläche vom Server" :
            "mitinstallierte Kopie (Server war beim Start nicht rechtzeitig erreichbar)") : "älter als 1.46 (Oberfläche fest eingebaut)")) +
          row("Gerät", esc(device)) +
          row("Server", esc((h && h.name) || "Laterna") + " · Version " + esc((h && h.version) || "?")) + row("Adresse", esc(SERVER)) +
          row("Angemeldet als", esc(me ? me.display_name || me.username : "–")) + "</table>" +
          '<div style="margin-top:30px"><span class="btn f" data-id="i-avatar" data-avatar="1">Profilbild ändern</span>' +
          '<span class="btn f" data-id="i-tileorder" data-tileorder="1">Sender, Studios &amp; Genre</span>' +
          '<span class="btn f" data-id="i-layout" data-layout="1">Layout &amp; Design</span>' +
          '<span class="btn f" data-id="i-pback" data-pback="1">Zurück nach einer Folge: ' + (PREFS.player_back === "origin" ? "wo gestartet" : "zur Serie") + "</span>" +
          (canUpd ? '<span class="btn primary f" data-id="i-upd" data-upd="1">' + (SHELL ? "Neue Version jetzt laden" : "Jetzt auf " + esc(latest) + " aktualisieren") + "</span>" : "") +
          '<span class="btn logout f" data-id="i-logout" data-logout="1">Von diesem Gerät abmelden</span></div>';
      });
    });
  };

  // ------------------------------------------------------------ Layout & Design: the look of this profile on every device.
  // ↑ ↓ go through the layouts and the whole screen (menu, banner, row) changes right away as the preview; OK keeps it,
  // Return leaves without changing anything.
  var LAYOUT_INFO = [["laterna", "Laterna", "Standard: die gewohnte Ansicht"], ["netflix", "Netflix", "Schwarz & Rot, breite Kacheln"],
    ["disney", "Disney+", "Tiefblau, gerahmtes Banner"], ["prime", "Amazon Prime", "Nachtblau, helle Akzente"], ["joyn", "Joyn", "Schwarz-weiß mit Glas-Effekt"]];
  var LYDATA = null;
  handlers.lyfocus = function (el) {
    var k = el.getAttribute("data-ly");
    if (!LY || LY.cur === k) return;
    LY.cur = k; applySkin(k);
    lyPreview();
  };
  function lyPreview() {
    var box = $("lyprev"); if (!box || !LYDATA) return;
    var d = LYDATA, items = [];
    for (var i = 0; i < (d.per_library || []).length && items.length < 8; i++) items = items.concat(d.per_library[i].items || []);
    if (items.length < 8) items = items.concat(d.recommended || []);
    box.innerHTML = hero((d.hero || []).slice(0, 1)) + row("Zuletzt hinzugefügt", items.slice(0, 8)) ;
    var fs = box.querySelectorAll(".f");  // the preview only shows, it is not part of the remote navigation
    for (var j = 0; j < fs.length; j++) fs[j].className = fs[j].className.replace(/\bf\b/, "pv");
  }
  screens.layout = function () {
    var saved = skinOf(PREFS.layout);
    LY = {cur: saved};
    var h = '<div class="page pad lypage" style="position:absolute;left:0;right:0;top:0"><h1>Layout &amp; Design</h1>' +
      '<p class="muted lyhint">Gilt für dein Profil auf allen Geräten. Mit ↑ ↓ wählen, die Ansicht ändert sich sofort. OK übernimmt, Zurück verwirft.</p><div class="lylist">';
    for (var i = 0; i < LAYOUT_INFO.length; i++) {
      var L = LAYOUT_INFO[i];
      h += '<div class="lyo f" data-id="ly-' + L[0] + '" data-ly="' + L[0] + '" data-onfocus="lyfocus"><b>' + esc(L[1]) + (L[0] === saved ? ' <i class="lyon">aktiv</i>' : "") + "</b><span>" + esc(L[2]) + "</span></div>";
    }
    h += '</div><div class="lyview"><div class="lyprev" id="lyprev"><div class="msgbox">Lade Vorschau…</div></div></div></div>';
    render("layout", side("info") + h, null, {focus: '[data-id="ly-' + saved + '"]'});
    var draw = function () { lyPreview(); };
    if (LYDATA) draw(); else api("GET", "/home", null, function (err, d) { if (!err && d) { LYDATA = d; draw(); } });
  };
  function layoutSave(k) {
    api("PUT", "/me/prefs", {layout: k}, function (err, p) {
      if (err) return toast(err, 6000);
      PREFS.layout = (p && p.layout) || k;
      LY = null;
      toast("Layout gespeichert", 1800);
      back();
    });
  }

  // ------------------------------------------------------------ Sender, Studios & Genre: which tile rows on the home screen are shown,
  // which tiles in them and their order (same setting as Einstellungen › Mein Konto › Sender, Studios & Genre in the browser/app;
  // saved per profile on the server). OK on a logo switches it on/off; in "Eigene Reihenfolge" with "OK verschiebt" OK picks a logo up,
  // left/right moves it, OK (or Return) puts it down.
  var TO = null;  // {mode, act, net/stud/genre:[names], auto:{}, info:{}, rows:{}, tiles:{}, held:{list, i}, saveT}
  var TO_ROWS = [["net", "Sender", "networks"], ["stud", "Studios", "studios"], ["genre", "Genre", "genres"]];
  screens.tileorder = function () {
    render("tileorder", side("info") + '<div class="page pad" style="position:absolute;left:0;right:0;top:0"><h1>Sender, Studios &amp; Genre</h1><div id="tobox" class="msgbox">Lade…</div></div>', null, {focus: '[data-id="m-info"]'});
    api("GET", "/me/tile-order", null, function (err, d) {
      if (err || !d) return msg(err || "Fehler");
      TO = {mode: d.mode, act: "hide", auto: {}, info: {}, rows: {}, tiles: {}, held: null, saveT: null};
      for (var r = 0; r < TO_ROWS.length; r++) {
        var k = TO_ROWS[r][0], list = d[TO_ROWS[r][2]] || [];
        TO[k] = []; TO.info[k] = {};
        for (var i = 0; i < list.length; i++) { TO[k].push(list[i].name); TO.info[k][list[i].name] = list[i]; }
        TO.auto[k] = (d[TO_ROWS[r][2] + "_auto"] || TO[k]).slice();
      }
      var hr = d.hidden_rows || [], ht = d.hidden_tiles || [];
      for (var a = 0; a < hr.length; a++) TO.rows[hr[a]] = true;
      for (var b = 0; b < ht.length; b++) TO.tiles[ht[b]] = true;
      toRender('[data-id="to-row-net"]');
    });
  };
  function toNames(key) { return TO.mode === "manual" ? TO[key] : TO.auto[key]; }
  function toTrack(key) {
    var names = toNames(key), h = "";
    for (var i = 0; i < names.length; i++) {
      var t = TO.info[key][names[i]] || {name: names[i], count: 0}, held = TO.held && TO.held.list === key && TO.held.i === i, off = TO.tiles[key + ":" + names[i]];
      h += '<div class="tile f' + (t.logo ? "" : " nologo") + (held ? " held" : "") + (off ? " off" : "") + '" data-id="to-' + key + "-" + i + '" data-to="' + key + '" data-i="' + i + '">' +
        (t.logo ? '<div class="lg"><span><img src="' + esc(t.logo) + '" alt=""></span></div>' : "") +
        '<div class="tn">' + esc(t.name) + '</div><div class="tc">' + (t.count || 0) + "</div>" + (off ? '<div class="tooff">ausgeblendet</div>' : "") + (held ? '<div class="toarr">◀ ▶</div>' : "") + "</div>";
    }
    return h;
  }
  function toRender(fsel) {
    var el = $("tobox"); if (!el || !TO) return;
    var man = TO.mode === "manual", mv = man && TO.act === "move";
    var h = '<p class="big muted">Welche Reihen und Kacheln du auf deiner Startseite siehst und in welcher Reihenfolge – gilt für dein Profil auf allen Geräten.</p><div class="nbtns">';
    for (var r = 0; r < TO_ROWS.length; r++) {
      var on = !TO.rows[TO_ROWS[r][0]];
      h += '<span class="btn f' + (on ? " primary" : "") + '" data-id="to-row-' + TO_ROWS[r][0] + '" data-torow="' + TO_ROWS[r][0] + '">' + (on ? "✓ " : "✕ ") + TO_ROWS[r][1] + "</span>";
    }
    h += '</div><div class="nbtns"><span class="btn f' + (man ? "" : " primary") + '" data-id="to-auto" data-tomode="auto">' + (man ? "" : "✓ ") + 'Automatisch – die mit den meisten Titeln zuerst</span>' +
      '<span class="btn f' + (man ? " primary" : "") + '" data-id="to-manual" data-tomode="manual">' + (man ? "✓ " : "") + "Eigene Reihenfolge</span></div>";
    if (man) h += '<div class="nbtns"><span class="btn f' + (mv ? "" : " primary") + '" data-id="to-act-hide" data-toact="hide">' + (mv ? "" : "✓ ") + 'OK blendet ein/aus</span>' +
      '<span class="btn f' + (mv ? " primary" : "") + '" data-id="to-act-move" data-toact="move">' + (mv ? "✓ " : "") + "OK verschiebt</span></div>";
    h += '<p class="big muted">' + (mv ? "OK nimmt ein Logo auf, ◀ ▶ verschiebt es, OK legt es wieder ab. Neue kommen automatisch ans Ende." :
      "OK auf einem Logo blendet es ein oder aus. Neue Sender, Studios und Genres kommen automatisch dazu.") + "</p>";
    for (var l = 0; l < TO_ROWS.length; l++) {
      var k = TO_ROWS[l][0];
      h += '<h2 class="th' + (TO.rows[k] ? " rowoff" : "") + '" style="margin-bottom:34px">' + TO_ROWS[l][1] + (TO.rows[k] ? ' <span class="muted">– Reihe ausgeblendet</span>' : "") +
        (man ? ' <span class="btn small f" data-id="to-reset-' + k + '" data-toreset="' + k + '">Automatische Reihenfolge übernehmen</span>' : "") + "</h2>" +
        (TO[k].length ? '<div class="row tiles' + (TO.rows[k] ? " rowoff" : "") + '"><div class="track" id="to-track-' + k + '">' + toTrack(k) + "</div></div>" : '<p class="muted">Keine.</p>');
    }
    el.className = ""; el.innerHTML = h;
    bindTiles();
    var f = fsel ? screen.querySelector(fsel) : null;
    if (f) setFocus(f);
  }
  function toSave() {
    clearTimeout(TO.saveT);
    var hr = [], ht = [], k;
    for (k in TO.rows) if (TO.rows[k]) hr.push(k);
    for (k in TO.tiles) if (TO.tiles[k]) ht.push(k);
    var body = {tile_order: TO.mode, network_order: TO.net.slice(), studio_order: TO.stud.slice(), genre_order: TO.genre.slice(), hidden_rows: hr, hidden_tiles: ht};
    TO.saveT = setTimeout(function () { api("PUT", "/me/prefs", body, function (err) { toast(err ? err : "Gespeichert", err ? 6000 : 1500); }); }, 400);
  }
  function toAction(el) {
    if (el.getAttribute("data-tomode")) { TO.mode = el.getAttribute("data-tomode"); TO.held = null; toSave(); return toRender('[data-id="to-' + TO.mode + '"]'); }
    if (el.getAttribute("data-toact")) { TO.act = el.getAttribute("data-toact"); TO.held = null; return toRender('[data-id="to-act-' + TO.act + '"]'); }
    if (el.getAttribute("data-torow")) { var rk = el.getAttribute("data-torow"); TO.rows[rk] = !TO.rows[rk]; toSave(); return toRender('[data-id="to-row-' + rk + '"]'); }
    if (el.getAttribute("data-toreset")) {
      var k = el.getAttribute("data-toreset");
      TO[k] = TO.auto[k].slice(); TO.held = null; toSave();
      return toRender('[data-id="to-reset-' + k + '"]');
    }
    var key = el.getAttribute("data-to"), i = +el.getAttribute("data-i");
    if (TO.mode === "manual" && TO.act === "move") TO.held = TO.held ? null : {list: key, i: i};  // OK: pick up / put down
    else { var id = key + ":" + toNames(key)[i]; TO.tiles[id] = !TO.tiles[id]; toSave(); }
    toTrackRefresh(key, i);
  }
  function toTrackRefresh(key, at) {
    var tr = $("to-track-" + key); if (!tr) return;
    var i = TO.held ? TO.held.i : at != null ? at : +(focused && focused.getAttribute("data-i"));
    tr.innerHTML = toTrack(key); bindTiles();
    setFocus(tr.querySelector('[data-i="' + i + '"]'));
  }
  // left/right while a logo is held: it moves one place; up/down/Return put it down first
  function toKey(k) {
    if (!TO || !TO.held) return false;
    var h = TO.held, a = TO[h.list];
    if (k === K.LEFT || k === K.RIGHT) {
      var to = h.i + (k === K.RIGHT ? 1 : -1);
      if (to >= 0 && to < a.length) { a.splice(to, 0, a.splice(h.i, 1)[0]); h.i = to; toSave(); toTrackRefresh(h.list); }
      return true;
    }
    if (k === K.BACK || k === K.ESC) { var key = h.list; TO.held = null; toTrackRefresh(key); return true; }
    if (k === K.UP || k === K.DOWN) { var key2 = h.list; TO.held = null; toTrackRefresh(key2); return false; }
    return false;
  }

  // "Von diesem Gerät abmelden": press twice (no confirm dialogs on TVs), then the TV shows a new pairing code
  function signOut(el) {
    if (!el.getAttribute("data-sure")) { el.setAttribute("data-sure", "1"); el.textContent = "Wirklich abmelden? Nochmal OK"; return; }
    api("POST", "/auth/logout", {}, function () {
      token = null; me = null; store("token", null); store("picked_session", null); stack = [];
      showPair();
    });
  }

  // ready-made pictures only: nothing can be uploaded from a TV
  screens.avatars = function (args) {
    render("avatars", '<div class="page pad" style="position:absolute;left:0;right:0;top:0"><h1>' + (args && args.forNew ? "Ein Bild für „" + esc(NP.name) + "“" : args && args.forUser && NP.edit ? "Ein Bild für „" + esc(NP.edit.name) + "“" : "Profilbild wählen") + '</h1><div id="avbox" class="msgbox">Lade…</div></div>', null, {});
    api("GET", "/avatars/presets", null, function (err, groups) {
      if (err) return msg(err);
      var h = "";
      for (var g = 0; g < groups.length; g++) {
        h += '<h2 class="avh">' + esc(groups[g].group) + '</h2><div class="avgrid">';
        for (var i = 0; i < groups[g].items.length; i++) {
          var it = groups[g].items[i], url = it.url.indexOf("http") === 0 ? it.url : SERVER + it.url;
          if (it.url.indexOf("/api/") === 0) url += (url.indexOf("?") > 0 ? "&" : "?") + "token=" + encodeURIComponent(token);  // own photos need the login
          h += '<div class="avcell"><div class="avp f" data-id="av-' + g + "-" + i + '" data-preset="' + esc(it.id) + '" style="background-image:url(' + url + ')"></div>' + (it.label ? '<div class="avl">' + esc(it.label) + "</div>" : "") + "</div>";
        }
        h += "</div>";
      }
      var el = $("avbox"); el.className = ""; el.innerHTML = h + '<p class="muted">Eigene Fotos lädst du im Browser oder in der App hoch (Einstellungen › Profil).</p>';
      setFocus(screen.querySelector(".avgrid .avp"));
    });
  };
  function pickPreset(el) {
    var cur = stack[stack.length - 1];
    if (cur && cur.args && cur.args.forNew) { NP.preset = el.getAttribute("data-preset"); return go("npage"); }
    if (cur && cur.args && cur.args.forUser) {
      var own = cur.args.forUser === muid();
      return mapi("POST", own ? "/me/avatar/preset" : "/home/managed/" + cur.args.forUser + "/avatar/preset", {preset: el.getAttribute("data-preset")}, function (err) {
        if (err) return toast(err, 6000);
        toast("Profilbild geändert"); backToEdit();
      });
    }
    api("POST", "/me/avatar/preset", {preset: el.getAttribute("data-preset")}, function (err) {
      if (err) return toast(err);
      toast("Profilbild geändert"); back();
    });
  }

  // ------------------------------------------------------------ on-screen keyboard (search, profile names): a-z and 0-9 in six columns
  var KB_ROWS = ["abcdef", "ghijkl", "mnopqr", "stuvwx", "yz1234", "567890"];
  var KB_SPACE = '<svg viewBox="0 0 24 24" width="30" height="30"><path d="M5 10v4h14v-4" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  var KB_BS = '<svg viewBox="0 0 24 24" width="30" height="30"><path d="M8 5h12a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H8l-6-7zM12 9l5 5M17 9l-5 5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  function keyboard(names) {
    var h = '<div class="kb"><span class="kk wide f" data-id="k-sp" data-k=" ">' + KB_SPACE + '</span><span class="kk wide f" data-id="k-bs" data-k="\b">' + KB_BS + "</span>";
    var rows = names ? KB_ROWS.concat(["äöüß-."]) : KB_ROWS;
    for (var r = 0; r < rows.length; r++) for (var c = 0; c < rows[r].length; c++) { var ch = rows[r].charAt(c); h += '<span class="kk f" data-id="k-' + encodeURIComponent(ch) + '" data-k="' + esc(ch) + '">' + esc(ch) + "</span>"; }
    return h + "</div>";
  }
  function keyPress(el) {
    var k = el.getAttribute("data-k"), name = stack[stack.length - 1].name;
    if (name === "search") return searchType(k);
    if (name === "npname") return npType(k);
  }

  var searchTimer, SUG = null;
  screens.search = function (args) {
    render("search", side("search") + '<div class="srch">' + keyboard(false) + '<div class="sug" id="sug"></div>' +
      '<div class="page sres"><div class="sq" id="sq"></div><div class="tsug" id="tsug"></div><div id="res"></div></div></div>', null, {focus: args.q ? null : '[data-k="a"]'});
    showQuery(args.q || "");
    var ready = function () { if (!stack.length || stack[stack.length - 1].name !== "search") return; sugList(); if (args.q) runSearch(args.q); else sugItems(); };
    api("GET", "/search/suggest", null, function (err, s) { SUG = s || SUG || {genres: [], items: []}; ready(); });
  };
  function showQuery(q) { var el = $("sq"); if (el) el.innerHTML = q ? esc(q) + "<i></i>" : '<span class="sqph">Titel oder Genre eingeben</span><i></i>'; }
  function sugList() {
    var el = $("sug"); if (!el || !SUG) return;
    var h = ""; for (var i = 0; i < SUG.genres.length && i < 8; i++) h += '<span class="sg f" data-id="g' + i + '" data-genre="' + esc(SUG.genres[i]) + '">' + esc(SUG.genres[i]) + "</span>";
    el.innerHTML = h;
  }
  function sugItems() {
    var el = $("res"); if (!el || !SUG) return;
    el.innerHTML = SUG.items.length ? "<h2>Suchempfehlungen für dich</h2>" + grid(SUG.items) : "";
  }
  function grid(items) { var h = '<div class="grid sgrid">'; for (var i = 0; i < items.length; i++) h += card(items[i]); return h + "</div>"; }
  function searchType(k) {
    var a = stack[stack.length - 1].args, q = a.q || "";
    q = k === "\b" ? q.slice(0, -1) : (q + k).replace(/^\s+/, "");
    a.q = q; showQuery(q);
    clearTimeout(searchTimer);
    searchTimer = setTimeout(function () { if (q.replace(/\s/g, "").length >= 2) runSearch(q); else { if ($("tsug")) $("tsug").innerHTML = ""; sugItems(); } }, 400);
  }
  function pickGenre(el) { var a = stack[stack.length - 1].args; a.q = el.getAttribute("data-genre"); showQuery(a.q); runSearch(a.q); }
  function pickPerson(el) { var a = stack[stack.length - 1].args; a.q = el.getAttribute("data-person"); showQuery(a.q); runSearch(a.q); }  // the actor's films and shows
  function runSearch(q) {
    api("GET", "/search/typeahead?q=" + encodeURIComponent(q), null, function (e2, ta) {  // titles and people to jump to
      var el = $("tsug"); if (!el || e2 || !ta) return;
      var h = "", i;
      for (i = 0; i < ta.titles.length; i++) h += '<span class="tch f" data-id="tt' + ta.titles[i].id + '" data-item="' + ta.titles[i].id + '" data-type="' + ta.titles[i].type + '">' + (ta.titles[i].type === "show" ? MICON.tv : MICON.movie) + esc(ta.titles[i].title) + "</span>";
      for (i = 0; i < ta.people.length; i++) h += '<span class="tch f" data-id="tp' + i + '" data-person="' + esc(ta.people[i].name) + '">' + MICON.profile + esc(ta.people[i].name) + "</span>";
      el.innerHTML = h;
    });
    // shows=1: a matching episode brings its series instead of a row "Folgen"; films & series, music and other videos
    // each under their own heading, so a song is not mistaken for a film (user wish 2026-11-30)
    api("GET", "/search?shows=1&q=" + encodeURIComponent(q), null, function (err, items) {
      if (err || !$("res")) return;
      var groups = [["Filme & Serien", MICON.movie, /^(movie|show)$/, []], ["Musik", MICON.music, /^(artist|album|track)$/, []], ["Videos", MICON.photo, /./, []]], i, g;
      for (i = 0; i < items.length; i++) for (g = 0; g < groups.length; g++) if (groups[g][2].test(items[i].type)) { groups[g][3].push(items[i]); break; }
      var h = "";
      for (g = 0; g < groups.length; g++) if (groups[g][3].length) h += '<h2 class="sgh">' + groups[g][1] + groups[g][0] + " <span class=\"muted\">" + groups[g][3].length + "</span></h2>" + grid(groups[g][3]);
      $("res").innerHTML = h || '<p class="big muted">Keine Treffer für „' + esc(q) + "“.</p>";
    });
  }

  // ------------------------------------------------------------ new profile: name → picture → age rating → PIN → create
  var NP = {name: "", preset: null, age: "", pin: "", edit: null};  // edit: {id, own, managed, name} while an existing profile is changed
  var PENCIL = '<svg viewBox="0 0 24 24" width="34" height="34"><path d="M4 20l1-4L16 5l3 3L8 19zM14 7l3 3" fill="currentColor"/></svg>';
  var AGES = [["", "Alles – keine Einschränkung (auch FSK 18)"], ["0", "nur FSK 0 – „freigegeben ohne Altersbeschränkung“"], ["6", "bis FSK 6"], ["12", "bis FSK 12"], ["14", "bis 14 (AT)"], ["16", "bis FSK 16"], ["18", "bis FSK 18"]];
  screens.npname = function () {
    render("npname", '<div class="np"><h1>' + (NP.rename ? "„" + esc(NP.edit.name) + "“ ist nicht mehr erlaubt – bitte neuen Namen wählen" : NP.edit ? "Neuer Name für „" + esc(NP.edit.name) + "“" : "Wie soll das Profil heißen?") + '</h1><div class="npname" id="npname"></div>' + keyboard(true) +
      '<div class="nbtns"><span class="btn primary f" data-id="np-next" data-np="next">' + (NP.edit ? "Speichern" : "Weiter") + '</span></div></div>', null, {focus: NP.name ? '[data-np="next"]' : '[data-k="a"]'});
    npShow();
  };
  function npShow() { var el = $("npname"); if (el) el.innerHTML = NP.name ? esc(NP.name) + "<i></i>" : '<span class="sqph">Name</span><i></i>'; }
  function npType(k) {
    if (k === "\b") NP.name = NP.name.slice(0, -1);
    else if (NP.name.length < 40) {
      var prev = NP.name.charAt(NP.name.length - 1);
      if (k === " " && (!NP.name || prev === " ")) return;
      NP.name += (!NP.name || prev === " ") ? k.toUpperCase() : k;  // names start with a capital, like the big streaming apps
    }
    npShow();
  }
  function npAction(a) {
    if (a === "next") {
      if (!NP.name.replace(/\s/g, "")) return toast("Bitte zuerst einen Namen eingeben.");
      NP.name = NP.name.replace(/\s+$/, "");
      if (NP.rename) return api("POST", "/me/rename", {name: NP.name}, function (err) { if (err) return toast(err, 6000); toast("Name geändert"); NP.rename = false; start(true); });
      if (NP.edit && NP.edit.managed) return saveManaged(NP.edit.id, {name: NP.name}, "Name geändert");
      if (NP.edit) return mapi("PUT", "/me/profile", {full_name: NP.name}, function (err) { if (err) return toast(err, 6000); if (!MT) me.display_name = NP.name; toast("Name geändert"); backToEdit(); });
      return go("avatars", {forNew: true});
    }
    if (a === "nopin") { NP.pin = ""; return npCreate(); }
    if (a === "pin") return go("pin", {forNew: true, name: NP.name});
  }
  screens.npage = function () {
    var h = '<div class="np"><h1>Was darf „' + esc(NP.edit ? NP.edit.name : NP.name) + '“ sehen?</h1><div class="opts">';
    var curIdx = 0;
    for (var i = 0; i < AGES.length; i++) { if (NP.age === AGES[i][0]) curIdx = i; h += '<div class="opt f' + (NP.age === AGES[i][0] ? " cur" : "") + '" data-id="age' + i + '" data-age="' + AGES[i][0] + '">' + AGES[i][1] + "</div>"; }
    render("npage", h + '</div><p class="big muted" style="text-align:center">Mediatheken und weitere Einstellungen gibt es im Browser unter Einstellungen › Laterna Home.</p></div>', null, {focus: '[data-id="age' + curIdx + '"]'});
  };
  // ------------------------------------------------------------ edit an existing profile: name, picture, age rating, PIN, delete
  function ageLabel(v) { var k = v == null ? "" : String(v); for (var i = 0; i < AGES.length; i++) if (AGES[i][0] === k) return AGES[i][1]; return AGES[0][1]; }
  screens.npedit = function (args) {
    render("npedit", '<div class="np"><div class="msgbox">Lade…</div></div>');
    mapi("GET", "/home/users", null, function (err, users) {
      var u = null; for (var i = 0; users && i < users.length; i++) if (users[i].id === args.user) u = users[i];
      if (err || !u) { toast(err || "Profil nicht gefunden"); return back(); }
      handlers.editUser = u;
      var full = !!u.can_manage;
      var opt = function (k, label, sub) { return '<div class="opt f" data-id="ed-' + k + '" data-ed="' + k + '">' + label + (sub ? '<span class="osub">' + esc(sub) + "</span>" : "") + "</div>"; };
      var h = '<div class="np"><h1>„' + esc(u.display_name) + '“ bearbeiten</h1><div class="opts">' + opt("name", "Name ändern", u.display_name) + opt("pic", "Bild ändern", "");
      if (full) h += opt("age", "Altersfreigabe", ageLabel(u.max_age)) + (u.has_pin ? opt("pin", "PIN ändern", "") + opt("nopin", "PIN entfernen", "") : opt("pin", "PIN festlegen", "ohne PIN")) + opt("del", "Profil löschen", "");
      h += "</div>" + (full ? "" : '<p class="big muted" style="text-align:center">Passwort, E-Mail und mehr änderst du im Browser unter Einstellungen › Mein Konto.</p>') + "</div>";
      render("npedit", h);
    });
  };
  function editAction(k) {
    var u = handlers.editUser; if (!u) return;
    NP.edit = {id: u.id, own: u.id === muid(), managed: !!u.can_manage, name: u.display_name};
    if (k === "name") { NP.name = u.display_name || ""; return go("npname"); }
    if (k === "pic") return go("avatars", {forUser: u.id});
    if (k === "age") { NP.age = u.max_age == null ? "" : String(u.max_age); return go("npage"); }
    if (k === "pin") return go("pin", {forEdit: u.id, name: u.display_name});
    if (k === "nopin") return saveManaged(u.id, {pin: ""}, "PIN entfernt");
    if (k === "del") return go("npdel", {user: u.id, name: u.display_name});
  }
  function saveManaged(id, body, msg) {
    mapi("PUT", "/home/managed/" + id, body, function (err) { if (err) return toast(err, 6000); toast(msg); backToEdit(); });
  }
  // after a change: back to the edit list (it loads the profile again); the finished step disappears from the history
  function backToEdit() {
    while (stack.length > 1 && stack[stack.length - 1].name !== "npedit") stack.pop();
    var s = stack[stack.length - 1]; screens[s.name](s.args);
  }
  screens.npdel = function (args) {
    var self = me && args.user === me.id, owner = handlers.hhOwner ? handlers.hhOwner.display_name : "";
    render("npdel", '<div class="np"><h1>Profil „' + esc(args.name) + '“ löschen?</h1><p class="big muted" style="text-align:center">Verlauf, Merkliste und Bewertungen dieses Profils gehen verloren.' +
      (self ? '<br>Der Fernseher ist gerade mit diesem Profil angemeldet' + (owner ? " und läuft danach mit „" + esc(owner) + "“ weiter." : ".") : "") + '</p>' +
      '<div class="nbtns"><span class="btn f" data-id="del-no" data-del="no">Abbrechen</span><span class="btn primary f" data-id="del-yes" data-del="yes">Ja, löschen</span></div></div>', null, {focus: '[data-id="del-no"]'});
  };
  function deleteProfile(answer) {
    if (answer !== "yes") return back();
    var a = stack[stack.length - 1].args, self = me && a.user === me.id;
    mapi("DELETE", "/home/managed/" + a.user, null, function (err) {
      if (err) return toast(err, 6000);
      toast("Profil „" + a.name + "“ gelöscht");
      // the deleted profile was the one signed in on this TV: its session is gone, so the TV goes on with the owner's session
      if (self && MT) { token = MT; store("token", token); MT = null; MTuid = null; return start(true); }
      stack = []; go("profiles", {force: true, manage: true});
    });
  }
  screens.nppin = function () {
    render("nppin", '<div class="np"><h1>Soll „' + esc(NP.name) + '“ eine PIN bekommen?</h1><p class="big muted" style="text-align:center">Mit PIN kann niemand sonst zu diesem Profil wechseln.</p>' +
      '<div class="nbtns"><span class="btn primary f" data-id="np-nopin" data-np="nopin">Ohne PIN anlegen</span><span class="btn f" data-id="np-pin" data-np="pin">PIN festlegen (4 Ziffern)</span></div></div>', null, {focus: '[data-np="nopin"]'});
  };
  function npCreate() {
    var body = {name: NP.name, max_age: NP.age === "" ? null : +NP.age, block_unrated: false, pin: NP.pin || null};
    mapi("POST", "/home/managed", body, function (err, d) {
      if (err) { toast(err, 6000); return; }
      var finish = function () { toast("Profil „" + NP.name + "“ angelegt"); NP = {name: "", preset: null, age: "", pin: "", edit: null}; stack = []; go("profiles", {force: true}); };
      if (NP.preset) mapi("POST", "/home/managed/" + d.id + "/avatar/preset", {preset: NP.preset}, finish); else finish();
    });
  }

  screens.detail = function (args) {
    // the side menu stays on the detail page too: from a chain of recommendations ← reaches it at once (user wish 2026-11-25)
    render("detail", side("") + '<div class="page" style="position:absolute;left:0;right:0;top:0"><div class="msgbox">Lade…</div></div>');
    api("GET", "/items/" + args.id, null, function (err, it) {
      if (err) return msg(err);
      var ex = it.extra || {}, isShow = it.type === "show" || it.type === "season", p = it.progress;
      var pos = p && !p.watched && p.position > 30 ? p.position : 0, next = it.up_next;
      var facts = [fskOf(it) ? '<span class="fsk">' + esc(fsk(fskOf(it))) + "</span>" : "", it.year, dur(it.duration), (it.genres || "").split(",").slice(0, 3).join(", "),
                   it.season_count ? it.season_count + " Staffel" + (it.season_count > 1 ? "n" : "") : "", it.rating ? "TMDB " + Math.round(it.rating * 10) + " %" : ""];
      var f = []; for (var i = 0; i < facts.length; i++) if (facts[i]) f.push("<span>" + facts[i] + "</span>");
      var btns = "";
      if (!isShow) {
        btns += '<span class="btn primary f" data-id="b-play" data-act="play" data-t="' + Math.floor(pos) + '">▶ ' + (pos ? "Fortsetzen (" + clock(pos) + ")" : "Abspielen") + "</span>";
        if (pos) btns += '<span class="btn f" data-id="b-start" data-act="play" data-t="0">Von vorne</span>';
      } else if (next) {
        btns += '<span class="btn primary f" data-id="b-next" data-act="playid" data-play="' + next.id + '" data-t="' + Math.floor(next.position > 30 ? next.position : 0) + '">▶ ' + (next.position > 30 ? "Fortsetzen" : "Abspielen") + " S" + next.season_number + " F" + epNum(next) + "</span>";
      }
      if (it.type === "movie" || it.type === "show" || it.type === "video") btns += '<span class="btn f" data-id="b-wl" data-act="wl">' + (it.in_watchlist ? "✓ Gemerkt" : "＋ Merken") + "</span>";
      if (it.type === "movie" || it.type === "show") btns += '<span class="btn f" data-id="b-trailer" data-act="trailer">' + TRAILER_ICON + "Trailer</span>";
      btns += '<span class="btn f" data-id="b-seen" data-act="seen" data-v="' + (p && p.watched || (isShow && it.episode_count && !it.unwatched_count) ? 0 : 1) + '">' + (p && p.watched || (isShow && it.episode_count && !it.unwatched_count) ? "Als ungesehen markieren" : "Als gesehen markieren") + "</span>";
      var h = '<div class="backdrop" style="' + bg(it.backdrop_url || it.thumb_url) + '"></div><div class="detail"><div class="dtop">' +
        '<div class="dposter" style="' + bg(it.poster_url || it.thumb_url) + '"></div><div class="dmeta">' +
        (it.show ? '<div class="muted big">' + esc(it.show.title) + "</div>" : "") +
        "<h1>" + (it.type === "episode" ? "S" + it.season_number + " F" + epNum(it) + " · " : "") + esc(it.title) + replacementBadge(it) + "</h1>" + replacementNote(it) + '<div class="facts">' + f.join("") + "</div>" + (it.audio_langs ? '<div class="dlangs">' + langsLine(String(it.audio_langs).split(",").slice(0, 5).join(",")) + (String(it.audio_langs).split(",").length > 5 ? '<span class="lang more">+' + (String(it.audio_langs).split(",").length - 5) + " weitere</span>" : "") + "</div>" : "") + wrongTagLine(it.streams) + missingLine(it.incomplete_detail) +
        '<div class="ov">' + esc(it.overview || "") + "</div>" + btns + "</div></div><div id='more'></div></div>";
      var page = screen.querySelector(".page"); page.innerHTML = h; page.style.top = "0px";
      handlers.detailItem = it;
      var ml = it.library_id ? screen.querySelector('[data-id="m-lib' + it.library_id + '"]') : null;
      if (ml) ml.className += " cur";
      var cur = stack[stack.length - 1], want = findFocus(cur);
      setFocus(want || screen.querySelector(".btn"));
      if (it.type === "show" || it.type === "movie") {
        // tabs like the big streaming apps: (Folgen) · Empfehlungen · Details  (Trailer: eigener Knopf oben, wie im Web)
        var tabs = it.type === "show" ? [["folgen", "Folgen"]] : [];
        tabs.push(["empf", "Empfehlungen"], ["details", "Details"]);
        if (!args.tab) args.tab = tabs[0][0];
        var th = '<div class="dtabs">';
        for (var t = 0; t < tabs.length; t++) th += '<span class="dtab f' + (tabs[t][0] === args.tab ? " on" : "") + '" data-id="tab-' + tabs[t][0] + '" data-tab="' + tabs[t][0] + '">' + tabs[t][1] + "</span>";
        $("more").insertAdjacentHTML("beforebegin", th + "</div>");
        detailPane(it, args);
      } else if (it.type === "season") {
        loadEpisodes(it.id);
        if ((ex.cast || []).length) $("more").insertAdjacentHTML("beforeend", castRow(ex.cast));
      } else if ((ex.cast || []).length) {
        $("more").insertAdjacentHTML("afterbegin", castRow(ex.cast));
      }
    });
  };
  function castRow(cast) {
    var h = '<h2>Besetzung</h2><div class="row" style="height:330px"><div class="track">';
    for (var k = 0; k < Math.min(20, cast.length); k++) {
      var pp = cast[k];
      h += '<div class="card f" data-id="p' + k + '" style="width:200px"><div class="img" style="width:200px;height:200px;border-radius:50%;' + bg(pp.photo) + '"></div><div class="t">' + esc(pp.name) + '</div><div class="s">' + esc(pp.role || "") + "</div></div>";
    }
    return h + "</div></div>";
  }
  var relCache = {};
  var TRAILER_ICON = '<svg class="bico" viewBox="0 0 24 24" width="30" height="30"><path d="M4 9.5h16v9a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 18.5z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/><path d="M3.6 9.3 3 6.9a1.4 1.4 0 0 1 1-1.7l12.6-3.2a1.4 1.4 0 0 1 1.7 1l.6 2.4z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/><path d="M7.4 4.6l2.4 3.4M11.8 3.5l2.4 3.4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><path d="M10.3 12.3v5l4.2-2.5z" fill="currentColor"/></svg>';
  function detailPane(it, args) {
    var more = $("more"), ex = it.extra || {};
    if (!more) return;
    if (args.tab === "folgen") {
      var seasons = []; for (var s = 0; s < it.children.length; s++) if (it.children[s].type === "season") seasons.push(it.children[s]);
      var next = it.up_next, cs = args.season || (next && next.season_number) || (seasons[0] && seasons[0].season_number);
      var chips = '<div class="chips">'; for (var c = 0; c < seasons.length; c++) chips += '<span class="chip f' + (seasons[c].season_number === cs ? " cur" : "") + '" data-id="s' + seasons[c].id + '" data-season="' + seasons[c].season_number + '" data-sid="' + seasons[c].id + '">' + esc(seasons[c].title) + incHtml(seasons[c].incomplete, "incomplete chipw") + (seasons[c].episode_count ? '<i class="cfsk">' + seasons[c].episode_count + (seasons[c].episode_count === 1 ? " Folge" : " Folgen") + "</i>" : "") + "</span>";  // number of episodes instead of the age rating (user wish 2026-12-20)
      var sel = null; for (var x = 0; x < seasons.length; x++) if (seasons[x].season_number === cs) sel = seasons[x];
      // the chosen season as a whole: "Staffel 2 als gesehen markieren" (the button at the top marks the whole series)
      if (sel && sel.episode_count) {
        var sw = !sel.unwatched_count;
        chips += '<span class="chip f seasonw" data-id="sw' + sel.id + '" data-seens="' + sel.id + '" data-v="' + (sw ? 0 : 1) + '">' + (sw ? "Staffel " + sel.season_number + " als ungesehen markieren" : "✓ Staffel " + sel.season_number + " als gesehen markieren") + "</span>";
      }
      more.innerHTML = chips + '</div><div id="eps"></div>';
      if (sel) loadEpisodes(sel.id);
      return;
    }
    if (args.tab === "details") {
      var crew = function (role) { var o = []; for (var i = 0; i < (ex.crew || []).length; i++) if (ex.crew[i].role === role) o.push(esc(ex.crew[i].name)); return o.join(", "); };
      var actors = []; for (var a = 0; a < Math.min(8, (ex.cast || []).length); a++) actors.push(esc(ex.cast[a].name));
      var facts = [["Laufzeit", it.type === "movie" ? dur(it.duration || (ex.runtime || 0) * 60) : ""], [it.type === "show" ? "Erstausstrahlung" : "Erscheinungsjahr", it.year || ""],
        ["Staffeln", it.type === "show" && it.season_count ? it.season_count + " · " + (it.episode_count || 0) + " Folgen" : ""], ["Altersfreigabe", fskOf(it) ? esc(fsk(fskOf(it))) : ""],
        ["Genre", esc((it.genres || "").split(",").join(", "))], [it.type === "show" ? "Idee" : "Regie", crew(it.type === "show" ? "Idee" : "Regie")], ["Drehbuch", crew("Drehbuch")],
        ["Darsteller", actors.join(", ")], ["Studio", esc(ex.studio || "")], ["Sender", ex.network && ex.network !== ex.studio ? esc(ex.network) : ""],
        ["Bewertung", it.rating ? "TMDB " + Math.round(it.rating * 10) + " %" : ""]];
      var dl = ""; for (var f = 0; f < facts.length; f++) if (facts[f][1]) dl += "<dt>" + facts[f][0] + "</dt><dd>" + facts[f][1] + "</dd>";
      more.innerHTML = '<div class="dinfo"><div class="dinfo-ov">' + esc(it.overview || "") + "</div><dl>" + dl + "</dl></div>" + ((ex.cast || []).length ? castRow(ex.cast) : "");
      return;
    }
    var fill = function (r) {
      if (!$("more") || handlers.detailItem !== it || args.tab === "folgen" || args.tab === "details") return;
      var h = "", i;
      if (args.tab === "empf") {
        if (!r.items.length) h = '<div class="muted big">Keine passenden Titel in deinen Mediatheken.</div>';
        for (i = 0; i < r.items.length; i += 7) h += '<div class="row"><div class="track">' + r.items.slice(i, i + 7).map(function (x) { return card(x, false); }).join("") + "</div></div>";
      } else {
        if (!r.extras.length) h = '<div class="muted big">Keine Extras gefunden.</div>';
        for (i = 0; i < r.extras.length; i += 4) {
          h += '<div class="row wide"><div class="track">';
          for (var j = i; j < Math.min(i + 4, r.extras.length); j++) {
            var v = r.extras[j];
            h += '<div class="card wide f" data-id="x' + j + '" data-x="' + j + '"><div class="img" style="' + (v.thumb ? bg(v.thumb) : "") + '"><div class="xplay">▶</div></div><div class="t">' + esc(v.name) + '</div><div class="s">' + esc(v.type) + (v.local ? " · lokal" : v.lang && v.lang !== "de" ? " · " + esc(String(v.lang).toUpperCase()) : "") + "</div></div>";
          }
          h += "</div></div>";
        }
      }
      $("more").innerHTML = h;
    };
    if (relCache[it.id]) return fill(relCache[it.id]);
    more.innerHTML = '<div class="muted big">Lade…</div>';
    api("GET", "/items/" + it.id + "/related", null, function (err, r) {
      if (err) { if ($("more")) $("more").innerHTML = '<div class="muted big">' + esc(err) + "</div>"; return; }
      relCache[it.id] = r; fill(r);
    });
  }
  // Extras: local trailers play through AVPlay like the films - the HTML5 <video> of the Samsung TVs stayed at 0:00 with
  // these MP4 files (index at the end of the file) and its controls cannot be reached with the remote. YouTube extras
  // still open the embedded player.
  var XT = null;  // the trailer that is playing: {paused}
  screens.xvideo = function (args) {
    var v = args.v;
    if (v.local && av) {
      render("xvideo", '<div class="xvideo xav"><div id="xmsg" class="xmsg">Trailer wird geladen …</div>' +
        '<span class="btn f xclose" data-id="x-close" data-xclose="1">Zurück</span></div>', null, {focus: '[data-id="x-close"]'});
      $("screen").style.background = "transparent"; document.body.style.background = "transparent"; document.documentElement.style.background = "transparent";
      var cur = XT = {paused: false};
      var msg = function (t) { if (XT !== cur) return; var m = $("xmsg"); if (m) { m.textContent = t; m.style.display = t ? "block" : "none"; } };
      var fail = function (e) { msg("Der Trailer lässt sich nicht abspielen (" + e + ")."); };
      try {
        try { av.stop(); av.close(); } catch (e) {}
        $("av-player").style.display = "block";
        // as a Matroska stream: AVPlay of the 2016 TV gave up on the MP4 (index at the end of the file) with UNKNOWN_ERROR
        av.open(SERVER + v.url + "?remux=1&token=" + encodeURIComponent(token || ""));
        av.setDisplayRect(0, 0, window.innerWidth || 1920, window.innerHeight || 1080);
        try { av.setDisplayMethod("PLAYER_DISPLAY_MODE_LETTER_BOX"); } catch (e) {}
        av.setListener({
          onbufferingstart: function () {}, onbufferingcomplete: function () {},
          oncurrentplaytime: function () { msg(""); },
          onstreamcompleted: function () { if (XT === cur && stack.length && stack[stack.length - 1].name === "xvideo") { stopTrailer(); back(); } },
          onerror: fail
        });
        av.prepareAsync(function () { if (XT !== cur) return; try { av.play(); } catch (e) { fail(e); } }, fail);
      } catch (e) { fail(e); }
      return;
    }
    render("xvideo", '<div class="xvideo">' + (v.local ? '<video src="' + SERVER + v.url + "?token=" + encodeURIComponent(token || "") + '" autoplay controls></video>'
      : '<iframe src="https://www.youtube-nocookie.com/embed/' + encodeURIComponent(v.key) + '?autoplay=1&rel=0" allow="autoplay; fullscreen" allowfullscreen></iframe>') +
      '<span class="btn f xclose" data-id="x-close" data-xclose="1">Zurück</span></div>', null, {focus: '[data-id="x-close"]'});
  };
  function stopTrailer() {
    if (!XT) return;
    XT = null;
    try { av.stop(); av.close(); } catch (e) {}
    $("av-player").style.display = "none"; $("screen").style.background = ""; document.body.style.background = ""; document.documentElement.style.background = "";
  }
  function trailerPause(want) {
    if (!XT) return;
    var p = want === undefined ? !XT.paused : want;
    try { if (p) av.pause(); else av.play(); XT.paused = p; } catch (e) {}
  }
  // Classic Doctor Who: the BBC wiped the original - official animation or reconstruction (same badge as the web app)
  var REPLACEMENT = {
    animation: ["Animation", "Das Original dieser Folge hat die BBC gelöscht. Zu sehen ist die offizielle Animation mit dem erhaltenen Originalton."],
    reconstruction: ["Rekonstruktion", "Das Original dieser Folge hat die BBC gelöscht. Zu sehen ist eine Rekonstruktion aus Standbildern mit dem erhaltenen Originalton."]};
  function replacementBadge(e) {
    var r = REPLACEMENT[e && e.replacement];
    return r ? '<span class="repl ' + e.replacement + '">' + r[0] + "</span>" : "";
  }
  function replacementNote(e) {
    var r = REPLACEMENT[e && e.replacement];
    return r ? '<p class="repnote">' + r[1] + "</p>" : "";
  }
  function loadEpisodes(seasonId) {
    api("GET", "/items?parent_id=" + seasonId + "&sort=episode", null, function (err, eps) {
      if (err || !$("eps")) return;
      var h = "";
      for (var i = 0; i < eps.length; i++) {
        var e = eps[i], p = e.progress, pct = p && !p.watched && e.duration ? Math.min(100, p.position / e.duration * 100) : 0;
        var episodeNumber = epNum(e);
        h += '<div class="eprow"><div class="ep f" data-id="e' + e.id + '" data-play="' + e.id + '" data-t="' + (p && !p.watched && p.position > 30 ? Math.floor(p.position) : 0) + '"><div class="th" style="' + bg(e.backdrop_url || e.thumb_url) + '">' + flagsHtml(e.audio_langs) +
          (p && p.watched ? '<div class="watched">✓</div>' : "") + (pct ? '<div class="bar"><i style="width:' + pct + '%"></i></div>' : "") + '</div><div class="tx"><b>' + episodeNumber + ". " + esc(e.title) + replacementBadge(e) + '</b> <span class="muted" style="font-size:22px">' + dur(e.duration) +
          "</span><p>" + esc(e.overview || "") + "</p></div></div>" + epWatchBtn(e.id, !!(p && p.watched)) + "</div>";
      }
      $("eps").innerHTML = h;
    });
  }
  // round tick right of every episode (→ from the episode): OK marks it as watched / not watched - same as the web app
  function epWatchBtn(id, on) {
    return '<div class="epw f' + (on ? " on" : "") + '" data-id="w' + id + '" data-epw="' + id + '"><span>✓</span></div>';
  }
  function epWatchToggle(el) {
    if (el.getAttribute("data-busy")) return;
    var id = el.getAttribute("data-epw"), on = !/\bon\b/.test(el.className);
    el.setAttribute("data-busy", "1");
    api("POST", "/items/" + id + "/watched?value=" + on, {}, function (err) {
      el.removeAttribute("data-busy");
      if (err) return toast(err, 5000);
      el.className = el.className.replace(/\s*\bon\b/g, "") + (on ? " on" : "");
      var ep = screen.querySelector('[data-id="e' + id + '"]'), th = ep && ep.querySelector(".th");
      if (th) {
        var old = th.querySelectorAll(".watched,.bar");
        for (var i = 0; i < old.length; i++) old[i].parentNode.removeChild(old[i]);
        if (on) th.insertAdjacentHTML("beforeend", '<div class="watched">✓</div>');
        ep.setAttribute("data-t", "0");
      }
      toast(on ? "Als gesehen markiert" : "Als ungesehen markiert", 1800);
    });
  }
  function detailAction(el) {
    var it = handlers.detailItem, act = el.getAttribute("data-act");
    if (el.getAttribute("data-tab")) { var a = stack[stack.length - 1].args; a.tab = el.getAttribute("data-tab"); var tb = screen.querySelectorAll(".dtab"); for (var q = 0; q < tb.length; q++) tb[q].className = "dtab f" + (tb[q] === el ? " on" : ""); return detailPane(it, a); }
    if (el.getAttribute("data-x")) return go("xvideo", {v: relCache[it.id].extras[+el.getAttribute("data-x")]});
    if (el.getAttribute("data-seens")) {
      var sv = el.getAttribute("data-v") === "1";
      return api("POST", "/items/" + el.getAttribute("data-seens") + "/watched?value=" + sv, {}, function (err) {
        if (err) return toast(err, 5000);
        toast(sv ? "Staffel als gesehen markiert" : "Staffel als ungesehen markiert", 1800);
        stack[stack.length - 1].focusId = el.getAttribute("data-id"); screens.detail(stack[stack.length - 1].args);
      });
    }
    if (el.getAttribute("data-season")) { stack[stack.length - 1].args.season = +el.getAttribute("data-season"); stack[stack.length - 1].focusId = el.getAttribute("data-id"); return screens.detail(stack[stack.length - 1].args); }
    if (el.getAttribute("data-play")) return go("play", {id: +el.getAttribute("data-play"), t: +el.getAttribute("data-t") || 0});
    if (act === "play") return go("play", {id: it.id, t: +el.getAttribute("data-t") || 0});
    if (act === "trailer") {
      var startTrailer = function (r) {
        var x = r.extras || [], pick = null, k;
        for (k = 0; k < x.length && !pick; k++) if (x[k].local) pick = x[k];
        for (k = 0; k < x.length && !pick; k++) if (/trailer|teaser/i.test(x[k].type || "")) pick = x[k];
        if (!pick && x.length) pick = x[0];
        if (!pick) return toast("Kein Trailer gefunden");
        go("xvideo", {v: pick});
      };
      if (relCache[it.id]) return startTrailer(relCache[it.id]);
      toast("Trailer wird gesucht …", 1500);
      return api("GET", "/items/" + it.id + "/related", null, function (err, r) { if (err) return toast(err); relCache[it.id] = r; startTrailer(r); });
    }
    if (act === "wl") return api(it.in_watchlist ? "DELETE" : "POST", "/items/" + it.id + "/watchlist", null, function () { stack[stack.length - 1].focusId = "b-wl"; screens.detail(stack[stack.length - 1].args); });
    if (act === "seen") return api("POST", "/items/" + it.id + "/watched?value=" + (el.getAttribute("data-v") === "1"), {}, function () { stack[stack.length - 1].focusId = "b-seen"; screens.detail(stack[stack.length - 1].args); });
  }

  // ------------------------------------------------------------ player (Samsung AVPlay, HTML5 video as fallback)
  var P = null;
  var av = null; try { av = window.webapis && webapis.avplay; } catch (e) { av = null; }
  screens.play = function (args) {
    stopPlayer();
    render("play", '<div id="pl" class="pl osd">' +
      '<div class="spinner" id="spin"></div><div id="pframe"></div><div id="pshade"></div>' +
      '<div id="sub" style="position:absolute;left:0;right:0;bottom:150px;text-align:center;white-space:pre-line;font-size:44px;text-shadow:0 0 8px #000,0 0 3px #000"></div>' +
      '<div id="osdtop"><span class="pico f" data-id="c-back" data-c="back"><svg viewBox="0 0 24 24" width="40" height="40"><path d="M19 12H5M11 6l-6 6 6 6" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg></span><span class="pico f" data-id="c-restart" data-c="restart"><svg viewBox="0 0 24 24" width="40" height="40"><path d="M4 12a8 8 0 1 0 2.3-5.6M4 4v4.6h4.6" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg></span>' +
      '<div class="ptitle"><b id="ptshow"></b><span id="ptep"></span></div></div>' +
      '<div id="pinfo"><h1 id="pbig"></h1><p id="pover"></p><div class="rates"><span class="pchip f" data-id="r-1" data-c="rate:1"><svg viewBox="0 0 24 24" width="26" height="26" style="vertical-align:-5px;margin-right:6px"><path transform="rotate(180 12 12)" d="M2 10h4v11H2zM8 21V10l4-8c1.4 0 2.6 1.1 2.6 2.5 0 .3 0 .6-.1.8L13.6 9H19c1.2 0 2.1 1 2 2.2l-1.2 7.5A2.5 2.5 0 0 1 17.3 21H8z" fill="currentColor"/></svg> Nichts für mich</span>' +
      '<span class="pchip f" data-id="r-4" data-c="rate:4"><svg viewBox="0 0 24 24" width="26" height="26" style="vertical-align:-5px;margin-right:6px"><path d="M2 10h4v11H2zM8 21V10l4-8c1.4 0 2.6 1.1 2.6 2.5 0 .3 0 .6-.1.8L13.6 9H19c1.2 0 2.1 1 2 2.2l-1.2 7.5A2.5 2.5 0 0 1 17.3 21H8z" fill="currentColor"/></svg> Gefällt mir</span><span class="pchip f" data-id="r-5" data-c="rate:5"><svg viewBox="0 0 24 24" width="26" height="26" style="vertical-align:-5px;margin-right:6px"><path d="M2 10h4v11H2zM8 21V10l4-8c1.4 0 2.6 1.1 2.6 2.5 0 .3 0 .6-.1.8L13.6 9H19c1.2 0 2.1 1 2 2.2l-1.2 7.5A2.5 2.5 0 0 1 17.3 21H8z" fill="currentColor"/></svg><svg viewBox="0 0 24 24" width="26" height="26" style="vertical-align:-5px;margin-right:6px"><path d="M2 10h4v11H2zM8 21V10l4-8c1.4 0 2.6 1.1 2.6 2.5 0 .3 0 .6-.1.8L13.6 9H19c1.2 0 2.1 1 2 2.2l-1.2 7.5A2.5 2.5 0 0 1 17.3 21H8z" fill="currentColor"/></svg> Super!</span></div>' +
      '<p class="rhint">Gefällt es dir? Deine Bewertung siehst du auch in Laterna am Handy und im Browser.</p></div>' +
      '<div id="pstrip"></div><div id="pskip" class="pskip f" data-id="c-skip" data-c="skip" style="display:none"></div><div id="pnext" class="pnext" style="display:none"></div>' +
      '<div id="osd"><div class="tlrow"><span class="ppbtn f" data-id="c-pp" data-c="pp">&#10074;&#10074;</span><b id="pcur">0:00</b>' +
      '<div class="prog f" data-id="c-tl" data-c="tl"><i id="pbar" style="width:0"></i><b id="pknob" style="left:0"></b></div><span id="pdur"></span><em id="pend"></em></div>' +
      '<div class="chips" id="pchips"></div></div>' +
      '<div id="pmenu"></div></div>',
      null, {focus: '[data-c="pp"]'});
    $("screen").style.background = "transparent"; document.body.style.background = "transparent"; document.documentElement.style.background = "transparent";
    // like Plex on this TV: always HLS (video copied, not re-encoded, when the TV can play it) - jumps stay inside the playlist
    P = {id: args.id, offset: 0, pos: args.t || 0, duration: 0, mode: av ? "hls" : "direct", hlsCopy: true, stereo: !!window.LAT_NOAUD, paused: false, lastReport: 0, tracks: [], next: null, hideTimer: null, ended: false};
    api("GET", "/items/" + args.id, null, function (err, it) {
      if (err) { toast(err); return back(); }
      P.item = it; P.duration = it.duration || 0;
      // resume where this profile stopped - unless the caller passed a position (detail page) or the title was finished
      var pr = it.progress;
      if (args.t == null && pr && !pr.watched && pr.position > 10 && (!it.duration || pr.position < it.duration - 30)) P.pos = pr.position;
      var show = it.type === "episode" && it.show ? it.show.title : it.title;
      $("ptshow").textContent = show;
      $("ptep").textContent = it.type === "episode" ? "St. " + it.season_number + ": Flg. " + epNum(it) + " „" + it.title + "“" : (it.year || "");
      $("pbig").textContent = show;
      $("pover").textContent = (it.overview || "").length > (it.episode_end ? 420 : 240) ? it.overview.slice(0, it.episode_end ? 417 : 237) + "…" : (it.overview || "");
      showPos(P.pos);
      if (it.type === "episode") {
        api("GET", "/items/" + it.id + "/next", null, function (e2, n) { if (n) { P.next = n; chips(); } });
        api("GET", "/items/" + it.id + "/previous", null, function (e2, n) { if (n) { P.prev = n; chips(); } });
      }
      api("GET", "/items/" + it.id + "/playback-info", null, function (e3, info) {
        if (!e3 && info) chooseTracks(info);
        startStream(P.pos);
      });
    });
    wake();
  };
  // ------------------------------------------------------------ preferred audio / subtitle language of this user
  var LANG_ALIASES = {ger: ["ger", "deu", "de"], eng: ["eng", "en"], fre: ["fre", "fra", "fr"], ita: ["ita", "it"], spa: ["spa", "es"], tur: ["tur", "tr"], pol: ["pol", "pl"],
    rus: ["rus", "ru"], jpn: ["jpn", "ja"], kor: ["kor", "ko"], nld: ["nld", "dut", "nl"], por: ["por", "pt"]};
  function langIs(l, want) {
    if (!want) return false;
    var list = LANG_ALIASES[want] || [want], v = String(l || "").toLowerCase();
    for (var i = 0; i < list.length; i++) if (list[i] === v) return true;
    return false;
  }
  // same rules as the web player: own setting first, then the server default
  function chooseTracks(info) {
    P.info = info;
    var sl = info.server_lang || {}, useServer = sl.auto_select !== false;
    var audioLang = PREFS.audio_lang || (useServer ? sl.audio : "");
    var smode = PREFS.sub_mode === "smart" ? "auto" : PREFS.sub_mode && PREFS.sub_mode !== "auto" ? PREFS.sub_mode : (useServer ? sl.sub_mode || "auto" : "auto");
    var subLang = PREFS.sub_lang || (useServer ? sl.sub_lang : "") || audioLang;
    var audio = info.audio || [], subs = info.subtitles || [], chosen = audio[0], i;
    for (i = 0; i < audio.length; i++) if (langIs(audio[i].language, audioLang)) { chosen = audio[i]; P.audio = audio[i].index; break; }
    var inLang = []; for (i = 0; i < subs.length; i++) if (!subLang || langIs(subs[i].language, subLang)) inLang.push(subs[i]);
    var forced = function (list) { for (var k = 0; k < list.length; k++) if (list[k].forced) return list[k]; return null; };
    var pick = null;
    if (smode === "always") pick = inLang[0] || (subLang ? null : subs[0]);
    else if (smode === "forced") pick = forced(inLang) || forced(subs);
    else if (smode === "auto") {
      pick = forced(inLang);
      if (!pick && subLang && chosen && chosen.language && !langIs(chosen.language, subLang)) pick = inLang[0];  // foreign audio -> subtitles
    }
    P.wantAudioLang = chosen ? chosen.language : "";
    P.sub = pick ? pick.index : null; P.wantSubLang = pick ? pick.language : null; P.subOff = !pick;
    if (chosen) P.audioSel = chosen.index;
    chips();
  }
  // ------------------------------------------------------------ chips under the bar (audio, subtitles, episodes), like the streaming apps
  var LANG_NAMES = {ger: "Deutsch", deu: "Deutsch", de: "Deutsch", eng: "Englisch", en: "Englisch", fre: "Französisch", fra: "Französisch", ita: "Italienisch", spa: "Spanisch",
    tur: "Türkisch", pol: "Polnisch", rus: "Russisch", jpn: "Japanisch", kor: "Koreanisch", nld: "Niederländisch", dut: "Niederländisch", por: "Portugiesisch",
    cze: "Tschechisch", ces: "Tschechisch", hun: "Ungarisch", swe: "Schwedisch", dan: "Dänisch", nor: "Norwegisch", fin: "Finnisch", gre: "Griechisch", ell: "Griechisch",
    chi: "Chinesisch", zho: "Chinesisch", ara: "Arabisch", hin: "Hindi", ukr: "Ukrainisch", hrv: "Kroatisch", srp: "Serbisch", slo: "Slowakisch", slk: "Slowakisch", slv: "Slowenisch", und: ""};
  function langName(code) { var c = String(code || "").toLowerCase(); return LANG_NAMES[c] || (c ? c.toUpperCase() : ""); }
  function trackName(a, i) { return (langName(a.language) || ("Spur " + (i + 1))) + (a.channels > 2 ? " " + a.channels + ".1" : a.channels === 2 ? " Stereo" : ""); }
  // tag in the file is wrong, Laterna listened to the track: "(in der Datei als Deutsch beschriftet)"
  function tagNote(a) { return a.lang_tag ? " (in der Datei als " + langName(a.lang_tag) + " beschriftet)" : ""; }
  function wrongTagLine(streams) {
    var h = [], n = 0;
    for (var i = 0; i < (streams || []).length; i++) if (streams[i].type === "audio") { n++; if (streams[i].lang_tag) h.push("Tonspur " + n + ": " + langName(streams[i].language) + tagNote(streams[i])); }
    return h.length ? '<div class="muted" style="font-size:22px">' + esc(h.join(" · ")) + "</div>" : "";
  }
  function subName(st, i) { return (langName(st.language) || ("Spur " + (i + 1))) + (st.forced ? " (nur fremdsprachige Stellen)" : ""); }
  // bar below the timeline: restart, "Ton: …" and "Untertitel: …" open a drop-down menu (openMenu), previous/next episode
  function chips() {
    var el = $("pchips"); if (!el || !P) return;
    var info = P.info || {}, audio = info.audio || [], subs = info.subtitles || [], i;
    var cur = null; for (i = 0; i < audio.length; i++) if (audio[i].index === P.audioSel) cur = audio[i];
    var curSub = null; for (i = 0; i < subs.length; i++) if (subs[i].index === P.sub) curSub = subs[i];
    var h = '<span class="pchip f" data-id="c-restart2" data-c="restart">&#8634; Von Anfang an</span>';
    if (audio.length) h += '<span class="pchip f" data-id="ch-audio" data-c="menu:audio">Ton: ' + esc(trackName(cur || audio[0], audio.indexOf(cur || audio[0]))) + " &#9662;</span>";
    if (subs.length) h += '<span class="pchip f" data-id="ch-sub" data-c="menu:sub">Untertitel: ' + (curSub ? esc(subName(curSub, subs.indexOf(curSub))) : "Aus") + " &#9662;</span>";
    if (P.prev) h += '<span class="pchip f" data-id="c-prev" data-c="prev">&#9664; Vorherige Folge</span>';
    if (P.next) h += '<span class="pchip f" data-id="c-next" data-c="next">Nächste Folge &#9654;</span>';
    el.innerHTML = h;
    showPos(P.seekTarget != null ? P.seekTarget : P.pos);
  }
  function openMenu(kind) {
    var m = $("pmenu"); if (!m || !P) return;
    var info = P.info || {}, list = kind === "audio" ? (info.audio || []) : (info.subtitles || []), h, i, a, on;
    h = "<h3>" + (kind === "audio" ? "Ton" : "Untertitel") + '</h3><div class="opts">';
    if (kind === "sub") h += '<div class="opt f' + (P.sub == null ? " cur" : "") + '" data-id="mo-off" data-c="sub:off">Aus</div>';
    for (i = 0; i < list.length; i++) {
      a = list[i]; on = kind === "audio" ? a.index === P.audioSel : a.index === P.sub;
      h += '<div class="opt f' + (on ? " cur" : "") + '" data-id="mo-' + kind + a.index + '" data-c="' + (kind === "audio" ? "audio:" : "sub:") + a.index + '">' + esc(kind === "audio" ? trackName(a, i) + tagNote(a) : subName(a, i)) + "</div>";
    }
    m.innerHTML = h + "</div>"; m.className = "menu open"; P.menu = kind;
    clearTimeout(P.hideTimer); P.osd = true; setMode();
    setFocus(m.querySelector(".opt.cur") || m.querySelector(".opt"));
  }
  function closeMenu(refocus) {
    var m = $("pmenu"), k = P && P.menu; if (P) P.menu = null;
    if (m) { m.className = ""; m.innerHTML = ""; }
    if (refocus !== false && screen) { var c = screen.querySelector(k === "audio" ? '[data-id="ch-audio"]' : '[data-id="ch-sub"]'); if (c) setFocus(c); }
    if (P) wake();
  }
  function pickCombo(aIdx, sIdx) {
    if (!P) return;
    var audioChanged = P.audio !== aIdx;
    P.audioSel = aIdx; P.audio = aIdx;
    var st = (P.info.audio || []).filter(function (x) { return x.index === aIdx; })[0];
    P.sub = sIdx === "off" ? null : +sIdx;
    if (sIdx === "off" && st) {  // "without subtitles" keeps the forced ones (foreign lines) of that language
      var fs = (P.info.subtitles || []).filter(function (x) { return x.forced && langIs(x.language, st.language); })[0];
      if (fs) P.sub = fs.index;
    }
    var su = (P.info.subtitles || []).filter(function (x) { return x.index === P.sub; })[0];
    P.wantAudioLang = st ? st.language : ""; P.wantSubLang = su ? su.language : null; P.subOff = !su;
    if (P.mode === "direct" && av) applyTracks();
    else if (P.mode === "direct") { P.mode = av ? jumpMode() : "transcode"; startStream(P.pos); }
    else if (P.mode === "hls" && !audioChanged && !burnSub() && !P.streamBurn) loadCues();  // only the drawn subtitles change
    else startStream(P.pos);
    chips(); wake();
  }
  function pickAudio(idx) {
    if (!P) return; P.audioSel = idx; P.audio = idx;
    var st = (P.info.audio || []).filter(function (x) { return x.index === idx; })[0];
    if (P.mode === "direct" && av) { P.wantAudioLang = st ? st.language : ""; applyTracks(); }
    else if (P.mode === "direct") { P.mode = av ? jumpMode() : "transcode"; startStream(P.pos); }
    else startStream(P.pos);
    chips(); wake();
  }
  function pickSub(v) {
    if (!P) return;
    P.sub = v === "off" ? null : +v;
    var st = (P.info.subtitles || []).filter(function (x) { return x.index === P.sub; })[0];
    P.wantSubLang = st ? st.language : null; P.subOff = !st;
    if (P.mode === "direct" && av) applyTracks();
    else if (P.mode === "direct") { P.mode = av ? jumpMode() : "transcode"; startStream(P.pos); }
    else if (P.mode === "hls" && !burnSub() && !P.streamBurn) loadCues();  // drawn by the app: no new stream needed
    else startStream(P.pos);
    chips(); wake();
  }
  function rate(stars) {
    api("PUT", "/items/" + P.id + "/rating", {stars: stars}, function (err) {
      if (err) return toast(err);
      var all = screen.querySelectorAll('[data-c^="rate:"]'); for (var i = 0; i < all.length; i++) all[i].className = all[i].className.replace(/\s*\bon\b/g, "");
      var me2 = screen.querySelector('[data-c="rate:' + stars + '"]'); if (me2) me2.className += " on";
      toast("Danke für deine Bewertung");
    });
  }
  // Samsung player (direct play) has its own track list: match it by language
  // AVPlay sometimes reports languages as names or 2-letter codes instead of ISO 639-2
  var TRACK_LANG = {german: "ger", deutsch: "ger", de: "ger", deu: "ger", english: "eng", en: "eng", french: "fre", fr: "fre", fra: "fre", italian: "ita", it: "ita",
                    spanish: "spa", es: "spa", japanese: "jpn", ja: "jpn", czech: "cze", cs: "cze", ces: "cze", polish: "pol", pl: "pol", russian: "rus", ru: "rus", turkish: "tur", tr: "tur"};
  function trackLang(tr) {
    var info = {}; try { info = JSON.parse(tr.extra_info || "{}"); } catch (e) {}
    var l = String(info.language || info.track_lang || info.lang || "").toLowerCase();
    return TRACK_LANG[l] || l;
  }
  function applyTracks(why) {
    if (!av || !P) return;
    var a = -1, t = -1, j, lang, seen = [], wantA = P.wantAudioLang;
    // the TV reads the file's own tags: look for the tag of the chosen track, even where Laterna knows it is wrong
    var al = (P.info && P.info.audio) || []; for (j = 0; j < al.length; j++) if (al[j].index === P.audioSel && al[j].lang_tag) wantA = al[j].lang_tag;
    if (!P.tracks || !P.tracks.length) { try { P.tracks = av.getTotalTrackInfo() || []; } catch (e) { P.tracks = []; } }
    for (j = 0; j < P.tracks.length; j++) {
      lang = trackLang(P.tracks[j]);
      seen.push(P.tracks[j].type + ":" + P.tracks[j].index + ":" + lang);
      if (P.tracks[j].type === "AUDIO" && a < 0 && wantA && langIs(lang, wantA)) a = P.tracks[j].index;
      if (P.tracks[j].type === "TEXT" && t < 0 && P.wantSubLang && langIs(lang, P.wantSubLang)) t = P.tracks[j].index;
    }
    // this TV reports no languages at all (Samsung 2015/2016: extra_info without language) - but its track indexes are the
    // container's stream indexes, which Laterna knows from ffprobe: pick the chosen stream by index instead
    if (a < 0 && P.audio != null) for (j = 0; j < P.tracks.length; j++) if (P.tracks[j].type === "AUDIO" && P.tracks[j].index === P.audio) a = P.tracks[j].index;
    if (t < 0 && P.sub != null) for (j = 0; j < P.tracks.length; j++) if (P.tracks[j].type === "TEXT" && P.tracks[j].index === P.sub) t = P.tracks[j].index;
    dlog("Spuren (" + (why || "prepare") + "): Ton " + P.wantAudioLang + "/" + P.audio + " -> " + a + " | UT " + P.wantSubLang + "/" + P.sub + " -> " + t + " | " + seen.join(" "));
    try { if (a >= 0) av.setSelectTrack("AUDIO", a); } catch (e) { dlog("setSelectTrack AUDIO " + a + ": " + e); }
    try { if (t >= 0) { av.setSilentSubtitle(false); av.setSelectTrack("TEXT", t); } else if (P.subOff) av.setSilentSubtitle(true); } catch (e) { dlog("setSelectTrack TEXT " + t + ": " + e); }
  }
  // ------------------------------------------------------------ subtitles drawn by the app (like Netflix & Co.): the server
  // hands out the text track as WebVTT, the app shows the line that belongs to the playback time - no conversion of the video
  function subInfo(idx) { var l = (P && P.info && P.info.subtitles) || []; for (var i = 0; i < l.length; i++) if (l[i].index === idx) return l[i]; return null; }
  function burnSub() { if (!P || P.sub == null) return false; var st = subInfo(P.sub); return !st || !!st.burn_only; }  // picture subtitles (PGS/DVD) only
  function vttTime(h, m, sec, ms) { return (h ? parseInt(h, 10) * 3600 : 0) + parseInt(m, 10) * 60 + parseInt(sec, 10) + parseInt(ms, 10) / 1000; }
  function parseVtt(txt) {
    var out = [], blocks = String(txt || "").replace(/\r/g, "").split(/\n\n+/), i, j, lines, m, body;
    for (i = 0; i < blocks.length; i++) {
      lines = blocks[i].split("\n");
      for (j = 0; j < lines.length && lines[j].indexOf("-->") < 0; j++) {}
      if (j >= lines.length) continue;
      m = lines[j].match(/(?:(\d+):)?(\d+):(\d+)[.,](\d+)\s*-->\s*(?:(\d+):)?(\d+):(\d+)[.,](\d+)/);
      if (!m) continue;
      body = lines.slice(j + 1).join("\n").replace(/<br\s*\/?>/gi, "\n").replace(/<[^>]+>/g, "").replace(/\{\\[^}]*\}/g, "")
        .replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&nbsp;/g, " ").replace(/^\s+|\s+$/g, "");
      if (body) out.push([vttTime(m[1], m[2], m[3], m[4]), vttTime(m[5], m[6], m[7], m[8]), body]);
    }
    out.sort(function (a, b) { return a[0] - b[0]; });
    return out;
  }
  function loadCues() {
    if (!P) return;
    var idx = P.mode === "hls" && P.sub != null && !burnSub() ? P.sub : null;
    if (idx === P.cueFor) return;
    P.cueFor = idx; P.cues = null; if ($("sub")) $("sub").textContent = "";
    if (idx == null) return;
    fetchCues(P.id, idx, Date.now(), 0);
  }
  // the server reads the track while we watch: take what is there and ask again until it is complete
  function fetchCues(id, idx, t0, round) {
    var x = new XMLHttpRequest();
    x.open("GET", SERVER + "/api/items/" + id + "/subtitles/" + idx + ".vtt?partial=1&token=" + encodeURIComponent(token));
    x.timeout = 60000;
    var again = function (ms) { setTimeout(function () { if (P && P.id === id && P.cueFor === idx) fetchCues(id, idx, t0, round + 1); }, ms); };
    x.onload = function () {
      if (!P || P.id !== id || P.cueFor !== idx) return;
      if (x.status !== 200) { dlog("Untertitel " + idx + ": HTTP " + x.status); if (round < 5) again(30000); return; }
      var txt = x.responseText || "", partial = txt.indexOf("NOTE laterna-partial") >= 0;
      P.cues = parseVtt(txt); if (P.cues.length || !partial) showCue(P.pos);
      if (partial) again(15000);
      else dlog("Untertitel " + idx + ": " + P.cues.length + " Zeilen, komplett nach " + Math.round((Date.now() - t0) / 1000) + " s");
    };
    x.onerror = x.ontimeout = function () { if (round < 20) again(20000); };
    x.send();
  }
  function showCue(sec) {
    var c = P && P.cues, el = $("sub"); if (!c || !el) return;
    var lo = 0, hi = c.length, mid, k, txt = [];
    while (lo < hi) { mid = (lo + hi) >> 1; if (c[mid][0] <= sec) lo = mid + 1; else hi = mid; }  // first cue that starts later
    for (k = lo - 1; k >= 0 && k >= lo - 6; k--) if (c[k][1] > sec) txt.unshift(c[k][2]);
    var t = txt.join("\n"); if (el.textContent !== t) el.textContent = t;
  }
  // a jump on a TV that cannot seek in the file: copy the streams from the new position when direct play worked, else encode
  function jumpMode() { return P && P.directOk ? "remux" : "hls"; }
  function streamUrl(start) {
    var q = "token=" + encodeURIComponent(token) + "&session=" + sessionId;
    if (P.mode === "direct") return SERVER + "/api/items/" + P.id + "/stream?method=direct&" + q;
    if (P.mode === "remux") return SERVER + "/api/items/" + P.id + "/stream?method=remux&start=" + start.toFixed(1) + (P.audio != null ? "&audio=" + P.audio : "") + (P.sub != null ? "&subtitle=" + P.sub : "") + "&" + q + "&r=" + Date.now();
    if (P.mode === "hls") return SERVER + "/api/items/" + P.id + "/hls.m3u8?start=" + start.toFixed(1) + (P.hlsCopy ? "&quality=original&tv=1" : "&quality=1080p&copy=false&tv=1") + (P.audio != null ? "&audio=" + P.audio : "") + (P.stereo ? "&stereo=1" : "") + (burnSub() ? "&subtitle=" + P.sub + "&burn=true" : "") + "&" + q + "&r=" + Date.now();
    return SERVER + "/api/items/" + P.id + "/stream?method=transcode&quality=1080p&start=" + start.toFixed(1) + (P.audio != null ? "&audio=" + P.audio : "") + (P.sub != null ? "&subtitle=" + P.sub + "&burn=true" : "") + "&" + q;
  }
  function startStream(start) {
    $("spin").style.display = "block";
    P.started = null;  // a fresh open may start at the same position as the previous one
    if (av && P.mode === "direct" && start > 1 && store("noseek")) P.mode = jumpMode();  // this TV cannot jump inside the file
    P.offset = P.mode === "direct" ? 0 : start;
    P.streamBurn = P.mode === "hls" && burnSub();
    loadCues();
    var url = streamUrl(start);
    if (av && P.mode === "hls") {
      // ask for the playlist first: the server begins at the keyframe before `start` and names it (time display and skip
      // markers stay exact), and a server error shows up right away instead of after the player's own timeout
      var gen = P.gen = (P.gen || 0) + 1, x = new XMLHttpRequest();
      var go = function (why) { if (!P || P.gen !== gen) return; if (why) dlog("Playlist-Vorabruf: " + why); startStreamAt(url, start); };
      x.open("GET", url); x.timeout = 45000;
      x.onload = function () {
        if (!P || P.gen !== gen) return;
        if (x.status >= 500) return failed("Server " + x.status);
        var m = /#EXT-X-LATERNA-START:([0-9.]+)/.exec(x.responseText || "");
        if (m) P.offset = parseFloat(m[1]);
        go(x.status === 200 ? "" : "HTTP " + x.status);
      };
      x.onerror = x.ontimeout = function () { go("keine Antwort"); };
      x.send();
      return;
    }
    startStreamAt(url, start);
  }
  function startStreamAt(url, start) {
    if (av) {
      try { av.stop(); av.close(); } catch (e) {}
      try {
        $("av-player").style.display = "block";
        P.t0 = Date.now(); P.firstTick = false;
        av.open(url);
        try { av.setBufferingParam("PLAYER_BUFFER_FOR_PLAY", "PLAYER_BUFFER_SIZE_IN_SECOND", 3); av.setBufferingParam("PLAYER_BUFFER_FOR_RESUME", "PLAYER_BUFFER_SIZE_IN_SECOND", 15); } catch (e) { dlog("Puffer-Einstellung nicht möglich: " + e); }
        var w = window.innerWidth || 1920, h = window.innerHeight || 1080;
        av.setDisplayRect(0, 0, w, h);
        try { av.setDisplayMethod("PLAYER_DISPLAY_MODE_LETTER_BOX"); } catch (e) {}
        av.setListener({
          onbufferingstart: function () { $("spin").style.display = "block"; },
          onbufferingcomplete: function () { $("spin").style.display = "none"; },
          oncurrentplaytime: function (ms) { if (!P.firstTick) { P.firstTick = true; dlog("Bild läuft nach " + (Date.now() - P.t0) + " ms (" + P.mode + ")"); if (P.mode === "direct") { P.directOk = true; applyTracks("playing"); } } tick(P.offset + ms / 1000); },
          onstreamcompleted: function () { finished(); },
          onerror: function (e) { failed(String(e)); },
          onevent: function (t, d) { if ((P.evn = (P.evn || 0) + 1) <= 8) dlog("Player-Ereignis " + t + (d ? ": " + String(d).slice(0, 120) : "")); },
          onsubtitlechange: function (d, text) { var t = String(text || "").replace(/<br\s*\/?>/gi, "\n").replace(/<[^>]+>/g, ""); $("sub").textContent = t; setTimeout(function () { if ($("sub") && $("sub").textContent === t) $("sub").textContent = ""; }, d || 4000); }
        });
        av.prepareAsync(function () {
          dlog("Player bereit nach " + (Date.now() - P.t0) + " ms (" + P.mode + ", ab " + Math.round(start) + " s)");
          try { var d = av.getDuration(); if (d > 0 && P.mode === "direct") { P.duration = d / 1000; showPos(P.pos); } } catch (e) {}
          try { P.tracks = av.getTotalTrackInfo() || []; } catch (e) { P.tracks = []; }
          audioDiag("bereit");
          // some Samsungs (e.g. RU7xxx, Tizen 5) find no sound track in the copied Dolby audio and play silently: open the same
          // spot again with AAC stereo. Checked at every start, so a TV that finds the Dolby track keeps it (soundbar, receiver)
          if (P.mode === "hls" && !P.stereo && noSoundTrack()) {
            dlog("Keine Tonspur erkannt – starte mit Stereo-Ton neu");
            P.stereo = true; window.LAT_NOAUD = true;
            return startStream(start);
          }
          if (P.mode === "direct") applyTracks();
          var go = function () {
            if (!P || P.started === start) return; P.started = start;
            if (P.scrub && !P.hold) hideStrip();
            if (P.mode !== "direct") setTimeout(releaseFrame, 800);
            if (P.wantPlay) { P.paused = false; P.wantPlay = false; }  // OK/Play pressed while the jump was loading
            try { if (av.getState() !== "PLAYING") av.play(); if (P.paused) av.pause(); } catch (e) {}  // play once so the picture shows, then keep a pause
            $("spin").style.display = "none";
            if (P.seekTarget === start) { P.seekTarget = null; P.pos = start; }
          };
          // older AVPlay only jumps while playing: start, wait for PLAYING, then jump (the still frame covers the start)
          if (P.mode === "direct" && start > 1) {
            var wantPause = P.paused;
            try { av.play(); } catch (e) {}
            whenPlaying(function (st) {
              var j2 = function (how) { dlog("Neu geöffnet und gesprungen (" + how + ") auf " + Math.round(start) + " s"); if (!P) return; P.paused = P.wantPlay ? false : wantPause; go(); };
              try { av.jumpForward(Math.floor(start * 1000), function () { j2("jumpForward"); }, function (e) {
                try { av.seekTo(Math.floor(start * 1000), function () { j2("seekTo"); }, function (e2) { dlog("auch seekTo abgelehnt: " + e2); j2("fehlgeschlagen"); }); } catch (x) { j2("Fehler " + x); }
              }); } catch (e) { try { av.seekTo(Math.floor(start * 1000), function () { j2("seekTo"); }, function () { j2("fehlgeschlagen"); }); } catch (x) { j2("Fehler " + x); } }
            });
            setTimeout(go, 9000);
          } else go();
        }, function (e) { failed(String(e)); });
        return;
      } catch (e) { failed(String(e)); return; }
    }
    // HTML5 video (no AVPlay available)
    var v = $("vid");
    if (!v) { v = document.createElement("video"); v.id = "vid"; v.style.cssText = "position:absolute;left:0;top:0;width:1920px;height:1080px;background:#000"; $("root").insertBefore(v, $("screen")); }
    v.src = url; v.load();
    v._seeked = false;
    v.oncanplay = function () { $("spin").style.display = "none"; if (P.mode === "direct" && start > 1 && !v._seeked) { v._seeked = true; v.currentTime = start; }
      if (P.seekTarget === start) { P.seekTarget = null; P.pos = start; } };
    v.ontimeupdate = function () { tick(P.offset + v.currentTime); };
    v.onended = finished; v.onerror = function () { failed("video " + (v.error && v.error.code)); };
    v.play();
  }
  function noSoundTrack() {
    var types = function (l) { return (l || []).map(function (t) { return t.type; }); };
    var all = types(P.tracks), cur = [];
    try { cur = types(av.getCurrentStreamInfo()); } catch (e) {}
    var seen = all.concat(cur);
    return seen.indexOf("VIDEO") >= 0 && seen.indexOf("AUDIO") < 0;
  }
  // what the TV knows about sound (once per title and start): basis for choosing Dolby or stereo automatically
  function audioDiag(stage) {
    if (!P || (P.adiag = (P.adiag || 0) + 1) > 2) return;
    var out = [stage, P.mode];
    try {
      var at = (P.tracks || []).filter(function (t) { return t.type === "AUDIO"; }).map(function (t) { return String(t.extra_info || "").replace(/\s+/g, "").slice(0, 90); });
      out.push("Spuren " + (P.tracks || []).map(function (t) { return t.type; }).join("+") + " " + at.join(" | "));
    } catch (e) { out.push("Spuren ?"); }
    try { var cs = av.getCurrentStreamInfo() || []; out.push("aktiv " + cs.filter(function (t) { return t.type === "AUDIO"; }).map(function (t) { return String(t.extra_info || "").replace(/\s+/g, "").slice(0, 90); }).join(" | ")); } catch (e) { out.push("aktiv ? " + e); }
    try {
      var MS = window.MediaSource;
      out.push("MSE " + ["ec-3", "ac-3", "mp4a.40.2"].map(function (c) { return c + "=" + (MS && MS.isTypeSupported ? (MS.isTypeSupported('audio/mp4; codecs="' + c + '"') ? 1 : 0) : "?"); }).join(","));
    } catch (e) { out.push("MSE ?"); }
    try { out.push("Ausgang " + tizen.tvaudiocontrol.getOutputMode()); } catch (e) { out.push("Ausgang ?"); }
    try { out.push("Lautst " + tizen.tvaudiocontrol.getVolume() + (tizen.tvaudiocontrol.isMute() ? " stumm" : "")); } catch (e) {}
    try { if (webapis.avinfo) out.push("avinfo DD-Komp " + webapis.avinfo.getDolbyDigitalCompMode()); } catch (e) {}
    dlog("Ton-Diagnose: " + out.join(" · "));
    if (stage === "bereit") setTimeout(function () { if (P && av) { try { P.tracks = av.getTotalTrackInfo() || P.tracks; } catch (e) {} audioDiag("nach 6 s, Status " + (function () { try { return av.getState(); } catch (e) { return "?"; } })()); } }, 6000);
  }
  function failed(why) {
    if (!P) return;
    dlog("Wiedergabefehler (" + P.mode + ") bei " + Math.round(P.pos) + " s: " + why);
    if (P.mode === "direct") { P.mode = av ? "hls" : "transcode"; toast("Der Fernseher kann die Datei nicht direkt abspielen – Laterna wandelt sie um…"); return startStream(P.seekTarget != null ? P.seekTarget : P.pos); }
    if (P.mode === "remux") { P.mode = "hls"; return startStream(P.seekTarget != null ? P.seekTarget : P.pos); }  // the copied stream did not play: encode after all
    if (P.mode === "hls" && P.duration && P.pos > P.duration - 60) return finished();  // the playlist listed a few segments more than exist
    var at = P.seekTarget != null ? P.seekTarget : P.pos;  // a jump that was under way when the error came keeps its target
    if (P.mode === "hls" && P.hlsCopy) { P.hlsCopy = false; dlog("HLS ohne Neukodierung spielt nicht - Laterna wandelt um"); return startStream(at); }  // copied codec not playable here: encode
    if (P.mode === "hls" && (P.resumes = (P.resumes || 0) + 1) <= 3) return startStream(at);  // e.g. after a long pause: pick up where we were
    $("spin").style.display = "none"; toast("Wiedergabe fehlgeschlagen: " + why, 6000);
  }
  function tick(sec) {
    if (!P) return;
    if (P.seekTarget != null) return;  // a jump is pending: keep showing the target
    if (Math.abs(sec - P.pos) < 3 && $("pframe") && $("pframe").style.display === "block") releaseFrame();
    P.pos = sec;
    // safety net: the video plays and no jump is pending, but the strip is still up - take it away
    if (P.scrub && !P.paused && Date.now() - (P.scrubAt || 0) > 6000) { endScrub(); setMode(); }
    showPos(sec);
    if (P.cues) showCue(sec);
    updateSkip(sec);
    if (Date.now() - P.lastReport > 10000) report(false);
  }
  var NEXT_COUNT = 10, RING = 2 * Math.PI * 42, AUTO_CHAIN = 0;  // countdown seconds (like Disney+/Netflix); episodes started without a key press
  var NEXT_EARLY = 30;  // no credits mark at all: the card appears this many seconds before the end
  // when the card shows: at the start of the credits (detected or estimated from the other episodes of the season),
  // without any credits mark NEXT_EARLY s before the end
  function cardAt(seg) { return seg.credits ? Math.min(seg.credits.start - 0.5, P.duration - NEXT_COUNT) : P.duration - NEXT_EARLY; }
  // only detected credits jump after the short countdown; an estimate or no mark at all counts down to the end of the file,
  // so nothing of the episode gets cut off
  function cardLength(seg, sec) { return seg.credits && !seg.credits.estimated ? Math.max(1, Math.min(NEXT_COUNT, P.duration - sec)) : Math.max(1, P.duration - sec); }
  var NEXT_ICON = '<svg viewBox="0 0 24 24" width="38" height="38"><path d="M6 5l9 7-9 7z" fill="#111"></path><rect x="16" y="5" width="3" height="14" fill="#111"></rect></svg>';
  function nextCardHtml(n, head) {
    var pic = n.backdrop_url || n.thumb_url, r = RING.toFixed(1);
    var left = !head && n.season_left && n.season_left <= 2 ? '<div class="ncleft">' + (n.season_left === 1 ? "Letzte Folge" : "Noch " + n.season_left + " Folgen") + "</div>" : "";  // only near the end of the season: "Noch 2 Folgen" / "Letzte Folge" (user wish 2026-11-19, not "Noch 20 Folgen")
    return left + '<div class="nchead"><span class="nclabel">' + (head || 'ALS N\u00c4CHSTES IN <b id="nccount"></b>') + '</span><span class="ncclose f" data-id="c-ncclose" data-c="nextclose">\u00d7 Schlie\u00dfen</span></div>' +
      '<div class="ncbox f" data-id="c-nextnow" data-c="nextnow"><div class="ncthumb" style="' + bg(pic) + '"><i>' + NEXT_ICON + '</i>' +
      (head ? "" : '<svg class="ncring" viewBox="0 0 92 92"><circle cx="46" cy="46" r="42"></circle><circle id="ncarc" class="ncarc" cx="46" cy="46" r="42" stroke-dasharray="' + r + '" stroke-dashoffset="' + r + '" transform="rotate(-90 46 46)"></circle></svg>') +
      '</div><div class="nctext"><small>' + esc(P.item && P.item.show ? P.item.show.title : "") + "</small><b>S" + n.season_number + ":F" + epNum(n) + " " + esc(n.title) +
      "</b><span>" + (n.content_rating ? '<em class="fsk">' + esc(fsk(n.content_rating)) + "</em>" : "") + (n.duration ? Math.round(n.duration / 60) + " Min." : "") + "</span></div></div>";
  }
  // start the next episode: from the card / OK at once, from the countdown or the end of the file automatically
  function playNext(auto) {
    if (!P || !P.next) return back();
    if (auto && AUTO_CHAIN >= 3) return stillWatching();  // like Netflix: after 3 episodes without any key press, ask first
    AUTO_CHAIN = auto ? AUTO_CHAIN + 1 : 0;
    var n = P.next; P.skip = null; report(true);
    replace("play", {id: n.id});
  }
  // big question in the middle of the screen (user wish 2026-11-15): "Weiterschauen" starts the next episode, "Abbrechen" leaves
  function stillWatching() {
    var pl = $("pl"); if (!pl || !P.next) return leavePlayer(true);
    try { if (av) av.pause(); else if ($("vid")) $("vid").pause(); } catch (e) {}
    P.paused = true; P.cardClosed = true; P.still = true; P.skip = null;
    if ($("pnext")) $("pnext").style.display = "none"; if ($("pskip")) $("pskip").style.display = "none";
    var n = P.next, show = P.item && P.item.show ? P.item.show.title : "";
    var box = document.createElement("div"); box.id = "pstill"; box.className = "stillask";
    box.innerHTML = '<div class="sabox"><h2>Schaust du noch?</h2><div class="sapic" style="' + bg(n.backdrop_url || n.thumb_url) + '"></div>' +
      "<p>Als Nächstes: " + (show ? esc(show) + " · " : "") + "S" + n.season_number + ":F" + epNum(n) + " " + esc(n.title || "") + "</p>" +
      '<span class="btn primary f" data-id="c-stillgo" data-c="stillgo">Weiterschauen</span><span class="btn f" data-id="c-stillno" data-c="stillno">Abbrechen</span></div>';
    pl.appendChild(box);
    P.osd = false; setMode(); setFocus(box.querySelector('[data-c="stillgo"]'));
  }
  function closeNextCard() {
    if (!P) return;
    P.cardClosed = true; P.skip = null; if ($("pnext")) $("pnext").style.display = "none";
    setFocus(screen.querySelector('[data-c="pp"]')); wake();
  }
  // "Zusammenfassung überspringen" / "Intro überspringen" / "Als Nächstes": marks from the server (chapters or audio detection);
  // the button appears with the focus on it, so OK does it - like the streaming apps
  function updateSkip(sec) {
    var el = $("pskip"), card = $("pnext"), seg = (P && P.item && P.item.segments) || {}, skip = null;
    if (!el || !card || P.still) return;
    var inSeg = function (g) { return g && sec >= g.start - 0.5 && sec < g.end - 1; };
    if (inSeg(seg.recap)) skip = {to: seg.recap.end, label: "Zusammenfassung überspringen"};
    else if (inSeg(seg.intro)) skip = {to: seg.intro.end, label: "Intro überspringen"};
    else if (P.next && P.duration && !P.cardClosed && sec >= cardAt(seg) && sec < P.duration - 0.3) skip = {next: true, label: "card"};
    else if (!P.next && seg.credits && sec >= seg.credits.start - 0.5 && P.duration && sec < P.duration - 1) skip = {next: true, label: "Abspann überspringen"};
    if (!skip) {
      if (P.skip) {
        var had = focused === el || (focused && card.contains(focused));
        P.skip = null; P.cardFrom = null; el.style.display = "none"; card.style.display = "none";
        if (had) setFocus(screen.querySelector('[data-c="pp"]'));
      }
      return;
    }
    if (skip.label === "card") {
      if (!P.skip || P.skip.label !== "card") {
        P.cardFrom = sec; P.cardLen = cardLength(seg, sec);
        card.innerHTML = nextCardHtml(P.next); card.style.display = "block"; el.style.display = "none";
        if (!P.osd || focused === el) setFocus(card.querySelector('[data-c="nextnow"]'));  // OK starts it right away
      }
      if (sec < P.cardFrom) { P.cardFrom = sec; P.cardLen = cardLength(seg, sec); }
      var left = P.cardLen - (sec - P.cardFrom), cnt = $("nccount"), arc = $("ncarc");
      if (cnt) cnt.textContent = Math.max(0, Math.ceil(left));
      if (arc) arc.setAttribute("stroke-dashoffset", String(Math.round(RING * Math.max(0, left) / P.cardLen * 10) / 10));
      P.skip = skip;
      if (left <= 0 && !P.paused) playNext(true);
      return;
    }
    if (!P.skip || P.skip.label !== skip.label) {
      el.textContent = skip.label; el.style.display = "block"; card.style.display = "none";
      if (!P.osd) setFocus(el);
    }
    P.skip = skip;
  }
  function doSkip() {
    if (!P || !P.skip) return;
    var s = P.skip; P.skip = null; $("pskip").style.display = "none"; $("pnext").style.display = "none";
    // pressed while the thumbnail strip was up (after ←/→): end that jump first - otherwise the strip stayed on the picture
    // and the pending jump timer could pull the playback back to the scrubbed spot (2026-12-20)
    if (P.scrub || P.hold) { endScrub(); P.wantPlay = false; P.paused = false; var bp = screen.querySelector('[data-c="pp"]'); if (bp) bp.innerHTML = "&#10074;&#10074;"; setMode(); }
    if (s.next) return P.next ? playNext(false) : finished();
    P.seekTarget = s.to; doSeek(s.to, true);
  }
  function report(watched) {
    if (!P || !P.item) return; P.lastReport = Date.now();
    api("POST", "/items/" + P.id + "/progress", {position: P.pos, duration: P.duration, watched: watched || undefined, session_id: sessionId}, null);
  }
  function finished() {
    if (!P || P.ended) return;
    if (P.mode !== "direct" && P.duration && P.pos < P.duration - 20 && (P.resumes = (P.resumes || 0) + 1) <= 3) return startStream(P.pos);  // stream stopped early: resume
    P.ended = true; report(true);
    if (P.next) playNext(true); else leavePlayer(false);  // series: the next episode starts by itself (like Disney+/Netflix)
  }
  // ------------------------------------------------------------ OSD states (like the big streaming apps)
  // "osd": controls visible · "paused": dimmed picture with title and description · "scrub": thumbnail strip while jumping
  function setMode() {
    if (!P || !$("pl")) return;
    $("pl").className = "pl" + (P.osd ? " osd" : "") + (P.paused ? " paused" : "") + (P.scrub ? " scrub" : "");
  }
  function wake() {
    if (!P) return;
    P.osd = true; setMode();
    clearTimeout(P.hideTimer);
    P.hideTimer = setTimeout(function () { if (P && !P.paused && !P.scrub) { P.osd = false; setMode(); } }, 4500);
  }
  // AVPlay on 2015/2016 TVs only jumps in state PLAYING, and play() takes a moment to get there
  function whenPlaying(cb) {
    var n = 0;
    (function poll() {
      var st = ""; try { st = av.getState(); } catch (e) {}
      if (st === "PLAYING" || n++ > 40) return cb(st);
      setTimeout(poll, 100);
    })();
  }
  function dlog(msg) { try { api("POST", "/tv/log", {msg: String(msg).slice(0, 700)}, null); } catch (e) {} }

  // left/right: the video stops, a strip of thumbnails shows where the jump goes; quick presses jump further
  var STEPS = [10, 10, 30, 30, 60, 60, 120, 300];
  function scrub(dir) {
    if (!P) return;
    var now = Date.now();
    P.committed = null; P.wantPlay = false;
    if (!P.scrub) {
      P.scrub = true; P.resume = !P.paused; P.scrubN = 0;
      var tl = screen.querySelector('[data-c="tl"]'); if (tl) setFocus(tl);
    } else P.scrubN = now - (P.scrubAt || 0) < 700 ? Math.min(P.scrubN + 1, STEPS.length - 1) : 0;
    P.scrubAt = now;
    var step = STEPS[P.scrubN];
    var base = P.seekTarget != null ? P.seekTarget : P.pos;
    var t = Math.max(0, Math.min((P.duration || 1e9) - 5, base + dir * step));
    P.seekTarget = t; showPos(t); strip(t, Math.max(10, step)); P.stripShown = Date.now();
    wake();
    if (!P.uiLogged) {
      P.uiLogged = true;
      setTimeout(function () {
        if (!P) return;
        var cs = function (id) { var e = $(id); if (!e) return id + "=fehlt"; var c = window.getComputedStyle(e); return id + "=" + c.display + "/" + c.visibility + "/" + c.opacity + "/" + e.offsetWidth + "x" + e.offsetHeight; };
        var r = function (e) { if (!e) return "fehlt"; var b = e.getBoundingClientRect(); return Math.round(b.left) + "," + Math.round(b.top) + " " + Math.round(b.width) + "x" + Math.round(b.height); };
        var im = $("pstrip").querySelector(".cur img"), hit = document.elementFromPoint(960, 760);
        dlog("Anzeige: " + $("pl").className + " | strip " + r($("pstrip")) + " | Bild " + r(im) + " geladen=" + (im ? im.complete + "/" + im.naturalWidth : "-") +
          " | Zeit " + r($("pcur")) + "/" + r($("pdur")) + " | bei 960,760 liegt " + (hit ? hit.tagName + "#" + hit.id + "." + hit.className : "nichts"));
      }, 2500);
    }
    clearTimeout(P.seekTimer);
    P.seekTimer = setTimeout(function () { commitScrub(); }, 1200);
  }
  function commitScrub() {
    if (!P || !P.scrub) return;
    clearTimeout(P.seekTimer);
    var t = P.seekTarget;
    if (t == null || P.committed === t) return;  // timer and OK for the same jump: only once (a second restart cost seconds)
    P.committed = t; P.hold = true;  // the thumbnail strip stays until Play is pressed (user wish), not the pause screen
    doSeek(t, false);
  }
  // ends a jump with the strip (no seek): used by "Von Anfang an" and the skip buttons, which jump on their own
  function endScrub() {
    if (!P) return;
    clearTimeout(P.seekTimer); clearTimeout(P.stripTimer); P.scrub = false; P.hold = false; P.committed = null;
  }
  function cancelScrub() {
    if (!P || !P.scrub) return;
    clearTimeout(P.seekTimer); P.scrub = false; P.hold = false; P.committed = null; P.seekTarget = null; showPos(P.pos); releaseFrame();
    setMode();
  }
  function frameUrl(t) { return SERVER + "/api/items/" + P.id + "/frame?t=" + Math.round(t) + "&w=480&token=" + encodeURIComponent(token); }
  function strip(t, gap) {
    clearTimeout(P.stripTimer);
    var h = "";
    for (var k = -2; k <= 2; k++) {
      var at = t + k * gap, off = at < 0 || (P.duration && at > P.duration);
      h += '<div class="sthumb' + (k === 0 ? " cur" : "") + '"' + (off ? ' style="visibility:hidden"' : "") + ' data-t="' + Math.round(at) + '"><img alt=""><span>' + clock(at) + "</span></div>";
    }
    $("pstrip").innerHTML = h;
    P.stripLoaded = false;
    // the old TV loads slowly: ask for the pictures only once the presses stop, the middle one first, the others after it
    P.stripTimer = setTimeout(function () {
      if (!P) return;
      var cells = $("pstrip").querySelectorAll(".sthumb"), mid = $("pstrip").querySelector(".cur img");
      var rest = function () { for (var c = 0; c < cells.length; c++) { var im = cells[c].querySelector("img"); if (im && im !== mid && !im.getAttribute("src")) im.src = frameUrl(+cells[c].getAttribute("data-t")); } };
      if (!mid) return rest();
      mid.onload = function () { P.stripLoaded = true; rest(); }; mid.onerror = rest;
      mid.src = frameUrl(t);
    }, 350);
  }
  // the strip goes away when the jump is done and the middle picture has been seen for a moment
  function hideStrip() {
    if (!P || !P.scrub) return;
    var since = Date.now() - (P.stripShown || 0);
    if (!P.stripLoaded && since < 4000) return setTimeout(hideStrip, 300);
    if (since < 1200) return setTimeout(hideStrip, 1200 - since);
    P.scrub = false; setMode();
  }
  function holdFrame(t) { var f = $("pframe"); if (f) { f.style.backgroundImage = "url(" + frameUrl(t) + ")"; f.style.display = "block"; } }
  function releaseFrame() { var f = $("pframe"); if (f) f.style.display = "none"; }
  // jump to t; resume = keep playing afterwards (otherwise stay paused)
  function doSeek(t, resume) {
    if (!P) return;
    holdFrame(t);
    var finishedSeek = false;
    var done = function (how) {
      if (finishedSeek || !P) return; finishedSeek = true;
      dlog("Sprung fertig (" + how + ") auf " + Math.round(t) + " s, weiter: " + resume);
      if (P.seekTarget === t) { P.seekTarget = null; P.pos = t; }
      if (P.wantPlay) { resume = true; P.wantPlay = false; }  // OK/Play pressed while the jump was loading
      P.paused = !resume; if (!P.hold) hideStrip();
      try { if (av) { if (resume) av.play(); else av.pause(); } } catch (e) {}
      setMode(); showPos(t);
      setTimeout(releaseFrame, resume ? 400 : 1500);
    };
    var reopen = function (why) {
      if (finishedSeek || !P) return; finishedSeek = true;
      dlog("Sprung per HLS-Neustart (" + why + ") auf " + Math.round(t) + " s");
      if (av) { store("noseek", "1"); P.mode = jumpMode(); }  // remember: this TV cannot jump inside the file
      P.paused = !resume; startStream(t);
    };
    if (P.mode === "hls" && av && Math.abs(t - P.pos) <= 90 && t >= P.offset + 1 && !P.hlsSeekFailed && (+store("hlsnoseek") || 0) < 3) {
      // the server keeps a few minutes of segments around the playback position: jump inside the playlist instead of restarting ffmpeg
      var tgt = t, okd = false;
      dlog("HLS-Sprung innerhalb der Playlist auf " + Math.round(t) + " s");
      var giveUp = function (why) { if (okd || finishedSeek || !P) return; dlog("HLS-Sprung intern fehlgeschlagen (" + why + ") - Neustart"); P.hlsSeekFailed = true; store("hlsnoseek", String((+store("hlsnoseek") || 0) + 1)); /* after 3 failures in a row: always restart */ P.paused = !resume; startStream(t); };
      try { av.seekTo(Math.max(0, Math.floor((t - P.offset) * 1000)), function () { okd = true; store("hlsnoseek", "0"); done("hls-seekTo"); }, function (e) { giveUp("abgelehnt: " + e); }); } catch (x) { giveUp("Fehler " + x); return; }
      setTimeout(function () { if (!okd && P && P.seekTarget === tgt) giveUp("keine Antwort"); }, 4000);
      return;
    }
    if (P.mode !== "direct" || (av && store("noseek"))) { if (av && P.mode === "direct") P.mode = jumpMode(); P.paused = !resume; return startStream(t); }  // server-side jump
    if (av) {
      var state = "?"; try { state = av.getState(); } catch (e) {}
      dlog("Sprung auf " + Math.round(t) + " s, Zustand " + state);
      setTimeout(function () { done("Zeitablauf"); }, 8000);  // some TVs never call back
      if (state !== "PLAYING") { try { av.play(); } catch (e) {} }
      whenPlaying(function (st) {
        var cur = 0; try { cur = av.getCurrentTime(); } catch (e) {}
        var delta = Math.floor(t * 1000) - cur;
        dlog("Player " + st + ", von " + Math.round(cur / 1000) + " s, Differenz " + Math.round(delta / 1000) + " s");
        var viaSeek = function (e) {
          dlog("relativer Sprung abgelehnt: " + e);
          try { av.seekTo(Math.floor(t * 1000), function () { done("seekTo"); }, function (e2) { reopen("seekTo abgelehnt: " + e2); }); } catch (x) { reopen("seekTo Fehler: " + x); }
        };
        try {
          if (delta >= 0) av.jumpForward(delta, function () { done("jumpForward"); }, viaSeek);
          else av.jumpBackward(-delta, function () { done("jumpBackward"); }, viaSeek);
        } catch (e) { viaSeek(e); }
      });
      return;
    }
    var v = $("vid"); if (!v) return;
    v.onseeked = function () { v.onseeked = null; if (resume) v.play(); done("html5"); };
    try { v.currentTime = t; } catch (e) { reopen("html5 " + e); }
  }
  function showPos(sec) {
    if (!P || !$("pbar")) return;
    var pct = P.duration ? Math.min(100, sec / P.duration * 100) : 0;
    $("pbar").style.width = pct + "%"; $("pknob").style.left = pct + "%"; $("pcur").textContent = clock(sec);
    if (P.duration) {
      $("pdur").textContent = "-" + clock(Math.max(0, P.duration - sec));  // Restzeit, läuft herunter
      var end = new Date(Date.now() + Math.max(0, P.duration - sec) * 1000), m = end.getMinutes();
      if ($("pend")) $("pend").textContent = "Endet um " + end.getHours() + ":" + (m < 10 ? "0" : "") + m;
    }
  }
  function togglePause(force) {
    if (!P) return;
    if (P.hold || P.scrub) {
      // OK/Play while jumping: straight to the chosen spot and play - no waiting for the picture, no second press
      // (user wish 2026-11-20). Pause keeps the old behaviour: jump there and stay paused with the strip.
      if (force === true) { if (!P.hold) commitScrub(); return; }
      var pend = !P.hold && P.seekTarget != null && P.committed !== P.seekTarget ? P.seekTarget : null;
      clearTimeout(P.seekTimer); P.hold = false; P.scrub = false; P.committed = null; P.wantPlay = pend != null || P.seekTarget != null; force = false;
      setMode();
      if (pend != null) { P.paused = false; var bp = screen.querySelector('[data-c="pp"]'); if (bp) bp.innerHTML = "&#10074;&#10074;"; doSeek(pend, true); wake(); return; }
    }
    var pause = force === undefined ? !P.paused : force;
    try { if (av) { if (pause) av.pause(); else av.play(); } else if (pause) $("vid").pause(); else $("vid").play(); } catch (e) {}
    P.paused = pause; var b = screen.querySelector('[data-c="pp"]'); if (b) b.innerHTML = pause ? "&#9654;" : "&#10074;&#10074;";
    if (!pause && P.seekTarget == null) releaseFrame();  // a jump still loading keeps its still picture until it is there
    showPos(P.seekTarget != null ? P.seekTarget : P.pos);
    // while paused the end time keeps moving later, so refresh it every 20 s
    clearInterval(P.pauseClock);
    if (pause) { P.pauseClock = setInterval(function () { if (P && P.paused) showPos(P.pos); else clearInterval(P.pauseClock); }, 20000); report(false); }
    wake();
  }
  // leaving the player (Return, Stop, end of the last episode). Setting "Zurück nach einer Folge" (prefs player_back, user request
  // 2026-11-17): an episode leads to its series page (default) - also when it was started from "Weiterschauen" on the home screen;
  // "origin" goes back to where it was started. stop = false when the playback already ended (finished() reported it).
  function leavePlayer(stop) {
    var it = P && P.item, show = it && it.type === "episode" && it.show ? it.show.id : null, sn = it ? it.season_number : null;
    // also when it ended by itself: AVPlay stays open otherwise and its subtitles (e.g. the credits of "Der Schacht 2")
    // stayed on the home screen (2026-11-30); finished() already reported "watched", so no second report then
    stopPlayer(!stop);
    var prev = stack[stack.length - 2];
    if (show && PREFS.player_back !== "origin" && !(prev && prev.name === "detail" && prev.args && prev.args.id === show)) {
      stack.pop();
      return go("detail", sn != null ? {id: show, season: sn} : {id: show});
    }
    back();
  }
  function stopPlayer(noReport) {
    if (!P) return;
    clearInterval(P.pauseClock); clearTimeout(P.hideTimer);
    if (!noReport && !P.ended) report(false);
    if ($("sub")) $("sub").textContent = "";
    try { if (av) { av.setSilentSubtitle(true); } } catch (e) {}
    try { if (av) { av.stop(); av.close(); } } catch (e) {}
    var v = $("vid"); if (v) { v.pause(); v.removeAttribute("src"); v.parentNode.removeChild(v); }
    $("av-player").style.display = "none"; $("screen").style.background = ""; document.body.style.background = ""; document.documentElement.style.background = "";
    P = null;
  }
  function playerControl(c) {
    if (c === "skip") return doSkip();
    if (c === "nextnow") return playNext(false);
    if (c === "nextclose") return closeNextCard();
    if (c === "stillgo") return playNext(false);
    if (c === "stillno") { return leavePlayer(true); }
    if (c === "pp" || c === "tl") return togglePause();
    if (c === "back") { return leavePlayer(true); }
    if (c === "restart") {  // ends a jump still under way (its timer would otherwise jump back to the scrubbed spot)
      endScrub(); P.wantPlay = false;
      P.paused = false; setMode(); P.seekTarget = 0; return doSeek(0, true);
    }
    if (c.indexOf("menu:") === 0) return openMenu(c.slice(5));
    if (c.indexOf("audio:") === 0) { closeMenu(false); pickAudio(+c.slice(6)); var ca = screen.querySelector('[data-id="ch-audio"]'); if (ca) setFocus(ca); return; }
    if (c.indexOf("combo:") === 0) { var cp = c.split(":"); return pickCombo(+cp[1], cp[2]); }
    if (c.indexOf("sub:") === 0) { closeMenu(false); pickSub(c.slice(4)); var cs = screen.querySelector('[data-id="ch-sub"]'); if (cs) setFocus(cs); return; }
    if (c.indexOf("rate:") === 0) return rate(+c.slice(5));
    if (c === "next" && P.next) { var n = P.next; report(false); return replace("play", {id: n.id}); }
    if (c === "prev" && P.prev) { var pv = P.prev; report(false); return replace("play", {id: pv.id, t: 0}); }  // previous episode: always from the beginning
  }

  // ------------------------------------------------------------ keys
  function onOk() {
    var el = focused; if (!el) { if (handlers.retry) { var r = handlers.retry; handlers.retry = null; r(); } return; }
    var name = stack.length ? stack[stack.length - 1].name : "";
    if (el.getAttribute("data-exit")) return el.getAttribute("data-exit") === "yes" ? exitApp() : back();
    if (el.getAttribute("data-pairretry")) { handlers.retry = null; return screens.pair(); }
    if (el.getAttribute("data-chserver")) { try { LaternaAndroid.changeServer(); } catch (e) {} return; }
    if (el.getAttribute("data-rldask")) { var rlNow = el.getAttribute("data-rldask") === "now"; back(); if (rlNow) reloadApp(); return; }
    if (el.getAttribute("data-updask")) { var upNow = el.getAttribute("data-updask") === "now"; back(); if (upNow) installNow(); return; }
    if (el.getAttribute("data-hero")) return heroOpen();
    if (el.getAttribute("data-epw")) return epWatchToggle(el);
    if (el.getAttribute("data-policy")) return policyAnswer(el.getAttribute("data-policy"));
    if (el.getAttribute("data-go")) return sideAction(el);
    if (el.getAttribute("data-manage") === "1") return ensureManage("manage");
    if (el.getAttribute("data-manage")) { var pa = stack[stack.length - 1].args; pa.manage = false; pa.fsel = '[data-id="p-manage"]'; return endManage(function () { screens.profiles(pa); }); }
    if (name === "profiles") return pickProfile(el);
    if (el.getAttribute("data-avatar")) return go("avatars");
    if (el.getAttribute("data-tileorder")) return go("tileorder");
    if (el.getAttribute("data-layout")) return go("layout");
    if (el.getAttribute("data-pback")) {  // same setting as Einstellungen › Allgemein › "Zurück nach einer Folge" in the browser
      var pb = PREFS.player_back === "origin" ? "show" : "origin";
      return api("PUT", "/me/prefs", {player_back: pb}, function (err, p) {
        if (err) return toast(err, 6000);
        PREFS.player_back = (p && p.player_back) || pb;
        el.textContent = "Zurück nach einer Folge: " + (PREFS.player_back === "origin" ? "wo gestartet" : "zur Serie");
        toast(PREFS.player_back === "origin" ? "Zurück führt dorthin, wo du gestartet hast" : "Zurück führt zur Serie", 2500);
      });
    }
    if (name === "layout" && el.getAttribute("data-ly")) return layoutSave(el.getAttribute("data-ly"));
    if (name === "tileorder" && (el.getAttribute("data-to") || el.getAttribute("data-tomode") || el.getAttribute("data-toreset") || el.getAttribute("data-torow") || el.getAttribute("data-toact"))) return toAction(el);
    if (el.getAttribute("data-logout")) return signOut(el);
    if (el.getAttribute("data-preset")) return pickPreset(el);
    if (el.getAttribute("data-k")) return keyPress(el);
    if (el.getAttribute("data-genre")) return pickGenre(el);
    if (el.getAttribute("data-person")) return pickPerson(el);
    if (el.getAttribute("data-np")) return npAction(el.getAttribute("data-np"));
    if (el.hasAttribute("data-age")) { NP.age = el.getAttribute("data-age");  /* "" = no limit, so test for the attribute itself */ if (NP.edit) return saveManaged(NP.edit.id, {max_age: NP.age === "" ? null : +NP.age}, "Altersfreigabe geändert"); return go("nppin"); }
    if (el.getAttribute("data-ed")) return editAction(el.getAttribute("data-ed"));
    if (el.getAttribute("data-del")) return deleteProfile(el.getAttribute("data-del"));
    if (el.getAttribute("data-upd")) return SHELL ? reloadApp() : installNow();
    if (name === "pin") return pinKey(el.getAttribute("data-key"));
    if (name === "play") return playerControl(el.getAttribute("data-c") || "");
    if (el.getAttribute("data-sort")) { stack[stack.length - 1].args.sort = el.getAttribute("data-sort"); stack[stack.length - 1].focusId = el.getAttribute("data-id"); return screens.library(stack[stack.length - 1].args); }
    if (el.getAttribute("data-xclose")) { stopTrailer(); return back(); }
    if (el.getAttribute("data-label")) return go("label", {kind: el.getAttribute("data-label"), name: el.getAttribute("data-name")});
    if (el.getAttribute("data-item")) return openItem(el);
    if (name === "detail") return detailAction(el);
    if (el.tagName === "INPUT") { try { el.focus(); } catch (e) {} }
  }
  function onKey(ev) {
    var k = ev.keyCode, name = stack.length ? stack[stack.length - 1].name : "";
    AUTO_CHAIN = 0;  // someone is there: the "Schaust du noch?" count starts again
    if (name === "play" && P) {
      if (P.still) {  // "Schaust du noch?": only its two buttons; Return = Abbrechen
        ev.preventDefault();
        if (k === K.BACK || k === K.ESC || k === K.STOP) { return leavePlayer(true); }
        if (k === K.LEFT || k === K.RIGHT) { var sb = screen.querySelectorAll("#pstill .f"); if (sb.length > 1) setFocus(sb[k === K.LEFT ? 0 : 1]); return; }
        if (k === K.OK) return onOk();
        if (k === K.PLAY || k === K.PLAYPAUSE) return playNext(false);
        return;
      }
      if (P.menu) {  // a drop-down menu is open: up/down/OK inside it, Back closes it, nothing leaks to the player
        ev.preventDefault();
        if (k === K.BACK || k === K.ESC) return closeMenu();
        if (k === K.UP || k === K.DOWN) return move(k === K.UP ? "up" : "down");
        if (k === K.OK) return onOk();
        return;
      }
      var wasHidden = !P.osd;
      if (k === K.BACK || k === K.ESC) {
        ev.preventDefault();
        if (P.scrub) return cancelScrub();
        if (!wasHidden && !P.paused) { P.osd = false; setMode(); return; }  // first Back only hides the controls
        return leavePlayer(true);
      }
      wake();
      if (k === K.PLAY) return togglePause(false);
      if (k === K.PAUSE) return togglePause(true);
      if (k === K.PLAYPAUSE) return togglePause();
      if (k === K.STOP) { return leavePlayer(true); }
      if (k === K.FF) return scrub(1);
      if (k === K.RW) return scrub(-1);
      if (k === K.LEFT || k === K.RIGHT) {
        var c = focused && focused.getAttribute("data-c");
        // only on the timeline / play button (or with hidden controls): in the bar below (Von Anfang an, Ton, Vorherige
        // Folge …) ←/→ move the focus, also right after a jump - before, they kept jumping and OK hit the wrong button
        if (wasHidden || c === "tl" || c === "pp") { ev.preventDefault(); return scrub(k === K.LEFT ? -1 : 1); }
      }
      if (wasHidden && k === K.OK && P.skip) {  // the offer on the picture (skip button / next episode) is what OK means here
        var sk = $("pskip") && $("pskip").style.display !== "none" ? $("pskip") : ($("pnext") && $("pnext").style.display !== "none" ? $("pnext").querySelector('[data-c="nextnow"]') : null);
        if (sk) { setFocus(sk); return onOk(); }
      }
      if (wasHidden && (k === K.UP || k === K.DOWN || k === K.OK)) { if (k === K.OK) return togglePause(); return; }  // first press only shows the controls
    }
    if (name === "xvideo" && XT) {  // trailer: Return/Stop end it, the media keys pause and continue
      if (k === K.BACK || k === K.ESC || k === K.STOP) { ev.preventDefault(); stopTrailer(); return back(); }
      if (k === K.PLAY) return trailerPause(false);
      if (k === K.PAUSE) return trailerPause(true);
      if (k === K.PLAYPAUSE) return trailerPause();
    }
    if (name === "pin" && k >= 48 && k <= 57) return pinKey(String(k - 48));
    if (name === "tileorder" && toKey(k)) { if (ev.preventDefault) ev.preventDefault(); return; }
    if (focused && focused.tagName === "INPUT" && (k === K.LEFT || k === K.RIGHT || k === K.BACKSPACE)) return;  // let the text field handle it
    switch (k) {
      case K.LEFT: ev.preventDefault(); if (heroKey(-1)) return; return move("left");  // on the banner too: ← opens the menu (user wish 2026-11-19), → pages through the titles
      case K.RIGHT: ev.preventDefault(); if (heroKey(1)) return; return move("right");
      case K.UP: ev.preventDefault(); return move("up");
      case K.DOWN: ev.preventDefault(); return move("down");
      case K.OK: ev.preventDefault(); return onOk();
      case K.BACK: case K.ESC: ev.preventDefault(); clearInterval(pairPoll); return back();
      case K.EXIT: return exitApp();
      case K.CHUP: for (var i = 0; i < 6; i++) move("up"); return;
      case K.CHDOWN: for (var j = 0; j < 6; j++) move("down"); return;
    }
  }
  document.addEventListener("keydown", onKey);
  // Android TV / Fire TV: the native app forwards Back and media keys with the Tizen key codes
  window.laternaKey = function (code) {
    if (window.LaternaScreensaver && LaternaScreensaver.isShown()) return LaternaScreensaver.hide();  // the key only ends the screensaver
    if (window.LaternaScreensaver) LaternaScreensaver.setActive();
    lastKeyAt = Date.now();
    onKey({keyCode: code, preventDefault: function () {}});
  };
  // Bildschirmschoner: lanterns after the household's idle time (Einstellungen › Haushalt), never in the player / a trailer
  if (window.LaternaScreensaver) LaternaScreensaver.init({
    fetchMinutes: function (cb) {
      if (!token) return;
      api("GET", "/screensaver", null, function (err, r) { if (!err && r) cb({minutes: r.minutes, style: r.style}); });
      // the start screen setting for the next start (read before the server answers, see splash())
      api("GET", "/startscreen", null, function (err, r) { if (!err && r) try { localStorage.setItem("laterna.startscreen", JSON.stringify({style: r.style, sound: r.sound})); } catch (e) {} });
    },
    fetchArt: function (cb) {
      if (!token) { cb([]); return; }
      api("GET", "/screensaver/art?n=40", null, function (err, r) {
        var out = [], i, items = (!err && r && r.items) || [];
        for (i = 0; i < items.length; i++) out.push({title: items[i].title, sub: items[i].sub, url: img(items[i].url)});
        cb(out);
      });
    },
    busy: function () { var n = stack.length ? stack[stack.length - 1].name : ""; return !!P || n === "play" || n === "xvideo"; }
  });
  function registerKeys() {
    var keys = ["MediaPlayPause", "MediaPlay", "MediaPause", "MediaStop", "MediaFastForward", "MediaRewind", "ChannelUp", "ChannelDown",
                "0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "ColorF0Red", "ColorF1Green", "ColorF2Yellow", "ColorF3Blue"];
    for (var i = 0; i < keys.length; i++) { try { tizen.tvinputdevice.registerKey(keys[i]); } catch (e) {} }
  }
  document.addEventListener("visibilitychange", function () { if (!document.hidden) return; if (P) togglePause(true); else if (XT) trailerPause(true); else installPending("hidden"); });

  // ------------------------------------------------------------ start
  function start(afterSwitch) {
    api("GET", "/auth/me", null, function (err, u) {
      if (err) { if (!token) return showPair(); stack = []; return go("pair"); }
      me = u;
      if (window.LaternaScreensaver) LaternaScreensaver.refresh();
      checkUpdate();  // right at app start, before the profile picker: nothing is playing yet
      api("GET", "/me/prefs", null, function (e3, pr) {
        PREFS = pr || {};  // own languages and hidden libraries, before the menu is drawn
        api("GET", "/libraries", null, function (e2, l) {
          libs = l || [];
          stack = [];
          if (me.must_rename && afterSwitch) return renameScreen();  // this profile was just chosen and its name is blocked: new one first
          if (me.must_rename) { store("picked_session", "1"); return go("profiles", {force: true}); }  // others in the household stay usable
          if (!afterSwitch && !store("picked_session")) { store("picked_session", "1"); return go("profiles", {}); }
          if ((PREFS.policy_ok || 0) < 1) return go("policy");  // the privacy notice, once per profile
          go("home");
        });
      });
    });
  }
  // ------------------------------------------------------------ updates
  // Samsung: the server installs the newer TV app over the developer mode. The app checks at start and every 15 minutes;
  // since 1.38 a window asks "Jetzt aktualisieren" / "Später" (never during playback). Otherwise the server installs it when
  // the app is closed or sent to the background, and "Jetzt aktualisieren" on the info page installs it right away.
  // Android updates itself natively.
  var updateChecked = false, UPD = null;
  function showUpdateScreen(version) {
    hideUpdateScreen();
    var d = document.createElement("div"); d.id = "updscreen"; d.className = "splash upd run";
    d.innerHTML = '<div class="splash-in"><img src="logo.svg" alt="" class="updlogo"><div class="updtitle">Aktualisierung</div>' +
      '<div class="updsub">Laterna wird auf Version ' + esc(version) + ' aktualisiert.<br>Bitte den Fernseher nicht ausschalten.</div>' +
      '<div class="updstep" id="updstep">Neue Version wird vorbereitet …</div><div class="updbar fill"><i></i></div></div>';
    document.body.appendChild(d);
    var steps = [[7000, "Neue Version wird übertragen …"], [14000, "Wird installiert …"], [22000, "Laterna startet gleich neu …"]];
    for (var i = 0; i < steps.length; i++) (function (st) { setTimeout(function () { var e = $("updstep"); if (e) e.textContent = st[1]; }, st[0]); })(steps[i]);
  }
  function hideUpdateScreen() { var d = $("updscreen"); if (d) d.parentNode.removeChild(d); }
  // full-screen update (like the TV's own updates): the server replaces the app over the developer mode and starts it again
  function runUpdate(version) {
    showUpdateScreen(version);
    api("POST", "/tv/self-update", {when: "now"}, function (err, r) {
      if (!err && r && r.ok) { setTimeout(function () { hideUpdateScreen(); toast("Das Update dauert länger als erwartet – Laterna startet gleich neu.", 8000); }, 180000); return; }
      hideUpdateScreen();
      toast("Update gerade nicht möglich" + (r && r.reason ? " (" + r.reason + ")" : "") + " – Laterna versucht es beim Verlassen der App erneut.", 7000);
    });
  }
  setInterval(function () { recheck(); }, 15 * 60 * 1000);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) recheck(); });
  function recheck() {
    var name = stack.length ? stack[stack.length - 1].name : "";
    if (!token || name === "play" || name === "pair") return;
    updateChecked = false; checkUpdate();
  }
  function checkUpdate() {
    if (updateChecked || window.LaternaAndroid) return; updateChecked = true;
    api("GET", "/apps", null, function (err, v) {
      // since 1.46: the server has newer TV code than the one running -> offer to reload (no install, no developer mode)
      if (!err && v && SHELL && v.tizen_code && v.tizen_code !== CODE) { RLD = {version: v.tizen, code: v.tizen_code}; askReload(); }
      // since 1.46 only a new shell needs a reinstall; everything else is loaded from the server at the next start
      if (err || !v || !v.tizen || (SHELL ? !v.tizen_shell || v.tizen_shell === SHELL : v.tizen === VERSION)) { UPD = null; return; }
      api("POST", "/tv/self-update", {check: true}, function (e2, r) {
        if (e2 || !r || !r.ok || !r.pending) { UPD = null; return; }
        UPD = {version: r.version};
        askUpdate();  // since 1.38: ask with a window ("Jetzt aktualisieren" / "Später") instead of updating or only announcing it
      });
    });
  }
  // the update window: as soon as an update is ready - but never during a film or trailer and never in the middle of a PIN,
  // pairing or profile edit; it waits until the user is back in the menus. After "Später" it does not ask again for that
  // version until Laterna is started again; the button stays on the info page and the server installs it when the app is closed.
  var ASK_ON = {home: 1, library: 1, watchlist: 1, label: 1, info: 1, search: 1, detail: 1}, updAsked = null, askTimer = null;
  function askUpdate() {
    clearTimeout(askTimer);
    if (!UPD || updAsked === UPD.version) return;
    var name = stack.length ? stack[stack.length - 1].name : "";
    if (P || XT || !ASK_ON[name] || $("updscreen")) { askTimer = setTimeout(askUpdate, 5000); return; }
    updAsked = UPD.version;
    go("updask", {version: UPD.version});
  }
  screens.updask = function (args) {
    render("updask", '<div class="exitask"><div class="exitq">Laterna ' + esc(args.version) + " ist da</div>" +
      '<div class="updaskhint">Das Update dauert etwa eine halbe Minute, danach startet Laterna von selbst neu.<br>' +
      "Mit „Später“ findest du den Knopf unter Info. Spätestens beim Verlassen der App wird es installiert.</div>" +
      '<span class="btn f" data-id="u-later" data-updask="later">Später</span><span class="btn primary f" data-id="u-now" data-updask="now">Jetzt aktualisieren</span></div>',
      null, {focus: '[data-id="u-now"]'});
  };
  // the app is closing or going to the background: let the server replace it now, without starting it again
  function installPending(when, cb) {
    if (!UPD || !token) { if (cb) cb(); return; }
    var done = false, fin = function () { if (done) return; done = true; UPD = null; if (cb) cb(); };
    api("POST", "/tv/self-update", {when: when}, fin);
    setTimeout(fin, 1500);
  }
  function installNow() { runUpdate(UPD ? UPD.version : ""); }

  // since 1.46: new TV code on the server. The shell loads app.js/style.css from the server at every start, so a reload is the
  // whole update - on every TV, in the home network or outside, with or without developer mode. Asked like an update (never
  // during playback); after "Später" it happens by itself the next time the app goes to the background.
  var RLD = null, rldAsked = null, rldTimer = null;
  function askReload() {
    clearTimeout(rldTimer);
    if (!RLD || rldAsked === RLD.code) return;
    var name = stack.length ? stack[stack.length - 1].name : "";
    if (P || XT || !ASK_ON[name] || $("updscreen")) { rldTimer = setTimeout(askReload, 5000); return; }
    rldAsked = RLD.code;
    go("rldask", {version: RLD.version});
  }
  screens.rldask = function (args) {
    render("rldask", '<div class="exitask"><div class="exitq">Neue Laterna-Version ' + esc(args.version) + "</div>" +
      '<div class="updaskhint">Laterna lädt die neue Version in wenigen Sekunden, ohne Installation.<br>' +
      "Mit „Später“ passiert das von selbst, wenn du die App das nächste Mal verlässt.</div>" +
      '<span class="btn f" data-id="r-later" data-rldask="later">Später</span><span class="btn primary f" data-id="r-now" data-rldask="now">Jetzt laden</span></div>',
      null, {focus: '[data-id="r-now"]'});
  };
  // same full-screen "Aktualisierung" as an installed update, only much shorter (nothing is installed)
  function reloadApp() {
    hideUpdateScreen();
    var d = document.createElement("div"); d.id = "updscreen"; d.className = "splash upd run";
    d.innerHTML = '<div class="splash-in"><img src="logo.svg" alt="" class="updlogo"><div class="updtitle">Aktualisierung</div>' +
      '<div class="updsub">Laterna wird auf Version ' + esc(RLD ? RLD.version : "") + ' aktualisiert.<br>Bitte den Fernseher nicht ausschalten.</div>' +
      '<div class="updstep">Neue Version wird geladen …</div><div class="updbar"><i></i></div></div>';
    document.body.appendChild(d);
    setTimeout(function () { location.reload(); }, 2500);
  }
  document.addEventListener("visibilitychange", function () { if (document.hidden && RLD && !P) location.reload(); });

  // user wish 2026-12-01: updates start by themselves. A TV that stays on Laterna never closed the app, so "Später" (or no
  // answer at all) kept the old version for days. After 10 minutes without a key press - never during a film, a trailer or
  // the update itself - new code is loaded and a new shell installed without asking; Laterna then starts again as usual.
  var lastKeyAt = Date.now(), IDLE_UPDATE = 10 * 60000;
  ["keydown", "mousedown", "touchstart"].forEach(function (t) { window.addEventListener(t, function () { lastKeyAt = Date.now(); }, true); });
  setInterval(function () {
    if ((!RLD && !UPD) || P || XT || $("updscreen") || Date.now() - lastKeyAt < IDLE_UPDATE) return;
    var name = stack.length ? stack[stack.length - 1].name : "";
    if (name === "play" || name === "xvideo" || name === "pair") return;
    lastKeyAt = Date.now();  // one try per idle period
    if (UPD) runUpdate(UPD.version); else location.reload();
  }, 30000);

  // start screen: optional sound from the server (/static/intro.mp3), then fade out; any key skips it
  // „Heinzelmännchen klopft an“ – the same markup as app/web/templates/partials/splash_gnome.html (a test keeps both equal)
  var SPLASH_GNOME = "<div class=\"spg\" aria-hidden=\"true\" style=\"display:none\">\n  <div class=\"spg-beam\"></div>\n  <div class=\"spg-walk\"><div class=\"spg-bob\"><svg viewBox=\"0 0 64 84\" width=\"100%\" height=\"100%\" style=\"overflow:visible\">\n    <defs><linearGradient id=\"spgLGlass\" x1=\"0\" y1=\"0\" x2=\"0\" y2=\"1\"><stop offset=\"0\" stop-color=\"#4f8cff\"/><stop offset=\"1\" stop-color=\"#7b3fe4\"/></linearGradient><linearGradient id=\"spgMetal\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"0\"><stop offset=\"0\" stop-color=\"#c9c9d1\"/><stop offset=\"1\" stop-color=\"#8d8d97\"/></linearGradient><radialGradient id=\"spgGlow\"><stop offset=\"0\" stop-color=\"#b4c2ff\" stop-opacity=\".8\"/><stop offset=\".4\" stop-color=\"#7b6cf0\" stop-opacity=\".28\"/><stop offset=\"1\" stop-color=\"#6c5ce7\" stop-opacity=\"0\"/></radialGradient>\n      <radialGradient id=\"spgSkin\" cx=\".42\" cy=\".38\" r=\".7\"><stop offset=\"0\" stop-color=\"#f6d6b8\"/><stop offset=\".7\" stop-color=\"#e5b48f\"/><stop offset=\"1\" stop-color=\"#cf9572\"/></radialGradient>\n      <radialGradient id=\"spgNose\" cx=\".38\" cy=\".32\"><stop offset=\"0\" stop-color=\"#f6c0a2\"/><stop offset=\"1\" stop-color=\"#c7805f\"/></radialGradient>\n      <radialGradient id=\"spgIris\" cx=\".4\" cy=\".35\"><stop offset=\"0\" stop-color=\"#8fb0e0\"/><stop offset=\"1\" stop-color=\"#2f4f82\"/></radialGradient>\n      <linearGradient id=\"spgCap\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\".3\"><stop offset=\"0\" stop-color=\"#e6493e\"/><stop offset=\".6\" stop-color=\"#c4322c\"/><stop offset=\"1\" stop-color=\"#951f1a\"/></linearGradient>\n      <linearGradient id=\"spgBeard\" x1=\"0\" y1=\"0\" x2=\"0\" y2=\"1\"><stop offset=\"0\" stop-color=\"#fdfcf8\"/><stop offset=\".6\" stop-color=\"#ebe6dc\"/><stop offset=\"1\" stop-color=\"#d3ccbf\"/></linearGradient>\n      <linearGradient id=\"spgCoat\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"0\"><stop offset=\"0\" stop-color=\"#22457f\"/><stop offset=\".55\" stop-color=\"#2f5aa8\"/><stop offset=\"1\" stop-color=\"#3d6cc0\"/></linearGradient>\n      <linearGradient id=\"spgGlass\" x1=\"0\" y1=\"0\" x2=\"0\" y2=\"1\"><stop offset=\"0\" stop-color=\"#fff0b8\"/><stop offset=\"1\" stop-color=\"#ffb347\"/></linearGradient></defs>\n    <circle cx=\"50\" cy=\"69\" r=\"22\" fill=\"url(#spgGlow)\"/>\n    <g class=\"spg-leg spg-la\"><rect x=\"22\" y=\"62\" width=\"7\" height=\"15\" rx=\"3\" fill=\"#22335f\"/><path d=\"M19 75h12q2 0 2 3v3H19z\" fill=\"#2c1c12\"/></g>\n    <g class=\"spg-leg spg-lb\"><rect x=\"31\" y=\"62\" width=\"7\" height=\"15\" rx=\"3\" fill=\"#2b3f73\"/><path d=\"M29 75h12q2 0 2 3v3H29z\" fill=\"#3a2618\"/></g>\n    <path d=\"M16 66q-1-18 14-22 15 4 14 22z\" fill=\"url(#spgCoat)\"/><path d=\"M16 66q-1-18 14-22q-8 6-9 22z\" fill=\"#1a3466\" opacity=\".45\"/>\n    <rect x=\"16\" y=\"58\" width=\"28\" height=\"4\" fill=\"#3a2618\"/><rect x=\"28\" y=\"57.5\" width=\"5\" height=\"5\" rx=\"1\" fill=\"#d9b44a\" stroke=\"#9c7a24\" stroke-width=\".5\"/>\n    \n    <ellipse cx=\"23.4\" cy=\"37.2\" rx=\"1.9\" ry=\"2.8\" fill=\"url(#spgSkin)\"/><circle cx=\"30\" cy=\"36\" r=\"7.8\" fill=\"url(#spgSkin)\"/>\n    <circle cx=\"26.4\" cy=\"38.8\" r=\"1.7\" fill=\"#ee8a80\" opacity=\".5\"/><circle cx=\"33.6\" cy=\"39\" r=\"1.3\" fill=\"#ee8a80\" opacity=\".5\"/>\n    <ellipse cx=\"28.5\" cy=\"35.3\" rx=\"1.65\" ry=\"1.85\" fill=\"#fff\"/><ellipse cx=\"33\" cy=\"35.3\" rx=\"1.45\" ry=\"1.75\" fill=\"#fff\"/>\n    <circle cx=\"28.9\" cy=\"35.5\" r=\"1.05\" fill=\"url(#spgIris)\"/><circle cx=\"33.4\" cy=\"35.5\" r=\".95\" fill=\"url(#spgIris)\"/><circle cx=\"28.9\" cy=\"35.5\" r=\".5\" fill=\"#111\"/><circle cx=\"33.4\" cy=\"35.5\" r=\".45\" fill=\"#111\"/>\n    <circle cx=\"29.2\" cy=\"35.1\" r=\".28\" fill=\"#fff\"/><circle cx=\"33.7\" cy=\"35.1\" r=\".26\" fill=\"#fff\"/>\n    <path d=\"M26.8 34.2q1.7-1.1 3.4 0M31.6 34.2q1.4-.9 2.9 0\" stroke=\"#8a5a40\" stroke-width=\".45\" fill=\"none\"/>\n    <path d=\"M26.2 32.7q2-1.5 4.2-.3M31.3 32.3q1.8-1 3.8.5\" stroke=\"#f4f1ea\" stroke-width=\"1.5\" stroke-linecap=\"round\" fill=\"none\"/>\n    <path d=\"M22.2 32.6q-.6 4 1.2 6.6q2.6 3 6.4 2.8q4.2-.2 8.2-3.4q1.2 7-1.4 12.6q-2.4 5.2-6 8.4q-4.4-3.4-7-9q-2.8-6.2-1.4-18z\" fill=\"url(#spgBeard)\"/>\n    <path d=\"M25.6 42.2q1 5 3.4 10M29.6 43.2q.3 5 1.4 11M33.4 42.8q-.4 4-1.4 9\" stroke=\"rgba(0,0,0,.13)\" stroke-width=\".4\" fill=\"none\"/>\n    <path d=\"M29.4 40.6q2.6-2.6 5.6-1.2q2.8-1.8 4.8.6q-1 1.6-3.2 1.2q-1.4-.2-1.8-.8q-.6 1-2.2 1.2q-2 .2-3.2-1z\" fill=\"#f6f3ed\" stroke=\"rgba(0,0,0,.12)\" stroke-width=\".4\"/>\n    <circle cx=\"35.2\" cy=\"37.6\" r=\"2.4\" fill=\"url(#spgNose)\"/><circle cx=\"34.6\" cy=\"36.9\" r=\".7\" fill=\"#fff\" opacity=\".5\"/>\n    <path d=\"M20 30Q22 8 35 0q4 3 2 7Q36 20 41 30z\" fill=\"url(#spgCap)\"/><path d=\"M27 27q3-11 8-22M23 28q1-8 4-13\" stroke=\"#7d1712\" stroke-width=\".8\" fill=\"none\" opacity=\".35\"/>\n    <path d=\"M19 28.5h23q1 3-1 4H20q-2-1-1-4z\" fill=\"#8e1f1a\"/><path d=\"M20 29.4h21\" stroke=\"#d24b42\" stroke-width=\".5\" opacity=\".6\"/>\n    <path d=\"M38 48L43 55L49.4 55.6\" stroke=\"#1c3a74\" stroke-width=\"5.2\" stroke-linecap=\"round\" stroke-linejoin=\"round\" fill=\"none\"/><path d=\"M38 48L43 55L49.4 55.6\" stroke=\"#2f5aa8\" stroke-width=\"4.4\" stroke-linecap=\"round\" stroke-linejoin=\"round\" fill=\"none\"/><path d=\"M47.3 55.4L49.2 55.6\" stroke=\"#24478a\" stroke-width=\"5\" stroke-linecap=\"round\"/><g class=\"spg-swing\"><g transform=\"translate(36.96 53.40) scale(0.42)\"><path d=\"M27 11a5 5 0 0 1 10 0\" fill=\"none\" stroke=\"url(#spgMetal)\" stroke-width=\"2.4\" stroke-linecap=\"round\"/><path d=\"M23 15h18l-3 6H26z\" fill=\"url(#spgMetal)\"/><rect x=\"30\" y=\"11\" width=\"4\" height=\"4\" rx=\"1\" fill=\"#c9c9d1\"/><rect x=\"24.5\" y=\"21\" width=\"15\" height=\"24\" rx=\"2\" fill=\"#1b1b21\" stroke=\"url(#spgMetal)\" stroke-width=\"2\"/><rect x=\"27\" y=\"23.5\" width=\"10\" height=\"19\" rx=\"1.2\" fill=\"url(#spgLGlass)\"/><path d=\"M28.5 27.7v10.6l7-5.3z\" fill=\"#f3efff\"/><rect x=\"22\" y=\"45\" width=\"20\" height=\"4.5\" rx=\"1.5\" fill=\"url(#spgMetal)\"/></g></g><g transform=\"translate(50.4 55.6) rotate(15)\"><path d=\"M-2.6-2q2.6-1.4 4.8-.2q1.6 1 1.4 2.8q-.2 1.8-2.1 2.4q-2.5.8-4.1-.6q-1.3-1.2-.7-2.7z\" fill=\"url(#spgSkin)\" stroke=\"#b98060\" stroke-width=\".35\"/><path d=\"M.6-1.5q.9.5 1.3 1.5M-.4-.5q.9.5 1.3 1.4M-1.2.7q.8.5 1.2 1.2\" stroke=\"#c48d6d\" stroke-width=\".35\" fill=\"none\"/><ellipse cx=\"-1.3\" cy=\"-1.9\" rx=\"1.6\" ry=\".95\" transform=\"rotate(-25 -1.3 -1.9)\" fill=\"url(#spgSkin)\" stroke=\"#b98060\" stroke-width=\".3\"/></g>\n  </svg></div></div>\n  <div class=\"spg-front\"><svg viewBox=\"0 0 100 130\" width=\"100%\" height=\"100%\" style=\"overflow:visible\">\n    <circle cx=\"24\" cy=\"112\" r=\"30\" fill=\"url(#spgGlow)\"/>\n    <rect x=\"37\" y=\"100\" width=\"10\" height=\"20\" rx=\"4\" fill=\"#22335f\"/><rect x=\"53\" y=\"100\" width=\"10\" height=\"20\" rx=\"4\" fill=\"#2b3f73\"/>\n    <path d=\"M33 117h15q3 0 3 4v4H33z\" fill=\"#3a2618\"/><path d=\"M52 117h15v8H49v-4q0-4 3-4z\" fill=\"#3a2618\"/><path d=\"M34 123.5h16M50 123.5h16\" stroke=\"#5a3d28\" stroke-width=\"1\"/>\n    <path d=\"M28 104q-2-34 22-40 24 6 22 40z\" fill=\"url(#spgCoat)\"/><path d=\"M50 66v26\" stroke=\"#1f3f7a\" stroke-width=\"1.2\"/><circle cx=\"50\" cy=\"75\" r=\"1.3\" fill=\"#d9b44a\"/><circle cx=\"50\" cy=\"83\" r=\"1.3\" fill=\"#d9b44a\"/>\n    <rect x=\"28\" y=\"92\" width=\"44\" height=\"5\" fill=\"#3a2618\"/><rect x=\"46\" y=\"90.8\" width=\"8\" height=\"7.4\" rx=\"1.5\" fill=\"#d9b44a\" stroke=\"#9c7a24\" stroke-width=\".8\"/><rect x=\"48.4\" y=\"92.8\" width=\"3.2\" height=\"3.4\" fill=\"#3a2618\"/>\n    <path d=\"M33 70q-10 10-11 26l5 1q2-13 10-22z\" fill=\"url(#spgCoat)\"/>\n    <circle cx=\"24.5\" cy=\"97.5\" r=\"3.6\" fill=\"url(#spgSkin)\"/><circle cx=\"21.6\" cy=\"96\" r=\"1.6\" fill=\"#e5b48f\"/><circle cx=\"23.5\" cy=\"94.8\" r=\"1.6\" fill=\"#e5b48f\"/><circle cx=\"25.8\" cy=\"94.8\" r=\"1.6\" fill=\"#e5b48f\"/>\n    <g transform=\"translate(8.50 96.50) scale(0.5)\"><path d=\"M27 11a5 5 0 0 1 10 0\" fill=\"none\" stroke=\"url(#spgMetal)\" stroke-width=\"2.4\" stroke-linecap=\"round\"/><path d=\"M23 15h18l-3 6H26z\" fill=\"url(#spgMetal)\"/><rect x=\"30\" y=\"11\" width=\"4\" height=\"4\" rx=\"1\" fill=\"#c9c9d1\"/><rect x=\"24.5\" y=\"21\" width=\"15\" height=\"24\" rx=\"2\" fill=\"#1b1b21\" stroke=\"url(#spgMetal)\" stroke-width=\"2\"/><rect x=\"27\" y=\"23.5\" width=\"10\" height=\"19\" rx=\"1.2\" fill=\"url(#spgLGlass)\"/><path d=\"M28.5 27.7v10.6l7-5.3z\" fill=\"#f3efff\"/><rect x=\"22\" y=\"45\" width=\"20\" height=\"4.5\" rx=\"1.5\" fill=\"url(#spgMetal)\"/></g>\n    <g class=\"spg-arm-rest\"><path d=\"M67 70q10 10 11 26l-5 1q-2-13-10-22z\" fill=\"url(#spgCoat)\"/><circle cx=\"75.5\" cy=\"97.5\" r=\"3.6\" fill=\"url(#spgSkin)\"/><path d=\"M73 99.5q2.5 1.5 5 0\" stroke=\"#c48d6d\" stroke-width=\".6\" fill=\"none\"/></g>\n    <g class=\"spg-arm-knock\"><path d=\"M64 74q10 0 13-8l5 2q-4 11-17 12z\" fill=\"url(#spgCoat)\"/><g class=\"spg-fist\">\n      <rect x=\"73.5\" y=\"58\" width=\"13\" height=\"12\" rx=\"5\" fill=\"url(#spgSkin)\" stroke=\"#b98060\" stroke-width=\".6\"/><path d=\"M77 58.6v5M80 58.3v5.4M83 58.6v5\" stroke=\"#c99a78\" stroke-width=\".7\"/>\n      <path d=\"M74 66q5 2.5 11-.5\" stroke=\"#b98060\" stroke-width=\"2\" stroke-linecap=\"round\" fill=\"none\"/><path d=\"M74 66q5 2.5 11-.5\" stroke=\"#e5b48f\" stroke-width=\"1.2\" stroke-linecap=\"round\" fill=\"none\"/></g></g>\n    <g class=\"spg-arm-point\"><path d=\"M63 69q12-1 23 3l-1.4 6q-11-3.6-22-2.4z\" fill=\"url(#spgCoat)\"/><g transform=\"translate(87.6 75.4) rotate(12) scale(.5)\"><path d=\"M-3 -6.5h13q7.5 0 7.5 7v1.5q0 7-7.5 7h-13z\" fill=\"url(#spgSkin)\" stroke=\"#a8705a\" stroke-width=\".8\"/><rect x=\"12\" y=\"-7.2\" width=\"21\" height=\"6.2\" rx=\"3.1\" fill=\"url(#spgSkin)\" stroke=\"#a8705a\" stroke-width=\".8\"/><path d=\"M28.6 -6.4h2.4a2.3 2.3 0 0 1 0 4.6h-2.4z\" fill=\"#f9e2d3\" stroke=\"#d9a98c\" stroke-width=\".4\"/><path d=\"M20 -6.6q.8 2.5 0 5M25 -6.6q.7 2.5 0 5\" stroke=\"#c99a78\" stroke-width=\".6\" fill=\"none\"/><rect x=\"9\" y=\"-1.4\" width=\"10\" height=\"3.8\" rx=\"1.9\" fill=\"url(#spgSkin)\" stroke=\"#a8705a\" stroke-width=\".8\"/><rect x=\"8.6\" y=\"2.2\" width=\"9.6\" height=\"3.8\" rx=\"1.9\" fill=\"url(#spgSkin)\" stroke=\"#a8705a\" stroke-width=\".8\"/><rect x=\"8\" y=\"5.6\" width=\"8.6\" height=\"3.6\" rx=\"1.8\" fill=\"url(#spgSkin)\" stroke=\"#a8705a\" stroke-width=\".8\"/><path d=\"M0 -2.4q7-1.6 13.5 1.8\" stroke=\"#a8705a\" stroke-width=\"5\" stroke-linecap=\"round\" fill=\"none\"/><path d=\"M0 -2.4q7-1.6 13.5 1.8\" stroke=\"#eab894\" stroke-width=\"3.4\" stroke-linecap=\"round\" fill=\"none\"/><path d=\"M-4 -7.5v17\" stroke=\"#24478a\" stroke-width=\"3.5\"/></g></g>\n    <ellipse cx=\"37\" cy=\"53\" rx=\"3\" ry=\"5\" fill=\"url(#spgSkin)\"/><ellipse cx=\"63\" cy=\"53\" rx=\"3\" ry=\"5\" fill=\"url(#spgSkin)\"/>\n    <circle cx=\"50\" cy=\"52\" r=\"13\" fill=\"url(#spgSkin)\"/><circle cx=\"42\" cy=\"56.5\" r=\"2.8\" fill=\"#ee8a80\" opacity=\".45\"/><circle cx=\"58\" cy=\"56.5\" r=\"2.8\" fill=\"#ee8a80\" opacity=\".45\"/>\n    <ellipse cx=\"45\" cy=\"50.5\" rx=\"2.9\" ry=\"3.2\" fill=\"#fff\"/><ellipse cx=\"55\" cy=\"50.5\" rx=\"2.9\" ry=\"3.2\" fill=\"#fff\"/>\n    <circle cx=\"45.3\" cy=\"50.8\" r=\"1.8\" fill=\"url(#spgIris)\"/><circle cx=\"55.3\" cy=\"50.8\" r=\"1.8\" fill=\"url(#spgIris)\"/><circle cx=\"45.3\" cy=\"50.8\" r=\".85\" fill=\"#111\"/><circle cx=\"55.3\" cy=\"50.8\" r=\".85\" fill=\"#111\"/>\n    <circle cx=\"46\" cy=\"50\" r=\".55\" fill=\"#fff\"/><circle cx=\"56\" cy=\"50\" r=\".55\" fill=\"#fff\"/>\n    <path d=\"M42 49q3-2.6 6 0M52 49q3-2.6 6 0\" stroke=\"#8a5a40\" stroke-width=\".55\" fill=\"none\"/>\n    <path d=\"M41 46.5q3.5-2.4 7-.4M52 46.1q3.5-2 7 .4\" stroke=\"#f4f1ea\" stroke-width=\"2.2\" stroke-linecap=\"round\" fill=\"none\"/>\n    <path d=\"M37.2 46Q35 68 50 84Q65 68 62.8 46Q62 57 56.5 60.5Q50 64 43.5 60.5Q38 57 37.2 46z\" fill=\"url(#spgBeard)\"/>\n    <path d=\"M41 60q2 10 7 19M46 63q1 9 3 17M54 63q-1 9-3 17M59 60q-2 10-7 19\" stroke=\"rgba(0,0,0,.12)\" stroke-width=\".55\" fill=\"none\"/>\n    <path d=\"M47 62.6q3 1.8 6 0q-3 1-6 0z\" fill=\"#c4685c\"/>\n    <ellipse cx=\"50\" cy=\"55.6\" rx=\"3.8\" ry=\"3.4\" fill=\"url(#spgNose)\"/><ellipse cx=\"48.8\" cy=\"54.4\" rx=\"1.2\" ry=\".8\" fill=\"#fff\" opacity=\".5\"/>\n    <path d=\"M50 59.4q-4-2.4-8-.2q-3 1.6-4.6 4.4q3-1.8 5.4-1.2q3.4.6 7.2-3z\" fill=\"#f6f3ed\" stroke=\"rgba(0,0,0,.12)\" stroke-width=\".4\"/>\n    <path d=\"M50 59.4q4-2.4 8-.2q3 1.6 4.6 4.4q-3-1.8-5.4-1.2q-3.4.6-7.2-3z\" fill=\"#f6f3ed\" stroke=\"rgba(0,0,0,.12)\" stroke-width=\".4\"/>\n    <path d=\"M35 45Q38 14 56 2q6 4 3 10Q58 30 65 45z\" fill=\"url(#spgCap)\"/><path d=\"M46 40q4-16 12-30M40 42q2-10 6-18\" stroke=\"#7d1712\" stroke-width=\"1.2\" fill=\"none\" opacity=\".35\"/>\n    <path d=\"M33 43h34q2 4-1 6H34q-3-2-1-6z\" fill=\"#8e1f1a\"/><path d=\"M34 44.4h32\" stroke=\"#d24b42\" stroke-width=\".8\" opacity=\".6\"/>\n  </svg><i class=\"spg-ring\"></i></div>\n</div>\n<div class=\"spp\" aria-hidden=\"true\" style=\"display:none\">\n  <div class=\"spp-r\"><svg viewBox=\"0 0 200 200\" width=\"100%\" height=\"100%\" style=\"overflow:visible\">\n    <defs><linearGradient id=\"sppLGlass\" x1=\"0\" y1=\"0\" x2=\"0\" y2=\"1\"><stop offset=\"0\" stop-color=\"#4f8cff\"/><stop offset=\"1\" stop-color=\"#7b3fe4\"/></linearGradient><linearGradient id=\"sppMetal\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"0\"><stop offset=\"0\" stop-color=\"#c9c9d1\"/><stop offset=\"1\" stop-color=\"#8d8d97\"/></linearGradient><radialGradient id=\"sppGlow\"><stop offset=\"0\" stop-color=\"#b4c2ff\" stop-opacity=\".8\"/><stop offset=\".4\" stop-color=\"#7b6cf0\" stop-opacity=\".28\"/><stop offset=\"1\" stop-color=\"#6c5ce7\" stop-opacity=\"0\"/></radialGradient>\n      <radialGradient id=\"sppSkin\" cx=\".42\" cy=\".38\" r=\".7\"><stop offset=\"0\" stop-color=\"#f6d6b8\"/><stop offset=\".7\" stop-color=\"#e5b48f\"/><stop offset=\"1\" stop-color=\"#cf9572\"/></radialGradient>\n      <linearGradient id=\"sppCap\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\".3\"><stop offset=\"0\" stop-color=\"#e6493e\"/><stop offset=\".6\" stop-color=\"#c4322c\"/><stop offset=\"1\" stop-color=\"#951f1a\"/></linearGradient>\n      <linearGradient id=\"sppBeard\" x1=\"0\" y1=\"0\" x2=\"0\" y2=\"1\"><stop offset=\"0\" stop-color=\"#fdfcf8\"/><stop offset=\".6\" stop-color=\"#ebe6dc\"/><stop offset=\"1\" stop-color=\"#d3ccbf\"/></linearGradient>\n      <radialGradient id=\"sppIris\" cx=\".4\" cy=\".35\"><stop offset=\"0\" stop-color=\"#8fb0e0\"/><stop offset=\"1\" stop-color=\"#2f4f82\"/></radialGradient>\n      <radialGradient id=\"sppNose\" cx=\".38\" cy=\".32\"><stop offset=\"0\" stop-color=\"#f6c0a2\"/><stop offset=\"1\" stop-color=\"#c7805f\"/></radialGradient>\n      <clipPath id=\"sppEyeClip\"><ellipse cx=\"94\" cy=\"116\" rx=\"9\" ry=\"10\"/><ellipse cx=\"126\" cy=\"116\" rx=\"9\" ry=\"10\"/></clipPath>\n      <linearGradient id=\"sppGlass\" x1=\"0\" y1=\"0\" x2=\"0\" y2=\"1\"><stop offset=\"0\" stop-color=\"#fff0b8\"/><stop offset=\"1\" stop-color=\"#ffb347\"/></linearGradient></defs>\n    <g class=\"spp-head\">\n      <circle cx=\"30\" cy=\"150\" r=\"62\" fill=\"url(#sppGlow)\"/>\n      <ellipse cx=\"65\" cy=\"124\" rx=\"7\" ry=\"11\" fill=\"url(#sppSkin)\"/><ellipse cx=\"155\" cy=\"124\" rx=\"7\" ry=\"11\" fill=\"url(#sppSkin)\"/>\n      <path d=\"M64 120q3 4 0 8M156 120q-3 4 0 8\" stroke=\"#b87a5a\" stroke-width=\"1.4\" fill=\"none\"/>\n      <ellipse cx=\"110\" cy=\"122\" rx=\"44\" ry=\"46\" fill=\"url(#sppSkin)\"/>\n      <circle cx=\"81\" cy=\"137\" r=\"11\" fill=\"#ee8a80\" opacity=\".4\"/><circle cx=\"139\" cy=\"137\" r=\"11\" fill=\"#ee8a80\" opacity=\".4\"/>\n      <path d=\"M85 125q9 4 18 0M117 125q9 4 18 0\" stroke=\"#c98d6c\" stroke-width=\"1.2\" fill=\"none\" opacity=\".7\"/>\n      <ellipse cx=\"94\" cy=\"116\" rx=\"9.5\" ry=\"10.5\" fill=\"#fff\" stroke=\"#c48d6d\" stroke-width=\".8\"/><ellipse cx=\"126\" cy=\"116\" rx=\"9.5\" ry=\"10.5\" fill=\"#fff\" stroke=\"#c48d6d\" stroke-width=\".8\"/>\n      <g clip-path=\"url(#sppEyeClip)\"><g class=\"spp-eyes\"><circle cx=\"94\" cy=\"117\" r=\"5.8\" fill=\"url(#sppIris)\"/><circle cx=\"126\" cy=\"117\" r=\"5.8\" fill=\"url(#sppIris)\"/>\n        <circle cx=\"94\" cy=\"117\" r=\"2.8\" fill=\"#111\"/><circle cx=\"126\" cy=\"117\" r=\"2.8\" fill=\"#111\"/><circle cx=\"96.2\" cy=\"114.6\" r=\"1.7\" fill=\"#fff\"/><circle cx=\"128.2\" cy=\"114.6\" r=\"1.7\" fill=\"#fff\"/></g></g>\n      <path d=\"M84 113q10-10 20 0q-10-6-20 0zM116 113q10-10 20 0q-10-6-20 0z\" fill=\"#e5b48f\"/><path d=\"M84.5 112.5q9.5-8 19 0M116.5 112.5q9.5-8 19 0\" stroke=\"#7a4a32\" stroke-width=\"1.3\" fill=\"none\"/>\n      <path d=\"M66 100Q58 172 110 216Q162 172 154 100Q152 140 132 148Q110 156 88 148Q68 140 66 100z\" fill=\"url(#sppBeard)\"/>\n      <g stroke=\"#cdc5b6\" stroke-width=\"1.3\" fill=\"none\" opacity=\".8\"><path d=\"M74 140q6 30 28 60M88 154q4 26 16 50M110 158v52M132 154q-4 26-16 50M146 140q-6 30-28 60M70 118q0 14 6 26M150 118q0 14-6 26\"/></g>\n      <path d=\"M103 153q7 5 14 0q-7 2.5-14 0z\" fill=\"#c4685c\"/>\n      <ellipse cx=\"110\" cy=\"133\" rx=\"10.5\" ry=\"9.5\" fill=\"url(#sppNose)\"/><ellipse cx=\"106\" cy=\"129\" rx=\"3.4\" ry=\"2.2\" fill=\"#fff\" opacity=\".5\"/>\n      <path d=\"M110 142q-10-5-20 0q-8 4-13 12q8-5 15-3q9 1 18-4z\" fill=\"#f6f3ed\" stroke=\"#cdc5b6\" stroke-width=\".8\"/>\n      <path d=\"M110 142q10-5 20 0q8 4 13 12q-8-5-15-3q-9 1-18-4z\" fill=\"#f6f3ed\" stroke=\"#cdc5b6\" stroke-width=\".8\"/>\n      <path d=\"M58 96Q70 30 140 6q14 8 6 22Q130 50 162 96z\" fill=\"url(#sppCap)\"/>\n      <path d=\"M96 44q22 26 20 52M126 26q2 34 16 70M80 70q12 10 14 26\" stroke=\"#7d1712\" stroke-width=\"2.6\" fill=\"none\" opacity=\".35\"/>\n      <path d=\"M54 90h112q6 8-2 14H56q-8-6-2-14z\" fill=\"#8e1f1a\"/><path d=\"M58 92.5h104\" stroke=\"#d24b42\" stroke-width=\"1.6\" opacity=\".6\"/>\n      <g class=\"spp-brows\" stroke=\"#f3f0e9\" stroke-linecap=\"round\" fill=\"none\"><path d=\"M80 104q9-9 24-4\" stroke-width=\"6\"/><path d=\"M116 100q15-5 24 4\" stroke-width=\"6\"/>\n        <path d=\"M81 103l-5-3M86 100l-3-5M93 98l-1-5M139 103l5-3M134 100l3-5M127 98l1-5\" stroke-width=\"2\"/></g>\n    </g>\n    <g class=\"spp-lamp\"><path d=\"M44 184q-9-24-12-38\" stroke=\"#2f5aa8\" stroke-width=\"13\" stroke-linecap=\"round\" fill=\"none\"/><path d=\"M41 182q-7-18-9-30\" stroke=\"#4a78c8\" stroke-width=\"3\" stroke-linecap=\"round\" fill=\"none\" opacity=\".6\"/>\n      <circle cx=\"30\" cy=\"141\" r=\"8.5\" fill=\"url(#sppSkin)\"/><circle cx=\"24.5\" cy=\"136\" r=\"3.4\" fill=\"#e5b48f\"/><circle cx=\"29\" cy=\"134.2\" r=\"3.4\" fill=\"#e5b48f\"/><circle cx=\"33.6\" cy=\"135\" r=\"3.4\" fill=\"#e5b48f\"/><circle cx=\"37.4\" cy=\"141.5\" r=\"3.2\" fill=\"#e5b48f\"/>\n      <g transform=\"translate(-2.00 139.30) scale(1.0)\"><path d=\"M27 11a5 5 0 0 1 10 0\" fill=\"none\" stroke=\"url(#sppMetal)\" stroke-width=\"2.4\" stroke-linecap=\"round\"/><path d=\"M23 15h18l-3 6H26z\" fill=\"url(#sppMetal)\"/><rect x=\"30\" y=\"11\" width=\"4\" height=\"4\" rx=\"1\" fill=\"#c9c9d1\"/><rect x=\"24.5\" y=\"21\" width=\"15\" height=\"24\" rx=\"2\" fill=\"#1b1b21\" stroke=\"url(#sppMetal)\" stroke-width=\"2\"/><rect x=\"27\" y=\"23.5\" width=\"10\" height=\"19\" rx=\"1.2\" fill=\"url(#sppLGlass)\"/><path d=\"M28.5 27.7v10.6l7-5.3z\" fill=\"#f3efff\"/><rect x=\"22\" y=\"45\" width=\"20\" height=\"4.5\" rx=\"1.5\" fill=\"url(#sppMetal)\"/></g></g>\n    <g class=\"spp-fist\"><path d=\"M70 150q-20-30-26-58\" stroke=\"#2f5aa8\" stroke-width=\"13\" stroke-linecap=\"round\" fill=\"none\"/>\n      <g class=\"spp-knock\"><rect x=\"29\" y=\"70\" width=\"27\" height=\"23\" rx=\"10\" fill=\"url(#sppSkin)\"/><path d=\"M36 71v9M43 70.5v9.5M50 71v9\" stroke=\"#c48d6d\" stroke-width=\"1.6\" stroke-linecap=\"round\"/>\n        <path d=\"M30 86q9 5 20-1\" stroke=\"#c48d6d\" stroke-width=\"1.6\" fill=\"none\"/></g>\n      <circle class=\"spp-ring\" cx=\"42\" cy=\"82\" r=\"14\" fill=\"none\" stroke=\"rgba(255,236,190,.85)\" stroke-width=\"4\"/></g>\n    <g class=\"spp-point\"><path d=\"M72 150Q48 136 27 116\" stroke=\"#2f5aa8\" stroke-width=\"13\" stroke-linecap=\"round\" fill=\"none\"/><g transform=\"translate(25 114) rotate(40) scale(-1.35 1.35)\"><g fill=\"#a8705a\" stroke=\"#a8705a\" stroke-width=\"1.8\" stroke-linejoin=\"round\"><rect x=\"-3\" y=\"-5.6\" width=\"19\" height=\"16.6\" rx=\"5.5\"/><rect x=\"7\" y=\"-5.6\" width=\"26\" height=\"6.4\" rx=\"3.2\"/><rect x=\"8\" y=\"1\" width=\"10.6\" height=\"3.6\" rx=\"1.8\"/><rect x=\"7.8\" y=\"4.4\" width=\"10.2\" height=\"3.5\" rx=\"1.75\"/><rect x=\"6.6\" y=\"7.6\" width=\"9.6\" height=\"3.3\" rx=\"1.65\"/><path d=\"M-1 -2.8Q4 -9.4 11.6 -9.6Q14.2 -9.6 14.1 -7.5Q14 -5.6 11.4 -5.5Q6.4 -5.2 2.4 -1z\"/></g><g fill=\"url(#sppSkin)\"><rect x=\"-3\" y=\"-5.6\" width=\"19\" height=\"16.6\" rx=\"5.5\"/><rect x=\"7\" y=\"-5.6\" width=\"26\" height=\"6.4\" rx=\"3.2\"/><rect x=\"8\" y=\"1\" width=\"10.6\" height=\"3.6\" rx=\"1.8\"/><rect x=\"7.8\" y=\"4.4\" width=\"10.2\" height=\"3.5\" rx=\"1.75\"/><rect x=\"6.6\" y=\"7.6\" width=\"9.6\" height=\"3.3\" rx=\"1.65\"/><path d=\"M-1 -2.8Q4 -9.4 11.6 -9.6Q14.2 -9.6 14.1 -7.5Q14 -5.6 11.4 -5.5Q6.4 -5.2 2.4 -1z\"/></g><path d=\"M9 4.6h8.4M8.4 7.8h8M2.4 -1Q6.4 -5.2 11.4 -5.5M7 .8q5.2 .3 11.4 .2\" stroke=\"#a8705a\" stroke-width=\".8\" fill=\"none\" stroke-linecap=\"round\"/><path d=\"M21.6 -5.4q.9 3 0 6M26.6 -5.4q.8 3 0 6\" stroke=\"#c18c6c\" stroke-width=\".7\" fill=\"none\" stroke-linecap=\"round\"/><path d=\"M29 -4.6h1.6a2.1 2.1 0 0 1 0 4.2h-1.6z\" fill=\"#f9e2d3\" stroke=\"#d9a98c\" stroke-width=\".4\"/><path d=\"M11 -9q2.1-.2 2.4 1.2q.1 1.2-1.5 1.3q-1.2 0-.9-2.5z\" fill=\"#f9e2d3\" stroke=\"#d9a98c\" stroke-width=\".35\"/><path d=\"M-4.2 -6.4v16.6\" stroke=\"#24478a\" stroke-width=\"3.6\"/></g></g>\n  </svg></div>\n  <div class=\"spp-l\"><div class=\"spp-flip\"><svg viewBox=\"0 0 200 200\" width=\"100%\" height=\"100%\" style=\"overflow:visible\">\n    \n    <g class=\"spp-head\">\n      <circle cx=\"30\" cy=\"150\" r=\"62\" fill=\"url(#sppGlow)\"/>\n      <ellipse cx=\"65\" cy=\"124\" rx=\"7\" ry=\"11\" fill=\"url(#sppSkin)\"/><ellipse cx=\"155\" cy=\"124\" rx=\"7\" ry=\"11\" fill=\"url(#sppSkin)\"/>\n      <path d=\"M64 120q3 4 0 8M156 120q-3 4 0 8\" stroke=\"#b87a5a\" stroke-width=\"1.4\" fill=\"none\"/>\n      <ellipse cx=\"110\" cy=\"122\" rx=\"44\" ry=\"46\" fill=\"url(#sppSkin)\"/>\n      <circle cx=\"81\" cy=\"137\" r=\"11\" fill=\"#ee8a80\" opacity=\".4\"/><circle cx=\"139\" cy=\"137\" r=\"11\" fill=\"#ee8a80\" opacity=\".4\"/>\n      <path d=\"M85 125q9 4 18 0M117 125q9 4 18 0\" stroke=\"#c98d6c\" stroke-width=\"1.2\" fill=\"none\" opacity=\".7\"/>\n      <ellipse cx=\"94\" cy=\"116\" rx=\"9.5\" ry=\"10.5\" fill=\"#fff\" stroke=\"#c48d6d\" stroke-width=\".8\"/><ellipse cx=\"126\" cy=\"116\" rx=\"9.5\" ry=\"10.5\" fill=\"#fff\" stroke=\"#c48d6d\" stroke-width=\".8\"/>\n      <g clip-path=\"url(#sppEyeClip)\"><g class=\"spp-eyes\"><circle cx=\"94\" cy=\"117\" r=\"5.8\" fill=\"url(#sppIris)\"/><circle cx=\"126\" cy=\"117\" r=\"5.8\" fill=\"url(#sppIris)\"/>\n        <circle cx=\"94\" cy=\"117\" r=\"2.8\" fill=\"#111\"/><circle cx=\"126\" cy=\"117\" r=\"2.8\" fill=\"#111\"/><circle cx=\"96.2\" cy=\"114.6\" r=\"1.7\" fill=\"#fff\"/><circle cx=\"128.2\" cy=\"114.6\" r=\"1.7\" fill=\"#fff\"/></g></g>\n      <path d=\"M84 113q10-10 20 0q-10-6-20 0zM116 113q10-10 20 0q-10-6-20 0z\" fill=\"#e5b48f\"/><path d=\"M84.5 112.5q9.5-8 19 0M116.5 112.5q9.5-8 19 0\" stroke=\"#7a4a32\" stroke-width=\"1.3\" fill=\"none\"/>\n      <path d=\"M66 100Q58 172 110 216Q162 172 154 100Q152 140 132 148Q110 156 88 148Q68 140 66 100z\" fill=\"url(#sppBeard)\"/>\n      <g stroke=\"#cdc5b6\" stroke-width=\"1.3\" fill=\"none\" opacity=\".8\"><path d=\"M74 140q6 30 28 60M88 154q4 26 16 50M110 158v52M132 154q-4 26-16 50M146 140q-6 30-28 60M70 118q0 14 6 26M150 118q0 14-6 26\"/></g>\n      <path d=\"M103 153q7 5 14 0q-7 2.5-14 0z\" fill=\"#c4685c\"/>\n      <ellipse cx=\"110\" cy=\"133\" rx=\"10.5\" ry=\"9.5\" fill=\"url(#sppNose)\"/><ellipse cx=\"106\" cy=\"129\" rx=\"3.4\" ry=\"2.2\" fill=\"#fff\" opacity=\".5\"/>\n      <path d=\"M110 142q-10-5-20 0q-8 4-13 12q8-5 15-3q9 1 18-4z\" fill=\"#f6f3ed\" stroke=\"#cdc5b6\" stroke-width=\".8\"/>\n      <path d=\"M110 142q10-5 20 0q8 4 13 12q-8-5-15-3q-9 1-18-4z\" fill=\"#f6f3ed\" stroke=\"#cdc5b6\" stroke-width=\".8\"/>\n      <path d=\"M58 96Q70 30 140 6q14 8 6 22Q130 50 162 96z\" fill=\"url(#sppCap)\"/>\n      <path d=\"M96 44q22 26 20 52M126 26q2 34 16 70M80 70q12 10 14 26\" stroke=\"#7d1712\" stroke-width=\"2.6\" fill=\"none\" opacity=\".35\"/>\n      <path d=\"M54 90h112q6 8-2 14H56q-8-6-2-14z\" fill=\"#8e1f1a\"/><path d=\"M58 92.5h104\" stroke=\"#d24b42\" stroke-width=\"1.6\" opacity=\".6\"/>\n      <g class=\"spp-brows\" stroke=\"#f3f0e9\" stroke-linecap=\"round\" fill=\"none\"><path d=\"M80 104q9-9 24-4\" stroke-width=\"6\"/><path d=\"M116 100q15-5 24 4\" stroke-width=\"6\"/>\n        <path d=\"M81 103l-5-3M86 100l-3-5M93 98l-1-5M139 103l5-3M134 100l3-5M127 98l1-5\" stroke-width=\"2\"/></g>\n    </g>\n    <g class=\"spp-lamp\"><path d=\"M44 184q-9-24-12-38\" stroke=\"#2f5aa8\" stroke-width=\"13\" stroke-linecap=\"round\" fill=\"none\"/><path d=\"M41 182q-7-18-9-30\" stroke=\"#4a78c8\" stroke-width=\"3\" stroke-linecap=\"round\" fill=\"none\" opacity=\".6\"/>\n      <circle cx=\"30\" cy=\"141\" r=\"8.5\" fill=\"url(#sppSkin)\"/><circle cx=\"24.5\" cy=\"136\" r=\"3.4\" fill=\"#e5b48f\"/><circle cx=\"29\" cy=\"134.2\" r=\"3.4\" fill=\"#e5b48f\"/><circle cx=\"33.6\" cy=\"135\" r=\"3.4\" fill=\"#e5b48f\"/><circle cx=\"37.4\" cy=\"141.5\" r=\"3.2\" fill=\"#e5b48f\"/>\n      <g transform=\"translate(60 0) scale(-1 1)\"><g transform=\"translate(-2.00 139.30) scale(1.0)\"><path d=\"M27 11a5 5 0 0 1 10 0\" fill=\"none\" stroke=\"url(#sppMetal)\" stroke-width=\"2.4\" stroke-linecap=\"round\"/><path d=\"M23 15h18l-3 6H26z\" fill=\"url(#sppMetal)\"/><rect x=\"30\" y=\"11\" width=\"4\" height=\"4\" rx=\"1\" fill=\"#c9c9d1\"/><rect x=\"24.5\" y=\"21\" width=\"15\" height=\"24\" rx=\"2\" fill=\"#1b1b21\" stroke=\"url(#sppMetal)\" stroke-width=\"2\"/><rect x=\"27\" y=\"23.5\" width=\"10\" height=\"19\" rx=\"1.2\" fill=\"url(#sppLGlass)\"/><path d=\"M28.5 27.7v10.6l7-5.3z\" fill=\"#f3efff\"/><rect x=\"22\" y=\"45\" width=\"20\" height=\"4.5\" rx=\"1.5\" fill=\"url(#sppMetal)\"/></g></g></g>\n    <g class=\"spp-fist\"><path d=\"M70 150q-20-30-26-58\" stroke=\"#2f5aa8\" stroke-width=\"13\" stroke-linecap=\"round\" fill=\"none\"/>\n      <g class=\"spp-knock\"><rect x=\"29\" y=\"70\" width=\"27\" height=\"23\" rx=\"10\" fill=\"url(#sppSkin)\"/><path d=\"M36 71v9M43 70.5v9.5M50 71v9\" stroke=\"#c48d6d\" stroke-width=\"1.6\" stroke-linecap=\"round\"/>\n        <path d=\"M30 86q9 5 20-1\" stroke=\"#c48d6d\" stroke-width=\"1.6\" fill=\"none\"/></g>\n      <circle class=\"spp-ring\" cx=\"42\" cy=\"82\" r=\"14\" fill=\"none\" stroke=\"rgba(255,236,190,.85)\" stroke-width=\"4\"/></g>\n    <g class=\"spp-point\"><path d=\"M72 150Q48 136 27 116\" stroke=\"#2f5aa8\" stroke-width=\"13\" stroke-linecap=\"round\" fill=\"none\"/><g transform=\"translate(25 114) rotate(40) scale(-1.35 1.35)\"><g fill=\"#a8705a\" stroke=\"#a8705a\" stroke-width=\"1.8\" stroke-linejoin=\"round\"><rect x=\"-3\" y=\"-5.6\" width=\"19\" height=\"16.6\" rx=\"5.5\"/><rect x=\"7\" y=\"-5.6\" width=\"26\" height=\"6.4\" rx=\"3.2\"/><rect x=\"8\" y=\"1\" width=\"10.6\" height=\"3.6\" rx=\"1.8\"/><rect x=\"7.8\" y=\"4.4\" width=\"10.2\" height=\"3.5\" rx=\"1.75\"/><rect x=\"6.6\" y=\"7.6\" width=\"9.6\" height=\"3.3\" rx=\"1.65\"/><path d=\"M-1 -2.8Q4 -9.4 11.6 -9.6Q14.2 -9.6 14.1 -7.5Q14 -5.6 11.4 -5.5Q6.4 -5.2 2.4 -1z\"/></g><g fill=\"url(#sppSkin)\"><rect x=\"-3\" y=\"-5.6\" width=\"19\" height=\"16.6\" rx=\"5.5\"/><rect x=\"7\" y=\"-5.6\" width=\"26\" height=\"6.4\" rx=\"3.2\"/><rect x=\"8\" y=\"1\" width=\"10.6\" height=\"3.6\" rx=\"1.8\"/><rect x=\"7.8\" y=\"4.4\" width=\"10.2\" height=\"3.5\" rx=\"1.75\"/><rect x=\"6.6\" y=\"7.6\" width=\"9.6\" height=\"3.3\" rx=\"1.65\"/><path d=\"M-1 -2.8Q4 -9.4 11.6 -9.6Q14.2 -9.6 14.1 -7.5Q14 -5.6 11.4 -5.5Q6.4 -5.2 2.4 -1z\"/></g><path d=\"M9 4.6h8.4M8.4 7.8h8M2.4 -1Q6.4 -5.2 11.4 -5.5M7 .8q5.2 .3 11.4 .2\" stroke=\"#a8705a\" stroke-width=\".8\" fill=\"none\" stroke-linecap=\"round\"/><path d=\"M21.6 -5.4q.9 3 0 6M26.6 -5.4q.8 3 0 6\" stroke=\"#c18c6c\" stroke-width=\".7\" fill=\"none\" stroke-linecap=\"round\"/><path d=\"M29 -4.6h1.6a2.1 2.1 0 0 1 0 4.2h-1.6z\" fill=\"#f9e2d3\" stroke=\"#d9a98c\" stroke-width=\".4\"/><path d=\"M11 -9q2.1-.2 2.4 1.2q.1 1.2-1.5 1.3q-1.2 0-.9-2.5z\" fill=\"#f9e2d3\" stroke=\"#d9a98c\" stroke-width=\".35\"/><path d=\"M-4.2 -6.4v16.6\" stroke=\"#24478a\" stroke-width=\"3.6\"/></g></g>\n  </svg></div></div>\n</div>\n";
  function splash() {
    var sp = $("splash"); if (!sp) return;
    // the household's choice (Einstellungen › Startbildschirm), remembered from the last start: the TV shows the
    // start screen before it has asked the server
    var sc = {};
    try { sc = JSON.parse(localStorage.getItem("laterna.startscreen") || "{}") || {}; } catch (e) {}
    if (sc.style === "off") { sp.parentNode.removeChild(sp); return; }
    var style = sc.style === "random" ? ["lantern", "gnome", "peek"][Math.floor(Math.random() * 3)] : sc.style;
    var KIND = {gnome: ["sp-gnome", "/static/intro-gnome.mp3", 10600], peek: ["sp-peek", "/static/intro-peek.mp3", 11000]}[style];
    var dur = KIND ? KIND[2] : 5000;
    if (KIND) { sp.insertAdjacentHTML("afterbegin", SPLASH_GNOME); sp.className += " " + KIND[0]; }
    var started = false, done = false;
    var end = function () { if (done) return; done = true; sp.className += " splash-out"; setTimeout(function () { if (sp.parentNode) sp.parentNode.removeChild(sp); }, 650); document.removeEventListener("keydown", end, true); };
    // animation and sound start together: the sound is loaded first, then the animation starts, and once its first
    // frame is on screen the sound follows (the TV needs a moment to draw the figures: before, the sound came first
    // and the picture lagged); a sound that still comes late jumps to where the picture is. Without sound (missing,
    // blocked, not loaded within 3.5 s) the animation runs alone
    var t0 = 0;
    var go = function (then) {
      if (started) return; started = true; sp.className += " run"; setTimeout(end, dur);
      requestAnimationFrame(function () { requestAnimationFrame(function () { t0 = Date.now(); if (then) then(); }); });
    };
    var a = null;
    if (sc.sound === false) { go(); document.addEventListener("keydown", end, true); return; }
    try {
      a = new Audio(SERVER + (KIND ? KIND[1] : "/static/intro.mp3")); a.preload = "auto"; a.volume = 0.8;
      var synced = false;
      a.addEventListener("playing", function () { if (synced) return; synced = true; var lag = t0 ? (Date.now() - t0) / 1000 : 0; if (lag > 0.12) try { a.currentTime = lag; } catch (e) {} });
      a.addEventListener("canplaythrough", function () { go(function () { if (done || !a) return; var p = a.play(); if (p && p.catch) p.catch(function () {}); }); });
      a.load();
    } catch (e) { go(); }
    setTimeout(function () { if (!started) { if (a) try { a.pause(); } catch (e) {} a = null; go(); } }, 3500);
    document.addEventListener("keydown", end, true);
  }
  splash();

  fit(); registerKeys();
  try { store("picked_session", null); } catch (e) {}
  token = store("token");
  if (!token) showPair(); else start();
})();
