/* Laterna settings: sidebar navigation like Plex (Konto · Laterna Web · Server), one section per hash. */
(() => {
  const admin = () => LATERNA.user.is_admin;
  // "hhadmin": server admins and the admins of a household (whoever runs one) - they manage only their own household
  const hhAdmin = () => admin() || !!(LATERNA.user && LATERNA.user.household_admin);
  const allowed = r => !r || admin() || (r === "home" && (LATERNA.user.in_home || LATERNA.user.household_owner)) || (r === "hhadmin" && hhAdmin());
  const SERVER = () => esc(LATERNA.server || "Laterna");
  const LANGS = [["", "Standard der Datei"], ["ger", "Deutsch"], ["eng", "Englisch"], ["fre", "Französisch"], ["ita", "Italienisch"], ["spa", "Spanisch"], ["tur", "Türkisch"],
    ["pol", "Polnisch"], ["rus", "Russisch"], ["jpn", "Japanisch"], ["kor", "Koreanisch"], ["nld", "Niederländisch"], ["por", "Portugiesisch"]];
  const AGES = [["", "Alles – keine Einschränkung (auch FSK 18)"], ["0", "nur FSK 0 – „freigegeben ohne Altersbeschränkung“"], ["6", "bis FSK 6"], ["12", "bis FSK 12"], ["14", "bis 14 (AT)"], ["16", "bis FSK 16"], ["18", "bis FSK 18"]];
  const ageLabel = u => u.max_age == null ? (u.block_unrated ? "nur mit Freigabe" : "") : `bis ${u.max_age === 14 ? "14" : "FSK " + u.max_age}${u.block_unrated ? ", nur mit Freigabe" : ""}`;
  const ageFields = (u = {}) => `<label>Altersfreigabe</label><select class="agesel" style="width:100%">${AGES.map(([v, l]) => `<option value="${v}" ${String(u.max_age ?? "") === v ? "selected" : ""}>${l}</option>`).join("")}</select>
    <label style="color:inherit;display:flex;gap:.5em;align-items:center;margin-top:.5em"><input type="checkbox" class="ageblock" ${u.block_unrated ? "checked" : ""} style="min-width:0;width:auto"> Filme und Serien ohne bekannte Altersfreigabe ausblenden</label>
    <p class="hint">Gilt für Filme, Serien und Videos. Die Freigaben kommen von TMDB (Land unter Mediathek › Erweitert) oder werden auf der Detailseite über „Bearbeiten“ eingetragen. Musik und Fotos sind nicht betroffen.</p>`;
  const ageValue = m => ({max_age: m.querySelector(".agesel").value === "" ? null : +m.querySelector(".agesel").value, block_unrated: m.querySelector(".ageblock").checked});
  const SUBMODES = [["auto", "Automatisch (nur erzwungene oder bei fremder Tonsprache)"], ["off", "Keine Untertitel"], ["forced", "Nur erzwungene Untertitel"], ["always", "Immer anzeigen"]];

  // line icons (24px grid, stroke = currentColor)
  const I = d => `<svg viewBox="0 0 24 24" aria-hidden="true"><g fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${d}</g></svg>`;
  const IC = {
    user: I('<circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/>'),
    stream: I('<rect x="3" y="5" width="18" height="12" rx="2"/><path d="M8 21h8M10 9l4 2-4 2z"/>'),
    devices: I('<rect x="2" y="4" width="14" height="10" rx="1.5"/><rect x="17" y="8" width="5" height="12" rx="1.2"/><path d="M6 18h6"/>'),
    upload: I('<path d="M12 15V4M8 8l4-4 4 4M5 15v3a2 2 0 002 2h10a2 2 0 002-2v-3"/>'),
    lock: I('<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 018 0v4"/>'),
    home: I('<path d="M3 11l9-7 9 7v9a1 1 0 01-1 1h-5v-6h-6v6H4a1 1 0 01-1-1z"/>'),
    shield: I('<path d="M12 3l8 3v6c0 4.5-3.4 8-8 9-4.6-1-8-4.5-8-9V6z"/><path d="M9 12l2 2 4-4"/>'),
    sliders: I('<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>'),
    gauge: I('<path d="M4 18a8 8 0 1116 0"/><path d="M12 18l4-5"/>'),
    tv: I('<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8"/>'),
    desktop: I('<rect x="2" y="4" width="20" height="13" rx="2"/><path d="M12 17v4M7 21h10"/>'),
    phone: I('<rect x="7" y="2" width="10" height="20" rx="2"/><path d="M11 18h2"/>'),
    palette: I('<path d="M12 3a9 9 0 100 18c1.1 0 1.7-.8 1.7-1.6 0-1.1-.9-1.4-.9-2.4 0-.9.7-1.5 1.6-1.5H17a4 4 0 004-4c0-4.7-4-8.5-9-8.5z"/><circle cx="7.5" cy="11" r="1.2"/><circle cx="10.5" cy="7" r="1.2"/><circle cx="15.5" cy="7.5" r="1.2"/>'),
    bug: I('<rect x="7" y="8" width="10" height="12" rx="5"/><path d="M12 8V5M9 5l1 2M15 5l-1 2M3 13h4M17 13h4M4 19l3-2M20 19l-3-2"/>'),
    chart: I('<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>'),
    bell: I('<path d="M6 16V11a6 6 0 0112 0v5l2 2H4z"/><path d="M10 21h4"/>'),
    cog: I('<circle cx="12" cy="12" r="3"/><path d="M19 12a7 7 0 00-.1-1.2l2-1.5-2-3.4-2.3 1a7 7 0 00-2-1.2L14 3h-4l-.6 2.7a7 7 0 00-2 1.2l-2.3-1-2 3.4 2 1.5a7 7 0 000 2.4l-2 1.5 2 3.4 2.3-1a7 7 0 002 1.2L10 21h4l.6-2.7a7 7 0 002-1.2l2.3 1 2-3.4-2-1.5c.1-.4.1-.8.1-1.2z"/>'),
    convert: I('<path d="M4 7h13l-3-3M20 17H7l3 3"/>'),
    flag: I('<path d="M5 21V4M5 4h11l-2 4 2 4H5"/>'),
    globe: I('<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 3 2.5 15 0 18M12 3c-2.5 3-2.5 15 0 18"/>'),
    tag: I('<path d="M3 12V4h8l10 10-8 8z"/><circle cx="7.5" cy="8" r="1.3"/>'),
    folder: I('<path d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z"/>'),
    scan: I('<path d="M4 8V5a1 1 0 011-1h3M16 4h3a1 1 0 011 1v3M20 16v3a1 1 0 01-1 1h-3M8 20H5a1 1 0 01-1-1v-3M4 12h16"/>'),
    network: I('<rect x="9" y="3" width="6" height="5" rx="1"/><rect x="3" y="16" width="6" height="5" rx="1"/><rect x="15" y="16" width="6" height="5" rx="1"/><path d="M12 8v4M6 16v-2h12v2"/>'),
    cast: I('<path d="M3 17a4 4 0 014 4M3 13a8 8 0 018 8M3 9a12 12 0 0112 12"/><path d="M8 5h11a2 2 0 012 2v10a2 2 0 01-2 2h-3"/>'),
    cpu: I('<rect x="6" y="6" width="12" height="12" rx="1.5"/><rect x="9.5" y="9.5" width="5" height="5"/><path d="M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3"/>'),
    lang: I('<path d="M4 5h9M8.5 3v2M6 5c.5 4 3 7 6 8M11 5c-.5 4-3 7-6 8"/><path d="M13 21l4-10 4 10M14.5 17.5h5"/>'),
    clock: I('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'),
    lantern: I('<path d="M9 3h6M10 3v2M14 3v2M8 5h8l1 3H7zM7 8h10v10H7zM6 18h12M9 21h6M12 11v4"/>'),
    crown: I('<path d="M3 8l4 4 5-7 5 7 4-4-2 11H5z"/>'),
    film: I('<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M7 3v18M17 3v18M3 8h4M3 16h4M17 8h4M17 16h4"/>'),
    mail: I('<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/>'),
    key: I('<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M16 7l3 3M14 9l2 2"/>'),
    hook: I('<path d="M9 6a3 3 0 106 0 3 3 0 00-6 0zM12 9v4l-4 5M12 13l4 5"/><circle cx="7" cy="19" r="2"/><circle cx="17" cy="19" r="2"/>'),
    library: I('<path d="M4 4v16M9 4v16M14 5l5 15M3 20h18"/>'),
    zap: I('<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>'),
    users: I('<circle cx="9" cy="8" r="3.5"/><path d="M2 20c1-3.5 3.8-5 7-5s6 1.5 7 5"/><circle cx="17" cy="9" r="2.5"/><path d="M17 14c2.3 0 4 1.3 5 4"/>'),
    wrench: I('<path d="M14.7 6.3a4 4 0 00-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 005.4-5.4l-2.6 2.6-2.4-.6-.6-2.4z"/>'),
    terminal: I('<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 9l3 3-3 3M12 15h5"/>'),
    search: I('<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>'),
    chevron: I('<path d="M9 6l6 6-6 6"/>'),
  };

  // [key, label, icon, restriction?]  restriction: true = admins only, "home" = household members (Laterna Home) and admins
  const NAV = [
    {id: "account", title: "Mein Konto", items: [["konto", "Profil & Sicherheit", "user"], ["meinesprachen", "Sprachen", "lang"], ["layout", "Layout & Design", "palette"], ["meinemediatheken", "Mediatheken", "library"], ["senderstudios", "Sender, Studios & Genre", "tv"], ["datenschutz", "Datenschutz", "lock"]]},
    {id: "household", title: "Haushalt", items: [["home", "Laterna Home", "home", "home"], ["zugriff", "Zugriff & Altersfreigaben", "shield", "hhadmin"], ["startbildschirm", "Startbildschirm", "lantern", "hhadmin"], ["bildschirmschoner", "Bildschirmschoner", "lantern", "hhadmin"]]},
    {id: "apps", title: "Apps & Fernseher", items: [["geraete", "Alle Geräte", "devices"], ["desktop", "Desktop-App", "desktop"], ["mobile", "Handy & Tablet", "phone"], ["samsungtv", "Samsung TV", "tv"], ["androidtv", "Android TV & Fire TV", "tv"]]},
    {id: "playback", title: "Wiedergabe in diesem Browser", items: [["web-allgemein", "Allgemein", "sliders"], ["web-qualitaet", "Qualität", "gauge"], ["web-wiedergabe", "Ton, Untertitel & Trailer", "tv"], ["web-debug", "Fehlersuche", "bug"]]},
    {id: "overview", title: "Übersicht", server: true, items: [["dashboard", "Dashboard", "chart"], ["benachrichtigungen", "Ereignisse", "bell"], ["konvertierungen", "Konvertierungen", "convert"], ["probleme", "Gemeldete Probleme", "flag"], ["anfragen", "Anfragen", "search"]]},
    {id: "media", title: "Medien", server: true, items: [["mediatheken", "Mediatheken", "library"], ["mediathek", "Scannen & Aktualisieren", "scan"], ["agenten", "Metadaten & Dienste", "tag"],
      ["sprachen", "Sprachen", "lang"], ["saisongenres", "Saison-Genres", "tag"], ["extras", "Trailer & Vorspann", "film"], ["wechselbilder", "Wechselnde Bilder", "palette"], ["optimiert", "Offline & Downloads", "zap"], ["spracherkannt", "Erkannte Sprachen", "lang"], ["introabspann", "Intro & Abspann", "film"], ["abspielcheck", "Abspiel-Check", "wrench"]]},
    {id: "access", title: "Zugriff & Geräte", server: true, items: [["benutzer", "Benutzer", "users"], ["allegeraete", "Geräte aller Benutzer", "devices"], ["downloads", "Downloads auf Geräten", "phone"], ["profilbilder", "Profilbilder", "user"], ...((LATERNA.providers || {}).google || (LATERNA.providers || {}).apple ? [["anmeldung", "Google & Apple", "key"]] : []), ["fernzugriff", "Fernzugriff", "globe"],
      ["netzwerk", "Netzwerk & Freigaben", "network"], ["dlna", "DLNA", "cast"]]},
    {id: "system", title: "System", server: true, items: [["allgemein", "Allgemein", "cog"], ["transcoder", "Transcoder", "cpu"], ["aufgaben", "Geplante Aufgaben", "clock"], ["sicherung", "Sicherung", "lock"], ["email", "E-Mail", "mail"],
      ["webhooks", "Webhooks", "hook"], ["fehlerbehebung", "Fehlerbehebung", "wrench"], ["konsole", "Konsole", "terminal"]]},
  ];
  if (LATERNA.user && !LATERNA.user.is_admin) NAV[0].items.push(["anfragen", "Meine Anfragen", "search"]);  // Suche & Anfragen
  // household admins (not server admins) get their household's dashboard and devices inside "Haushalt"
  if (LATERNA.user && !LATERNA.user.is_admin && LATERNA.user.household_admin)
    NAV[1].items.push(["dashboard", "Dashboard & Statistik", "chart", "hhadmin"], ["allegeraete", "Geräte im Haushalt", "devices", "hhadmin"]);
  if (LATERNA.user && (LATERNA.user.can_upload || LATERNA.user.is_admin))
    NAV.splice(2, 0, {id: "upload", title: "Hochladen", items: [["hochladen", "Dateien & Ordner hochladen", "upload"]]});
  const TITLES = {}, GROUP_OF = {};
  NAV.forEach(g => g.items.forEach(([k, l]) => { TITLES[k] = l; GROUP_OF[k] = g; }));
  let timers = [];
  const clearTimers = () => { timers.forEach(clearInterval); timers = []; };

  window.SettingsPage = async function (app) {
    const U = LATERNA.user;
    const stored = localStorage.getItem("laterna.setnav.closed");
    const startKey = (location.hash || "#konto").slice(1);
    // default: only the group of the current page is open, the rest shows as a compact table of contents
    const collapsed = new Set(stored ? JSON.parse(stored) : NAV.map(g => g.id).filter(id => !(GROUP_OF[startKey] && GROUP_OF[startKey].id === id)));
    const visible = g => (!g.server || admin()) && g.items.some(([, , , adm]) => allowed(adm));
    const groupHtml = g => `<div class="sg ${collapsed.has(g.id) ? "closed" : ""}" data-g="${g.id}">
      <button class="sghead" type="button"><img class="sglogo" src="/static/logo.svg" alt="" aria-hidden="true"><span>${esc(g.title)}</span><span class="sgcount">${g.items.filter(([, , , adm]) => allowed(adm)).length}</span><i class="sgchev">${IC.chevron}</i></button>
      <div class="sgitems">${g.items.filter(([, , , adm]) => allowed(adm)).map(([k, l, ic]) =>
        `<a href="#${k}" data-k="${k}" data-search="${esc((l + " " + k).toLowerCase())}"><i class="si">${IC[ic] || ""}</i><span>${esc(l)}</span><b class="sbadge" data-badge="${k}" hidden></b></a>`).join("")}</div></div>`;
    const personal = NAV.filter(g => !g.server && visible(g)), server = NAV.filter(g => g.server && visible(g));
    const options = NAV.filter(visible).map(g => `<optgroup label="${esc(g.server ? SERVER() + " · " + g.title : g.title)}">${g.items.filter(([, , , adm]) => allowed(adm)).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("")}</optgroup>`).join("");
    app.className = "";
    app.innerHTML = `<div class="setlayout"><nav class="setnav">
        <a class="sethero" href="#konto">${avatarHtml({name: U.display_name, avatar_url: U.avatar_url}, "")}<div><b>${esc(U.display_name || U.username)}</b><small>${esc(U.email || U.username)}${U.is_admin ? " · Admin" : ""}</small></div></a>
        <label class="setsearch">${IC.search}<input id="setq" type="search" name="laterna-settings-filter" placeholder="Einstellung suchen…" autocomplete="off" data-lpignore="true" data-1p-ignore data-form-type="other" readonly></label>
        <div class="setscope">Persönlich</div>${personal.map(groupHtml).join("")}
        ${server.length ? `<div class="setscope server"><span>Server</span><b>${SERVER()}</b></div>${server.map(groupHtml).join("")}` : ""}
        <p class="setempty hint" hidden>Nichts gefunden.</p>
      </nav>
      <select class="setmobile" id="setmobile">${options}</select>
      <div class="setmain settings" id="setmain"></div></div>`;
    const nav = app.querySelector(".setnav");
    nav.querySelectorAll(".sghead").forEach(h => h.onclick = () => {
      const g = h.parentElement; g.classList.toggle("closed");
      const ids = [...nav.querySelectorAll(".sg.closed")].map(x => x.dataset.g);
      localStorage.setItem("laterna.setnav.closed", JSON.stringify(ids));
    });
    // readonly until the user really focuses it: password managers fill the login name into the nearest text field
    // (the filter) when a page contains a password input, which used to hide the whole menu
    const sq = $("#setq");
    sq.addEventListener("focus", () => sq.removeAttribute("readonly"));
    sq.addEventListener("pointerdown", () => sq.removeAttribute("readonly"));
    $("#setq").oninput = e => {
      const me = [LATERNA.user.username, LATERNA.user.email].filter(Boolean).map(x => x.toLowerCase());
      if (e.isTrusted === false || me.includes(e.target.value.trim().toLowerCase())) { e.target.value = ""; }
      const q = e.target.value.trim().toLowerCase(); let any = false;
      nav.querySelectorAll(".sg").forEach(g => {
        let n = 0;
        g.querySelectorAll("a").forEach(a => { const hit = !q || a.dataset.search.includes(q); a.hidden = !hit; if (hit) n++; });
        g.hidden = !n; g.classList.toggle("searching", !!q); if (n) any = true;
      });
      nav.querySelectorAll(".setscope").forEach(s => s.hidden = !!q);
      nav.querySelector(".setempty").hidden = any;
    };
    $("#setq").onkeydown = e => { if (e.key === "Enter") { const a = nav.querySelector(".sg a:not([hidden])"); if (a) { location.hash = a.getAttribute("href"); e.target.value = ""; e.target.oninput({target: e.target}); } } };
    $("#setmobile").onchange = e => location.hash = "#" + e.target.value;
    if (admin()) api("/setup/checklist").then(c => { const b = nav.querySelector('[data-badge="dashboard"]'); if (b && c.open) { b.textContent = c.open; b.hidden = false; b.title = "Offene Punkte der Einrichtung"; } }).catch(() => {});
    // yellow "!" at "Metadaten & Dienste" while a service or TMDB fails; drawn again whenever that changes
    const svcBadge = () => admin() && api("/admin/alerts").then(a => { const b = nav.querySelector('[data-badge="agenten"]'), bad = a.services || []; if (!b) return;
      b.hidden = !bad.length; b.textContent = bad.length ? "!" : ""; b.classList.toggle("sbwarn", !!bad.length); b.title = bad.map(p => p.error).join("\n"); }).catch(() => {});
    svcBadge(); window.addEventListener("laterna:alerts", svcBadge);
    if (admin()) api("/reports").then(r => { const n = r.reports.filter(x => x.status === "open").length; const b = nav.querySelector('[data-badge="probleme"]'); if (b && n) { b.textContent = n; b.hidden = false; } }).catch(() => {});
    const show = async () => {
      clearTimers();
      let key = (location.hash || "#konto").slice(1).split("?")[0];
      const item = GROUP_OF[key] && GROUP_OF[key].items.find(i => i[0] === key);
      if (!SECTIONS[key] || (!admin() && SERVER_ONLY.has(key)) || (item && !allowed(item[3]))) key = "konto";
      app.querySelectorAll(".setnav .sg a").forEach(a => a.classList.toggle("on", a.dataset.k === key));
      const grp = GROUP_OF[key];
      const gEl = grp && app.querySelector(`.sg[data-g="${grp.id}"]`); if (gEl) gEl.classList.remove("closed");
      $("#setmobile").value = key;
      const main = $("#setmain");
      main.classList.toggle("wide", key === "optimiert" || key === "downloads");
      const crumb = grp ? (grp.server ? `${SERVER()} › ${esc(grp.title)}` : esc(grp.title)) : "";
      main.innerHTML = `<div class="setcrumb">${crumb}</div><h1 class="sethead">${esc(TITLES[key] || "")}</h1><div id="secbody" class="loading">Lade…</div>`;
      const body = $("#secbody");
      body.textContent = "";
      try { await SECTIONS[key](body); body.classList.remove("loading"); }
      catch (e) { body.innerHTML = `<p class="bad">${esc(e.message)}</p>`; console.error(e); }
    };
    window.addEventListener("hashchange", show);
    // a share broke or is connected again: sections that depend on it are drawn again (buttons, yellow note)
    window.addEventListener("laterna:shares", () => {
      svcBadge();
      const key = (location.hash || "#konto").slice(1).split("?")[0];
      if (["introabspann", "abspielcheck", "mediatheken", "netzwerk", "agenten"].includes(key) || document.querySelector("#secbody .sharenote")) show();
    });
    show();
  };

  // ------------------------------------------------------------ form helper (Plex-like rows + "Änderungen speichern")
  function form(el, fields, values, onSave, opts = {}) {
    const row = f => {
      const v = values[f.k];
      const id = "f_" + f.k;
      let ctl;
      if (f.type === "check") ctl = `<label class="frow-check"><input type="checkbox" id="${id}" ${v ? "checked" : ""}> ${f.label}</label>`;
      else if (f.type === "select") ctl = `<div class="frow-inline"><label for="${id}">${f.label}</label><select id="${id}">${f.options.map(([o, l]) => `<option value="${esc(o)}" ${String(o) === String(v) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></div>`;
      else if (f.type === "textarea") ctl = `<label for="${id}">${f.label}</label><textarea id="${id}" rows="${f.rows || 3}" placeholder="${esc(f.ph || "")}">${esc(v ?? "")}</textarea>`;
      else if (f.type === "html") ctl = f.html;
      else ctl = `<label for="${id}">${f.label}</label>${f.browse ? `<div class="frow-browse">` : ""}<input id="${id}" type="${f.type === "number" ? "number" : "text"}" ${f.type === "password" ? 'class="secret" autocomplete="off" data-lpignore="true" data-1p-ignore spellcheck="false"' : ""} value="${f.type === "password" ? "" : esc(v ?? "")}" placeholder="${esc(f.ph || "")}" ${f.readonly ? "readonly" : ""}${f.browse ? ' spellcheck="false"' : ""}>${
        f.browse ? `<button type="button" data-browse="${f.k}" title="Ordner auf dem Server oder einer NAS im Netzwerk auswählen – wie beim Anlegen einer Mediathek">Durchsuchen…</button></div>` : ""}${
        f.check ? `<p class="hint fcheck" id="fc_${f.k}"></p>` : ""}`;
      return `<div class="frow ${f.advanced ? "adv" : ""}">${f.head ? `<h3 class="fhead">${f.head}</h3>` : ""}${ctl}${f.hint ? `<p class="hint">${f.hint}</p>` : ""}</div>`;
    };
    const hasAdv = fields.some(f => f.advanced);
    const wrap = document.createElement("div");
    wrap.innerHTML = `${hasAdv ? `<div class="advbar"><button class="advtoggle">Erweiterte Optionen anzeigen</button></div>` : ""}
      <div class="fform ${hasAdv ? "hideadv" : ""}">${fields.map(row).join("")}</div>
      <div class="fsave"><button class="primary fsavebtn" disabled>Änderungen speichern</button><span class="hint fmsg"></span></div>`;
    el.appendChild(wrap);
    el = wrap;
    const formEl = wrap.querySelector(".fform"), btn = wrap.querySelector(".fsavebtn"), msg = wrap.querySelector(".fmsg");
    const at = wrap.querySelector(".advtoggle");
    if (at) at.onclick = () => { formEl.classList.toggle("hideadv"); at.textContent = formEl.classList.contains("hideadv") ? "Erweiterte Optionen anzeigen" : "Erweiterte Optionen ausblenden"; };
    // Ordnerfelder mit „Durchsuchen…“: derselbe Ordner-Browser wie bei der Mediathek (Server-Ordner, eingebundene Freigaben, NAS im Netzwerk einbinden)
    // f.check: den gewählten Ordner gleich prüfen (Server antwortet {ok, message}) und das Ergebnis unter dem Feld zeigen
    const checkDir = async f => {
      const inp = $("#f_" + f.k, formEl), out = $("#fc_" + f.k, formEl), path = inp.value.trim();
      if (!f.check || !out) return;
      if (!path) { out.textContent = ""; out.className = "hint fcheck"; return; }
      out.textContent = "Ordner wird geprüft … (auf einer NAS dauert das einige Sekunden)"; out.className = "hint fcheck";
      try { const r = await api(f.check, {method: "POST", body: {path}}); if (inp.value.trim() !== path) return; out.textContent = r.message; out.className = `hint fcheck ${r.ok ? "ok" : "bad"}`; }
      catch (e) { if (inp.value.trim() === path) { out.textContent = e.message; out.className = "hint fcheck bad"; } }
    };
    formEl.querySelectorAll("[data-browse]").forEach(b => b.onclick = () => {
      const inp = $("#f_" + b.dataset.browse, formEl), f = fields.find(x => x.k === b.dataset.browse);
      browseDialog(inp, {title: f.browseTitle || "Ordner wählen", onPick: () => setTimeout(() => { inp.dispatchEvent(new Event("input", {bubbles: true})); checkDir(f); })});
    });
    fields.filter(f => f.check).forEach(f => { const inp = $("#f_" + f.k, formEl); if (inp) inp.addEventListener("change", () => checkDir(f)); });
    formEl.addEventListener("input", () => { btn.disabled = false; msg.textContent = ""; });
    formEl.addEventListener("change", () => { btn.disabled = false; msg.textContent = ""; });
    btn.onclick = async () => {
      const out = {};
      fields.filter(f => f.k && !["html"].includes(f.type) && !f.readonly).forEach(f => {
        const e = $("#f_" + f.k, el); if (!e) return;
        out[f.k] = f.type === "check" ? e.checked : f.type === "number" ? +e.value : e.value;
        if (f.type === "password" && !e.value) delete out[f.k];
      });
      // sofort sichtbar, dass gespeichert wird – ein neuer Ordner auf einer NAS wird erst geprüft, das dauert einige Sekunden
      const slow = fields.find(f => f.slowSave && f.k in out && String(out[f.k]).trim() !== String(values[f.k] ?? "").trim());
      btn.disabled = true;
      msg.textContent = slow ? `Wird gespeichert … ${slow.slowSave}` : "Wird gespeichert …"; msg.className = "hint fmsg";
      try {
        await onSave(out);
        fields.forEach(f => { if (f.k in out) values[f.k] = out[f.k]; });  // Stand merken: beim nächsten Speichern zählt nur, was sich danach ändert
        msg.textContent = "Deine Änderungen wurden gespeichert."; msg.className = "hint fmsg ok";
        if (slow) toast("Gespeichert");
        if (opts.reload) setTimeout(() => location.reload(), 600);
      }
      catch (e) { msg.textContent = e.message; msg.className = "hint fmsg bad"; btn.disabled = false; toast(e.message); }
    };
  }
  const savePrefs = async v => { const p = await api("/me/prefs", {method: "PUT", body: v}); Object.assign(LATERNA.prefs, p); };
  const saveServer = v => api("/server/settings", {method: "POST", body: v});
  const alertsRecheck = () => api("/admin/alerts/recheck", {method: "POST"}).catch(() => null).then(() => window.dispatchEvent(new Event("laterna:alerts")));
  const saveSettings = async v => { const r = await api("/settings", {method: "POST", body: v}); if (v && v.tmdb_api_key) await alertsRecheck(); return r; };
  const srv = async () => (await api("/server/settings"));

  // ------------------------------------------------------------ Konto
  const SECTIONS = {};
  const SERVER_ONLY = new Set(["profilbilder", "allegeraete", "downloads", "dlna", "dashboard", "benachrichtigungen", "konvertierungen", "allgemein", "fernzugriff", "agenten", "mediathek", "netzwerk", "transcoder", "dienste",
    "sprachen", "spracherkannt", "aufgaben", "extras", "email", "anmeldung", "webhooks", "mediatheken", "optimiert", "benutzer", "fehlerbehebung", "konsole", "zugriff", "saisongenres", "abspielcheck", "sicherung", "introabspann", "wechselbilder"]);

  SECTIONS.konto = async el => {
    const me = await api("/me/profile"), full = await api("/auth/me");
    const P = me.prefs;
    const rowHtml = (key, label, value, action = "Bearbeiten") => `<div class="krow" data-row="${key}"><div class="klabel">${label}</div><div class="kvalue">${value}</div>${action ? `<a href="#" class="kedit" data-edit="${key}">${action}</a>` : ""}<div class="keditor" hidden></div></div>`;
    const linked = Object.fromEntries(me.identities.map(i => [i.provider, i]));
    const managed = !!me.is_managed;  // a household profile: no login of its own, so no e-mail, password or 2FA - those belong to the main account
    el.innerHTML = `<div class="kblock"><div class="kgroup">Persönliche Informationen</div>
      ${rowHtml("avatar", "Profilbild", avatarHtml({name: me.display_name, avatar_url: me.avatar_url}, "big"))}
      ${managed ? "" : rowHtml("username", "Benutzername", esc(me.username))}
      ${rowHtml("full_name", managed ? "Name" : "Voller Name", me.full_name ? esc(me.full_name) : managed ? esc(me.display_name) : "<span class='muted'>Nicht eingestellt</span>")}
      ${managed ? `<p class="hint" style="padding:.6em 1.2em">Dieses Profil gehört zum Hauptkonto deines Haushalts. E-Mail, Passwort, Zwei-Faktor und PIN werden dort bzw. unter Laterna Home verwaltet.</p>` : rowHtml("email", "E-Mail-Adresse", me.email ? esc(me.email) : "<span class='muted'>keine</span>")}
      ${managed ? `<div class="kgroup">Anmeldung bei Seerr</div>
      ${rowHtml("apppw", "Passwort für Seerr", me.has_app_password ? "••••••••••" : "<span class='muted'>keins – mit diesem Profil ist keine Anmeldung bei Seerr möglich</span>", me.has_app_password ? "Ändern" : "Festlegen")}
      <p class="hint" style="padding:0 1.2em .6em">Damit meldest du dich bei Seerr (Filme &amp; Serien wünschen) unter „Mit Jellyfin anmelden“ an: Benutzername „${esc(me.display_name)}“ und dieses Passwort. Für Laterna selbst gilt es nicht.</p>` : ""}
      ${managed ? "" : `<div class="kgroup">Sicherheit</div>
      ${rowHtml("password", "Passwort", me.has_password ? "••••••••••" : "<span class='muted'>kein Passwort (Anmeldung über Google/Apple)</span>", me.has_password ? "Bearbeiten" : "Festlegen")}
      ${rowHtml("twofa", "Zwei-Faktor-Authentifizierung", me.totp_enabled ? "<span class='ok'>Aktiv</span>" : "Untätig", me.totp_enabled ? "Deaktivieren" : "Einrichten")}
      ${me.home ? rowHtml("pin", "Laterna-Home-PIN", me.has_pin ? "🔒 gesetzt" : "<span class='muted'>keine (Wechsel ohne PIN)</span>") : ""}`}
      <div class="kgroup">Einstellungen</div>
      ${rowHtml("lang", "Sprache", "Deutsch", "")}
      ${rowHtml("watched", "„Gesehen“-Anzeiger", P.watched_indicator === false ? "Aus" : "Filme &amp; Serien")}
      ${rowHtml("share", "Sichtbarkeit des Benutzerkontos &amp; Teilen von Aktivitäten", P.history_visibility === "users" ? "Abspielverlauf und Bewertungen sind für die anderen in deinem Haushalt sichtbar" : "Privat: nur du siehst deinen Abspielverlauf")}
      ${managed ? "" : rowHtml("linked", "Verbundene Konten", [["google", "Google"], ["apple", "Apple"]].filter(([k]) => linked[k]).map(([k, l]) => `${l}: ${esc(linked[k].email || "verknüpft")}`).join("<br>") || "keine")}
      ${managed ? "" : rowHtml("api", "API-Key", `<code>${esc(full.api_key)}</code>`, "")}
      ${managed ? "" : `<div class="kgroup">Konto</div>
      <div class="krow"><a href="#" class="bad" id="delacc">Laterna-Konto löschen</a></div>`}</div>`;
    const open = (key, html, bind) => {
      el.querySelectorAll(".keditor").forEach(e => { e.hidden = true; e.innerHTML = ""; });
      const ed = el.querySelector(`[data-row="${key}"] .keditor`); ed.hidden = false; ed.innerHTML = html + `<div class="row"><button class="primary kok">Speichern</button><button class="kx">Abbrechen</button><span class="bad kerr"></span></div>`;
      ed.querySelector(".kx").onclick = () => { ed.hidden = true; ed.innerHTML = ""; };
      ed.querySelector(".kok").onclick = async () => { try { await bind(ed); location.reload(); } catch (e) { ed.querySelector(".kerr").textContent = e.message; } };
      return ed;
    };
    const sel = (id, opts, v) => `<select id="${id}">${opts.map(([o, l]) => `<option value="${o}" ${o === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
    const editors = {
      avatar: () => avatarPicker({display_name: me.display_name, avatar_url: me.avatar_url}, true, () => location.reload()),
      username: () => open("username", `<input id="v" value="${esc(me.username)}">`, ed => api("/me/profile", {method: "PUT", body: {username: $("#v", ed).value}})),
      full_name: () => open("full_name", `<input id="v" value="${esc(me.full_name || "")}">`, ed => api("/me/profile", {method: "PUT", body: {full_name: $("#v", ed).value}})),
      email: () => open("email", `<input id="v" type="email" value="${esc(me.email || "")}">`, ed => api("/me/profile", {method: "PUT", body: {email: $("#v", ed).value}})),
      password: () => open("password", `<input id="v" type="password" placeholder="Neues Passwort" autocomplete="new-password"><p class="hint">Mindestens: ${full.password_rules.map(esc).join(", ")}</p>`,
        ed => api("/auth/password", {method: "POST", body: {password: $("#v", ed).value}})),
      apppw: () => open("apppw", `<input id="v" type="password" placeholder="Neues Passwort für Seerr" autocomplete="new-password"><p class="hint">Mindestens: ${full.password_rules.map(esc).join(", ")}. Leer lassen und speichern = Passwort entfernen.</p>`,
        ed => api("/me/app-password", {method: "POST", body: {password: $("#v", ed).value}})),
      pin: () => open("pin", `<input id="v" inputmode="numeric" maxlength="4" placeholder="4 Ziffern, leer = entfernen">`, ed => api("/me/pin", {method: "PUT", body: {pin: $("#v", ed).value}})),
      audio: () => open("audio", `<div class="cols"><div><label>Bevorzugte Tonsprache</label>${sel("al", LANGS, P.audio_lang)}</div><div><label>Untertitel-Modus</label>${sel("sm", SUBMODES, P.sub_mode)}</div>
        <div><label>Bevorzugte Untertitelsprache</label>${sel("sl", LANGS, P.sub_lang)}</div></div>`, ed => savePrefs({audio_lang: $("#al", ed).value, sub_mode: $("#sm", ed).value, sub_lang: $("#sl", ed).value})),
      watched: () => open("watched", sel("v", [["1", "Filme & Serien (Häkchen und Zähler auf Postern)"], ["0", "Aus"]], P.watched_indicator === false ? "0" : "1"), ed => savePrefs({watched_indicator: $("#v", ed).value === "1"})),
      share: () => open("share", sel("v", [["private", "Privat"], ["users", "Für die anderen in meinem Haushalt sichtbar"]], P.history_visibility), ed => savePrefs({history_visibility: $("#v", ed).value, history_prompt_done: true})),
      linked: () => { const ed = open("linked", `<div class="row">${[["google", "Google"], ["apple", "Apple"]].filter(([k]) => full.providers[k] || linked[k]).map(([k, l]) => linked[k]
          ? `<span>${l}: <b>${esc(linked[k].email || "verknüpft")}</b></span><button data-unlink="${k}">Trennen</button>` : `<a href="/auth/${k}/start?link=1&next=/settings%23konto"><button>Mit ${l} verknüpfen</button></a>`).join("") || "<span class='muted'>Google/Apple sind auf diesem Server nicht eingerichtet.</span>"}</div>`, async () => {});
        ed.querySelector(".kok").hidden = true;
        ed.querySelectorAll("[data-unlink]").forEach(b => b.onclick = async () => { try { await api(`/auth/identities/${b.dataset.unlink}`, {method: "DELETE"}); location.reload(); } catch (e) { await uiAlert(e.message); } }); },
      twofa: async () => {
        if (me.totp_enabled) { open("twofa", `<input id="v" inputmode="numeric" placeholder="Aktueller 6-stelliger Code">`, ed => api("/me/2fa/disable", {method: "POST", body: {code: $("#v", ed).value}})); return; }
        const s = await api("/me/2fa/setup", {method: "POST"});
        open("twofa", `<div class="twofa"><img src="${s.qr}" alt="QR-Code" width="200" height="200"><div><p>1. QR-Code mit einer Authenticator-App scannen (Google Authenticator, Microsoft Authenticator, Aegis, 1Password …).</p>
          <p class="hint">Oder den Schlüssel eintippen: <code>${esc(s.secret)}</code></p><p>2. Den angezeigten Code eingeben:</p><input id="v" inputmode="numeric" maxlength="7" placeholder="123456"></div></div>`,
          ed => api("/me/2fa/enable", {method: "POST", body: {code: $("#v", ed).value}}));
      },
    };
    el.querySelectorAll("[data-edit]").forEach(a => a.onclick = e => { e.preventDefault(); editors[a.dataset.edit] && editors[a.dataset.edit](); });
    if ($("#delacc", el)) $("#delacc", el).onclick = async e => {
      e.preventDefault();
      const pw = me.has_password ? await uiPrompt("Konto endgültig löschen? Abspielverlauf, Merkliste und Bewertungen gehen verloren.\nZur Bestätigung dein Passwort:") : (await uiConfirm("Konto endgültig löschen?") ? "" : null);
      if (pw === null) return;
      try { await api("/me/delete", {method: "POST", body: {password: pw}}); location.href = "/login"; } catch (err) { await uiAlert(err.message); }
    };
  };

  // Devices as cards: symbol by kind, own name (pencil), who uses it, last activity; "Abmelden" disconnects it
  const devKind = d => /Fernseher|Android TV|Fire TV|Samsung-Fernseher/.test(d.name) ? "tv" : /Android|iPhone|iPad/.test(d.name) ? "phone" : /Desktop/.test(d.name) ? "desktop" : "globe";
  // withUser: grouped under one small heading per user/profile (sorted, the own one first), the cards themselves stay compact
  const deviceCards = (devs, withUser, idle = []) => {
    if (!withUser) return deviceGrid(devs, false);
    const by = {};
    devs.forEach(d => { const k = d.user + (d.profile ? " (Profil)" : ""); (by[k] = by[k] || []).push(d); });
    idle.forEach(u => { by[u.user + (u.profile ? " (Profil)" : "")] = [{idle: true, user_id: u.user_id, last_seen: u.last_seen, order: u.order}]; });
    const ord = l => l[0].order ?? 999;  // same order as the profile choice
    return Object.entries(by).sort(([a, x], [b, y]) => ord(x) - ord(y) || a.localeCompare(b, "de"))
      .map(([u, list]) => list[0].idle
        ? `<h4 class="devuh idle">👤 ${esc(u)} <span class="hint">kein Gerät angemeldet · ${list[0].last_seen ? "zuletzt aktiv " + fmtAgo(list[0].last_seen) : "noch nie angemeldet"}</span></h4>`
        : `<h4 class="devuh">👤 ${esc(u)} <span class="hint">${list.length}</span></h4>${deviceGrid(list, false)}`).join("") || "<p class='muted'>Keine Geräte angemeldet.</p>";
  };
  const deviceGrid = (devs, withUser) => `<div class="devgrid">${devs.slice().sort((a, b) => (b.current ? 1 : 0) - (a.current ? 1 : 0) || (b.last_seen || 0) - (a.last_seen || 0)).map(d => {
    const online = d.last_seen && Date.now() / 1000 - d.last_seen < 300;
    return `<div class="devcard${d.current ? " cur" : ""}"><div class="devhead"><span class="devico">${IC[devKind(d)] || IC.devices}</span>
      <div class="devtitle"><div class="devname"><b title="${esc(d.label || d.name)}">${esc(d.label || d.name)}</b><button class="linkbtn" data-ren="${d.id}" data-cur="${esc(d.label || "")}" data-auto="${esc(d.name)}" title="Gerät benennen">✎</button></div>
        <div class="hint devsub">${d.label ? esc(d.name) + " · " : ""}${d.current ? "<span class='ok'>dieses Gerät</span>" : online ? "<span class='ok'>● aktiv</span>" : d.last_seen ? "zuletzt " + fmtAgo(d.last_seen) : "noch nie aktiv"}</div></div>
      ${admin() ? (d.current ? `<button class="danger devout" data-here="1" title="Von diesem Gerät abmelden" aria-label="Hier abmelden">⏻</button>` : `<button class="danger devout" data-rm="${d.id}" data-name="${esc(d.label || d.name)}" title="Gerät abmelden" aria-label="Abmelden">⏻</button>`) : ""}</div>
      ${d.watching ? `<div class="devwatch"><span class="watchplay">▶</span><div class="watchinfo">${d.watching.kind === "episode"
        ? `${d.watching.show ? `<span>Serie: <b>${esc(d.watching.show)}</b></span>` : ""}${d.watching.episode ? `<span>Folge: <b>${esc(d.watching.episode)}</b></span>` : ""}<span>Name: <b>${esc(d.watching.name)}</b></span>`
        : `<span>${({movie: "Film", other: "Video", video: "Video", track: "Titel", music: "Titel", photo: "Foto"})[d.watching.kind] || "Titel"}: <b>${esc(d.watching.name)}</b></span>`}</div></div>` : ""}
      <div class="devmeta">${d.app_version ? `<span class="devver ${d.update_status === "outdated" ? "bad" : d.update_status === "current" ? "ok" : ""}" title="${d.update_status === "outdated" ? "Neuere Version " + esc(d.latest_version || "") + " verfügbar – bitte aktualisieren" : d.update_status === "current" ? "Neueste Version installiert" : "Installierte Version"}">${d.update_status === "outdated" ? "⬆" : d.update_status === "current" ? "✓" : "⬢"} v${esc(d.app_version)}${d.update_status === "outdated" && d.latest_version ? " · Update auf " + esc(d.latest_version) : ""}</span>` : ""}${withUser ? `<span>👤 ${esc(d.user)}${d.profile ? " (Profil)" : ""}</span>` : ""}<span>🌐${d.client_internal_ip && d.client_internal_ip === d.ip ? "🏠" : ""} ${esc(d.ip || "–")}${d.ip_scope ? ` <span class="ipscope ${d.ip_scope}">(${d.ip_scope}${d.client_internal_ip && d.client_internal_ip === d.ip ? ", Gerät" : ""})</span>` : ""}</span>${d.client_ip && d.client_ip !== d.ip ? ` <span>📡 ${esc(d.client_ip)} <span class="ipscope extern">(extern, Gerät)</span></span>` : ""}${d.client_internal_ip && d.client_internal_ip !== d.ip ? ` <span>🏠 ${esc(d.client_internal_ip)} <span class="ipscope intern">(intern, Gerät)</span></span>` : ""}<span>📅 seit ${fmtDay(d.created_at)}</span></div>
      </div>`;
  }).join("") || "<p class='muted'>Keine Geräte angemeldet.</p>"}</div>`;
  const signOutHere = async () => {
    if (!await uiConfirm("Von diesem Gerät abmelden?")) return;
    try { await api("/auth/logout", {method: "POST"}); } catch {}
    try { sessionStorage.removeItem("laterna.splash"); } catch {}
    location.href = "/login";
  };
  const bindDevices = (el, base, reload) => {
    el.querySelectorAll("[data-rm]").forEach(b => b.onclick = async () => { if (!await uiConfirm(`„${b.dataset.name}“ abmelden?`)) return; await api(`${base}/${b.dataset.rm}`, {method: "DELETE"}); reload(); });
    el.querySelectorAll("[data-here]").forEach(b => b.onclick = signOutHere);
    el.querySelectorAll("[data-ren]").forEach(b => b.onclick = async () => {
      const v = await uiPrompt(`Name für dieses Gerät, damit man weiß, wer es verwendet (z. B. „Tablet Wohnzimmer“). Leer = „${b.dataset.auto}“.`, b.dataset.cur);
      if (v === null) return;
      try { await api(`${base}/${b.dataset.ren}`, {method: "PATCH", body: {label: v}}); reload(); } catch (e) { await uiAlert(e.message); }
    });
  };
  SECTIONS.geraete = async el => {
    const render = async () => {
      const devs = await api("/me/devices"), withUser = devs.some(d => d.user_id !== LATERNA.user.id);
      el.innerHTML = `<p class="hint">Alle Browser, Apps und Fernseher, auf denen ${withUser ? "du oder deine Profile" : "du"} angemeldet ${withUser ? "seid" : "bist"}. Mit ✎ gibst du einem Gerät einen Namen, damit du weißt, wer es verwendet. ${admin() ? "„Abmelden“ trennt das Gerät; dort muss man sich danach neu anmelden bzw. den Fernseher neu koppeln." : "Abmelden kann Geräte nur der Administrator."}</p>${deviceCards(devs, withUser)}`;
      bindDevices(el, "/me/devices", render);
    };
    await render();
    timers.push(setInterval(() => render().catch(() => {}), 12000));
  };

  // Admin: every device of every account, grouped by household
  SECTIONS.allegeraete = async el => {
    const render = async () => {
      const [devs, idle] = await Promise.all([api("/admin/devices"), api("/admin/devices-idle").catch(() => [])]), groups = {}, idleBy = {};
      devs.forEach(d => (groups[d.household] = groups[d.household] || []).push(d));
      idle.forEach(u => { (idleBy[u.household] = idleBy[u.household] || []).push(u); groups[u.household] = groups[u.household] || []; });
      el.innerHTML = `<p class="hint">Alle angemeldeten Geräte aller Benutzer und Profile (${devs.length}). „Abmelden“ trennt das Gerät sofort.</p>
      ${Object.entries(groups).sort(([a], [b]) => (b === "Laterna Home") - (a === "Laterna Home") || a.localeCompare(b)).map(([hh, list]) => `<section class="devhh"><h3 class="devgh">${esc(hh)} <span class="hint">${list.length} Gerät${list.length === 1 ? "" : "e"}</span></h3>${deviceCards(list, true, idleBy[hh] || [])}</section>`).join("") || "<p class='muted'>Keine Geräte angemeldet.</p>"}`;
      bindDevices(el, "/admin/devices", render);
    };
    await render();
    timers.push(setInterval(() => render().catch(() => {}), 12000));
  };

  // Mein Konto › Sender, Studios & Genre: which of the three tile rows on the start page are shown, which tiles in them
  // and their order (per profile, all devices, also the TV)
  SECTIONS.senderstudios = async el => {
    const d = await api("/me/tile-order");
    const fmtDay = iso => new Date(iso + "T12:00:00").toLocaleDateString("de-AT", {day: "numeric", month: "long", year: "numeric"});
    const ROWS = [["net", "Sender", "networks"], ["stud", "Studios", "studios"], ["genre", "Genre", "genres"]];
    let mode = d.mode;
    const order = {}, info = {}, auto = {};  // a name can be both a network and a studio (Nickelodeon) with different counts
    ROWS.forEach(([k, , f]) => { order[k] = (d[f] || []).map(t => t.name); info[k] = {}; (d[f] || []).forEach(t => info[k][t.name] = t); auto[k] = d[f + "_auto"] || order[k].slice(); });
    const hidRows = new Set(d.hidden_rows || []), hidTiles = new Set(d.hidden_tiles || []);
    let saveT = null;
    const save = () => { clearTimeout(saveT); saveT = setTimeout(() => api("/me/prefs", {method: "PUT", body: {tile_order: mode, network_order: order.net, studio_order: order.stud, genre_order: order.genre,
      hidden_rows: [...hidRows], hidden_tiles: [...hidTiles]}}).then(() => toast("Gespeichert")).catch(async e => await uiAlert(e.message)), 400); };
    const man = () => mode === "manual";
    const list = key => {
      const names = man() ? order[key] : auto[key], rowOff = hidRows.has(key);
      return `<div class="tolist${rowOff ? " rowoff" : ""}" data-list="${key}">${names.map((n, i) => {
        const t = info[key][n] || {name: n}, off = hidTiles.has(key + ":" + n);
        return `<div class="torow${off ? " off" : ""}" ${man() ? `draggable="true"` : ""} data-i="${i}">${man() ? `<span class="tohandle" title="Ziehen zum Verschieben">⠿</span>` : ""}
          <label class="tovis" title="${off ? "Ausgeblendet – anklicken zum Einblenden" : "Angezeigt – anklicken zum Ausblenden"}"><input type="checkbox" data-vis="${esc(n)}" ${off ? "" : "checked"} ${rowOff ? "disabled" : ""}></label>
          <span class="tologo">${t.logo ? `<img src="${esc(t.logo)}" alt="">` : `<b>${esc(n)}</b>`}</span><span class="toname">${esc(n)} <span class="hint">${t.count || 0} Titel${off ? " · ausgeblendet" : ""}</span>${t.season ? `<span class="toseason hint">Nur zur Saison sichtbar: ${esc(t.when)} · ${t.active ? `gerade sichtbar, bis ${fmtDay(t.end)}` : `nächstes Mal ${fmtDay(t.start)} – ${fmtDay(t.end)}`}${t.count ? "" : " · noch keine passenden Titel"}</span>` : ""}</span>
          ${man() ? `<button class="linkbtn" data-mv="-1" ${i ? "" : "disabled"} title="Nach vorne">▲</button><button class="linkbtn" data-mv="1" ${i < names.length - 1 ? "" : "disabled"} title="Nach hinten">▼</button>` : ""}</div>`;
      }).join("") || `<p class="hint">Keine.</p>`}</div>`;
    };
    const render = () => {
      el.innerHTML = `<p class="hint">Welche der Reihen „Sender“, „Studios“ und „Genre“ auf deiner Startseite erscheinen, welche Kacheln darin zu sehen sind und in welcher Reihenfolge – gilt für dein Profil auf allen Geräten, auch am Fernseher.</p>
        <h3>Reihen auf der Startseite</h3>
        ${ROWS.map(([k, label]) => `<label class="frow-check"><input type="checkbox" data-row="${k}" ${hidRows.has(k) ? "" : "checked"}> ${label} anzeigen</label>`).join("")}
        <h3>Reihenfolge</h3>
        <label class="frow-check"><input type="radio" name="tomode" value="auto" ${man() ? "" : "checked"}> Automatisch – die mit den meisten Titeln zuerst</label>
        <label class="frow-check"><input type="radio" name="tomode" value="manual" ${man() ? "checked" : ""}> Eigene Reihenfolge</label>
        <p class="hint">Mit dem Häkchen blendest du einzelne Kacheln ein oder aus.${man() ? " Ziehen oder mit ▲▼ verschieben." : ""} Neue Sender, Studios und Genres kommen automatisch dazu${man() ? " (ans Ende)" : ""}.</p>
        ${ROWS.map(([k, label]) => `<h3>${label}${hidRows.has(k) ? ` <span class="hint">– Reihe ausgeblendet</span>` : ""}
          <button class="linkbtn" data-all="${k}" data-on="1">Alle einblenden</button> <button class="linkbtn" data-all="${k}" data-on="0">Alle ausblenden</button>
          ${man() ? ` <button class="linkbtn" data-reset="${k}">Automatische Reihenfolge übernehmen</button>` : ""}</h3>${list(k)}`).join("")}`;
      el.querySelectorAll('[name="tomode"]').forEach(r => r.onchange = () => { mode = r.value; save(); render(); });
      el.querySelectorAll("[data-row]").forEach(c => c.onchange = () => { c.checked ? hidRows.delete(c.dataset.row) : hidRows.add(c.dataset.row); save(); render(); });
      el.querySelectorAll("[data-reset]").forEach(b => b.onclick = () => { order[b.dataset.reset] = auto[b.dataset.reset].slice(); save(); render(); });
      el.querySelectorAll("[data-all]").forEach(b => b.onclick = () => {
        const k = b.dataset.all; order[k].forEach(n => b.dataset.on === "1" ? hidTiles.delete(k + ":" + n) : hidTiles.add(k + ":" + n));
        if (b.dataset.on === "1") hidRows.delete(k);
        save(); render();
      });
      el.querySelectorAll(".tolist").forEach(box => {
        const key = box.dataset.list;
        box.querySelectorAll("[data-vis]").forEach(c => c.onchange = () => { const id = key + ":" + c.dataset.vis; c.checked ? hidTiles.delete(id) : hidTiles.add(id); save(); render(); });
        if (!man()) return;
        const move = (from, to) => { const a = order[key]; if (to < 0 || to >= a.length || from === to) return; a.splice(to, 0, a.splice(from, 1)[0]); save(); render(); };
        box.querySelectorAll("[data-mv]").forEach(b => b.onclick = () => { const i = +b.closest(".torow").dataset.i; move(i, i + +b.dataset.mv); });
        let dragI = null;
        box.querySelectorAll(".torow").forEach(r => {
          r.ondragstart = e => { dragI = +r.dataset.i; r.classList.add("drag"); e.dataTransfer.effectAllowed = "move"; };
          r.ondragend = () => r.classList.remove("drag");
          r.ondragover = e => { e.preventDefault(); r.classList.add("over"); };
          r.ondragleave = () => r.classList.remove("over");
          r.ondrop = e => { e.preventDefault(); r.classList.remove("over"); if (dragI !== null) move(dragI, +r.dataset.i); dragI = null; };
        });
      });
    };
    render();
  };

  // Admin › Medien › Saison-Genres: Weihnachten, Ostern, Halloween - the fixed classics (in the library or not),
  // and titles the admin adds or takes out (user request 2026-11-28; no TMDB keywords since 2026-11-29)
  SECTIONS.saisongenres = async el => {
    const fmtDay = iso => new Date(iso + "T12:00:00").toLocaleDateString("de-AT", {day: "numeric", month: "long", year: "numeric"});
    const typ = t => t.type === "show" ? "📺" : "🎬";
    const name = t => `${typ(t)} <a href="/item/${t.id}">${esc(t.title)}</a>${t.year ? ` <span class="hint">(${t.year})</span>` : ""}`;
    let data = await api("/admin/seasons"), open = data.find(s => s.active)?.name || data[0]?.name;
    const save = async s => {
      await api(`/admin/seasons/${encodeURIComponent(s.name)}`, {method: "PUT", body: {add: s.added.map(t => t.id),
        remove: s.fixed.flatMap(f => f.items).filter(t => t.removed).map(t => t.id)}});
      toast("Gespeichert");
    };
    const toggleBtn = t => `<button class="linkbtn" data-tog="${t.id}">${t.removed ? "Wieder aufnehmen" : "Herausnehmen"}</button>`;
    const render = () => {
      el.innerHTML = `<p class="hint">Saison-Genres erscheinen auf der Startseite nur in ihrem Zeitraum. Dazu gehören die feste Liste (was jedes Jahr zu der Zeit im Fernsehen läuft) und was du hier selbst hinzufügst. Einzelne Titel kannst du herausnehmen – das gilt für alle Profile.</p>
        <div class="segtabs">${data.map(s => `<button class="${s.name === open ? "primary" : ""}" data-open="${esc(s.name)}">${esc(s.name)} <span class="hint">${s.active ? "· gerade sichtbar" : ""}</span></button>`).join(" ")}</div>
        ${data.filter(s => s.name === open).map(s => {
          const have = s.fixed.filter(f => f.items.length).length;
          return `<p class="hint">Sichtbar: ${esc(s.when)} · ${s.active ? `gerade sichtbar, bis ${fmtDay(s.end)}` : `nächstes Mal ${fmtDay(s.start)} – ${fmtDay(s.end)}`}</p>
          <h3>Fest enthalten <span class="hint">${have} von ${s.fixed.length} in der Mediathek</span></h3>
          <div class="sglist">${s.fixed.map(f => f.items.length ? f.items.map(t => `<div class="sgrow${t.removed ? " off" : ""}">
              <span class="sgst ok" title="In der Mediathek">✓</span><span class="sgname">${name(t)} <span class="hint">· vorhanden${t.removed ? " · herausgenommen" : ""}</span></span>${toggleBtn(t)}</div>`).join("")
            : `<div class="sgrow off"><span class="sgst" title="Nicht in der Mediathek">✗</span><span class="sgname">${typ(f)} ${esc(f.label)} <span class="hint">· nicht vorhanden</span></span></div>`).join("") || `<p class="hint">Keine festen Titel.</p>`}</div>
          <h3>Selbst hinzugefügt <span class="hint">${s.added.length}</span></h3>
          <div class="sglist">${s.added.map(t => `<div class="sgrow"><span class="sgst ok">✓</span><span class="sgname">${name(t)}</span><button class="linkbtn" data-del="${t.id}">Entfernen</button></div>`).join("") || `<p class="hint">Noch nichts hinzugefügt.</p>`}</div>
          <div class="sgadd"><input id="sgq" type="search" placeholder="Film oder Serie suchen und hinzufügen …" autocomplete="off"><div id="sgres" class="sglist"></div></div>`;
        }).join("")}`;
      el.querySelectorAll("[data-open]").forEach(b => b.onclick = () => { open = b.dataset.open; render(); });
      const s = data.find(x => x.name === open);
      if (!s) return;
      el.querySelectorAll("[data-tog]").forEach(b => b.onclick = async () => {
        const id = +b.dataset.tog;
        s.fixed.flatMap(f => f.items).filter(t => t.id === id).forEach(t => t.removed = !t.removed);
        await save(s).catch(async e => await uiAlert(e.message)); render();
      });
      el.querySelectorAll("[data-del]").forEach(b => b.onclick = async () => {
        s.added = s.added.filter(t => t.id !== +b.dataset.del); await save(s).catch(async e => await uiAlert(e.message)); render();
      });
      const q = $("#sgq", el), res = $("#sgres", el);
      let qT = null;
      q.oninput = () => { clearTimeout(qT); qT = setTimeout(async () => {
        const v = q.value.trim();
        if (v.length < 2) { res.innerHTML = ""; return; }
        const {titles} = await api(`/search/typeahead?q=${encodeURIComponent(v)}`);
        const inAdded = new Set(s.added.map(t => t.id));
        res.innerHTML = titles.map(t => `<div class="sgrow"><span class="sgname">${typ(t)} ${esc(t.title)}${t.year ? ` <span class="hint">(${t.year})</span>` : ""}</span>${inAdded.has(t.id) ? `<span class="hint">schon hinzugefügt</span>` : `<button class="linkbtn" data-add="${t.id}">Hinzufügen</button>`}</div>`).join("") || `<p class="hint">Nichts gefunden.</p>`;
        res.querySelectorAll("[data-add]").forEach(b => b.onclick = async () => {
          const t = titles.find(x => x.id === +b.dataset.add);
          s.added.push({id: t.id, type: t.type, title: t.title, year: t.year});
          s.fixed.flatMap(f => f.items).filter(x => x.id === t.id).forEach(x => x.removed = false);
          await save(s).catch(async e => await uiAlert(e.message)); render();
        });
      }, 250); };
    };
    render();
  };

  // Admin: what the phone/tablet apps have downloaded ("Offline verfügbar"), per device and profile
  SECTIONS.downloads = async el => {
    const gb = b => b >= 1e9 ? (b / 1e9).toFixed(1).replace(".", ",") + " GB" : Math.round((b || 0) / 1e6) + " MB";
    const stLabel = r => r.state === "done" ? (r.watched ? "✓ gesehen" : r.pos > 30 ? "angefangen" : "bereit") : r.state === "error" ? "⚠ Fehler" : r.state === "preparing" ? "wird vorbereitet" : "lädt";
    const film = r => `${esc(r.title)}${r.year ? ` <span class="hint">(${r.year})</span>` : ""}`;
    const owners = r => (r.owner_names || []).length ? esc(r.owner_names.join(", ")) : `<span class="hint" title="Die Profile von damals gibt es in dieser Datenbank nicht (mehr). Wer den Titel in der App wieder offline speichert, bekommt den Download ohne neues Herunterladen.">ohne Besitzer</span>`;
    const eps = n => `${n} Folge${n === 1 ? "" : "n"}`;
    // Geräte und Serien sind zugeklappt; was aufgeklappt ist, übersteht das Neuzeichnen alle 30 s und das Neuladen der Seite
    const opened = new Set((() => { try { return JSON.parse(localStorage.getItem("laterna.dlopen") || "[]"); } catch (e) { return []; } })());
    const keepOpen = () => localStorage.setItem("laterna.dlopen", JSON.stringify([...opened].slice(-200)));
    const table = (rows, inShow) => `<div class="tblwrap"><table class="tvtable dltable"><tr><th>${inShow ? "Folge" : "Titel"}</th><th>Profil</th><th>Qualität</th><th>Größe</th><th>Status</th><th>Seit</th></tr>
      ${rows.map(r => `<tr><td>${inShow ? `<b>E${String(r.episode_number || 0).padStart(2, "0")}</b> · ${esc(r.title)}` : film(r)}</td><td>${owners(r)}</td><td>${r.quality ? esc(r.quality) + "p" : ""}</td><td>${r.size ? gb(r.size) : ""}</td><td>${stLabel(r)}</td><td>${fmtAgo(r.added_at)}</td></tr>`).join("")}</table></div>`;
    const sum = rows => {  // Zusammenfassung für die zugeklappte Zeile
      const seen = rows.filter(r => r.state === "done" && r.watched).length, busy = rows.filter(r => r.state !== "done").length;
      const users = [...new Set(rows.flatMap(r => r.owner_names || [r.user_name]).filter(Boolean))];
      return [gb(rows.reduce((a, r) => a + (r.size || 0), 0)), seen ? `${seen} gesehen` : "", busy ? `${busy} lädt noch` : "", users.map(esc).join(", ")].filter(Boolean).join(" · ");
    };
    const grp = (key, head, rows, inner, cls = "") => `<details class="offgrp ${cls}" data-k="${esc(key)}" ${opened.has(key) ? "open" : ""}><summary>${head}<div class="offsum"><div class="offmeta">${sum(rows)}</div></div></summary><div class="offin">${inner}</div></details>`;
    const content = d => {
      const films = d.items.filter(r => r.type !== "episode" && !r.unassigned), lost = d.items.filter(r => r.unassigned), shows = new Map();
      d.items.filter(r => r.type === "episode").forEach(r => { const k = r.show_id || r.show_title || "?"; if (!shows.has(k)) shows.set(k, []); shows.get(k).push(r); });
      const showHtml = [...shows.entries()].map(([sid, rows]) => {
        const seasons = new Map(), name = rows[0].show_title || "Serie", base = `${d.device_id}:show:${sid}`;
        rows.forEach(r => { const s = r.season_number || 0; if (!seasons.has(s)) seasons.set(s, []); seasons.get(s).push(r); });
        const sl = [...seasons.keys()].sort((a, b) => a - b), sName = s => s ? `Staffel ${s}` : "Specials";
        const poster = rows[0].show_id ? `<img class="offposter" src="/api/items/${rows[0].show_id}/image/poster" alt="" loading="lazy" onerror="this.remove()">` : "";
        const head = sub => `${poster}<div class="offname"><b>${esc(name)}</b><div class="hint">${sub}</div></div>`;
        if (sl.length === 1) return grp(base, head(`${sName(sl[0])} · ${eps(rows)}`), rows, table(rows, true));
        return grp(base, head(`${sl.length} Staffeln · ${eps(rows)}`), rows, sl.map(s => grp(`${base}:${s}`,
          `<div class="offname"><b>${sName(s)}</b><div class="hint">${eps(seasons.get(s))}</div></div>`, seasons.get(s), table(seasons.get(s), true), "offseason")).join(""));
      }).join("");
      // nach einem Neuaufbau der Datenbank: Downloads, deren Nummer zu keinem Titel mehr sicher passt - mit dem Titel vom Gerät
      const lostHtml = lost.length ? grp(`${d.device_id}:lost`, `<div class="offname"><b>Nicht mehr zugeordnet</b><div class="hint">${lost.length} Download${lost.length === 1 ? "" : "s"} · Titel wie auf dem Gerät</div></div>`, lost,
        `<p class="hint">Diese Downloads stammen aus einer früheren Datenbank (z. B. nach einem Neuaufbau). Ihre Nummer gehört hier zu keinem oder einem anderen Titel, darum steht hier der Titel, den das Gerät kennt. In der App lassen sie sich unter Downloads › „Alte Downloads entfernen“ löschen.</p>
        <div class="tblwrap"><table class="tvtable dltable"><tr><th>Titel auf dem Gerät</th><th>Qualität</th><th>Größe</th><th>Status</th></tr>
        ${lost.map(r => `<tr><td>${esc(r.title)} <span class="hint">· nicht mehr zugeordnet</span></td><td>${r.quality ? esc(r.quality) + "p" : ""}</td><td>${r.size ? gb(r.size) : ""}</td><td>${stLabel(r)}</td></tr>`).join("")}</table></div>`, "offseason") : "";
      return showHtml + (films.length ? (shows.size ? `<h4 class="dlfilms">Filme</h4>` : "") + table(films, false) : "") + lostHtml;
    };
    const render = async () => {
      const {devices, shared} = await api("/offline/admin");
      el.innerHTML = `<label class="frow-check" style="margin:0 0 1em"><input type="checkbox" id="dlshared" ${shared ? "checked" : ""}> Downloads für alle Profile eines Geräts sichtbar</label>
      <p class="hint" style="margin-top:-.6em">Aus (Standard): Jedes Profil sieht nur die Filme und Folgen, die es selbst heruntergeladen hat. Lädt ein zweites Profil denselben Titel, wird die Datei nicht doppelt gespeichert; gelöscht wird sie erst, wenn kein Profil sie mehr hat. Ein: Alle Profile sehen alle Downloads des Geräts.</p>
      <p class="hint">Was die Laterna-App auf Handys und Tablets offline gespeichert hat. Die App meldet ihren Stand beim Start, beim Zurückkehren in die App, nach jedem fertigen oder gelöschten Download und wenn sie wieder online ist; auf dem Gerät gelöschte Downloads verschwinden dann hier. In Klammern steht der Name, den das Gerät unter „Alle Geräte“ bekommen hat (✎).</p>
      ${devices.map(d => {
        const key = "dev:" + d.device_id;
        return `<details class="offgrp dlbox" data-k="${esc(key)}" ${opened.has(key) ? "open" : ""}><summary><div class="offname"><b>${esc(d.device_name || "Unbekanntes Gerät")}</b>${d.label ? ` <span class="dllabel">(${esc(d.label)})</span>` : ""}<button class="linkbtn" data-dlren="${esc(d.device_id)}" data-cur="${esc(d.own_label || "")}" title="Eigenen Namen für dieses Gerät vergeben">✎</button></div>
          <div class="offsum"><div class="offmeta">${d.items.length} Titel · ${gb(d.total_size)} · zuletzt ${fmtAgo(d.last_seen)} · angemeldet: ${esc(d.user_name || "?")}${d.app_version ? " · App " + esc(d.app_version) : ""}</div></div>
          <button data-forget="${esc(d.device_id)}" title="Gerät aus der Liste entfernen (meldet sich bei der nächsten Synchronisierung wieder)">Entfernen</button></summary>
          <div class="offin">${d.items.length ? content(d) : `<p class="hint">Keine Downloads auf diesem Gerät.</p>`}</div></details>`;
      }).join("") || `<p class="hint">Noch keine Geräte gemeldet. Die Handy-/Tablet-App ab Version 1.0.51 meldet (Besitzer pro Profil ab 1.0.57) ihre Downloads.</p>`}`;
      el.querySelector("#dlshared").onchange = async e => { await api("/offline/settings", {method: "PUT", body: {shared: e.target.checked}}); toast(e.target.checked ? "Downloads für alle Profile sichtbar" : "Jedes Profil sieht nur seine Downloads"); };
      el.querySelectorAll("[data-dlren]").forEach(b => b.onclick = async e => {
        e.preventDefault();  // der Knopf sitzt in der Klappzeile: nicht auf-/zuklappen
        const v = await uiPrompt("Name für dieses Gerät (leer = automatischer Name):", b.dataset.cur);
        if (v === null) return;
        try { await api(`/offline/admin/${encodeURIComponent(b.dataset.dlren)}/label`, {method: "PUT", body: {label: v}}); toast(v.trim() ? "Name gespeichert" : "Automatischer Name"); } catch (err) { toast(err.message); }
        render();
      });
      el.querySelectorAll("[data-forget]").forEach(b => b.onclick = async e => { e.preventDefault(); if (!await uiConfirm("Gerät aus der Liste entfernen?")) return; await api("/offline/admin/" + encodeURIComponent(b.dataset.forget), {method: "DELETE"}); render(); });
    };
    el.addEventListener("toggle", e => {
      const d = e.target; if (!d.matches || !d.matches("details.offgrp")) return;
      d.open ? opened.add(d.dataset.k) : opened.delete(d.dataset.k); keepOpen();
    }, true);
    await render();
    timers.push(setInterval(() => render().catch(() => {}), 30000));
  };

  // Profile picture: ready-made pictures (work everywhere, also chosen on the TV) or an own upload
  async function avatarPicker(u, mine, done) {
    const base = mine ? "/me/avatar" : `/home/managed/${u.id}/avatar`;
    const groups = await api("/avatars/presets" + (mine ? "" : `?for_id=${u.id}`)).catch(() => []);
    const m = modal(`<h2>Profilbild für ${esc(u.display_name)}</h2>
      <div class="avgroups">${groups.map(g => `<h3 class="avgh">${esc(g.group)}</h3><div class="avrow">${g.items.map(p => `<div class="avcellw"><button class="avpick" data-preset="${esc(p.id)}" title="${esc(p.label ? p.label + (p.name ? " (" + p.name + ")" : "") : "")}"><img src="${esc(p.url)}" alt="" loading="lazy">${p.label ? `<span>${esc(p.label)}</span>` : ""}</button>${p.id.startsWith("upload:") ? `<button class="danger libdel" data-delup="${esc(p.id.slice(7))}" title="Foto löschen">✕</button>` : ""}</div>`).join("")}</div>`).join("")}</div>
      <h3 style="margin:1.2em 0 .4em">Eigenes Bild hochladen</h3><p class="hint" style="margin-top:0">JPG, PNG oder WebP, wird quadratisch zugeschnitten. Am Fernseher erscheint es genauso.</p>
      <div class="row"><input type="file" id="avf" accept="image/*"><button class="primary" id="avok">Hochladen</button></div>
      <div class="row" style="margin-top:1.2em;justify-content:flex-end">${u.avatar_url ? '<button class="danger" id="avrm">Bild entfernen</button>' : ""}<button id="avx">Schließen</button></div>`, "avmodal");
    const finish = () => { m.remove(); done(); };
    m.querySelectorAll("[data-delup]").forEach(b => b.onclick = async () => {
      if (!await uiConfirm("Dieses Foto endgültig löschen?")) return;
      try { await api(`${mine ? "/me/avatar" : `/home/managed/${u.id}/avatar`}/uploads/${b.dataset.delup}.jpg`, {method: "DELETE"}); b.parentElement.remove(); } catch (e) { await uiAlert(e.message); }
    });
    $("#avx", m).onclick = () => m.remove();
    m.querySelectorAll("[data-preset]").forEach(b => b.onclick = async () => { b.disabled = true; try { await api(base + "/preset", {method: "POST", body: {preset: b.dataset.preset}}); finish(); } catch (e) { b.disabled = false; await uiAlert(e.message); } });
    $("#avok", m).onclick = async () => {
      const f = $("#avf", m).files[0]; if (!f) return await uiAlert("Bitte ein Bild auswählen");
      const fd = new FormData(); fd.append("file", f);
      const r = await fetch("/api" + base, {method: "POST", body: fd});
      if (!r.ok) return await uiAlert((await r.json().catch(() => ({}))).detail || "Upload fehlgeschlagen");
      finish();
    };
    const rm = $("#avrm", m); if (rm) rm.onclick = async () => { await api(base, {method: "DELETE"}); finish(); };
  }

  SECTIONS.home = async el => {
    const own = LATERNA.user.household_owner || (!admin() && LATERNA.user.household_admin && !LATERNA.user.in_home);  // runs / co-runs a household outside Laterna Home
    if (!own && !LATERNA.user.in_home && !admin()) { el.innerHTML = `<p>Du bist kein Mitglied von Laterna Home. Der Administrator kann dich unter Einstellungen › Benutzer aufnehmen.</p>`; return; }
    const [users, mine] = await Promise.all([api("/home/users"), api("/households/mine").catch(() => null)]), canCreate = admin() || own, libs = canCreate ? await api(admin() ? "/libraries?all=1" : "/libraries") : [];
    const guest = users.find(u => u.is_guest), canOrder = admin() || own;  // who runs the household decides the order (also "Wer schaut?" and TV)
    const intro = own
      ? `<p>Dein eigener Haushalt: Lege Profile an, zum Beispiel für deine Kinder. Nur du siehst diese Profile und kannst zu ihnen wechseln, auch am Fernseher bei „Wer schaut?“. Mediatheken, Altersfreigabe und PIN bestimmst du selbst. Ein Profil bekommt nie mehr als dein eigenes Konto.</p>`
      : `<p>Laterna Home erlaubt das schnelle Umschalten zwischen den Benutzern deines Haushalts. Erstelle „verwaltete Benutzer“ für Kinder oder Mitbewohner: Sie brauchen weder E-Mail noch Passwort, optional schützt eine 4-stellige PIN. Zugriffsberechtigungen kannst du pro Benutzer festlegen.</p>`;
    el.innerHTML = `${intro}
      <div class="homebox"><div class="homehead"><b>${mine ? `${own ? "👤" : "🏠"} ${esc(mine.name)}` : own ? "Mein Haushalt" : "Mein Laterna Home"}${mine && mine.can_rename ? ` <button class="iconbtn" id="hhren" title="Haushalt umbenennen">${ICON.pencil}</button>` : ""}</b>${canCreate ? `<span><button id="addmanaged">${own ? "Profil erstellen" : "Verwalteten (Mit)benutzer erstellen"}</button>${admin() ? ` <button id="guest">${guest ? "Gast deaktivieren" : "Gast aktivieren"}</button>` : ""}</span>` : ""}</div>
      ${users.map((u, i) => `<div class="homeuser"${canOrder ? ` draggable="true" data-hu="${u.id}" title="Ziehen zum Verschieben"` : ""}>${u.can_manage || u.id === LATERNA.user.id ? `<button class="avwrap" data-av="${u.id}" title="Profilbild ändern">${avatarHtml({name: u.display_name, avatar_url: u.avatar_url}, "big")}<i class="avedit">✎</i></button>` : avatarHtml({name: u.display_name, avatar_url: u.avatar_url}, "big")}<b>${esc(u.display_name)}</b>
        <span class="muted">${u.is_admin ? "👑 Laterna Home Admin" : u.is_guest ? "Gast" : u.is_managed ? (own ? "Profil" : "Verwalteter Benutzer") : own ? "👑 Du" : "Mitglied"}</span>
        <span>${u.has_pin ? "<span class='ok'>🔒 PIN erforderlich</span>" : "<span class='muted'>ohne PIN</span>"}${ageLabel(u) ? `<br><span class="hint">🔞 ${esc(ageLabel(u))}</span>` : ""}</span>
        <span class="hact">${canOrder && users.length > 1 ? `<span class="libmove"><button data-hup="${u.id}" title="Nach oben" ${i === 0 ? "disabled" : ""}>▲</button><button data-hdown="${u.id}" title="Nach unten" ${i === users.length - 1 ? "disabled" : ""}>▼</button></span>` : ""}${u.can_manage ? `<button data-acc="${u.id}">Bearbeiten</button> <button data-pin="${u.id}">PIN</button> <button class="danger" data-del="${u.id}" title="Profil löschen">✕</button>` : ""}</span></div>`).join("")}</div>
      ${own ? `<p class="hint">Tipp: Gib deinem eigenen Konto eine PIN (Mein Konto › Profil &amp; Sicherheit), damit Kinder nicht ohne weiteres zu dir zurückwechseln.</p>` : ""}
      <p class="hint">Wechseln: Avatar oben rechts › „Benutzer wechseln“. Mit Laterna Web › Allgemein › „Automatisch anmelden“ aus fragt Laterna beim Start, wer schaut.</p>
      ${admin() ? `<div class="homebox" style="margin-top:1.5em"><div class="homehead"><b>Bilder für alle</b><span><label class="btnlike"><input type="file" id="libup" accept="image/*" multiple hidden>Bilder hinzufügen</label></span></div>
        <p class="hint" style="padding:0 1.2em">Diese Bilder können alle Benutzer und Profile als Profilbild wählen (Reihe „Von Laterna bereitgestellt“), auch am Fernseher. Lade nur Bilder hoch, an denen du die Rechte hast, zum Beispiel eigene Fotos oder Zeichnungen.</p>
        <div class="avrow" id="libgrid" style="padding:0 1.2em 1em"></div></div>` : ""}`;
    if (canOrder) {
      const saveOrder = async ids => {
        if (ids.join() === users.map(u => u.id).join()) return;
        try { await api("/home/order", {method: "PUT", body: {ids}}); toast("Reihenfolge gespeichert"); } catch (e) { await uiAlert(e.message); }
        SECTIONS.home(el);
      };
      const move = (id, d) => {
        const ids = users.map(u => u.id), i = ids.indexOf(id), j = i + d;
        if (i < 0 || j < 0 || j >= ids.length) return;
        [ids[i], ids[j]] = [ids[j], ids[i]]; saveOrder(ids);
      };
      el.querySelectorAll("[data-hup]").forEach(b => b.onclick = () => move(+b.dataset.hup, -1));
      el.querySelectorAll("[data-hdown]").forEach(b => b.onclick = () => move(+b.dataset.hdown, 1));
      // drag & drop (mouse): the row follows the pointer, the new order is saved on drop
      const box = $(".homebox", el); let dragged = null;
      box.querySelectorAll(".homeuser").forEach(row => {
        row.addEventListener("dragstart", e => {
          if (e.target.closest && e.target.closest("button")) { e.preventDefault(); return; }
          dragged = row; row.classList.add("dragging"); e.dataTransfer.effectAllowed = "move";
          try { e.dataTransfer.setData("text/plain", row.dataset.hu); } catch {}
        });
        row.addEventListener("dragend", () => { row.classList.remove("dragging"); if (dragged) { dragged = null; saveOrder([...box.querySelectorAll(".homeuser")].map(x => +x.dataset.hu)); } });
      });
      box.addEventListener("dragover", e => {
        if (!dragged) return;
        e.preventDefault(); e.dataTransfer.dropEffect = "move";
        const over = e.target.closest && e.target.closest(".homeuser");
        if (!over || over === dragged) return;
        const r = over.getBoundingClientRect();
        box.insertBefore(dragged, e.clientY < r.top + r.height / 2 ? over : over.nextSibling);
      });
      box.addEventListener("drop", e => { if (dragged) e.preventDefault(); });
    }
    el.querySelectorAll("[data-av]").forEach(b => b.onclick = () => {
      const u = users.find(x => x.id === +b.dataset.av), mine = u.id === LATERNA.user.id;
      avatarPicker(u, mine, () => mine ? location.reload() : SECTIONS.home(el));
    });
    if (admin()) {
      const libRender = async () => {
        const groups = await api("/avatars/presets").catch(() => []), lib = (groups.find(g => g.group === "Von Laterna bereitgestellt") || {items: []}).items;
        $("#libgrid", el).innerHTML = lib.map(p => `<div class="avpick" style="position:relative"><img src="${esc(p.url)}" alt=""><button class="danger libdel" data-lib="${esc(p.id.split(":")[1])}" title="Entfernen">✕</button></div>`).join("") || `<span class="muted">Noch keine eigenen Bilder.</span>`;
        el.querySelectorAll("[data-lib]").forEach(b => b.onclick = async () => { if (!await uiConfirm("Bild für alle entfernen? (Wer es schon als Profilbild hat, behält es.)")) return; await api(`/avatars/library/${b.dataset.lib}`, {method: "DELETE"}); libRender(); });
      };
      libRender();
      $("#libup", el).onchange = async e => {
        for (const f of e.target.files) {
          const fd = new FormData(); fd.append("file", f);
          const r = await fetch("/api/avatars/library", {method: "POST", body: fd});
          if (!r.ok) await uiAlert(f.name + ": " + ((await r.json().catch(() => ({}))).detail || "Upload fehlgeschlagen"));
        }
        e.target.value = ""; libRender(); toast("Bilder hinzugefügt");
      };
    }
    if (!canCreate) return;
    const fromSwitch = new URLSearchParams(location.search).get("add") === "profile";  // came from "Wer schaut gerade?" › Profil hinzufügen: go back there afterwards
    if (fromSwitch) { history.replaceState(null, "", "/settings#home"); setTimeout(() => $("#addmanaged", el).click(), 50); }
    $("#addmanaged", el).onclick = () => {
      const m = modal(`<h2>${own ? "Profil erstellen" : "Verwalteten Benutzer erstellen"}</h2><div class="settings"><label>Name</label><input id="mn" style="width:100%"><label>PIN (optional, 4 Ziffern)</label><input id="mp" inputmode="numeric" maxlength="4">
        <label>Mediatheken</label>${libs.map(l => `<label style="color:inherit"><input type="checkbox" class="ml" value="${l.id}" checked style="min-width:0;width:auto"> ${esc(l.name)}</label>`).join("")}
        ${ageFields()}<p class="hint">Nach „Erstellen“ wählst du gleich ein Profilbild.</p></div>
        <div class="row" style="margin-top:1em"><button class="primary" id="mok">Erstellen</button><button id="mx">Abbrechen</button></div>`);
      $("#mx", m).onclick = () => { m.remove(); if (fromSwitch) location.href = "/switch"; };
      // "Weiter" on the phone keyboard creates the profile right away (a tap on the button would first just close the keyboard)
      for (const id of ["#mn", "#mp"]) $(id, m).onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); e.target.blur(); $("#mok", m).click(); } };
      $("#mok", m).onclick = async () => {
        const all = [...m.querySelectorAll(".ml")], chosen = all.filter(c => c.checked).map(c => +c.value), name = $("#mn", m).value.trim();
        try {
          const r = await api("/home/managed", {method: "POST", body: {name, pin: $("#mp", m).value, allowed_libraries: chosen.length === all.length ? null : chosen, ...ageValue(m)}});
          m.remove();
          avatarPicker({id: r.id, display_name: name, avatar_url: null}, false, () => { if (fromSwitch) location.href = "/switch"; else SECTIONS.home(el); });  // picture right away, like on the TV
        } catch (e) { await uiAlert(e.message); }
      };
    };
    if (admin()) $("#guest", el).onclick = async () => { await api(`/home/guest?enable=${!guest}`, {method: "POST"}); SECTIONS.home(el); };
    if ($("#hhren", el)) $("#hhren", el).onclick = () => renameHousehold(mine.key, mine.name, () => SECTIONS.home(el));
    el.querySelectorAll("[data-pin]").forEach(b => b.onclick = async () => { const p = await uiPrompt("Neue PIN (4 Ziffern, leer = entfernen):"); if (p === null) return;
      try { await api(`/home/managed/${b.dataset.pin}`, {method: "PUT", body: {pin: p}}); SECTIONS.home(el); } catch (e) { await uiAlert(e.message); } });
    el.querySelectorAll("[data-acc]").forEach(b => b.onclick = () => profileDialog(users.find(u => u.id === +b.dataset.acc), libs, () => SECTIONS.home(el)));
    el.querySelectorAll("[data-del]").forEach(b => b.onclick = async () => { if (await uiConfirm("Profil entfernen?")) { await api(`/home/managed/${b.dataset.del}`, {method: "DELETE"}); SECTIONS.home(el); } });
  };

  // Mediatheken and age rating of a profile, for whoever runs the household (admin or account owner)
  function profileDialog(u, libs, done) {
    const allowed = u.allowed_libraries;
    const m = modal(`<h2>${esc(u.display_name)} bearbeiten</h2><div class="settings"><label>Name</label><input id="pn" value="${esc(u.display_name)}" maxlength="40" style="width:100%">
      <label>Mediatheken</label>${libs.map(l => `<label style="color:inherit;display:flex;gap:.5em;align-items:center">
      <input type="checkbox" class="al" value="${l.id}" ${!allowed || allowed.includes(l.id) ? "checked" : ""} style="min-width:0;width:auto"> ${libIcon(l.type)} ${esc(l.name)}</label>`).join("")}
      ${ageFields(u)}</div>
      <div class="row" style="margin-top:1em"><button class="primary" id="aok">Speichern</button><button id="ax">Abbrechen</button></div>`);
    $("#ax", m).onclick = () => m.remove();
    $("#aok", m).onclick = async () => {
      const all = [...m.querySelectorAll(".al")], chosen = all.filter(c => c.checked).map(c => +c.value);
      const body = {name: $("#pn", m).value, all_libraries: chosen.length === all.length, allowed_libraries: chosen, ...ageValue(m)};
      try { await api(`/home/managed/${u.id}`, {method: "PUT", body}); m.remove(); done && done(); } catch (e) { await uiAlert(e.message); }
    };
  }

  async function libraryUsersDialog(libId, libName, done) {
    const users = await api("/users/access");
    const sees = u => !u.allowed_libraries || u.allowed_libraries.includes(libId);
    const m = modal(`<h2>„${esc(libName)}“ — sichtbar für</h2><div class="settings">
      <label style="color:inherit;display:flex;gap:.5em;align-items:center;font-weight:600"><input type="checkbox" id="uall" style="min-width:0;width:auto"> Alle Benutzer</label>
      <div style="margin-top:.6em;display:flex;flex-direction:column;gap:.35em">${users.map(u => `<label style="color:inherit;display:flex;gap:.5em;align-items:center"><input type="checkbox" class="uvis" value="${u.id}" ${sees(u) ? "checked" : ""} style="min-width:0;width:auto"> ${esc(u.display_name)}${u.is_managed ? " (Profil)" : ""}${u.is_admin ? " (Administrator)" : ""}${u.id === LATERNA.user?.id ? " – du" : ""}</label>`).join("") || "<p class='hint'>Keine weiteren Benutzer vorhanden.</p>"}</div>
      <p class="hint">Auch Administratoren können sich hier ausnehmen: die Mediathek verschwindet dann aus ihrer Startseite, Suche und den Apps. In den Einstellungen bleibt sie zum Verwalten sichtbar.</p></div>
      <div class="row" style="margin-top:1em"><button class="primary" id="uok">Speichern</button><button id="ux">Abbrechen</button></div>`);
    const boxes = () => [...m.querySelectorAll(".uvis")];
    const all = $("#uall", m);
    const sync = () => { all.checked = boxes().length > 0 && boxes().every(b => b.checked); };
    sync();
    all.onclick = () => boxes().forEach(b => b.checked = all.checked);
    boxes().forEach(b => b.onchange = sync);
    $("#ux", m).onclick = () => m.remove();
    $("#uok", m).onclick = async () => {
      const chosen = boxes().filter(b => b.checked).map(b => +b.value);
      const body = {user_ids: chosen.length === boxes().length ? null : chosen};
      try { await api(`/libraries/${libId}/users`, {method: "PUT", body}); m.remove(); done && done(); } catch (e) { await uiAlert(e.message); }
    };
  }

  async function accessDialog(userId, done) {
    const [users, libs] = await Promise.all([api("/users/access"), api("/libraries?all=1")]);
    const u = users.find(x => x.id === userId);
    const allowed = u.allowed_libraries;
    const m = modal(`<h2>Zugriff für ${esc(u.display_name)}</h2><div class="settings"><label>Mediatheken</label>${libs.map(l => `<label style="color:inherit;display:flex;gap:.5em;align-items:center">
      <input type="checkbox" class="al" value="${l.id}" ${!allowed || allowed.includes(l.id) ? "checked" : ""} style="min-width:0;width:auto"> ${libIcon(l.type)} ${esc(l.name)}</label>`).join("")}
      ${u.is_admin ? `<p class="hint">Ausgeblendete Mediatheken sieht ${u.id === LATERNA.user.id ? "du" : "dieser Admin"} nirgends (Seitenleiste, Startseite, Suche, TV). Für Admins gibt es keine Altersgrenze.</p>` : ageFields(u)}
      <label style="margin-top:1em">Abspielverlauf teilen</label><select id="ahv" style="width:100%"><option value="private" ${u.history_visibility !== "users" ? "selected" : ""}>Privat – nur der Benutzer selbst (und du als Admin)</option><option value="users" ${u.history_visibility === "users" ? "selected" : ""}>Für die anderen im Haushalt sichtbar („Gesehen von …“, Bewertungen, Aktivität)</option></select>
      <p class="hint" style="margin-top:.3em">Das ist dieselbe Einstellung, die der Benutzer unter Mein Konto bzw. Datenschutz selbst wählen kann.</p>
      ${u.is_owner ? "" : `<label style="color:inherit;margin-top:1em;display:flex;gap:.5em;align-items:flex-start"><input type="checkbox" id="adisc" ${u.can_discover !== false ? "checked" : ""} style="min-width:0;width:auto;margin-top:.25em"> <span>Darf Filme, Serien und Musik über Seerr/Radarr/Sonarr/Lidarr suchen und anfragen<span class="hint" style="display:block">Ohne Haken fehlt „Nicht in Laterna – anfordern“ in der Suche. Angefragtes gibt immer der Hauptadmin frei.</span></span></label>`}
      ${!u.is_managed && admin() ? `${u.id === LATERNA.user.id ? "" : `<label style="color:inherit;margin-top:1em;display:block"><input type="checkbox" id="ah" ${u.home ? "checked" : ""} style="min-width:0;width:auto"> Mitglied von Laterna Home (Benutzerwechsel ohne Passwort)</label>`}
      <label style="color:inherit;margin-top:1em;display:block">Darf Dateien hochladen in</label>
      <select id="aup" style="width:100%"><option value="">— kein Upload —</option>${libs.map(l => `<option value="${l.id}" ${u.upload_library_id === l.id ? "selected" : ""}>${esc(l.name)}</option>`).join("")}</select>` : ""}</div>
      <div class="row" style="margin-top:1em"><button class="primary" id="aok">Speichern</button><button id="ax">Abbrechen</button></div>`);
    $("#ax", m).onclick = () => m.remove();
    $("#aok", m).onclick = async () => {
      const all = [...m.querySelectorAll(".al")], chosen = all.filter(c => c.checked).map(c => +c.value);
      const body = {allowed_libraries: chosen.length === all.length ? null : chosen, ...(u.is_admin ? {} : ageValue(m)), history_visibility: $("#ahv", m).value}; const h = $("#ah", m); if (h) body.home = h.checked; const dc = $("#adisc", m); if (dc) body.discover = dc.checked; const up = $("#aup", m); if (up) body.upload_library_id = up.value ? +up.value : null;
      try { await api(`/users/${userId}/access`, {method: "PUT", body}); m.remove(); done && done(); } catch (e) { await uiAlert(e.message); }
    };
  }

  // Admin: every account's profile picture and saved photos, to clean up
  SECTIONS.profilbilder = async el => {
    const list = await api("/admin/avatars");
    const total = list.reduce((n, u) => n + u.current_size + u.uploads.reduce((m, p) => m + p.size, 0), 0);
    const groups = {};
    list.forEach(u => (groups[u.household] = groups[u.household] || []).push(u));
    el.innerHTML = `<p class="hint">Alle Profilbilder und gespeicherten Fotos der Benutzer und Profile. Zusammen ${fmtBytes(total) || "0 B"}. Gelöschte Fotos sind endgültig weg; das aktuelle Bild zu löschen setzt den Anfangsbuchstaben zurück.</p>
      ${Object.entries(groups).sort(([a], [b]) => (b === "Laterna Home") - (a === "Laterna Home") || a.localeCompare(b)).map(([hh, us]) => `<h3>${esc(hh)}</h3><div class="homebox">${us.map(u => `
        <div class="pbrow"><div class="pbname"><b>${esc(u.name)}</b><br><span class="hint">${u.is_managed ? "Profil" : "Konto"}</span><br><button class="pbset" data-setav="${u.id}" title="Profilbild auswählen oder hochladen">${u.current ? "Bild ändern" : "Bild geben"}</button></div>
          <div class="avcellw">${u.current ? `<img class="pbcur" src="${esc(u.current)}" alt="" title="Aktuelles Bild"><button class="danger libdel" data-delcur="${u.id}" title="Aktuelles Bild entfernen">✕</button>` : `<span class="muted">kein Bild</span>`}</div>
          <div class="avrow">${u.uploads.map(p => `<div class="avcellw"><img class="pbup" src="${esc(p.url)}" alt="" loading="lazy" title="${fmtBytes(p.size)}"><button class="danger libdel" data-delup="${u.id}/${esc(p.name)}" title="Foto löschen">✕</button></div>`).join("") || `<span class="muted">keine gespeicherten Fotos</span>`}</div></div>`).join("")}</div>`).join("")}`;
    el.querySelectorAll("[data-delup]").forEach(b => b.onclick = async () => { if (!await uiConfirm("Foto endgültig löschen?")) return; const [uid, name] = b.dataset.delup.split("/"); await api(`/admin/avatars/${uid}/uploads/${name}`, {method: "DELETE"}); SECTIONS.profilbilder(el); });
    el.querySelectorAll("[data-setav]").forEach(b => b.onclick = () => { const u = list.find(x => x.id === +b.dataset.setav);
      avatarPicker({id: u.id, display_name: u.name, avatar_url: u.current}, u.id === LATERNA.user.id, () => SECTIONS.profilbilder(el)); });
    el.querySelectorAll("[data-delcur]").forEach(b => b.onclick = async () => { if (!await uiConfirm("Aktuelles Profilbild entfernen?")) return; await api(`/admin/avatars/${b.dataset.delcur}/current`, {method: "DELETE"}); SECTIONS.profilbilder(el); });
  };

  // language of the audio tracks: same layout as "Intro & Abspann" (search, status, sums, folded sections)
  SECTIONS.spracherkannt = async el => {
    el.innerHTML = `<p class="hint">Laterna hört die Tonspuren ab und vergleicht sie mit der Sprachangabe der Datei. Daraus werden Flaggen, Spurnamen und die automatische Sprachwahl auf allen Geräten. Neue Dateien prüft Laterna nach dem Scan, die vorhandene Sammlung nach und nach im Wartungsfenster oder sofort mit „Jetzt prüfen“. Die Dateien selbst bleiben unverändert, außer du wählst bei einer falsch beschrifteten Spur „In der Datei korrigieren“.</p>
      <div id="ldbody"></div>`;
    const body = $("#ldbody", el), LIMIT = 200;
    const pct = (n, of) => of ? Math.round(n / of * 100) + " %" : "–";
    const opened = {now: false, wrong: false, fixed: false, unclear: false, open: false, done: false}, all = {};  // closed until the user opens one (kept while the page refreshes)
    const eps = new Map();  // shows opened under "Nicht erkannt": id -> {n, rows}
    let d = null, q = "", timer = 0, infoOpen = false;
    const many = (n, one, more) => `${n} ${n === 1 ? one : more}`;
    const lname = c => LANG_NAMES[lang2(c)] || String(c || "").toUpperCase();
    const chip = (c, n) => { const l = lang2(c); return `<span class="langchip">${l ? flagSvg(l) : ""}<span>${esc(lname(c))}</span>${n > 1 ? `<span class="cnt">${n}×</span>` : ""}</span>`; };
    const chips = o => Object.entries(o).sort((a, b) => b[1] - a[1]).map(([c, n]) => c ? chip(c, n) : `<span class="langchip"><span>ohne Angabe</span>${n > 1 ? `<span class="cnt">${n}×</span>` : ""}</span>`).join("");
    const date = t => t ? new Date(t * 1000).toLocaleDateString("de-AT") : "";
    const title = g => `<a href="/item/${g.id}">${esc(g.title)}</a>${g.year ? ` <span class="hint">(${g.year})</span>` : ""}`;
    const again = (id, g) => `<button class="sgre" data-id="${id}"${g && g.blocked ? ` disabled title="Die Freigabe „${esc(g.blocked)}“ ist nicht verbunden – zuerst beheben"` : g && g.asked ? ' disabled title="Ist schon vorgemerkt und kommt als Nächstes dran"' : ' title="Alle Dateien dieses Titels noch einmal anhören (bisherige Ergebnisse werden ersetzt)"'}>${g && g.asked ? "Vorgemerkt" : "Neu prüfen"}</button>`;
    const reasons = w => Object.entries(w).sort((a, b) => b[1] - a[1]).map(([k, n]) => `<div>${n > 1 ? `${n}× ` : ""}${esc(k)}</div>`).join("");
    const epName = r => r.type === "episode" ? `S${r.season_number} E${epNum(r)} · ${esc(r.title)}` : esc(r.title);
    const table = (k, head, list, row, none) => !list.length ? `<p class="hint">${q ? "Kein Titel mit diesem Namen." : none}</p>`
      : `<div class="tblwrap"><table class="ldtbl"><tr>${head.map(h => `<th>${h}</th>`).join("")}<th></th></tr>${(all[k] ? list : list.slice(0, LIMIT)).map(row).join("")}</table></div>
        ${!all[k] && list.length > LIMIT ? `<p><button data-all="${k}">Alle ${list.length} anzeigen</button></p>` : ""}`;
    const epRows = g => { const x = eps.get(g.id); return !x ? "" : `<tr class="lddet"><td colspan="6">${!x.rows ? `<span class="hint">Lädt …</span>` : `<table class="ldtbl"><tr><th>Folge</th><th>Spur</th><th>Angabe in der Datei</th><th>Grund</th></tr>
      ${x.rows.map(r => `<tr><td><a href="/item/${r.item_id}">${epName(r)}</a></td><td>${r.kind === "audio" ? "Tonspur" : "Untertitel"} ${r.track}</td><td>${r.tag ? `${chip(r.tag, 1)}<span class="hint">bleibt</span>` : `<span class="hint">keine</span>`}</td><td>${esc(r.why)}</td></tr>`).join("")}</table>`}</td></tr>`; };
    const openRow = g => `<tr><td>${title(g)}</td><td>${g.files}</td><td>${g.checked} <span class="hint">${pct(g.checked, g.checked + g.open)}</span></td><td><span class="warn">${g.open}</span></td><td class="hint">${date(g.at)}</td><td>${again(g.id, g)}</td></tr>`;
    const openHead = ["Titel", "Dateien", "Geprüfte Spuren", "Offen", "Zuletzt"];
    const draw = () => {
      const st = d.state, t = d.totals, hit = s => !q || s.toLowerCase().includes(q), of = t.checked + t.open;
      const active = st.running || st.paused || st.manual || (st.waiting && !st.held);
      const list = d.titles.filter(g => hit(g.title));
      const now = list.filter(g => st.running && g.id === st.key), rest = list.filter(g => !now.includes(g));
      const tagged = d.wrong.filter(r => hit(`${r.show_title || ""} ${r.title}`)), wrong = tagged.filter(r => r.state !== "fixed"), fixed = tagged.filter(r => r.state === "fixed"), unclear = list.filter(g => g.unclear);
      const open = rest.filter(g => g.open), fin = rest.filter(g => !g.open);
      const openAll = d.titles.filter(g => g.open), blocked = openAll.length && openAll.every(g => g.blocked);
      const openText = [t.open - t.open_subs ? many(t.open - t.open_subs, "Tonspur", "Tonspuren") : "", t.open_subs ? many(t.open_subs, "Untertitel", "Untertitel") : ""].filter(Boolean).join(" und ");
      // closed sections stay empty: some thousand rows need not be drawn every five seconds
      const sec = (k, label, n, extra, html) => { const on = opened[k] || (q && n); return `<details class="sgsec" data-k="${k}"${on ? " open" : ""}><summary><b>${label}</b> ${extra}</summary>${on ? html() : ""}</details>`; };
      const cnt = (n, more = "") => `<span class="hint">${many(n, "Titel", "Titel")}${more}</span>`;
      body.innerHTML = `${shareNote(d.titles.filter(g => g.blocked).map(g => g.blocked))}<div class="sgstat">${active
        ? `<p><b>${st.paused ? st.while_watching ? "⏸ Pause, solange ein Video umgerechnet wird" : "⏸ Pause, solange jemand schaut" : st.running ? "⏳ Prüfung läuft:" : "⏳ Prüfung startet …"}</b> ${st.running ? esc(st.title || "") : ""} <span class="hint">· ${t.checked} geprüft, ${t.open} offen · ${pct(t.checked, of)}${st.paused ? " · geht danach von selbst weiter" : st.running && st.watching ? " · gebremst, weil jemand schaut" : ""}</span></p><div class="hbt" style="max-width:420px"><i style="width:${of ? t.checked / of * 100 : 0}%"></i></div><p><button id="ldstop">Anhalten</button></p>`
        : t.open ? `<p>${openText} in ${many(t.open_titles, "Titel", "Titeln")} noch nicht geprüft (${st.held ? "angehalten, läuft" : "läuft"} ${st.held ? "spätestens wieder" : ""} zwischen ${d.night[0]} und ${d.night[1]} Uhr). <button id="ldrun"${blocked ? ' disabled title="Die offenen Dateien liegen auf einer Freigabe, die nicht verbunden ist"' : ""}>Jetzt prüfen</button></p>`
        : of ? `<p class="ok">✓ Alle Tonspuren sind geprüft.</p>` : `<p class="muted">Noch keine Filme oder Serien in den Mediatheken.</p>`}
        <label class="ldsw"><input type="checkbox" role="switch" id="ldwatch"${st.while_watching ? " checked" : ""}><span><b>Auch prüfen, während jemand schaut</b><br><span class="hint">${st.while_watching ? "Läuft dann gebremst weiter und pausiert nur, solange ein Video umgerechnet wird." : "Aus: Die Prüfung pausiert bei jeder Wiedergabe und geht etwa 2 Minuten danach weiter."}</span></span></label></div>
      ${!d.available ? `<p class="warn">Das Sprachmodell fehlt in diesem Image – nur Untertitel werden erkannt.</p>` : ""}
      ${of ? `<p><b>${t.checked}</b> von ${of} Spuren geprüft (${pct(t.checked, of)}) · falsch beschriftet <b>${t.wrong}</b> · nicht erkannt <b>${t.unclear}</b> · offen <b>${t.open}</b> <span class="hint">· ${t.titles} Titel</span></p>
      <details class="sginfo"${infoOpen ? " open" : ""}><summary>ℹ Wie urteilt Laterna?</summary><div class="sgcards">
        <section class="ok"><h4>Spur mit Sprachangabe</h4><ul><li>Nennen <b>2 Ausschnitte</b> dieselbe Sprache wie die Datei, stimmt die Angabe.</li><li>Als falsch gilt sie nur, wenn <b>fast alle von 15 Ausschnitten</b> klar eine andere Sprache nennen und ein zweites, größeres Modell das bestätigt.</li><li>Im Zweifel bleibt die Angabe der Datei.</li></ul></section>
        <section class=""><h4>Spur ohne Sprachangabe</h4><ul><li><b>Ton:</b> Laterna hört 5 Ausschnitte an, bei unklarem Ergebnis 15 und mit dem größeren Modell.</li><li><b>Untertitel:</b> Die Sprache wird am Text erkannt.</li><li>Geprüft werden nur Dateien, bei denen die Sprache ganz fehlt.</li><li>Sonarr und Radarr zeigen weiterhin „unbekannt“.</li></ul></section>
        <section class="warn"><h4>„Nicht erkannt“</h4><ul><li>Geprüft, aber ohne eindeutiges Ergebnis, zum Beispiel bei Musik oder kaum Sprache.</li><li>Wird die Datei ersetzt, prüft Laterna die neue.</li></ul></section>
        <section class="fix"><h4>„In der Datei korrigieren“</h4><ul><li>Schreibt die erkannte Sprache in die MKV-Datei, damit auch andere Programme sie richtig anzeigen.</li><li>Bild und Ton bleiben gleich.</li><li>„Rückgängig“ stellt die alte Angabe wieder her.</li></ul></section></div></details>
      ${sec("now", "Gerade geprüft", now.length, cnt(now.length), () => table("now", openHead, now, openRow, "Gerade läuft keine Prüfung – sie startet nach dem Scan für neue Dateien, im Wartungsfenster oder mit „Jetzt prüfen“."))}
      ${sec("wrong", "Falsch beschriftet", wrong.length, `<span class="hint">${many(wrong.length, "Tonspur", "Tonspuren")}</span>`, () => table("wrong", ["Titel", "Tonspur", "Angabe in der Datei", "Erkannt", "Sicherheit", ""], wrong, r => `<tr><td><a href="/item/${r.item_id}">${r.show_title ? `<b>${esc(r.show_title)}</b> ` : ""}${epName(r)}</a></td><td>${r.track}</td><td>${chip(r.tag, 1)}<span class="hint">${esc(r.tag)}</span></td><td>${chip(r.lang, 1)}<span class="hint">${esc(r.lang)}</span></td>
        <td title="${r.n} Ausschnitte angehört">${Math.round((r.p || 0) * 100)} %</td><td>${r.state === "keep" ? `<span class="hint">Angabe der Datei gilt</span> <button class="sgre2" data-lk="${r.id}" data-v="0">Doch ${esc(lname(r.lang))}</button>` : `<button class="sgre2" data-lk="${r.id}" data-v="1">Angabe der Datei behalten</button> <button class="sgre2" data-fix="${r.id}"${r.mkv ? ` title="${esc(lname(r.lang))} in die Datei schreiben, damit auch andere Programme es richtig anzeigen"` : ' disabled title="Das geht nur bei MKV-Dateien"'}>In der Datei korrigieren</button>`}</td><td>${r.state === "wrong" ? again(r.item_id) : ""}</td></tr>`, "Keine falsch beschrifteten Tonspuren gefunden."))}
      ${d.wrong.some(r => r.state === "fixed") ? sec("fixed", "In der Datei korrigiert", fixed.length, `<span class="hint">${many(fixed.length, "Tonspur", "Tonspuren")}</span>`, () => table("fixed", ["Titel", "Tonspur", "Vorher", "Jetzt in der Datei", "Sicherheit"], fixed, r => `<tr><td><a href="/item/${r.item_id}">${r.show_title ? `<b>${esc(r.show_title)}</b> ` : ""}${epName(r)}</a></td><td>${r.track}</td><td>${chip(r.tag, 1)}<span class="hint">${esc(r.tag)}</span></td><td>${chip(r.lang, 1)}<span class="hint">${esc(r.lang)}</span></td>
        <td title="${r.n} Ausschnitte angehört">${Math.round((r.p || 0) * 100)} %</td><td><button class="sgre2" data-fix="${r.id}" data-undo="1" title="Die alte Angabe wieder in die Datei schreiben">Rückgängig</button></td></tr>`, "")) : ""}
      ${sec("unclear", "Nicht erkannt", unclear.length, cnt(unclear.length, ` · ${many(unclear.reduce((n, g) => n + g.unclear, 0), "Spur", "Spuren")}`), () => table("unclear", ["Titel", "Spuren", "Angabe in der Datei", "Grund", "Zuletzt"], unclear, g => `<tr><td>${g.type === "show" ? `<button class="ldexp" data-exp="${g.id}" aria-expanded="${eps.has(g.id)}" title="Folgen ${eps.has(g.id) ? "ausblenden" : "anzeigen"}">${eps.has(g.id) ? "▾" : "▸"}</button> ` : ""}${title(g)}</td><td>${g.unclear}</td><td>${chips(g.tags)}</td><td>${reasons(g.why)}</td><td class="hint">${date(g.at)}</td><td>${again(g.id, g)}</td></tr>${epRows(g)}`, "Keine – bei allen geprüften Spuren war das Ergebnis eindeutig."))}
      ${sec("open", "Offen", open.length, cnt(open.length, open.length ? ` · ${many(open.reduce((n, g) => n + g.open, 0), "Spur", "Spuren")}` : ""), () => table("open", openHead, open, openRow, "Keine."))}
      ${sec("done", "Fertig geprüft", fin.length, cnt(fin.length), () => table("done", ["Titel", "Dateien", "Ton", "Untertitel", "Ohne Angabe", "Nicht erkannt", "Sicherheit", "Zuletzt"], fin, g => `<tr><td>${title(g)}</td><td>${g.files}</td><td>${chips(g.audio)}</td><td>${chips(g.subs)}</td><td title="Spuren ohne Sprachangabe in der Datei">${g.untagged || "–"}</td><td>${g.unclear || "–"}</td><td>${g.min_p != null ? `ab ${Math.round(g.min_p * 100)} %` : "–"}</td><td class="hint">${date(g.at)}</td><td>${again(g.id, g)}</td></tr>`, "Noch keine."))}` : ""}`;
      body.querySelectorAll("details.sgsec").forEach(x => x.ontoggle = () => { if (q || opened[x.dataset.k] === x.open) return; opened[x.dataset.k] = x.open; draw(); });
      const info = $(".sginfo", body); if (info) info.ontoggle = () => infoOpen = info.open;
    };
    const load = async () => {
      clearTimeout(timer);
      if (!el.isConnected) return;
      d = await api("/admin/langdetect");
      for (const [id, x] of eps) { const g = d.titles.find(y => y.id === id); if (!g || !g.unclear) eps.delete(id); else if (x.n !== g.unclear) fetchEps(id, g.unclear); }
      draw();
      const st = d.state;
      clearTimeout(timer);
      if (st.running || st.paused || st.manual || (st.waiting && !st.held)) timer = setTimeout(() => load().catch(() => { timer = setTimeout(load, 5000); }), 5000);
    };
    const fetchEps = async (id, n) => {
      eps.set(id, {n, rows: (eps.get(id) || {}).rows});
      try { const rows = await api(`/admin/langdetect/unclear/${id}`); if (eps.has(id)) eps.set(id, {n, rows}); } catch (e) { eps.delete(id); toast(e.message); }
      if (el.isConnected) draw();
    };
    const soon = () => { clearTimeout(timer); timer = setTimeout(load, 2500); };  // the background thread notices a click within two seconds
    body.onclick = async e => {
      const b = e.target.closest("button"); if (!b) return;
      const x = b.dataset;
      if (x.all) { all[x.all] = true; return draw(); }
      if (x.exp) { const id = +x.exp; if (eps.has(id)) { eps.delete(id); draw(); } else { const p = fetchEps(id, d.titles.find(g => g.id === id).unclear); draw(); await p; } return; }
      if (!b.id && !x.id && !x.lk && !x.fix) return;
      b.disabled = true;
      try {
        if (b.id === "ldrun") { await api("/admin/langdetect/run", {method: "POST"}); return load(); }
        if (b.id === "ldstop") { await api("/admin/langdetect/run", {method: "DELETE"}); b.textContent = "Hält an …"; return soon(); }
        if (x.id) { b.textContent = "Startet …"; await api(`/items/${x.id}/check-audio-language`, {method: "POST"}); return soon(); }
        if (x.fix) {
          const undo = !!x.undo, p = await api(`/admin/langdetect/fix/${x.fix}${undo ? "?undo=true" : ""}`), tags = v => `${lname(v.language)} (${v.language})`;
          const ok = await uiConfirm(`${undo ? "Alte Sprachangabe wiederherstellen?" : "Sprachangabe in der Datei korrigieren?"}\n\nTonspur ${p.track}: ${tags(p.now)} → ${tags(p.want)}${
            (p.now.name || "") !== (p.want.name || "") ? `\nName der Spur: „${p.now.name || ""}“ → „${p.want.name || ""}“` : ""}\n\nLaterna ändert dafür die Videodatei. Bild und Ton bleiben gleich.${undo ? "" : " Mit „Rückgängig“ stellst du die alte Angabe wieder her."}${
            p.links > 1 ? "\n\nAchtung: Die Datei ist auch an anderer Stelle verlinkt (Hardlink), zum Beispiel im Download-Ordner. Sie ändert sich dort mit; ein Torrent lässt sich dann nicht mehr fehlerfrei weiterverteilen." : ""}`,
            {ok: undo ? "Wiederherstellen" : "Korrigieren"});
          if (!ok) { b.disabled = false; return; }
          b.textContent = "Schreibt …";
          await api(`/admin/langdetect/fix/${x.fix}`, {method: "POST", body: {undo, links: p.links > 1}});
          opened[undo ? "wrong" : "fixed"] = true;  // show where the track went
          toast(undo ? "Alte Sprachangabe steht wieder in der Datei" : "Sprachangabe in der Datei korrigiert");
          return load();
        }
        if (x.lk) { await api(`/admin/langdetect/wrong/${x.lk}`, {method: "POST", body: {keep: x.v === "1"}}); return load(); }
      } catch (err) { await uiAlert(err.message); load(); }
    };
    body.onchange = async e => {
      if (e.target.id !== "ldwatch") return;
      e.target.disabled = true;
      try { await api("/admin/langdetect/while-watching", {method: "POST", body: {on: e.target.checked}}); } catch (err) { await uiAlert(err.message); }
      await load(); soon();
    };
    const box = document.createElement("input");
    Object.assign(box, {type: "search", placeholder: "Titel suchen …", className: "sgsearch"});
    box.oninput = () => { q = box.value.trim().toLowerCase(); if (d) draw(); };
    body.before(box);
    await load();
  };

  // Bildschirmschoner (user wish 2026-11-21): lanterns after X minutes without input, on every device of the household
  // Startbildschirm (user wish 2026-12-29): the intro when Laterna opens - which one, with or without sound, with a preview
  SECTIONS.startbildschirm = async el => {
    const st = await api("/startscreen");
    const DESC = {lantern: "Die Laterne leuchtet auf, dazu der Laterna-Klang",
      gnome: "Ein Heinzelmännchen leuchtet mit seiner Laterne den Bildschirm ab, klopft dreimal an und zeigt auf die Laterne, die dann aufleuchtet",
      random: "Bei jedem Start einer der drei Startbildschirme, zufällig gewählt – die Vorschau zeigt bei jedem Abspielen einen anderen",
      peek: "Ganz nah an der Scheibe: ein Heinzelmännchen schaut suchend aus der rechten, dann aus der linken Ecke, klopft dreimal an und zeigt auf die Mitte", off: "Laterna startet ohne Startbildschirm"};
    el.innerHTML = `<p class="hint">Der Startbildschirm erscheint einmal, wenn Laterna geöffnet wird – auf allen Geräten von <b>${esc(st.household)}</b>: im Browser, in der Desktop- und Handy-App und auf den Fernsehern. Ein Klick oder eine Taste überspringt ihn.</p>
      <div class="ssstyles">${Object.entries(st.styles).map(([k, l]) => `<label class="ssstyle ${k === st.style ? "on" : ""}"><input type="radio" name="spstyle" value="${k}" ${k === st.style ? "checked" : ""} ${st.can_edit ? "" : "disabled"}><b>${esc(l)}</b><span>${esc(DESC[k] || "")}</span></label>`).join("")}</div>
      <label class="frow-check" style="margin:.2em 0 1em"><input type="checkbox" id="spsound" ${st.sound ? "checked" : ""} ${st.can_edit ? "" : "disabled"}> Mit Ton</label>
      <div class="sspreviewwrap"><div class="sspreview sppreview"></div><p class="hint sspreviewnote">Vorschau – zum Abspielen anklicken</p></div>
      ${st.can_edit ? "" : `<p class="hint">Das stellt der Admin deines Haushalts ein.</p>`}`;
    let cfg = {style: st.style, sound: st.sound}, audio = null, timer = 0;
    const box = $(".sppreview", el), tpl = document.getElementById("splashtpl");
    const stop = () => { clearTimeout(timer); if (audio) { try { audio.pause(); } catch (e) {} audio = null; } box.innerHTML = ""; };
    // the real start screen, scaled into the box: first still with a play button, a click plays it (with sound if set)
    const draw = (play = false) => {
      stop();
      const w = window.innerWidth || 1280, h = window.innerHeight || 720;
      box.style.position = "relative"; box.style.overflow = "hidden"; box.style.height = Math.round(box.clientWidth * h / w) + "px";
      if (cfg.style === "off" || !tpl) { box.innerHTML = `<div class="spoff">Kein Startbildschirm – Laterna öffnet direkt.</div>`; return; }
      const sp = tpl.content.firstElementChild.cloneNode(true);
      sp.removeAttribute("id"); sp.classList.add("sppv");
      const style = cfg.style === "random" ? ["lantern", "gnome", "peek"][Math.floor(Math.random() * 3)] : cfg.style;
      const kind = {gnome: ["sp-gnome", "/static/intro-gnome.mp3", 10600], peek: ["sp-peek", "/static/intro-peek.mp3", 11000]}[style];
      if (kind) sp.classList.add(kind[0]);
      Object.assign(sp.style, {position: "absolute", left: "0", top: "0", width: w + "px", height: h + "px", transformOrigin: "0 0", transform: `scale(${box.clientWidth / w})`});
      box.appendChild(sp);
      if (!play) { box.insertAdjacentHTML("beforeend", '<button type="button" class="spplay" title="Abspielen">▶</button>'); return; }
      const go = () => { sp.classList.add("run"); timer = setTimeout(() => { sp.classList.add("splash-out"); timer = setTimeout(() => draw(false), 700); }, kind ? kind[2] : 5000); };
      if (!cfg.sound) { go(); return; }
      // as on start: the picture first, the sound once its first frame is drawn (a late sound jumps to the picture)
      const a = audio = new Audio(kind ? kind[1] : "/static/intro.mp3"); a.volume = 0.8; a.preload = "auto";
      let t0 = 0, began = false;
      const start = () => { if (began || audio !== a) return; began = true; go(); requestAnimationFrame(() => requestAnimationFrame(() => { t0 = Date.now(); if (audio === a) a.play().catch(() => {}); })); };
      a.addEventListener("playing", () => { const lag = (Date.now() - t0) / 1000; if (t0 && lag > 0.12) try { a.currentTime = lag; } catch (e) {} }, {once: true});
      a.addEventListener("canplaythrough", start, {once: true});
      setTimeout(start, 3500); a.load();
    };
    box.onclick = () => draw(true);
    const save = async body => {
      try { const r = await api("/startscreen", {method: "PUT", body}); cfg = {style: r.style, sound: r.sound}; toast(r.style === "off" ? "Startbildschirm aus" : `Startbildschirm: ${st.styles[r.style]}${r.sound ? ", mit Ton" : ", ohne Ton"}`); }
      catch (e) { await uiAlert(e.message); }
    };
    el.querySelectorAll('input[name="spstyle"]').forEach(r => r.onchange = async () => {
      el.querySelectorAll(".ssstyle").forEach(l => l.classList.toggle("on", l.contains(r)));
      cfg.style = r.value; $("#spsound", el).disabled = !st.can_edit || r.value === "off"; draw(false); await save({style: r.value});
    });
    $("#spsound", el).disabled = !st.can_edit || cfg.style === "off";
    $("#spsound", el).onchange = e => { cfg.sound = e.target.checked; save({sound: e.target.checked}); };
    draw(false);
    const watch = setInterval(() => { if (!el.isConnected) { clearInterval(watch); stop(); } }, 1000);
  };

  SECTIONS.bildschirmschoner = async el => {
    const st = await api("/screensaver");
    const opts = [0, 5, 10, 15, 20, 30];  // user wish 2026-11-21: only these steps
    if (!opts.includes(st.minutes)) opts.push(st.minutes), opts.sort((a, b) => a - b);
    const DESC = {lanterns: "Leuchtende Laternen steigen durch den Nachthimmel", stars: "Sternenhimmel über Bergen, ab und zu eine Sternschnuppe",
      aurora: "Grün-violette Lichtschleier über dunklen Bergen", walk: "Heinzelmännchen spazieren mit Laternen durch den nächtlichen Mischwald", walkold: "Kleine Figuren mit Laternen vor einem Tannenwald",
      day: "Sonnenauf- und -untergang zur echten Uhrzeit, nachts der Mond in seiner aktuellen Phase",
      campfire: "Heinzelmännchen sitzen am Lagerfeuer im Wald, daneben stehen ihre Laternen",
      fireplace: "Heinzelmännchen auf gemütlichen Sofas am Kamin, Laternen auf dem Kaminsims und der Fensterbank", posters: `Hintergründe deiner Filme und Serien mit Titel – bis FSK ${st.max_age}`,
      random: "Bei jedem Start ein anderer"};
    el.innerHTML = `<p class="hint">Nach der eingestellten Zeit ohne Bedienung zeigt Laterna auf allen Geräten von <b>${esc(st.household)}</b> einen Bildschirmschoner mit Uhrzeit – im Browser, in der Desktop- und Handy-App und auf den Fernsehern. Während einer Wiedergabe startet er nie. Eine Taste, ein Klick oder eine Berührung beendet ihn.</p>
      <div class="frow-inline" style="margin:1em 0"><label for="ssmin">Starten nach</label><select id="ssmin" ${st.can_edit ? "" : "disabled"}>${opts.map(m => `<option value="${m}" ${m === st.minutes ? "selected" : ""}>${m ? `${m} Minute${m === 1 ? "" : "n"}${m === st.default ? " (Standard)" : ""}` : "Aus"}</option>`).join("")}</select></div>
      <div class="ssstyles">${Object.entries(st.styles).map(([k, l]) => `<label class="ssstyle ${k === st.style ? "on" : ""}"><input type="radio" name="ssstyle" value="${k}" ${k === st.style ? "checked" : ""} ${st.can_edit ? "" : "disabled"}><b>${esc(l)}</b><span>${esc(DESC[k] || "")}</span></label>`).join("")}</div>
      <div class="frow-inline ssfsk" ${st.style === "posters" ? "" : "hidden"}><label for="ssage">Bilder der Mediathek: Inhalte bis</label><select id="ssage" ${st.can_edit ? "" : "disabled"}>${st.ages.map(a => `<option value="${a}" ${a === st.max_age ? "selected" : ""}>FSK ${a}${a === 16 ? " (Standard)" : ""}</option>`).join("")}</select></div>
      <div class="sspreviewwrap"><div class="sspreview"></div><p class="hint sspreviewnote"></p></div>
      <div class="row"><button id="sstest">Im Vollbild ansehen</button><button id="ssnext" hidden>Anderen zeigen</button></div>
      ${st.can_edit ? "" : `<p class="hint">Das stellt der Admin deines Haushalts ein.</p>`}`;
    let style = st.style, pv = null;
    const art = cb => api("/screensaver/art?n=30").then(r => cb(r.items)).catch(() => cb([]));
    const box = $(".sspreview", el);
    const preview = () => {
      if (pv) pv.stop();
      if (!window.LaternaScreensaver || !el.isConnected) return;
      pv = LaternaScreensaver.preview(box, style, art);
      $(".sspreviewnote", el).textContent = style === "random" ? `Vorschau – zufällig gewählt: ${st.styles[pv.style]}` : "Vorschau";
      $("#ssnext", el).hidden = style !== "random";
    };
    // the preview stops when the page changes (no hidden animation keeps running)
    const watch = setInterval(() => { if (!el.isConnected) { clearInterval(watch); if (pv) pv.stop(); } }, 1000);
    let rs = 0; window.addEventListener("resize", () => { clearTimeout(rs); rs = setTimeout(() => { if (el.isConnected) preview(); }, 300); });
    preview();
    const sel = $("#ssmin", el);
    sel.onchange = async () => {
      try { const r = await api("/screensaver", {method: "PUT", body: {minutes: +sel.value}}); if (window.LaternaScreensaver) LaternaScreensaver.setMinutes(r.minutes); toast(r.minutes ? `Bildschirmschoner nach ${r.minutes} Min.` : "Bildschirmschoner aus"); }
      catch (e) { await uiAlert(e.message); }
    };
    el.querySelectorAll('input[name="ssstyle"]').forEach(r => r.onchange = async () => {
      style = r.value;
      $(".ssfsk", el).hidden = style !== "posters";  // the age limit only matters for the pictures of the library
      el.querySelectorAll(".ssstyle").forEach(l => l.classList.toggle("on", l.contains(r)));
      preview();
      try { await api("/screensaver", {method: "PUT", body: {style}}); if (window.LaternaScreensaver) LaternaScreensaver.setStyle(style); toast(`Bildschirmschoner: ${st.styles[style]}`); }
      catch (e) { await uiAlert(e.message); }
    });
    $("#ssage", el).onchange = async e => {
      try {
        const r = await api("/screensaver", {method: "PUT", body: {max_age: +e.target.value}});
        st.max_age = r.max_age;
        const d = el.querySelector('input[value="posters"]')?.closest(".ssstyle")?.querySelector("span");
        if (d) d.textContent = `Hintergründe deiner Filme und Serien mit Titel – bis FSK ${r.max_age}`;
        toast(`Bilder der Mediathek bis FSK ${r.max_age}`);
        if (["posters", "random"].includes(style)) preview();
      } catch (err) { await uiAlert(err.message); }
    };
    $("#ssnext", el).onclick = preview;
    $("#sstest", el).onclick = () => window.LaternaScreensaver && LaternaScreensaver.show(style);
  };

  // Zugriff & Altersfreigaben: the ONE place for "who sees which library" (user wish 2026-11-21: merged with the
  // former 👥 dialog of "Mediatheken"). Click a cell to show/hide a library for that user, a column head (admins)
  // to set the whole library at once; "Bearbeiten" for age rating, history sharing, upload, Laterna Home.
  SECTIONS.zugriff = async el => {
    const [users, libs, own] = await Promise.all([api("/users/access"), api("/libraries?all=1"), api("/owner").catch(() => ({}))]);
    const ownerIds = own.owner_ids || [], me = LATERNA.user, myHh = (users.find(u => u.id === me.id) || {}).household;
    const groups = [];
    for (const u of users) { let g = groups.find(x => x.key === u.household); if (!g) groups.push(g = {key: u.household, owner: u.household_owner_name, name: u.household_name, users: []}); g.users.push(u); }
    groups.sort((a, b) => (b.key === "main") - (a.key === "main") || String(a.owner).localeCompare(String(b.owner)));
    groups.forEach(g => g.users.sort((a, b) => b.is_admin - a.is_admin || b.owner - a.owner || a.is_managed - b.is_managed || a.display_name.localeCompare(b.display_name)));
    const canEdit = u => admin() || (u.id !== me.id && !u.is_admin);
    const roleOf = (u, g) => ownerIds.includes(u.id) ? "👑 Hauptadmin" : u.is_admin ? "⭐ Admin" : u.is_guest ? "Gast" : u.owner ? "🛡️ führt diesen Haushalt" : u.hh_admin ? "🛡️ Haushalts-Admin" : u.is_managed ? "Profil" : "Mitglied";
    const sees = (u, l) => !u.allowed_libraries || u.allowed_libraries.includes(l.id);
    const cell = (u, l) => {
      const on = sees(u, l), tip = `${esc(l.name)} für ${esc(u.display_name)} ${on ? "ausblenden" : "einblenden"}`;
      const mark = on ? "<span class='ok'>✓</span>" : "<span class='muted'>–</span>";
      return `<td class="acccell">${canEdit(u) ? `<button class="accbtn" data-u="${u.id}" data-l="${l.id}" title="${tip}">${mark}</button>` : mark}</td>`;
    };
    el.innerHTML = `<p class="hint">Hier legst du fest, wer welche Mediathek sieht und bis zu welcher Altersfreigabe. <b>Klick auf ✓ oder –</b> blendet eine Mediathek für diesen Benutzer ein oder aus${admin() ? "; ein Klick auf den Namen einer Mediathek stellt sie für alle auf einmal ein" : ""}. Admins haben keine Altersgrenze, können Mediatheken aber für sich ausblenden.</p>
      <div class="tablewrap"><table class="acctable"><tr><th>Benutzer</th>${libs.map(l => `<th>${admin() ? `<button class="linkbtn acchead" data-libusers="${l.id}" data-lname="${esc(l.name)}" title="Für wen ist „${esc(l.name)}“ sichtbar?">${libIcon(l.type)} ${esc(l.name)}</button>` : `${libIcon(l.type)} ${esc(l.name)}`}</th>`).join("")}<th>Altersfreigabe</th><th></th></tr>
      ${groups.map(g => `<tr class="hhhead"><td colspan="${libs.length + 3}">${g.key === "main" ? "🏠" : "👤"} ${esc(g.name || (g.key === "main" ? "Laterna Home" : "Haushalt von " + (g.owner || "?")))}${g.key === myHh ? " (dein Haushalt)" : ""}</td></tr>` + g.users.map(u => `<tr><td style="padding-left:1.4em">${esc(u.display_name)}
        <br><span class="hint">${roleOf(u, g)}</span></td>${libs.map(l => cell(u, l)).join("")}
      <td>${u.is_admin ? "<span class='muted'>keine Grenze</span>" : esc(ageLabel(u) || "alle")}</td>
      <td>${canEdit(u) ? `<button data-acc="${u.id}">Bearbeiten</button>` : ""}</td></tr>`).join("")).join("")}</table></div>`;
    const again = () => SECTIONS.zugriff(el);
    el.querySelectorAll("[data-acc]").forEach(b => b.onclick = () => accessDialog(+b.dataset.acc, again));
    el.querySelectorAll("[data-libusers]").forEach(b => b.onclick = () => libraryUsersDialog(+b.dataset.libusers, b.dataset.lname, again));
    el.querySelectorAll(".accbtn").forEach(b => b.onclick = async () => {
      const u = users.find(x => x.id === +b.dataset.u), lid = +b.dataset.l, all = libs.map(l => l.id);
      let cur = u.allowed_libraries ? [...u.allowed_libraries] : [...all];
      cur = cur.includes(lid) ? cur.filter(x => x !== lid) : [...cur, lid];
      const allowed = all.every(x => cur.includes(x)) ? null : all.filter(x => cur.includes(x));
      b.disabled = true;
      try { await api(`/users/${u.id}/access`, {method: "PUT", body: {allowed_libraries: allowed}}); again(); } catch (e) { await uiAlert(e.message); b.disabled = false; }
    });
  };

  // Own languages: apply to this account/profile on every device (browser, apps, TV)
  SECTIONS.meinesprachen = async el => {
    const [P, S] = await Promise.all([api("/me/prefs"), api("/me/server-languages").catch(() => ({}))]);
    const lang = v => (LANGS.find(l => l[0] === v) || ["", v])[1];
    const mode = v => ((SUBMODES.find(m => m[0] === (v || "auto")) || SUBMODES[0])[1]).replace(/ \(.*\)$/, "");
    const serverAudio = S.auto_select === false ? "keine Vorgabe, Spur der Datei" : S.audio ? lang(S.audio) : "Spur der Datei";
    const serverSub = S.auto_select === false ? "Automatisch" : mode(S.sub_mode);
    const serverSubLang = S.sub_lang ? lang(S.sub_lang) : null;
    form(el, [
      {type: "html", html: `<p class="hint">Gilt nur für dich (${esc(LATERNA.user.display_name)}) und auf allen Geräten: im Browser, in den Apps und am Fernseher. Jedes Profil stellt das für sich selbst ein.</p>
        <p class="hint">Am Server eingestellt: Ton <b>${esc(serverAudio)}</b> · Untertitel <b>${esc(serverSub)}</b>${serverSubLang ? ` in <b>${esc(serverSubLang)}</b>` : ""}</p>`},
      {k: "audio_lang", type: "select", label: "Bevorzugte Tonsprache", options: [["", `Wie am Server eingestellt (${serverAudio})`], ...LANGS.filter(l => l[0])]},
      {k: "sub_mode", type: "select", label: "Untertitel", options: [["auto", `Wie am Server eingestellt (${serverSub})`], ["smart", "Automatisch (nur erzwungene oder bei fremder Tonsprache)"], ...SUBMODES.filter(m => m[0] !== "auto")]},
      {k: "sub_lang", type: "select", label: "Bevorzugte Sprache für Untertitel", options: [["", serverSubLang ? `Wie am Server eingestellt (${serverSubLang})` : "Wie die Tonsprache"], ...LANGS.filter(l => l[0])]},
    ], {audio_lang: P.audio_lang || "", sub_mode: P.sub_mode || "auto", sub_lang: P.sub_lang || ""}, v => savePrefs(v));
  };

  // Own layout: how Laterna looks for this profile, on every device (browser, desktop app, phone app, TV).
  // The preview is the real start page in a scaled frame (?skin=…), so it shows the own posters and rows.
  const LAYOUTS = [
    {k: "laterna", name: "Laterna", tag: "Standard", desc: "Die gewohnte Laterna-Ansicht: Seitenleiste mit den Mediatheken, Banner mit Rahmen, Poster-Reihen.", c: ["#1f2326", "#282a2d", "#6c5ce7"]},
    {k: "netflix", name: "Netflix", tag: "Schwarz & Rot", desc: "Leiste oben, großes Banner über die ganze Breite, schmale Querformat-Kacheln, die beim Darüberfahren wachsen.", c: ["#141414", "#2f2f2f", "#e50914"]},
    {k: "disney", name: "Disney+", tag: "Tiefblau", desc: "Dunkelblauer Verlauf, Banner als gerahmte Folie, große Kacheln für Sender & Studios, weißer Rahmen beim Auswählen.", c: ["#040714", "#1a2151", "#0089ec"]},
    {k: "prime", name: "Amazon Prime", tag: "Nachtblau", desc: "Nachtblau mit hellblauen Akzenten, Reiter als Knöpfe in der Leiste oben, abgerundetes Banner, Hochformat-Poster.", c: ["#0f171e", "#232f3e", "#1a98ff"]},
    {k: "joyn", name: "Joyn", tag: "Schwarz & Weiß", desc: "Schwarz-weiß mit Glas-Effekt; die Farben kommen aus dem Bild im Banner und leuchten hinter der Seite.", c: ["#000000", "#232323", "#ffffff"]},
  ];
  SECTIONS.layout = async el => {
    const P = await api("/me/prefs");
    const active = P.layout || "laterna";
    let pick = active, device = "desktop";
    el.innerHTML = `<p class="hint">Wähle, wie Laterna für dich (${esc(LATERNA.user.display_name)}) aussieht. Das gilt auf allen Geräten: im Browser, in der Desktop-App, am Handy und am Fernseher. Jedes Profil wählt sein eigenes Layout. Anmeldung und „Wer schaut?“ sehen für alle gleich aus.</p>
      <div class="lypick">${LAYOUTS.map(L => `<button class="lyopt" data-ly="${L.k}" type="button">
        <span class="lymini sk-${L.k}" style="--a:${L.c[0]};--b:${L.c[1]};--c:${L.c[2]}"><i class="lmbar"></i><i class="lmhero"></i><i class="lmrow"><b></b><b></b><b></b><b></b></i></span>
        <span class="lytext"><b>${esc(L.name)}</b><small>${esc(L.tag)}</small></span>${L.k === active ? `<span class="lyactive">Aktiv</span>` : ""}</button>`).join("")}</div>
      <div class="lyprevhead"><h3 class="fhead" id="lyname"></h3><span class="lydev"><button type="button" data-dev="desktop">${IC.desktop} Computer</button><button type="button" data-dev="phone">${IC.phone} Handy</button></span></div>
      <p class="hint" id="lydesc"></p>
      <div class="lyprev" id="lyprev"><div class="lyframe" id="lyframe"><iframe id="lyif" title="Vorschau" tabindex="-1" loading="eager"></iframe><div class="lyload" id="lyload">Vorschau wird geladen…</div></div></div>
      <div class="fsave"><button class="primary" id="lysave" disabled>Layout übernehmen</button><span class="hint fmsg" id="lymsg"></span></div>`;
    const ifr = $("#lyif", el), frame = $("#lyframe", el), box = $("#lyprev", el), load = $("#lyload", el);
    const fit = () => {
      const W = device === "phone" ? 390 : 1440, H = device === "phone" ? 800 : 860;
      const sc = Math.min(device === "phone" ? .8 : 1, box.clientWidth / W);
      frame.style.width = W + "px"; frame.style.height = H + "px"; frame.style.transform = `scale(${sc})`;
      box.style.height = Math.round(H * sc) + "px"; box.classList.toggle("phone", device === "phone");
    };
    const show = () => {
      const L = LAYOUTS.find(x => x.k === pick);
      el.querySelectorAll(".lyopt").forEach(b => b.classList.toggle("on", b.dataset.ly === pick));
      el.querySelectorAll("[data-dev]").forEach(b => b.classList.toggle("on", b.dataset.dev === device));
      $("#lyname", el).textContent = "Vorschau: " + L.name + (pick === active ? " (aktiv)" : "");
      $("#lydesc", el).textContent = L.desc;
      $("#lysave", el).disabled = pick === active;
      load.hidden = false;
      fit();
      ifr.src = `/?tab=home&skin=${pick}&preview=${Date.now()}`;
    };
    ifr.onload = () => { load.hidden = true; };
    el.querySelectorAll(".lyopt").forEach(b => b.onclick = () => { pick = b.dataset.ly; show(); });
    el.querySelectorAll("[data-dev]").forEach(b => b.onclick = () => { device = b.dataset.dev; show(); });
    const ro = new ResizeObserver(fit); ro.observe(box);
    $("#lysave", el).onclick = async () => {
      try { await savePrefs({layout: pick}); $("#lymsg", el).textContent = "Gespeichert, Laterna wird neu geladen…"; setTimeout(() => location.reload(), 500); }
      catch (e) { $("#lymsg", el).textContent = e.message; }
    };
    show();
  };

  // Own libraries: only show or hide (sidebar, start page, TV menu); what someone may see at all is set by the admin
  SECTIONS.meinemediatheken = async el => {
    const [libs, P] = await Promise.all([api("/libraries"), api("/me/prefs")]);
    const hidden = new Set(P.hidden_nav || []);
    el.innerHTML = `<p class="hint">Wähle, welche Mediatheken du in der Seitenleiste, auf der Startseite und im Menü am Fernseher sehen willst. Das gilt nur für dich (${esc(LATERNA.user.display_name)}).</p>
      <div class="homebox">${libs.map(l => `<label class="mlrow"><span class="mlico">${libIcon(l.type)}</span><span><b>${esc(l.name)}</b>${admin() && l.path ? `<span class="hint">${esc(l.path)}</span>` : ""}</span>
        <input type="checkbox" class="mlv" data-k="lib:${l.id}" ${hidden.has("lib:" + l.id) ? "" : "checked"}></label>`).join("") || `<p class="muted" style="padding:1em">Keine Mediatheken freigegeben.</p>`}</div>`;
    el.querySelectorAll(".mlv").forEach(c => c.onchange = async () => {
      const next = new Set(P.hidden_nav || []);
      el.querySelectorAll(".mlv").forEach(x => { if (x.checked) next.delete(x.dataset.k); else next.add(x.dataset.k); });
      P.hidden_nav = [...next];
      try { await api("/me/prefs", {method: "PUT", body: {hidden_nav: P.hidden_nav}}); LATERNA.prefs.hidden_nav = P.hidden_nav; if (typeof loadNav === "function") loadNav(); toast("Gespeichert"); } catch (e) { await uiAlert(e.message); }
    });
  };

  SECTIONS.datenschutz = async el => {
    form(el, [
      {k: "history_visibility", type: "select", label: "Mein Abspielverlauf", options: [["private", "Privat"], ["users", "Für die anderen in meinem Haushalt sichtbar"]],
        hint: "Bestimmt, ob die anderen in deinem Haushalt auf Detailseiten „Gesehen von …“, deine Bewertungen und deine Einträge im Reiter „Aktivität“ sehen. Der Administrator sieht als Server-Verwalter immer alle Aktivitäten."},
      {type: "html", html: `<p class="hint">Laterna sendet keine Nutzungsdaten nach außen. Poster und Beschreibungen kommen von TMDB, wenn ein Schlüssel eingetragen ist. Dabei sieht TMDB nur, welche Titel nachgeschlagen werden, nicht wer schaut.</p>`},
    ], LATERNA.prefs, v => savePrefs({...v, history_prompt_done: true}));
  };

  // ------------------------------------------------------------ Laterna Web (per user, stored in the account)
  SECTIONS["web-allgemein"] = async el => {
    el.insertAdjacentHTML("beforeend", `<p>Version ${esc(document.querySelector('link[href*="app.css"]').href.split("v=")[1] || "")}</p>`);
    form(el, [
      {k: "auto_login", type: "check", label: "Automatisch anmelden", hint: "Beim Start nicht fragen, welcher Laterna-Home-Benutzer schaut."},
      {k: "remember_tab", type: "check", label: "Reiter merken", hint: "Den zuletzt gewählten Reiter der Startseite merken."},
      {k: "start_tab", type: "select", label: "Startreiter", options: [["home", "Startseite"], ["trending", "Angesagt"], ["activity", "Aktivität"], ["profile", "Mein Profil"]]},
      {k: "player_back", type: "select", label: "Zurück nach einer Folge", options: [["show", "Zur Serie"], ["origin", "Dorthin, wo ich gestartet habe (z. B. Startseite)"]],
        hint: "Wohin „Zurück“ führt, wenn du eine Folge schaust – etwa nach „Weiterschauen“ auf der Startseite. Gilt für dein Profil auf allen Geräten, auch am Fernseher."},
      {k: "theme_music", type: "check", label: "Titelmusik spielen", hint: "Spielt auf der Seite einer Serie deren Titelmusik, wenn im Serienordner eine theme.mp3 liegt."},
      {k: "time_format", type: "select", label: "Zeitdarstellung", options: [["24", "24-Stunden"], ["12", "12-Stunden"]]},
    ], LATERNA.prefs, savePrefs);
    el.insertAdjacentHTML("beforeend", `<hr><p><button id="resetcustom">Anpassungen zurücksetzen</button></p><p class="hint">Seitenleiste, Kartengröße und Startreiter auf die Standardbelegung zurücksetzen.</p>`);
    $("#resetcustom", el).onclick = async () => { await api("/me/prefs/reset", {method: "POST", body: {scope: "custom"}}); localStorage.removeItem("laterna.hometab"); location.reload(); };
  };
  SECTIONS["web-qualitaet"] = async el => {
    const q = [["auto", "Automatisch (Original wenn möglich)"], ["original", "Maximum (Original)"], ["1080p", "1080p (8 Mbit/s)"], ["720p", "720p (4 Mbit/s)"], ["480p", "480p (1,5 Mbit/s)"], ["360p", "360p (0,8 Mbit/s)"]];
    form(el, [
      {head: "Internet-Streaming", k: "quality_remote", type: "select", label: "Video-Qualität", options: [["original", "Maximum"], ["8000", "8 Mbit/s, 1080p"], ["4000", "4 Mbit/s, 720p"], ["1500", "1,5 Mbit/s, 480p"], ["800", "0,8 Mbit/s, 360p"]],
        hint: "Standardbitrate, wenn du von außerhalb des Heimnetzes schaust. Ist sie zu hoch, startet die Wiedergabe verzögert und stockt öfter."},
      {k: "direct_small", type: "check", label: "Kleinere Videos in Original-Qualität wiedergeben", hint: "Hat ein Video eine niedrigere Bitrate als oben gewählt, wird es ohne Konvertierung abgespielt."},
      {head: "Heimnetzwerk-Streaming", k: "quality", type: "select", label: "Video-Qualität im Heimnetz", options: q, hint: "„Automatisch“: kompatible Videos im Originalformat, inkompatible werden in 1080p konvertiert."},
    ], LATERNA.prefs, savePrefs);
  };
  SECTIONS["web-debug"] = async el => {
    form(el, [
      {k: "debug_level", type: "select", label: "Debug-Level", options: [["off", "Deaktiviert"], ["error", "Fehler an den Server melden"], ["info", "Ausführlich"]],
        hint: `Browser-Fehler landen dann im Server-Protokoll${admin() ? ' (<a href="#konsole" style="color:var(--accent)">Konsole</a>)' : ""}.`},
      {k: "direct_play", type: "check", label: "Direct Play", hint: "Kompatible Medien ohne Konvertierung abspielen. Die meisten Browser spielen MP4 mit H.264 und AAC direkt."},
      {k: "direct_stream", type: "check", label: "Direct Stream", hint: "Erlaubt dem Server, kompatible Videospuren beim Konvertieren nur umzupacken statt neu zu kodieren."},
    ], LATERNA.prefs, savePrefs);
    el.insertAdjacentHTML("beforeend", `<hr><p><button class="danger" id="resetall">Auf Standards zurücksetzen</button></p><p class="hint">Alle Laterna-Web-Einstellungen und Anpassungen dieses Kontos auf den Ausgangszustand zurücksetzen.</p>`);
    $("#resetall", el).onclick = async () => { if (!await uiConfirm("Alle Web-Einstellungen zurücksetzen?")) return; await api("/me/prefs/reset", {method: "POST", body: {scope: "all"}}); location.reload(); };
  };
  SECTIONS["web-wiedergabe"] = async el => {
    form(el, [
      {head: "Ton &amp; Untertitel", k: "normalize_downmix", type: "check", label: "Mehrkanal-Ton Downmix normalisieren", hint: "Lautstärke begrenzen, um Übersteuern beim Heruntermischen von Surround in Stereo zu vermeiden."},
      {k: "sub_color", type: "select", label: "Untertitelfarbe", options: [["white", "Weiß"], ["yellow", "Gelb"], ["cyan", "Cyan"], ["green", "Grün"]]},
      {k: "sub_position", type: "select", label: "Untertitelposition", options: [["bottom", "Unten"], ["top", "Oben"]]},
      {k: "sub_size", type: "select", label: "Untertitelgröße", options: [["small", "Klein"], ["normal", "Normal"], ["large", "Groß"], ["huge", "Sehr groß"]]},
      {k: "sub_burn", type: "select", label: "Untertitel einbrennen", options: [["auto", "Automatisch"], ["always", "Immer"], ["never", "Nur Bild-basierte (PGS/VobSub)"]],
        hint: "Text-Untertitel zeigt der Browser selbst an. Bild-basierte Untertitel muss der Server ins Video einbrennen. Das kostet Rechenleistung."},
    ], LATERNA.prefs, savePrefs);
  };

  // ------------------------------------------------------------ Server: Status
  const TYPE_COLORS = {movie: "#3987e5", episode: "#d95926", track: "#199e70", video: "#c98500"};
  const TYPE_NAMES = {movie: "Filme", episode: "Episoden", track: "Musik", video: "Videos"};
  // Einrichtungs-Checkliste: was einer Installation noch fehlt (offene Pflicht-/Empfohlen-Punkte zuerst)
  const LEVEL = {required: "Erforderlich", recommended: "Empfohlen", optional: "Optional"};
  async function setupChecklist(box) {
    const c = await api("/setup/checklist");
    const todo = c.items.filter(i => !i.ok), done = c.items.filter(i => i.ok);
    const order = {required: 0, recommended: 1, optional: 2};
    todo.sort((a, b) => order[a.level] - order[b.level]);
    const row = i => `<li class="ck ${i.ok ? "ok" : i.level}"><span class="ckico">${i.ok ? "✓" : i.level === "optional" ? "○" : "!"}</span>
      <div><b>${esc(i.title)}</b> ${i.ok ? "" : `<span class="cklevel">${LEVEL[i.level]}</span>`}<br><span class="hint">${esc(i.text)}</span></div>
      ${i.ok ? "" : `<a class="ckgo" href="${esc(i.link)}">Einrichten</a>`}</li>`;
    const allDone = !c.open;
    box.innerHTML = `<details class="setupck" ${allDone ? "" : "open"}><summary><h3 class="fhead">Einrichtung ${allDone ? '<span class="ok">✓ vollständig</span>' : `<span class="bad">${c.open} offen</span>`}</h3></summary>
      <ul class="cklist">${todo.map(row).join("")}${done.map(row).join("")}</ul></details>`;
  }

  SECTIONS.dashboard = async el => {
    el.innerHTML = `<div id="setupck"></div><div id="dashbody"></div>`;
    const ck = $("#setupck", el);
    setupChecklist(ck).catch(() => { ck.innerHTML = ""; });
    el = $("#dashbody", el);
    let whoFilter = "", openUsers = new Set(), showAll = false;  // kept across the 5-second refresh
    // Zeitraum-Reiter der Statistik (0 = Gesamt), pro Browser gemerkt
    const RANGES = [[14, "14 Tage"], [30, "30 Tage"], [90, "90 Tage"], [0, "Gesamt"]];
    let range = 14;
    try { const v = localStorage.getItem("laterna.dashRange"); if (v !== null && RANGES.some(r => String(r[0]) === v)) range = +v; } catch {}
    const render = async () => {
      if (el.contains(document.activeElement) && document.activeElement.tagName === "SELECT") return;  // don't redraw under an open filter
      const d = await api(`/dashboard?days=${range}`);
      const days = [], byDay = {}, monthly = d.bucket === "month";
      if (monthly) {  // "Gesamt" über mehr als 3 Monate: ein Balken pro Monat seit der ersten Wiedergabe
        const f = new Date((d.first || Date.now() / 1000) * 1000), now = new Date();
        for (let y = f.getFullYear(), m = f.getMonth(); y < now.getFullYear() || (y === now.getFullYear() && m <= now.getMonth()); m === 11 ? (y++, m = 0) : m++)
          days.push(`${y}-${String(m + 1).padStart(2, "0")}`);
      } else {
        for (let i = d.days - 1; i >= 0; i--) { const t = new Date(Date.now() - i * 86400000); days.push(t.toISOString().slice(0, 10)); }
      }
      d.per_day.forEach(r => { (byDay[r.day] = byDay[r.day] || {})[r.type] = r.n; });
      const types = Object.keys(TYPE_COLORS).filter(t => d.per_day.some(r => r.type === t));
      const max = Math.max(1, ...days.map(day => types.reduce((a, t) => a + ((byDay[day] || {})[t] || 0), 0)));
      const W = 640, H = 180, bw = (W - 40) / days.length;
      const bars = days.map((day, i) => { let y = H - 20; return types.map(t => { const n = (byDay[day] || {})[t] || 0; if (!n) return ""; const h = Math.max(2, n / max * (H - 40)); y -= h;
        return `<rect x="${30 + i * bw + 2}" y="${y + 1}" width="${Math.max(2, bw - 4)}" height="${Math.max(1, h - 2)}" rx="2" fill="${TYPE_COLORS[t]}"><title>${day}: ${n} ${TYPE_NAMES[t]}</title></rect>`; }).join(""); }).join("");
      const axis = days.map((day, i) => i % Math.ceil(days.length / 7) === 0 ? `<text x="${30 + i * bw + bw / 2}" y="${H - 4}" text-anchor="middle">${monthly ? `${day.slice(5, 7)}/${day.slice(2, 4)}` : `${day.slice(8, 10)}.${day.slice(5, 7)}.`}</text>` : "").join("");
      const hbars = (rows, label, top) => { const mx = top || Math.max(1, ...rows.map(r => r.n)); return rows.map(r => `<div class="hb"><span class="hbl" title="${esc(r[label])}">${esc(r[label])}</span><span class="hbt"><i style="width:${r.n / mx * 100}%"></i></span><span class="hbn">${r.n}</span></div>`).join("") || "<p class='hint'>Noch keine Daten.</p>"; };
      el.innerHTML = `${d.scoped ? `<p class="hint">Du siehst nur deinen Haushalt: <b>${esc(d.household_name || "")}</b></p>` : ""}<h3 class="fhead">Wird abgespielt</h3>${d.sessions.length ? `<div class="nowplaying">${d.sessions.map(s => `<div class="np"><div class="npimg"><img src="/api/items/${s.item_id}/image/thumb" alt="" onerror="this.remove()"></div>
          <div>${s.show ? `<span class="muted">${esc(s.show)}${s.season != null ? ` · S${String(s.season).padStart(2, "0")}E${String(s.episode || 0).padStart(2, "0")}` : ""}</span><br>` : ""}<b>${esc(s.title)}</b><br><span class="muted">${esc(s.user)} · ${s.method === "transcode" ? `Transcode ${esc(s.quality)} (${esc(s.hw)})` : "Direct Play"}</span>
          ${s.duration ? (() => { const pct = Math.max(0, Math.min(100, s.position / s.duration * 100)); return `<div class="npbar" title="${Math.round(pct)} %"><i style="width:${pct.toFixed(1)}%"></i></div><span class="muted npt">${fmtDur(s.position)} / ${fmtDur(s.duration)} · ${Math.round(pct)} % · noch ${fmtDur(Math.max(0, s.duration - s.position))}</span>`; })()
            : `<br><span class="muted">${fmtDur(s.position)}</span>`}${s.bytes_sent ? `<span class="muted"> · ${fmtBytes(s.bytes_sent)}</span>` : ""}</div>
          <button data-stop="${s.id}" title="Wiedergabe beenden">✕</button></div>`).join("")}</div>` : `<div class="npempty">Derzeit wird nichts gespielt</div>`}
        ${d.scan.running ? `<p class="hint">🔍 Scan läuft: ${esc(d.scan.library || "")} ${esc(d.scan.progress || "")}</p>` : ""}
        <div class="arttabs dashtabs" style="margin-top:1.4em">${RANGES.map(([v, l]) => `<button type="button" data-range="${v}" class="${v === range ? "on" : ""}">${l}</button>`).join("")}</div>
        <h3 class="fhead">${d.all ? `Wiedergaben gesamt${d.first ? ` <span class="muted">seit ${new Date(d.first * 1000).toLocaleDateString("de-AT")}</span>` : ""}` : `Wiedergaben der letzten ${d.days} Tage`}</h3>
        ${types.length ? `<div class="legend">${types.map(t => `<span><i style="background:${TYPE_COLORS[t]}"></i>${TYPE_NAMES[t]}</span>`).join("")}</div>
          <svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Wiedergaben pro Tag"><line x1="30" x2="${W - 10}" y1="${H - 20}" y2="${H - 20}" class="base"/>
          <text x="24" y="20" text-anchor="end">${max}</text><text x="24" y="${H - 20}" text-anchor="end">0</text>${bars}${axis}</svg>
          <details><summary class="hint">Als Tabelle</summary><table><tr><th>${monthly ? "Monat" : "Tag"}</th>${types.map(t => `<th>${TYPE_NAMES[t]}</th>`).join("")}</tr>${days.filter(day => byDay[day]).map(day => `<tr><td>${day}</td>${types.map(t => `<td>${(byDay[day] || {})[t] || 0}</td>`).join("")}</tr>`).join("")}</table></details>`
          : "<p class='hint'>Noch keine Wiedergaben. Die Statistik füllt sich ab jetzt.</p>"}
        <div class="cols"><div><h3 class="fhead">Beliebte Titel</h3>${hbars(d.top_items, "title")}</div>
          <div><h3 class="fhead">Aktivste Benutzer</h3>${d.top_users.length ? d.top_users.map(u => `<details class="hbuser" data-uid="${u.id}" ${openUsers.has(u.id) ? "open" : ""}><summary>${hbars([u], "username", Math.max(1, ...d.top_users.map(x => x.n)))}</summary>
            <div class="hbtitles">${(u.titles || []).map(x => `<div><span>${esc(x.title)}</span><span class="muted">${x.n}× · zuletzt ${fmtDay(x.last)}</span></div>`).join("")}</div></details>`).join("") : hbars([], "username")}</div></div>
        <h3 class="fhead">Wer hat was geschaut</h3>
        ${(d.recent || []).length ? (() => { const users = [...new Set(d.recent.map(r => r.user))].sort((a, b) => a.localeCompare(b, "de"));
          const rows = d.recent.filter(r => !whoFilter || r.user === whoFilter), shown = showAll ? rows : rows.slice(0, 25);
          const what = r => r.type === "episode" ? `<b>${esc(r.show || "")}</b> ${r.s != null && r.e != null ? `S${String(r.s).padStart(2, "0")}E${String(r.e).padStart(2, "0")} ` : ""}<span class="muted">${esc(r.title)}</span>` : `<b>${esc(r.title)}</b>`;
          return `<div class="row"><label for="whof" style="margin:0">Benutzer</label><select id="whof"><option value="">alle</option>${users.map(u => `<option ${u === whoFilter ? "selected" : ""}>${esc(u)}</option>`).join("")}</select><span class="hint">${rows.length} Wiedergabe${rows.length === 1 ? "" : "n"}</span></div>
            <div class="tblwrap"><table class="whotbl"><tr><th>Wann</th><th>Wer</th><th>Was</th><th>Art</th><th>Wiedergabe</th></tr>${shown.map(r => `<tr><td><span class="muted">${fmtDay(r.t)}</span> ${fmtTime(r.t)}</td><td>${esc(r.user)}</td><td>${what(r)}</td><td>${esc(({movie: "Film", episode: "Folge", track: "Musik", video: "Video", other: "Video", photo: "Foto"})[r.type] || r.type)}</td><td class="muted">${r.method === "transcode" ? "Transcode" : r.method ? "Direct Play" : "–"}</td></tr>`).join("")}</table></div>
            ${rows.length > shown.length ? `<button id="whomore">Alle ${rows.length} anzeigen</button>` : ""}`; })() : "<p class='hint'>Noch keine Wiedergaben.</p>"}`;
      el.querySelectorAll(".hbuser").forEach(x => x.ontoggle = () => { x.open ? openUsers.add(+x.dataset.uid) : openUsers.delete(+x.dataset.uid); });
      const wf = $("#whof", el); if (wf) wf.onchange = () => { whoFilter = wf.value; showAll = false; wf.blur(); render(); };
      const wm = $("#whomore", el); if (wm) wm.onclick = () => { showAll = true; render(); };
      el.querySelectorAll("[data-range]").forEach(b => b.onclick = () => {
        range = +b.dataset.range; showAll = false;
        try { localStorage.setItem("laterna.dashRange", String(range)); } catch {}
        render();
      });
      el.querySelectorAll("[data-stop]").forEach(b => b.onclick = async () => { await api(`/sessions/${b.dataset.stop}`, {method: "DELETE"}); render(); });
    };
    await render();
    timers.push(setInterval(() => render().catch(() => {}), 5000));
  };

  SECTIONS.benachrichtigungen = async el => {
    let page = 1;
    const render = async () => {
      const d = await api(`/events?page=${page}`);
      el.innerHTML = `<div class="evbar"><span>Seite ${d.page} v. ${d.pages}</span><span><button id="evp" ${d.page <= 1 ? "disabled" : ""}>‹</button><button id="evn" ${d.page >= d.pages ? "disabled" : ""}>›</button></span></div>
        ${d.events.map(e => `<div class="ev"><span>${e.icon}</span><span class="muted">${fmtTime(e.t)}</span><span>${esc(e.text)}</span></div>`).join("") || "<p class='hint'>Noch keine Ereignisse.</p>"}`;
      $("#evp", el).onclick = () => { page--; render(); }; $("#evn", el).onclick = () => { page++; render(); };
    };
    await render(); timers.push(setInterval(() => page === 1 && render().catch(() => {}), 5000));
  };

  const convTable = (rows, done) => rows.length ? `<table><tr><th>Titel</th><th>Profil</th><th>Status</th><th>${done ? "Größe" : "Fortschritt"}</th><th></th></tr>${rows.map(r => `<tr><td><a href="/item/${r.item_id}">${esc(r.title)}</a></td><td>${esc(r.profile)}</td>
    <td>${({queued: "wartet", running: "<span class='ok'>läuft</span>", done: "fertig", error: `<span class='bad' title="${esc(r.error || "")}">Fehler</span>`})[r.status]}</td>
    <td>${done ? fmtBytes(r.size) : `<span class="hbt" style="display:inline-block;width:160px"><i style="width:${r.progress}%"></i></span> ${Math.round(r.progress)} %`}</td><td><button class="danger" data-rmopt="${r.id}">${done ? "Löschen" : "Abbrechen"}</button></td></tr>`).join("")}</table>` : "";
  const bindConv = (el, again) => el.querySelectorAll("[data-rmopt]").forEach(b => b.onclick = async () => { await api(`/conversions/${b.dataset.rmopt}`, {method: "DELETE"}); again(); });
  SECTIONS.konvertierungen = async el => {
    const render = async () => { const d = await api("/conversions"); const rows = d.items.filter(r => r.status !== "done");
      el.innerHTML = convTable(rows, false) || `<div class="empty">Konvertierungen bedingt durch Medienoptimierungen werden hier angezeigt.<br>Verwalte deine optimierten Versionen unter <a href="#optimiert" style="color:var(--accent)">Offline & Downloads</a>.</div>`; bindConv(el, render); };
    await render(); timers.push(setInterval(() => render().catch(() => {}), 3000));
  };
  // Offline copies the server prepares for the phone/tablet app (+ other optimized versions below)
  SECTIONS.optimiert = async el => {
    const when = t => t ? new Date(t * 1000).toLocaleString("de-AT", {day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"}) : "–";
    const inH = t => { const h = (t - Date.now() / 1000) / 3600; return h <= 0 ? "bei der nächsten Prüfung" : h < 1 ? "in " + Math.max(1, Math.round(h * 60)) + " Min." : h < 48 ? "in " + Math.round(h) + " Std." : "in " + Math.round(h / 24) + " Tagen"; };
    const title = r => r.type === "episode"
      ? `<a href="/item/${r.item_id}"><b>${esc(r.show_title || "")}</b></a><div class="hint">S${String(r.season_number || 0).padStart(2, "0")}E${String(r.episode_number || 0).padStart(2, "0")} · ${esc(r.title)}</div>`
      : `<a href="/item/${r.item_id}"><b>${esc(r.title)}</b></a>${r.year ? `<div class="hint">Film · ${r.year}</div>` : ""}`;
    // resolution class from the width too: a 1920×800 cinemascope film is 1080p, not 800p
    const resH = r => !r.width && !r.height ? 0 : (r.width || 0) >= 3200 || (r.height || 0) >= 1800 ? 2160 : (r.width || 0) >= 1800 || (r.height || 0) >= 1000 ? 1080 : (r.width || 0) >= 1200 || (r.height || 0) >= 700 ? 720 : r.height || 480;
    const resLabel = h => h === 2160 ? "4K" : h ? (h >= 720 ? h + "p" : "SD") : "";
    const orig = r => resH(r) ? `<span title="${r.width || "?"}×${r.height || "?"}">${resLabel(resH(r))}</span>` : `<span class="hint">unbekannt</span>`;
    const qual = r => ({offline720: "720p", offline1080: "1080p"})[r.profile] || esc(r.profile);
    const stat = r => ({queued: "wartet", running: `<span class='ok'>wird erstellt · ${Math.round(r.progress)} %</span>`, done: "fertig", error: `<span class='bad' title="${esc(r.error || "")}">Fehler</span>`})[r.status] || r.status;
    const keepText = d => d ? `${d === 1 ? "1 Tag" : d + " Tage"} nach dem letzten Herunterladen automatisch gelöscht` : "nicht automatisch gelöscht (0 = für immer)";
    // the table re-renders every 15 s: the days field lives outside it, so typing is never overwritten
    const c0 = await api("/offline/copies");
    el.innerHTML = `<p class="hint">Wenn jemand in der Handy/Tablet-App auf „Offline verfügbar“ tippt, erstellt der Server zuerst eine handyfreundliche Kopie (MP4, Stereo, Deutsch zuerst) und die App lädt sie aufs Gerät. Die Kopie auf dem Server wird <span id="offkeeptxt">${keepText(c0.keep_days)}</span> – auf den Geräten bleiben die Downloads. Was auf welchem Gerät liegt, steht weiter unten unter <a href="#offdevh" style="color:var(--accent)">Auf den Geräten</a>.</p>
      <div class="row" style="align-items:center;gap:.6em;margin:.4em 0 1em"><label for="offkeep" style="margin:0">Kopien auf dem Server behalten</label>
        <input id="offkeep" type="number" min="0" max="3650" step="1" inputmode="numeric" value="${c0.keep_days}" style="width:6em"><span>Tage</span>
        <button id="offkeepsave" disabled>Speichern</button><span class="hint">0 = für immer behalten</span></div>
      <div id="offbody"></div><div id="offbar" class="offbar" hidden></div>
      <h2 id="offdevh" class="offh" style="margin-top:2.2em">Auf den Geräten</h2><div id="offdev"></div>`;
    $("a[href='#offdevh']", el).onclick = e => { e.preventDefault(); $("#offdevh", el).scrollIntoView({behavior: "smooth"}); };
    SECTIONS.downloads($("#offdev", el)).catch(e => { $("#offdev", el).innerHTML = `<p class="bad">${esc(e.message)}</p>`; });
    const kin = $("#offkeep", el), ksave = $("#offkeepsave", el);
    kin.oninput = () => { ksave.disabled = !/^\d+$/.test(kin.value.trim()); };
    kin.onkeydown = e => { if (e.key === "Enter" && !ksave.disabled) ksave.click(); };
    ksave.onclick = async () => {
      const days = Math.max(0, Math.min(3650, parseInt(kin.value, 10) || 0));
      ksave.disabled = true;
      try { const v = (await api("/server/settings", {method: "POST", body: {offline_keep_days: days}})).values; kin.value = v.offline_keep_days; $("#offkeeptxt", el).textContent = keepText(v.offline_keep_days);
        const d = v.offline_keep_days;
        toast(d ? `Offline-Kopien bleiben ${d === 1 ? "1 Tag" : d + " Tage"} nach dem letzten Herunterladen auf dem Server` : "Offline-Kopien bleiben für immer auf dem Server"); render(); }
      catch (e) { toast(e.message); ksave.disabled = false; }
    };
    // Reiter je Mediathek (nur die mit Kopien), Serien zugeklappt: Serie › Staffel › Folgen.
    // Gewählter Reiter und aufgeklappte Gruppen überstehen das Neuzeichnen alle 15 s (und das Neuladen der Seite).
    let tab = localStorage.getItem("laterna.offtab") || "all";
    let moveTimer = 0;
    const opened = new Set((() => { try { return JSON.parse(localStorage.getItem("laterna.offopen") || "[]"); } catch (e) { return []; } })());
    const keepOpen = () => localStorage.setItem("laterna.offopen", JSON.stringify([...opened].slice(-200)));
    const devHint = "Was die Handy/Tablet-App diesem Server gemeldet hat. Die App meldet sich beim Start, nach „Offline verfügbar“ und wenn ein Download fertig ist (ältere App-Versionen nur beim Start).";
    const lastOf = r => r.requests.map(q => q.downloaded_at || 0).reduce((a, b) => Math.max(a, b), 0) || (r.status === "done" ? r.finished_at : 0);
    const delCell = (r, keep) => r.direct ? `<span class="hint" title="Das Gerät lädt die Originaldatei – auf dem Server liegt keine eigene Kopie">–</span>` : r.keep ? `<span class="ok" title="Vom Admin offline bereitgestellt: wird nicht automatisch gelöscht">bereitgestellt</span>` : r.delete_at ? `<span title="${when(r.delete_at)}">${inH(r.delete_at)}</span>` : !keep && r.status === "done" ? `<span class="hint">nie</span>` : "";
    const own = r => r.direct ? 0 : (r.size || 0);  // Original direkt: belegt keinen zusätzlichen Platz
    const titles = rows => new Set(rows.map(r => r.item_id)).size;
    // Kopien desselben Titels (720p und 1080p) zusammen, in der Reihenfolge der Liste
    const byItem = rows => { const m = new Map(); rows.forEach(r => { if (!m.has(r.item_id)) m.set(r.item_id, []); m.get(r.item_id).push(r); }); return [...m.values()].map(v => v.sort((a, b) => a.profile.localeCompare(b.profile, "de", {numeric: true}))); };
    // Auswahl zum gemeinsamen Löschen: überlebt das Neuzeichnen alle 15 s
    const sel = new Set();
    let byId = new Map(), shown = [];
    const selBox = v => `<input type="checkbox" class="offsel" data-sel="${v.id}" title="Auswählen" ${sel.has(v.id) ? "checked" : ""}>`;
    const grpBox = (rows, title) => `<input type="checkbox" class="offgsel" data-gsel="${rows.map(r => r.id).join(",")}" title="${esc(title)}">`;
    // Ein Titel, eine oder mehrere Versionen: jede Version (720p/1080p) eine eigene Tabellenzeile – Anforderung, Gerät,
    // Status, Größe und Knopf stehen so genau bei ihrer Version; Titel und Original gelten für alle und stehen einmal links
    const row = (vs, keep, inShow) => {
      const r = vs[0], n = vs.length, anyDev = vs.some(v => v.devices.length);
      const t = inShow ? `<a href="/item/${r.item_id}"><b>E${String(r.episode_number || 0).padStart(2, "0")}</b></a> · ${esc(r.title)}` : title(r);
      const q = v => qual(v) + (v.direct ? ` <span class="hint" title="Das Original passt schon für das Gerät (Bild, Ton, Größe): es wird ohne Umwandlung heruntergeladen">Original</span>` : "");
      const sz = v => v.size ? (v.direct ? `<span class="hint" title="Originaldatei – belegt keinen zusätzlichen Platz">${fmtBytes(v.size)}</span>` : fmtBytes(v.size)) : "";
      const act = v => `${v.status === "error" ? `<button data-retry="${v.id}" title="Diese Kopie noch einmal erstellen">Nochmal</button>` : ""}<button class="danger" data-rmopt="${v.id}" ${v.direct ? `data-direct="1" title="Nur den Eintrag entfernen – die Originaldatei bleibt"` : `title="${v.status === "queued" || v.status === "running" ? `Die ${qual(v)}-Kopie wird noch nicht fertig – löschen heißt: sie wird nicht erstellt` : `Die ${qual(v)}-Kopie vom Server löschen`}"`}>${v.direct ? "Entfernen" : "Löschen"}</button>`;
      return vs.map((v, i) => {
        const req = v.requests.length ? v.requests.map(x => `<div>${esc(x.user)} <span class="hint">${when(x.requested_at)}</span></div>`).join("")
          : v.keep ? `<span class="hint">vom Admin bereitgestellt</span>` : `<span class="hint">unbekannt</span>`;
        const dev = v.devices.length ? v.devices.map(d => `<div>${esc(d.device)}${d.state && d.state !== "done" ? ` <span class="hint">· lädt</span>` : ""}</div>`).join("")
          : `<span class="hint" title="${esc(devHint)}">${anyDev ? "–" : "nicht gemeldet"}</span>`;
        return `<tr class="${i === n - 1 ? "offlast" : "offmid"}">${i ? "" : `<td rowspan="${n}" class="offt">${t}</td><td rowspan="${n}" class="offt">${orig(r)}</td>`}
          <td class="offq"><label>${selBox(v)}${q(v)}</label></td><td>${req}</td><td>${dev}</td><td>${when(lastOf(v))}</td>
          <td class="offst offst-${v.status}">${stat(v)}${v.status === "error" ? errWhy(v) : ""}</td><td>${sz(v)}</td><td>${delCell(v, keep)}</td><td class="offact">${act(v)}</td></tr>`;
      }).join("");
    };
    // Fehlergrund lesbar unter „Fehler“: die letzte Zeile der ffmpeg-Ausgabe (dort steht, was schiefging), gekürzt; ganz beim Darüberfahren
    const errWhy = r => {
      const lines = String(r.error || "").split("\n").map(s => s.trim()).filter(Boolean), last = lines[lines.length - 1] || "";
      return last ? `<div class="hint offerr" title="${esc(r.error)}">${esc(last.length > 90 ? "…" + last.slice(-89) : last)}</div>` : "";
    };
    const table = (rows, keep, inShow) => `<div class="tblwrap"><table class="tvtable dltable offtable"><tr><th>${inShow ? "Folge" : "Titel"}</th><th>Original</th><th class="offq"><label>${grpBox(rows, "Alle in dieser Liste auswählen")}Qualität</label></th><th>Angefordert von</th><th title="${esc(devHint)}">Auf Geräten</th><th>Zuletzt geladen</th><th>Status</th><th>Größe</th><th>Löschung</th><th></th></tr>
      ${byItem(rows).map(vs => row(vs, keep, inShow)).join("")}</table></div>`;
    // Zusammenfassung einer Gruppe (Serie oder Staffel) für die zugeklappte Zeile
    const summary = rows => {
      const n = s => rows.filter(r => r.status === s).length, run = rows.filter(r => r.status === "running");
      const size = rows.reduce((a, r) => a + own(r), 0);
      const devs = [...new Set(rows.flatMap(r => r.devices.map(d => d.device)))];
      const users = [...new Set(rows.flatMap(r => r.requests.map(q => q.user)))];
      const st = [n("done") === rows.length ? "alle fertig" : n("done") ? `${n("done")} fertig` : "",
        run.length ? `<span class="ok">${run.length} wird erstellt · ${Math.round(run.reduce((a, r) => a + (r.progress || 0), 0) / run.length)} %</span>` : "",
        n("queued") ? `${n("queued")} wartet` : "", n("error") ? `<span class="bad">${n("error")} Fehler</span>` : ""].filter(Boolean).join(" · ");
      const last = rows.map(lastOf).reduce((a, b) => Math.max(a, b), 0);
      const del = rows.map(r => r.delete_at || 0).filter(Boolean).sort((a, b) => a - b)[0];
      return {size, html: [st, fmtBytes(size), users.length ? esc(users.join(", ")) : "",
        devs.length ? `<span title="${esc(devs.join(", "))}">auf ${devs.length === 1 ? esc(devs[0]) : devs.length + " Geräten"}</span>` : `<span title="${esc(devHint)}">auf keinem Gerät gemeldet</span>`,
        last ? `zuletzt geladen ${when(last)}` : "", del ? `<span title="${when(del)}">Löschung ${inH(del)}</span>` : ""].filter(Boolean).join(" · ")};
    };
    const rmBtn = (rows, label) => `<button class="danger" data-rmids="${rows.map(r => r.id).join(",")}" data-rmwhat="${esc(label)}" title="${rows.some(r => r.status === "queued" || r.status === "running") ? "Fertige Kopien vom Server löschen, wartende werden nicht mehr erstellt" : "Die Kopien vom Server löschen"}">Löschen</button>`;
    const group = (key, head, rows, inner, label, cls = "") => {
      const s = summary(rows);
      const failed = rows.filter(r => r.status === "error");
      const again = failed.length ? `<button data-retry="${failed.map(r => r.id).join(",")}" title="Alle fehlgeschlagenen Kopien von ${esc(label)} noch einmal erstellen">${failed.length === 1 ? "1 Fehler" : failed.length + " Fehler"} nochmal</button>` : "";
      return `<details class="offgrp ${cls}" data-k="${esc(key)}" ${opened.has(key) ? "open" : ""}><summary>${grpBox(rows, "Alle von " + label + " auswählen")}${head}<div class="offsum"><div class="offmeta">${s.html}</div></div>${again}${rmBtn(rows, label)}</summary><div class="offin">${inner}</div></details>`;
    };
    const showsHtml = (eps, keep) => {
      const shows = new Map();
      eps.forEach(r => { const k = r.show_id || r.show_title || "?"; if (!shows.has(k)) shows.set(k, []); shows.get(k).push(r); });
      return [...shows.entries()].map(([sid, rows]) => {
        const name = rows[0].show_title || "Serie", seasons = new Map();
        rows.forEach(r => { const s = r.season_number || 0; if (!seasons.has(s)) seasons.set(s, []); seasons.get(s).push(r); });
        const sl = [...seasons.keys()].sort((a, b) => a - b), sName = s => s ? `Staffel ${s}` : "Specials";
        const eps = list => { const n = titles(list); return `${n} Folge${n === 1 ? "" : "n"}${list.length > n ? ` · ${list.length} Kopien` : ""}`; };
        const poster = rows[0].show_id ? `<img class="offposter" src="/api/items/${rows[0].show_id}/image/poster" alt="" loading="lazy" onerror="this.remove()">` : "";
        const head = sub => `${poster}<div class="offname"><b>${esc(name)}</b><div class="hint">${sub}</div></div>`;
        if (sl.length === 1)  // nur eine Staffel: gleich die Folgen
          return group(`show:${sid}`, head(`${sName(sl[0])} · ${eps(rows)}`), rows, table(rows, keep, true), `${name}, ${sName(sl[0])} (${eps(rows)})`);
        const inner = sl.map(s => group(`show:${sid}:${s}`, `<div class="offname"><b>${sName(s)}</b><div class="hint">${eps(seasons.get(s))}</div></div>`,
          seasons.get(s), table(seasons.get(s), keep, true), `${name}, ${sName(s)} (${eps(seasons.get(s))})`, "offseason")).join("");
        return group(`show:${sid}`, head(`${sl.length} Staffeln · ${eps(rows)}`), rows, inner, `${name} – alle ${eps(rows)}`);
      }).join("");
    };
    el.addEventListener("toggle", e => {
      const d = e.target; if (!d.matches || !d.matches("details.offgrp")) return;
      d.open ? opened.add(d.dataset.k) : opened.delete(d.dataset.k); keepOpen();
    }, true);
    const ids = s => String(s || "").split(",").filter(Boolean).map(Number);
    const sync = () => {
      el.querySelectorAll(".offsel").forEach(c => { c.checked = sel.has(+c.dataset.sel); });
      el.querySelectorAll(".offgsel").forEach(c => { const l = ids(c.dataset.gsel), n = l.filter(i => sel.has(i)).length; c.checked = !!l.length && n === l.length; c.indeterminate = n > 0 && n < l.length; });
      const bar = $("#offbar", el), list = [...sel].map(i => byId.get(i)).filter(Boolean);
      const q720 = shown.filter(r => r.profile === "offline720"), q1080 = shown.filter(r => r.profile === "offline1080");
      bar.hidden = !shown.length;
      bar.innerHTML = `<span class="hint">Auswählen:</span>${q720.length ? `<button data-pick="offline720">alle 720p <span class="hint">${q720.length}</span></button>` : ""}${q1080.length ? `<button data-pick="offline1080">alle 1080p <span class="hint">${q1080.length}</span></button>` : ""}
        ${list.length ? `<span class="offbarsel"><b>${list.length} ausgewählt</b> · ${fmtBytes(list.reduce((a, r) => a + own(r), 0))}</span><button class="danger" data-bulkdel="1">Auswahl löschen</button><button data-unpick="1">Auswahl aufheben</button>` : `<span class="hint">Kästchen anhaken, um mehrere auf einmal zu löschen</span>`}`;
    };
    $("#offbar", el).addEventListener("click", async e => {
      const b = e.target.closest("button"); if (!b) return;
      if (b.dataset.pick) { const l = shown.filter(r => r.profile === b.dataset.pick), all = l.every(r => sel.has(r.id)); l.forEach(r => all ? sel.delete(r.id) : sel.add(r.id)); sync(); return; }
      if (b.dataset.unpick) { sel.clear(); sync(); return; }
      const list = [...sel].map(i => byId.get(i)).filter(Boolean); if (!list.length) return;
      const direct = list.filter(r => r.direct).length;
      if (!await uiConfirm(`${list.length === 1 ? "Diese Kopie" : `Diese ${list.length} Kopien`} (${fmtBytes(list.reduce((a, r) => a + own(r), 0))}) vom Server löschen?${direct ? `\n\n${direct} davon ${direct === 1 ? "ist ein Eintrag" : "sind Einträge"} für die Originaldatei – dort wird nur der Eintrag entfernt, die Datei bleibt.` : ""}\n\nDownloads auf den Geräten bleiben.`)) return;
      b.disabled = true;
      let n = 0;
      for (const r of list) { try { await api(`/conversions/${r.id}`, {method: "DELETE"}); n++; sel.delete(r.id); } catch (err) { /* nächste */ } }
      toast(n === list.length ? (n === 1 ? "1 Kopie gelöscht" : `${n} Kopien gelöscht`) : `${n} von ${list.length} gelöscht`);
      render();
    });
    el.addEventListener("click", async e => {
      const cb = e.target.closest(".offsel,.offgsel");
      if (cb) {
        if (cb.classList.contains("offsel")) { cb.checked ? sel.add(+cb.dataset.sel) : sel.delete(+cb.dataset.sel); sync(); return; }
        e.preventDefault();  // sitzt in der Klappzeile: nicht auf-/zuklappen, Häkchen setzt sync()
        const l = ids(cb.dataset.gsel), all = l.every(i => sel.has(i));
        l.forEach(i => all ? sel.delete(i) : sel.add(i));
        setTimeout(sync);
        return;
      }
      const t = e.target.closest("[data-offtab],[data-rmids],[data-offmove],[data-retry]"); if (!t) return;
      e.preventDefault();  // der Knopf sitzt in der Klappzeile: nicht auf-/zuklappen
      if (t.dataset.offtab) { tab = t.dataset.offtab; localStorage.setItem("laterna.offtab", tab); render(); return; }
      if (t.dataset.retry) {  // „Nochmal“: fehlgeschlagene Kopien wieder in die Warteschlange
        const ids = t.dataset.retry.split(",").filter(Boolean).map(Number);
        t.disabled = true;
        try { const r = await api("/offline/retry", {method: "POST", body: {ids}}); toast(r.queued === 1 ? "1 Kopie wird noch einmal erstellt" : `${r.queued} Kopien werden noch einmal erstellt`); }
        catch (err) { toast(err.message); }
        render(); return;
      }
      if (t.dataset.offmove) {
        const mv = (await api("/offline/move").catch(() => null)) || {};
        if (!await uiConfirm(`${mv.elsewhere || "Alle"} Offline-Kopien (${fmtBytes(mv.elsewhere_size || 0)}) nach ${mv.target || "in den aktuellen Ordner"} verschieben?\n\nDas läuft im Hintergrund, eine Datei nach der anderen. Downloads auf den Handys laufen weiter.`)) return;
        t.disabled = true;
        try { await api("/offline/move", {method: "POST"}); toast("Offline-Kopien werden verschoben"); } catch (err) { toast(err.message); }
        render(); return;
      }
      const ids = t.dataset.rmids.split(",").filter(Boolean);
      if (!await uiConfirm(`${t.dataset.rmwhat}: ${ids.length === 1 ? "diese Kopie" : `alle ${ids.length} Kopien`} vom Server löschen? Downloads auf den Geräten bleiben.`)) return;
      t.disabled = true;
      for (const id of ids) await api(`/conversions/${id}`, {method: "DELETE"}).catch(() => {});
      toast(ids.length === 1 ? "Kopie gelöscht" : `${ids.length} Kopien gelöscht`);
      render();
    });
    const render = async () => {
      const [c, conv] = await Promise.all([api("/offline/copies"), api("/conversions")]);
      const other = conv.items.filter(r => r.status === "done" && !/^offline/.test(r.profile));
      const total = c.copies.reduce((n, r) => n + own(r), 0);
      const body = $("#offbody", el); if (!body) return;
      const libs = new Map();
      c.copies.forEach(r => { const k = String(r.library_id || 0); if (!libs.has(k)) libs.set(k, {name: r.library_name || "Ohne Mediathek", rows: []}); libs.get(k).rows.push(r); });
      if (tab !== "all" && !libs.has(tab)) tab = "all";
      const rows = tab === "all" ? c.copies : libs.get(tab).rows;
      const sum = list => `${list.length} Kopie${list.length === 1 ? "" : "n"} · ${fmtBytes(list.reduce((n, r) => n + own(r), 0))}`;
      const so = c.storage, store = so ? `<p class="hint offstore">Speicherort neuer Offline-Kopien: <code>${esc(so.dir)}</code>${so.own ? "" : " (gleicher Ordner wie die optimierten Versionen – mit einem eigenen Ordner, z. B. auf der NAS, lassen sich die bestehenden Kopien danach hierher verschieben)"} · ${so.free_gb} GB frei${so.ok ? "" : ` – <span class="bad">weniger als ${so.min_free_gb} GB, neue Offline-Kopien warten</span>`} · <a href="#aufgaben" style="color:var(--accent)">${so.own ? "ändern" : "eigenen Ordner festlegen"}</a></p>` : "";
      // bestehende Kopien an einem anderen Ort (z. B. nach dem Wechsel des Offline-Ordners): Knopf zum Verschieben, danach Fortschritt
      const mv = c.move, recent = mv && mv.finished_at && Date.now() / 1000 - mv.finished_at < 600;
      const moveBox = !mv ? "" : mv.running
        ? `<div class="offmove"><span class="ok">Verschiebe Offline-Kopien … ${mv.done + mv.failed} von ${mv.total}</span> <span class="hint">${esc(mv.current || "")} · ${fmtBytes(mv.bytes)} verschoben</span>
            <div class="hbt"><i style="width:${mv.total ? Math.round((mv.done + mv.failed) / mv.total * 100) : 0}%"></i></div></div>`
        : (recent ? `<p class="hint">${mv.done} von ${mv.total} Offline-Kopien verschoben${mv.failed ? `, <span class="bad">${mv.failed} fehlgeschlagen</span>` : ""}${mv.error ? ` – <span class="bad">${esc(mv.error)}</span>` : ""}</p>` : "")
          + (mv.elsewhere ? `<div class="offmove"><span>${mv.elsewhere} Offline-Kopie${mv.elsewhere === 1 ? " liegt" : "n liegen"} noch an einem anderen Ort (${fmtBytes(mv.elsewhere_size)}).</span> <button data-offmove="1">In den aktuellen Ordner verschieben</button></div>` : "");
      clearTimeout(moveTimer);
      if (mv && mv.running) moveTimer = setTimeout(() => render().catch(() => {}), 2500);  // während des Verschiebens öfter nachsehen
      const tabs = libs.size > 1 ? `<div class="segtabs offtabs"><button class="${tab === "all" ? "primary" : ""}" data-offtab="all">Alle <span class="hint">${c.copies.length}</span></button>${
        [...libs.entries()].sort((a, b) => a[1].name.localeCompare(b[1].name)).map(([k, l]) => `<button class="${tab === k ? "primary" : ""}" data-offtab="${k}">${esc(l.name)} <span class="hint">${l.rows.length}</span></button>`).join("")}</div>` : "";
      const movies = rows.filter(r => r.type !== "episode"), eps = rows.filter(r => r.type === "episode");
      body.innerHTML = `${store}${moveBox}${c.copies.length ? `<p class="hint">${c.copies.length} Kopie${c.copies.length === 1 ? "" : "n"} auf dem Server · ${fmtBytes(total)}</p>${tabs}
      ${movies.length ? `<h3 class="offh">Filme <span class="hint">${sum(movies)}</span></h3>${table(movies, c.keep_days, false)}` : ""}
      ${eps.length ? `<h3 class="offh">Serien <span class="hint">${sum(eps)}</span></h3>${showsHtml(eps, c.keep_days)}` : ""}`
      : `<div class="empty">Keine Offline-Kopien auf dem Server. Sie entstehen, wenn jemand in der Handy/Tablet-App „Offline verfügbar“ wählt.</div>`}
      ${other.length ? `<h3 style="margin-top:2em">Weitere optimierte Versionen</h3>${convTable(other, true)}` : ""}`;
      byId = new Map(c.copies.map(r => [r.id, r]));
      shown = rows;
      [...sel].forEach(i => { if (!byId.has(i)) sel.delete(i); });  // inzwischen gelöscht
      sync();
      el.querySelectorAll("[data-rmopt]").forEach(b => b.onclick = async () => { if (!await uiConfirm(b.dataset.direct ? "Diesen Eintrag entfernen? Die Originaldatei in der Mediathek bleibt, Downloads auf den Geräten auch." : "Diese Kopie vom Server löschen? Downloads auf den Geräten bleiben.")) return; await api(`/conversions/${b.dataset.rmopt}`, {method: "DELETE"}); render(); });
    };
    await render();
    timers.push(setInterval(() => render().catch(() => {}), 15000));
  };

  // Abspiel-Check: Dateien, die sich nicht abspielen lassen (ISO, kaputt, abgebrochen) – schnell aus den Scan-Daten,
  // gründlich im Hintergrund (Anfang und Ende jeder Datei anspielen)
  // Intro & Abspann: status of the detection (runs after every scan) and what was found per show
  // ---- Wechselnde Bilder: every few days another poster/background per title (like the big streaming services)
  SECTIONS.wechselbilder = async el => {
    const KIND_TXT = {poster: "Poster", backdrop: "Hintergrund"};
    const img = (p, kind) => p.startsWith("http") ? p : `https://image.tmdb.org/t/p/${kind === "poster" ? "w185" : "w300"}${p}`;
    let d = await api("/artrotate"), v = d.values;
    let kind = (v.art_rotate_kinds.split(",").filter(Boolean)[0]) || "poster", q = "", only = "", offset = 0, timer = 0;
    const libsOn = () => v.art_rotate_libs.split(",").filter(Boolean);
    el.innerHTML = `<p class="hint">Wie bei den großen Streaming-Diensten: Filme und Serien zeigen alle paar Tage ein anderes Poster bzw. einen anderen Hintergrund – auf der Startseite, in der Mediathek, auf der Seite des Titels und auf allen Geräten. Laterna wechselt unter den Bildern, die du je Titel unten anhakst; Titel ohne eigene Auswahl nehmen auf Wunsch die ersten Bilder von TMDB. Bilder, die du im Bilder-Dialog nur für jetzt gewählt hast, bleiben fest.</p>
      <div class="settings wbset">
        <label class="frow-check"><input type="checkbox" id="wb_on"> Wechselnde Bilder einschalten</label>
        <div class="frow-inline"><label for="wb_days">Neues Bild alle</label><input id="wb_days" type="number" min="1" max="365" style="width:6em"> <span>Tage</span></div>
        <div class="frow-inline"><label for="wb_count">Bilder je Titel (Anzahl)</label><input id="wb_count" type="number" min="2" max="20" style="width:6em"></div>
        <div class="frow"><label>Was wechselt</label><div class="wbchips">${Object.entries(KIND_TXT).map(([k, l]) => `<label class="frow-check"><input type="checkbox" data-wbkind="${k}"> ${l}</label>`).join("")}</div></div>
        <div class="frow"><label>Mediatheken</label><div class="wbchips">${d.libraries.map(l => `<label class="frow-check"><input type="checkbox" data-wblib="${l.id}"> ${esc(l.name)}</label>`).join("") || '<span class="muted">Keine Film- oder Serien-Mediathek.</span>'}</div>
          <p class="hint">Nur die angehakten wechseln – und nur sie stehen unten in der Auswahl. Was du bei einer Mediathek angehakt hast, bleibt gespeichert, auch wenn du sie hier ab- und wieder anwählst.</p></div>
        <label class="frow-check"><input type="checkbox" id="wb_auto"> Titel ohne eigene Auswahl: die ersten Bilder von TMDB verwenden</label>
        <div class="row"><button class="primary" id="wb_save">Speichern</button><button id="wb_run">Jetzt wechseln</button><button id="wb_restore" title="Jeder Titel bekommt wieder sein Standardbild">Alle auf Standard zurück</button></div>
        <p class="hint" id="wb_status"></p>
      </div>
      <h3 class="fhead">Bilder je Titel auswählen</h3>
      <div class="row wbtools"><span class="arttabs" id="wb_kinds"></span><input id="wb_q" placeholder="Titel suchen …" style="flex:1 1 14em"><label class="frow-check"><input type="checkbox" id="wb_only"> nur mit Auswahl</label></div>
      <div id="wb_list"></div>`;
    const fill = () => {
      $("#wb_on", el).checked = v.art_rotate; $("#wb_days", el).value = v.art_rotate_days; $("#wb_count", el).value = v.art_rotate_count; $("#wb_auto", el).checked = v.art_rotate_auto;
      el.querySelectorAll("[data-wbkind]").forEach(c => c.checked = v.art_rotate_kinds.split(",").includes(c.dataset.wbkind));
      el.querySelectorAll("[data-wblib]").forEach(c => c.checked = libsOn().includes(c.dataset.wblib));
    };
    const st = s => {
      const box = $("#wb_status", el);
      if (s.running) { box.innerHTML = `⏳ <b>${s.mode === "restore" ? "Stelle Standardbilder wieder her" : "Wechsle Bilder"}:</b> ${s.done} von ${s.total}${s.current ? ` · ${esc(s.current)}` : ""}`; clearTimeout(timer); timer = setTimeout(poll, 2000); return; }
      box.innerHTML = (s.last ? `Zuletzt gewechselt: ${fmtDate(s.last)}` : "Noch nie gewechselt") + (s.next ? ` · nächster Wechsel: ${fmtDate(s.next)}` : "") + (s.finished_at ? ` · ${s.changed} Bild${s.changed === 1 ? "" : "er"} beim letzten Lauf` : "");
    };
    const poll = async () => { if (!el.isConnected) return; try { d = await api("/artrotate"); st(d.status); } catch (e) { /* next time */ } };
    const collect = () => ({
      art_rotate: $("#wb_on", el).checked, art_rotate_days: +$("#wb_days", el).value || 7, art_rotate_count: +$("#wb_count", el).value || 5, art_rotate_auto: $("#wb_auto", el).checked,
      art_rotate_kinds: [...el.querySelectorAll("[data-wbkind]:checked")].map(c => c.dataset.wbkind).join(","),
      art_rotate_libs: [...el.querySelectorAll("[data-wblib]:checked")].map(c => c.dataset.wblib).join(","),
    });
    const save = async () => {
      const r = await api("/server/settings", {method: "POST", body: collect()});
      Object.keys(v).forEach(k => { if (k in r.values) v[k] = r.values[k]; });
      fill(); tabs(); offset = 0; list();
    };
    $("#wb_save", el).onclick = async () => { try { await save(); toast("Gespeichert"); poll(); } catch (e) { toast(e.message); } };
    // libraries and kinds also filter the list below: take effect at once (saved too, so nothing is lost)
    el.querySelectorAll("[data-wblib],[data-wbkind]").forEach(c => c.onchange = () => save().catch(e => toast(e.message)));
    const run = async mode => {
      if (mode === "restore" && !await uiConfirm("Alle Titel bekommen wieder ihr Standardbild. Die Auswahl je Titel bleibt gespeichert.")) return;
      try { st(await api(`/artrotate/run?mode=${mode}`, {method: "POST"})); toast(mode === "restore" ? "Standardbilder werden wiederhergestellt" : "Bilder werden gewechselt"); }
      catch (e) { toast(e.message); }
    };
    $("#wb_run", el).onclick = () => run("rotate");
    $("#wb_restore", el).onclick = () => run("restore");
    const tabs = () => {
      const ks = v.art_rotate_kinds.split(",").filter(Boolean);
      if (!ks.includes(kind)) kind = ks[0] || "poster";
      $("#wb_kinds", el).innerHTML = ks.map(k => `<button type="button" data-k="${k}" class="${k === kind ? "on" : ""}">${KIND_TXT[k]}</button>`).join("");
      $("#wb_kinds", el).querySelectorAll("button").forEach(b => b.onclick = () => { kind = b.dataset.k; tabs(); offset = 0; list(); });
    };
    let qTimer = 0;
    $("#wb_q", el).oninput = e => { clearTimeout(qTimer); qTimer = setTimeout(() => { q = e.target.value; offset = 0; list(); }, 300); };
    $("#wb_only", el).onchange = e => { only = e.target.checked ? "chosen" : ""; offset = 0; list(); };
    const box = $("#wb_list", el);
    const list = async () => {
      if (!libsOn().length) { box.innerHTML = '<p class="muted">Oben mindestens eine Mediathek anhaken.</p>'; return; }
      if (!v.art_rotate_kinds) { box.innerHTML = '<p class="muted">Oben Poster und/oder Hintergrund anhaken.</p>'; return; }
      const r = await api(`/artrotate/titles?libs=${libsOn().join(",")}&kind=${kind}&q=${encodeURIComponent(q)}&only=${only}&offset=${offset}&limit=24`);
      box.innerHTML = (r.titles.map(t => {
        const pool = (t.pool[kind] || []);
        return `<details class="wbtitle" data-id="${t.id}"><summary>${t.poster_url ? `<img src="${t.poster_url}" alt="">` : ""}<b>${esc(t.title)}</b>${t.year ? ` <span class="muted">(${t.year})</span>` : ""}
          <span class="hint wbcount">${pool.length ? `${pool.length} von ${v.art_rotate_count} gewählt` : (v.art_rotate_auto ? "automatisch (TMDB)" : "keine Auswahl")}</span>${(t.manual || []).includes(kind) ? ' <span class="tag" title="Im Bilder-Dialog nur für jetzt gewählt – wechselt nicht">fest</span>' : ""}
          <span class="wbpool">${pool.slice(0, 8).map(p => `<img src="${esc(img(p, kind))}" alt="" class="${kind}">`).join("")}</span></summary><div class="wbgrid">Lade Bilder …</div></details>`;
      }).join("") || '<p class="muted">Keine Titel gefunden.</p>')
        + (r.total > 24 ? `<div class="row wbpages"><button type="button" data-off="${offset - 24}" ${offset ? "" : "disabled"}>‹ Zurück</button><span class="hint">${offset + 1}–${Math.min(offset + 24, r.total)} von ${r.total}</span><button type="button" data-off="${offset + 24}" ${offset + 24 < r.total ? "" : "disabled"}>Weiter ›</button></div>` : "");
      box.querySelectorAll("[data-off]").forEach(b => b.onclick = () => { offset = Math.max(0, +b.dataset.off); list(); box.scrollIntoView({block: "start"}); });
      box.querySelectorAll("details.wbtitle").forEach(det => det.ontoggle = () => { if (det.open && !det.dataset.loaded) openTitle(det, r.titles.find(t => t.id === +det.dataset.id)); });
    };
    // the pictures of one title are only loaded when it is opened (many titles at once would be far too many pictures)
    const openTitle = async (det, t) => {
      det.dataset.loaded = "1";
      const grid = $(".wbgrid", det);
      let ch; try { ch = await api(`/items/${t.id}/artwork`); } catch (e) { grid.textContent = e.message; return; }
      const all = ch[kind === "poster" ? "posters" : "backdrops"] || [];
      let pool = [...(t.pool[kind] || [])];
      const draw = () => {
        grid.innerHTML = all.length ? `<p class="hint">Bis zu ${v.art_rotate_count} anhaken – Laterna wechselt unter ihnen. Wird sofort gespeichert.</p><div class="artgrid ${kind}">${all.map(x => `<label class="wbpick ${pool.includes(x.path) ? "on" : ""}"><input type="checkbox" value="${esc(x.path)}" ${pool.includes(x.path) ? "checked" : ""}><img src="${esc(x.thumb)}" alt="" loading="lazy">${x.src && x.src !== "TMDB" ? `<i class="wbsrc">${esc(x.src)}</i>` : ""}</label>`).join("")}</div>`
          : '<p class="muted">Für diesen Titel gibt es keine Bilder zur Auswahl.</p>';
        grid.querySelectorAll("input[type=checkbox]").forEach(c => c.onchange = async () => {
          const next = c.checked ? [...pool, c.value] : pool.filter(p => p !== c.value);
          if (next.length > v.art_rotate_count) { c.checked = false; toast(`Höchstens ${v.art_rotate_count} Bilder je Titel`); return; }
          try { pool = (await api(`/items/${t.id}/artpool`, {method: "POST", body: {kind, paths: next}})).paths; t.pool[kind] = pool; }
          catch (e) { c.checked = !c.checked; toast(e.message); return; }
          c.closest(".wbpick").classList.toggle("on", c.checked);
          $(".wbcount", det).textContent = pool.length ? `${pool.length} von ${v.art_rotate_count} gewählt` : (v.art_rotate_auto ? "automatisch (TMDB)" : "keine Auswahl");
          $(".wbpool", det).innerHTML = pool.slice(0, 8).map(p => `<img src="${esc(img(p, kind))}" alt="" class="${kind}">`).join("");
        });
      };
      draw();
    };
    fill(); tabs(); st(d.status); list();
  };

  SECTIONS.introabspann = async el => {
    el.innerHTML = `<p class="hint">Laterna erkennt bei Serien Intro, Abspann und Rückblick („Bisher bei …“) selbst: Die Folgen einer Staffel haben dieselbe Musik am Anfang und am Ende, Laterna vergleicht sie. Daraus werden „Intro überspringen“, „Abspann überspringen“ und „Nächste Folge“ auf allen Geräten. Die Erkennung läuft nach jedem Scan für neue Folgen; einzelne Serien lassen sich unten in der Liste mit „Neu erkennen“ noch einmal prüfen.</p>
      <div id="sgbody"></div>`;
    const body = $("#sgbody", el);
    const pct = (n, of) => of ? Math.round(n / of * 100) + " %" : "–";
    const opened = {now: false, open: false, done: false};  // closed until the user opens one (kept while the page refreshes)
    let d = null, q = "", timer = 0, showPct = 0;
    const asked = new Set(), said = new Map();  // shows started with "Neu erkennen" here / what came out of it, shown in the row
    const waits = s => asked.has(s.id) || (((d || {}).state || {}).asked || []).includes(s.id);
    const outcome = r => r.error ? {bad: true, text: r.error} : {bad: r.unread > 0, text: `${r.unread ? `${r.unread} Datei${r.unread === 1 ? "" : "en"} nicht lesbar` : r.same ? "✓ Geprüft, Ergebnis unverändert" : "✓ Neu erkannt"} · Intro ${r.intro}, Abspann ${r.credits}${r.recap ? `, Rückblick ${r.recap}` : ""}`};
    const again = async id => {
      asked.add(id); said.delete(id); draw();
      try {
        const {ticket} = await api(`/items/${id}/segments/detect`, {method: "POST"});
        let r, n = 0;
        do { await new Promise(z => setTimeout(z, n++ < 10 ? 700 : 3000)); if (!el.isConnected) return; r = await api(`/items/${id}/segments/result?ticket=${ticket}`); if (n % 4 === 1 && !r.done) load(); } while (!r.done);
        said.set(id, outcome(r));
      } catch (e) { said.set(id, {bad: true, text: e.message}); }
      asked.delete(id);
      await load();
    };
    const table = (list, st, none = "Keine.") => list.length ? `<div class="tblwrap"><table class="ldtbl"><tr><th>Serie</th><th>Folgen</th><th>Intro</th><th>Abspann</th><th>Rückblick</th><th>Offen</th><th>Zuletzt</th><th></th></tr>
        ${list.map(s => `<tr${st.running && st.show === s.title ? ' class="sgnow"' : ""}><td><a href="/item/${s.id}">${esc(s.title)}</a>${st.running && st.show === s.title ? ` <span class="ok">· läuft ${showPct} %</span>` : ""}</td><td>${s.episodes}</td>
          <td>${s.intro} <span class="hint">${pct(s.intro, s.episodes)}</span></td><td>${s.credits} <span class="hint">${pct(s.credits, s.episodes)}</span></td><td>${s.recap || ""}</td>
          <td>${s.open ? `<span class="warn">${s.open}</span>` : "–"}${s.single ? ` <span class="hint" title="Allein in ihrer Staffel – es gibt keine zweite Folge zum Vergleichen">· ${s.single} einzeln</span>` : ""}</td><td class="hint">${s.checked ? new Date(s.checked * 1000).toLocaleDateString("de-AT") : ""}</td><td><button class="sgre" data-id="${s.id}"${s.blocked ? ` disabled title="Die Freigabe „${esc(s.blocked)}“ ist nicht verbunden – zuerst beheben"` : waits(s) ? ' disabled title="Kommt als Nächstes dran"' : ' title="Alle Folgen dieser Serie noch einmal vergleichen (bisherige Ergebnisse werden ersetzt)"'}>${waits(s) ? (st.running && st.show === s.title ? "Läuft …" : "Vorgemerkt") : "Neu erkennen"}</button>${said.has(s.id) ? `<div class="sgsaid ${said.get(s.id).bad ? "warn" : "ok"}">${esc(said.get(s.id).text)}</div>` : ""}</td></tr>`).join("")}</table></div>` : `<p class="hint">${q ? "Keine Serie mit diesem Namen." : none}</p>`;
    const draw = () => {
      const st = d.state || {}, t = d.totals, done = t.episodes - t.open - (t.single || 0);
      const inShow = st.steps ? Math.min(0.99, (st.step || 0) / st.steps) : 0;  // share of the current show already listened to
      showPct = Math.round(inShow * 100);
      const allPct = st.total ? Math.round((st.done + inShow) / st.total * 100) : 0;
      const hit = s => !q || s.title.toLowerCase().includes(q);
      const now = st.running ? d.shows.filter(s => s.title === st.show && hit(s)) : [];
      const open = d.shows.filter(s => s.open && hit(s) && !now.includes(s));
      const fin = d.shows.filter(s => !s.open && hit(s) && !now.includes(s));
      const sec = (k, label, list, extra = "", none) => `<details class="sgsec" data-k="${k}"${opened[k] || (q && list.length) ? " open" : ""}><summary><b>${label}</b> <span class="hint">${list.length} Serie${list.length === 1 ? "" : "n"}</span>${extra}</summary>${table(list, st, none)}</details>`;
      const openAll = d.shows.filter(s => s.open), openBlocked = openAll.length && openAll.every(s => s.blocked);
      body.innerHTML = `${shareNote(d.shows.filter(s => s.blocked).map(s => s.blocked))}<div class="sgstat">${st.running
        ? `<p><b>⏳ Erkennung läuft:</b> ${esc(st.show || "")} <span class="hint">· ${showPct} % dieser Serie · Serie ${Math.min(st.done + 1, st.total || 1)} von ${st.total || 1}${st.total > 1 ? ` · gesamt ${allPct} %` : ""}</span></p><div class="hbt" style="max-width:420px"><i style="width:${allPct}%"></i></div>`
        : t.open ? `<p>${t.open} Folge${t.open === 1 ? "" : "n"} in ${t.open_shows} Serie${t.open_shows === 1 ? "" : "n"} noch nicht untersucht (läuft nach dem nächsten Scan). <button id="sgrun"${openBlocked ? ' disabled title="Die offenen Folgen liegen auf einer Freigabe, die nicht verbunden ist"' : ""}>Jetzt erkennen</button></p>`
        : t.episodes ? `<p class="ok">✓ Alle Folgen sind untersucht.</p>` : `<p class="muted">Noch keine Serien in den Mediatheken.</p>`}</div>
      ${t.episodes ? `<p><b>${done}</b> von ${t.episodes} Folgen untersucht (${pct(done, t.episodes)}) · Intro bei <b>${t.intro}</b> · Abspann bei <b>${t.credits}</b> · Rückblick bei <b>${t.recap}</b> <span class="hint">· ${t.shows} Serien</span></p>
      <details class="sginfo"><summary>ℹ Was bedeuten die Prozentzahlen?</summary><div class="sgcards">
        <section class="ok"><h4>Was die Zahlen sagen</h4><ul><li><b>„Fertig untersucht“:</b> Jede Folge wurde einmal geprüft.</li><li><b>Prozentzahl:</b> Bei so vielen Folgen wurde wirklich ein Intro bzw. Abspann gefunden.</li><li>Unter 100 % ist oft richtig so.</li></ul></section>
        <section class=""><h4>Warum ein Intro fehlen kann</h4><ul><li>Die Serie hat kein Intro mit Musik, nur eine kurze Titeleinblendung.</li><li>Es kommt erst nach einer langen Szene. Gesucht wird in den ersten 8 Minuten.</li><li>Einzelne Folgen weichen ab: Pilotfolge, Doppelfolge, Special oder Finale.</li></ul></section>
        <section class="warn"><h4>Warum ein Abspann fehlen kann</h4><ul><li>Er hat jedes Mal andere Musik oder ist nur Schrift.</li><li>Die Folgen stammen aus verschiedenen Quellen, und die Musik stimmt nicht genau überein. Das kann auch beim Intro passieren.</li></ul></section>
        <section class="fix"><h4>Zu wenig gefunden?</h4><ul><li>Weißt du, dass die Serie ein Intro hat, prüf sie mit <b>„Neu erkennen“</b> noch einmal.</li></ul></section></div></details>
      ${t.single ? `<p class="hint">${t.single} Folge${t.single === 1 ? " ist" : "n sind"} allein in ihrer Staffel: Laterna erkennt Intro und Abspann durch den Vergleich mit den anderen Folgen der Staffel, hier gibt es keine. Kommt eine zweite Folge dazu, wird die Staffel automatisch untersucht.</p>` : ""}
      ${sec("now", "Gerade untersucht", now, now.length ? ` <span class="hint">· ${now.reduce((n, s) => n + s.episodes, 0)} Folgen${now.reduce((n, s) => n + s.open, 0) ? `, davon ${now.reduce((n, s) => n + s.open, 0)} offen` : ""}</span>` : "", "Gerade läuft keine Erkennung – sie startet nach jedem Scan für neue Folgen oder mit „Jetzt erkennen“.")}
      ${sec("open", "Offen", open, open.length ? ` <span class="hint">· ${open.reduce((n, s) => n + s.open, 0)} Folgen</span>` : "")}
      ${sec("done", "Fertig untersucht", fin)}` : ""}`;
      body.querySelectorAll("details.sgsec").forEach(x => x.ontoggle = () => { if (!q) opened[x.dataset.k] = x.open; });
      body.querySelectorAll(".sgre").forEach(x => x.onclick = () => again(+x.dataset.id));
      const b = $("#sgrun", body);
      if (b) b.onclick = async () => { b.disabled = true; await api("/admin/segments/run", {method: "POST"}); clearTimeout(timer); timer = setTimeout(load, 1500); };
    };
    const load = async () => {
      if (!el.isConnected) return;
      d = await api("/admin/segments");
      draw();
      clearTimeout(timer);
      if ((d.state || {}).running) timer = setTimeout(load, 5000);
    };
    const box = document.createElement("input");
    Object.assign(box, {type: "search", placeholder: "Serie suchen …", className: "sgsearch"});
    box.oninput = () => { q = box.value.trim().toLowerCase(); if (d) draw(); };
    body.before(box);
    await load();
  };

  SECTIONS.abspielcheck = async el => {
    let filter = "all", timer = 0;
    const mine = new Set();  // „Erneut prüfen“ hier gedrückt: das Ergebnis wird gemeldet
    el.innerHTML = `<p class="hint">Findet Dateien, die sich nicht oder nicht richtig abspielen lassen: Disc-Abbilder (ISO), beschädigte und abgebrochene Downloads, Dateien ohne Bild oder Ton. Die schnelle Prüfung nutzt die Daten des letzten Scans. Die gründliche spielt jede Datei am Anfang und am Ende kurz an und misst, wo Bild und Ton wirklich aufhören – das findet auch Dateien, die mitten im Film abbrechen, dauert bei großen Mediatheken aber Stunden (läuft im Hintergrund, schon geprüfte Dateien werden übersprungen, solange sie sich nicht ändern).</p><div id="pcbody"><div class="empty">Prüfe …</div></div>`;
    const body = $("#pcbody", el);
    const name = r => r.type === "episode" ? `<b>${esc(r.show_title || "")}</b> <span class="hint">S${String(r.season_number || 0).padStart(2, "0")}E${String(r.episode_number || 0).padStart(2, "0")} · ${esc(r.title)}</span>` : `<b>${esc(r.title)}</b>`;
    const render = async () => {
      const [d, al] = await Promise.all([api("/playcheck"), api("/admin/alerts").catch(() => ({shares: []}))]);
      if (!document.body.contains(body)) return;
      const shareBad = al.shares.filter(p => p.libraries.length).map(p => p.name);
      const noDeep = shareBad.length ? ` disabled title="Die Freigabe „${esc(shareBad[0])}“ ist nicht verbunden – zuerst beheben"` : "";
      const dp = d.deep, counts = {}, open = d.items.filter(r => !r.ignored), hidden = d.items.length - open.length;
      open.forEach(r => r.problems.forEach(p => counts[p.kind] = (counts[p.kind] || 0) + 1));
      if (filter !== "all" && filter !== "ignored" && !counts[filter]) filter = "all";
      if (filter === "ignored" && !hidden) filter = "all";
      const rows = filter === "ignored" ? d.items.filter(r => r.ignored) : filter === "all" ? open : open.filter(r => r.problems.some(p => p.kind === filter));
      const run = dp.running ? `<div class="offmove"><span class="ok">Gründliche Prüfung läuft … ${dp.done} von ${dp.total}</span> ${dp.skipped ? `<span class="hint">${dp.skipped} schon geprüft, übersprungen${dp.current ? " |" : ""}</span>` : ""}${dp.current ? ` <span class="bad">Jetzt:</span> <span class="hint">${esc(dp.current)}</span>` : ""}<div class="hbt"><i style="width:${dp.total ? Math.round(dp.done / dp.total * 100) : 0}%"></i></div><button data-pcstop="1">Anhalten</button></div>`
        : `<div class="row" style="gap:.5em;flex-wrap:wrap;margin:.6em 0">${shareNote(shareBad)}<button class="primary" data-pcdeep="new"${noDeep}>Gründlich prüfen${d.deep_checked ? " (nur neue/geänderte)" : ""}</button>${d.deep_checked ? `<button data-pcdeep="all"${noDeep}>Alles noch einmal</button>` : ""}<span class="hint">${d.deep_checked} von ${d.total} Dateien gründlich geprüft${dp.finished_at ? ` · zuletzt ${new Date(dp.finished_at * 1000).toLocaleString("de-AT", {day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"})}` : ""}</span></div>`;
      const chips = d.items.length ? `<div class="segtabs offtabs"><button class="${filter === "all" ? "primary" : ""}" data-pcf="all">Alle <span class="hint">${open.length}</span></button>${Object.keys(counts).map(k => `<button class="${filter === k ? "primary" : ""}" data-pcf="${k}">${esc(d.reasons[k])} <span class="hint">${counts[k]}</span></button>`).join("")}${hidden ? `<button class="${filter === "ignored" ? "primary" : ""}" data-pcf="ignored">✓ Als in Ordnung markiert <span class="hint">${hidden}</span></button>` : ""}</div>` : "";
      const clock = s => `${Math.floor(s / 3600)}:${String(Math.floor(s / 60) % 60).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
      const atOf = r => (r.problems.find(p => p.at != null) || {}).at;
      const where = p => p.at == null ? "" : `<div class="pcwhere">Stelle: ${p.at ? `ab ${clock(p.at)}` : "gleich am Anfang (0:00:00–0:00:15)"}</div>`;
      const re = d.rechecks || {}, busy = Object.values(re).some(x => x.state !== "done");
      const ago = s => s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${s % 60} s`;
      const reState = r => { const x = re[r.id];
        return !x ? (r.checked_at ? `<div class="pcre hint">Zuletzt geprüft: ${new Date(r.checked_at * 1000).toLocaleString("de-AT", {dateStyle: "short", timeStyle: "short"})}</div>` : "")
          : x.state === "waiting" ? `<div class="pcre">⏳ Wartet – vorher wird noch eine andere Datei geprüft</div>`
          : x.state === "running" ? `<div class="pcre">⏳ Wird gerade geprüft … seit ${ago(x.seconds)} <span class="hint">(kann auf einem langsamen NAS einige Minuten dauern)</span></div>`
          : `<div class="pcre warn">${esc(x.message.startsWith("Noch immer") ? x.same ? "Gerade neu geprüft: Ergebnis unverändert." : "Gerade neu geprüft: neues Ergebnis, siehe oben." : x.message)}</div>`; };
      const gone = Object.entries(re).filter(([id, x]) => x.state === "done" && x.ok && !open.some(r => r.id === +id));
      for (const id of [...mine]) { const x = re[id]; if (x && x.state === "done") { mine.delete(id); toast(`${x.name}: ${x.message}`); } }
      const acts = r => `<a href="/play/${r.id}${atOf(r) != null ? `?t=${atOf(r)}` : ""}" target="_blank" rel="noopener"><button title="In einem neuen Tab abspielen${atOf(r) != null ? " – direkt an der gemeldeten Stelle" : ""}">▶ ${atOf(r) ? `Ab ${clock(atOf(r))} abspielen` : atOf(r) === 0 ? "Von Anfang abspielen" : "Abspielen"}</button></a>
        <button data-pcact="recheck" data-id="${r.id}" title="Diese Datei jetzt noch einmal gründlich prüfen, z. B. nachdem du sie ersetzt hast"${re[r.id] && re[r.id].state !== "done" ? " disabled" : ""}>${re[r.id] && re[r.id].state !== "done" ? "Prüfe …" : "Erneut prüfen"}</button>
        ${r.arr ? `<button class="danger" data-pcact="redownload" data-id="${r.id}" data-arr="${esc(r.arr)}" title="${esc(r.arr)} löscht diese Datei und sucht sofort einen neuen Download">Neu laden über ${esc(r.arr)}</button>` : ""}
        <button class="${r.ignored ? "" : "pcok"}" data-pcact="${r.ignored ? "unignore" : "ignore"}" data-id="${r.id}" title="${r.ignored ? "Wieder als Problem in die Liste nehmen" : "Die Datei läuft – als geprüft und in Ordnung merken. Sie verschwindet aus der Liste; ändert sich die Datei, wird sie wieder geprüft."}">${r.ignored ? "Doch nicht in Ordnung" : "✓ In Ordnung"}</button>`;
      body.innerHTML = `${run}${gone.map(([, x]) => `<p class="ok">✓ ${esc(x.name)}: neu geprüft, in Ordnung – nicht mehr in der Liste.</p>`).join("")}${filter === "tail" && rows.length > 1 ? `<p><button class="pcokall" data-pctails="1">✓ Alle ${rows.length} mit „Ende ohne Bild“ als in Ordnung markieren</button></p>` : ""}${d.items.length ? `<p class="hint">${open.length} von ${d.total} Dateien mit Problemen${hidden ? ` · ${hidden} von dir als in Ordnung markiert` : ""}</p>${chips}
        ${rows.length ? `<div class="tblwrap"><table class="tvtable offtable pctable"><tr><th>Titel</th><th>Problem und was du tun kannst</th></tr>
        ${rows.map(r => `<tr><td><a href="/item/${r.id}">${name(r)}</a><div class="hint">${esc(r.library)} · ${fmtBytes(r.size)}</div>
          <div class="pcfile"><code class="pcpath" title="${esc(r.path)}">${esc(r.path.split("/").pop())}</code> <button class="pccopy" data-pccopy="${esc(r.path)}" title="Vollständigen Pfad kopieren">Pfad</button></div></td>
          <td>${r.problems.map(p => `<div class="pcprob"><span class="${p.kind === "unchecked" ? "muted" : p.kind === "tail" ? "warn" : "bad"}" title="${esc(p.hint)}">${esc(p.label)}</span>${p.text ? `<div class="pctext">${esc(p.text)}</div>` : ` <span class="hint">– ${esc(p.hint)}</span>`}${where(p)}<div class="pctodo">${esc(p.todo || p.hint)}</div>${p.detail ? `<details class="pctech"><summary>Technische Meldung</summary><code>${esc(p.detail)}</code></details>` : ""}</div>`).join("")}
          ${reState(r)}<div class="pcacts">${acts(r)}</div></td></tr>`).join("")}</table></div>` : ""}
        <p class="hint">„Neu laden“ löscht die Datei über Radarr/Sonarr (landet in deren Papierkorb, falls dort eingerichtet) und lässt sofort nach einem Ersatz suchen – nur wenn Radarr/Sonarr genau diese Datei führen. Ersetzte oder geänderte Dateien prüft Laterna von selbst neu.</p>`
        : `<div class="empty"><b>✓</b>Keine Probleme gefunden${d.deep_checked < d.total ? " – für beschädigte Dateien mitten im Film „Gründlich prüfen“ starten." : "."}</div>`}`;
      clearTimeout(timer);
      if (dp.running || busy) timer = setTimeout(() => render().catch(() => {}), busy ? 2000 : 4000);
    };
    el.addEventListener("click", async e => {
      const t = e.target.closest("[data-pcf],[data-pctails],[data-pcdeep],[data-pcstop],[data-pccopy],[data-pcact]"); if (!t) return;
      if (t.dataset.pcf) { filter = t.dataset.pcf; render(); return; }
      if (t.dataset.pctails) {
        const d = await api("/playcheck"), ids = d.items.filter(r => !r.ignored && r.problems.every(p => p.kind === "tail")).map(r => r.id);
        if (!ids.length || !await uiConfirm(`${ids.length} Dateien als in Ordnung markieren?\n\nNur ganz am Schluss fehlt das Bild, der Ton läuft weiter. Sie verschwinden aus der Liste und lassen sich unter „Als in Ordnung markiert“ zurückholen.`, {ok: "Markieren"})) return;
        t.disabled = true;
        try { for (const id of ids) await api(`/playcheck/${id}`, {method: "POST", body: {action: "ignore"}}); toast(`${ids.length} Dateien als in Ordnung markiert`); } catch (err) { toast(err.message); }
        return render();
      }
      if (t.dataset.pcact) {
        const a = t.dataset.pcact;
        if (a === "redownload" && !await uiConfirm(`${t.dataset.arr} löscht diese Datei und sucht sofort einen neuen Download.\n\nBis der Ersatz da ist, ist der Titel nicht abspielbar. Fortfahren?`)) return;
        const label = t.textContent; t.disabled = true; if (a === "recheck") t.textContent = "Prüfe …";
        try { const r = await api(`/playcheck/${t.dataset.id}`, {method: "POST", body: {action: a}}); if (a === "recheck") mine.add(t.dataset.id); else toast(r.message); }
        catch (err) { toast(err.message); t.disabled = false; t.textContent = label; return; }
        render(); return;
      }
      if (t.dataset.pccopy) { try { await navigator.clipboard.writeText(t.dataset.pccopy); toast("Pfad kopiert"); } catch (err) { await uiPrompt("Pfad:", t.dataset.pccopy); } return; }
      t.disabled = true;
      try {
        if (t.dataset.pcstop) { await api("/playcheck/deep", {method: "DELETE"}); toast("Prüfung wird angehalten"); }
        else { await api("/playcheck/deep", {method: "POST", body: {all: t.dataset.pcdeep === "all"}}); toast("Gründliche Prüfung gestartet – läuft im Hintergrund weiter"); }
      } catch (err) { toast(err.message); }
      render();
    });
    await render();
  };

  // Anfragen aus „Suche & Anfragen“: Admins geben frei / lehnen ab und stellen ein, wer direkt anfordern darf
  SECTIONS.anfragen = async el => {
    const d = await api("/requests"), kindName = {movie: "Film", tv: "Serie", music: "Künstler"};
    const st = r => ({pending: "<span class='bad'>wartet auf Freigabe</span>", approved: "<span class='ok'>angefordert</span>", declined: "abgelehnt"})[r.status] || esc(r.status);
    const modes = [["approve", "Anfragen zur Freigabe (du entscheidest)"], ["off", "Niemand außer dir darf anfragen"]];
    el.innerHTML = `<p class="hint">Filme, Serien und Musik findest du über die normale Suche: unter den Treffern steht „Nicht in Laterna – anfordern“.${d.admin ? " Sofort geladen wird nur, was du als Hauptadmin anforderst. Alle anderen – auch Admins anderer Haushalte und Unterkonten – stellen eine Anfrage, auch über Seerr; erst wenn du sie freigibst, geht sie an Seerr bzw. Radarr/Sonarr/Lidarr. Wer gar nicht suchen und anfragen darf, stellst du je Benutzer unter Benutzer › Zugriff ein." : " Was du anfragst, gibt der Admin frei."}</p>
      ${d.admin ? `<label>Anfragen der anderen Benutzer</label><select id="rqmode">${modes.map(([k, l]) => `<option value="${k}" ${d.mode === k ? "selected" : ""}>${l}</option>`).join("")}</select>` : ""}
      ${d.admin && d.seerr ? `<label style="color:inherit;margin-top:1em;display:flex;gap:.5em;align-items:flex-start"><input type="checkbox" id="rqseerr" ${d.seerr_no_autoapprove ? "checked" : ""} style="min-width:0;width:auto;margin-top:.25em"> <span>In Seerr „Auto-Approve“ für alle außer dir ausschalten (empfohlen)<span class="hint" style="display:block">Auch wer direkt auf der Seerr-Seite anfragt, braucht dann deine Freigabe. Laterna nimmt allen anderen Seerr-Benutzern „Auto-Approve“ und „Manage Requests“ und stellt das auch für neue Benutzer ein; geprüft wird alle 15 Minuten. Seerr-Admins bleiben unverändert.${d.seerr_last && d.seerr_last.at ? ` Zuletzt geprüft ${fmtDate(d.seerr_last.at)}${d.seerr_last.error ? ` – <span class="bad">${esc(d.seerr_last.error)}</span>` : d.seerr_last.users && d.seerr_last.users.length ? ` – ausgeschaltet für ${esc(d.seerr_last.users.join(", "))}` : " – alles in Ordnung"}.` : ""}</span></span></label>` : ""}
      ${d.items.length ? `<table class="tvtable" style="margin-top:1em"><tr><th></th><th>Titel</th>${d.admin ? "<th>Von</th>" : ""}<th>Angefragt</th><th>Status</th><th></th></tr>
      ${d.items.map(r => `<tr><td>${r.poster ? `<img src="${esc(r.poster)}" alt="" style="width:2.6em;border-radius:4px">` : ""}</td><td><b>${esc(r.title)}</b>${r.year ? ` <span class="muted">${r.year}</span>` : ""}<div class="hint">${kindName[r.kind] || ""}</div></td>
        ${d.admin ? `<td>${esc(r.user)}</td>` : ""}<td>${fmtDate(r.created_at)}${r.via === "seerr" ? `<div class="hint">über Seerr</div>` : ""}</td><td>${st(r)}${r.note ? `<div class="hint">${esc(r.note)}</div>` : ""}</td>
        <td style="white-space:nowrap">${d.admin && r.status === "pending" ? `<button class="primary" data-rqok="${r.id}">Freigeben</button> <button data-rqno="${r.id}">Ablehnen</button> ` : ""}${r.status === "pending" || d.admin ? `<button class="danger" data-rqdel="${r.id}" title="Entfernen">✕</button>` : ""}</td></tr>`).join("")}</table>`
      : `<div class="empty">Noch keine Anfragen.</div>`}`;
    const m = $("#rqmode", el); if (m) m.onchange = async () => { await api("/requests/mode", {method: "PUT", body: {mode: m.value}}); toast("Gespeichert"); };
    const sa = $("#rqseerr", el); if (sa) sa.onchange = async () => {
      try { const r = await api("/requests/seerr-autoapprove", {method: "PUT", body: {on: sa.checked}});
        toast(!sa.checked ? "Seerr bleibt, wie es ist" : r.error ? `Seerr: ${r.error}` : r.users.length ? `Auto-Approve ausgeschaltet für ${r.users.join(", ")}` : "Seerr geprüft – niemand sonst hat Auto-Approve"); SECTIONS.anfragen(el); }
      catch (e) { await uiAlert(e.message); }
    };
    el.onclick = async e => {
      const ok = e.target.closest("[data-rqok]"), no = e.target.closest("[data-rqno]"), del = e.target.closest("[data-rqdel]");
      try {
        if (ok) { ok.disabled = true; toast((await api(`/requests/${ok.dataset.rqok}/approve`, {method: "POST", body: {}})).message); }
        else if (no) { const note = await uiPrompt("Begründung (optional):", ""); if (note === null) return; await api(`/requests/${no.dataset.rqno}/decline`, {method: "POST", body: {note}}); toast("Abgelehnt"); }
        else if (del) { if (!await uiConfirm("Anfrage entfernen?")) return; await api(`/requests/${del.dataset.rqdel}`, {method: "DELETE"}); }
        else return;
      } catch (err) { toast(err.message); }
      SECTIONS.anfragen(el);
    };
  };

  SECTIONS.probleme = async el => {
    const d = await api("/reports");
    el.innerHTML = d.reports.length ? `<table><tr><th>Titel</th><th>Problem</th><th>Beschreibung</th><th>Von</th><th>Datum</th><th>Status</th>${admin() ? "<th></th>" : ""}</tr>
      ${d.reports.map(r => `<tr class="${r.status === "done" ? "muted" : ""}"><td><a href="/item/${r.item_id}">${esc(r.title || "?")}</a></td><td>${esc(r.kind_label)}</td><td>${esc(r.message || "")}</td><td>${esc((r.username || "?").split("@")[0])}</td>
      <td>${fmtDate(r.created_at)}</td><td>${r.status === "done" ? "erledigt" : "<span class='bad'>offen</span>"}</td>${admin() ? `<td><button data-done="${r.id}" data-s="${r.status === "done" ? "open" : "done"}">${r.status === "done" ? "Wieder öffnen" : "Erledigt"}</button> <button class="danger" data-rdel="${r.id}">✕</button></td>` : ""}</tr>`).join("")}</table>`
      : `<div class="empty"><b>🚩</b>Keine gemeldeten Probleme. Melden geht auf jeder Detailseite über „⋯ › Problem melden“.</div>`;
    el.querySelectorAll("[data-done]").forEach(b => b.onclick = async () => { await api(`/reports/${b.dataset.done}`, {method: "PUT", body: {status: b.dataset.s}}); SECTIONS.probleme(el); });
    el.querySelectorAll("[data-rdel]").forEach(b => b.onclick = async () => { await api(`/reports/${b.dataset.rdel}`, {method: "DELETE"}); SECTIONS.probleme(el); });
  };

  // ------------------------------------------------------------ Server: Einstellungen
  SECTIONS.allgemein = async el => {
    const [s, st] = await Promise.all([srv(), api("/settings")]);
    el.innerHTML = `<div class="ownerbox">${avatarHtml({name: s.owner.username}, "big")}<div><span class="muted">Server im Benutzerkonto von</span><br><b>${esc(s.owner.email || s.owner.username)}</b></div></div>
      <div id="updbox"><p>Version ${esc(s.version)}</p></div>`;
    const showUpdate = async force => {
      const u = await api("/system/update" + (force ? "?force=1" : "")).catch(() => null), box = $("#updbox", el);
      if (!u || !box) return;
      const state = !u.repo ? `<span class="hint">Keine Update-Quelle eingestellt (LATERNA_UPDATE_REPO).</span>`
        : u.error ? `<span class="hint">${esc(u.error)}</span>`
        : u.newer ? `<span class="bad">Neue Version ${esc(u.latest)} verfügbar</span>${u.url ? ` · <a href="${esc(u.url)}" target="_blank" rel="noopener">Änderungen ansehen</a>` : ""}`
        : `<span class="ok">✓ aktuell</span>`;
      box.innerHTML = `<p>Version ${esc(u.current)} ${state} ${u.repo ? '<button id="updcheck">Jetzt prüfen</button>' : ""}</p>
        <details ${u.newer ? "open" : ""}><summary class="hint">So wird aktualisiert</summary><p class="hint">Laterna aktualisiert sich nicht selbst. Im Ordner mit der
        <code>docker-compose.yml</code> ausführen: <code>docker compose pull &amp;&amp; docker compose up -d</code> (Portainer: Stack › „Pull and redeploy“).
        Datenbank, Einstellungen und Poster liegen im Ordner <code>/config</code> und bleiben erhalten, die Datenbank wird beim Start automatisch angepasst.</p></details>`;
      const b = $("#updcheck", box); if (b) b.onclick = () => { b.disabled = true; showUpdate(true); };
    };
    showUpdate(false);
    form(el, [
      {k: "server_name", label: "Anzeigename", hint: "Mit diesem Namen erscheint der Server in Laterna, in Mails und als App-Name."},
      {k: "log_debug", type: "check", label: "Aktiviere „Debug“-Meldungen in der Server-Logdatei", hint: "„Debug“ erhöht die Details in den Protokollen und hilft bei der Fehlersuche."},
      {k: "log_verbose", type: "check", label: "Ausführliches Protokoll aktivieren", hint: "Zusätzlich jede HTTP-Anfrage an TMDB und Co. In den meisten Fällen nicht hilfreich.", advanced: true},
    ], {...s.values, server_name: st.server_name || ""}, async v => { await saveSettings({server_name: v.server_name}); delete v.server_name; await saveServer(v); });
  };

  SECTIONS.fernzugriff = async el => {
    const render = async () => {
      const [r, st] = await Promise.all([api("/server/remote-status"), api("/settings")]);
      const state = !r.enabled ? ["bad", "Fernzugriff deaktiviert", "Laterna beantwortet nur Anfragen aus dem Heimnetz und VPN."]
        : r.reachable ? ["ok", "Vollständig von außerhalb deines Netzwerks verfügbar", `Erreichbar unter ${esc(r.public_url)}`]
        : r.public_url ? ["bad", "Nicht außerhalb deines Netzwerks verfügbar", `${esc(r.public_url)} antwortet nicht (${esc(r.detail)}).`]
        : ["muted", "Fernzugriff erlaubt, aber keine öffentliche Adresse eingetragen", "Trage unten die Adresse ein, unter der Laterna aus dem Internet erreichbar ist."];
      el.innerHTML = `<div class="remotebox"><span class="globe">🌐</span><div><h3 class="${state[0]}">${state[1]}</h3><p class="hint">${state[2]}</p>
        <button id="rtoggle">${r.enabled ? "Fernzugriff deaktivieren" : "Fernzugriff aktivieren"}</button></div></div><hr>
        <div class="remoteline"><img src="/static/logo.svg" alt="" width="54"><span class="muted">Privat</span> <b>${esc(r.private)}</b> <span class="${r.enabled ? "ok" : "bad"}">⟵</span>
        <span class="muted">Öffentlich</span> <b>${esc(r.public_ip || "?")}${r.public_port ? ":" + esc(r.public_port) : ""}</b> <span class="${r.reachable ? "ok" : "bad"}">${r.reachable ? "✓" : "✕"}</span> <span class="muted">🌍 Internet</span></div>
        <p class="hint">Dein Browser kommt von ${esc(r.client || "?")}.</p>`;
      form(el, [
        {k: "public_url", label: "Öffentliche Adresse", ph: "https://laterna.deine-domain.at", hint: "Unter dieser Adresse ist Laterna von außen erreichbar, meist über einen Reverse Proxy wie Nginx Proxy Manager. Sie wird für Einladungslinks und die Google/Apple-Anmeldung verwendet."},
        {k: "public_port", label: "Öffentlichen Port manuell definieren", ph: "443", hint: "Nur zur Anzeige und Prüfung: der Port, den dein Router bzw. Proxy nach außen öffnet. Unter Umständen musst du außerdem deinen Router konfigurieren."},
        {k: "session_days", type: "number", head: "Anmeldung", label: "Angemeldet bleiben (Tage)", hint: "So lange bleibt ein Gerät ohne erneute Anmeldung angemeldet (1–365). Gilt für neue Anmeldungen."},
        {k: "secure_cookies", type: "check", label: "Anmelde-Cookies nur über HTTPS senden", hint: "Empfohlen, wenn Laterna von außen über HTTPS erreichbar ist. Zugriffe über einfaches HTTP im Heimnetz funktionieren weiter."},
      ], (sv => ({public_url: st.public_url || "", public_port: sv.public_port, session_days: sv.session_days, secure_cookies: sv.secure_cookies}))((await srv()).values),
      async v => { await saveSettings({public_url: v.public_url}); delete v.public_url; await saveServer(v); render(); });
      el.insertAdjacentHTML("beforeend", `<p><button id="retry">Erneut prüfen</button></p>`);
      $("#retry", el).onclick = () => { el.innerHTML = "<p class='hint'>Prüfe…</p>"; render(); };
      $("#rtoggle", el).onclick = async () => { await saveSettings({remote_access: r.enabled ? "0" : "1"}); render(); };
    };
    await render();
  };

  // Was Laterna je Diensttyp nutzt (Übersicht + Liste)
  const SERVICE_USE = {
    sonarr: "Richtige Serie bei gleichen Namen, TheTVDB-Folgendaten (Titel, Text, Bild) wo TMDB eine Folge nicht kennt, Poster, Hintergrund und Staffelposter wo TMDB keine hat, fehlende Folgen (gelbes Dreieck)",
    radarr: "Richtiger Film bei gleichen Namen (TMDB-ID aus Radarr), Poster und Hintergrund wo TMDB keine hat",
    lidarr: "Künstlerfotos und -hintergründe, fehlende Alben/Titel (gelbes Dreieck)",
    whisparr: "Titel, Poster und Beschreibung für Inhalte, die TMDB nicht kennt – immer ab 18",
    listenarr: "Cover und Beschreibung von Hörbüchern (Mediatheken mit Hörbuch-Symbol)",
    seerr: "Suche & Anfragen: zeigt, was schon angefragt oder verfügbar ist, und schickt Anfragen an Seerr",
  };
  SECTIONS.agenten = async el => {
    const [st, al] = await Promise.all([api("/settings"), api("/admin/alerts").catch(() => ({services: []}))]);
    const bad = Object.fromEntries((al.services || []).map(p => [p.key, p]));
    const state = (key, fallback) => bad[key] ? `<span class="warn" title="${esc(bad[key].error)}">⚠ ${bad[key].auth ? "Schlüssel falsch" : "nicht erreichbar"}</span>` : fallback;
    const svcs = st.services || [], types = st.service_types || {};
    el.innerHTML = `<p>Metadaten-Agenten liefern Titel, Beschreibungen, Poster und Bewertungen. Welcher Agent für eine Mediathek gilt, stellst du in der Mediathek unter „Erweitert“ ein.</p>
      <div class="agentlist"><div class="agenthead">Metadaten-Provider</div>
      <div class="agent"><b>The Movie Database (TMDB)</b><span class="muted">Filme, Serien, Besetzung, Trailer, Altersfreigaben</span>${st.tmdb_active ? state("tmdb", "<span class='ok'>aktiv</span>") : "<span class='bad'>kein Key</span>"}</div>
      <div class="agent"><b>Lokale Medien</b><span class="muted">NFO-Dateien, poster.jpg, fanart.jpg, IDs im Ordnernamen ({tmdb-…}, {tvdb-…}, {imdb-…})</span><span class="tag">Beitragender</span></div>
      <div class="agent"><b>Musik-Tags</b><span class="muted">Interpret, Album, Titel, Cover aus den Audiodateien</span><span class="tag">Bordagent</span></div>
      ${svcs.map(s => `<div class="agent"><b>${esc(s.name)}</b><span class="muted">${esc(SERVICE_USE[s.type] || "")}</span>${state("svc:" + s.id, '<span class="ok">aktiv</span>')}</div>`).join("")}
      <div class="agent"><b>Ordnerstruktur</b><span class="muted">Fotos und Andere Videos</span><span class="tag">Bordagent</span></div></div>
      <p class="hint">This product uses the TMDB API but is not endorsed or certified by TMDB. Daten und Bilder: <a href="https://www.themoviedb.org" target="_blank" rel="noopener">The Movie Database (TMDB)</a>.</p>`;
    form(el, [
      {k: "tmdb_api_key", type: "password", label: `TMDB-API-Key ${st.tmdb_api_key_env ? "(per Umgebungsvariable gesetzt)" : ""}`, ph: st.tmdb_api_key ? "gespeichert – leer lassen = unverändert" : "API-Key (v3) von themoviedb.org",
        hint: 'Kostenlos unter <a href="https://www.themoviedb.org/settings/api" target="_blank" style="color:var(--accent)">themoviedb.org › Einstellungen › API</a>. Ohne Key zeigt Laterna Standbilder statt Postern.'},
      {k: "metadata_language", type: "select", label: "Standardsprache der Metadaten", options: [["", "de-DE (Standard)"], ...LANGUAGES]},
    ], {metadata_language: st.metadata_language || ""}, saveSettings, {reload: true});
    await SECTIONS.dienste(el, st);
  };

  // ---- search the LAN for Sonarr & co. and list what answers; pick(f) takes one ({type, label, title, url})
  //      known(f): already entered (also those saved since the search)
  const discoverServices = (el, {type, pick, known = f => f.known, label = "Dienste", close = null}) => {
    let res = null, busy = false;
    const draw = () => {
      if (busy) { el.innerHTML = `<p class="hint"><span class="spin"></span> Suche im Netzwerk nach ${esc(label)}… (dauert bis zu einer halben Minute)</p>`; return; }
      if (!res) { el.innerHTML = ""; return; }
      const rows = res.found.map((f, i) => `<tr><td><b>${esc(f.title)}</b>${f.title !== f.label ? `<br><span class="muted">${esc(f.label)}</span>` : ""}</td>
          <td class="muted" style="word-break:break-all">${esc(f.url)}</td>
          <td style="text-align:right;white-space:nowrap">${known(f) ? `<span class="ok">✓ eingetragen${f.known_name ? ` als ${esc(f.known_name)}` : ""}</span>` : `<button type="button" class="primary dsc_pick" data-i="${i}">Hinzufügen…</button>`}</td></tr>`).join("");
      el.innerHTML = `<div class="svcfound">
        ${res.found.length ? `<table class="svctable">${rows}</table>` : `<p class="hint">Im Netzwerk ${res.subnets.length ? "" : "(kein Heimnetz bekannt) "}nichts gefunden${type ? "" : " – Sonarr, Radarr, Lidarr, Whisparr und Listenarr werden an ihren üblichen Ports gesucht"}.</p>`}
        <p class="hint dsc_nets">${res.subnets.length ? `Durchsucht: ${res.subnets.map(esc).join(", ")}` : ""}${res.error ? ` <span class="bad">${esc(res.error)}</span>` : ""}</p>
        <div class="row dsc_row"><input class="dsc_net" placeholder="anderes Netz, z. B. 192.168.1.0/24" spellcheck="false"><button type="button" class="dsc_go">Suchen</button>
          <button type="button" class="dsc_close">Schließen</button></div></div>`;
      el.querySelectorAll(".dsc_pick").forEach(b => b.onclick = () => pick(res.found[+b.dataset.i]));
      el.querySelector(".dsc_go").onclick = () => run(el.querySelector(".dsc_net").value.trim());
      el.querySelector(".dsc_net").onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); run(e.target.value.trim()); } };
      el.querySelector(".dsc_close").onclick = () => { if (close) close(); else { res = null; draw(); } };
    };
    const run = async subnet => {
      busy = true; draw();
      const q = new URLSearchParams();
      if (type) q.set("type", type);
      if (subnet) q.set("subnet", subnet);
      try { res = await api(`/services/discover?${q}`); } catch (e) { res = {found: [], subnets: subnet ? [subnet] : [], error: e.message}; }
      busy = false; draw();
    };
    run();
    return {redraw: draw};
  };

  // ---- Dienste: beliebig viele, auch mehrere vom selben Typ (Teil von „Metadaten & Dienste“, auch im Einrichtungs-Assistenten)
  SECTIONS.dienste = async (el, st) => {
    st = st || await api("/settings");
    let bad = {};
    try { bad = Object.fromEntries(((await api("/admin/alerts")).services || []).map(p => [p.key, p])); } catch (e) { /* not admin or offline */ }
    const svcs = st.services || [], types = st.service_types || {};
    const box = document.createElement("div");
    box.innerHTML = `<h2 class="fhead" style="margin-top:1.6em">Dienste</h2>
      <p class="hint">Optional: Programme, die deine Medien verwalten. Laterna fragt sie per API ab – Adresse mit Port und den API-Key aus dem Dienst (meist <i>Settings › General › API Key</i>). Mehrere vom selben Typ sind möglich (z. B. ein zweites Sonarr für Anime).</p>
      <div class="svclist"></div>
      <div class="svcedit" hidden></div>
      <p class="row"><button type="button" class="svcadd">+ Manuell hinzufügen</button><button type="button" class="svcscan">🔍 Automatisch suchen</button></p>
`;
    el.appendChild(box);
    const list = $(".svclist", box), edit = $(".svcedit", box);
    const draw = () => {
      list.innerHTML = svcs.length ? `<table class="svctable" style="width:100%;border-collapse:collapse">${svcs.map(s => `<tr data-id="${esc(s.id)}" style="border-bottom:1px solid var(--line,#333)">
          <td style="padding:.5em .4em"><b>${esc(s.name)}</b>${bad["svc:" + s.id] ? ` <span class="warn" title="${esc(bad["svc:" + s.id].error)}">⚠ ${bad["svc:" + s.id].auth ? "Schlüssel falsch" : "nicht erreichbar"}</span>` : ""}<br><span class="muted">${esc(s.label)}</span></td>
          <td style="padding:.5em .4em;word-break:break-all"><span class="muted">${esc(s.url)}</span></td>
          <td style="padding:.5em .4em;white-space:nowrap;text-align:right"><span class="svcicon" style="font-size:1.3em;margin-right:.5em;cursor:default"></span>
            <button type="button" class="svctest">Testen</button> <button type="button" class="svcedt">Bearbeiten</button> <button type="button" class="svcdel">Entfernen</button></td></tr>`).join("")}</table>`
        : `<p class="muted">Noch kein Dienst eingetragen.</p>`;
      list.querySelectorAll("tr[data-id]").forEach(tr => {
        const s = svcs.find(x => x.id === tr.dataset.id), icon = tr.querySelector(".svcicon");
        tr.querySelector(".svctest").onclick = () => runTest({id: s.id, type: s.type}, icon);
        tr.querySelector(".svcedt").onclick = () => editPopup(s);
        tr.querySelector(".svcdel").onclick = async () => {
          if (!await uiConfirm(`${s.name} entfernen?`)) return;
          await api(`/services/${encodeURIComponent(s.id)}`, {method: "DELETE"});
          alertsRecheck();
          svcs.splice(svcs.indexOf(s), 1); draw();
        };
      });
    };
    const runTest = async (body, icon) => {
      icon.textContent = "⏳"; icon.style.color = ""; icon.title = "prüfe …";
      let r;
      try { r = await api("/services/test", {method: "POST", body}); } catch (e) { r = {ok: false, error: e.message}; }
      if (r.ok) { icon.textContent = "✓"; icon.style.color = "#2ecc71"; icon.title = `Verbindung klappt${r.version ? `: Version ${r.version}` : ""}, ${r.count} ${r.unit}`; }
      else { icon.textContent = "✗"; icon.style.color = "var(--danger)"; icon.title = r.error; }
      return r;
    };
    const openEdit = (s, isNew = !s, host = edit, done = null, cancel = null) => {
      // isNew: also for one found in the network (type, name, address given)
      s = s || {type: "sonarr", name: "", url: ""};
      host.hidden = false;
      host.innerHTML = `<div style="border:1px solid var(--line,#444);border-radius:8px;padding:.8em 1em;margin:.6em 0">
        <h3 class="fhead" style="margin-top:0">${isNew ? "Dienst hinzufügen" : "Dienst bearbeiten"}</h3>
        <div style="display:flex;flex-wrap:wrap;gap:.5em 1em;align-items:flex-end">
          <div class="frow" style="flex:0 1 10em;margin:0"><label for="sv_type">Typ</label><select id="sv_type">${Object.entries(types).map(([k, t]) => `<option value="${k}" ${k === s.type ? "selected" : ""}>${esc(t.label)}</option>`).join("")}</select></div>
          <div class="frow" style="flex:1 1 10em;margin:0"><label for="sv_name">Name</label><input id="sv_name" name="laterna-svc-name" autocomplete="off" data-lpignore="true" data-1p-ignore data-form-type="other" value="${esc(s.name || "")}" placeholder="z. B. Sonarr Anime"></div>
          <div class="frow" style="flex:2 1 16em;margin:0"><label for="sv_url">Adresse</label><input id="sv_url" autocomplete="off" data-lpignore="true" data-1p-ignore data-form-type="other" value="${esc(s.url || "")}" placeholder=""></div>
          <div class="frow" style="flex:2 1 16em;margin:0"><label for="sv_web">Adresse im Browser <span class="muted">(optional)</span></label><input id="sv_web" autocomplete="off" data-lpignore="true" data-1p-ignore data-form-type="other" value="${esc(s.web_url || "")}" placeholder="nur wenn anders als die Adresse, z. B. https://sonarr.example.org"></div>
          <div class="frow" style="flex:2 1 14em;margin:0"><label for="sv_key">API-Key</label><input id="sv_key" name="laterna-svc-key" class="secret" autocomplete="new-password" data-lpignore="true" data-1p-ignore data-form-type="other" spellcheck="false" placeholder="${s.key_set ? "gespeichert – leer lassen = unverändert" : "aus dem Dienst: Settings › General › API Key"}"></div>
        </div>
        <p class="hint sv_use" style="margin:.5em 0"></p>
        <p style="display:flex;gap:.5em;align-items:center;margin:.4em 0 0"><button type="button" class="primary sv_save">Speichern</button><button type="button" class="sv_test">Verbindung testen</button><button type="button" class="sv_cancel">Abbrechen</button>
          <span class="sv_icon" style="font-size:1.4em;cursor:default"></span><span class="hint sv_msg"></span></p></div>`;
      const typeSel = $("#sv_type", host), urlIn = $("#sv_url", host), use = $(".sv_use", host);
      const syncType = () => { const t = types[typeSel.value] || {}; urlIn.placeholder = `z. B. http://192.168.1.10:${t.port || ""}`; use.textContent = "Laterna nutzt: " + (SERVICE_USE[typeSel.value] || ""); };
      typeSel.onchange = syncType; syncType();
      const body = () => ({id: isNew ? null : s.id, type: typeSel.value, name: $("#sv_name", host).value, url: urlIn.value, web_url: $("#sv_web", host).value, api_key: $("#sv_key", host).value});
      $(".sv_cancel", host).onclick = () => { host.hidden = true; host.innerHTML = ""; if (cancel) cancel(); };
      $(".sv_test", host).onclick = async () => { const r = await runTest(body(), $(".sv_icon", host)); $(".sv_msg", host).textContent = r.ok ? "" : r.error; };
      $(".sv_save", host).onclick = async () => {
        const msg = $(".sv_msg", host);
        try {
          const saved = await api("/services", {method: "POST", body: body()});
          alertsRecheck();
          const row = {...saved, key_set: true, label: (types[saved.type] || {}).label || saved.type};
          const i = svcs.findIndex(x => x.id === saved.id);
          if (i >= 0) svcs[i] = row; else svcs.push(row);
          host.hidden = true; host.innerHTML = ""; draw();
          if (done) done(row);
        } catch (e) { msg.textContent = e.message; msg.className = "hint sv_msg bad"; }
      };
      host.scrollIntoView({block: "nearest"});
      if (isNew && s.url) $("#sv_key", host).focus();  // found in the network: only the API key is missing
    };
    // add by hand / edit: a window of its own as well
    const editPopup = (s, isNew = !s) => {
      const w = modal(`<div class="svcedit" hidden></div>`, "mvarrmodal svcmodal");
      w.onclick = null;
      openEdit(s, isNew, $(".svcedit", w), () => w.remove(), () => w.remove());
      const t = $("#sv_name", w); if (t && !s) t.focus();
    };
    $(".svcadd", box).onclick = () => editPopup(null);
    const norm = u => (u || "").replace(/\/+$/, "").toLowerCase();
    // automatic search: a window of its own; "Hinzufügen…" opens the form right there (only the API key is missing)
    $(".svcscan", box).onclick = () => {
      const w = modal(`<h2>Dienste im Netzwerk suchen</h2><div class="svcdisc"></div><div class="svcedit" hidden></div>`, "mvarrmodal svcmodal");
      w.onclick = null;
      const form = $(".svcedit", w);
      const disc = discoverServices($(".svcdisc", w), {
        known: f => f.known || svcs.some(s => norm(s.url) === norm(f.url)),
        pick: f => openEdit({type: f.type, name: f.title, url: f.url}, true, form, () => disc.redraw()),
        close: () => w.remove(),
      });
    };
    draw();
  };

  SECTIONS.mediathek = async el => {
    const s = await srv();
    form(el, [
      {k: "scan_auto_changes", type: "check", label: "Meine Mediathek automatisch durchsuchen", hint: "Laterna prüft jede Minute die Ordner auf Änderungen und liest nur geänderte Filme und Serien neu ein. Das funktioniert auch auf SMB- und NFS-Freigaben."},
      {type: "html", html: `<label>Sofort-Aktualisierung durch Sonarr / Radarr</label><input readonly value="${esc(location.origin + s.arr_hook)}" onclick="this.select()"><p class="hint">In Sonarr bzw. Radarr unter Settings › Connect › „+“ › Webhook eintragen (Methode POST; Ereignisse On Import, On Upgrade, On Rename, On Delete). Laterna liest dann den betroffenen Film- bzw. Serienordner sofort neu ein.</p>`},
      {k: "scan_periodic", type: "check", label: "Meine Mediathek regelmäßig durchsuchen"},
      {k: "scan_interval_hours", type: "select", label: "Intervall für Mediatheksuche", options: [["1", "stündlich"], ["2", "alle 2 Stunden"], ["6", "alle 6 Stunden"], ["12", "alle 12 Stunden"], ["24", "täglich"]]},
      {k: "empty_trash", type: "check", label: "Papierkorb nach jedem Scan automatisch leeren", hint: "Einträge, deren Dateien verschwunden sind, werden entfernt. Ohne Haken bleiben sie als „fehlt“ markiert, etwa wenn ein NAS kurz offline war."},
      {k: "allow_media_deletion", type: "check", label: "Medien dürfen gelöscht werden", hint: "Administratoren dürfen Dateien über „⋯ › Datei löschen“ vom Datenträger entfernen. Geht nur bei schreibbar eingebundenen Freigaben."},
      {k: "continue_weeks", type: "number", label: "Zu berücksichtigende Wochen für „Weiterschauen“", hint: "Medien, die seit so vielen Wochen nicht gespielt wurden, erscheinen nicht mehr in „Weiterschauen“."},
      {k: "continue_max", type: "number", label: "Maximale Anzahl an Elementen in „Weiterschauen“"},
      {k: "watched_threshold", type: "select", label: "„Gesehen“-Fortschrittsgrenze", options: [80, 85, 90, 92, 95, 100].map(n => [String(n), n + " %"]), hint: "Ab diesem Fortschritt gilt ein Video als „gesehen“."},
      {k: "thumbnails", type: "select", label: "Standbilder als Vorschau erzeugen", options: [["frames", "Ja, bei Bedarf"], ["never", "nie"]], advanced: true, hint: "Ohne Poster zeigt Laterna ein Standbild aus dem Video. Das Erzeugen kostet kurz Rechenzeit."},
      {k: "scanner_low_priority", type: "check", label: "Scanner-Aufgaben auf einer niedrigeren Priorität laufen lassen", advanced: true},
    ], {...s.values, scan_interval_hours: String(s.values.scan_interval_hours), watched_threshold: String(s.values.watched_threshold)},
      v => saveServer({...v, scan_interval_hours: +v.scan_interval_hours, watched_threshold: +v.watched_threshold}));
  };

  // "Medien verschieben": films / shows with checkboxes -> another NAS, same folder structure (app/mover.py)
  async function moveMediaDialog(onDone) {
    // Two panes like Total Commander: on each side a place (library folder, mounted share, any folder) and a folder in
    // it; what is marked on the active side moves into the folder shown on the other side (F6), F7 = new folder.
    const m = modal(`<h2>Medien verschieben</h2><div id="mvbody"><p class="muted">Lade…</p><div class="row"><button id="mvclose">Schließen</button></div></div>`, "mvmodal");
    const body = $("#mvbody", m);
    const keys = e => {
      if (!document.body.contains(m)) return document.removeEventListener("keydown", keys);
      if (document.querySelector(".mvarrmodal, .mvprogmodal")) return;  // a window above the dialog has the keys
      if (e.key === "F6") { e.preventDefault(); go(); } else if (e.key === "F7") { e.preventDefault(); newFolder(); }
    };
    document.addEventListener("keydown", keys);
    const close = () => { m.remove(); document.removeEventListener("keydown", keys); if (onDone) onDone(); };
    $("#mvclose", body).onclick = close;
    const gb = n => fmtBytes(n || 0) || "0 B";
    const pane = () => ({place: "", path: "", data: null, sel: new Set(), q: "", err: "", note: "", loading: false});
    const st = {lib: +localStorage.getItem("mvlib") || null, libs: [], places: [], extra: [], sync: localStorage.getItem("mvsync") !== "0", active: 0,
                check: null, busy: false, arr: {}, layout: {}, panes: [pane(), pane()]};
    const other = i => st.panes[1 - i];
    // Escape in a window above the dialog closes only that window (modal() would close the dialog below too)
    const escOnlyTop = w => {
      const h = e => {
        if (!document.body.contains(w)) return document.removeEventListener("keydown", h, true);
        if (e.key === "Escape") { e.stopImmediatePropagation(); w.remove(); document.removeEventListener("keydown", h, true); }
      };
      document.addEventListener("keydown", h, true);
    };

    // ---- progress: a window of its own above the dialog - per entry the steps (copy with %, Sonarr/Radarr, switch over, delete)
    let progM = null, progDone = false;
    const stepLi = (x, extra = "") => {
      const cls = {ok: "ok", run: "now", err: "bad"}[x.state] || "todo";
      const ico = {ok: "✓", run: `<span class="spin"></span>`, err: "✕"}[x.state] || "○";
      return `<li class="${cls}">${ico} <span>${esc(x.label)}${extra}${x.detail && !x.error ? ` <span class="muted">– ${esc(x.detail)}</span>` : ""}${x.error ? ` <span class="bad">– ${esc(x.error)}</span>` : ""}</span></li>`;
    };
    const progress = async () => {
      if (!progM || !document.body.contains(progM)) {
        progDone = false;
        progM = modal(`<h2>Medien verschieben</h2><div id="mvprog"><p class="muted"><span class="spin"></span> Wird gestartet…</p></div>`, "mvprogmodal");
        progM.onclick = null;  // a click beside it must not close it by accident
        escOnlyTop(progM);
      }
      let s;
      try { s = await api("/move/status"); } catch (e) { if (document.body.contains(progM)) setTimeout(progress, 2000); return; }
      const box = $("#mvprog", progM);
      if (!box || !s.items) return;
      const pct = s.total ? Math.min(100, s.copied / s.total * 100) : (s.running ? 0 : 100);
      const okN = s.items.filter(x => x.state === "ok").length;
      const head = s.running ? `${s.index != null ? `Eintrag ${s.index + 1} von ${s.count}` : "Vorbereiten"} nach <code>${esc(s.target)}</code>`
        : `Fertig: ${okN} von ${s.count} verschoben nach <code>${esc(s.target)}</code>`;
      const itemHtml = x => {
        const ip = x.size ? Math.min(100, x.copied / x.size * 100) : (x.state === "ok" ? 100 : 0);
        const ico = {ok: "✓", run: `<span class="spin"></span>`, err: "✕", skip: "–"}[x.state] || "○";
        const expand = x.state === "run" || x.state === "err";
        return `<details class="mvitem ${x.state}" ${expand ? "open" : ""}><summary><span class="mvico">${ico}</span><b>${esc(x.title)}</b><span class="muted">${x.state === "skip" ? "nicht verschoben" : `${ip.toFixed(0)} % · ${gb(x.size)}`}</span></summary>
          ${x.state === "run" ? `<div class="mvbar small"><i style="width:${ip.toFixed(1)}%"></i></div>` : ""}
          <ol class="opsteps">${x.steps.map(t => stepLi(t, t.key === "copy" && t.state === "run" ? ` – ${ip.toFixed(0)} % (${gb(x.copied)} von ${gb(x.size)})` : "")).join("")}</ol>
          ${x.error ? `<p class="bad">${esc(x.error)}</p>` : ""}</details>`;
      };
      const skipped = s.errors.filter(e => !s.items.some(x => x.title === e.title));
      box.innerHTML = `<p>${head}</p>
        <div class="mvbar"><i style="width:${pct.toFixed(1)}%"></i></div><p class="hint">${pct.toFixed(0)} % · ${gb(s.copied)} von ${gb(s.total)}</p>
        ${s.pre && s.pre.length ? `<ol class="opsteps">${s.pre.map(x => stepLi(x)).join("")}</ol>` : ""}
        <div class="mvitems">${s.items.map(itemHtml).join("")}</div>
        ${skipped.length ? `<p class="bad">Übersprungen:</p><p class="hint">${skipped.map(e => `${esc(e.title)}: ${esc(e.error)}`).join("<br>")}</p>` : ""}
        <div class="row" style="margin-top:1em">${s.running ? `<button id="mvcancel">Abbrechen</button><button id="mvhide">Im Hintergrund weiter</button>` : `<button class="primary" id="mvpok">Fertig</button><button id="mvmore" title="Schließt nur dieses Fenster – im Dialog kannst du gleich den nächsten Ordner verschieben">Weitere verschieben</button>`}</div>
        ${s.running ? `<p class="hint">Der Eintrag, der gerade kopiert wird, bleibt beim Abbrechen am alten Ort. Das Fenster darf geschlossen werden – das Verschieben läuft weiter.</p>` : ""}`;
      if (s.running) {
        $("#mvcancel", box).onclick = async e => { e.target.disabled = true; e.target.textContent = "Wird abgebrochen…"; await api("/move/cancel", {method: "POST"}); };
        $("#mvhide", box).onclick = () => progM.remove();
        setTimeout(() => { if (document.body.contains(progM)) progress(); }, 800);
      } else {
        localStorage.setItem("mvseen", String(s.finished));  // shown once when the dialog opens again
        $("#mvpok", box).onclick = () => { progM.remove(); close(); };  // done: the move dialog closes as well
        $("#mvmore", box).onclick = () => progM.remove();
        if (!progDone) {  // the panes show the new state
          progDone = true;
          st.check = null;
          if (!st.libs.length) loadPlaces();
          else { st.panes.forEach(p => p.sel.clear()); st.panes.forEach((p, i) => p.path && open(i, p.path)); foot(); }
        }
      }
    };

    // ---- places of the selected library (drop-downs)
    const loadPlaces = async () => {
      body.innerHTML = `<p class="muted">Lade…</p><p class="hint" id="mvslow" hidden>Dauert länger als üblich – Laterna wartet auf die Freigaben.</p><div class="row"><button id="mvclose">Schließen</button></div>`;
      $("#mvclose", body).onclick = close;
      const slow = setTimeout(() => { const h = $("#mvslow", body); if (h) h.hidden = false; }, 6000);
      let d;
      try { d = await api(`/move/places${st.lib ? `?library_id=${st.lib}` : ""}`); }
      catch (e) {
        body.innerHTML = `<p class="bad">Konnte nicht laden: ${esc(e.message)}</p><div class="row"><button class="primary" id="mvretry">Erneut versuchen</button><button id="mvclose">Schließen</button></div>`;
        $("#mvretry", body).onclick = loadPlaces; $("#mvclose", body).onclick = close;
        return;
      } finally { clearTimeout(slow); }
      st.libs = d.libraries; st.lib = d.library; st.places = d.places; st.check = null;
      localStorage.setItem("mvlib", st.lib || "");
      // left: the (first) folder of the chosen library; right: its second folder if it has one, else a network share
      // (one Laterna may write to and that doesn't hold the left folder first), else another library's folder
      const all = allPlaces(), own = all.filter(p => p.group.startsWith("Mediathek "));
      const left = own[0] || all[0];
      const inside = (p, x) => x && (x.path === p.path || x.path.startsWith(p.path.replace(/\/$/, "") + "/"));
      const rest = all.filter(p => p !== left), net = rest.filter(p => p.group === "Netzwerkfreigaben" && !p.error);
      const right = own[1] || net.find(p => p.writable && !inside(p, left)) || net.find(p => p.writable) || net.find(p => !inside(p, left)) || net[0]
        || rest.find(p => p.writable) || rest[0];
      st.panes = [pane(), pane()];
      layout();
      if (left) open(0, left.path, left.path);
      if (right) open(1, right.path, right.path);
    };
    const allPlaces = () => [...st.places, ...st.extra.filter(p => !st.places.some(q => q.path === p.path))];

    // ---- the whole dialog; the panes are drawn on their own (the filter field keeps its focus)
    const layout = () => {
      const libName = l => `${l.name}`;
      body.innerHTML = `<div class="mvtop"><label for="mvlib">Mediathek</label><select id="mvlib">${st.libs.map(l => `<option value="${l.id}" ${l.id === st.lib ? "selected" : ""}>${esc(libName(l))}</option>`).join("")}</select>
          <label class="mvsync" title="Öffnest du links einen Ordner, öffnet sich rechts der gleichnamige (und umgekehrt) – so bleibt die Ordnerstruktur gleich"><input type="checkbox" id="mvsync" ${st.sync ? "checked" : ""}> Ordner gleichzeitig wechseln</label></div>
        <div class="mvpanes"><div class="mvpane" data-p="0"></div><div class="mvpane" data-p="1"></div></div>
        <div class="mvfoot"><span id="mvsum" class="muted"></span><span class="mvbtns"><button id="mvnew" title="Neuer Ordner auf der aktiven Seite">Neuer Ordner <kbd>F7</kbd></button><button class="primary" id="mvgo"></button><button id="mvclose">Schließen</button></span></div>
        <div id="mvcheck"></div>`;
      $("#mvlib", body).onchange = e => { st.lib = +e.target.value; st.extra = []; loadPlaces(); };
      $("#mvsync", body).onchange = e => { st.sync = e.target.checked; localStorage.setItem("mvsync", st.sync ? "1" : "0"); };
      $("#mvnew", body).onclick = newFolder;
      $("#mvgo", body).onclick = go;
      $("#mvclose", body).onclick = close;
      [0, 1].forEach(drawPane);
      foot();
    };

    const drawPane = i => {
      const p = st.panes[i], el = body.querySelector(`.mvpane[data-p="${i}"]`);
      if (!el) return;
      el.classList.toggle("on", st.active === i);
      const groups = {};
      allPlaces().forEach(x => (groups[x.group] = groups[x.group] || []).push(x));
      const d = p.data, q = p.q.toLowerCase();
      const vis = d ? d.entries.filter(e => !q || e.name.toLowerCase().includes(q) || (e.title || "").toLowerCase().includes(q)) : [];
      const atRoot = !d || !p.place || d.path === p.place;
      el.innerHTML = `<div class="mvphead"><select class="mvplace">${Object.entries(groups).map(([g, xs]) => `<optgroup label="${esc(g)}">${xs.map(x =>
          `<option value="${esc(x.path)}" ${x.path === p.place ? "selected" : ""}>${esc(x.label)}${x.free != null ? " · " + gb(x.free) + " frei" : ""}${x.error ? " · " + esc(x.error) : x.writable ? "" : " · nur lesen"}</option>`).join("")}</optgroup>`).join("")}
          <option value="__other">Anderer Ordner…</option></select></div>
        <div class="mvpath"><button class="mvup" title="Eine Ebene höher" ${atRoot ? "disabled" : ""}>↑</button><code title="${esc(p.path)}">${esc(p.path || "–")}</code>${d && d.writable === false ? `<span class="mvro">nur lesen</span>` : ""}</div>
        <input class="mvq" placeholder="Filter…" value="${esc(p.q)}">
        ${p.note ? `<p class="hint mvnote">${esc(p.note)}</p>` : ""}<div class="mvlist">${p.loading && !d ? `<p class="muted mvmsg">Lade…</p>` : p.err ? `<p class="bad mvmsg">${esc(p.err)}</p>`
          : vis.map(e => `<div class="mvrow ${p.sel.has(e.path) ? "sel" : ""}" data-path="${esc(e.path)}" data-dir="${e.dir ? 1 : ""}" title="${esc(e.path)}">
            <input type="checkbox" ${p.sel.has(e.path) ? "checked" : ""}><span class="mvico">${e.dir ? "📁" : "🎞"}</span>
            <span class="mvt"><span class="mvtl">${e.dir ? `<b>${esc(e.name)}</b>` : esc(e.name)}${e.managed ? ` <span class="mvbadge">${esc(e.managed)}</span>` : ""}</span>
              ${e.title || e.titles > 1 ? `<small class="muted">${e.title ? esc(e.title) + (e.year ? ` (${e.year})` : "") : `${e.titles} Titel`}</small>` : ""}</span>
            <span class="mvsize">${e.size ? gb(e.size) : ""}</span></div>`).join("") || `<p class="muted mvmsg">${q ? "Nichts gefunden." : "Leer."}</p>`}</div>
        <div class="mvpfoot muted">${d ? `${p.sel.size ? `${p.sel.size} markiert · ` : ""}${d.entries.length} Einträge${d.free != null ? ` · ${gb(d.free)} frei` : ""}` : ""}</div>`;
      el.onpointerdown = () => { if (st.active !== i) { st.active = i; st.check = null; [0, 1].forEach(j => body.querySelector(`.mvpane[data-p="${j}"]`).classList.toggle("on", st.active === j)); foot(); } };
      $(".mvplace", el).onchange = e => {
        const v = e.target.value;
        if (v === "__other") {
          e.target.value = p.place;
          browseDialog(null, {title: "Ordner wählen", onPick: path => { st.extra.push({path, label: path, group: "Andere Ordner", writable: true}); open(i, path, path); }});
          return;
        }
        open(i, v, v);
      };
      $(".mvup", el).onclick = () => up(i);
      const qi = $(".mvq", el);
      qi.oninput = () => { p.q = qi.value; const pos = qi.selectionStart; drawPane(i); const n = $(".mvq", el); n.focus(); n.setSelectionRange(pos, pos); };
      el.querySelectorAll(".mvrow").forEach(r => {
        const cb = $("input", r);
        cb.onclick = ev => { ev.stopPropagation(); toggle(i, r.dataset.path, cb.checked); };
        r.onclick = () => r.dataset.dir ? enter(i, r.dataset.path) : toggle(i, r.dataset.path, !p.sel.has(r.dataset.path));
      });
    };

    const toggle = (i, path, on) => {
      const p = st.panes[i];
      on ? p.sel.add(path) : p.sel.delete(path);
      st.active = i; st.check = null;
      drawPane(i); drawPane(1 - i); foot();
    };

    // First what Laterna knows lies there (instant, from its database), then the real folder from the NAS - a slow
    // NAS can take long for a big folder; until then (or if it doesn't answer) the pane works with the first list.
    const open = async (i, path, place) => {
      const p = st.panes[i];
      if (place !== undefined) p.place = place;
      p.path = path; p.loading = true; p.err = ""; p.note = ""; p.data = null; p.sel.clear(); p.q = ""; st.check = null;
      drawPane(i); foot();
      const q = encodeURIComponent(path);
      api(`/move/browse?path=${q}&quick=1`).then(d => {
        if (p.path !== path || !p.loading) return;
        if (d.entries.length) { p.data = d; p.note = "Lese den Ordner vom NAS…"; drawPane(i); foot(); }
      }).catch(() => {});
      let full = null, err = null;
      try { full = await api(`/move/browse?path=${q}`); } catch (e) { err = e.message; }
      if (p.path !== path) return;  // navigated on meanwhile
      p.loading = false;
      if (full) { p.data = full; p.note = ""; [...p.sel].forEach(s => { if (!full.entries.some(e => e.path === s)) p.sel.delete(s); }); }
      else if (p.data) p.note = `NAS antwortet langsam – angezeigt wird, was Laterna dort kennt (${err})`;
      else p.err = err;
      drawPane(i); foot();
    };
    const enter = (i, path) => {
      open(i, path);
      const name = path.split("/").pop(), o = other(i);
      if (st.sync && o.data && o.data.entries.some(e => e.dir && e.name === name)) open(1 - i, o.data.path.replace(/\/$/, "") + "/" + name);
    };
    const up = i => {
      const p = st.panes[i];
      if (!p.data || !p.data.parent || p.data.path === p.place) return;
      open(i, p.data.parent);
      const o = other(i);
      if (st.sync && o.data && o.data.parent && o.data.path !== o.place && o.data.path.split("/").pop() === p.data.path.split("/").pop()) open(1 - i, o.data.parent);
    };

    const newFolder = async () => {
      const p = st.panes[st.active];
      if (!p.data) return;
      const name = await uiPrompt(`Neuer Ordner in ${p.data.path}:`);
      if (!name) return;
      try { await api("/move/mkdir", {method: "POST", body: {path: p.data.path, name}}); open(st.active, p.data.path); } catch (e) { await uiAlert(e.message); }
    };

    const foot = () => {
      const p = st.panes[st.active], o = other(st.active), b = $("#mvgo", body), sum = $("#mvsum", body), chk = $("#mvcheck", body);
      if (!b) return;
      const arrow = st.active === 0 ? "→" : "←";
      const size = p.data ? p.data.entries.filter(e => p.sel.has(e.path)).reduce((a, e) => a + (e.size || 0), 0) : 0;
      sum.textContent = p.sel.size ? `${p.sel.size} markiert${size ? " · ca. " + gb(size) : ""} → ${o.data ? tgtOf(o) : o.path || "?"}${st.check && st.check.create_target ? " (Ordner wird angelegt)" : ""}` : "Links oder rechts Ordner bzw. Dateien markieren – sie wandern in den Ordner der anderen Seite.";
      const ok = st.check && st.check.ok && !layoutPending();
      b.innerHTML = st.busy ? "Prüfe…" : ok ? `${st.check.units.filter(u => !u.problem).length} verschieben ${arrow} (${gb(st.check.total)})`
        : st.active === 0 ? `Verschieben → <kbd>F6</kbd>` : `<kbd>F6</kbd> ← Verschieben`;
      b.disabled = st.busy || !p.sel.size || !o.data;
      if (chk) chk.innerHTML = "";  // the result of the check is shown in a window of its own (confirmDialog)
    };

    // ---- Sonarr/Radarr: what happens with them is asked in a window of its own (opens by itself when a decision is due)
    const TYPE_LABEL = {radarr: "Radarr", sonarr: "Sonarr", lidarr: "Lidarr", whisparr: "Whisparr"};
    const TYPE_PORT = {radarr: 7878, sonarr: 8989, lidarr: 8686, whisparr: 6969};
    const TYPE_WHAT = {radarr: "Filme", sonarr: "Serien", lidarr: "Künstler", whisparr: "Titel"};
    const arrLine = a => a.mode === "skip" ? `<p class="hint">${esc(a.name)}: Pfad wird nicht eingetragen (Titel dort nicht mehr überwacht)</p>`
      : a.mode === "path" ? `<p class="${a.verified ? "ok" : "hint"}">${a.verified ? "✓" : "⚠"} ${esc(a.name)}: <code>${esc(a.path)}</code> wird eingetragen${a.verified ? "" : ` – ${esc(a.name)} sieht den Ordner derzeit nicht`}</p>`
      : a.path ? `<p class="ok">✓ ${esc(a.name)} sieht das Ziel als <code>${esc(a.path)}</code> – Pfad wird eingetragen</p>`
      : `<p class="bad">✕ ${esc(a.error || `${a.name} sieht das Ziel nicht`)}</p>`;
    const arrBlock = a => {
      const what = {sonarr: "Serien", lidarr: "Künstler"}[a.type] || "Filme", one = {sonarr: "die Serie", lidarr: "den Künstler"}[a.type] || "den Film";
      const name = esc(a.name), radio = (v, on) => `<input type="radio" name="mvarr_${esc(a.id)}" value="${v}" ${on ? "checked" : ""}>`;
      const skipCard = on => `<label class="mvcard">${radio("skip", on)}<span><b>Nicht eintragen</b>
          <small>${name} behält den alten Pfad. Damit ${name} ${a.titles && a.titles.length === 1 ? one : `die ${what}`} nicht neu herunterlädt, wird ${a.titles && a.titles.length === 1 && a.type !== "sonarr" ? "er" : "sie"} dort nicht mehr überwacht.</small></span></label>`;
      if (a.mode === "auto" && a.path) {
        return `<div class="mvask" data-svc="${esc(a.id)}" data-type="${esc(a.type || "")}">
          <label class="mvcard">${radio("auto", true)}<span><b>Neuen Pfad in ${name} eintragen</b>
            <small>${name} sieht das Ziel als <code>${esc(a.path)}</code>.</small></span></label>
          ${skipCard(false)}</div>`;
      }
      const cur = st.arr[a.id] || {};
      const pathVal = cur.path || (a.mode === "path" ? a.path : "") || a.suggest || "";
      const titles = (a.titles || []).length ? `<p class="mvtitles">${a.titles.length === 1 ? "Betrifft" : `Betrifft ${a.titles.length} ${what}`}: ${a.titles.map(t => `<b>${esc(t)}</b>`).join(", ")}</p>` : "";
      const why = a.mode !== "auto" ? "" : a.key_problem ? `<p class="mvwhy bad">${esc(a.error)}</p>`
        : a.error ? `<p class="mvwhy bad">${esc(a.error)}</p>`
        : `<p class="mvwhy">${name} kann den Zielordner nicht sehen – er ist im ${name}-Container nicht eingebunden. Darum findet Laterna den Pfad dort nicht selbst.</p>`;
      return `<div class="mvask" data-svc="${esc(a.id)}" data-type="${esc(a.type || "")}">${titles}${why}
        <label class="mvcard">${radio("path", a.mode !== "skip")}<span><b>Pfad in ${name} eintragen</b>
          <small>So heißt der Zielordner im ${name}-Container${a.suggest && pathVal === a.suggest ? ` – Vorschlag, abgeleitet von den Pfaden, die ${name} schon kennt` : ""}:</small>
          <input class="mvarrpath" value="${esc(pathVal)}" placeholder="z. B. /data/archiv/Filme" spellcheck="false">
          ${a.mode === "path" && !a.verified ? `<small class="warn">⚠ ${name} sieht diesen Ordner derzeit nicht. Der Pfad wird trotzdem eingetragen – ${name} findet die ${what}, sobald das NAS dort eingebunden ist.</small>` : ""}</span></label>
        ${skipCard(a.mode === "skip")}
        ${a.mode === "auto" && !a.key_problem && !a.error ? `<details class="mvtip"><summary>Besser: Ziel in ${name} einbinden</summary><p class="hint">Im ${name}-Container das NAS als weiteres Volume einbinden (z. B. <code>${esc(pathVal || "/data/archiv")}</code>) und ${name} neu starten. Dann findet Laterna den Pfad beim nächsten Prüfen selbst.</p></details>` : ""}
        ${a.key_problem || a.error ? `<div class="row"><button class="mvsvckey">${a.key_problem ? "API-Key eintragen…" : "Adresse/API-Key ändern…"}</button>${a.key_problem ? "" : `<button class="mvsvcscan">🔍 Im Netzwerk suchen</button>`}</div><div class="mvsvcdisc"></div>` : ""}
        <div class="mvsvcform"></div></div>`;
    };
    const missingBlock = t => `<div class="mvask" data-add="${t}"><p>${TYPE_LABEL[t]} ist in Laterna nicht eingetragen. Verwaltet ${TYPE_LABEL[t]} diese ${TYPE_WHAT[t]}, kann Laterna dort den neuen Pfad nicht eintragen. Laterna sucht ${TYPE_LABEL[t]} im Netzwerk:</p><div class="mvsvcdisc"></div>
      <div class="row"><button class="mvsvcadd">Adresse von Hand eintragen…</button></div><div class="mvsvcform"></div></div>`;

    // ---- the target is not a root folder in Sonarr/Radarr/Lidarr: Laterna does not add one, it says that it belongs there
    const rootBlock = a => {
      const name = esc(a.name), where = "Settings › Media Management › Root Folders";
      const mount = a.verified ? "" : ` ${name} sieht den Ordner derzeit nicht – dafür zuerst das NAS im ${name}-Container als Volume einbinden (Container neu erstellen), sonst nimmt ${name} ihn nicht an.`;
      return `<p class="mvroothint">ℹ <code>${esc(a.path)}</code> ist in ${name} kein Stammverzeichnis. Lege es dort an (${where}), sonst warnt ${name} bei diesen Titeln.${mount}</p>`;
    };

    const recheck = () => { st.check = null; go(); };

    // ---- the check: a waiting window (Sonarr/Radarr may take up to a minute) with a bar and "Abbrechen"
    const runCheck = (paths, target) => new Promise(resolve => {
      const ctl = new AbortController(), t0 = Date.now(), cid = Math.random().toString(36).slice(2);
      let w = null, done = false, poll = null, tick = null;
      const draw = steps => {
        if (!w) return;
        const li = x => {
          const cls = {ok: "ok", run: "now", err: "bad"}[x.state] || "todo", ico = {ok: "✓", run: `<span class="spin"></span>`, err: "✕"}[x.state] || "○";
          return `<li class="${cls}">${ico} <span>${esc(x.label)}${x.detail ? ` <span class="${x.state === "err" ? "bad" : "muted"}">– ${esc(x.detail)}</span>` : ""}</span></li>`;
        };
        $("#mvwsteps", w).innerHTML = steps.length ? steps.map(li).join("") : `<li class="now"><span class="spin"></span> Wird gestartet…</li>`;
      };
      const open = () => {
        if (done) return;
        w = modal(`<h2>Wird geprüft…</h2><ol class="opsteps" id="mvwsteps"></ol>
          <div class="mvbar mvbusy"><i></i></div><p class="hint" id="mvwt"></p>
          <div class="row mvarrbtns"><button id="mvwx">Abbrechen</button></div>`, "mvarrmodal mvwait");
        w.onclick = null; escOnlyTop(w);
        draw([]);
        $("#mvwx", w).onclick = () => { ctl.abort(); finish(null); };
        new MutationObserver((_, ob) => { if (!document.body.contains(w)) { ob.disconnect(); if (!done) { ctl.abort(); finish(null); } } }).observe(document.body, {childList: true});
        tick = setInterval(() => { const el = w && $("#mvwt", w); if (el) el.textContent = `${Math.round((Date.now() - t0) / 1000)} s`; }, 1000);
        const step = async () => {
          if (done) return;
          try { draw((await api(`/move/check/progress?id=${cid}`)).steps); } catch (e) { /* next round */ }
          if (!done) poll = setTimeout(step, 500);
        };
        step();
      };
      const finish = v => { if (done) return; done = true; clearInterval(tick); clearTimeout(poll); clearTimeout(later); if (w) w.remove(); resolve(v); };
      const later = setTimeout(open, 350);  // a quick check (answers known from before) needs no window
      api("/move/check", {method: "POST", body: {paths, target, arr: st.arr, check_id: cid}, signal: ctl.signal})
        .then(finish, async e => { if (!done) { finish(null); if (e.name !== "AbortError") await uiAlert(e.message); } });
    });

    // ---- the result: a window of its own - what happens, what is skipped, and the button that starts it
    const confirmDialog = (paths, target) => {
      const c = st.check;
      const bad = c.units.filter(u => u.problem), n = c.units.length - bad.length;
      const asks = c.arr.length;  // not connected ones have their own button ("… suchen & verbinden")
      const d = modal(`<h2>${c.ok ? "Verschieben?" : "Verschieben nicht möglich"}</h2>
        ${c.ok ? `<p class="mvsum1"><b>${n} ${n === 1 ? "Eintrag" : "Einträge"}</b> · ${gb(c.total)} → <code>${esc(c.target)}</code>${c.free != null ? ` <span class="muted">(${gb(c.free)} frei)</span>` : ""}</p>` : ""}
        ${c.problems.map(p => `<p class="bad">✕ ${esc(p)}</p>`).join("")}
        <div class="mvconf">
          ${c.create_target ? `<p>📁 Der Ordner <code>${esc(c.target)}</code> wird angelegt</p>` : ""}
          ${c.arr.map(arrLine).join("")}
          ${c.arr.filter(a => a.root_hint).map(rootBlock).join("")}
          ${(c.arr_missing || []).map(t => `<p class="mvmiss"><span class="hint">ℹ ${TYPE_LABEL[t]} ist nicht verbunden – Pfade dort werden nicht nachgezogen</span> <button class="cfmiss">🔍 ${TYPE_LABEL[t]} suchen &amp; verbinden…</button></p>`).join("")}
          ${c.warnings.filter(w => !c.arr.some(a => w.startsWith(a.name)) && !w.startsWith("Den Ordner ")).map(w => `<p class="hint">⚠ ${esc(w)}</p>`).join("")}
          ${bad.length ? `<p class="bad">Wird übersprungen:</p><p class="hint">${bad.map(u => `${esc(u.title)}: ${esc(u.problem)}`).join("<br>")}</p>` : ""}
        </div>
        ${c.ok ? `<p class="hint">Die Originale werden erst gelöscht, wenn die Kopie vollständig ist.</p>` : ""}
        <div class="row mvarrbtns">${asks ? `<button id="cfarr" style="margin-right:auto">${esc(c.arr.map(a => a.name).join(" / "))} ändern…</button>` : ""}
          ${c.ok ? `<button class="primary" id="cfok">${n} verschieben (${gb(c.total)})</button><button id="cfx">Abbrechen</button>` : `<button class="primary" id="cfx">Schließen</button>`}</div>`, "mvarrmodal");
      d.onclick = null; escOnlyTop(d);
      $("#cfx", d).onclick = () => d.remove();
      const ar = $("#cfarr", d); if (ar) ar.onclick = () => { d.remove(); arrDialog(); };
      d.querySelectorAll(".cfmiss").forEach(b => b.onclick = () => { d.remove(); arrDialog(); });
      const ok = $("#cfok", d);
      if (ok) {
        ok.focus();
        ok.onclick = async () => {
          // the progress window comes at once; until the server has started, it shows a running bar
          d.remove();
          progDone = false;
          progM = modal(`<h2>Medien verschieben</h2><div id="mvprog"><ol class="opsteps"><li class="now"><span class="spin"></span> Wird gestartet…</li></ol>
            <div class="mvbar mvbusy"><i></i></div></div>`, "mvprogmodal");
          progM.onclick = null; escOnlyTop(progM);
          try { await api("/move/start", {method: "POST", body: {paths, target, arr: st.arr}}); progress(); }
          catch (e) { progM.remove(); await uiAlert(e.message); st.check = null; foot(); }
        };
      }
    };

    const arrDialog = () => {
      const c = st.check;
      if (!c) return;
      const names = [...c.arr.map(a => a.name), ...(c.arr_missing || []).map(t => TYPE_LABEL[t])];
      const d = modal(`<h2>${esc(names.join(" / ") || "Dienste")}: neuen Pfad eintragen?</h2>
        <p class="mvdest">Laterna verschiebt nach <code>${esc(c.target)}</code></p>
        ${c.arr.map(arrBlock).join("")}${(c.arr_missing || []).map(missingBlock).join("")}
        <div class="row mvarrbtns"><button class="primary" id="arrok">Weiter</button><button id="arrx">Abbrechen</button></div>`, "mvarrmodal");
      d.onclick = null; escOnlyTop(d);
      d.querySelectorAll(".mvask[data-svc]").forEach(box => {
        const pin = box.querySelector(".mvarrpath");
        if (pin) {
          pin.onfocus = () => { const r = box.querySelector('input[value="path"]'); if (r) r.checked = true; };
          pin.onkeydown = e => { if (e.key === "Enter") $("#arrok", d).click(); };
        }
        const key = box.querySelector(".mvsvckey");
        if (key) key.onclick = () => svcForm(box.querySelector(".mvsvcform"), {id: box.dataset.svc, type: box.dataset.type}, d);
        const scan = box.querySelector(".mvsvcscan");
        if (scan) scan.onclick = () => discoverServices(box.querySelector(".mvsvcdisc"), {type: box.dataset.type, label: TYPE_LABEL[box.dataset.type] || "Dienst",
          pick: f => svcForm(box.querySelector(".mvsvcform"), {id: box.dataset.svc, type: f.type, url: f.url}, d)});
      });
      d.querySelectorAll(".mvask[data-add]").forEach(box => {
        box.querySelector(".mvsvcadd").onclick = () => svcForm(box.querySelector(".mvsvcform"), {type: box.dataset.add}, d);
        discoverServices(box.querySelector(".mvsvcdisc"), {type: box.dataset.add, label: TYPE_LABEL[box.dataset.add],
          pick: f => svcForm(box.querySelector(".mvsvcform"), {type: f.type, url: f.url, name: f.title}, d)});
      });
      $("#arrx", d).onclick = () => d.remove();
      $("#arrok", d).onclick = () => {
        const next = {...st.arr};
        for (const box of d.querySelectorAll(".mvask[data-svc]")) {
          const id = box.dataset.svc;
          const mode = (box.querySelector(`input[name="mvarr_${CSS.escape(id)}"]:checked`) || {}).value;
          if (mode === "path") {
            const pin = box.querySelector(".mvarrpath"), path = pin.value.trim();
            if (!path) { pin.focus(); pin.classList.add("bad"); return; }
            next[id] = {mode, path};
          } else if (mode === "skip") next[id] = {mode};
          else delete next[id];
        }
        st.arr = next; d.remove(); recheck();
      };
      const first = d.querySelector(".mvarrpath");
      if (first && !first.value) first.focus();
    };

    // Sonarr/Radarr right here: address + API key, saved like under Einstellungen › Dienste (and listed there)
    const svcForm = async (el, {id, type, url, name}, dlg) => {
      let cur = null;
      if (id) { try { cur = ((await api("/services")).services || []).find(x => x.id === id) || null; } catch (e) { /* new entry then */ } }
      const label = TYPE_LABEL[type] || type;
      const port = TYPE_PORT[type] || 8989;
      el.innerHTML = `<div class="mvsvc"><div class="frow"><label>Adresse von ${esc(label)}</label><input class="sv_url" autocomplete="off" data-lpignore="true" data-1p-ignore data-form-type="other" value="${esc(url || (cur ? cur.url : ""))}" placeholder="z. B. http://192.168.1.10:${port}" spellcheck="false"></div>
        <div class="frow"><label>API-Key</label><input class="sv_key secret" name="laterna-svc-key" autocomplete="new-password" data-lpignore="true" data-1p-ignore data-form-type="other" spellcheck="false" placeholder="${cur && cur.key_set ? "gespeichert – leer lassen = unverändert" : `aus ${esc(label)}: Settings › General › API Key`}"></div>
        <div class="row"><button class="primary sv_save">Speichern &amp; erneut prüfen</button><button class="sv_test">Verbindung testen</button><button class="sv_cancel">Abbrechen</button><span class="hint sv_msg"></span></div>
        <p class="hint">Wird unter Einstellungen › Metadaten &amp; Dienste › Dienste gespeichert und ist dort sichtbar.</p></div>`;
      const msg = $(".sv_msg", el);
      const data = () => ({id: cur ? cur.id : null, type, name: cur ? cur.name : (name || label), url: $(".sv_url", el).value.trim(), api_key: $(".sv_key", el).value.trim()});
      $(".sv_cancel", el).onclick = () => { el.innerHTML = ""; };
      $(".sv_test", el).onclick = async () => {
        msg.className = "hint sv_msg"; msg.textContent = "prüfe…";
        let r; try { r = await api("/services/test", {method: "POST", body: data()}); } catch (e) { r = {ok: false, error: e.message}; }
        msg.className = "sv_msg " + (r.ok ? "ok" : "bad");
        msg.textContent = r.ok ? `✓ Verbindung klappt${r.version ? ` (Version ${r.version})` : ""}` : `✕ ${r.error}`;
      };
      $(".sv_save", el).onclick = async () => {
        try { await api("/services", {method: "POST", body: data()}); }
        catch (e) { msg.className = "sv_msg bad"; msg.textContent = e.message; return; }
        alertsRecheck();
        if (dlg) dlg.remove();
        recheck();
      };
      $(url ? ".sv_key" : ".sv_url", el).focus();  // found in the network: only the API key is missing
    };

    // ---- same layout as on the source: from <nas>/Filme/X into <archiv> -> asks whether <archiv>/Filme is meant (created if missing)
    const tgtOf = o => st.layout[o.data.path] || o.data.path;
    const layoutPending = () => { const c = st.check, o = other(st.active); return !!(c && c.layout && o.data && !(o.data.path in st.layout)); };
    const layoutDialog = (hint, from) => {
      const d = modal(`<h2>Wohin genau?</h2>
        <p>Auf der Quelle liegen die Einträge im Ordner <code>${esc(hint.rel)}</code>. ${hint.exists ? `Auf dem Ziel gibt es diesen Ordner schon.` : `Auf dem Ziel gibt es diesen Ordner noch nicht.`}</p>
        <label class="mvchoice"><input type="radio" name="mvlay" value="sug" checked><span>In <code>${esc(hint.target)}</code> verschieben – gleiche Ordnerstruktur${hint.exists ? "" : ` (Ordner „${esc(hint.rel)}“ wird angelegt)`}</span></label>
        <label class="mvchoice"><input type="radio" name="mvlay" value="here"><span>Direkt in <code>${esc(from)}</code> verschieben</span></label>
        <label class="mvchoice"><input type="radio" name="mvlay" value="own"><span>Eigenen Ordner anlegen: <code>${esc(from.replace(/\/$/, ""))}/</code><input id="layname" value="${esc(hint.rel)}" spellcheck="false" placeholder="Ordnername, z. B. Filme/Klassiker"></span></label>
        <p class="bad" id="layerr" hidden></p>
        <div class="row" style="margin-top:1em"><button class="primary" id="layok">Weiter</button><button id="layx">Abbrechen</button></div>`, "mvarrmodal");
      d.onclick = null; escOnlyTop(d);
      const name = $("#layname", d), err = $("#layerr", d);
      name.onfocus = () => { d.querySelector('input[value="own"]').checked = true; };
      name.onkeydown = e => { if (e.key === "Enter") $("#layok", d).click(); };
      $("#layx", d).onclick = () => d.remove();
      $("#layok", d).onclick = () => {
        const v = d.querySelector('input[name="mvlay"]:checked').value;
        let to = v === "sug" ? hint.target : from;
        if (v === "own") {
          const parts = name.value.trim().split("/").map(x => x.trim()).filter(Boolean);
          if (!parts.length || parts.some(x => x === "." || x === ".." || x.startsWith(".") || x.includes("\\"))) {
            err.textContent = "Bitte einen gültigen Ordnernamen eingeben (ohne „..“, nicht mit Punkt beginnend)."; err.hidden = false; name.focus(); return;
          }
          to = from.replace(/\/$/, "") + "/" + parts.join("/");
        }
        st.layout[from] = to;
        d.remove(); recheck();
      };
      $("#layok", d).focus();
    };

    const askedMissing = new Set();  // "not connected" is asked once per dialog, not at every check
    const go = async () => {
      const p = st.panes[st.active], o = other(st.active);
      if (st.busy || !p.sel.size || !o.data) return;
      const paths = [...p.sel], target = tgtOf(o);
      // what was chosen for Sonarr/Radarr/Lidarr (path by hand, skip) belongs to that target only
      if (st.arrTarget !== target) { st.arr = {}; st.arrTarget = target; }
      if (st.check && st.check.ok && !layoutPending() && st.check.target === target) return confirmDialog(paths, target);
      st.busy = true; foot();
      const c = await runCheck(paths, target);
      st.busy = false;
      if (!c) { foot(); return; }  // cancelled
      st.check = c; foot();
      const newMissing = (c.arr_missing || []).filter(t => !askedMissing.has(t));
      newMissing.forEach(t => askedMissing.add(t));
      if (!c.problems.length && c.layout && !(o.data.path in st.layout)) return layoutDialog(c.layout, o.data.path);
      if (!c.problems.length && (c.arr.some(a => a.ask) || newMissing.length)) return arrDialog();
      confirmDialog(paths, target);
    };

    let s = {};
    try { s = await api("/move/status"); } catch (e) { /* loadPlaces shows the error */ }
    loadPlaces();
    // a move still running (dialog was closed), or one that ended since the window was last open (also with an error): show it
    if (s.running || (s.finished && s.items && localStorage.getItem("mvseen") !== String(s.finished))) progress();
  }

  SECTIONS.netzwerk = async el => {
    const [s, sh] = await Promise.all([srv(), api("/shares")]);
    const cap = sh.capability;
    el.innerHTML = `<h3 class="fhead">Netzwerkfreigaben (NFS / SMB)</h3>${cap.mount_capable ? "" : `<p class="bad">Einbinden nicht möglich: ${cap.problems.map(esc).join(" · ")}</p>`}
      <div class="row"><button class="primary" id="netbrowse">🌐 Netzwerk durchsuchen…</button><button id="manualshare">Manuell eintragen</button>${/from=mediatheken/.test(location.hash) ? `<button id="netback" title="Zurück zu den Mediatheken" style="margin-left:auto">← Zurück</button>` : ""}</div>
      <div class="liblist sharelist">${sh.shares.map(x => `<div class="libline shareline"><span class="libico">${IC.network}</span>
        <div class="libtext"><b>${esc(x.name)}<span class="spill ${x.mounted ? "on" : "off"}">${x.mounted ? "eingebunden" : "getrennt"}</span></b>
          <span class="muted" title="${esc(x.source)} → ${esc(x.mount_point)}">${x.type.toUpperCase()}${x.smb_active ? " " + esc(x.smb_active) : ""} · <code>${esc(x.source)}</code> → <code>${esc(x.mount_point)}</code>${x.read_only ? " · nur lesen" : ""}</span>
          ${!x.mounted && x.last_error ? `<span class="bad">${esc(x.last_error)}</span>` : ""}</div>
        <span class="sharebtns">${x.mounted ? `<button data-assign="${esc(x.mount_point)}" title="Unterordner einer Mediathek zuordnen">${ICON.folderadd}</button><button data-unmount="${x.id}" title="Trennen">⏏</button>`
          : `<button data-mount="${x.id}" title="Einbinden">⟳</button>`}<button data-edit="${x.id}" title="Bearbeiten">${ICON.pencil}</button><button class="danger" data-del="${x.id}" title="Entfernen">✕</button></span></div>`).join("")
        || "<p class='hint'>Noch keine Freigabe.</p>"}</div><hr>`;
    form(el, [
      {k: "lan_networks", label: "Zusätzliche LAN-Netzwerke", ph: "z. B. 10.8.0.0/24", hint: "Durch Komma getrennte Netzwerke, die zusätzlich zu den privaten Adressbereichen als Heimnetz gelten (für Fernzugriff und Qualität)."},
      {k: "no_auth_networks", label: "Liste der IP-Adressen und Netzwerke, die keine Authentifizierung benötigen", ph: "z. B. 192.168.1.50/32",
        hint: "<span class='bad'>Vorsicht:</span> Geräte aus diesen Netzwerken sind ohne Anmeldung als Administrator angemeldet. Nur für vertrauenswürdige Geräte wie einen Smart-TV-Browser verwenden."},
      {k: "webhooks_enabled", type: "check", label: "Webhooks aktiviert", hint: "Erlaube dem Server, Ereignisse an externe Dienste zu senden (siehe Webhooks)."},
    ], s.values, saveServer);
    const back = $("#netback", el); if (back) back.onclick = () => { location.hash = "mediatheken"; };
    $("#netbrowse", el).onclick = () => browseDialog(null, {shareOnly: true});
    $("#manualshare", el).onclick = () => {
      const m = modal(`<h2>Freigabe manuell eintragen</h2><div class="settings"><label>Name</label><input id="n" style="width:100%"><label>Typ</label><select id="t" style="width:100%"><option value="smb">SMB / CIFS</option><option value="nfs">NFS</option></select>
        <label>Host oder IP</label><input id="h" style="width:100%"><label>Freigabe bzw. Exportpfad</label><input id="s" style="width:100%"><label>Benutzer (SMB)</label><input id="u" style="width:100%"><label>Passwort (SMB)</label><input id="p" type="password" style="width:100%">
        <label style="color:inherit"><input type="checkbox" id="ro" checked style="min-width:0;width:auto"> nur lesen</label></div><div class="row"><button class="primary" id="ok">Einbinden</button><button id="x">Abbrechen</button></div>`);
      $("#x", m).onclick = () => m.remove();
      $("#ok", m).onclick = async () => { try { const r = await api("/shares", {method: "POST", body: {name: $("#n", m).value, type: $("#t", m).value, host: $("#h", m).value, share: $("#s", m).value, username: $("#u", m).value || null, password: $("#p", m).value || null, read_only: $("#ro", m).checked}});
        if (r.error) await uiAlert("Gespeichert, aber Einbinden fehlgeschlagen:\n" + r.error); m.remove(); SECTIONS.netzwerk(el); } catch (e) { await uiAlert(e.message); } };
    };
    el.querySelectorAll("[data-mount]").forEach(b => b.onclick = async () => { b.disabled = true; try { await api(`/shares/${b.dataset.mount}/mount`, {method: "POST"}); } catch (e) { await uiAlert(e.message); } SECTIONS.netzwerk(el); });
    el.querySelectorAll("[data-unmount]").forEach(b => b.onclick = async () => { try { await api(`/shares/${b.dataset.unmount}/unmount`, {method: "POST"}); } catch (e) { await uiAlert(e.message); } SECTIONS.netzwerk(el); });
    el.querySelectorAll("[data-del]").forEach(b => b.onclick = async () => { if (await uiConfirm("Freigabe trennen und entfernen?")) { try { await api(`/shares/${b.dataset.del}`, {method: "DELETE"}); } catch (e) { await uiAlert(e.message); } SECTIONS.netzwerk(el); } });
    el.querySelectorAll("[data-edit]").forEach(b => b.onclick = () => shareDialog(sh.shares.find(x => x.id === +b.dataset.edit), () => SECTIONS.netzwerk(el)));
    el.querySelectorAll("[data-assign]").forEach(b => b.onclick = () => assignDialog(b.dataset.assign, {onSaved: () => SECTIONS.netzwerk(el)}));
  };

  SECTIONS.dlna = async el => {
    clearTimers();
    const [s, st, libs] = await Promise.all([srv(), api("/dlna/status"), api("/libraries?all=1")]);
    const chosen = new Set((s.values.dlna_libraries || "").split(",").filter(Boolean).map(Number));
    const all = !chosen.size;
    el.innerHTML = `<div class="remotebox"><span class="globe">📺</span><div>
      <h3 class="${st.running ? "ok" : s.values.dlna_enabled ? "bad" : "muted"}">${st.running ? `DLNA-Server läuft als „${esc(st.name)}“` : s.values.dlna_enabled ? "DLNA-Server konnte nicht starten" : "DLNA-Server ist aus"}</h3>
      <p class="hint">${st.running ? `Erreichbar unter <code>http://${esc(st.ip)}:${st.port}/dlna/description.xml</code>. Fernseher und Receiver im Heimnetz finden Laterna in ihrer Quellen- oder Medienauswahl.`
        : st.error ? esc(st.error) : "Smart-TVs (z. B. Samsung, LG, Sony), AV-Receiver, Konsolen und Apps wie VLC oder Kodi können Laterna dann ohne App durchsuchen und abspielen."}</p></div></div>
      ${st.ip && /^172\.(1[7-9]|2\d|30)\./.test(st.ip) ? `<p class="bad">Die Adresse ${esc(st.ip)} gehört zu einem Docker-Netz. Für DLNA muss der Container im Host-Netzwerk laufen (network_mode: host).</p>` : ""}
      <p class="hint">DLNA kennt keine Anmeldung: jedes Gerät im Heimnetz sieht die unten gewählten Mediatheken. Gesehen-Status und Weiterschauen werden über DLNA nicht erfasst. Laterna spielt die Originaldateien ab, der Fernseher entscheidet, was er kann.</p>
      ${st.clients.length ? `<h3 class="fhead">Gesehene Geräte</h3><table><tr><th>Adresse</th><th>Zuletzt</th><th>Aktivität</th></tr>${st.clients.map(c => `<tr><td>${esc(c.ip)}</td><td>${fmtAgo(c.last)}</td><td class="hint">${c.what.map(esc).join(", ")}</td></tr>`).join("")}</table>` : ""}`;
    form(el, [
      {k: "dlna_enabled", type: "check", label: "DLNA-Server aktivieren", hint: "Erlaubt dem Server das Streamen von Medien zu DLNA-Geräten im Heimnetz (Digital Living Network Alliance)."},
      {k: "dlna_name", label: "Name im Netzwerk", ph: LATERNA.server || "Laterna", hint: "So erscheint Laterna auf dem Fernseher. Leer = Servername."},
      {type: "html", html: `<label>Freigegebene Mediatheken</label>${libs.map(l => `<label class="frow-check"><input type="checkbox" class="dlib" value="${l.id}" ${all || chosen.has(l.id) ? "checked" : ""}> ${libIcon(l.type)} ${esc(l.name)}${l.options.visibility === "hidden" && all ? " <span class='hint'>(ausgeblendet, standardmäßig nicht freigegeben)</span>" : ""}</label>`).join("")}`},
      {k: "dlna_max_age", type: "select", label: "Altersfreigabe für DLNA", options: AGES, hint: "Filme und Serien über dieser Freigabe erscheinen auf DLNA-Geräten nicht, z. B. für den Fernseher im Kinderzimmer."},
    ], {...s.values, dlna_max_age: String(s.values.dlna_max_age ?? "")}, async v => {
      const boxes = [...el.querySelectorAll(".dlib")], picked = boxes.filter(b => b.checked).map(b => b.value);
      await saveServer({...v, dlna_libraries: picked.length === boxes.length ? "" : picked.join(",") || "0"});
      setTimeout(() => SECTIONS.dlna(el.closest("#secbody") || el), 1200);
    });
    el.querySelectorAll(".dlib").forEach(b => b.onchange = () => { const btn = el.querySelector(".fsavebtn"); if (btn) btn.disabled = false; });
    timers.push(setInterval(async () => { try { const x = await api("/dlna/status"); if (x.clients.length !== st.clients.length) SECTIONS.dlna(el); } catch {} }, 10000));
  };

  SECTIONS.desktop = async el => {
    clearTimers();
    const d0 = await api("/desktop"), d = {...d0, files: d0.files.filter(f => f.platform !== "android")};
    const ua = navigator.userAgent, inApp = /LaternaDesktop\//.test(ua);
    // Browsers do not reveal Apple Silicon vs. Intel, so on a Mac both downloads are highlighted
    const os = /Windows/.test(ua) ? "windows" : /Macintosh|Mac OS X/.test(ua) ? "mac" : /Linux/.test(ua) && !/Android/.test(ua) ? "linux" : "";
    const isMine = f => !!os && f.platform.startsWith(os + "-");
    if (!d.files.length) { el.innerHTML = `<p>Die Desktop-App ist auf diesem Server noch nicht bereitgestellt.</p>`; return; }
    const sorted = [...d.files].sort((a, b) => isMine(b) - isMine(a));
    const has = p => d.files.some(f => f.platform.startsWith(p));
    const base = d.public_url || location.origin;
    // not "irm | iex": Windows PowerShell 5.1 may run piped text line by line; a script block runs the whole script
    const cmdWin = `powershell -NoProfile -ExecutionPolicy Bypass -Command "& ([scriptblock]::Create((irm '${base}/desktop/install.ps1') -join [char]10))"`;
    const cmdUnix = `curl -fsSL '${base}/desktop/install.sh' | sh`;
    const cmdBox = (id, title, how, cmd, mine) => `<div class="tvlogin"${mine ? "" : ' style="opacity:.85"'}><p><b>${title}</b>${mine ? ' <span class="ok">· dein System</span>' : ""}<br><span class="hint">${how}</span></p>
      <div class="copyrow"><code id="${id}">${esc(cmd)}</code><button data-copy="${id}">Kopieren</button></div></div>`;
    const boxes = [
      has("windows") && {mine: os === "windows", html: cmdBox("dcwin", "Windows", "Startmenü › „PowerShell“ öffnen, Befehl einfügen (Rechtsklick) und Enter drücken.", cmdWin, os === "windows")},
      (has("mac") || has("linux")) && {mine: os === "mac" || os === "linux", html: cmdBox("dcunix", "macOS / Linux", "Terminal öffnen, Befehl einfügen und Enter drücken.", cmdUnix, os === "mac" || os === "linux")},
    ].filter(Boolean).sort((a, b) => b.mine - a.mine).map(b => b.html).join("");
    el.innerHTML = `<p>Laterna als eigenes Programm für Windows, macOS und Linux: ein eigenes Fenster mit Symbol in der Taskleiste bzw. im Dock, Vollbild, Medientasten und Updates, die sich von selbst installieren.</p>
      ${inApp ? `<p class="ok">Du verwendest gerade die Desktop-App (${esc((ua.match(/LaternaDesktop\/([\d.]+)/) || [])[1] || "")}).</p>` : ""}
      <h3>Installieren (empfohlen)</h3>
      <p>Ein Befehl lädt die App, installiert sie ohne Warnmeldungen von Windows bzw. macOS und trägt diesen Server (<code>${esc(base)}</code>) gleich ein. Admin-Rechte sind nicht nötig.
        ${d.public_url ? "Das funktioniert zu Hause und unterwegs." : admin() ? `<span class="warn">Es ist keine öffentliche Adresse eingetragen, deshalb funktioniert das nur im Heimnetz. Eintragen unter <a href="#fernzugriff" style="color:var(--accent)">Fernzugriff</a>.</span>` : "Das funktioniert nur im Heimnetz dieses Servers."}</p>
      ${boxes}
      <div class="dlbig"><h3>Oder die Datei direkt herunterladen</h3>
      <p>Direkt im Browser geladene Dateien kennt Windows bzw. macOS nicht und warnt beim ersten Start, weil die App nicht bei Microsoft/Apple zertifiziert ist.</p>
      <table class="tvtable"><tr><th>System</th><th>Datei</th><th></th></tr>${sorted.map(f => `<tr><td><b>${esc(f.label)}</b>${isMine(f) ? ` <span class="ok">· dein System</span>` : ""}</td>
        <td><span class="hint">${esc(f.name)} · ${fmtBytes(f.size)}</span></td><td><button data-dl="${esc(f.url)}">Herunterladen</button></td></tr>`).join("")}</table>
      <ul class="helplist">
        <li><b>Windows:</b> <code>Laterna-Setup-…exe</code> starten. Bei der SmartScreen-Warnung auf <i>Weitere Informationen</i> › <i>Trotzdem ausführen</i> klicken.</li>
        <li><b>macOS:</b> Zip öffnen und <i>Laterna</i> in <i>Programme</i> ziehen. Beim ersten Start <i>Fertig</i> klicken, dann <i>Systemeinstellungen</i> › <i>Datenschutz &amp; Sicherheit</i> › <i>Dennoch öffnen</i>. Apple Silicon = M1 und neuer, ältere Macs = Intel (Apple-Menü › <i>Über diesen Mac</i>).</li>
        <li><b>Linux:</b> ausführbar machen (<code>chmod +x Laterna-*.AppImage</code>) und starten. Manche Distributionen brauchen <code>libfuse2</code>.</li></ul>
      <p>Beim ersten Start einmal die Adresse <code>${esc(base)}</code> eingeben.</p></div>
      <p class="hint">Version ${esc(d.version)} · Server wechseln: Menü <i>Laterna</i> › <i>Server wechseln</i> (Windows/Linux: Menü mit der Alt-Taste einblenden) oder Strg+Umschalt+S, am Mac im Menü <i>Server</i>.</p>`;
    el.querySelectorAll("[data-copy]").forEach(b => b.onclick = async () => { const t = $("#" + b.dataset.copy, el).textContent; try { await navigator.clipboard.writeText(t); toast("Kopiert"); } catch { await uiPrompt("Befehl:", t); } });
    el.querySelectorAll("[data-dl]").forEach(b => b.onclick = () => { location.href = b.dataset.dl; });
  };

  SECTIONS.mobile = async el => {
    clearTimers();
    const [d, apk, webq] = await Promise.all([api("/desktop"), api("/apps/qr?target=apk"), api("/apps/qr?target=web")]);
    const a = d.files.find(f => f.platform === "android");
    const ua = navigator.userAgent, ios = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1), android = /Android/.test(ua);
    const card = (title, mine, body) => `<div class="tvcard"><h3 style="margin-top:0">${title}${mine ? ' <span class="ok" style="font-weight:400">· dein Gerät</span>' : ""}</h3>${body}</div>`;
    const androidCard = card("Android (Handy & Tablet)", android, a ? `<div class="qrrow"><img class="qr" src="${apk.svg}" alt="QR-Code"><div>
        <ol class="tvlist"><li>QR-Code mit dem Handy scannen oder im Browser <a href="${esc(apk.url)}" class="tvlink"><code>${esc(apk.url)}</code></a> öffnen.</li>
        <li>Die <b>Laterna-APK</b> öffnen. Android fragt einmal, ob der Browser Apps installieren darf: <i>Einstellungen</i> › <i>Zulassen</i>.</li>
        <li>Meldet sich beim Installieren <b>Google Play Protect</b> („Schädliche App blockiert“ o. Ä.): den Schalter <i>Trotzdem installieren</i> einschalten, dann <i>OK</i>. Google warnt, weil Laterna nicht aus dem Play Store kommt. Gibt es den Schalter nicht: im Play Store › Profilbild › <i>Play Protect</i> › Zahnrad <i>Apps mit Play Protect scannen</i> kurz ausschalten, installieren und danach wieder einschalten.</li>
        <li>Laterna öffnen und anmelden. Der Server ist schon eingetragen.</li></ol>
        ${android ? `<p><button class="primary" data-dl="${esc(a.url)}">Jetzt herunterladen</button></p>` : ""}
        <p class="hint">Version ${esc(d.android_version)} · ${fmtBytes(a.size)} · ab Android 5. Neue Versionen meldet die App selbst.</p></div></div>`
      : `<p>Die Android-App ist auf diesem Server noch nicht bereitgestellt.</p>`);
    const iosCard = card("iPhone & iPad", ios, `<div class="qrrow"><img class="qr" src="${webq.svg}" alt="QR-Code"><div>
        <ol class="tvlist"><li>QR-Code mit der Kamera scannen oder <a href="${esc(webq.url)}" class="tvlink"><code>${esc(webq.url)}</code></a> in <b>Safari</b> öffnen und anmelden.</li>
        <li>Unten auf <b>Teilen</b> (Quadrat mit Pfeil) tippen, dann <b>Zum Home-Bildschirm</b>.</li>
        <li>Laterna startet von dort wie eine App: ohne Adressleiste, im Vollbild. Updates kommen automatisch mit dem Server.</li></ol>
        <p class="hint">Eine App im App Store bräuchte ein Apple-Entwicklerkonto und einen Mac zum Bauen; die Web-App kann dasselbe.</p></div></div>`);
    el.innerHTML = `<p>Laterna auf Handy und Tablet: als App für Android und als Web-App für iPhone und iPad. Beides funktioniert zu Hause und unterwegs über <a href="${esc(d.public_url || location.origin)}" class="tvlink"><code>${esc(d.public_url || location.origin)}</code></a>.</p>
      <div class="tvcards">${ios ? iosCard + androidCard : androidCard + iosCard}</div>`;
    el.querySelectorAll("[data-dl]").forEach(b => b.onclick = () => { location.href = b.dataset.dl; });
  };

  SECTIONS.androidtv = async el => {
    clearTimers();
    const [d, apk] = await Promise.all([api("/desktop"), api("/apps/qr?target=apk")]);
    const a = d.files.find(f => f.platform === "android");
    if (!a) { el.innerHTML = `<p>Die Android-App ist auf diesem Server noch nicht bereitgestellt.</p>`; return; }
    const short = apk.url.replace(/^https?:\/\//, "");
    el.innerHTML = `<p>Die Laterna-App für Android läuft auch auf Fernsehern und Sticks mit <b>Android TV, Google TV</b> (Sony, Philips, TCL, Hisense, Chromecast mit Google TV, Nvidia Shield …) und <b>Amazon Fire TV</b>. Dort zeigt sie die gleiche Fernseh-Oberfläche wie die Samsung-App, bedient mit der Fernbedienung.</p>
      <div class="tvcards">
      <div class="tvcard"><h3 style="margin-top:0">Amazon Fire TV</h3><ol class="tvlist">
        <li>Im Amazon Appstore die App <b>Downloader</b> (von AFTVnews) installieren.</li>
        <li><i>Einstellungen</i> › <i>Mein Fire TV</i> › <i>Entwickleroptionen</i> › <i>Apps unbekannter Herkunft installieren</i> › <b>Downloader</b> einschalten. Fehlen die Entwickleroptionen: unter <i>Mein Fire TV</i> › <i>Info</i> siebenmal auf den Gerätenamen klicken.</li>
        <li>Downloader öffnen und als Adresse <code class="big">${esc(short)}</code> eingeben, dann <i>Installieren</i>.</li></ol></div>
      <div class="tvcard"><h3 style="margin-top:0">Android TV / Google TV</h3><ol class="tvlist">
        <li>Im Play Store die App <b>Downloader</b> (von AFTVnews) installieren.</li>
        <li><i>Einstellungen</i> › <i>Apps</i> › <i>Sicherheit &amp; Einschränkungen</i> › <i>Unbekannte Quellen</i> › <b>Downloader</b> erlauben. Bei Google TV vorher unter <i>System</i> › <i>Info</i> siebenmal auf <i>Android TV OS-Build</i> klicken.</li>
        <li>Downloader öffnen und als Adresse <code class="big">${esc(short)}</code> eingeben, dann <i>Installieren</i>.</li></ol></div></div>
      <p>Beim ersten Start zeigt der Fernseher einen <b>6-stelligen Code</b>: <a href="${esc(d.public_url || location.origin)}/link" class="tvlink" target="_blank" rel="noopener"><code>${esc(d.public_url || location.origin)}/link</code></a> öffnen, anmelden und den Code eingeben. Neue Versionen meldet die App selbst. Server ändern: Menü-Taste der Fernbedienung.</p>
      <p class="hint">Version ${esc(d.android_version)} · ${esc(a.name)} · ${fmtBytes(a.size)}</p>
      <details class="tvhelp" open><summary>Und andere Fernseher?</summary><ul class="helplist">
        <li><b>Samsung (Tizen):</b> eigene App, siehe <a href="#samsungtv" style="color:var(--accent)">Samsung TV</a>.</li>
        <li><b>LG (webOS):</b> eigene Apps gehen nur über den LG-Entwicklermodus, der nach 50 Stunden abläuft und ein LG-Entwicklerkonto braucht. Bis dahin: <a href="#dlna" style="color:var(--accent)">DLNA</a> (LG findet Laterna unter <i>Medienwiedergabe</i>) oder ein Fire-TV- bzw. Google-TV-Stick.</li>
        <li><b>Apple TV:</b> braucht eine App aus dem App Store (Mac und Apple-Entwicklerkonto). Bis dahin vom iPhone per AirPlay oder mit einer DLNA-App wie VLC oder Infuse.</li>
        <li><b>Alle anderen Smart-TVs und Receiver:</b> <a href="#dlna" style="color:var(--accent)">DLNA</a>.</li></ul></details>`;
  };

  SECTIONS.samsungtv = async el => {
    clearTimers();
    const st = await api("/tizen/status");
    const cert = st.certificate, me = LATERNA.user;
    const step = (n, title, done, body) => `<div class="tvstep ${done ? "done" : ""}"><div class="tvnum">${done ? "✓" : n}</div><div class="tvbody"><h3>${title}</h3>${body}</div></div>`;
    // "device::UE55KU6170::0" -> "Samsung UE55KU6170"
    const tvName = t => t.model ? t.model : (t.banner || "").split("::").filter(x => x && x !== "device" && !/^\d+$/.test(x)).map(x => "Samsung " + x)[0] || "Samsung TV";
    const ready = t => t.covered && t.developer_mode;
    const tvCard = t => {
      const inst = (t.apps || {}).laterna, test = (t.apps || {}).test, outdated = inst && inst.version !== st.version && inst.shell !== st.shell;  // since TV app 1.46 the shell loads the rest from the server
      const errBox = t.last_error ? `<p class="bad" style="font-size:.9rem">Letzte Installation fehlgeschlagen: ${esc(t.last_error)}</p>` : "";
      if (t.remote) {
        const rstate = !t.covered ? `<span class="bad">Noch kein Samsung-Zertifikat: den Helfer erneut starten, er führt durch die Anmeldung.</span>`
          : !inst ? `<span class="muted">Noch nicht installiert: Helfer starten.</span>`
          : outdated ? `<span class="warn">Update verfügbar: ${esc(inst.version)} → ${esc(st.version)}. Zum Aktualisieren den Helfer erneut starten.</span>` : `<span class="ok">Laterna ${esc(inst.shell === st.shell ? st.version : inst.version)} ist aktuell</span>`;
      return `<div class="tvcard"><div class="tvcardhead">${IC.tv}<div style="flex:1"><b>${esc(t.label || tvName(t))}</b> <button class="linkbtn" data-label="${esc(t.ip)}" data-cur="${esc(t.label || "")}" title="Namen vergeben, z. B. Wohnzimmer">✎ Name</button><br>
          <span class="hint">${t.label ? esc(tvName(t)) + " · " : ""}${t.ip ? `<span title="Interne IP des Fernsehers in seinem Netzwerk">🏠 ${esc(t.ip)}</span> · ` : ""}über den Helfer auf deinem PC · Tizen ${esc(t.platform_version || "?")}</span></div></div>
          <p>${rstate}</p>${errBox}<div class="row">${!admin() ? `<span class="hint">Installieren und Aktualisieren übernimmt der Administrator.</span>` : ""}<button ${admin() ? "" : "hidden"} class="${!inst || outdated ? "primary" : ""}" data-helper="1">${!inst ? "Mit Helfer installieren" : outdated ? "Mit Helfer aktualisieren" : "Mit Helfer neu installieren"}</button>
          ${t.can_remove ? `<button class="danger" data-rmtv="${esc(t.ip)}" title="Fernseher aus Laterna entfernen (die App am Fernseher bleibt)">Aus Laterna entfernen</button>` : ""}</div></div>`;
      }
      const state = !t.developer_mode ? `<span class="bad">Nicht erreichbar: Fernseher eingeschaltet? Entwicklermodus noch an?</span>`
        : !t.covered ? `<span class="bad">Noch nicht im Samsung-Zertifikat: unten unter „Einrichtung“ erneut bei Samsung anmelden.</span>`
        : !inst ? `<span class="muted">Bereit zur Installation</span>`
        : outdated ? `<span class="warn">Update verfügbar: ${esc(inst.version)} → ${esc(st.version)}</span>` : `<span class="ok">Laterna ${esc(inst.shell === st.shell ? st.version : inst.version)} ist aktuell</span>`;
      const main = !inst ? "Laterna installieren" : outdated ? "Auf " + st.version + " aktualisieren" : "Neu installieren";
      return `<div class="tvcard"><div class="tvcardhead">${IC.tv}<div style="flex:1"><b>${esc(t.label || tvName(t))}</b> <button class="linkbtn" data-label="${esc(t.ip)}" data-cur="${esc(t.label || "")}" title="Namen vergeben, z. B. Wohnzimmer">✎ Name</button><br>
        <span class="hint">${t.label ? esc(tvName(t)) + " · " : ""}${esc(t.ip)} · Tizen ${esc(t.platform_version || "?")}${t.added_by_name ? ` · eingerichtet von ${t.added_by_me ? "dir" : esc(t.added_by_name)}` : ""}</span></div></div>
        <p>${state}</p>${errBox}
        <div class="row">${!admin() ? `<span class="hint">Installieren und Aktualisieren übernimmt der Administrator.</span>` : `<button class="${!inst || outdated ? "primary" : ""}" data-inst="${esc(t.ip)}" data-app="laterna" ${ready(t) ? "" : "disabled"}>${esc(main)}</button>`}
          ${inst && t.can_remove ? `<button data-uninst="${esc(t.ip)}" data-app="laterna">Vom Fernseher entfernen</button>` : ""}
          ${test && t.can_remove ? `<button data-uninst="${esc(t.ip)}" data-app="test" title="Die Test-App wird nicht mehr gebraucht">Test-App entfernen</button>` : ""}
          ${t.can_remove ? `<button class="danger" data-rmtv="${esc(t.ip)}" title="Fernseher aus Laterna entfernen (die App am Fernseher bleibt)">Aus Laterna entfernen</button>` : ""}</div></div>`;
    };
    const setupDone = st.tvs.length > 0 && !!cert && st.tvs.every(t => t.covered);
    // Users outside the server's network: a helper on a PC in the TV's network installs the app
    const helperGuide = `<div class="tvcard" id="tvhelper" style="border-left:4px solid var(--accent)"><h3 style="margin-top:0">Fernseher bei dir zu Hause einrichten</h3>
      <p>Du bist gerade nicht im Netzwerk dieses Servers. Damit Laterna trotzdem auf deinen Samsung-Fernseher kommt, übernimmt ein kleiner <b>Helfer auf einem PC in deinem Netzwerk</b> die Installation. Er braucht keine Installation und keine Admin-Rechte und läuft nur, solange das Fenster offen ist.</p>
      <ol class="tvlist">
        <li><b>Entwicklermodus am Fernseher einschalten:</b> Apps öffnen, auf der Fernbedienung <b>1 2 3 4 5</b> drücken, <b>Developer mode</b> auf <b>On</b> und als <b>Host PC IP</b> die IP-Adresse des PCs eintragen, auf dem du den Helfer startest. Der Helfer zeigt sie dir an. Danach den Fernseher ganz aus- und wieder einschalten (Ein/Aus-Taste lange drücken).</li>
        <li><b>Helfer auf dem PC starten:</b> <button class="primary" id="tvremote">Befehl für den Helfer anzeigen</button><div id="tvremotebox"></div></li>
        <li>Der Helfer findet den Fernseher, führt beim ersten Mal durch die <b>Samsung-Anmeldung</b> (im Browser, dafür brauchst du ein kostenloses Samsung-Konto) und installiert Laterna.</li>
        <li>Am Fernseher erscheint ein <b>6-stelliger Code</b>: <a href="${esc(location.origin)}/link" class="tvlink" target="_blank" rel="noopener"><code>${esc(location.origin)}/link</code></a> öffnen und eingeben.</li></ol>
      <p class="hint">Updates: Die TV-App zeigt an, wenn eine neue Version da ist. Dann den Helfer einfach erneut starten. Kein PC zur Hand? Ein Fire-TV- oder Google-TV-Stick am Fernseher geht ganz ohne Helfer: <a href="#androidtv" style="color:var(--accent)">Android TV &amp; Fire TV</a>.</p></div>`;
    const autoBox = admin() ? `<label class="frow-check" style="margin:.4em 0 1em"><input type="checkbox" id="tvauto" ${st.auto_update ? "checked" : ""}> Laterna am Fernseher automatisch aktualisieren</label>
      <p class="hint" style="margin-top:-.6em">Die TV-App fragt bei jedem Start nach einer neuen Version. Laterna installiert sie dann selbst und die App startet neu, nie mitten in einem Film. Voraussetzung: Entwicklermodus noch an.</p>` : "";
    const anyInstalled = st.tvs.some(t => (t.apps || {}).laterna);
    const steps = `
      ${step(1, "Entwicklermodus am Fernseher einschalten", st.tvs.some(t => t.developer_mode), `<ol class="tvlist">
        <li>Fernseher einschalten und die <b>Apps</b>-Übersicht öffnen (Smart Hub › Apps).</li>
        <li>Auf der Fernbedienung nacheinander <b>1 2 3 4 5</b> drücken. Ein Fenster „Developer Mode“ erscheint. Bei Fernbedienungen ohne Zifferntasten über die Bildschirm-Zifferntaste <i>123</i> eingeben.</li>
        <li><b>Developer mode</b> auf <b>On</b> stellen und als <b>Host PC IP</b> diese Adresse eintragen: <code class="big">${esc(st.server_ip || location.hostname)}</code></li>
        <li>Mit <b>OK</b> bestätigen und den Fernseher <b>ganz ausschalten und wieder einschalten</b> (Ein/Aus-Taste der Fernbedienung lange drücken, bis das Samsung-Logo erscheint).</li>
        <li>Nach dem Neustart steht oben im Apps-Bereich „Developer Mode“.</li></ol>`)}
      ${step(2, "Fernseher mit Laterna verbinden", st.tvs.length > 0, `<p>Laterna liest dabei die Geräte-ID (DUID), auf die Samsung das Zertifikat ausstellt.</p>
        <div class="row"><button class="primary" id="tvscan">Fernseher im Netzwerk suchen</button><input id="tvip" placeholder="oder IP-Adresse, z. B. 192.168.1.30" style="min-width:260px"><button id="tvadd">Verbinden</button></div>
        <div id="tvfound"></div>`)}
      ${step(3, "Bei Samsung anmelden und Zertifikat holen", setupDone, `<p>Samsung erlaubt eigene Apps nur mit einem kostenlosen Entwicklerzertifikat, das an die Fernseher gebunden ist. Dafür braucht es ein <b>Samsung-Konto</b> (das gleiche wie für Smart Hub, oder neu unter account.samsung.com).</p>
        ${cert ? `<p class="ok">Zertifikat vorhanden für ${cert.duids.length} Fernseher${cert.email ? ` (${esc(cert.email)})` : ""}, gültig bis ${fmtDay(cert.valid_until)}.${st.tvs.every(t => t.covered) ? "" : " <span class='bad'>Neu verbundene Fernseher sind noch nicht enthalten: bitte erneut anmelden.</span>"}</p>` : ""}
        <p>Die Samsung-Anmeldung schickt ihr Ergebnis an <code>localhost:4794</code> auf <b>deinem</b> Computer. Ein kleiner Helfer nimmt es dort entgegen und reicht es an Laterna weiter. Er läuft nur einmal, braucht keine Installation und keine Admin-Rechte.</p>
        <p><button class="${setupDone ? "" : "primary"}" id="tvlogin" ${st.tvs.length ? "" : "disabled"}>${cert ? "Erneut anmelden / Zertifikat erneuern" : "Anmeldung starten"}</button></p><div id="tvloginbox"></div>`)}`;
    el.innerHTML = `<p>Laterna als App auf Samsung-Fernsehern mit Tizen (ab 2015): Startseite, Mediatheken, Serien und Wiedergabe mit dem Samsung-Player.${st.local ? " Im Netzwerk dieses Servers installiert Laterna die App direkt; für Fernseher in einem anderen Netzwerk übernimmt ein kleiner Helfer auf einem PC dort die Installation." : ""}</p>
      ${st.tvs.length ? `<h3>${st.space === "home" ? "Fernseher in deinem Haushalt" : "Deine Fernseher"}</h3><div class="tvcards">${st.tvs.map(tvCard).join("")}</div>${autoBox}<div id="tvjob"></div>
        ${anyInstalled ? `<p class="hint">Anmelden am Fernseher: Beim ersten Start zeigt die App einen <b>6-stelligen Code</b>. Öffne <a href="${esc(location.origin)}/link" class="tvlink" target="_blank" rel="noopener"><code>${esc(location.origin)}/link</code></a>, du bist dort schon als <b>${esc(me.display_name)}</b> angemeldet, und gib den Code ein. Danach fragt der Fernseher „Wer schaut?“.</p>` : ""}` : `<div id="tvjob"></div>`}
      ${(st.others || []).length ? `<details class="tvhelp"><summary>Fernseher anderer Benutzer (${st.others.length}, nur für Admins sichtbar)</summary><table class="tvtable"><tr><th>Fernseher</th><th>Benutzer</th><th>Status</th><th></th></tr>
        ${st.others.map(t => `<tr><td><b>${esc(t.label || tvName(t))}</b><br><span class="hint">${esc(t.ip)}</span></td><td>${esc(t.added_by_name || "?")}</td><td>${t.developer_mode ? "<span class='ok'>erreichbar</span>" : "<span class='muted'>nicht erreichbar</span>"}</td>
        <td><button class="danger" data-rmtv="${esc(t.ip)}">Aus Laterna entfernen</button></td></tr>`).join("")}</table></details>` : ""}
      ${!st.local || st.tvs.some(t => t.remote) ? helperGuide : ""}
      ${!st.local ? "" : setupDone ? `<details class="tvhelp tvsetup"><summary>Einrichtung · weiteren Fernseher hinzufügen</summary>${steps}</details>` : `<h3>Einrichtung</h3>${steps}`}
      <details class="tvhelp"><summary>Probleme?</summary><ul class="helplist">
        <li><b>Nicht erreichbar:</b> Entwicklermodus aus, falsche Host-PC-IP oder der Fernseher wurde danach nicht neu gestartet. Manche Modelle vergessen den Modus nach einem Firmware-Update.</li>
        <li><b>„Geräte-ID nicht lesbar“:</b> Fernseher kurz ausschalten und erneut verbinden. Alte Modelle antworten beim ersten Versuch oft nicht.</li>
        <li><b>Installation abgelehnt (118):</b> Eine Version mit anderem Zertifikat ist schon installiert: am Fernseher unter Apps löschen. Oder der Fernseher ist zu alt für die App.</li>
        <li><b>Zertifikat erst später gültig:</b> Samsung stellt Zertifikate manchmal mit Startzeit in der Zukunft aus. Ein paar Minuten warten.</li>
        <li><b>Helfer startet nicht:</b> Unter Windows im Startmenü „PowerShell“ öffnen und den Befehl dort einfügen. Alternativ unten „Ohne Helfer“ verwenden.</li></ul></details>`;
    const ta = $("#tvauto", el); if (ta) ta.onchange = async () => { try { await api("/tizen/settings", {method: "POST", body: {auto_update: ta.checked}}); toast(ta.checked ? "Automatische Updates an" : "Automatische Updates aus"); } catch (e) { await uiAlert(e.message); } };
    el.querySelectorAll("[data-label]").forEach(b => b.onclick = async () => {
      const v = await uiPrompt("Name für diesen Fernseher (z. B. Wohnzimmer, Kinderzimmer Anna). Leer = Modellname.", b.dataset.cur);
      if (v === null) return;
      try { await api(`/tizen/tvs/${encodeURIComponent(b.dataset.label)}`, {method: "PATCH", body: {label: v}}); SECTIONS.samsungtv(el); } catch (e) { await uiAlert(e.message); }
    });
    const showHelper = async () => {
      const box = $("#tvremotebox", el); if (!box) return;
      let R; try { R = await api("/tizen/remote", {method: "POST"}); } catch (e) { box.innerHTML = `<p class="bad">${esc(e.message)}</p>`; return; }
      box.innerHTML = `<div class="tvlogin"><p><b>Windows:</b> Startmenü › „PowerShell“ öffnen, Befehl einfügen (Rechtsklick) und Enter:</p>
        <div class="copyrow"><code id="rcwin">${esc(R.windows)}</code><button data-copy="rcwin">Kopieren</button></div>
        <p><b>macOS / Linux:</b> Terminal öffnen, einfügen und Enter:</p><div class="copyrow"><code id="rcunix">${esc(R.unix)}</code><button data-copy="rcunix">Kopieren</button></div>
        <p class="hint">Der Befehl gilt eine Stunde. Diese Seite aktualisiert sich, sobald der Fernseher eingerichtet ist.</p></div>`;
      box.querySelectorAll("[data-copy]").forEach(b => b.onclick = async () => { const t = $("#" + b.dataset.copy, box).textContent; try { await navigator.clipboard.writeText(t); toast("Kopiert"); } catch { await uiPrompt("Befehl:", t); } });
      const sig = JSON.stringify(st.tvs.map(t => [t.duid, (t.apps || {}).laterna]));
      timers.push(setInterval(async () => { try { const n = await api("/tizen/status"); if (JSON.stringify(n.tvs.map(t => [t.duid, (t.apps || {}).laterna])) !== sig) { toast("Fernseher aktualisiert"); SECTIONS.samsungtv(el); } } catch {} }, 5000));
    };
    const rb = $("#tvremote", el); if (rb) rb.onclick = showHelper;
    el.querySelectorAll("[data-helper]").forEach(b => b.onclick = () => { const h = $("#tvhelper", el); if (h) { h.scrollIntoView({behavior: "smooth", block: "start"}); showHelper(); } });
    const bindTable = () => {
      el.querySelectorAll("[data-inst]").forEach(b => b.onclick = () => install(b.dataset.inst, b.dataset.app));
      el.querySelectorAll("[data-uninst]").forEach(b => b.onclick = async () => { if (!await uiConfirm(`${st.apps[b.dataset.app].name} vom Fernseher entfernen?`)) return; try { await api("/tizen/uninstall", {method: "POST", body: {ip: b.dataset.uninst, app: b.dataset.app}}); SECTIONS.samsungtv(el); } catch (e) { await uiAlert(e.message); } });
      el.querySelectorAll("[data-rmtv]").forEach(b => b.onclick = async () => { if (!await uiConfirm("Fernseher aus Laterna entfernen? (Die App auf dem Fernseher bleibt.)")) return; try { await api(`/tizen/tvs/${encodeURIComponent(b.dataset.rmtv)}`, {method: "DELETE"}); SECTIONS.samsungtv(el); } catch (e) { await uiAlert(e.message); } });
    };
    bindTable();
    const addTv = async ip => { const box = $("#tvfound", el); box.innerHTML = `<p class="hint">Verbinde mit ${esc(ip)}…</p>`;
      try { await api("/tizen/tvs", {method: "POST", body: {ip}}); SECTIONS.samsungtv(el); } catch (e) { box.innerHTML = `<p class="bad">${esc(e.message)}</p>`; } };
    if (st.local) {
    $("#tvadd", el).onclick = () => { const ip = $("#tvip", el).value.trim(); if (ip) addTv(ip); };
    $("#tvscan", el).onclick = async () => {
      const box = $("#tvfound", el); box.innerHTML = "<p class='hint'>Suche Samsung-Fernseher (3 Sekunden)…</p>";
      try {
        const found = await api("/tizen/discover", {method: "POST"});
        box.innerHTML = found.length ? `<table><tr><th>Gefunden</th><th>Entwicklermodus</th><th></th></tr>${found.map(f => `<tr><td><b>${esc(f.name)}</b> <span class="hint">${esc(f.model)} · ${esc(f.ip)}</span></td>
          <td>${f.developer_mode ? "<span class='ok'>an</span>" : "<span class='bad'>aus (Schritt 1)</span>"}</td><td>${f.known ? "<span class='ok'>verbunden</span>" : `<button data-addip="${esc(f.ip)}" ${f.developer_mode ? "" : "disabled"}>Verbinden</button>`}</td></tr>`).join("")}</table>`
          : "<p class='hint'>Kein Samsung-Fernseher gefunden. Ist er eingeschaltet und im selben Netz? Sonst die IP-Adresse oben eintragen (am TV unter Einstellungen › Allgemein › Netzwerk › Netzwerkstatus).</p>";
        box.querySelectorAll("[data-addip]").forEach(b => b.onclick = () => addTv(b.dataset.addip));
      } catch (e) { box.innerHTML = `<p class="bad">${esc(e.message)}</p>`; }
    };
    $("#tvlogin", el).onclick = async () => {
      const box = $("#tvloginbox", el);
      let L; try { L = await api("/tizen/login", {method: "POST"}); } catch (e) { box.innerHTML = `<p class="bad">${esc(e.message)}</p>`; return; }
      box.innerHTML = `<div class="tvlogin"><p><b>Windows:</b> Startmenü › „PowerShell“ öffnen und diesen Befehl einfügen (Rechtsklick fügt ein), dann Enter:</p>
        <div class="copyrow"><code id="cmdwin">${esc(L.windows)}</code><button data-copy="cmdwin">Kopieren</button></div>
        <p><b>macOS / Linux:</b> Terminal öffnen und einfügen:</p><div class="copyrow"><code id="cmdunix">${esc(L.unix)}</code><button data-copy="cmdunix">Kopieren</button></div>
        <p>Der Helfer öffnet die Samsung-Anmeldung im Browser. Nach dem Login erscheint „Anmeldung an Laterna übergeben“, und hier geht es von selbst weiter.</p>
        <p class="hint" id="tvlstatus">⏳ Warte auf die Samsung-Anmeldung…</p>
        <details><summary class="hint">Ohne Helfer (fortgeschritten)</summary><ol class="tvlist"><li>Im Browser die Entwicklertools öffnen (F12), Reiter <b>Netzwerk</b>, „Log beibehalten“ (Preserve log) aktivieren.</li>
          <li><a href="${esc(L.login_url)}" target="_blank" style="color:var(--accent)">Samsung-Anmeldung öffnen</a> und anmelden. Am Ende meldet der Browser einen Verbindungsfehler zu localhost:4794, das ist richtig.</li>
          <li>In der Netzwerkliste den Eintrag <b>callback</b> anklicken, unter <b>Payload</b> bzw. „Anfrage“ die Ansicht „Quelle“ wählen und den Text (beginnt mit <code>state=</code>) kopieren.</li>
          <li>Hier einfügen: <textarea id="tvpayload" rows="3" style="width:100%"></textarea><button id="tvmanual">Übernehmen</button></li></ol></details></div>`;
      box.querySelectorAll("[data-copy]").forEach(b => b.onclick = async () => { try { await navigator.clipboard.writeText($("#" + b.dataset.copy, box).textContent); toast("Kopiert"); } catch { await uiPrompt("Befehl:", $("#" + b.dataset.copy, box).textContent); } });
      $("#tvmanual", box).onclick = async () => { try { await api("/tizen/login/manual", {method: "POST", body: {ticket: L.ticket, payload: $("#tvpayload", box).value}}); } catch (e) { await uiAlert(e.message); } };
      const poll = setInterval(async () => {
        try {
          const s = await api(`/tizen/login/${L.ticket}`);
          $("#tvlstatus", box).innerHTML = `${s.status === "done" ? "✅" : s.status === "error" ? "❌" : "⏳"} ${esc(s.message)}`;
          $("#tvlstatus", box).className = s.status === "done" ? "ok" : s.status === "error" ? "bad" : "hint";
          if (s.status === "done") { clearInterval(poll); setTimeout(() => SECTIONS.samsungtv(el), 1500); }
          if (s.status === "error") clearInterval(poll);
        } catch { clearInterval(poll); }
      }, 2000);
      timers.push(poll);
    };
    }
    const install = async (ip, appKey) => {
      const box = $("#tvjob", el); box.innerHTML = "<pre class='tvlog'>Starte…</pre>";
      let j; try { j = await api("/tizen/install", {method: "POST", body: {ip, app: appKey || "laterna"}}); } catch (e) { box.innerHTML = `<p class="bad">${esc(e.message)}</p>`; return; }
      const poll = setInterval(async () => {
        const s = await api(`/tizen/jobs/${j.job}`);
        box.innerHTML = `<pre class="tvlog ${s.status}">${esc(s.log.join("\n"))}</pre>`;
        if (s.status !== "running") { clearInterval(poll); if (s.status === "done") { toast(`${st.apps[appKey || "laterna"].name} installiert`); setTimeout(() => SECTIONS.samsungtv(el), 2500); } }
      }, 1200);
      timers.push(poll);
      box.scrollIntoView({behavior: "smooth", block: "center"});
    };
  };

  SECTIONS.transcoder = async el => {
    const s = await srv(), hw = s.hw;
    el.innerHTML = `<table><tr><th>ffmpeg</th><td>${hw.ffmpeg_found ? esc(hw.ffmpeg_version) : "<span class='bad'>nicht gefunden</span>"}</td></tr><tr><th>Hardware-Beschleunigung</th><td><b>${esc(hw.selected)}</b>
      (konfiguriert: ${esc(hw.configured)}) · VAAPI ${hw.vaapi ? "✓" : "–"} · NVENC ${hw.nvenc ? "✓" : "–"} · QSV ${hw.qsv ? "✓" : "–"} · V4L2 ${hw.v4l2m2m ? "✓" : "–"}</td></tr>
      <tr><th>Details</th><td class="hint">${hw.details.map(esc).join("<br>")}</td></tr></table><p><button id="redetect">Hardware neu erkennen</button></p><hr>`;
    form(el, [
      {k: "hwaccel", type: "select", label: "Hardware-Beschleunigung", options: [["auto", "Automatisch (empfohlen)"], ["vaapi", "VAAPI (Intel/AMD)"], ["qsv", "Intel Quick Sync (QSV)"], ["nvenc", "NVIDIA NVENC"], ["v4l2m2m", "V4L2 (Raspberry Pi)"], ["software", "Aus (nur CPU)"]],
        hint: "Automatisch nimmt den ersten funktionierenden Grafikchip. Funktioniert die gewählte Methode nicht, transcodiert Laterna auf der CPU. Der Grafikchip muss in den Container eingehängt sein (Intel/AMD: /dev/dri, NVIDIA: GPU freigeben)."},
      {k: "transcoder_quality", type: "select", label: "Transcoder-Qualität", options: [["auto", "Automatisch"], ["speed", "Geschwindigkeit bevorzugen"], ["quality", "Qualität bevorzugen (mehr CPU)"]], hint: "Vom Software-Transcoder benutztes Qualitätsprofil."},
      {type: "html", html: `<label>Temporäres Verzeichnis für Transcoder</label><input value="${esc(s.transcode_dir)}" readonly><p class="hint">Gesetzt über LATERNA_TRANSCODE_DIR im Container.</p>`},
      {k: "background_preset", type: "select", label: "Hintergrund-Umcodierung x264 voreingestellt", options: [["ultrafast", "Ultraschnell"], ["superfast", "Superschnell"], ["veryfast", "Sehr schnell"], ["faster", "Schneller"], ["fast", "Schnell"], ["medium", "Mittel"], ["slow", "Langsam"]],
        hint: "Preset für „Optimierte Versionen“. Langsamere Werte ergeben bessere Qualität und kleinere Dateien, dauern aber deutlich länger."},
      {k: "disable_video_transcode", type: "check", label: "Deaktiviere Video-Transcodierung", hint: "Video wird nur noch direkt abgespielt oder umgepackt. Ton wird gegebenenfalls weiter konvertiert."},
      {k: "max_transcodes", type: "select", label: "Maximale gleichzeitige Videotranskodierungen", options: [1, 2, 3, 4, 6, 8, 12, 16].map(n => [String(n), String(n)])},
      {k: "max_background", type: "select", label: "Maximale gleichzeitige Hintergrund-Videotranskodierungen", options: [["1", "1"], ["2", "2"], ["3", "3"]], hint: "Wird nach einem Neustart wirksam."},
    ], {...s.values, max_transcodes: String(s.values.max_transcodes), max_background: String(s.values.max_background)}, async v => { await saveServer({...v, max_transcodes: +v.max_transcodes, max_background: +v.max_background}); if ("hwaccel" in v) setTimeout(() => SECTIONS.transcoder(el), 600); });
    $("#redetect", el).onclick = async e => {
      const b = e.currentTarget; b.disabled = true; b.textContent = "Erkenne …";
      try {
        const r = await api("/system/detect-hardware", {method: "POST"});
        await SECTIONS.transcoder(el);
        toast(r.selected === "software" ? "Erkennung abgeschlossen: kein nutzbarer Grafikchip, Laterna transcodiert auf der CPU" : `Erkennung abgeschlossen: ${r.selected}`);
      } catch (err) { b.disabled = false; b.textContent = "Hardware neu erkennen"; await uiAlert(err.message); }
    };
  };

  SECTIONS.sprachen = async el => {
    const s = await srv();
    form(el, [
      {k: "auto_select_tracks", type: "check", label: "Ton- &amp; Untertitelspuren automatisch auswählen", hint: "Wenn möglich Ton- und Untertitelspuren in der bevorzugten Sprache wählen. Gilt für Benutzer ohne eigene Einstellung (Mein Konto › Sprachen)."},
      {k: "default_audio_lang", type: "select", label: "Bevorzugte Tonsprache", options: LANGS},
      {k: "default_sub_mode", type: "select", label: "Untertitel-Modus", options: SUBMODES},
      {k: "default_sub_lang", type: "select", label: "Bevorzugte Sprache für Untertitel", options: LANGS},
    ], s.values, saveServer);
  };

  SECTIONS.aufgaben = async el => {
    const [s, m] = await Promise.all([srv(), api("/maintenance")]);
    const hours = Array.from({length: 24}, (_, h) => [String(h), `${h}:00`]);
    form(el, [
      {k: "maint_start", type: "select", label: "Startzeit für Wartungsmaßnahmen", options: hours, hint: "Uhrzeit, zu der die automatische Wartung startet (einmal täglich)."},
      {k: "maint_end", type: "select", label: "Uhrzeit, zu der laufende Wartungsmaßnahmen unterbrochen werden", options: hours},
      {k: "optimize_db_weekly", type: "check", label: "Datenbank wöchentlich optimieren"},
      {k: "clean_packages_weekly", type: "check", label: "Alte Pakete wöchentlich entfernen", hint: "Poster und Standbilder von Einträgen, die es nicht mehr gibt."},
      {k: "clean_cache_weekly", type: "check", label: "Alte Cache-Dateien wöchentlich entfernen"},
      {k: "maint_scan_all", type: "check", label: "Alle Mediatheken während der Wartungsmaßnahmen aktualisieren"},
      {k: "maint_analyze", type: "check", label: "Medienanalyse während der Wartungsmaßnahmen nachholen", hint: "Dateien ohne technische Daten (Dauer, Codecs) erneut untersuchen."},
      {k: "maint_auto_optimize", type: "check", label: "Automatisch optimieren", hint: "Wie bei den großen Streaming-Diensten: Dateien, die ein Gerät nicht direkt abspielen kann, bekommen nachts eine optimierte Version (TV 1080p). Pro Mediathek abschaltbar (Mediathek › Erweitert)."},
      {k: "maint_refresh_meta", type: "check", label: "Erneuere Metadaten der Mediatheken regelmäßig", hint: "Titel ohne TMDB-Treffer alle drei Tage erneut suchen."},
      {k: "optimize_dir", label: "Ordner für optimierte Versionen", browse: true, browseTitle: "Ordner für optimierte Versionen wählen", hint: "Pfad im Container. Standard ist der Konfigurationsordner auf der Systemplatte; besser eine Freigabe auf der NAS – über „Durchsuchen…“ auswählen oder im Netzwerk neu einbinden."},
      {k: "offline_dir", label: "Ordner für Offline-Kopien (Handy/Tablet)", browse: true, browseTitle: "Ordner für Offline-Kopien wählen", check: "/offline/check-dir", slowSave: "der neue Ordner für Offline-Kopien wird geprüft, auf einer NAS dauert das einige Sekunden.", ph: "leer = wie die optimierten Versionen", hint: "Über „Durchsuchen…“ einen Ordner auf dem Server oder auf einer NAS auswählen – eine NAS lässt sich dort auch neu einbinden (wie beim Anlegen einer Mediathek). Leer = gleicher Ordner wie die optimierten Versionen. Nicht innerhalb eines Mediathek-Ordners. Nach einer Änderung bietet Laterna an, die vorhandenen Dateien in den neuen Ordner zu verschieben."},
      {k: "optimize_min_free_gb", type: "number", label: "Mindestens freier Speicher (GB)", hint: "Konvertierungen pausieren, sobald auf dem Ziel-Laufwerk weniger frei ist – auch laufende werden abgebrochen."},
      {k: "offline_min_free_gb", type: "number", label: "Mindestens freier Speicher für Offline-Kopien (GB)", hint: "Nur mit eigenem Ordner für Offline-Kopien. 0 = gleicher Wert wie oben. Ist dieser Ordner voll, warten nur die Offline-Kopien, die übrigen Optimierungen laufen weiter (und umgekehrt)."},
    ], {...s.values, maint_start: String(s.values.maint_start), maint_end: String(s.values.maint_end)}, async v => {
      const r = await saveServer({...v, maint_start: +v.maint_start, maint_end: +v.maint_end});
      const dirsChanged = ["optimize_dir", "offline_dir"].some(k => k in v && (v[k] || "") !== (s.values[k] || ""));
      ["optimize_dir", "offline_dir"].forEach(k => { if (k in v) s.values[k] = v[k]; });
      if (dirsChanged) setTimeout(() => fileMove(true), 300);  // the old files: take them along?
      return r;
    });
    // files made before a folder change stay in the old folder: offer to move them (copy, then delete the old file)
    const mvBox = document.createElement("div");
    mvBox.className = "filemove";
    const mvAfter = el.querySelector("#f_offline_dir")?.closest(".frow");  // right below the two folders
    if (mvAfter) mvAfter.after(mvBox); else el.appendChild(mvBox);
    const GROUP_TXT = {optimized: ["optimierte Version", "optimierte Versionen"], offline: ["Offline-Kopie", "Offline-Kopien"]};
    let mvTimer = 0;
    const fileMove = async ask => {
      clearTimeout(mvTimer);
      let st; try { st = await api("/files/move"); } catch (e) { return; }
      if (!mvBox.isConnected) return;
      const groups = Object.keys(GROUP_TXT).filter(g => st[g] && st[g].elsewhere);
      if (st.running) {
        mvBox.innerHTML = `<p class="hint">⏳ <b>Verschiebe in den neuen Ordner:</b> ${st.done} von ${st.total}${st.current ? ` · ${esc(st.current)}` : ""}${st.failed ? ` · <span class="bad">${st.failed} fehlgeschlagen</span>` : ""}</p>`;
        mvTimer = setTimeout(() => fileMove(false), 2000);
        return;
      }
      mvBox.innerHTML = (st.error && st.finished_at ? `<p class="hint bad">${esc(st.error)}</p>` : "") + groups.map(g => {
        const n = st[g].elsewhere, t = GROUP_TXT[g];
        return `<p class="hint sharenote">${n} ${n === 1 ? t[0] + " liegt" : t[1] + " liegen"} noch im alten Ordner (${fmtBytes(st[g].elsewhere_size)}). <button type="button" data-mvgroup="${g}">In <code>${esc(st[g].target)}</code> verschieben</button></p>`;
      }).join("");
      mvBox.querySelectorAll("[data-mvgroup]").forEach(b => b.onclick = () => startMove(b.dataset.mvgroup, st));
      if (ask && groups.length) {
        const all = groups.map(g => `${st[g].elsewhere} ${st[g].elsewhere === 1 ? GROUP_TXT[g][0] : GROUP_TXT[g][1]}`).join(" und ");
        const size = groups.reduce((n, g) => n + (st[g].elsewhere_size || 0), 0);
        if (await uiConfirm(`Im alten Ordner liegen noch ${all} (${fmtBytes(size)}).\n\nJetzt in den neuen Ordner verschieben? Laterna kopiert sie im Hintergrund, eine Datei nach der anderen, und löscht jede erst danach am alten Ort. Abspielen und Downloads laufen weiter.\n\n„Abbrechen“ = später – der Knopf dafür bleibt hier stehen.`)) startMove(groups.length > 1 ? "" : groups[0], st);
      }
    };
    const startMove = async (group, st) => {
      try { await api("/files/move", {method: "POST", body: {group}}); toast("Dateien werden in den neuen Ordner verschoben"); }
      catch (e) { toast(e.message); }
      fileMove(false);
    };
    fileMove(false);
    el.insertAdjacentHTML("beforeend", `<hr><h3 class="fhead">Letzte Ausführung</h3><table>${Object.entries(m.tasks).map(([k, l]) => `<tr><td>${esc(l)}</td><td>${m.last[k] ? fmtDate(m.last[k]) : "<span class='muted'>noch nie</span>"}</td></tr>`).join("")}</table>
      <p><button id="runnow" ${m.running ? "disabled" : ""}>${m.running ? "Wartung läuft…" : "Wartung jetzt ausführen"}</button></p>
      <p class="hint">Sicherungen (was, wohin, wie oft, mit Passwort) stellst du unter <a href="#sicherung" style="color:var(--accent)">System › Sicherung</a> ein.</p>`);
    $("#runnow", el).onclick = async () => { await api("/maintenance/run", {method: "POST"}); toast("Wartung gestartet"); setTimeout(() => SECTIONS.aufgaben(el.parentElement ? el : el), 1500); };
  };

  const BK_KIND = {auto: "Automatisch", manual: "Von Hand"};
  // Fortschrittsbalken einer laufenden Sicherung/Wiederherstellung (System › Sicherung)
  function bkProgress(s) {
    const pct = s.total ? Math.min(100, Math.round(s.done / s.total * 100)) : 0;
    const amount = s.total ? (s.unit === "bytes" ? `${fmtBytes(s.done) || "0 MB"} von ${fmtBytes(s.total)} · ${pct} %` : `${s.done} von ${s.total} · ${pct} %`) : "";
    return `<div class="offmove bkprog"><span class="ok">${s.action === "restore" ? "Wird wiederhergestellt" : "Sicherung läuft"}${s.phases > 1 ? ` – Schritt ${s.phase} von ${s.phases}` : ""}: ${esc(s.step || "")}</span>${amount ? `<span class="hint">${amount}</span>` : ""}<div class="hbt${s.total ? "" : " indet"}"><i style="width:${s.total ? pct : 30}%"></i></div></div>`;
  }

  // System › Sicherung: was, wohin (Ordner/NAS, OneDrive/Google Drive/Dropbox, WebDAV, S3, rclone), wann, mit Passwort; sichern,
  // herunterladen und wiederherstellen (Ablauf in restore.js, auch für die Ersteinrichtung)
  const loadRestore = () => window.LaternaRestore ? Promise.resolve() : new Promise((ok, fail) => { const sc = document.createElement("script"); sc.src = "/static/restore.js?v=" + (LATERNA.version || ""); sc.onload = ok; sc.onerror = () => fail(new Error("restore.js nicht ladbar")); document.head.appendChild(sc); });
  const TARGET_FIELDS = {
    folder: [["path", "Ordner", "z. B. /mnt/shares/nas/Sicherungen", "text", "Ordner auf dem Server oder einer eingebundenen NAS-Freigabe – über „Durchsuchen…“ auswählen oder dort eine NAS neu einbinden."]],
    webdav: [["url", "WebDAV-Adresse", "https://cloud.example.org/remote.php/dav/files/NAME/Laterna", "text", "Nextcloud/ownCloud: Einstellungen › WebDAV; Synology: WebDAV-Server; die meisten Cloud-Speicher bieten WebDAV."], ["user", "Benutzer", "", "text"], ["password", "Passwort / App-Passwort", "", "password"]],
    s3: [["endpoint", "Endpunkt", "https://s3.eu-central-1.amazonaws.com", "text", "AWS: https://s3.<region>.amazonaws.com · Backblaze B2: https://s3.<region>.backblazeb2.com · MinIO: Adresse des Servers"], ["region", "Region", "eu-central-1", "text"], ["bucket", "Bucket", "", "text"], ["prefix", "Ordner im Bucket (optional)", "laterna", "text"], ["access_key", "Access Key", "", "text"], ["secret_key", "Secret Key", "", "password"]],
    cloud: [["client_id", "App-Kennung (Client-ID)", "", "text"], ["client_secret", "App-Geheimnis (nur Google Drive)", "", "password"]],
    rclone: [["remote", "Ziel", "mega:Laterna", "text", "Name des Eintrags aus der Konfiguration, Doppelpunkt, Ordner."], ["rclone_conf", "rclone-Konfiguration", "[mega]\ntype = mega\nuser = …\npass = …", "textarea", ""]],
  };
  const TARGET_OPTS = [["folder", "Ordner / NAS"], ["cloud:onedrive", "OneDrive"], ["cloud:gdrive", "Google Drive"], ["cloud:dropbox", "Dropbox"],
    ["webdav", "WebDAV (Nextcloud, pCloud, Koofr, MagentaCLOUD, GMX, WEB.DE, Synology …)"], ["s3", "S3 (Amazon, Backblaze B2, Wasabi, Cloudflare R2, Hetzner, MinIO …)"],
    ["rclone", "Andere Anbieter (mit rclone)"]];
  SECTIONS.sicherung = async el => {
    let d = await api("/backup"), timer = 0;
    const t = d.target, when = ts => ts ? new Date(ts * 1000).toLocaleString("de-AT", {day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit"}) : "–";
    let login = null;  // eben abgeschlossene Cloud-Anmeldung {provider, flow, account}
    const selOf = x => x.type === "cloud" ? "cloud:" + x.provider : x.type;
    const fieldsHtml = (type, sel) => TARGET_FIELDS[type].filter(([k]) => k !== "client_secret" || sel === "cloud:gdrive").map(([k, l, ph, kind, hint]) => {
      const v = selOf(t) === sel ? (t[k] || "") : "", set = selOf(t) === sel && t[k + "_set"];
      const inp = kind === "textarea" ? `<textarea id="bt_${k}" rows="6" placeholder="${esc(set ? "(gespeichert – leer lassen, um sie zu behalten)" : ph)}" style="width:100%;font-family:monospace">${esc(v)}</textarea>`
        : `<input id="bt_${k}" type="${kind}" value="${esc(v)}" placeholder="${esc(set ? "(gespeichert – leer lassen, um es zu behalten)" : ph)}" autocomplete="off" style="flex:1;min-width:16em">`;
      return `<label>${l}</label><div class="row" style="gap:.5em">${inp}${k === "path" ? `<button type="button" id="btbrowse">Durchsuchen…</button>` : ""}</div>${hint ? `<p class="hint">${hint}</p>` : ""}`;
    }).join("");
    const targetHtml = sel => {
      const type = sel.split(":")[0], R = window.LaternaRestore || {};
      if (type === "cloud") {
        const prov = sel.split(":")[1], info = d.cloud[prov], mine = selOf(t) === sel;
        const logged = login && login.provider === prov ? login : (mine && t.token_set ? {account: t.account} : null);
        return `<div class="bkcloud"><p>${logged ? `<span class="ok">✓ Angemeldet${logged.account ? " als " + esc(logged.account) : ""}</span>` : "Noch nicht angemeldet."} Sicherungen landen im ${esc(info.where)}.</p>
          <button type="button" class="${logged ? "" : "primary"}" id="btlogin">${logged ? "Neu anmelden" : "Bei " + esc(info.label) + " anmelden"}</button> <span id="btloginmsg" class="hint"></span></div>
          <details class="bkapp"><summary>${info.builtin ? "Eigene App (nicht nötig)" : "App-Kennung"} ${mine && t.client_id ? "(eingetragen)" : ""}</summary>
          <p class="hint">${info.builtin ? `Laterna bringt für ${esc(info.label)} eine App mit – einfach anmelden. Nur ausfüllen, wenn du stattdessen eine eigene App verwenden willst (<a href="${esc(info.app_help)}" target="_blank" rel="noopener" style="color:var(--accent)">Anleitung des Anbieters ↗</a>).` : `Für ${esc(info.label)} legst du einmalig eine eigene App an – „Bei ${esc(info.label)} anmelden“ führt dich Schritt für Schritt durch und trägt die Kennung hier ein. Ändern nur, wenn du eine andere App verwenden willst (<a href="${esc(info.app_help)}" target="_blank" rel="noopener" style="color:var(--accent)">Anleitung des Anbieters ↗</a>).`}</p>
          ${fieldsHtml("cloud", sel)}</details>`;
      }
      const pre = (R.PRESETS || {})[type];
      return (pre ? `<label>Anbieter</label><select id="btpreset">${pre.map(([k, l]) => `<option value="${k}" ${t.type === type && (t.preset || "") === k ? "selected" : ""}>${esc(l)}</option>`).join("")}</select><p class="hint" id="btprehint"></p>` : "")
        + fieldsHtml(type, sel) + (type === "rclone" ? `<p class="hint">${R.RCLONE_HELP || ""}</p>` : "");
    };
    const parts = Object.entries(d.parts_info);
    el.innerHTML = `<p class="hint">Eine Sicherung enthält alles, was du zum Weitermachen brauchst – für den Umzug auf ein anderes System oder nach einem Totalausfall. Wiederherstellen geht hier oder gleich bei der Ersteinrichtung eines neuen Laterna („Aus einer Sicherung wiederherstellen“).</p>
      <div id="bkstatus"></div>
      <h3 class="fhead">Was wird gesichert?</h3>
      <div class="bkparts">${parts.map(([k, p]) => `<label class="chk bkpart"><input type="checkbox" data-part="${k}" ${d.parts.includes(k) ? "checked" : ""}> <b>${esc(p.label)}</b> <span class="hint">${d.sizes[k] ? "ca. " + fmtBytes(d.sizes[k]) : ""}</span><div class="hint">${esc(p.hint)}</div></label>`).join("")}</div>
      <h3 class="fhead">Wohin?</h3>
      <label>Ziel</label><select id="bttype">${TARGET_OPTS.map(([v, l]) => `<option value="${v}" ${v === "rclone" && !d.rclone ? "disabled" : ""}>${esc(l)}${v === "rclone" && !d.rclone ? " – kommt mit dem nächsten Update des Laterna-Containers" : ""}</option>`).join("")}</select>
      <div id="btfields"></div>
      <div class="row" style="gap:.5em;align-items:center;margin:.6em 0"><button id="bttest">Verbindung testen</button><span id="bttestmsg" class="hint"></span></div>
      <h3 class="fhead">Passwort</h3>
      <p class="hint">${d.password_set ? "<span class='ok'>Sicherungen werden mit Passwort verschlüsselt (AES-256).</span>" : "Ohne Passwort kann jeder, der die Datei hat, sie öffnen – sie enthält Benutzer, Einstellungen und (mit „Zugangsdaten“) auch die Passwörter deiner NAS."} Das Passwort gut aufheben: ohne es lässt sich eine verschlüsselte Sicherung nicht wiederherstellen.</p>
      <div class="row" style="gap:.5em;flex-wrap:wrap"><input type="password" id="bkpw1" placeholder="${d.password_set ? "Neues Passwort (leer = behalten)" : "Passwort (mind. 8 Zeichen)"}" autocomplete="new-password"><input type="password" id="bkpw2" placeholder="Passwort wiederholen" autocomplete="new-password">${d.password_set ? `<label class="chk"><input type="checkbox" id="bkpwoff"> Passwort entfernen</label>` : ""}</div>
      <h3 class="fhead">Automatisch</h3>
      <label class="chk"><input type="checkbox" id="bkauto" ${d.auto ? "checked" : ""}> Automatisch sichern</label>
      <div class="row" style="gap:.5em;align-items:center;flex-wrap:wrap;margin-top:.4em"><span>Wann:</span><select id="bkwhen"><option value="">Während der nächtlichen Wartung (ab ${String(d.maint_start ?? 2).padStart(2, "0")}:00, empfohlen)</option><option value="fixed" ${d.at ? "selected" : ""}>Zu einer festen Uhrzeit</option></select><input type="time" id="bkat" value="${esc(d.at || "03:00")}" style="width:7em;${d.at ? "" : "display:none"}"></div>
      <p class="hint" id="bkwhenhint">Empfohlen ist die nächtliche Wartung (Zeitfenster unter <a href="#aufgaben" style="color:var(--accent)">Geplante Aufgaben</a>): Dann schaut kaum jemand, und Laterna erledigt die Sicherung vor dem Aufräumen und Neu-Einlesen.</p>
      ${d.auto && d.next_at ? `<p class="hint">Nächste automatische Sicherung: voraussichtlich ${new Date(d.next_at * 1000).toLocaleString("de-AT", {weekday: "short", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"})} Uhr – die Tage zählen ab der letzten Sicherung, auch einer von Hand.</p>` : ""}
      <div class="row" style="gap:.5em;align-items:center;flex-wrap:wrap;margin-top:.4em"><span>alle</span><select id="bkevery">${[1, 2, 3, 7, 14, 30].map(n => `<option value="${n}" ${d.every_days === n ? "selected" : ""}>${n === 1 ? "Tage (täglich)" : n + " Tage"}</option>`).join("")}</select><span>· die letzten</span><input type="number" id="bkkeep" min="1" max="100" value="${d.keep}" style="width:5em"><span>Sicherungen behalten</span></div>
      <p class="hint">Nach jeder neuen Sicherung löscht Laterna im Ziel die ältesten, sodass nur so viele übrig bleiben – von Hand erstellte zählen mit. Überschrieben wird nichts: jede Sicherung ist eine eigene Datei.</p>
      <div class="row" style="gap:.5em;margin-top:1.2em"><button class="primary" id="bksave">Speichern</button></div>
      <hr><h3 class="fhead">Sichern &amp; Wiederherstellen</h3>
      <div class="row" style="gap:.5em;flex-wrap:wrap"><button class="primary" id="bkrun">Jetzt sichern</button><button id="bkdl">Sicherung herunterladen…</button><label class="btnlike">Sicherungsdatei hochladen und wiederherstellen…<input type="file" id="bkup" accept=".laterna,.zip,application/octet-stream" hidden></label></div>
      <div id="bklist" style="margin-top:1em"></div>`;
    $("#bttype", el).value = selOf(t);
    $("#bkwhen", el).onchange = () => { $("#bkat", el).style.display = $("#bkwhen", el).value ? "" : "none"; };
    const fieldsEl = $("#btfields", el);
    await loadRestore().catch(() => {});
    const curTarget = () => {
      const sel = $("#bttype", el).value, [type, provider] = sel.split(":"), o = {type};
      TARGET_FIELDS[type].forEach(([k]) => { const i = $("#bt_" + k, el); o[k] = i ? i.value.trim() : ""; });
      if (provider) { o.provider = provider; if (login && login.provider === provider) o.login = login.flow; }
      const p = $("#btpreset", el); if (p) o.preset = p.value;
      return o;
    };
    const showFields = () => {
      const sel = $("#bttype", el).value;
      fieldsEl.innerHTML = targetHtml(sel);
      const b = $("#btbrowse", el); if (b) b.onclick = () => browseDialog($("#bt_path", el), {title: "Ordner für Sicherungen wählen"});
      const pre = $("#btpreset", el);
      if (pre) {
        const list = LaternaRestore.PRESETS[sel], hint = () => { const x = list.find(p => p[0] === pre.value); $("#btprehint", el).textContent = x && x[3] ? x[3] + (/[A-Z]{3,}/.test(x[2]) ? " Groß geschriebene Teile der Adresse ersetzen." : "") : ""; };
        pre.onchange = () => {
          const x = list.find(p => p[0] === pre.value); hint(); if (!x || !x[2]) return;
          const [addr, region] = x[2].split("|");
          if (sel === "webdav") $("#bt_url", el).value = addr; else { $("#bt_endpoint", el).value = addr; $("#bt_region", el).value = region || ""; }
        };
        hint();
      }
      const lb = $("#btlogin", el);
      if (lb) lb.onclick = async () => {
        const provider = sel.split(":")[1], c = curTarget();
        try {
          const info = d.cloud[provider], set = (k, v) => { const i = $("#bt_" + k, el); if (i && v) i.value = v; };
          const r = await LaternaRestore.cloudLogin(provider, {client_id: c.client_id || (t.provider === provider && t.client_id) || "", client_secret: c.client_secret,
            builtin: info.builtin || !!(t.provider === provider && t.client_id), label: info.label});
          set("client_id", r.client_id); set("client_secret", r.client_secret);
          login = {provider, flow: r.flow, account: r.account};
          await api("/backup", {method: "PUT", body: {target: curTarget()}});
          toast(`Bei ${d.cloud[provider].label} angemeldet${r.account ? " als " + r.account : ""} – gespeichert`);
          SECTIONS.sicherung(el);
        } catch (e) { if (e.message !== "Anmeldung abgebrochen") toast(e.message); }
      };
    };
    showFields();
    $("#bttype", el).onchange = showFields;
    const curParts = () => [...el.querySelectorAll("[data-part]:checked")].map(c => c.dataset.part);
    // Ein Haken gilt sofort - auch für „Jetzt sichern“ und die automatischen Sicherungen (bisher erst nach „Speichern“)
    const saveParts = async () => {
      const parts = curParts(); if (!parts.length) { toast("Bitte mindestens einen Teil auswählen"); return; }
      try { await api("/backup", {method: "PUT", body: {parts}}); d.parts = parts; toast("Gespeichert – gilt ab der nächsten Sicherung"); } catch (e) { toast(e.message); }
    };
    el.querySelectorAll("[data-part]").forEach(c => c.onchange = () => {
      if (c.dataset.part === "library" && c.checked) $("[data-part=settings]", el).checked = true;
      if (c.dataset.part === "settings" && !c.checked) $("[data-part=library]", el).checked = false;
      saveParts();
    });
    $("#bttest", el).onclick = async () => { const m = $("#bttestmsg", el); m.textContent = "Wird geprüft …"; m.className = "hint";
      try { const r = await api("/backup/test", {method: "POST", body: {target: curTarget()}}); m.textContent = r.message; m.className = "hint " + (r.ok ? "ok" : "bad"); } catch (e) { m.textContent = e.message; m.className = "hint bad"; } };
    $("#bksave", el).onclick = async () => {
      const p1 = $("#bkpw1", el).value, p2 = $("#bkpw2", el).value, off = $("#bkpwoff", el) && $("#bkpwoff", el).checked;
      if (p1 !== p2) { toast("Die Passwörter stimmen nicht überein"); return; }
      const body = {parts: curParts(), target: curTarget(), auto: $("#bkauto", el).checked, every_days: +$("#bkevery", el).value, keep: +$("#bkkeep", el).value,
        at: $("#bkwhen", el).value ? ($("#bkat", el).value || "03:00") : ""};
      if (off) body.new_password = ""; else if (p1) body.new_password = p1;
      try { await api("/backup", {method: "PUT", body}); toast("Sicherung gespeichert"); SECTIONS.sicherung(el); } catch (e) { toast(e.message); }
    };
    const status = async () => {
      const s = await api("/backup/status").catch(() => null); if (!s || !document.body.contains(el)) return;
      const last = s.last || {};
      $("#bkstatus", el).innerHTML = s.running ? bkProgress(s)
        : `<p class="hint">${last.at ? (last.ok ? `<span class="ok">Letzte Sicherung: ${when(last.at)}${BK_KIND[last.kind] ? ` (${BK_KIND[last.kind].toLowerCase()})` : ""}</span> · ${esc(last.name || "")} · ${fmtBytes(last.size)}${last.parts ? `<br>Enthält: ${last.parts.map(k => esc((d.parts_info[k] || {}).label || k)).join(", ")}${Object.keys(d.parts_info).filter(k => !last.parts.includes(k)).length ? ` · <span class="muted">nicht dabei: ${Object.keys(d.parts_info).filter(k => !last.parts.includes(k)).map(k => esc(d.parts_info[k].label)).join(", ")}</span>` : ""}` : ""}` : `<span class="bad">Letzte Sicherung fehlgeschlagen (${when(last.at)}): ${esc(last.error || "")}</span>`) : "Noch keine Sicherung erstellt."}${s.error && !s.running && s.finished_at ? ` · <span class="bad">${esc(s.error)}</span>` : ""}</p>`;
      el.querySelectorAll("#bkrun,#bkdl").forEach(b => b.disabled = s.running);
      clearTimeout(timer);
      if (s.running) timer = setTimeout(status, 1000);
      return s;
    };
    const list = async () => {
      const box = $("#bklist", el); box.innerHTML = `<p class="hint">Sicherungen im Ziel werden geladen …</p>`;
      try {
        const r = await api("/backup/list", {method: "POST", body: {}});
        box.innerHTML = r.items.length ? `<table class="tvtable"><tr><th>Sicherung</th><th>Art</th><th>Erstellt</th><th>Größe</th><th></th></tr>${r.items.map(x => `<tr><td><code>${esc(x.name)}</code></td><td>${BK_KIND[x.kind] || '<span class="muted" title="vor Version 1.4.32 erstellt">–</span>'}</td><td>${when(x.mtime)}</td><td>${fmtBytes(x.size)}</td><td style="white-space:nowrap"><button data-bkrestore="${esc(x.name)}">Wiederherstellen</button> <button class="danger" data-bkdel="${esc(x.name)}">Löschen</button></td></tr>`).join("")}</table>` : `<p class="hint">Im Ziel liegt noch keine Sicherung.</p>`;
      } catch (e) { box.innerHTML = `<p class="hint bad">${esc(e.message)}</p>`; }
    };
    const waitJob = async () => { for (;;) { await new Promise(r => setTimeout(r, 1500)); const s = await status(); if (!s || !s.running) return s; } };
    $("#bkrun", el).onclick = async () => {
      const parts = curParts(); if (!parts.length) { toast("Bitte mindestens einen Teil auswählen"); return; }
      try { if (parts.join() !== d.parts.join()) { await api("/backup", {method: "PUT", body: {parts}}); d.parts = parts; }
        await api("/backup/run", {method: "POST"}); status(); const s = await waitJob(); if (s && s.error) toast(s.error); else { toast("Sicherung erstellt"); list(); } } catch (e) { toast(e.message); }
    };
    $("#bkdl", el).onclick = async () => {
      const parts = curParts(); if (!parts.length) { toast("Bitte mindestens einen Teil auswählen"); return; }
      const m = modal(`<h2>Sicherung herunterladen</h2><p class="muted">${parts.map(k => esc(d.parts_info[k].label)).join(", ")}</p>
        <label class="chk"><input type="radio" name="dlpw" value="saved" ${d.password_set ? "checked" : "disabled"}> Mit dem gespeicherten Passwort verschlüsseln${d.password_set ? "" : " (keins gespeichert)"}</label>
        <label class="chk"><input type="radio" name="dlpw" value="new" ${d.password_set ? "" : "checked"}> Mit diesem Passwort: <input type="password" id="dlpw" autocomplete="new-password" placeholder="mind. 8 Zeichen"></label>
        <label class="chk"><input type="radio" name="dlpw" value="none"> Ohne Passwort</label>
        <div class="row" style="gap:.5em;margin-top:1em"><button class="primary" id="dlgo">Erstellen &amp; herunterladen</button><button id="dlx">Abbrechen</button></div>`);
      $("#dlx", m).onclick = () => m.remove();
      $("#dlgo", m).onclick = async () => {
        const mode = m.querySelector("[name=dlpw]:checked").value, pw = $("#dlpw", m).value;
        if (mode === "new" && pw.length < 8) { toast("Das Passwort muss mindestens 8 Zeichen haben"); return; }
        m.remove();
        try {
          await api("/backup/download", {method: "POST", body: {parts, password: mode === "new" ? pw : "", use_saved_password: mode === "saved"}});
          status(); const s = await waitJob();
          if (s.error) { toast(s.error); return; }
          const f = JSON.parse(s.result || "{}").file;
          if (f) { const a = document.createElement("a"); a.href = "/api/backup/fetch/" + encodeURIComponent(f); a.download = f; document.body.appendChild(a); a.click(); a.remove(); }
        } catch (e) { toast(e.message); }
      };
    };
    $("#bkup", el).onchange = async e => {
      const f = e.target.files[0]; e.target.value = ""; if (!f) return;
      await loadRestore();
      const st = $("#bkstatus", el);
      try { await LaternaRestore.fromFile(f, p => { st.innerHTML = `<div class="offmove"><span class="ok">Wird hochgeladen … ${Math.round(p * 100)} %</span></div>`; }); }
      catch (err) { toast(err.message); }
      status();
    };
    el.addEventListener("click", async e => {
      const r = e.target.closest("[data-bkrestore]"), x = e.target.closest("[data-bkdel]");
      if (r) { await loadRestore(); LaternaRestore.fromTarget(r.dataset.bkrestore); }
      if (x) { if (!await uiConfirm(`${x.dataset.bkdel} im Ziel löschen?`)) return; try { await api("/backup/file/" + encodeURIComponent(x.dataset.bkdel), {method: "DELETE"}); list(); } catch (err) { toast(err.message); } }
    });
    status(); list();
  };

  SECTIONS.extras = async el => {
    const s = await srv();
    form(el, [
      {k: "preroll_paths", head: "Vor dem Film", label: "Vorspann für Filme", ph: "/data/movies/_vorspann/intro.mp4",
        hint: "Kompletter Pfad zu einer Vorspann-Videodatei im Container. Mehrere Pfade durch Komma getrennt laufen in dieser Reihenfolge. Durch Semikolon getrennt wird zufällig einer gewählt. Browser-taugliches MP4 verwenden."},
      {k: "extras_local", type: "check", head: "Trailer auf der Detailseite (Extras)", label: "Trailarr – lokale Trailer-Dateien", hint: "Trailer, die Trailarr in den Filmordner lädt (Ordner „Trailers“ oder Filmname-trailer.mp4)."},
      {k: "extras_youtube", type: "check", label: "YouTube – offizielle Trailer laut TMDB", hint: "Deutsche Trailer, Englisch nur wenn es keinen deutschen gibt, höchstens drei. Werden von YouTube gestreamt."},
    ], s.values, saveServer);
  };

  SECTIONS.email = async el => {
    const st = await api("/settings");
    el.innerHTML = `<p class="hint">Für Einladungen und Passwort-Mails. Status: ${st.mail_configured ? "<span class='ok'>konfiguriert</span>" : "<span class='bad'>nicht konfiguriert</span>"}</p>`;
    form(el, [
      {k: "mail_mode", type: "select", label: "Versandart", options: [["smtp", "Externer SMTP-Server (Mailkonto)"], ["direct", "Eingebauter Mailserver (Direktversand)"]]},
      {k: "smtp_from", label: "Absenderadresse", ph: "laterna@deine-domain.at"},
      {k: "smtp_host", label: "SMTP-Server", ph: "smtp.example.com"}, {k: "smtp_port", label: "Port", ph: "587"},
      {k: "smtp_security", type: "select", label: "Verschlüsselung", options: [["starttls", "STARTTLS"], ["ssl", "SSL/TLS"], ["none", "keine"]]},
      {k: "smtp_user", label: "Benutzer"}, {k: "smtp_password", type: "password", label: "Passwort", ph: st.smtp_has_password ? "gespeichert – leer lassen = unverändert" : ""},
      {k: "mail_hostname", label: "HELO-Hostname (Direktversand)", advanced: true}, {k: "dkim_selector", label: "DKIM-Selector (Direktversand)", advanced: true},
    ], {...st, mail_mode: st.mail_mode || "smtp", smtp_security: st.smtp_security || "starttls"}, saveSettings);
    el.insertAdjacentHTML("beforeend", `<hr><div class="row"><input id="tm" placeholder="Testmail an…" style="min-width:240px"><button id="tsend">Testmail senden</button><button id="mcheck">Direktversand prüfen</button></div><div id="mres"></div>`);
    $("#tsend", el).onclick = async () => { try { const r = await api("/settings/test-mail", {method: "POST", body: {to: $("#tm", el).value}}); toast("Gesendet über " + r.via); } catch (e) { await uiAlert(e.message); } };
    $("#mcheck", el).onclick = async () => { const r = await api("/settings/mail-check"); $("#mres", el).innerHTML = `<p class="${r.problems.length ? "bad" : "ok"}">${r.problems.length ? r.problems.map(esc).join("<br>") : "Keine Probleme gefunden."}</p>`; };
  };

  SECTIONS.anmeldung = async el => {
    const st = await api("/settings");
    el.innerHTML = `<p class="hint">Benutzer melden sich mit Google oder Apple an, wenn deren E-Mail hier als Benutzer existiert oder sie ihr Konto verknüpft haben. Beide Anbieter verlangen HTTPS über die öffentliche Adresse.</p>
      <table><tr><th>Google</th><td>${st.oauth.google.configured ? "<span class='ok'>aktiv</span>" : "<span class='bad'>aus</span>"}</td><td>Weiterleitungs-URI <code>${esc(st.oauth.google.redirect_uri)}</code></td></tr>
      <tr><th>Apple</th><td>${st.oauth.apple.configured ? "<span class='ok'>aktiv</span>" : "<span class='bad'>aus</span>"}</td><td>Return URL <code>${esc(st.oauth.apple.redirect_uri)}</code></td></tr></table>`;
    form(el, [
      {head: "Google", k: "google_client_id", label: "Client-ID", hint: "Google Cloud Console › APIs &amp; Dienste › Anmeldedaten › OAuth-Client-ID (Webanwendung)."},
      {k: "google_client_secret", type: "password", label: "Clientschlüssel", ph: st.google_client_secret_set ? "gespeichert – leer lassen = unverändert" : ""},
      {head: "Apple", k: "apple_client_id", label: "Services ID (Client-ID)"}, {k: "apple_team_id", label: "Team-ID"}, {k: "apple_key_id", label: "Key-ID"},
      {k: "apple_private_key", type: "textarea", label: "Privater Schlüssel (Inhalt der .p8-Datei)", ph: st.apple_private_key_set ? "gespeichert – leer lassen = unverändert" : "-----BEGIN PRIVATE KEY-----"},
    ], {...st, apple_private_key: ""}, v => { if (!v.apple_private_key) delete v.apple_private_key; return saveSettings(v); }, {reload: true});
  };

  SECTIONS.webhooks = async el => {
    const d = await api("/webhooks");
    el.innerHTML = `${d.enabled ? "" : `<p class="bad">Webhooks sind unter Netzwerk deaktiviert.</p>`}<p class="hint">Laterna sendet bei Ereignissen ein JSON per POST an diese Adressen, etwa an Home Assistant (<code>/api/webhook/&lt;id&gt;</code>), n8n oder Discord-Bridges.</p>
      <table><tr><th>URL</th><th>Ereignisse</th><th>Letzter Status</th><th></th></tr>${d.webhooks.map(w => `<tr><td><code>${esc(w.url)}</code></td><td>${w.events.length ? w.events.map(e => esc(d.events[e] || e)).join(", ") : "alle"}</td>
        <td class="hint">${esc(w.last_status || "–")}</td><td><button data-test="${w.id}">Test</button> <button class="danger" data-del="${w.id}">✕</button></td></tr>`).join("") || "<tr><td colspan='4' class='hint'>Noch keine Webhooks.</td></tr>"}</table>
      <h3 class="fhead">Webhook hinzufügen</h3><input id="wurl" placeholder="https://…" style="width:100%"><div class="evchecks">${Object.entries(d.events).filter(([k]) => k !== "test").map(([k, l]) => `<label><input type="checkbox" value="${k}"> ${esc(l)}</label>`).join("")}</div>
      <p class="hint">Ohne Auswahl werden alle Ereignisse gesendet.</p><p><button class="primary" id="wadd">Hinzufügen</button></p>`;
    $("#wadd", el).onclick = async () => { try { await api("/webhooks", {method: "POST", body: {url: $("#wurl", el).value, events: [...el.querySelectorAll(".evchecks input:checked")].map(c => c.value)}}); SECTIONS.webhooks(el); } catch (e) { await uiAlert(e.message); } };
    el.querySelectorAll("[data-test]").forEach(b => b.onclick = async () => { const r = await api(`/webhooks/${b.dataset.test}/test`, {method: "POST"}); toast("Antwort: " + (r.status || "?")); SECTIONS.webhooks(el); });
    el.querySelectorAll("[data-del]").forEach(b => b.onclick = async () => { await api(`/webhooks/${b.dataset.del}`, {method: "DELETE"}); SECTIONS.webhooks(el); });
  };

  // ------------------------------------------------------------ Server: Verwalten
  SECTIONS.mediatheken = async el => {
    const render = async () => {
      const [libs, scan, s] = await Promise.all([api("/libraries?all=1"), api("/scan/status"), srv()]);
      el.innerHTML = `<div class="evbar"><span>${libs.length} Mediathek(en) · Reihenfolge mit ▲▼ gilt überall (Seitenleiste, Startseite, TV)<br><span class="hint">Wer welche Mediathek sieht: <a href="#zugriff">Zugriff &amp; Altersfreigaben</a></span></span><span class="evbtns"><button id="srcmgr" title="NAS-Freigaben (SMB/NFS) hinzufügen, bearbeiten, einbinden">Quellen verwalten</button> <button id="movemedia" title="Filme und Serien auf ein anderes NAS verschieben, mit gleicher Ordnerstruktur">Medien verschieben</button> <button id="addlib">Mediathek hinzufügen</button> ${scan.running ? `<button id="cancelscan">Suchlauf abbrechen</button>` : `<button id="scanall">Alle durchsuchen</button>`}</span></div>
        ${shareNote(libs.filter(l => l.blocked_by).map(l => l.blocked_by))}<div class="liblist">${libs.map(l => `<div class="libline" draggable="true" data-lib="${l.id}"><span class="libgrip" title="Ziehen zum Verschieben">⠿</span>${scan.running && scan.library === l.name ? `<span class="spin"></span>` : `<span class="libico">${ICON[l.icon] || ICON[l.type]}</span>`}
          <div class="libtext"><b>${esc(l.name)}</b><span class="muted">${LIB_TYPES[l.type]} · ${l.item_count} Einträge · ${l.folders.map(esc).join(", ")}${l.blocked_by ? ` · <span class='bad'>Freigabe „${esc(l.blocked_by)}“ nicht verbunden</span>` : l.reachable ? "" : " · <span class='bad'>nicht erreichbar</span>"} · zuletzt ${fmtDate(l.last_scan)}</span>
          ${scan.running && scan.library === l.name ? `<span class="hint">${esc(scan.progress || "")}</span>` : ""}</div>
          <span class="libmove"><button data-up="${l.id}" title="Nach oben" ${libs[0].id === l.id ? "disabled" : ""}>▲</button><button data-down="${l.id}" title="Nach unten" ${libs[libs.length - 1].id === l.id ? "disabled" : ""}>▼</button></span><button data-scan="${l.id}" ${l.blocked_by ? `disabled title="Die Freigabe „${esc(l.blocked_by)}“ ist nicht verbunden – zuerst beheben"` : 'title="Durchsuchen"'}>⟳</button><button data-edit="${l.id}" title="Bearbeiten">${ICON.pencil}</button><button class="danger" data-del="${l.id}" title="Löschen">✕</button></div>`).join("")}</div>`;
      form(el, [{k: "combine_recent", type: "check", label: "„Kürzlich hinzugefügt“ zusammenfassen", hint: "Kürzlich hinzugefügte Einträge aus Mediatheken gleichen Typs erscheinen auf der Startseite in einer gemeinsamen Reihe."}], s.values, saveServer);
      $("#addlib", el).onclick = () => libraryDialog(null, {onSaved: render});
      $("#srcmgr", el).onclick = () => { location.hash = "netzwerk?from=mediatheken"; };  // Quellen = Netzwerkfreigaben (SMB/NFS) unter Netzwerk & Freigaben
      $("#movemedia", el).onclick = () => moveMediaDialog(render);
      const cs = $("#cancelscan", el); if (cs) cs.onclick = async () => { await api("/scan/cancel", {method: "POST"}); setTimeout(render, 800); };
      const sa = $("#scanall", el); if (sa) sa.onclick = async () => { await api("/scan", {method: "POST"}); setTimeout(render, 500); };
      // order everywhere (sidebar, start page, TV menu): move with ▲▼, saved right away
      const move = async (id, d) => {
        const ids = libs.map(l => l.id), i = ids.indexOf(id), j = i + d;
        if (i < 0 || j < 0 || j >= ids.length) return;
        [ids[i], ids[j]] = [ids[j], ids[i]];
        try { await api("/libraries/order", {method: "PUT", body: {ids}}); if (typeof loadNav === "function") loadNav(); render(); } catch (e) { await uiAlert(e.message); }
      };
      // drag & drop (mouse): the line follows the pointer, the new order is saved on drop
      const list = $(".liblist", el); let dragged = null;
      const saveDom = async () => {
        const ids = [...list.querySelectorAll(".libline")].map(x => +x.dataset.lib);
        if (ids.join() === libs.map(l => l.id).join()) return;
        try { await api("/libraries/order", {method: "PUT", body: {ids}}); if (typeof loadNav === "function") loadNav(); toast("Reihenfolge gespeichert"); } catch (e) { await uiAlert(e.message); }
        render();
      };
      list.querySelectorAll(".libline").forEach(line => {
        line.addEventListener("dragstart", e => {
          if (e.target.closest && e.target.closest("button")) { e.preventDefault(); return; }
          dragged = line; line.classList.add("dragging"); e.dataTransfer.effectAllowed = "move";
          try { e.dataTransfer.setData("text/plain", line.dataset.lib); } catch {}
        });
        line.addEventListener("dragend", () => { line.classList.remove("dragging"); if (dragged) { dragged = null; saveDom(); } });
      });
      list.addEventListener("dragover", e => {
        if (!dragged) return;
        e.preventDefault(); e.dataTransfer.dropEffect = "move";
        const over = e.target.closest && e.target.closest(".libline");
        if (!over || over === dragged) return;
        const r = over.getBoundingClientRect();
        list.insertBefore(dragged, e.clientY < r.top + r.height / 2 ? over : over.nextSibling);
      });
      list.addEventListener("drop", e => { if (dragged) e.preventDefault(); });
      el.querySelectorAll("[data-up]").forEach(b => b.onclick = () => move(+b.dataset.up, -1));
      el.querySelectorAll("[data-down]").forEach(b => b.onclick = () => move(+b.dataset.down, 1));
      el.querySelectorAll("[data-scan]").forEach(b => b.onclick = async () => { await api(`/libraries/${b.dataset.scan}/scan`, {method: "POST"}); setTimeout(render, 500); });
      el.querySelectorAll("[data-edit]").forEach(b => b.onclick = () => libraryDialog(libs.find(l => l.id === +b.dataset.edit), {onSaved: render}));
      el.querySelectorAll("[data-del]").forEach(b => b.onclick = async () => { if (await uiConfirm("Mediathek und alle Einträge löschen? Die Dateien bleiben erhalten.")) { await api(`/libraries/${b.dataset.del}`, {method: "DELETE"}); render(); } });
    };
    await render();
    timers.push(setInterval(async () => { try { const s = await api("/scan/status"); if (s.running || el.querySelector(".spin")) render(); } catch {} }, 4000));
  };

  SECTIONS.hochladen = async el => {
    const targets = await api("/upload/targets");
    if (!targets.length) {
      el.innerHTML = `<p class="hint">Dir ist noch kein Upload-Ziel freigegeben. Bitte den Administrator, dir das Hochladen zu erlauben und eine Mediathek dafür freizugeben.</p>`;
      return;
    }
    const VIDEO_EXT = /\.(mkv|mp4|m4v|avi|mov|wmv|ts|m2ts|webm|mpg|mpeg|flv|ogm|ogv|3gp|vob|divx|iso)$/i;  // mirrors config.VIDEO_EXTENSIONS
    el.innerHTML = `<p class="hint">Lade Film- oder Seriendateien hoch – einzeln oder als ganzen Ordner (die Ordnerstruktur bleibt erhalten). Serien werden automatisch erkannt (S01E02 im Dateinamen oder Staffel-Ordner). Sie landen in der gewählten Mediathek und erscheinen nach dem Durchsuchen automatisch. Große Dateien werden bei Verbindungsabbruch fortgesetzt.</p>
      ${targets.length > 1 ? `<div class="frow-inline" style="margin:.6em 0"><label for="uptarget">Ziel-Mediathek</label><select id="uptarget">${targets.map(t => `<option value="${t.id}">${esc(t.name)}</option>`).join("")}</select></div>` : `<input type="hidden" id="uptarget" value="${targets[0].id}">`}
      <p class="hint" id="upfree" style="margin:.1em 0 .5em"></p>
      <label class="uparea" id="uparea"><input type="file" id="upfile" multiple accept="video/*,.mkv,.mp4,.avi,.mov,.m4v,.ts,.webm,.wmv" hidden><b>Dateien auswählen</b><span>oder Dateien und Ordner hierher ziehen</span></label>
      <div class="row" style="margin:.5em 0 .8em"><input type="file" id="updir" webkitdirectory hidden><button type="button" id="updirbtn">📁 Ordner auswählen</button><span class="hint" style="margin:0">z. B. eine Serie mit Staffel-Ordnern</span></div>
      <div class="uplist" id="uplist"></div>`;
    const lib = () => +$("#uptarget", el).value;
    const target = () => targets.find(t => t.id === lib());
    const fmtFree = t => t && t.free != null ? `💾 ${fmtBytes(t.free)} frei${t.total ? " von " + fmtBytes(t.total) : ""}` : "";
    const updFree = () => { const el2 = $("#upfree", el); if (el2) el2.textContent = fmtFree(target()); };
    updFree();
    { const sel = $("#uptarget", el); if (sel && sel.tagName === "SELECT") sel.addEventListener("change", updFree); }
    // Film oder Serie wird erkannt, nicht gewählt: S01E02 / 1x02 im Dateinamen oder ein Staffel-Ordner im Pfad.
    const EP_RE = /[Ss]\d{1,2}[\s._-]*[Ee]\d{1,3}|(?:^|\D)\d{1,2}x\d{1,3}(?!\d)/, SEASON_RE = /^(?:season|staffel|series|s)[\s._-]*\d{1,2}$/i;
    const looksTv = rel => { const parts = rel.split("/"), name = parts.pop(); return parts.some(p => SEASON_RE.test(p.trim())) || EP_RE.test(name); };
    const list = $("#uplist", el), enc = encodeURIComponent;
    const addRow = u => {
      const row = document.createElement("div"); row.className = "uprow";
      const tag = (target() || {}).type === "mixed" ? ` <span class="muted">· ${u.kind === "tv" ? "Serie" : "Film"}</span>` : "";
      row.innerHTML = `<div class="upname">${esc(u.rel)}${tag} <span class="upstat muted">wartet…</span></div><div class="upbar"><i></i></div>`;
      list.appendChild(row);
      return {bar: row.querySelector(".upbar i"), stat: row.querySelector(".upstat")};
    };
    // Upload in Stücken: jede Anfrage trägt höchstens CHUNK Bytes. So greift kein Body-Limit oder Timeout eines Reverse
    // Proxys (NPM puffert eine ganze Anfrage, bevor Laterna sie sieht), und ein Abbruch kostet höchstens ein Stück.
    const CHUNK = 32 * 1024 * 1024, MAX_TRIES = 40;
    const sleep = ms => new Promise(r => setTimeout(r, ms));
    const putChunk = (url, offset, blob, onProgress) => new Promise(res => {
      const xhr = new XMLHttpRequest();
      xhr.open("PUT", url);
      xhr.setRequestHeader("Upload-Offset", offset);
      xhr.timeout = 15 * 60 * 1000;
      xhr.upload.onprogress = e => onProgress(e.loaded);
      xhr.onload = () => { let r = {}; try { r = JSON.parse(xhr.responseText || "{}"); } catch (e) {} res({status: xhr.status, body: r}); };
      xhr.onerror = xhr.ontimeout = xhr.onabort = () => res({status: 0, body: {}});
      xhr.send(blob);
    });
    // u = {file, rel, kind}: rel is the path inside the user's upload folder ("Serie/Staffel 1/Folge.mkv" for folder uploads)
    async function send(u, ui, speed) {
      const file = u.file, q = `lib=${lib()}&name=${enc(u.rel)}&size=${file.size}`, url = `/api/upload/data?${q}&kind=${u.kind}`;
      const show = (done, extra) => { const p = Math.min(100, done / file.size * 100); ui.bar.style.width = p.toFixed(1) + "%"; ui.stat.textContent = extra || `${Math.floor(p)} %${speed.rate ? " · " + fmtBytes(speed.rate) + "/s" : ""}`; };
      let tries = 0, offset = null;
      while (true) {
        try {
          if (offset === null) offset = (await api(`/upload/offset?${q}`)).offset;
          if (offset >= file.size) { show(file.size, "fertig ✓"); return; }
          const t0 = performance.now(), end = Math.min(file.size, offset + CHUNK);
          const r = await putChunk(url, offset, file.slice(offset, end), loaded => show(offset + loaded));
          if (r.status >= 200 && r.status < 300) {
            const dt = (performance.now() - t0) / 1000; if (dt > 0.2) speed.rate = (end - offset) / dt;
            tries = 0;
            if (r.body.done) { show(file.size, "fertig ✓"); return; }
            offset = r.body.received; continue;
          }
          if (r.status === 409) { offset = null; continue; }  // Server hat einen anderen Stand -> neu abfragen
          if (r.status >= 400 && r.status < 500 && ![408, 413, 429].includes(r.status))
            throw Object.assign(new Error(r.body.detail || "HTTP " + r.status), {fatal: true});  // Wiederholen hilft hier nicht
        } catch (e) {
          if (e.fatal || /Upload-Recht|Nur Videodateien|zu groß|Unbekannte Art/.test(e.message || "")) throw e;  // von /upload/offset
        }
        // Netzwerk weg, Proxy-Timeout, Serverneustart …: kurz warten, Stand neu abfragen, an der Abbruchstelle weitermachen
        if (++tries > MAX_TRIES) throw new Error("Verbindung dauerhaft unterbrochen");
        offset = null;
        const wait = Math.min(30, 2 ** Math.min(tries, 5));
        for (let s = wait; s > 0; s--) { ui.stat.textContent = `unterbrochen – neuer Versuch in ${s} s (${tries}/${MAX_TRIES})`; await sleep(1000); }
      }
    }
    let active = 0, wakeLock = null;
    const guard = e => { e.preventDefault(); e.returnValue = ""; };
    async function busy(on) {
      active += on ? 1 : -1;
      if (on && active === 1) {
        window.addEventListener("beforeunload", guard);
        try { wakeLock = await navigator.wakeLock?.request("screen"); } catch (e) { wakeLock = null; }
      } else if (!on && active === 0) {
        window.removeEventListener("beforeunload", guard);
        try { await wakeLock?.release(); } catch (e) {}
        wakeLock = null;
      }
    }
    async function queue(entries) {
      const vids = entries.filter(u => u.file.size > 0 && VIDEO_EXT.test(u.rel));
      const skipped = entries.length - vids.length;
      if (!vids.length) { if (skipped) toast("Keine Videodateien dabei – nichts hochgeladen."); return; }
      // ein hochgeladener Ordner ist als Ganzes eine Serie, sobald eine Datei darin danach aussieht; einzelne Dateien je für sich
      const tvTops = new Set(vids.filter(u => u.rel.includes("/") && looksTv(u.rel)).map(u => u.rel.split("/")[0]));
      const rows = vids.map(u => { u.kind = (u.rel.includes("/") ? tvTops.has(u.rel.split("/")[0]) : looksTv(u.rel)) ? "tv" : "movie"; return [u, addRow(u)]; });
      const head = document.createElement("p"); head.className = "hint"; list.prepend(head);
      const speed = {rate: 0}; let ok = 0, failed = 0;
      await busy(true);
      try {
        for (const [i, [u, ui]] of rows.entries()) {
          head.textContent = `Datei ${i + 1} von ${rows.length} – bitte diese Seite geöffnet lassen.`;
          try { await send(u, ui, speed); ok++; } catch (e) { failed++; ui.stat.textContent = "Fehler: " + e.message; }
        }
      } finally { await busy(false); }
      head.textContent = failed ? `${ok} von ${rows.length} Dateien hochgeladen, ${failed} fehlgeschlagen – einfach erneut auswählen, bereits Übertragenes wird übersprungen.`
                                : `Alle ${ok} Dateien hochgeladen. Die Mediathek wird gleich durchsucht.`;
      toast((failed ? `Upload mit ${failed} Fehler(n) beendet.` : "Upload abgeschlossen – die Mediathek wird durchsucht.") + (skipped ? ` ${skipped} Datei(en) übersprungen (keine Videos).` : ""));
    }
    const fromFiles = files => [...files].map(f => ({file: f, rel: f.webkitRelativePath || f.name}));
    $("#upfile", el).onchange = e => { queue(fromFiles(e.target.files)); e.target.value = ""; };
    $("#updir", el).onchange = e => { queue(fromFiles(e.target.files)); e.target.value = ""; };
    $("#updirbtn", el).onclick = () => $("#updir", el).click();
    // Drag & drop: dropped folders are walked with the FileSystem entry API (entries must be read synchronously in the drop handler)
    const readAll = reader => new Promise((res, rej) => { const acc = []; const step = () => reader.readEntries(es => { if (!es.length) return res(acc); acc.push(...es); step(); }, rej); step(); });
    async function walk(entry, prefix, out) {
      if (entry.isFile) out.push({file: await new Promise((res, rej) => entry.file(res, rej)), rel: prefix + entry.name});
      else if (entry.isDirectory) for (const e of await readAll(entry.createReader())) await walk(e, prefix + entry.name + "/", out);
    }
    // Die ganze Seite nimmt Dateien an, nicht nur die gestrichelte Fläche: daneben fallen gelassen hätte der Browser
    // sonst das Video selbst geöffnet und die Seite (samt laufender Uploads) verlassen.
    const area = $("#uparea", el), cover = document.createElement("div");
    cover.className = "updrop"; cover.hidden = true;
    cover.innerHTML = `<div>${IC.upload}<b>Loslassen zum Hochladen</b><span>Dateien und ganze Ordner</span></div>`;
    el.appendChild(cover);
    const hasFiles = e => [...((e.dataTransfer || {}).types || [])].includes("Files");
    let depth = 0;
    const show = on => { cover.hidden = !on; area.classList.toggle("drag", on); };
    const off = () => { ["dragenter", "dragover", "dragleave", "drop"].forEach(t => window.removeEventListener(t, H[t])); };
    const H = {
      dragenter: e => { if (!el.isConnected) return off(); if (!hasFiles(e)) return; e.preventDefault(); depth++; show(true); },
      dragover: e => { if (!el.isConnected) return off(); if (!hasFiles(e)) return; e.preventDefault(); e.dataTransfer.dropEffect = "copy"; },
      dragleave: e => { if (!hasFiles(e)) return; if (--depth <= 0) { depth = 0; show(false); } },
      drop: async e => {
        if (!el.isConnected) return off();
        if (!hasFiles(e)) return;
        e.preventDefault(); depth = 0; show(false);
        const entries = [...(e.dataTransfer.items || [])].map(i => i.webkitGetAsEntry && i.webkitGetAsEntry()).filter(Boolean);
        const files = [...e.dataTransfer.files];  // vor dem ersten await sichern, danach ist dataTransfer leer
        if (!entries.length) return queue(fromFiles(files));
        const out = [];
        for (const en of entries) await walk(en, "", out);
        queue(out);
      },
    };
    off();  // nach erneutem Öffnen des Abschnitts keine doppelten Handler
    ["dragenter", "dragover", "dragleave", "drop"].forEach(t => window.addEventListener(t, H[t]));
  };

  SECTIONS.benutzer = async el => {
    const [users, st, hhs, own, libs] = await Promise.all([api("/users/access"), api("/settings"), api("/households"), api("/owner").catch(() => ({})), api("/libraries?all=1").catch(() => [])]);
    // "Mediatheken" column (user wish 2026-11-21): how many libraries the user sees + age limit, hidden ones on hover
    const libCol = u => {
      const vis = u.allowed_libraries ? libs.filter(l => u.allowed_libraries.includes(l.id)) : libs, hid = libs.filter(l => !vis.includes(l));
      const age = u.is_admin ? "" : ageLabel(u);
      const txt = !hid.length ? "Alle" : `${vis.length} von ${libs.length}`;
      const tip = hid.length ? `${u.is_admin ? "Für sich ausgeblendet" : "Ausgeblendet"}: ${hid.map(l => l.name).join(", ")}` : "Sieht alle Mediatheken";
      return `<span title="${esc(tip)}"${hid.length ? ' style="cursor:help;border-bottom:1px dotted currentColor"' : ""}>${txt}</span>${age ? `<br><span class="hint">${esc(age)}</span>` : ""}`;
    };
    const byId = Object.fromEntries(users.map(u => [u.id, u]));
    const ownerIds = own.owner_ids || [], isOwner = u => ownerIds.includes(u.id), iAmOwner = !!own.you;
    // one block per household: Laterna Home first, then the others by name (user wish 2026-11-15: better structure)
    // roles (user wish 2026-11-21): Hauptadmin (the host, hands the role on), Admin, Haushalts-Admin (runs an own household)
    const hhOwner = (u, h) => h.key !== "main" && u.id === h.owner_id;
    const role = (u, h) => isOwner(u) ? "👑 Hauptadmin"
      : u.is_admin ? (hhOwner(u, h) ? "⭐ Admin · führt den Haushalt" : "⭐ Admin") : u.is_guest ? "Gast" : hhOwner(u, h) ? "🛡️ führt den Haushalt" : u.hh_admin ? "🛡️ Haushalts-Admin" : u.is_managed ? "Profil" : "Konto";
    const cb = (attr, id, on, dis, title, label) => `<label style="margin:0;color:inherit;display:block;white-space:nowrap"${title ? ` title="${title}"` : ""}><input type="checkbox" ${attr}="${id}" ${on ? "checked" : ""} ${dis ? "disabled" : ""} style="min-width:0;width:auto"> ${label}</label>`;
    // role column (user wish 2026-11-21): Hauptadmin + Admin for accounts, Haushalts-Admin for members of other households
    const roleCol = (u, h) => {
      if (u.is_guest) return "<span class='muted'>Gast</span>";
      let out = "";
      if (!u.is_managed) {
        out += cb("data-owner", u.id, isOwner(u), !iAmOwner || u.id === LATERNA.user.id || (isOwner(u) && ownerIds.length < 2),
          !iAmOwner ? "Nur ein Hauptadmin vergibt diese Rolle" : u.id === LATERNA.user.id ? "Die eigene Rolle kann ein anderer Hauptadmin entziehen" : "Hauptadmin: vergibt Admin-Rechte und betreibt den Server", "Hauptadmin");
        out += cb("data-admin", u.id, u.is_admin, adminLock(u), isOwner(u) ? "Ein Hauptadmin bleibt immer Admin" : !iAmOwner ? "Nur ein Hauptadmin vergibt Admin-Rechte" : "", "Admin");
      }
      if (h.key !== "main") out += cb("data-hhadm", u.id, hhOwner(u, h) || u.hh_admin, hhOwner(u, h),
        hhOwner(u, h) ? "Wer den Haushalt führt, ist immer Haushalts-Admin" : "Verwaltet Mitglieder &amp; Profile, Zugriff &amp; Altersfreigaben, Geräte &amp; Fernseher, Bildschirmschoner und sieht die Statistik – nur für diesen Haushalt", "Haushalts-Admin");
      return out || "<span class='muted'>Profil</span>";
    };
    // only the Hauptadmin grants or revokes admin rights, and the Hauptadmin cannot be demoted
    const adminLock = u => u.id === LATERNA.user.id || isOwner(u) || !iAmOwner;
    const userRow = (u, h) => `<tr><td style="padding-left:1.2em"><div class="ucell"><button class="uavbtn" data-setav="${u.id}" title="Profilbild geben oder ändern">${avatarHtml({name: u.display_name, avatar_url: u.avatar_url})}</button><span data-name="${u.id}">${esc(u.is_managed ? u.display_name : u.username)}</span><button class="iconbtn" data-rename="${u.id}" title="Umbenennen">${ICON.pencil}</button></div><span class="hint">${role(u, h)}</span></td>
        <td>${u.is_managed ? "<span class='muted'>–</span>" : `<input data-mail="${u.id}" value="${esc(u.email || "")}" style="min-width:200px">`}</td>
        <td>${roleCol(u, h)}</td>
        <td>${libCol(u)}</td>
        <td>${[u.totp_enabled ? "2FA" : "", u.must_change_password ? "muss Passwort ändern" : "", u.history_visibility === "users" ? "teilt Verlauf" : ""].filter(Boolean).join(" · ") || "<span class='muted'>–</span>"}</td>
        <td class="uacts"><button data-acc="${u.id}">Zugriff</button> ${u.is_admin || u.is_guest ? "" : `<button data-move="${u.id}" title="In einen anderen oder einen neuen eigenen Haushalt verschieben – alle Daten bleiben">⇄ Haushalt</button>`} ${u.is_managed ? (u.is_guest ? "" : `<button data-apppw="${u.id}" data-pname="${esc(u.display_name)}" title="Passwort, mit dem sich dieses Profil bei Seerr anmeldet">Seerr-Passwort${u.has_app_password ? " ✓" : ""}</button>`) : `<button data-invite="${u.id}" ${u.email && st.mail_configured ? "" : "disabled"}>Zugangsdaten mailen</button> <button data-pw="${u.id}">Passwort</button>`}
        ${u.id !== LATERNA.user.id && !isOwner(u) ? `<button class="danger" data-del="${u.id}" title="Benutzer löschen">✕</button>` : ""}</td></tr>`;
    const hhHead = h => `<tr class="hhhead"><td colspan="6"><span class="hhname">${h.key === "main" ? "🏠" : "👤"} <b data-hhname="${esc(h.key)}">${esc(h.name)}</b></span> <button class="iconbtn" data-hhrename="${esc(h.key)}" title="Haushalt umbenennen">${ICON.pencil}</button>
        <span class="hint hhsub">${h.key === "main" ? "Haushalt des Servers, geführt von den Admins" : "geführt von " + esc(h.owner_name || "?") + " (Haushalts-Admin)"}${h.custom_name && h.key !== "main" ? "" : ""} · ${h.members.length} ${h.members.length === 1 ? "Mitglied" : "Mitglieder"}</span></td></tr>`;
    el.innerHTML = `<div class="row"><input id="nu" placeholder="Benutzername" style="min-width:160px"><input id="nm" type="email" placeholder="E-Mail" style="min-width:220px"><input id="np" type="password" placeholder="Passwort (leer = generieren)" autocomplete="new-password">
      <label style="margin:0;color:inherit"><input type="checkbox" id="na" style="min-width:0;width:auto"> Admin</label><label style="margin:0;color:inherit"><input type="checkbox" id="ns" style="min-width:0;width:auto" ${st.mail_configured ? "checked" : "disabled"}> Zugangsdaten per Mail</label>
      <button class="primary" id="adduser">Anlegen</button></div>
      <div class="rolelegend">
        <div><b>👑 Hauptadmin</b><span>Betreibt den Server. Hat alle Rechte eines Admins und vergibt als Einziger die Rollen Hauptadmin und Admin. Mehrere möglich, mindestens einer bleibt immer.</span></div>
        <div><b>⭐ Admin</b><span>Verwaltet den ganzen Server: Mediatheken, Scannen, Benutzer, Freigaben, Statistik und Geräte aller Haushalte. Bleibt in seinem eigenen Haushalt.</span></div>
        <div><b>🛡️ Haushalts-Admin</b><span>Verwaltet nur den eigenen Haushalt: Mitglieder &amp; Profile, Zugriff &amp; Altersfreigaben, Geräte &amp; Fernseher, Bildschirmschoner und Statistik. Wer den Haushalt führt, ist es immer; weitere Mitglieder per Haken.</span></div>
      </div>
      <p class="hint">Neue Konten ohne Admin-Rechte bekommen einen eigenen Haushalt. Mit „⇄ Haushalt“ verschiebst du Konten und Profile zwischen den Haushalten oder in einen neuen eigenen – Verlauf, Fortschritt, Bewertungen, Merkliste und Profilbild bleiben erhalten.</p>
      <div class="tablewrap"><table class="usertable"><tr><th>Benutzer</th><th>E-Mail</th><th>Rolle</th><th>Mediatheken</th><th>Status</th><th></th></tr>${hhs.map(h => hhHead(h) + h.members.map(id => byId[id]).filter(Boolean)
        .sort((a, b) => b.is_admin - a.is_admin || (b.id === h.owner_id) - (a.id === h.owner_id) || a.is_managed - b.is_managed || a.display_name.localeCompare(b.display_name)).map(u => userRow(u, h)).join("")).join("")}</table></div>
      <h3 class="fhead" style="margin-top:1.6em">Namensfilter</h3>
      <p class="hint">Namen mit NS-Bezug, Beleidigungen und Ähnliches lehnt Laterna beim Anlegen und Umbenennen ab, auch bei Profilen und am Fernseher. Hier kannst du weitere Begriffe sperren; jeder lässt sich einzeln wieder entfernen.</p>
      <div class="tsug" id="bnlist"></div>
      <div class="row"><input id="bnames" style="flex:1;min-width:240px" placeholder="Begriff hinzufügen"><button id="bnsave">Hinzufügen</button></div>`;
    let blocked = ((await srv()).blocked_names || "").split(",").map(s => s.trim()).filter(Boolean);
    const saveBlocked = async (changed) => {
      await saveServer({blocked_names: blocked.join(", ")});
      renderBlocked();
      const aff = changed ? await api("/users/affected-names") : [];
      if (aff.length) await uiAlert(`Gespeichert.\n\nBetroffene vorhandene Namen: ${aff.map(a => a.name).join(", ")}\nSie müssen beim nächsten Öffnen von Laterna einen neuen Namen wählen, vorher geht es für sie nicht weiter.`);
      else toast("Namensfilter gespeichert");
    };
    const renderBlocked = () => {
      $("#bnlist", el).innerHTML = blocked.map((b, i) => `<span class="sgch">${esc(b)} <button class="xchip" data-bn="${i}" title="Entfernen">✕</button></span>`).join("") || `<span class="muted">Noch keine eigenen Begriffe.</span>`;
      el.querySelectorAll("[data-bn]").forEach(x => x.onclick = async () => { blocked.splice(+x.dataset.bn, 1); try { await saveBlocked(false); } catch (e) { await uiAlert(e.message); } });
    };
    renderBlocked();
    const addBlocked = async () => {
      const v = $("#bnames", el).value.trim(); if (!v) return;
      if (!blocked.some(b => b.toLowerCase() === v.toLowerCase())) blocked.push(v);
      $("#bnames", el).value = "";
      try { await saveBlocked(true); } catch (e) { await uiAlert(e.message); }
    };
    $("#bnsave", el).onclick = addBlocked;
    $("#bnames", el).onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); addBlocked(); } };
    el.querySelectorAll("[data-setav]").forEach(b => b.onclick = () => { const u = byId[+b.dataset.setav];
      avatarPicker({id: u.id, display_name: u.display_name, avatar_url: u.avatar_url}, u.id === LATERNA.user.id, () => SECTIONS.benutzer(el)); });
    el.querySelectorAll("[data-rename]").forEach(b => b.onclick = async () => {
      const cur = $(`[data-name="${b.dataset.rename}"]`, el).textContent, name = await uiPrompt("Neuer Name:", cur);
      if (name === null || name.trim() === cur) return;
      try { await api(`/users/${b.dataset.rename}`, {method: "PUT", body: {username: name}}); SECTIONS.benutzer(el); } catch (e) { await uiAlert(e.message); }
    });
    $("#adduser", el).onclick = async () => {
      try { const r = await api("/users", {method: "POST", body: {username: $("#nu", el).value, email: $("#nm", el).value || null, password: $("#np", el).value || null, is_admin: $("#na", el).checked, send_mail: $("#ns", el).checked}});
        await uiAlert(r.mailed ? "Benutzer angelegt, Zugangsdaten wurden per Mail gesendet." : `Benutzer angelegt.${r.error ? "\nMail fehlgeschlagen: " + r.error : ""}\n\nPasswort: ${r.password}\n(nur einmal sichtbar, muss beim ersten Login geändert werden)`); SECTIONS.benutzer(el); }
      catch (e) { await uiAlert(e.message); }
    };
    el.querySelectorAll("[data-mail]").forEach(i => i.onchange = async () => { try { await api(`/users/${i.dataset.mail}`, {method: "PUT", body: {email: i.value}}); i.style.borderColor = "#5ec269"; } catch (e) { await uiAlert(e.message); } });
    el.querySelectorAll("[data-admin]").forEach(c => c.onchange = async () => { try { await api(`/users/${c.dataset.admin}`, {method: "PUT", body: {is_admin: c.checked}}); } catch (e) { await uiAlert(e.message); c.checked = !c.checked; } });
    el.querySelectorAll("[data-acc]").forEach(b => b.onclick = () => accessDialog(+b.dataset.acc, () => SECTIONS.benutzer(el)));
    el.querySelectorAll("[data-owner]").forEach(c => c.onchange = async () => {
      const u = byId[+c.dataset.owner], n = u.display_name;
      if (!await uiConfirm(c.checked ? `${n} zusätzlich zum Hauptadmin machen? ${n} wird Admin von Laterna Home und bekommt volle Rechte am Server.` : `${n} die Rolle Hauptadmin entziehen? ${n} bleibt Admin.`)) { c.checked = !c.checked; return; }
      try { await api(c.checked ? "/owner" : `/owner/${u.id}`, c.checked ? {method: "POST", body: {user_id: u.id}} : {method: "DELETE"}); toast(c.checked ? "Hauptadmin erteilt" : "Rolle Hauptadmin entzogen"); SECTIONS.benutzer(el); } catch (e) { await uiAlert(e.message); c.checked = !c.checked; }
    });
    el.querySelectorAll("[data-hhadm]").forEach(c => c.onchange = async () => { try { await api(`/users/${c.dataset.hhadm}/hh-admin`, {method: "PUT", body: {on: c.checked}}); toast(c.checked ? "Haushalts-Admin ernannt" : "Haushalts-Admin entzogen"); SECTIONS.benutzer(el); } catch (e) { await uiAlert(e.message); c.checked = !c.checked; } });
    el.querySelectorAll("[data-invite]").forEach(b => b.onclick = async () => { if (!await uiConfirm("Neues Passwort erzeugen und per Mail schicken?")) return; try { await api(`/users/${b.dataset.invite}/invite`, {method: "POST"}); toast("Mail gesendet"); } catch (e) { await uiAlert(e.message); } });
    el.querySelectorAll("[data-apppw]").forEach(b => b.onclick = async () => {
      const pw = await uiPrompt(`Seerr-Passwort für „${b.dataset.pname}“ (Anmeldung bei Seerr unter „Mit Jellyfin anmelden“ mit Benutzername „${b.dataset.pname}“).\nLeer = Passwort entfernen:`);
      if (pw === null) return;
      try { await api(`/users/${b.dataset.apppw}/app-password`, {method: "POST", body: {password: pw}}); toast(pw ? "Seerr-Passwort gespeichert" : "Seerr-Passwort entfernt"); SECTIONS.benutzer(el); } catch (e) { await uiAlert(e.message); }
    });
    el.querySelectorAll("[data-pw]").forEach(b => b.onclick = async () => { const pw = await uiPrompt("Neues Passwort (muss beim nächsten Login geändert werden):"); if (pw) { try { await api(`/users/${b.dataset.pw}/password`, {method: "POST", body: {password: pw}}); toast("Gespeichert"); } catch (e) { await uiAlert(e.message); } } });
    el.querySelectorAll("[data-del]").forEach(b => b.onclick = async () => { if (await uiConfirm("Benutzer löschen?")) { await api(`/users/${b.dataset.del}`, {method: "DELETE"}); SECTIONS.benutzer(el); } });
    el.querySelectorAll("[data-hhrename]").forEach(b => b.onclick = () => renameHousehold(b.dataset.hhrename, $(`[data-hhname="${b.dataset.hhrename}"]`, el).textContent, () => SECTIONS.benutzer(el)));
    el.querySelectorAll("[data-move]").forEach(b => b.onclick = () => moveDialog(byId[+b.dataset.move], hhs, byId, st.mail_configured, () => SECTIONS.benutzer(el)));
  };

  async function renameHousehold(key, cur, done) {
    const name = await uiPrompt("Name des Haushalts (leer = Standardname):", cur);
    if (name === null || name.trim() === cur) return;
    try { await api(`/households/${key}`, {method: "PUT", body: {name}}); toast("Haushalt umbenannt"); done(); } catch (e) { await uiAlert(e.message); }
  }

  // "⇄ Haushalt": another household or a new own one (then the user needs an e-mail and signs in by themselves)
  function moveDialog(u, hhs, byId, mailOk, done) {
    const cur = hhs.find(h => h.members.includes(u.id)) || {};
    const owns = cur.key !== "main" && cur.owner_id === u.id, along = owns ? cur.members.filter(id => id !== u.id).map(id => byId[id]).filter(Boolean) : [];
    const targets = hhs.filter(h => h.key !== cur.key && !(owns && h.key === cur.key));
    const m = modal(`<h2>${esc(u.display_name)} verschieben</h2><div class="settings">
      <p class="hint">Jetzt in <b>${esc(cur.name || "?")}</b>. Verlauf, Fortschritt, Bewertungen, Merkliste, Profilbild und PIN bleiben erhalten.</p>
      ${along.length ? `<p class="hint">⚠ ${esc(u.display_name)} führt diesen Haushalt – ${along.length === 1 ? "das Profil" : "die Profile"} ${along.map(x => "„" + esc(x.display_name) + "“").join(", ")} ${along.length === 1 ? "zieht" : "ziehen"} mit um.</p>` : ""}
      <label>Ziel</label><select id="mvt" style="width:100%">${targets.map(h => `<option value="${esc(h.key)}">${esc(h.name)}</option>`).join("")}${owns ? "" : `<option value="new">➕ Neuer eigener Haushalt</option>`}</select>
      <div id="mvnew" hidden>
        <p class="hint">Im eigenen Haushalt meldet sich ${esc(u.display_name)} selbst an und kann eigene Profile anlegen.${u.is_managed ? " Aus dem Profil wird dafür ein Konto mit Anmeldename und Passwort." : ""}</p>
        ${u.is_managed ? `<label>Anmeldename</label><input id="mvlogin" style="width:100%" value="${esc(u.display_name)}">` : ""}
        <label>E-Mail-Adresse (Pflicht)</label><input id="mvmail" type="email" style="width:100%" value="${esc(u.email || "")}" placeholder="name@beispiel.at">
        <label>Name des Haushalts (optional)</label><input id="mvname" style="width:100%" placeholder="Haushalt von ${esc(u.display_name)}">
        ${u.is_managed ? `<label style="color:inherit"><input type="checkbox" id="mvsend" style="min-width:0;width:auto" ${mailOk ? "checked" : "disabled"}> Zugangsdaten per Mail schicken${mailOk ? "" : " (SMTP nicht eingerichtet)"}</label>` : ""}
      </div></div>
      <div class="row" style="margin-top:1em"><button class="primary" id="mvok">Verschieben</button><button id="mvx">Abbrechen</button></div>`);
    const sync = () => { $("#mvnew", m).hidden = $("#mvt", m).value !== "new"; };
    $("#mvt", m).onchange = sync; sync();
    $("#mvx", m).onclick = () => m.remove();
    $("#mvok", m).onclick = async () => {
      const target = $("#mvt", m).value, body = {target};
      if (target === "new") {
        body.email = $("#mvmail", m).value.trim(); body.name = $("#mvname", m).value.trim();
        if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(body.email)) return await uiAlert("Bitte eine gültige E-Mail-Adresse eingeben – sie ist für einen eigenen Haushalt nötig.");
        if ($("#mvlogin", m)) body.login = $("#mvlogin", m).value.trim();
        body.send_mail = !!($("#mvsend", m) && $("#mvsend", m).checked);
      }
      $("#mvok", m).disabled = true;
      try {
        const r = await api(`/users/${u.id}/household`, {method: "POST", body});
        m.remove();
        if (r.password) await uiAlert(`${u.display_name} hat jetzt einen eigenen Haushalt.${r.error ? "\nMail fehlgeschlagen: " + r.error : ""}\n\nAnmeldename: ${r.login}\nPasswort: ${r.password}\n(nur einmal sichtbar, muss beim ersten Login geändert werden)`);
        else toast(r.mailed ? "Verschoben – Zugangsdaten wurden per Mail gesendet" : "Verschoben");
        done();
      } catch (e) { $("#mvok", m).disabled = false; await uiAlert(e.message); }
    };
  }

  SECTIONS.fehlerbehebung = async el => {
    const act = (k, label, text) => `<div class="tsrow"><button data-act="${k}">${label}</button><p class="hint">${text}</p></div>`;
    el.innerHTML = act("optimize-db", "Datenbank optimieren", "Bereinigt die Datenbank und stellt den schnellstmöglichen Betrieb sicher. Besonders wirksam, nachdem viele Medien hinzugefügt oder entfernt wurden.")
      + act("clean-packages", "Pakete aufräumen", "Poster, Hintergründe und Standbilder werden in „Paketen“ abgelegt. Werden Einträge gelöscht, bleiben diese erhalten. Das Aufräumen spart Speicherplatz und läuft sonst wöchentlich unter <a href='#aufgaben' style='color:var(--accent)'>Geplante Aufgaben</a>.")
      + act("clean-cache", "Cache leeren", "Alte Transcode-Reste und fehlgeschlagene Standbilder entfernen, damit sie neu erzeugt werden.")
      + `<div class="tsrow"><span><a href="/api/troubleshoot/logs.txt"><button>Protokolle herunterladen</button></a> <a href="/api/troubleshoot/database.db"><button>Datenbank herunterladen</button></a></span>
        <p class="hint">Protokolle und Datenbank helfen bei der Fehlersuche. <span class="bad">Die Datenbank enthält Passwörter für Freigaben und Mail, also vertraulich behandeln.</span></p></div>
        <p class="hint">Weitere Hilfe: <a href="/api/docs" target="_blank" style="color:var(--accent)">API-Dokumentation</a> · <a href="#konsole" style="color:var(--accent)">Konsole</a></p>`;
    el.querySelectorAll("[data-act]").forEach(b => b.onclick = async () => { b.disabled = true; try { toast((await api(`/troubleshoot/${b.dataset.act}`, {method: "POST"})).message); } catch (e) { await uiAlert(e.message); } b.disabled = false; });
  };

  SECTIONS.konsole = async el => {
    el.innerHTML = `<div class="row"><select id="lvl"><option value="">Alle</option><option value="INFO">Info+</option><option value="WARNING">Warnungen+</option><option value="ERROR">Fehler</option></select>
      <input id="lq" placeholder="Filtern…" style="flex:1"><label style="margin:0;color:inherit"><input type="checkbox" id="lauto" checked style="min-width:0;width:auto"> live</label></div><div class="console" id="con"></div>`;
    const con = $("#con", el);
    const render = async () => {
      const rows = await api(`/system/logs?lines=500&level=${$("#lvl", el).value}&q=${encodeURIComponent($("#lq", el).value)}`);
      const atBottom = con.scrollTop + con.clientHeight >= con.scrollHeight - 30;
      con.innerHTML = rows.map(r => `<div class="ll ${r.level.toLowerCase()}"><span class="lt">${new Date(r.t * 1000).toLocaleString("de-AT")}</span> <span class="lv">${r.level}</span> <span class="ln">${esc(r.name)}</span> ${esc(r.msg)}</div>`).join("");
      if (atBottom) con.scrollTop = con.scrollHeight;
    };
    $("#lvl", el).onchange = render; $("#lq", el).oninput = () => setTimeout(render, 200);
    await render(); con.scrollTop = con.scrollHeight;
    timers.push(setInterval(() => $("#lauto", el) && $("#lauto", el).checked && render().catch(() => {}), 3000));
  };
  window.LaternaSections = SECTIONS;  // der Einrichtungs-Assistent (app.js) zeigt einige Abschnitte direkt an
})();
