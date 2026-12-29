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
