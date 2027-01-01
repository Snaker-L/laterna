/* Laterna offline: the normal web interface runs from the copy saved in the app; this script answers its data calls
   (/api/...) from what is downloaded on this device. Only downloaded films/episodes (and their shows) appear. */
(function () {
  var A = window.LaternaAndroid;
  if (!A || !A.offlineData) return;
  var D = {libraries: [], meta: {}, lists: {}, downloads: []}, problems = [];
  try { D = JSON.parse(A.offlineData()); } catch (e) { problems.push("Daten: " + e.message); }
  D.libraries = D.libraries || []; D.meta = D.meta || {}; D.lists = D.lists || {}; D.downloads = D.downloads || [];
  window.addEventListener("error", function (e) { problems.push(e.message); showProblems(); });
  D.users = D.users || [];

  // ---- profile chosen offline ("Wer schaut gerade?" without server). Only valid for the copy it was made on: once the
  // app is back online it switches the server session, the next saved copy then belongs to that profile anyway.
  var KEY = "laterna.offlineProfile", picked = null, shellUser = null;
  try { picked = JSON.parse(localStorage.getItem(KEY) || "null"); } catch (e) {}
  var _L;
  try {
    Object.defineProperty(window, "LATERNA", {configurable: true, get: function () { return _L; }, set: function (v) {
      _L = v;
      if (v && v.user) {
        shellUser = v.user.id;
        if (picked && picked.base === v.user.id && picked.user && picked.user.id !== v.user.id) {
          for (var k in picked.user) v.user[k] = picked.user[k];
        }
      }
    }});
  } catch (e) { problems.push("Profil: " + e.message); }
  function me() { return (picked && picked.base === shellUser && picked.user) || (_L && _L.user) || {}; }
  function ageOf(it) {
    if (it.age_rating != null) return it.age_rating;
    var sh = it.show && M(it.show.id);
    return sh && sh.age_rating != null ? sh.age_rating : null;
  }
  function allowed(it) {   // the profile's age limit (FSK) also offline
    var u = me();
    if (!it || u.max_age == null || u.max_age === undefined) return !(it && u.block_unrated && ageOf(it) == null);
    var a = ageOf(it);
    return a == null ? !u.block_unrated : a <= u.max_age;
  }
  window.laternaOfflineAllowed = function (id) { var it = D.meta[String(id)]; return !it || allowed(it); };
  var dl = {};
  (D.downloads || []).forEach(function (e) { dl[e.id] = e; });
  var ready = function (id) { return dl[id] && dl[id].state === "done"; };
  var M = function (id) { return D.meta[String(id)] || null; };
  var clone = function (o) { return o ? JSON.parse(JSON.stringify(o)) : o; };

  // progress from the offline player (position / watched) on top of what the server knew
  function withProgress(it) {
    var e = dl[it.id];
    if (e && (e.pos || e.watched)) it.progress = {position: e.pos || 0, duration: it.duration || e.duration || 0, watched: !!e.watched};
    return it;
  }
  // the lists are built on the first data call: by then the page has set LATERNA (signed-in / chosen profile, age limit)
  var movies = [], episodes = [], showsById = {}, shows = [], top = [], libIds = {}, libraries = [], built = false;
  function show(sid) {
    var s = clone(M(sid)), eps = (showsById[sid] || []).map(function (e) { return withProgress(clone(e)); });
    eps.sort(function (a, b) { return (a.season_number - b.season_number) || (a.episode_number - b.episode_number); });
    var bySeason = {};
    eps.forEach(function (e) { (bySeason[e.parent_id] = bySeason[e.parent_id] || []).push(e); });
    s.children = (s.children || []).filter(function (c) { return c.type !== "season" || bySeason[c.id]; }).map(function (c) {
      if (c.type !== "season") return c;
      var l = bySeason[c.id];
      c.episode_count = l.length;
      c.unwatched_count = l.filter(function (e) { return !(e.progress && e.progress.watched); }).length;
      return c;
    });
    s.season_count = s.children.filter(function (c) { return c.type === "season"; }).length;
    s.episode_count = eps.length;
    s.unwatched_count = eps.filter(function (e) { return !(e.progress && e.progress.watched); }).length;
    var nx = eps.filter(function (e) { return !(e.progress && e.progress.watched); })[0] || eps[0];
    s.up_next = nx ? {id: nx.id, title: nx.title, season_number: nx.season_number, episode_number: nx.episode_number, episode_end: nx.episode_end, position: nx.progress ? nx.progress.position : 0} : null;
    s.incomplete = null; s.incomplete_detail = null; s.in_watchlist = false;
    return s;
  }
  function build() {
    if (built) return;
    built = true;
    try {
    var uid = me().id;
    Object.keys(dl).forEach(function (id) {
      if (!ready(id)) return;
      // downloads per profile (unless the admin shares them); entries without owner (before 1.0.57) for everyone
      if (dl[id].orphan || dl[id].unassigned) return;  // frühere Datenbank: für niemanden sichtbar, nur löschbar
      var own = dl[id].owners;
      if (!window.LATERNA_DL_SHARED && own && own.length && own.indexOf(uid) < 0) return;
      var it = M(id);
      if (!it || !allowed(it)) return;
      if (it.type === "episode") {
        episodes.push(withProgress(clone(it)));
        var sid = it.show && it.show.id;
        if (sid && M(sid)) (showsById[sid] = showsById[sid] || []).push(it);
      } else movies.push(withProgress(clone(it)));
    });
    movies.sort(function (a, b) { return (a.sort_title || a.title).localeCompare(b.sort_title || b.title); });
    episodes.sort(function (a, b) { return (a.season_number - b.season_number) || (a.episode_number - b.episode_number); });

    shows = Object.keys(showsById).map(show).sort(function (a, b) { return (a.sort_title || a.title).localeCompare(b.sort_title || b.title); });
    top = movies.concat(shows);
    libIds = {};
    top.forEach(function (i) { libIds[i.library_id] = 1; });
    // every downloaded title knows its library (name, type, icon): the menu shows it even without the saved library list
    var known = {};
    D.libraries.forEach(function (l) { known[l.id] = 1; });
    Object.keys(D.meta).forEach(function (k) {
      var l = D.meta[k] && D.meta[k].library;
      if (l && l.id && !known[l.id]) { known[l.id] = 1; D.libraries.push({id: l.id, name: l.name, type: l.type, icon: l.icon}); }
    });
    if (!D.libraries.length) problems.push("keine Mediathekenliste gespeichert");
    // the menu shows only libraries with something downloaded (no "Filme" without downloaded films)
    libraries = (D.libraries || []).filter(function (l) { return libIds[l.id]; })
      .map(function (l) { l.reachable = true; return l; });  // empty offline = nothing downloaded, not "Ordner nicht erreichbar"

    } catch (e) { problems.push("Aufbau: " + e.message); }
    setTimeout(showProblems, 0);
  }

  function seasonEpisodes(seasonId) {
    var list = D.lists[String(seasonId)];
    var eps = (list || []).filter(function (e) { return ready(e.id); }).map(function (e) { return withProgress(clone(e)); });
    if (!eps.length) eps = episodes.filter(function (e) { return e.parent_id === seasonId; });
    return eps;
  }

  function route(path, method) {
    build();
    var u = new URL(path, location.origin), p = u.pathname.replace(/^\/api/, ""), q = u.searchParams, m;
    if (method !== "GET") return {ok: true};
    if (p === "/libraries") return libraries;
    if (p === "/home") {
      var cont = top.concat(episodes).filter(function (i) { return i.type !== "show" && i.progress && !i.progress.watched && i.progress.position > 30; });
      return {hero: top.filter(function (i) { return i.backdrop_url || i.poster_url; }).slice(0, 5), continue_watching: cont, next_up: [], recommended: [],
        recent_movies: movies, recent_episodes: episodes.slice(0, 20), watchlist: [], genre_rows: [], networks: [], studios: [], libraries: libraries,
        per_library: libraries.map(function (l) { return {library: l, items: top.filter(function (i) { return i.library_id === l.id; })}; })};
    }
    if (p === "/items") {
      var pid = q.get("parent_id"), lib = q.get("library_id"), type = q.get("type");
      if (pid && pid !== "0") {
        var parent = M(pid);
        if (parent && parent.type === "show") return show(+pid).children.filter(function (c) { return c.type === "season"; });
        return seasonEpisodes(+pid);
      }
      var l = top.filter(function (i) { return !lib || i.library_id === +lib; });
      if (type) l = l.filter(function (i) { return i.type === type; });
      return l;
    }
    if ((m = p.match(/^\/items\/(\d+)$/))) {
      var id = +m[1], it = M(id);
      if (!it) throw {status: 404, detail: "Offline nicht verfügbar"};
      if (it.type === "show") return show(id);
      it = withProgress(clone(it));
      if (it.type === "season") it.children = seasonEpisodes(id);
      it.incomplete = null; it.incomplete_detail = null;
      return it;
    }
    if (/^\/items\/\d+\/related$/.test(p)) return [];
    if (p === "/search") {
      var s = (q.get("q") || "").toLowerCase();
      return top.concat(episodes).filter(function (i) { return (i.title || "").toLowerCase().indexOf(s) >= 0; });
    }
    if (p === "/search/typeahead") return {titles: [], people: []};
    if (p === "/home/users") return [];  // no profile choice offline (would jump to the blocked /switch)
    if (p === "/watchlist" || p === "/trending" || p === "/activity") return p === "/trending" ? {popular: [], newest: [], top_rated: []} : [];
    if (p === "/notifications") return {items: [], unseen: 0};
    if (p === "/library-rev") return {rev: 0};
    if (p === "/auth/me") return (window.LATERNA && LATERNA.user) || {};
    throw {status: 503, detail: "Offline nicht verfügbar"};
  }

  var realFetch = window.fetch.bind(window);
  window.fetch = function (input, opts) {
    var url = typeof input === "string" ? input : input.url;
    var method = ((opts && opts.method) || (input && input.method) || "GET").toUpperCase();
    var rel = url.indexOf(location.origin) === 0 ? url.slice(location.origin.length) : url;
    if (rel.indexOf("/api/") !== 0 || /\/image\//.test(rel)) return realFetch(input, opts);
    var status = 200, body;
    try { body = route(rel, method); } catch (e) { status = e.status || 500; body = {detail: e.detail || String(e)}; }
    return Promise.resolve(new Response(JSON.stringify(body), {status: status, headers: {"Content-Type": "application/json"}}));
  };
  if (navigator.sendBeacon) navigator.sendBeacon = function () { return true; };

  // playing: the downloaded file in the app's own player (before app.js opens its web player)
  window.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[href]");
    if (!a) return;
    var href = a.getAttribute("href"), m = href.match(/^\/play\/(\d+)/);
    if (m) {
      e.preventDefault(); e.stopImmediatePropagation();
      if (ready(m[1])) A.offlinePlay(m[1]);
      else note("Diese Folge ist nicht heruntergeladen");
      return;
    }
    if (/^\/switch/.test(href)) { e.preventDefault(); e.stopImmediatePropagation(); picker(); return; }
    if (/^\/(settings|logout|link|sender|studio|person)/.test(href)) { e.preventDefault(); e.stopImmediatePropagation(); note("Offline nicht verfügbar"); }
  }, true);

  function avatar(u, cls) {
    var n = (u.display_name || u.username || "?");
    if (u.avatar_url) return '<span class="av ' + (cls || "") + '"><img src="' + u.avatar_url + '" alt=""></span>';
    var h = 0; for (var i = 0; i < n.length; i++) h = (h * 31 + n.charCodeAt(i)) % 360;
    return '<span class="av ' + (cls || "") + '" style="background:hsl(' + h + ' 45% 42%)">' + n.charAt(0).toUpperCase() + '</span>';
  }
  function escH(t) { return String(t == null ? "" : t).replace(/[&<>"']/g, function (c) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]; }); }

  // "Wer schaut gerade?" offline: profiles without PIN (a PIN cannot be checked without the server)
  function picker() {
    if (!D.users.length) { note("Profile werden erst mit Internet gespeichert"); return; }
    var cur = me().id, old = document.getElementById("offswitch");
    if (old) old.remove();
    var w = document.createElement("div");
    w.id = "offswitch";
    w.innerHTML = '<div class="switcher"><h1>Wer schaut gerade?</h1><div class="switchgrid">' + D.users.map(function (u) {
      var lock = u.has_pin && u.id !== cur && u.id !== shellUser;
      return '<button class="switchuser ' + (u.id === cur ? "me " : "") + (lock ? "offlock" : "") + '" data-uid="' + u.id + '">' + (window.lanternFor ? window.lanternFor({name: u.display_name, avatar_url: u.avatar_url}) : window.lanternWrap ? window.lanternWrap(avatar(u, "huge")) : avatar(u, "huge"))
        + '<b>' + escH(u.display_name) + '</b><span>' + (lock ? "🔒 erst mit Internet" : "&nbsp;") + '</span></button>';
    }).join("") + '</div><p class="switchnote">Du bist offline – Profile mit PIN kannst du wählen, sobald wieder Internet da ist.</p>'
      + '<button class="offclose">Abbrechen</button></div>';
    document.body.appendChild(w);
    w.addEventListener("click", function (e) {
      if (e.target.closest(".offclose")) { w.remove(); return; }
      var b = e.target.closest("[data-uid]");
      if (!b) return;
      var id = +b.getAttribute("data-uid"), u = D.users.filter(function (x) { return x.id === id; })[0];
      if (!u) return;
      if (b.classList.contains("offlock")) { note("Profil mit PIN – erst wieder mit Internet"); return; }
      if (id === shellUser) { localStorage.removeItem(KEY); A.setOfflineProfile && A.setOfflineProfile(0); }
      else { localStorage.setItem(KEY, JSON.stringify({base: shellUser, user: u})); A.setOfflineProfile && A.setOfflineProfile(id); }
      location.href = "/?tab=home";
    });
  }

  // name and picture in the menu, top bar and tab bar come from the saved page: show the chosen profile instead
  function patchProfile() {
    var u = me();
    if (!picked || picked.base !== shellUser || !u.id || u.id === shellUser) return;
    var name = u.display_name || u.username || "";
    document.querySelectorAll(".sideprofile .av, .tabprofile .av").forEach(function (a) { a.outerHTML = avatar(u, ""); });
    document.querySelectorAll(".sideprofile .spname b").forEach(function (b) { b.textContent = name; });
    var ab = document.getElementById("avatarbtn");
    if (ab) { ab.title = name; ab.innerHTML = u.avatar_url ? '<img src="' + u.avatar_url + '" alt="">' : "<span>" + escH(name.charAt(0).toUpperCase()) + "</span>"; }
  }

  function showProblems() {
    var b = document.querySelector(".offbar span");
    if (!b || !problems.length) return;
    var p = b.querySelector(".offerr") || b.appendChild(document.createElement("small"));
    p.className = "offerr";
    p.textContent = " (Hinweis für den Admin: " + problems.slice(0, 3).join(" · ") + ")";
  }

  function note(t) {
    var n = document.getElementById("offnote");
    if (!n) { n = document.createElement("div"); n.id = "offnote"; n.className = "offtoast"; document.body.appendChild(n); }
    n.textContent = t; n.classList.add("show"); clearTimeout(n._t); n._t = setTimeout(function () { n.classList.remove("show"); }, 2400);
  }

  // the notice at the top: offline, only downloads, everything comes back by itself
  var css = ".offbar{display:flex;align-items:center;gap:.8em;margin:.2em 1.6em 1em;padding:.75em 1em;border-radius:10px;background:linear-gradient(135deg,#2c2f45,#26292d);border:1px solid #6c5ce755;font-size:.92rem}"
    + ".offbar .offerr{display:block;color:#f2b134;font-size:.78rem;margin-top:.2em}.offbar .i{font-size:1.4rem}.offbar span{flex:1;color:#cfd2d8}.offbar b{color:#fff}.offbar button{white-space:nowrap}.offbar .offsrv{display:block;color:#9ea2a8;font-size:.78rem;margin-top:.2em;word-break:break-all}"
    + "@media (max-width:700px){.offbar{flex-wrap:wrap}.offbar span{flex-basis:calc(100% - 2.5em)}}"
    + ".offtoast{position:fixed;left:50%;bottom:90px;transform:translateX(-50%);background:#000d;color:#fff;padding:.6em 1.1em;border-radius:20px;z-index:99;opacity:0;transition:opacity .3s;pointer-events:none}.offtoast.show{opacity:1}"
    + "#offswitch{position:fixed;inset:0;z-index:200;overflow:auto;background:var(--bg,#1f2326)}#offswitch .offlock{opacity:.45}"
    + "#offswitch .offclose{margin-top:1.4em;background:#ffffff1f;color:#fff;border:0;border-radius:999px;padding:.7em 2em;font:inherit;font-weight:600}"
    + "@media (max-width:700px){.offbar{margin:.2em .8em .8em}}";
  document.addEventListener("DOMContentLoaded", function () {
    var st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);
    patchProfile();
    var main = document.getElementById("main");
    if (!main) return;
    var bar = document.createElement("div");
    bar.className = "offbar";
    // die gespeicherte Adresse klein dazu: ein Tippfehler bei der Einrichtung ist so zu sehen und mit „Server ändern“ zu beheben
    var url = ""; try { url = A.serverUrl ? A.serverUrl() : ""; } catch (e) {}
    var escH = function (s) { return String(s).replace(/[&<>"]/g, function (c) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]; }); };
    bar.innerHTML = '<div class="i">📴</div><span><b>Du bist offline.</b> Du siehst nur heruntergeladene Filme und Serien – sobald wieder Internet da ist, ist automatisch alles wieder verfügbar.'
      + (url ? '<span class="offsrv">Server: ' + escH(url) + '</span>' : "") + '</span><button id="offretry">Erneut verbinden</button>'
      + (A.changeServer ? '<button id="offserver">Server ändern</button>' : "");
    main.parentNode.insertBefore(bar, main);
    document.getElementById("offretry").onclick = function () { A.openLibrary(); };
    var cs = document.getElementById("offserver"); if (cs) cs.onclick = function () { A.changeServer(); };
    showProblems();
  });
})();
