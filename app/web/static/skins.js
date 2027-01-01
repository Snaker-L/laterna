/* Laterna layouts per profile: the streaming layouts get their own navigation, start page, tiles, hover cards and menus,
   built after the arrangement of the big streaming services (Netflix, Disney+, Prime Video, Joyn) - with Laterna's own
   content and without their logos. Loaded before app.js; the functions use app.js helpers (api, esc, artwork, …) only
   when they run. app.js asks SKIN.page(name) for a replacement page and calls SKIN.init() before the page renders. */
// "53–54" for a file holding two episodes, else the plain number - used by every page and the player
window.epNum = e => Number(e.episode_end) > e.episode_number ? `${e.episode_number}–${Number(e.episode_end)}` : e.episode_number;
// audio track whose tag in the file is wrong (app/langverify.py): "(in der Datei als Deutsch beschriftet)"
window.langTagNote = (s, name) => s.lang_tag ? ` (in der Datei als ${name(s.lang_tag)} beschriftet)` : "";
(function () {
  "use strict";
  const KIND = document.body.dataset.skin || "laterna";
  const ON = KIND !== "laterna";
  const PREVIEW = () => document.body.classList.contains("skinpreview");
  const desktop = () => matchMedia("(min-width:901px)").matches && !matchMedia("(hover:none) and (pointer:coarse)").matches;  // mouse, not touch
  const ITEMS = new Map();   // id -> item, for the hover cards
  const remember = list => (list || []).forEach(i => i && ITEMS.set(String(i.id), i));
  const h = s => esc(s == null ? "" : s);
  const SV = (d, extra = "") => `<svg viewBox="0 0 24 24" aria-hidden="true" ${extra}>${d}</svg>`;
  const IC = {
    play: SV('<path d="M7 4.5v15l12-7.5z" fill="currentColor"/>'),
    info: SV('<circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="2"/><path d="M12 11v6M12 7.2v.6" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/>'),
    plus: SV('<path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/>'),
    check: SV('<path d="M5 12.5l4.5 4.5L19 7.5" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'),
    down: SV('<path d="M6 9.5l6 6 6-6" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'),
    left: SV('<path d="M15 5l-7 7 7 7" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>'),
    right: SV('<path d="M9 5l7 7-7 7" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>'),
    search: SV('<circle cx="10.5" cy="10.5" r="6.5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M15.5 15.5L21 21" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>'),
    home: SV('<path d="M3.5 11L12 4l8.5 7v9h-6v-6h-5v6h-6z" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/>'),
    homeF: SV('<path d="M3.5 11L12 4l8.5 7v9h-6v-6h-5v6h-6z" fill="currentColor"/>'),
    list: SV('<path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>'),
    movie: SV('<rect x="3" y="5" width="18" height="14" rx="2" fill="none" stroke="currentColor" stroke-width="1.9"/><path d="M3 9.5h18M8 5l-1.5 4.5M14 5l-1.5 4.5" stroke="currentColor" stroke-width="1.6"/>'),
    tv: SV('<rect x="2.5" y="4.5" width="19" height="13" rx="2" fill="none" stroke="currentColor" stroke-width="1.9"/><path d="M8 20.5h8" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/>'),
    star: SV('<path d="M12 3.5l2.6 5.5 6 .7-4.5 4.1 1.2 6-5.3-3-5.3 3 1.2-6L3.4 9.7l6-.7z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/>'),
    grid: SV('<rect x="4" y="4" width="6.5" height="6.5" rx="1.2" fill="none" stroke="currentColor" stroke-width="1.9"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.2" fill="none" stroke="currentColor" stroke-width="1.9"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.2" fill="none" stroke="currentColor" stroke-width="1.9"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.2" fill="none" stroke="currentColor" stroke-width="1.9"/>'),
    bell: SV('<path d="M6 16.5V11a6 6 0 1112 0v5.5l1.5 1.5h-15zM10 20.5h4" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/>'),
    gear: SV('<circle cx="12" cy="12" r="3.2" fill="none" stroke="currentColor" stroke-width="1.9"/><path d="M12 2.8v2.6M12 18.6v2.6M2.8 12h2.6M18.6 12h2.6M5.5 5.5l1.9 1.9M16.6 16.6l1.9 1.9M5.5 18.5l1.9-1.9M16.6 7.4l1.9-1.9" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/>'),
    mute: SV('<path d="M4 9.5h4l5-4v13l-5-4H4z" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/><path d="M16.5 9.5l5 5M21.5 9.5l-5 5" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/>'),
    lib: SV('<path d="M5 4v16M9.5 4v16M14 5l5 15" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/>'),
    music: SV('<path d="M9 18V5.5l11-2V16" fill="none" stroke="currentColor" stroke-width="1.9"/><circle cx="6.5" cy="18" r="2.5" fill="none" stroke="currentColor" stroke-width="1.9"/><circle cx="17.5" cy="16" r="2.5" fill="none" stroke="currentColor" stroke-width="1.9"/>'),
    live: SV('<circle cx="12" cy="12" r="2.5" fill="currentColor"/><path d="M7.5 7.5a6.4 6.4 0 000 9M16.5 7.5a6.4 6.4 0 010 9M4.6 4.6a10.5 10.5 0 000 14.8M19.4 4.6a10.5 10.5 0 010 14.8" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/>'),
  };
  const libIco = l => l.type === "movie" ? IC.movie : l.type === "tv" ? IC.tv : l.type === "music" ? IC.music : IC.lib;
  const meName = () => (LATERNA.user && (LATERNA.user.display_name || LATERNA.user.username)) || "";
  const avatar = (u, cls = "") => `<span class="skav ${cls}">${u && u.avatar_url ? `<img src="${h(u.avatar_url)}" alt="">` : h(((u && (u.display_name || u.username)) || "?").charAt(0).toUpperCase())}</span>`;
  const brandName = () => LATERNA.server || "Laterna";
  const titleOf = it => it.type === "episode" && it.show ? it.show.title : it.title;
  const genresOf = it => String(it.genres || "").split(",").map(s => s.trim()).filter(Boolean);
  const imgWide = it => it.backdrop_url || it.thumb_url || it.poster_url;
  const imgTall = it => it.poster_url || it.thumb_url;
  const link = it => it.type === "episode" || it.type === "video" ? `/play/${it.id}` : `/item/${it.id}`;
  const playLink = it => it.type === "movie" || it.type === "episode" || it.type === "video" ? `/play/${it.id}` : `/item/${it.id}`;
  const pct = it => it.progress && !it.progress.watched && it.duration ? Math.min(100, it.progress.position / it.duration * 100) : 0;
  const fresh = it => it.added_at && it.added_at > Date.now() / 1000 - 7 * 86400;
  const fsk = it => fskOf(it) ? fskLabel(fskOf(it)) : "";
  const runtime = it => it.type === "show" ? (it.season_count ? `${it.season_count} Staffel${it.season_count === 1 ? "" : "n"}` : "Serie") : fmtDur(it.duration);

  // ------------------------------------------------------------------------------------------------ navigation
  let LIBS = [];
  const firstLib = t => LIBS.find(l => l.type === t);
  function navModel() {
    const tv = firstLib("tv"), mv = firstLib("movie");
    const rest = LIBS.filter(l => l !== tv && l !== mv);
    return {tv, mv, rest};
  }
  const isCur = href => {
    const u = new URL(href, location.href);
    if (u.pathname === "/" && location.pathname === "/") return (u.searchParams.get("tab") || "home") === (new URLSearchParams(location.search).get("tab") || "home");
    return u.pathname === location.pathname && u.pathname !== "/";
  };
  const a = (href, label, cls = "") => `<a href="${href}" class="${cls} ${isCur(href) ? "on" : ""}">${label}</a>`;
  const dropdown = (label, items, cls = "") => items.length ? `<div class="skdd ${cls}"><button type="button" class="skddbtn">${label} ${IC.down}</button><div class="skddmenu">${items.join("")}</div></div>` : "";

  function profileMenu(users) {
    const others = (users || []).filter(u => !LATERNA.user || u.id !== LATERNA.user.id).slice(0, 6);
    const me = LATERNA.user || {};
    const prof = others.map(u => `<a href="/switch" class="skprof">${avatar(u)}<span>${h(u.display_name || u.username)}</span></a>`).join("");
    if (KIND === "netflix") return `${prof}<a href="/settings#home" class="skmi">${IC.gear}<span>Profile verwalten</span></a><hr>
      <a href="/settings#konto" class="skmi">${avatar(me)}<span>Konto</span></a><a href="/settings#layout" class="skmi">${IC.grid}<span>Layout &amp; Design</span></a>
      <a href="/settings" class="skmi">${IC.gear}<span>Einstellungen</span></a><a href="/?tab=profile" class="skmi">${IC.star}<span>Mein Profil</span></a><hr>
      <a href="/logout" class="skmi center">Von ${h(brandName())} abmelden</a>`;
    if (KIND === "prime") return `<div class="skmhead">${avatar(me, "big")}<b>${h(meName())}</b></div>
      <div class="skmcols"><div><h4>Ihr Konto</h4><a href="/watchlist">Merkliste</a><a href="/?tab=profile">Mein Profil</a><a href="/settings#konto">Konto &amp; Einstellungen</a><a href="/settings#layout">Layout &amp; Design</a><a href="/settings">Einstellungen</a><a href="/logout">Abmelden</a></div>
      <div><h4>Profile</h4>${prof || `<p class="skmuted">Keine weiteren Profile</p>`}<a href="/switch" class="skmi">${IC.plus}<span>Profil wechseln</span></a></div></div>`;
    return `<div class="skmhead">${avatar(me, "big")}<b>${h(meName())}</b><a href="/settings#konto">Profil bearbeiten</a></div>${prof}
      <a href="/switch" class="skmi">Profil wechseln</a><a href="/watchlist" class="skmi">Merkliste</a><a href="/settings#layout" class="skmi">Layout &amp; Design</a>
      <a href="/settings" class="skmi">Einstellungen</a><a href="/logout" class="skmi">Abmelden</a>`;
  }

  function buildNav(genres, users) {
    const {tv, mv, rest} = navModel();
    const restLinks = rest.map(l => `<a href="/library/${l.id}">${h(l.name)}</a>`);
    const genreLinks = (genres || []).map(g => `<a href="/genre?name=${encodeURIComponent(g)}">${h(g)}</a>`);
    const me = LATERNA.user;
    const search = `<form class="sksearch" action="/search" method="get"><button type="button" class="sksicon" aria-label="Suche">${IC.search}</button><input name="q" type="search" placeholder="${KIND === "netflix" ? "Titel, Personen, Genres" : KIND === "prime" ? "Suche" : "Suchen"}" value="${h(new URLSearchParams(location.search).get("q") || "")}"></form>`;
    const prof = `<div class="skdd skprofdd"><button type="button" class="skddbtn skavbtn" aria-label="Profil">${avatar(me)}${KIND === "netflix" ? `<i class="skcaret">${IC.down}</i>` : ""}</button><div class="skddmenu skpmenu">${profileMenu(users)}</div></div>`;
    const word = `<a href="/?tab=home" class="skword">${h(brandName())}</a>`;
    let html = "";
    if (KIND === "netflix") {
      html = `<nav class="sknav">${word}<div class="sklinks">${a("/?tab=home", "Startseite")}${tv ? a(`/library/${tv.id}`, "Serien") : ""}${mv ? a(`/library/${mv.id}`, "Filme") : ""}
        ${a("/?tab=trending", "Neu &amp; beliebt")}${a("/watchlist", "Meine Liste")}${dropdown("Durchsuchen", restLinks.concat(genreLinks.length ? ["<hr>", ...genreLinks] : []), "skbrowse")}</div>
        <div class="skright">${search}<a href="/?tab=activity" class="skicon" title="Aktivität">${IC.bell}</a>${prof}</div></nav>`;
    } else if (KIND === "prime") {
      html = `<nav class="sknav">${word}<div class="sklinks">${a("/?tab=home", "Startseite")}${mv ? a(`/library/${mv.id}`, "Filme") : ""}${tv ? a(`/library/${tv.id}`, "Serien") : ""}
        ${a("/?tab=trending", "Angesagt")}${dropdown("Mediatheken", restLinks, "sksubs")}</div>
        <div class="skright">${dropdown(IC.grid + "<span>Kategorien</span>", genreLinks, "skcats")}${search}<a href="/watchlist" class="skicon" title="Merkliste">${SV('<path d="M6.5 3.5h11v17l-5.5-4-5.5 4z" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/>')}</a>${prof}</div></nav>`;
    } else if (KIND === "joyn") {
      html = `<nav class="sknav">${word}<div class="sklinks">${a("/?tab=home", "Home")}${dropdown("Mediatheken", LIBS.map(l => `<a href="/library/${l.id}">${libIco(l)}<span>${h(l.name)}</span></a>`), "skmeds")}
        ${dropdown("Kategorien", genreLinks, "skcats")}${a("/?tab=trending", "Neu &amp; beliebt")}${a("/watchlist", "Merkliste")}</div>
        <div class="skright">${search}${prof}</div></nav>`;
    } else if (KIND === "disney") {
      // a rail of icons on the left that unfolds with the labels while the mouse is on it
      const item = (href, ico, label) => `<a href="${href}" class="${isCur(href) ? "on" : ""}">${ico}<span>${label}</span></a>`;
      html = `<nav class="sknav skrail"><a href="/?tab=home" class="skword">${h(brandName())}</a>
        <a href="/switch" class="skrprof">${avatar(me)}<span>${h(meName())}</span></a>
        ${item("/search", IC.search, "Suche")}${item("/?tab=home", IC.homeF, "Startseite")}${item("/watchlist", IC.plus, "Merkliste")}
        ${LIBS.map(l => item(`/library/${l.id}`, libIco(l), h(l.name))).join("")}
        ${item("/?tab=trending", IC.star, "Angesagt")}<span class="skrsp"></span>${item("/settings", IC.gear, "Einstellungen")}</nav>`;
    }
    const box = document.createElement("div");
    box.innerHTML = html;
    const nav = box.firstElementChild;
    document.body.insertBefore(nav, document.body.firstChild);
    // dropdowns: open on click (touch) and on hover (desktop, via CSS)
    nav.querySelectorAll(".skddbtn").forEach(b => b.addEventListener("click", e => {
      e.stopPropagation(); const d = b.parentNode, open = !d.classList.contains("open");
      nav.querySelectorAll(".skdd.open").forEach(x => x.classList.remove("open")); d.classList.toggle("open", open);
    }));
    document.addEventListener("click", e => { if (!e.target.closest(".skdd")) nav.querySelectorAll(".skdd.open").forEach(x => x.classList.remove("open")); });
    const sf = nav.querySelector(".sksearch");
    if (sf) {
      const inp = sf.querySelector("input");
      if (inp.value) sf.classList.add("open");
      sf.querySelector(".sksicon").addEventListener("click", () => { if (sf.classList.contains("open") && inp.value) sf.submit(); else { sf.classList.add("open"); inp.focus(); } });
      inp.addEventListener("blur", () => { if (!inp.value) sf.classList.remove("open"); });
    }
  }

  // phone tab bar: the labels of the respective apps
  function tabbar() {
    const tb = document.getElementById("tabbar"); if (!tb) return;
    const L = {netflix: {"/?tab=home": "Startseite", "/search": "Suche", "/watchlist": "Meine Liste"}, prime: {"/?tab=home": "Startseite", "/search": "Suche", "/watchlist": "Merkliste"},
      joyn: {"/?tab=home": "Home", "/search": "Suche", "/watchlist": "Merkliste"}, disney: {"/?tab=home": "Startseite", "/search": "Suche", "/watchlist": "Merkliste"}}[KIND] || {};
    tb.querySelectorAll("a").forEach(x => { const s = x.querySelector("span:last-child"); const k = x.getAttribute("href"); if (s && L[k]) s.textContent = L[k]; });
  }

  // ------------------------------------------------------------------------------------------------ tiles
  function tile(it, opts = {}) {
    remember([it]);
    const wide = !opts.tall;
    const img = wide ? imgWide(it) : imgTall(it);
    const p = pct(it);
    const title = it.type === "episode" ? `${it.show ? it.show.title : ""}` : it.title;
    const sub = it.type === "episode" ? `S${it.season_number}:F${epNum(it)} ${it.title || ""}` : [it.year, it.type === "show" ? "Serie" : it.type === "movie" ? "Film" : ""].filter(Boolean).join(" · ");
    const caption = KIND === "joyn" || opts.caption ? `<div class="sktcap"><b>${h(title)}</b><small>${h(sub)}</small></div>` : "";
    const isNew = fresh(it) && it.type !== "episode" && !opts.play;
    return `<a class="sktile ${wide ? "wide" : "tall"} ${isNew ? "isnew" : ""} ${p ? "hasbar" : ""}" href="${opts.play ? playLink(it) : link(it)}" data-id="${it.id}">
      <div class="sktimg">${img ? `<img src="${h(img)}" alt="" loading="lazy" onerror="this.remove()">` : ""}
        ${!img || wide ? `<span class="sktname">${h(title)}${it.type === "episode" ? `<small>${h(sub)}</small>` : ""}</span>` : ""}
        ${typeof flagsHtml === "function" && ["movie", "show", "season", "episode", "video"].includes(it.type) ? flagsHtml(it.audio_langs) : ""}
        ${isNew ? `<i class="sknew">${KIND === "netflix" ? "Neu hinzugefügt" : "Neu"}</i>` : ""}
        ${it.unwatched_count ? `<i class="skcount">${it.unwatched_count}</i>` : ""}
        ${p ? `<i class="skbar"><b style="width:${p}%"></b></i>` : ""}</div>${caption}</a>`;
  }
  function top10Tile(it, n) {
    remember([it]);
    const img = imgTall(it);
    return `<a class="sktile sktop" href="${link(it)}" data-id="${it.id}"><svg class="sknum" viewBox="0 0 ${n === 10 ? 150 : 100} 140" aria-hidden="true"><text x="${n === 10 ? 2 : 6}" y="132">${n}</text></svg>
      <div class="sktimg">${img ? `<img src="${h(img)}" alt="" loading="lazy" onerror="this.remove()">` : `<span class="sktname">${h(it.title)}</span>`}</div></a>`;
  }
  // a row with arrows that page one screen width; Netflix shows the page dashes top right
  function row(title, items, opts = {}) {
    if (!items || !items.length) return "";
    const tiles = opts.top10 ? items.slice(0, 10).map((it, i) => top10Tile(it, i + 1)).join("") : items.map(it => tile(it, opts)).join("");
    return `<section class="skrow ${opts.top10 ? "top10" : ""} ${opts.tall ? "tallrow" : ""} ${opts.cls || ""}"><h2 class="skrowh">${opts.more ? `<a href="${opts.more}">${h(title)}<span class="skmore">${KIND === "netflix" ? "Alle ansehen" : "Mehr anzeigen"} ${IC.right}</span></a>` : h(title)}<i class="skpages"></i></h2>
      <div class="skrowin"><button class="skarr l" type="button" aria-label="Zurück">${IC.left}</button><div class="sktrack">${tiles}</div><button class="skarr r" type="button" aria-label="Weiter">${IC.right}</button></div></section>`;
  }
  function bindRows(root) {
    root.querySelectorAll(".skrow").forEach(r => {
      const tr = r.querySelector(".sktrack"), l = r.querySelector(".skarr.l"), rt = r.querySelector(".skarr.r"), pg = r.querySelector(".skpages");
      const upd = () => {
        const max = tr.scrollWidth - tr.clientWidth - 2;
        l.classList.toggle("hide", tr.scrollLeft <= 2); rt.classList.toggle("hide", tr.scrollLeft >= max);
        const pages = Math.max(1, Math.ceil(tr.scrollWidth / Math.max(1, tr.clientWidth))), cur = Math.min(pages - 1, Math.round(tr.scrollLeft / Math.max(1, tr.clientWidth)));
        pg.innerHTML = pages > 1 ? Array.from({length: pages}, (_, i) => `<b class="${i === cur ? "on" : ""}"></b>`).join("") : "";
      };
      const page = d => tr.scrollBy({left: d * (tr.clientWidth - 60), behavior: "smooth"});
      l.onclick = () => page(-1); rt.onclick = () => page(1);
      tr.addEventListener("scroll", upd, {passive: true}); addEventListener("resize", upd); setTimeout(upd, 50);
    });
  }

  // tiles made of logos: Disney "brands" (studios), Joyn "Mediatheken" (networks)
  function brandRow(title, tiles, path) {
    if (!tiles || !tiles.length) return "";
    return `<section class="skbrands"><h2 class="skrowh">${h(title)}</h2><div class="skbrandtrack">${tiles.map(n => `<a class="skbrand" href="${path}?name=${encodeURIComponent(n.name)}" title="${h(n.name)}">
      ${n.logo ? `<img src="${h(n.logo)}" alt="${h(n.name)}" loading="lazy" onerror="this.replaceWith(Object.assign(document.createElement('span'),{textContent:this.alt}))">` : `<span>${h(n.name)}</span>`}</a>`).join("")}</div></section>`;
  }

  // ------------------------------------------------------------------------------------------------ banner
  const titleArt = (it, cls = "") => it.title_logo_url ? `<img class="sklogo ${cls}" src="${h(it.title_logo_url)}" alt="${h(it.title)}" onerror="this.replaceWith(Object.assign(document.createElement('h1'),{className:'sktitle',textContent:this.alt}))">` : `<h1 class="sktitle">${h(it.title)}</h1>`;
  const facts = it => [fsk(it) ? `<span class="skfsk">${h(fsk(it))}</span>` : "", it.year, runtime(it), genresOf(it).slice(0, 3).join(KIND === "joyn" ? " · " : ", ")].filter(Boolean).join(`<i class="skdot"></i>`);
  function heroSlide(it, i) {
    remember([it]);
    const bg = imgWide(it), ov = h(it.overview || "");
    const playBtn = `<a href="${playLink(it)}" class="skbtn play">${IC.play}<span>${KIND === "joyn" ? "Jetzt ansehen" : it.type === "movie" ? "Abspielen" : "Ansehen"}</span></a>`;
    const wl = `<button type="button" class="skcirc skwl ${it.in_watchlist ? "on" : ""}" data-wl="${it.id}" title="Merkliste">${it.in_watchlist ? IC.check : IC.plus}</button>`;
    let body;
    if (KIND === "netflix") body = `${titleArt(it)}<p class="skov">${ov}</p><div class="skbtns">${playBtn}<a href="/item/${it.id}" class="skbtn more">${IC.info}<span>Weitere Infos</span></a></div>`;
    else if (KIND === "disney") body = `${titleArt(it)}<div class="skfacts">${facts(it)}</div><p class="skov">${ov}</p><div class="skbtns">${playBtn}<a href="/item/${it.id}" class="skbtn more"><span>Details</span></a>${wl}</div>`;
    else if (KIND === "prime") body = `${titleArt(it)}<div class="skincl">${IC.check}<span>Bei ${h(brandName())} inklusive</span></div><p class="skov">${ov}</p>
      <div class="skbtns">${playBtn}${wl}<a href="/item/${it.id}" class="skcirc" title="Details">${IC.info}</a></div><div class="skfacts">${facts(it)}</div>`;
    else body = `<div class="skkicker">${it.type === "show" ? "Serie" : "Film"}${fresh(it) ? ` · <b>Neu</b>` : ""}</div>${titleArt(it)}<div class="skfacts">${facts(it)}</div><p class="skov">${ov}</p><div class="skbtns">${playBtn}${wl}<a href="/item/${it.id}" class="skcirc" title="Details">${IC.info}</a></div>`;
    return `<div class="skslide ${i ? "" : "on"}" data-i="${i}"><div class="skslidebg" style="${bg ? `background-image:url('${bg}');` : ""}${imgTall(it) ? `--poster:url('${imgTall(it)}')` : ""}"></div><div class="skslidetx">${body}</div>
      ${KIND === "netflix" ? `<div class="skbbright"><button type="button" class="skcirc" title="Ton">${IC.mute}</button>${fsk(it) ? `<span class="skrating">${h(fsk(it))}</span>` : ""}</div>` : ""}</div>`;
  }
  function hero(items) {
    items = (items || []).filter(Boolean);
    if (!items.length) return "";
    if (KIND === "netflix") items = items.slice(0, 1);  // one big billboard
    const many = items.length > 1;
    return `<section class="skhero ${many ? "many" : ""}" id="skhero"><div class="skhtrack">${items.map(heroSlide).join("")}</div>
      ${many ? `<button class="skharr l" type="button" aria-label="Zurück">${IC.left}</button><button class="skharr r" type="button" aria-label="Weiter">${IC.right}</button>
      <div class="skhdots">${items.map((_, i) => `<i class="${i ? "" : "on"}" data-i="${i}"></i>`).join("")}</div>` : ""}</section>`;
  }
  function bindHero(root) {
    const el = root.querySelector("#skhero"); if (!el) return;
    const slides = [...el.querySelectorAll(".skslide")], dots = [...el.querySelectorAll(".skhdots i")], track = el.querySelector(".skhtrack");
    let cur = 0, timer;
    const show = i => {
      cur = (i + slides.length) % slides.length;
      slides.forEach((s, j) => s.classList.toggle("on", j === cur)); dots.forEach((d, j) => d.classList.toggle("on", j === cur));
      if (KIND === "disney" && innerWidth > 900) {  // slides side by side, the neighbours peek in at the edges
        const w = slides[0].offsetWidth, gap = parseFloat(getComputedStyle(slides[0]).marginRight) * 2 || 0;
        track.style.transform = `translateX(${(el.clientWidth - w) / 2 - cur * (w + gap) - gap / 2}px)`;
      }
      const bg = slides[cur].querySelector(".skslidebg");
      if (bg) document.documentElement.style.setProperty("--heroimg", bg.style.backgroundImage || "none");
    };
    const start = () => { clearInterval(timer); if (slides.length > 1) timer = setInterval(() => document.body.contains(el) ? show(cur + 1) : clearInterval(timer), KIND === "disney" ? 9000 : 8000); };
    el.querySelectorAll(".skharr").forEach(b => b.onclick = () => { show(cur + (b.classList.contains("l") ? -1 : 1)); start(); });
    dots.forEach(d => d.onclick = () => { show(+d.dataset.i); start(); });
    addEventListener("resize", () => show(cur));
    show(0); start();
  }
  // + / ✓ on the banner and in the hover cards
  function bindWatchlist(root) {
    root.addEventListener("click", async e => {
      const b = e.target.closest("[data-wl]"); if (!b) return;
      e.preventDefault(); e.stopPropagation();
      const id = b.dataset.wl, it = ITEMS.get(id) || {}, on = b.classList.contains("on");
      try { await api(`/items/${id}/watchlist`, {method: on ? "DELETE" : "POST"}); it.in_watchlist = !on;
        document.querySelectorAll(`[data-wl="${id}"]`).forEach(x => { x.classList.toggle("on", !on); x.innerHTML = !on ? IC.check : IC.plus; }); }
      catch (err) { await uiAlert(err.message); }
    });
  }

  // ------------------------------------------------------------------------------------------------ hover cards
  // Netflix: the tile grows into a card (picture, round buttons, rating, facts, genres); Prime: it opens downwards with
  // the title, a play button, "inklusive" and the synopsis. Desktop with a mouse only; phones and tablets just open the title.
  let pop = null, popTimer = null;
  function popHtml(it) {
    const img = imgWide(it), r = it.rating ? Math.round(it.rating * 10) : 0;
    const gs = genresOf(it).slice(0, 3);
    const wl = ["movie", "show", "video"].includes(it.type) ? `<button type="button" class="skcirc skwl ${it.in_watchlist ? "on" : ""}" data-wl="${it.id}" title="Merkliste">${it.in_watchlist ? IC.check : IC.plus}</button>` : "";
    const play = `<a href="${playLink(it)}" class="skcirc skplay" title="Abspielen">${IC.play}</a>`;
    if (KIND === "prime") return `<a class="skpimg" href="${link(it)}">${img ? `<img src="${h(img)}" alt="">` : ""}</a><div class="skpbody">
      <b class="skptitle">${h(titleOf(it))}</b><div class="skpbtns">${play}<span class="skplabel">${it.progress && pct(it) ? "Fortsetzen" : "Abspielen"}</span>${wl}<a href="${link(it)}" class="skcirc" title="Details">${IC.info}</a></div>
      <div class="skincl">${IC.check}<span>Bei ${h(brandName())} inklusive</span></div>
      <div class="skpmeta">${[it.year, runtime(it), fsk(it) ? `<span class="skfsk">${h(fsk(it))}</span>` : ""].filter(Boolean).join(" ")}</div>
      <p>${h(it.overview || "")}</p></div>`;
    return `<a class="skpimg" href="${link(it)}">${img ? `<img src="${h(img)}" alt="">` : ""}<span class="skpname">${h(titleOf(it))}</span></a><div class="skpbody">
      <div class="skpbtns">${play}${wl}<a href="${link(it)}" class="skcirc right" title="Weitere Infos">${IC.down}</a></div>
      <div class="skpmeta">${r ? `<b class="skmatch">${r} % Bewertung</b>` : ""}${fsk(it) ? `<span class="skfsk">${h(fsk(it))}</span>` : ""}<span>${h(runtime(it) || "")}</span>${it.width >= 1900 ? `<span class="skhd">HD</span>` : ""}</div>
      <div class="skpgen">${gs.map(h).join(`<i class="skdot"></i>`)}</div></div>`;
  }
  function bindHover() {
    if (KIND !== "netflix" && KIND !== "prime") return;
    const close = () => { clearTimeout(popTimer); if (pop) { const p = pop; pop = null; p.classList.remove("on"); setTimeout(() => p.remove(), 200); } };
    document.addEventListener("mouseover", e => {
      if (!desktop() || PREVIEW()) return;
      const t = e.target.closest(".sktile:not(.sktop)");
      if (pop && (e.target.closest(".skpop") || (t && pop.dataset.id === t.dataset.id))) return;
      if (!t) { if (pop && !e.target.closest(".skpop")) close(); clearTimeout(popTimer); return; }
      clearTimeout(popTimer);
      popTimer = setTimeout(() => {
        const it = ITEMS.get(t.dataset.id); if (!it || !document.body.contains(t)) return;
        close();
        const r = t.querySelector(".sktimg").getBoundingClientRect();
        const W = Math.max(r.width * (KIND === "prime" ? 1.3 : 1.5), 300);
        let left = r.left + r.width / 2 - W / 2;
        left = Math.max(12, Math.min(innerWidth - W - 12, left));
        const p = document.createElement("div");
        p.className = "skpop"; p.dataset.id = t.dataset.id; p.innerHTML = popHtml(it);
        p.style.cssText = `left:${left + scrollX}px;top:${r.top + scrollY - (KIND === "prime" ? r.height * .15 : r.height * .35)}px;width:${W}px`;
        document.body.appendChild(p); pop = p;
        requestAnimationFrame(() => p.classList.add("on"));
        p.addEventListener("mouseleave", close);
      }, KIND === "netflix" ? 450 : 350);
    });
    addEventListener("scroll", () => { if (pop) close(); }, {passive: true});
  }

  // ------------------------------------------------------------------------------------------------ start page
  async function homePage(app) {
    const params = new URLSearchParams(location.search);
    const tab = params.get("tab") || "home";
    if (tab !== "home") return false;  // Angesagt / Aktivität / Profil: the normal pages in the new frame
    const [d, t] = await Promise.all([api("/home"), api("/trending").catch(() => ({}))]);
    const cw = d.continue_watching || [], name = meName(), srv = brandName();
    const top = (t.popular && t.popular.length >= 3 ? t.popular : (t.top_rated || d.recommended || [])).filter(x => x.type === "movie" || x.type === "show");
    const libRows = (d.per_library || []).filter(pl => pl.library.type !== "music" && pl.library.type !== "photo")
      .map(pl => row(KIND === "netflix" ? `Neu in ${pl.library.name}` : KIND === "joyn" ? `Neu in ${pl.library.name}` : `Zuletzt hinzugefügt: ${pl.library.name}`, pl.items, {more: pl.library.id ? `/library/${pl.library.id}?sort=added` : null}));
    const music = (d.per_library || []).filter(pl => pl.library.type === "music").map(pl => section("Neu in " + pl.library.name, pl.items, {more: `/library/${pl.library.id}?sort=added`})).join("");
    const genre = (d.genre_rows || []).map(gr => row(gr.genre, gr.items, {more: "/genre?name=" + encodeURIComponent(gr.genre)}));
    let parts = [];
    if (KIND === "netflix") {
      parts = [hero(d.hero), `<div class="skrows">`, row(`Weiterschauen für ${name}`, cw, {play: true}), row(`Top 10 auf ${srv} heute`, top, {top10: true}),
        row("Meine Liste", d.watchlist, {more: "/watchlist"}), row(`Neu bei ${srv}`, t.newest), row("Unsere Empfehlungen für dich", d.recommended), ...libRows, ...genre, music, `</div>`];
    } else if (KIND === "disney") {
      parts = [hero(d.hero), brandRow("", (d.studios || []).slice(0, 5), "/studio"), row("Weiterschauen", cw, {play: true}), row("Empfohlen für dich", d.recommended),
        row(`Neu bei ${srv}`, t.newest), row("Top 10 heute", top, {top10: true}), row("Merkliste", d.watchlist, {more: "/watchlist"}), ...libRows, ...genre,
        brandRow("Sender", d.networks, "/sender"), music];
    } else if (KIND === "prime") {
      parts = [hero(d.hero), row("Weiterschauen", cw, {play: true}), row(`Top 10 in ${srv}`, top, {top10: true}), row("Unsere Empfehlungen für dich", d.recommended),
        row("Merkliste", d.watchlist, {more: "/watchlist"}), row("Neu hinzugefügt", t.newest), ...libRows, ...genre, music];
    } else {
      parts = [hero(d.hero), brandRow("Mediatheken", d.networks, "/sender"), row("Weiterschauen", cw, {play: true}), row("Top 10", top, {top10: true}),
        row("Neu & beliebt", t.newest), row("Für dich", d.recommended), row("Merkliste", d.watchlist, {more: "/watchlist"}), ...libRows, ...genre,
        brandRow("Studios", d.studios, "/studio"), music];
    }
    const html = parts.join("");
    app.innerHTML = html.replace(/<div class="skrows"><\/div>/, "") || `<div class="empty"><b>🎞</b>Noch keine Inhalte.</div>`;
    app.classList.remove("loading"); app.classList.add("skhome"); document.body.classList.add("skhomepage");
    bindHero(app); bindRows(app); bindWatchlist(app);
    if (typeof bindPhotos === "function") try { bindPhotos(app, []); } catch (e) {}
    if (!LATERNA.prefs.history_prompt_done && typeof historyPrompt === "function") historyPrompt(d.hero);
    return true;
  }

  // ------------------------------------------------------------------------------------------------ hooks for app.js
  window.SKIN = {
    kind: KIND,
    on: ON,
    // replacement page or null
    page(name) {
      if (!ON) return null;
      if (name === "home") return async app => { if (!(await homePage(app))) return false; return true; };
      return null;
    },
    async init() {
      if (!ON || !LATERNA.user) return;
      document.body.classList.add("sknav-" + KIND);
      try { LIBS = (await api("/libraries")).filter(l => !((LATERNA.prefs.hidden_nav || []).includes("lib:" + l.id))); } catch (e) { LIBS = []; }
      let genres = [], users = [];
      try { genres = await api("/genres"); } catch (e) {}
      try { users = await api("/home/users"); } catch (e) {}
      buildNav((genres || []).map(g => g.name || g).slice(0, 30).sort((x, y) => x.localeCompare(y, "de")), users);
      tabbar(); bindHover();
      const upd = () => document.body.classList.toggle("scrolled", scrollY > 30);
      addEventListener("scroll", upd, {passive: true}); upd();
    },
  };
})();
